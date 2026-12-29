"""Entry point of a separate worker process.

    celery -A app.execution.worker worker -P threads -c 2 -Q official,practice        code, needs Docker
    celery -A app.execution.worker worker -P solo -Q background                       question generation, no code queues

The queues given with -Q also limit which jobs the worker takes. RECRUITO_CLASSES must name the same ones.
"""
import logging
import os

from celery.signals import worker_ready, worker_shutting_down, worker_shutdown

from app.execution import broker, jobs, observe, settings
from app.execution.engine import Engine, Steward
from app.database import SessionLocal

app = broker.make()
observe.logs()
log = logging.getLogger("recruito.execution")
state = {}


@worker_ready.connect
def begin(sender=None, **_):
    classes = [c for c in os.getenv("RECRUITO_CLASSES","official,practice").split(",") if c in ("official","practice","background")]
    kind = "background" if classes==["background"] else "celery"
    bell = state["bell"] = broker.Broker()
    slots = getattr(getattr(sender,"pool",None),"limit",None) or getattr(sender,"concurrency",1) or 1
    engine = state["engine"] = Engine(kind,classes,slots,f"{settings.host()}/{kind}")
    engine.start(pull=False)
    state["steward"] = Steward(bell,sandboxes=engine.code).start()
    log.info("Worker ready for %s with %d slots",",".join(classes),slots)


@worker_shutting_down.connect
def finish(**_):
    """Take no new job. Celery waits for the running ones."""
    if state.get("engine"):
        state["engine"].stop.set()


@worker_shutdown.connect
def end(**_):
    if state.get("steward"):
        state["steward"].close()
    if state.get("engine"):
        state["engine"].close(5)


@app.task(name=broker.TASK,bind=True,ignore_result=True)
def wake(self, klass=None):
    engine = state.get("engine")
    if engine is None or not engine.run_one(self.request.id):
        return
    # One message, one job. If work is left and no message is, ring once more.
    try:
        with SessionLocal() as db:
            left = jobs.waiting(db,engine.classes)
        for name in left:
            if not state["bell"].depth(name):
                state["bell"].ring(name)
    except Exception as exc:
        log.warning("Next wake-up left to the steward (%s)",type(exc).__name__)
