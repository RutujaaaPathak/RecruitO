# pyrefly: ignore [missing-import]
from fastapi import HTTPException, Request, status
import logging
import os
import threading
import time
from collections import deque
from hashlib import sha256
from uuid import uuid4
from typing import Optional, Callable, Tuple


def _default_now() -> float:
    return time.monotonic()


class SlidingWindowRateLimiter:
    """Thread-safe, in-memory sliding-window rate limiter.

    - Never touches PostgreSQL: all state lives in process memory, so there is
      no DB schema, no migration, and zero added DB load.
    - Bounded: keys are pruned lazily on access and idle/empty buckets are
      swept periodically so memory can't grow without limit.
    - Same limiter instance serves all scopes; each caller passes the
      (max_events, window_seconds) relevant to that scope.
    """

    def __init__(
        self,
        now: Optional[Callable[[], float]] = None,
        sweep_interval_seconds: int = 60,
        max_window_seconds: int = 3600,
    ) -> None:
        self._now = now or _default_now
        self._sweep_interval = sweep_interval_seconds
        self._max_window = max_window_seconds
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self._last_sweep = self._now()

    def check(
        self,
        key: str,
        max_events: int,
        window_seconds: int,
    ) -> Tuple[bool, int]:
        """Record one attempt for `key`.

        Returns (allowed, retry_after_seconds). When the limit is exceeded,
        retry_after is how long the caller must wait (whole seconds) before
        trying again — derived from when the oldest in-window event expires.
        When allowed, retry_after is 0.
        """
        now = self._now()
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = deque()
                self._buckets[key] = bucket

            cutoff = now - window_seconds
            while bucket and bucket[0] < cutoff:
                bucket.popleft()

            if len(bucket) >= max_events:
                retry_after = int(bucket[0] + window_seconds - now) + 1
                return False, max(1, retry_after)

            bucket.append(now)
            self._maybe_sweep(now)
            return True, 0

    def reset(self, key: Optional[str] = None) -> None:
        """Clear the whole limiter (key=None) or a single key.

        Used on successful account actions so a legitimate login never stays
        bottlenecked by earlier failures.
        """
        with self._lock:
            if key is None:
                self._buckets.clear()
            else:
                self._buckets.pop(key, None)

    def _maybe_sweep(self, now: float) -> None:
        if now - self._last_sweep < self._sweep_interval:
            return
        self._last_sweep = now
        idle_cutoff = now - self._max_window
        stale = [
            key
            for key, bucket in self._buckets.items()
            if not bucket or bucket[-1] < idle_cutoff
        ]
        for key in stale:
            self._buckets.pop(key, None)


_limiter = SlidingWindowRateLimiter()


class RedisWindow:
    """The same sliding window for several API processes. One script reads, trims and adds, so two processes
    cannot both take the last place. The time is the one of Redis, so clocks do not have to agree.

    While Redis is away each process limits on its own. Limits are then looser across processes, never off."""

    SCRIPT = """
local t = redis.call('TIME'); local now = t[1]*1000 + math.floor(t[2]/1000); local window = tonumber(ARGV[2])*1000
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now-window)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[1]) then
  local first = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  return math.max(1, math.ceil((tonumber(first[2])+window-now)/1000))
end
redis.call('ZADD', KEYS[1], now, ARGV[3]); redis.call('PEXPIRE', KEYS[1], window)
return 0"""
    PAUSE = 10

    def __init__(self, url):
        import redis
        self._redis = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
        self._script = self._redis.register_script(self.SCRIPT)
        self._away = 0.0

    @staticmethod
    def name(key):
        # Keys hold addresses and emails, so only a digest leaves the process.
        return "recruito:limit:" + sha256(key.encode()).hexdigest()[:40]

    def check(self, key, max_events, window_seconds):
        if time.monotonic() >= self._away:
            try:
                wait = int(self._script(keys=[self.name(key)], args=[max_events, window_seconds, uuid4().hex]))
                return wait == 0, wait
            except Exception:
                self._away = time.monotonic() + self.PAUSE
                logging.getLogger("recruito.limits").warning("Shared limits are away. This process limits on its own.")
        return _limiter.check(key, max_events, window_seconds)

    def reset(self, key=None):
        if key is not None and time.monotonic() >= self._away:
            try:
                self._redis.delete(self.name(key))
            except Exception:
                self._away = time.monotonic() + self.PAUSE
        _limiter.reset(key)


_shared: Optional[RedisWindow] = None


def _backend():
    global _shared
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return _limiter
    if _shared is None:
        _shared = RedisWindow(url)
    return _shared


# Requests per person and window. Submitting an assessment is never limited here.
COSTS = {
    "run": (30, 60, "Too many runs in a short time."),
    "submit": (20, 60, "Too many submissions in a short time."),
    "ai": (20, 600, "Too many AI requests in a short time."),
    "resume": (20, 600, "Too many resume uploads in a short time."),
    "repository": (15, 600, "Too many repository analyses in a short time."),
    "search": (60, 60, "Too many searches in a short time."),
}


def check_cost(name: str, user_id: int) -> None:
    """Limit an expensive action of one person, with the time to wait in the answer."""
    if os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() not in ("1", "true", "yes", "on"):
        return
    most, window, detail = COSTS[name]
    check_rate_limit(f"cost:{name}:{user_id}", most, window, detail + " Wait a moment and try again.")


def client_ip(request: Request) -> str:
    """Best-effort source IP for rate limiting.

    Uses the direct TCP peer (request.client). X-Forwarded-For is deliberately
    NOT trusted unless a trusted proxy is configured in front of the app.
    """
    return request.client.host if request.client else "unknown"


def check_rate_limit(
    key: str,
    max_events: int,
    window_seconds: int,
    detail: str = "Too many requests. Please try again later.",
) -> None:
    """Consume one slot for `key` and raise HTTP 429 with Retry-After when the
    sliding window is exhausted."""
    allowed, retry_after = _backend().check(key, max_events, window_seconds)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={"Retry-After": str(retry_after)},
        )


def reset_rate_limit(key: Optional[str] = None) -> None:
    _backend().reset(key)
