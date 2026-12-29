"""Pushes job changes to browsers.

PostgreSQL announces a change when its transaction commits. One listening connection per API process receives
it, whichever worker made the change. It is a hint only: the page's data is then read with the owner's rights.
"""
import asyncio
import logging
import select
from threading import Event, Lock, Thread
import time

import psycopg2

from app.database import engine as database
from app.execution import jobs

log = logging.getLogger("recruito.execution")
TABS, STREAMS = 6, 500          # Per person, and per API process.


class Hub:
    def __init__(self, on_work=None):
        self.on_work, self.people, self.lock, self.stop, self.up = on_work, {}, Lock(), Event(), False
        self.thread = Thread(target=self.listen,name="execution-live",daemon=True)

    def start(self):
        self.thread.start()
        return self

    def close(self):
        self.stop.set()
        self.tell(None)
        self.thread.join(5)

    def join(self, user):
        """An event that is set whenever something of this person changed, or None when too many are open."""
        entry = (asyncio.get_running_loop(),asyncio.Event())
        with self.lock:
            mine = self.people.setdefault(user,set())
            if len(mine)>=TABS or sum(map(len,self.people.values()))>=STREAMS:
                if not mine:
                    del self.people[user]
                return None
            mine.add(entry)
        return entry

    def leave(self, user, entry):
        with self.lock:
            mine = self.people.get(user,set())
            mine.discard(entry)
            if not mine:
                self.people.pop(user,None)

    def tell(self, user):
        with self.lock:
            entries = list(self.people.get(user,())) if user is not None else [e for s in self.people.values() for e in s]
        for loop,event in entries:
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:
                pass          # That connection's loop has ended.

    def listen(self):
        wait = 1
        while not self.stop.is_set():
            conn = None
            try:
                conn = psycopg2.connect(database.url.set(drivername="postgresql").render_as_string(hide_password=False),application_name="recruito-live",connect_timeout=5,keepalives_idle=30)
                conn.autocommit = True
                conn.cursor().execute(f"listen {jobs.CHANNEL}")
                self.up, wait = True, 1
                self.tell(None)          # Changes may have been missed while the connection was away.
                if self.on_work:
                    self.on_work("resync")
                while not self.stop.is_set():
                    if not select.select([conn],[],[],1)[0]:
                        continue
                    conn.poll()
                    for note in conn.notifies:
                        user,_,klass,status = note.payload.split(":")
                        self.tell(int(user))
                        if self.on_work and status in ("created","retry_pending","queued"):
                            self.on_work(klass)
                    conn.notifies.clear()
            except Exception as exc:
                self.up = False
                if not self.stop.is_set():
                    log.warning("Live updates are away (%s). Pages poll meanwhile.",type(exc).__name__)
                self.stop.wait(wait)
                wait = min(30,wait*2)
            finally:
                if conn:
                    conn.close()
