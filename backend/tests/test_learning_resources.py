"""Catalogue quality, relevance, grounded wording and optional live discovery. No database or network."""
from datetime import date
import json
import re
from urllib.parse import urlsplit
import pytest
from app.concept_catalog_v1 import BY_KEY, SKILLS
from app.learning_catalog_v1 import LINKS, PRACTICE, key
from app.resource_catalog_v1 import RESOURCES, study_minutes
from app.services import learning, learning_sources as sources, resource_match as match

SETTINGS = dict(level="Intermediate",format="Mixed",language="English",cost="Free",hours=1,ai=True)


def test_catalogue():
    urls = [r[0] for r in RESOURCES]
    assert len(urls)==len(set(urls)) and {r[2] for r in LINKS}<=set(urls)
    generic = {"python course","python exercises","sql exercises","sql tutorial","git in french","react course"}
    for url,title,provider,part,kind,language,level,seconds,topics,concepts in RESOURCES:
        parts = urlsplit(url)
        assert parts.scheme=="https" and parts.hostname and not parts.query.count("utm_")
        assert title==title.strip() and provider and title.lower() not in generic and "&" not in re.findall(r"&\w+;",title)
        assert kind in [k for kinds in match.KINDS.values() for k in kinds] and level in match.LEVELS
        assert set(topics.split(","))<=set(SKILLS) and all(BY_KEY[c]["skill"] in topics.split(",") for c in concepts.split(",") if c)
        # Only a YouTube video has a published runtime. Everything else must stay blank.
        assert (seconds is not None)==(kind=="Video"),url
    tagged = {c for r in RESOURCES for c in r[9].split(",")}
    assert set(BY_KEY)<=tagged


def library(skill):
    rows = [dict(key=key(r[0]),url=r[0],title=r[1],provider=r[2],part=r[3],kind=r[4],language=r[5],level=r[6],seconds=r[7],
                 checked=None,source="Curated",cost="Free",quality=.95 if r[4]=="Documentation" else .85,
                 minutes=study_minutes(r[4],r[7]),concepts=[c for c in r[9].split(",") if c and BY_KEY[c]["skill"]==skill])
            for r in RESOURCES if skill in r[8].split(",")]
    return rows+[dict(key=k,url=None,title=t,provider=None,part=None,kind="Exercise",language="English",level=level,seconds=None,
                      checked=None,source="RecruitO",cost="Free",quality=.72,minutes=m,concepts=[]) for k,(t,level,m,_) in PRACTICE.items()]


def learner(skill, answers=None, opened=None, missed=(), due=()):
    """A learner built from plain numbers: {concept: (probability, answers, correct)}."""
    me = match.Learner.__new__(match.Learner)
    items = {}
    for r in SKILLS[skill]:
        p,n,right = (answers or {}).get(r["key"],(.25,0,0))
        status = "Not enough evidence" if n<3 else "Weak" if p<.5 else "Strong" if p>=.85 else "Developing"
        items[r["key"]] = dict(probability=p,answers=n,correct=right,status=status)
    wrong = {c:(v["answers"]-v["correct"],date(2026,12,24)) for c,v in items.items() if v["answers"]>v["correct"]}
    me.setup(skill,items,{c:dict(due=date(2026,12,20),overdue=5) for c in due},wrong,opened,missed,set())
    return me


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(learning.rag,"get_model",lambda:None)


def ranked(me, minutes=30, progress=None, settings=SETTINGS):
    rows = library(me.skill)
    learning.rank(rows,dict(settings,level=me.level(settings["level"])),me.skill,minutes,"Practise "+me.skill)
    for r in rows:
        me.adjust(r,(progress or {}).get(r["key"],{}))
    rows = match.arrange(rows,settings["format"]=="Mixed",not me.opened)
    for r in rows:
        r["facts"] = me.facts(r,settings,minutes,(progress or {}).get(r["key"],{}))
    return rows


@pytest.mark.parametrize("skill",SKILLS)
def test_every_concept_gets_its_own_resources(skill):
    """All 216 concepts, once as a weak area and once opened directly."""
    for r in SKILLS[skill]:
        weak = ranked(learner(skill,{r["key"]:(.2,4,1)}))
        assert r["key"] in weak[0]["concepts"],(r["key"],[x["title"] for x in weak[:3]])
        assert "1 of 4 graded questions" in weak[0]["facts"][1] and "20%" in weak[0]["facts"][1]
        opened = ranked(learner(skill,opened=r["key"]))
        assert r["key"] in opened[0]["concepts"] and "no graded answers" in opened[0]["facts"][1]


def test_dictionary_weakness():
    c = "python.sets-and-dictionaries"
    top = ranked(learner("Python",{c:(.18,5,1),"python.loops-and-iteration":(.95,6,6)},due=[c]))[:3]
    assert all(c in r["concepts"] for r in top) and any("ictionar" in r["title"] or "Dict" in r["title"] for r in top)
    text = " ".join(top[0]["facts"])
    for part in ("a weak Python concept","1 of 5","18%","4 incorrect answers in the last 30 days, most recently on 24 Dec 2026",
                 "revision was due on 20 Dec 2026"):
        assert part in text
    assert not any("Python course" in r["title"] or r["seconds"] and r["seconds"]>7200 for r in top)


def test_profiles_change_the_order():
    weak = lambda *cs: [r["title"] for r in ranked(learner("SQL",{c:(.2,4,1) for c in cs}))[:3]]
    lists = [weak("sql.having"),weak("sql.null-handling"),weak("sql.sorting-and-limits")]
    assert len({tuple(x) for x in lists})==3
    # A strong concept does not attract more material, and a beginner without answers starts broad.
    rows = ranked(learner("SQL",{"sql.having":(.95,8,8)}))
    assert not rows[0]["concepts"] and "no graded SQL answers" not in " ".join(rows[0]["facts"])
    fresh = ranked(learner("SQL"))
    assert not fresh[0]["concepts"] and "no graded SQL answers yet" in " ".join(fresh[0]["facts"])


def test_levels_follow_proficiency():
    c = "sql.having"
    assert learner("SQL",{c:(.2,4,1)}).level("Intermediate")=="Beginner"
    assert learner("SQL",{c:(.7,4,3)}).level("Intermediate")=="Intermediate"
    assert learner("SQL",{c:(.95,4,4)},opened=c).level("Intermediate")=="Experienced"
    assert learner("SQL",{c:(.2,4,1)}).level("Beginner")=="Beginner"


def test_completed_and_disliked_move_down():
    me = learner("Python",opened="python.sets-and-dictionaries")
    first = ranked(me)[0]
    after = ranked(me,progress={first["key"]:dict(completed=True)})
    assert after[0]["key"]!=first["key"]
    assert "marked this completed" in " ".join(next(r for r in after if r["key"]==first["key"])["facts"])
    assert ranked(me,progress={first["key"]:dict(rating=1)})[0]["key"]!=first["key"]


def test_long_video_is_labelled():
    r = next(r for r in ranked(learner("Python")) if (r["seconds"] or 0)>15000)
    assert "longer than this 30 minute session" in " ".join(r["facts"]) and r["minutes"]==20 or r["minutes"]==30


@pytest.mark.parametrize("value,seconds",[("PT9M59S",599),("PT1H2M3S",3723),("P1DT1S",86401),("P0D",None),("",None),(None,None),("9:59",None)])
def test_runtime(value,seconds):
    assert sources.runtime(value)==seconds


def test_live_discovery(monkeypatch):
    asked = []
    class Client:
        def __init__(self,**kw): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def get(self,path,params):
            asked.append((path,params))
            items = ([dict(id=dict(videoId="A"*11)),dict(id=dict(playlistId="PL"+"p"*22))] if path=="search" else
                [dict(id=params["id"],status=dict(privacyStatus="public"),snippet=dict(title="Dictionaries &amp; sets",channelTitle="Demo Channel"),
                      contentDetails=dict(duration="PT9M59S") if path=="videos" else dict(itemCount=4))])
            return sources.httpx.Response(200,json=dict(items=items),request=sources.httpx.Request("GET","https://example.invalid"))
    monkeypatch.setattr(sources.httpx,"Client",Client)
    monkeypatch.setenv("YOUTUBE_API_KEY","synthetic")
    assert sources.configured()
    video,playlist = sources.youtube("Python","en","Sets and dictionaries")
    assert (video["title"],video["provider"],video["seconds"],video["source"])==("Dictionaries & sets","Demo Channel",599,"YouTube")
    assert playlist["seconds"] is None and asked[0][1]["q"]=="Python Sets and dictionaries tutorial"
    monkeypatch.setattr(sources,"token",lambda:None)
    asked.clear()
    assert not sources.configured() and sources.youtube("Python","en")==[] and not asked


def test_grounded_wording(monkeypatch):
    sent = []
    class Provider:
        def generate_json(self,messages,**kw):
            sent.append(messages[1]["content"])
            return dict(reasons=self.reply)
        def close(self): pass
    monkeypatch.setattr(sources,"build_company_provider",Provider)
    monkeypatch.setattr(sources,"cached",lambda db,name,fetch,hours:fetch())
    row = lambda k,**kw:dict(dict(key=k,source="Curated",kind="Tutorial",title="Dictionaries",level="Beginner",language="English",
                                  facts=["You answered 1 of 4 graded questions on it correctly."]),**kw)
    rows = [row("a"),row("b"),row("c",source="YouTube",title="UNTRUSTED")]
    ask = lambda *reply:(setattr(Provider,"reply",list(reply)),sources.explain(None,"Python",SETTINGS,rows))[1]
    assert ask("You got 1 of 4 right, so rebuild each example.","You reached 90% mastery already.")=={
        "a":"You got 1 of 4 right, so rebuild each example."}
    assert ask("You missed four of them.","You missed three of them, so start here.")=={"a":"You missed four of them."}
    assert ask("Read https://example.com first.","See <b>this</b> page.")=={}
    assert ask("Only one reason.")=={}
    assert "UNTRUSTED" not in str(sent) and "1 of 4" in sent[0] and len(json.loads(sent[0])["resources"])==2
    assert sources.explain(None,"Python",dict(SETTINGS,ai=False),rows)=={}
