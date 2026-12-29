"""Candidate-owned GitHub connections, repository choices and analysis runs. Read-only throughout."""
import base64
import binascii
from collections import Counter
from datetime import timedelta
import hashlib
import hmac
import re
import secrets

from fastapi import HTTPException
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import IntegrityError

from app.auth import SECRET_KEY
from app.database import SessionLocal
from app.models import project_tables as T
from app.services import code_analysis as code, evidence, practical_evidence, project_index, project_jobs, roadmap as svc
from app.services.github_client import GitHub, GitHubError, LOGIN, NotFound, token

G, H, R, A, F, C = (T[k] for k in ("connections","challenges","repositories","analyses","files","code"))
LIFETIME, TRIES, KEEP = timedelta(minutes=15), 10, 20
MARK = re.compile(r"recruito-[a-z2-7]{16}")


class Cache:
    """ETags and small JSON answers, stored per candidate and deleted with the connection."""
    def __init__(self, uid):
        self.uid = uid

    def get(self, path):
        t = T["cache"]
        with SessionLocal() as db:
            return db.execute(select(t.c.etag,t.c.body).where(t.c.user_id==self.uid,t.c.path==path)).first()

    def put(self, path, etag, body):
        t = T["cache"]
        values = dict(etag=etag,body=body,fetched=svc.now())
        with SessionLocal.begin() as db:
            db.execute(upsert(t).values(user_id=self.uid,path=path,**values).on_conflict_do_update(index_elements=[t.c.user_id,t.c.path],set_=values))


def friendly(exc):
    raise HTTPException(404 if isinstance(exc,NotFound) else 429 if exc.retry else 502 if exc.temporary else 422,str(exc)) from None


def secret(uid, login, value):
    return hmac.new(SECRET_KEY.encode(),f"github:{uid}:{login.lower()}:{value}".encode(),hashlib.sha256).hexdigest()


def status(db, uid):
    row = db.execute(select(G).where(G.c.user_id==uid)).first()
    waiting = db.execute(select(H).where(H.c.user_id==uid,H.c.used.is_(None),H.c.expires>svc.now()).order_by(H.c.id.desc()).limit(1)).first()
    return dict(connected=bool(row),login=row.login if row else None,verified=row.verified if row else None,token=bool(token()),
                pending=dict(login=waiting.login,expires=waiting.expires) if waiting and not row else None)


def challenge(db, uid, login):
    login = login.strip().lstrip("@")
    if not LOGIN.fullmatch(login):
        raise HTTPException(422,"Enter a GitHub username, not a link or an email address.")
    evidence.lock(db,uid)
    if db.scalar(select(G.c.id).where(G.c.user_id==uid)):
        raise HTTPException(409,"Disconnect the current GitHub profile first.")
    recent = db.scalar(select(func.count()).select_from(H).where(H.c.user_id==uid,H.c.created>svc.now()-timedelta(hours=1)))
    if recent>=10:
        raise HTTPException(429,"Too many codes were requested. Try again in an hour.")
    value = "recruito-"+base64.b32encode(secrets.token_bytes(10)).decode().lower()
    db.execute(update(H).where(H.c.user_id==uid,H.c.used.is_(None)).values(used=svc.now()))     # Only the newest code works.
    expires = svc.now()+LIFETIME
    db.execute(insert(H).values(user_id=uid,login=login,digest=secret(uid,login,value),expires=expires,created=svc.now()))
    db.commit()
    return dict(login=login,code=value,expires=expires)


def verify(db, uid):
    """Read the public bio once and compare it with the stored digest."""
    evidence.lock(db,uid)
    row = db.execute(select(H).where(H.c.user_id==uid,H.c.used.is_(None)).order_by(H.c.id.desc()).limit(1).with_for_update()).first()
    if not row or row.expires<=svc.now() or row.tries>=TRIES:
        raise HTTPException(409,"This code has expired or was already used. Request a new one.")
    db.execute(update(H).where(H.c.id==row.id).values(tries=H.c.tries+1))
    db.commit()             # Failed attempts count, and no lock is held during the request.
    try:
        with GitHub() as g:
            profile = g.user(row.login,cached=False)
    except GitHubError as exc:
        friendly(exc)
    if profile.get("type")!="User" or not isinstance(profile.get("id"),int):
        raise HTTPException(422,"Connect a personal GitHub profile, not an organization.")
    found = MARK.findall(str(profile.get("bio") or "").lower())
    if not any(hmac.compare_digest(secret(uid,row.login,v),row.digest) for v in found[:5]):
        raise HTTPException(409,"The code is not in that profile's bio yet. Save the bio on GitHub, wait a moment and check again.")
    evidence.lock(db,uid)
    used = db.execute(update(H).where(H.c.id==row.id,H.c.used.is_(None),H.c.expires>svc.now()).values(used=svc.now())).rowcount
    if not used:
        db.rollback()
        raise HTTPException(409,"This code has expired or was already used. Request a new one.")
    try:
        db.execute(insert(G).values(user_id=uid,login=profile["login"],github=profile["id"]))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"This GitHub profile is connected to another RecruitO account.") from None
    return status(db,uid)


def connection(db, uid):
    row = db.execute(select(G).where(G.c.user_id==uid)).first()
    if not row:
        raise HTTPException(409,"Connect your GitHub profile first")
    return row


def available(db, uid):
    row = connection(db,uid)
    try:
        with GitHub(Cache(uid)) as g:
            rows,more = g.repositories(row.login)
    except GitHubError as exc:
        friendly(exc)
    mine = {r.github:r.id for r in db.execute(select(R.c.github,R.c.id).where(R.c.user_id==uid))}
    return dict(more=more,items=[dict(github=r["id"],name=r["full_name"],description=(r.get("description") or "")[:300],language=r.get("language"),fork=r["fork"],
        archived=r.get("archived",False),size=r.get("size",0),pushed=r.get("pushed_at"),selected=mine.get(r["id"])) for r in rows])


def link_check(db, uid, project):
    if project is not None:
        from app.services.projects import owned
        owned(db,uid,project,True)


def choose(db, uid, github, project, store_code, ai_code):
    """Select one public repository that belongs to the verified profile."""
    row = connection(db,uid)
    link_check(db,uid,project)
    try:
        with GitHub(Cache(uid)) as g:
            rows,_ = g.repositories(row.login)
    except GitHubError as exc:
        friendly(exc)
    repo = next((r for r in rows if r["id"]==github),None)
    if not repo:
        raise HTTPException(404,"That public repository was not found in your profile")
    if db.scalar(select(func.count()).select_from(R).where(R.c.user_id==uid))>=KEEP:
        raise HTTPException(409,f"You can select {KEEP} repositories. Disconnect one first.")
    meta = dict(description=(repo.get("description") or "")[:300],language=repo.get("language"),pushed=repo.get("pushed_at"),archived=repo.get("archived",False),size=repo.get("size",0))
    rid = db.execute(upsert(R).values(user_id=uid,connection=row.id,github=github,name=repo["full_name"],branch=repo["default_branch"],project=project,
        fork=repo["fork"],meta=meta,store_code=store_code or ai_code,ai_code=ai_code).on_conflict_do_nothing().returning(R.c.id)).scalar_one_or_none()
    if rid is None:
        raise HTTPException(409,"This repository is already selected")
    db.commit()
    return dict(id=rid)


def owned(db, uid, rid, write=False):
    q = select(R).where(R.c.id==rid,R.c.user_id==uid)
    row = db.execute(q.with_for_update() if write else q).first()
    if not row:
        raise HTTPException(404,"Repository not found")
    return row


def change(db, uid, rid, values):
    row = owned(db,uid,rid,True)
    if "project" in values:
        link_check(db,uid,values["project"])
    if values.get("ai_code"):
        values["store_code"] = True
    if values.get("store_code") is False:
        values["ai_code"] = False
        db.execute(delete(T["chunks"]).where(T["chunks"].c.repository==rid,T["chunks"].c.source=="code"))
    db.execute(update(R).where(R.c.id==rid).values(**values))
    if "project" in values:
        db.execute(update(T["skills"]).where(T["skills"].c.repository==rid,T["skills"].c.user_id==uid).values(project=values["project"]))
    db.commit()
    return dict(id=row.id)


def listing(db, uid):
    out = []
    for r in db.execute(select(R).where(R.c.user_id==uid).order_by(R.c.id.desc())):
        a = db.execute(select(A).where(A.c.repository==r.id).order_by(A.c.id.desc()).limit(1)).first()
        out.append(dict(id=r.id,name=r.name,project=r.project,fork=r.fork,meta=r.meta,store_code=r.store_code,ai_code=r.ai_code,
            analysis=dict(id=a.id,status=a.status,commit=a.commit,error=a.error,created=a.created,finished=a.finished,
                          job=project_jobs.state(db,uid,"analysis",a.id) if a.status in ("queued","running") else None) if a else None))
    return out


def analyze(db, uid, rid):
    """Queue one analysis. A second click joins the run in progress."""
    owned(db,uid,rid,True)
    old = db.scalar(select(A.c.id).where(A.c.repository==rid,A.c.status.in_(("queued","running"))))
    if not old:
        old = db.execute(insert(A).values(repository=rid,version=code.VERSION).returning(A.c.id)).scalar_one()
    project_jobs.enqueue(db,uid,"analysis",old,6)
    db.commit()
    return dict(id=old)


def runs(db, uid, rid):
    owned(db,uid,rid)
    return [dict(id=a.id,status=a.status,commit=a.commit,error=a.error,created=a.created,finished=a.finished,version=a.version,
                 files=(a.summary or {}).get("analyzed"),reused=(a.summary or {}).get("reused"))
            for a in db.execute(select(A).where(A.c.repository==rid).order_by(A.c.id.desc()).limit(KEEP))]


def result(db, uid, rid, aid=None):
    r = owned(db,uid,rid)
    q = select(A).where(A.c.repository==rid)
    a = db.execute(q.where(A.c.id==aid) if aid else q.order_by((A.c.status=="ready").desc(),A.c.id.desc()).limit(1)).first()
    if not a:
        raise HTTPException(404,"No analysis yet")
    rows = [dict(x) for x in db.execute(select(C).where(C.c.analysis==a.id).order_by(C.c.level.desc(),C.c.capability,C.c.path)).mappings()]
    return dict(id=a.id,repository=r.name,status=a.status,commit=a.commit,error=a.error,created=a.created,finished=a.finished,version=a.version,summary=a.summary,evidence=rows)


def remove(db, uid, rid):
    """Delete the selection and everything derived from it."""
    owned(db,uid,rid,True)
    ids = db.scalars(select(A.c.id).where(A.c.repository==rid)).all()
    db.execute(delete(T["jobs"]).where(T["jobs"].c.kind=="analysis",T["jobs"].c.target.in_(ids)))
    db.execute(delete(R).where(R.c.id==rid))
    db.commit()
    return dict(deleted=True)


def clear(db, uid, rid):
    """Keep the selection but delete its stored analysis."""
    owned(db,uid,rid,True)
    ids = db.scalars(select(A.c.id).where(A.c.repository==rid)).all()
    db.execute(delete(T["jobs"]).where(T["jobs"].c.kind=="analysis",T["jobs"].c.target.in_(ids)))
    for t in (A,F,T["chunks"],T["skills"]):
        db.execute(delete(t).where(t.c.repository==rid))
    db.commit()
    return dict(deleted=True)


def disconnect(db, uid):
    evidence.lock(db,uid)
    for rid in db.scalars(select(R.c.id).where(R.c.user_id==uid)).all():
        remove(db,uid,rid)
    for t in (T["cache"],H,G):
        db.execute(delete(t).where(t.c.user_id==uid))
    db.commit()
    return dict(connected=False)


def purge(db, uid):
    """Used when an account is closed. The caller commits."""
    db.execute(delete(T["jobs"]).where(T["jobs"].c.user_id==uid))
    for name in ("skills","chunks","repositories","cache","challenges","connections","projects","picks"):
        t = T[name]
        db.execute(delete(t).where(t.c.user_id==uid))


# Analysis worker

def contributions(g, name, login, fork, detail):
    """Who changed what, as far as public commit data shows it."""
    commits,more = g.pages(f"/repos/{name}/commits","repository",{"author":login},2)
    try:
        people = g.json(f"/repos/{name}/contributors","repository",{"per_page":100,"anon":1})
    except GitHubError as exc:
        if exc.temporary:
            raise
        people = []
    people = people if isinstance(people,list) else []
    mine = sum(p.get("contributions",0) for p in people if (p.get("login") or "").lower()==login.lower())
    total = sum(p.get("contributions",0) for p in people)
    touched, kinds = {}, Counter()
    regular = [c for c in commits if len(c.get("parents",[]))<2]
    for c in regular[:detail]:
        files = g.json(f"/repos/{name}/commits/{c['sha']}","commit").get("files",[])
        for f in files:
            touched.setdefault(f["filename"],c["sha"])
            kinds["tests" if re.search(r"(^|/)tests?/|test_|\.(test|spec)\.",f["filename"]) else "documentation" if f["filename"].lower().endswith((".md",".rst")) else "code"] += 1
    sole = not fork and total>0 and mine==total
    dates = sorted(c["commit"]["author"]["date"] for c in regular if c.get("commit",{}).get("author",{}).get("date"))
    notes = []
    if fork:
        notes.append("This is a fork. Files are attributed to you only where your own commits changed them.")
    if not commits:
        notes.append("GitHub links no commits to your username. Commits made with another email address are not matched.")
    elif len(regular)>detail:
        notes.append(f"Files were matched for your latest {detail} commits. Earlier work can be missing from the attribution.")
    if total and mine<total and not fork:
        notes.append("Other contributors exist, so repository-wide findings are not credited to you by default.")
    return dict(touched=touched,sole=sole,commits=len(commits),more=more,share=round(100*mine/total) if total else None,people=len(people),
                active=len({d[:7] for d in dates}),first=dates[0][:10] if dates else None,last=dates[-1][:10] if dates else None,kinds=dict(kinds),notes=notes)


def run(job):
    """One analysis. Network and parsing happen outside transactions, and results are saved at once."""
    with SessionLocal() as db:
        a = db.execute(select(A).where(A.c.id==job.target)).first()
        repo = a and db.execute(select(R).where(R.c.id==a.repository,R.c.user_id==job.user_id)).first()
        if not repo or a.status=="ready":
            return
        login = db.scalar(select(G.c.login).where(G.c.id==repo.connection))
        stored = {r.path:r for r in db.execute(select(F).where(F.c.repository==repo.id))}
        has_code = db.scalar(select(func.count()).select_from(T["chunks"]).where(T["chunks"].c.repository==repo.id,T["chunks"].c.source=="code"))
        db.execute(update(A).where(A.c.id==a.id).values(status="running"))
        db.commit()
    step = lambda n,text: project_jobs.progress(job.id,text,n,6)
    with GitHub(Cache(job.user_id)) as g:
        step(1,"Reading repository details")
        info = g.json(f"/repos/{repo.name}","repository",cached=False)
        if info.get("private") or info.get("id")!=repo.github:
            raise GitHubError("This repository is no longer public under that name. Select it again.")
        if info.get("size",0)>400_000:
            raise GitHubError("This repository is too large to analyze (over 400 MB).")
        head = g.json(f"/repos/{repo.name}/commits/{info['default_branch']}","branch")["sha"]
        languages = g.json(f"/repos/{repo.name}/languages","repository")
        step(2,"Listing files")
        listing_ = g.json(f"/repos/{repo.name}/git/trees/{head}","repository",{"recursive":1})
        tree = [dict(path=t["path"],sha=t["sha"],size=t.get("size",0)) for t in listing_["tree"] if t["type"]=="blob" and t.get("mode")!="120000"]
        keep,skipped = code.select(tree)
        step(3,"Checking your contributions")
        who = contributions(g,repo.name,login,info["fork"],25 if token() else 8)
        refill = repo.store_code and not has_code
        same = {f["path"] for f in keep if f["path"] in stored and stored[f["path"]].sha==f["sha"] and stored[f["path"]].version==code.VERSION}
        todo = [f for f in keep if refill or f["path"] not in same]
        step(4,f"Reading {len(todo)} changed file{'s' if len(todo)!=1 else ''}")
        raw = {}
        if todo and len(todo)<=6:
            for f in todo:
                blob = g.json(f"/repos/{repo.name}/git/blobs/{f['sha']}","file",cached=False)
                try:
                    raw[f["path"]] = base64.b64decode(blob["content"])
                except (binascii.Error,KeyError):
                    pass
        elif todo:
            raw = g.archive(repo.name,head,{f["path"]:f["size"] for f in todo})
        calls,left = g.calls,g.remaining
    step(5,"Analyzing code")
    data = {p:stored[p].data for p in same if p not in raw}
    fresh, chunks = {}, {}
    for f in todo:
        content = raw.get(f["path"])
        if content is None:
            skipped["not in the download"] = skipped.get("not in the download",0)+1
            continue
        d = code.analyze_file(f["path"],content)
        fresh[f["path"]] = dict(sha=f["sha"],size=f["size"],language=code.language(f["path"]),data={k:v for k,v in d.items() if k!="chunks"})
        data[f["path"]] = fresh[f["path"]]["data"]
        kind = code.language(f["path"])
        if repo.store_code and not d.get("secret") and not d.get("skipped") and kind not in ("Manifest","Jupyter Notebook"):
            chunks[f["path"]] = project_index.code_chunks(f["path"],content.decode("utf8","replace"),d,head)
        else:
            chunks[f["path"]] = []
    total = code.combine(data)
    def credit(path):
        return ("candidate",who["touched"][path]) if path in who["touched"] else ("sole" if who["sole"] else "unknown",head)
    rows = []
    for r in total.pop("rows"):
        attribution,commit = credit(r["path"])
        rows.append(dict({k:r[k] for k in ("capability","level","path","start","end","symbol","note")},attribution=attribution,commit=commit))
    who.pop("touched")
    limited = listing_.get("truncated",False)
    summary = dict(total,github=languages,skipped=skipped,contribution=who,fork=info["fork"],parent=(info.get("parent") or {}).get("full_name"),stars=None,
        files=len(tree),reused=len(same-set(raw)),read=len(raw),truncated=limited,calls=calls,remaining=left,license=(info.get("license") or {}).get("spdx_id"))
    step(6,"Saving evidence")
    with SessionLocal.begin() as db:
        # Lock the selection. If the candidate disconnected it meanwhile, nothing is written.
        now = db.execute(select(R).where(R.c.id==repo.id,R.c.user_id==job.user_id).with_for_update()).first()
        if not now:
            return
        kept = {f["path"] for f in keep}
        gone = [p for p in stored if p not in kept]
        db.execute(delete(F).where(F.c.repository==repo.id,F.c.path.in_(gone+list(fresh))))
        if fresh:
            db.execute(insert(F),[dict(repository=repo.id,path=p,version=code.VERSION,**v) for p,v in fresh.items()])
        if rows:
            db.execute(insert(C),[dict(analysis=a.id,**r) for r in rows])
        if now.store_code:
            project_index.replace_code(db,job.user_id,repo.id,chunks,gone)
        project_index.replace_evidence(db,job.user_id,repo.id,rows,head)
        practical_evidence.from_repository(db,job.user_id,now,rows,{f["path"]:f["sha"] for f in keep})
        db.execute(update(R).where(R.c.id==repo.id).values(branch=info["default_branch"],fork=info["fork"],
            meta=dict(now.meta,pushed=info.get("pushed_at"),archived=info.get("archived",False),size=info.get("size",0))))
        db.execute(update(A).where(A.c.id==a.id).values(status="ready",commit=head,summary=summary,error=None,finished=svc.now()))
        old = db.scalars(select(A.c.id).where(A.c.repository==repo.id).order_by(A.c.id.desc()).offset(KEEP)).all()
        db.execute(delete(A).where(A.c.id.in_(old)))
