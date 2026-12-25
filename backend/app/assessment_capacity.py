"""Queue simultaneous assessment requests before they acquire sync workers or DB connections."""
from os import cpu_count, getenv

from anyio import CapacityLimiter
from anyio.lowlevel import RunVar
from fastapi import Request


SPEECH_WORKERS = 3 if (cpu_count() or 1) >= 8 else 2
# Bound queued Docker work per API process. Keep lower-core hosts on
# their existing limits and leave CPU headroom for HTTP and PostgreSQL.
_cpus = cpu_count() or 1
_DEFAULT_CODE_WORKERS = 8 if _cpus >= 12 else (4 if _cpus >= 8 else 3)


def code_worker_limit(value: str | None) -> int:
    """Divide the host budget across processes sharing one Docker engine."""
    if value is None:
        return _DEFAULT_CODE_WORKERS
    if not value.isascii() or not value.isdigit() or not 1 <= int(value) <= _DEFAULT_CODE_WORKERS:
        raise ValueError(f"RECRUITO_CODE_WORKERS must be between 1 and {_DEFAULT_CODE_WORKERS}")
    return int(value)


CODE_WORKERS = code_worker_limit(getenv("RECRUITO_CODE_WORKERS"))

# Keep routine work within the five pooled connections. Docker and speech
# release their read transactions before processing.
# RunVar keeps the limiters shared by requests on the same event loop.
_limits = RunVar("assessment_capacity")
_schedule_limit = RunVar("interview_schedule_capacity")


async def scheduling_capacity():
    """Bound admission before auth opens a transaction or waits on a busy panel."""
    limit = _schedule_limit.get(None)
    if limit is None:
        limit = CapacityLimiter(5)
        _schedule_limit.set(limit)
    async with limit:
        yield


async def assessment_capacity(request: Request):
    limits = _limits.get(None)
    if limits is None:
        limits = {
            "normal": CapacityLimiter(5),
            "speech": CapacityLimiter(SPEECH_WORKERS),
            "code": CapacityLimiter(CODE_WORKERS),
        }
        _limits.set(limits)

    action = request.url.path.rstrip("/").rsplit("/", 1)[-1]
    group = "normal"
    if action == "transcribe":
        group = "speech"
    elif action == "samples":
        group = "code"
    elif action == "answers" and request.method == "POST":
        # FastAPI already parsed the JSON. Leave malformed requests to its validator.
        try:
            payload = await request.json()
        except ValueError:
            payload = None
        if isinstance(payload, dict) and payload.get("code") is not None:
            group = "code"
    async with limits[group]:
        yield
