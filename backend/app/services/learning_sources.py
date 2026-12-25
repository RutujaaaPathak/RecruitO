"""External discovery only uses public catalogue topics and preset preferences."""
import html
import json
import os
import re
from datetime import timedelta
from dotenv import dotenv_values
from pathlib import Path
import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from app.models import learning_tables
from app.learning_catalog_v1 import key, LINKS
from app.resource_catalog_v1 import study_minutes
from app.services.ai.provider import build_company_provider
from app.services.roadmap import now

cache = learning_tables[-1]
PUBLIC = {topic for row in LINKS for topic in row[0].split(",")}
LANG = dict(english="en", hindi="hi", spanish="es", french="fr", german="de",
            marathi="mr", tamil="ta", telugu="te", portuguese="pt", japanese="ja")


def cached(db, name, fetch, hours):
    data = db.scalar(select(cache.c.data).where(cache.c.key == name, cache.c.expires > now()))
    if data is not None:
        return data
    try:
        data = fetch()
    except Exception:
        data = []
    values = dict(data=data, expires=now() + (timedelta(hours=hours) if data else timedelta(minutes=15)))
    db.execute(insert(cache).values(key=name, **values).on_conflict_do_update(
        index_elements=[cache.c.key], set_=values))
    return data


def token():
    return os.getenv("YOUTUBE_API_KEY") or dotenv_values(Path(__file__).resolve().parents[2]/".env").get("YOUTUBE_API_KEY")


def configured():
    return bool(token())


def runtime(value):
    """Seconds in an ISO 8601 duration such as PT1H2M3S. None when absent, live or unreadable."""
    found = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", str(value or ""), re.ASCII)
    if not found:
        return None
    days, hours, minutes, seconds = (int(v or 0) for v in found.groups())
    return days*86400 + hours*3600 + minutes*60 + seconds or None


def youtube(topic, language, concept=None):
    """Search public catalogue names only. Channel and runtime come from the API, never a guess."""
    secret = token()
    if not secret or topic not in PUBLIC:
        return []
    result = []
    with httpx.Client(base_url="https://www.googleapis.com/youtube/v3/",
                      headers={"X-Goog-Api-Key": secret}, timeout=3) as client:
        def items(path, **params):
            response = client.get(path, params=params)
            response.raise_for_status()
            return response.json()["items"]

        hits = items("search", part="snippet", type="video,playlist", safeSearch="strict",
                     relevanceLanguage=language, q=" ".join(filter(None,(topic,concept,"tutorial"))), maxResults=8)
        for kind, pattern, prefix in (("video", r"[\w-]{11}", "watch?v="),
                                      ("playlist", r"[\w-]{12,80}", "playlist?list=")):
            ids = [h["id"].get(kind+"Id", "") for h in hits]
            ids = [v for v in ids if re.fullmatch(pattern, v, re.ASCII)]
            if not ids:
                continue
            for item in items(kind+"s", part="snippet,status,contentDetails", id=",".join(ids)):
                if item["id"] not in ids or item["status"]["privacyStatus"] != "public":
                    continue
                snippet = item["snippet"]
                title = html.unescape(snippet["title"]).strip()[:160]
                if not title or re.search(r"https?://|www\.", title, re.I):
                    continue
                code = (snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage") or "").split("-")[0]
                lang = next((k.title() for k,v in LANG.items() if v == code), "Unknown")
                url = "https://www.youtube.com/" + prefix + item["id"]
                seconds = runtime(item.get("contentDetails",{}).get("duration")) if kind=="video" else None
                result.append(dict(provider=(snippet.get("channelTitle") or "").strip()[:120] or None, seconds=seconds,
                                   key=key(url), title=title, language=lang, url=url, kind=kind.title(),
                                   level="Unrated", quality=.6, cost="Free", minutes=study_minutes(kind.title(),seconds), source="YouTube"))
    return result


# "One" is left out because it is everyday wording, as in "rebuild one example".
WORDS = "two three four five six seven eight nine ten eleven twelve".split()


def numbers(text):
    words = {float(WORDS.index(w)+2) for w in re.findall(r"[a-z]+",text.lower()) if w in WORDS}
    return words | {float(n) for n in re.findall(r"\d+(?:\.\d+)?",text)}


def explain(db, topic, settings, selected):
    """Word the computed reasons for a candidate who asked. Drop any reply that adds a number or link."""
    if not settings["ai"] or topic not in PUBLIC:
        return {}
    # Catalogue names and computed figures only. No API titles, typed text or identity.
    docs = {r["key"]: dict(title=r["title"],kind=r["kind"],level=r["level"],language=r["language"],
                           evidence=r.get("facts",[])) for r in selected if r["source"] != "YouTube"}
    if not docs:
        return {}
    prompt = json.dumps(dict(topic=topic, level=settings["level"], format=settings["format"],
                             language=LANG.get(settings["language"].lower(), "en"), resources=list(docs.values())))

    def generate():
        provider = build_company_provider()
        try:
            response = provider.generate_json([{"role":"system","content":
                'Return JSON {"reasons":["..."]}, one string per resource in order, each at most 45 words. '
                'Tell the learner exactly why this resource suits them now, citing the supplied evidence, then name one '
                'thing to do with it. The evidence was computed by the application. Do not add, change or calculate any '
                'number, date or claim. Do not describe page contents beyond the title. '
                'Use the requested language. No links or personal information.'},
                {"role":"user","content":prompt}], temperature=.2, max_tokens=700)
            reasons = response["reasons"]
            if not isinstance(reasons,list) or len(reasons)!=len(docs):
                return []
            kept = [s.strip() if isinstance(s,str) and 5<=len(s)<=500
                    and not re.search(r"www\.|https?:|[<>]|\w+\.\w+/",s,re.I)
                    and numbers(s)<=numbers(" ".join([doc["title"],*doc["evidence"]])) else ""
                    for s,doc in zip(reasons,docs.values())]
            return kept if any(kept) else []
        finally:
            provider.close()

    return {k:s for k,s in zip(docs, cached(db, "why:"+key(prompt), generate, 168)) if s}
