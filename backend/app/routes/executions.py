"""A candidate's own execution jobs: state, cancelling a run, and live updates."""
import asyncio
from datetime import timedelta
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from jose import jwt
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import RoleChecker
from app.database import SessionLocal
from app.deps import get_db
from app.execution import jobs, requests, runtime

router = APIRouter(prefix="/executions",tags=["executions"])
candidate_only = RoleChecker(["user"])
J = jobs.J


def owned(db, user, uid, lock=False):
    q = select(J).where(J.c.uid==uid,J.c.user_id==user.id)
    row = db.execute(q.with_for_update() if lock else q).first() if jobs.ready(db) else None
    if not row:
        raise HTTPException(404,"Job not found")
    return row


def changes(uid, seen):
    """Open jobs and those that ended lately, if their state is new to this connection."""
    with SessionLocal() as db:
        rows = db.execute(select(J).where(J.c.user_id==uid,or_(J.c.status.in_(jobs.OPEN),J.c.finished>jobs.now()-timedelta(minutes=2))).order_by(J.c.id.desc()).limit(30)).all()
        workers = jobs.alive(db)
        out = []
        for row in reversed(rows):
            item = requests.view(db,row,workers)
            mark = (item["status"],item["stage"],item["done"],item["delayed"],row.attempts)
            if seen.get(row.uid)!=mark:
                seen[row.uid] = mark
                out.append(item)
        return out


@router.get("/stream")
def stream(request: Request, user=Depends(candidate_only), db: Session=Depends(get_db)):
    """Server-Sent Events. The token stays in the Authorization header, and the stream ends when it expires."""
    hub = runtime.state["hub"]
    if not hub or not hub.up:
        raise HTTPException(503,"Live updates are not available. Ask for the job instead.",headers={"Retry-After":"10"})
    uid = user.id
    ends = min(time.time()+900,jwt.get_unverified_claims(request.headers["authorization"].split()[1])["exp"])
    db.close()          # A stream is open for minutes and must not keep a database connection.

    async def events():
        entry = hub.join(uid)
        if entry is None:
            yield "event: busy\ndata: {}\n\n"
            return
        seen = {}
        try:
            yield "retry: 3000\n\n"
            while time.time()<ends and not hub.stop.is_set():
                entry[1].clear()
                for item in await asyncio.to_thread(changes,uid,seen):
                    yield f"event: job\nid: {item['id']}\ndata: {json.dumps(jsonable_encoder(item))}\n\n"
                try:
                    await asyncio.wait_for(entry[1].wait(),15)
                except TimeoutError:
                    yield ": still here\n\n"
        finally:
            hub.leave(uid,entry)
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})


@router.get("/{uid}")
def get(uid: str, user=Depends(candidate_only), db: Session=Depends(get_db)):
    return requests.view(db,owned(db,user,uid))


@router.post("/{uid}/cancel")
def cancel(uid: str, user=Depends(candidate_only), db: Session=Depends(get_db)):
    """Only runs can be cancelled. A submission is replaced by submitting again."""
    row = owned(db,user,uid,True)
    if row.kind not in ("practice_run","assessment_sample"):
        raise HTTPException(409,"A submission cannot be cancelled. Submit again to replace it.")
    if row.status in jobs.OPEN:
        jobs.shift(db,row,"cancelled","by_candidate",stage=None)
        db.commit()
    return requests.view(db,owned(db,user,uid))
