"""A small cache for results that are expensive, repeatable and not tied to a permission.

Memory first, then Redis if it is configured. A cache failure only means that the value is computed again. The
name holds the version of whatever produced the value, so a new model or format never reads old entries. Nothing
here may depend on who asks: consent, access and assessment data are always read from PostgreSQL.
"""
from collections import OrderedDict
import hmac
import logging
import os
import random
from threading import Lock
import time

import json

from app.execution import settings

log = logging.getLogger("recruito.cache")
MOST = 2048
counts = {}


class Cache:
    def __init__(self, url=None):
        self.memory, self.lock, self.making, self.away = OrderedDict(), Lock(), {}, 0.
        self.redis = None
        if url:
            import redis
            self.redis = redis.Redis.from_url(url,socket_timeout=.3,socket_connect_timeout=.3)

    def count(self, space, result):
        with self.lock:
            counts[space,result] = counts.get((space,result),0)+1

    def name(self, space, version, key):
        """Keyed, so that nobody who can read Redis can test whether somebody searched for a given text."""
        secret = os.environ.get("SECRET_KEY","").encode() or b"recruito"
        return f"recruito:cache:{space}:{hmac.new(secret,f'{version}|{key}'.encode(),'sha256').hexdigest()[:40]}"

    def peek(self, name):
        with self.lock:
            hit = self.memory.get(name)
            if hit and hit[0]>time.monotonic():
                self.memory.move_to_end(name)
                return hit
        return None

    def keep(self, name, value, seconds):
        with self.lock:
            self.memory[name] = (time.monotonic()+seconds,value)
            self.memory.move_to_end(name)
            while len(self.memory)>MOST:
                self.memory.popitem(last=False)

    def shared(self, work):
        if self.redis is None or time.monotonic()<self.away:
            return None
        try:
            return work(self.redis)
        except Exception as exc:
            self.away = time.monotonic()+10
            log.warning("Shared cache is away (%s)",type(exc).__name__)

    def get(self, space, version, key, seconds, make):
        """The stored value, or the one that `make` returns. One caller computes, the others wait for it.

        Lifetimes vary by a tenth, so entries written together do not expire together. None is not stored.
        """
        name = self.name(space,version,key)
        hit = self.peek(name)
        if hit:
            self.count(space,"hit")
            return hit[1]
        with self.lock:
            gate = self.making.setdefault(name,[Lock(),0])
            gate[1] += 1
        try:
            with gate[0]:
                hit = self.peek(name)
                if hit:
                    self.count(space,"hit")
                    return hit[1]
                raw = self.shared(lambda r:r.get(name))
                if raw is not None:
                    try:
                        value = json.loads(raw)
                        self.count(space,"shared")
                        self.keep(name,value,seconds)
                        return value
                    except ValueError:
                        pass          # A damaged entry is replaced below.
                self.count(space,"miss")
                value = make()
                if value is not None:
                    life = seconds*random.uniform(.9,1.1)
                    self.keep(name,value,life)
                    self.shared(lambda r:r.set(name,json.dumps(value),px=int(life*1000)))
                return value
        finally:
            with self.lock:
                gate[1] -= 1
                if not gate[1]:
                    self.making.pop(name,None)


store = Cache(settings.redis_url())
