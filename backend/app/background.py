"""The periodic background work: recruitment data, repository analysis, job discovery and hiring events.

It normally runs in threads of the API. With RECRUITO_BACKGROUND=external the API leaves it to this process, so
that embeddings and analysis do not compete with requests:

    python -m app.background

The work is claimed in PostgreSQL, so a second process does nothing twice.
"""
import os
from threading import Event, Thread


def inline():
    return os.getenv("RECRUITO_BACKGROUND","inline").strip().lower()!="external"


def threads(stop):
    from app.services.hiring.events import tick as hiring_tick
    from app.services.job_alerts import tick as discovery_tick
    from app.services.ml_worker import loop
    from app.services.project_jobs import tick as project_tick
    from app.services.recruitment_scheduler import tick as data_tick
    return [Thread(target=loop,args=(stop,tick,delay),daemon=True,name=name) for tick,delay,name in
            ((data_tick,5,"recruitment-etl"),(project_tick,1,"project-jobs"),(discovery_tick,10,"job-discovery"),(hiring_tick,2,"hiring-events"))]


def main():
    import asyncio
    import signal
    from app.config import load_env
    load_env()
    from app.execution import observe
    from app.services.ml_worker import lifespan
    observe.logs()
    stop = Event()
    for name in (signal.SIGINT,signal.SIGTERM):
        signal.signal(name,lambda *_:stop.set())

    async def run():
        async with lifespan(None):
            running = threads(stop)
            for t in running:
                t.start()
            while not stop.is_set():
                await asyncio.sleep(.5)
            for t in running:
                await asyncio.to_thread(t.join,35)
    asyncio.run(run())


if __name__=="__main__":
    main()
