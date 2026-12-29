"""What this API process runs. Set at startup, so that importing the application starts nothing."""
import logging

from app.assessment_capacity import CODE_WORKERS
from app.database import SessionLocal
from app.execution import jobs, settings

log = logging.getLogger("recruito.execution")
state = dict(mode="off",engines=[],steward=None,hub=None,broker=None)


def start():
    """Start the chosen mode. While the migration is pending, requests grade synchronously as before."""
    mode = settings.mode()
    with SessionLocal() as db:
        if mode!="off" and not jobs.ready(db):
            log.warning("Background execution waits for the database update 0044_execution_jobs. Code is graded during the request.")
            mode = "off"
    state["mode"] = mode
    if mode=="off":
        return
    from app.execution.engine import Engine, Steward
    from app.execution.live import Hub
    if mode=="distributed":
        if not settings.redis_url():
            state["mode"] = "off"
            raise RuntimeError("RECRUITO_EXECUTION=distributed needs REDIS_URL")
        from app.execution.broker import Broker
        state["broker"] = Broker()
        # Question generation needs the AI settings and stays here, unless a background worker is started.
        outside = settings.number("RECRUITO_BACKGROUND_EXTERNAL",0,0,1)
        state["engines"] = [] if outside else [Engine("local",("background",),1)]
    else:
        slots = settings.number("RECRUITO_LOCAL_SLOTS",min(4,CODE_WORKERS),1,8)
        state["engines"] = [Engine("local",("official","practice"),slots),Engine("local",("background",),1,f"{settings.host()}/generation")]
    for engine in state["engines"]:
        engine.start()
    state["steward"] = Steward(state["broker"],sandboxes=mode=="local").start()
    state["hub"] = Hub(work).start()
    log.info("Execution mode: %s",mode)


def work(klass):
    if state["broker"]:
        state["steward"].kick()
    for engine in state["engines"]:
        if klass=="resync" or klass in engine.classes:
            engine.wake()


def stop():
    if state["hub"]:
        state["hub"].close()
    if state["steward"]:
        state["steward"].close()
    for engine in state["engines"]:
        engine.close(30)
    state.update(mode="off",engines=[],steward=None,hub=None,broker=None)


def accepting(db):
    return state["mode"]!="off" and jobs.ready(db)
