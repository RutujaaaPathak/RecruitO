"""Correlation numbers and logs. A request's number follows its job into the worker."""
from contextvars import ContextVar
import json
import logging
import os
import re
from uuid import uuid4

correlation = ContextVar("correlation",default=None)
FIELDS = ("job","kind","attempt","ms","method","route","status")
SAFE = re.compile(r"[A-Za-z0-9._-]{8,64}\Z")


def clean(value):
    """Only short plain identifiers from outside, so nobody can write into the logs."""
    return value if value and SAFE.match(value) else uuid4().hex


class Json(logging.Formatter):
    def format(self, record):
        out = dict(at=self.formatTime(record,"%Y-%m-%dT%H:%M:%S"),level=record.levelname,logger=record.name,message=record.getMessage())
        number = getattr(record,"correlation",None) or correlation.get()
        if number:
            out["correlation"] = number
        out.update({k:getattr(record,k) for k in FIELDS if getattr(record,k,None) is not None})
        if record.exc_info:
            out["error"] = record.exc_info[0].__name__          # Messages of exceptions may hold private data.
        return json.dumps(out)


def logs():
    """RECRUITO_LOG=json writes one JSON object per line. Otherwise the existing format stays."""
    logging.basicConfig(level=logging.INFO,format="%(asctime)s  %(name)-20s  %(levelname)-7s  %(message)s")
    logging.getLogger("recruito").setLevel(logging.INFO)
    if os.getenv("RECRUITO_LOG","").lower()=="json":
        for handler in logging.getLogger().handlers:
            handler.setFormatter(Json())
