"""How this process executes code. Nothing here touches a database or a broker."""
import os
import socket

MODES = ("local","distributed","off")
VERSION = "1"


def mode():
    """local: threads of the API. distributed: Redis and separate workers. off: the older synchronous requests."""
    value = os.getenv("RECRUITO_EXECUTION","local").strip().lower() or "local"
    if value not in MODES:
        raise ValueError("RECRUITO_EXECUTION must be local, distributed or off")
    return value


def number(name, default, low, high):
    raw = os.getenv(name,"").strip()
    if not raw:
        return default
    if not raw.isascii() or not raw.isdigit() or not low<=int(raw)<=high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return int(raw)


def redis_url():
    return os.getenv("REDIS_URL","").strip()


def host():
    return socket.gethostname()[:60]


LEASE = number("RECRUITO_LEASE_SECONDS",30,2,600)       # A dead worker's job is free again after this.
BEAT = max(.5,LEASE/6)
WAITING_MOST = number("RECRUITO_PRACTICE_QUEUE",200,1,100000)       # Practice only. Official work is never refused.
ALIVE = os.getenv("RECRUITO_ALIVE_FILE","")
