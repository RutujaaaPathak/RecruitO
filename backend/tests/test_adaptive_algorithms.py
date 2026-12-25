"""Pure algorithm tests. No database, network or provider."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
import random
from types import SimpleNamespace as Obj
import pytest
from app.concept_catalog_v1 import BY_KEY, FORMS, SKILLS, resolve
from app.roadmap_catalog_v1 import records
from app.services import adaptive, bkt, concept_questions, daily, evidence, knowledge_bank, kt_evaluation as kt
from app.services import learning_analytics, learning_coach, replan, revision
from app.services.roadmap_schedule import schedule


# Bayesian Knowledge Tracing

def test_bkt_worked_example():
    # Hand calculation used in ADAPTIVE_LEARNING.md.
    after,nxt = bkt.update(.25,True,.22,.10,.10)
    assert after==pytest.approx(.225/(.225+.165)) and nxt==pytest.approx(.576923+.423077*.1,abs=1e-6)
    after,nxt = bkt.update(.25,False,.22,.10,.10)
    assert after==pytest.approx(.025/(.025+.585)) and nxt==pytest.approx(.040984+.959016*.1,abs=1e-6)


def test_bkt_is_bayes_rule():
    rng = random.Random(4)
    for _ in range(500):
        p,g,s = rng.random(),rng.uniform(0,.49),rng.uniform(0,.49)
        chance = bkt.predict(p,g,s)
        right,wrong = bkt.posterior(p,True,g,s),bkt.posterior(p,False,g,s)
        assert wrong<=p+1e-12 and right>=p-1e-12
        # The expected posterior equals the prior.
        assert chance*right+(1-chance)*wrong==pytest.approx(p)
        assert 0<=bkt.information(p,g,s)<=1


def test_bkt_boundaries():
    for p in (0,1):
        for correct in (True,False):
            for g,s in ((0,0),(.2,.1)):
                after,nxt = bkt.update(p,correct,g,s,.1)
                assert after==p and 0<=nxt<=1
    assert bkt.update(1,False,0,0,0)==(1,1)     # Impossible evidence leaves the belief alone.
    p,_ = bkt.replay([dict(correct=True,kind="coding",level="Advanced")]*500)
    assert .99<p<=1
    for bad in (-.1,1.1,float("nan"),True,"x"):
        with pytest.raises(ValueError):
            bkt.update(bad,True,.2,.1,.1)
    with pytest.raises(ValueError):
        bkt.Parameters(slip=(.05,.10,.90))
    with pytest.raises(ValueError):
        bkt.Parameters(source="magic")


def test_bkt_parameters_file(tmp_path,monkeypatch):
    assert bkt.load().source=="heuristic"
    path = tmp_path/"p.json"
    path.write_text(json.dumps(dict(prior=.3,slip=[.1,.1,.1],version="t1",source="trained")))
    monkeypatch.setenv("BKT_PARAMETERS_FILE",str(path))
    assert (bkt.load().prior,bkt.load().version,bkt.load().source)==(.3,"t1","trained")


# Evidence and concepts

START = datetime(2027,1,1,tzinfo=timezone.utc)


def answers(results, concept="sql.group-by", level="Intermediate", gap=1, sitting=None):
    return [dict(concept=concept,source="quiz",source_id=(i if sitting is None else sitting),item=0,correct=bool(c),
                 kind="choice",level=level,question=f"q{i}",observed=START+timedelta(days=i*gap)) for i,c in enumerate(results)]


def test_catalogue():
    names = {s["name"] for s in records()[1]}
    assert set(SKILLS)==names==set(FORMS)
    for row in BY_KEY.values():
        assert all(BY_KEY[p]["skill"]==row["skill"] and p!=row["key"] for p in row["requires"])
    def visit(key, path=()):
        assert key not in path
        for p in BY_KEY[key]["requires"]:
            visit(p,(*path,key))
    for key in BY_KEY:
        visit(key)
    for skill,(term,*_) in knowledge_bank.BANK.items():
        assert resolve(skill,term),(skill,term)


@pytest.mark.parametrize("label,expected",[("GROUP BY","sql.group-by"),("group by clause","sql.group-by"),
    ("SQL calculations","sql.null-handling"),("SQL application","sql.group-by"),("COUNT and GROUP BY",None),
    ("Validation strategy",None),("SQL",None),("",None),("Quantum",None)])
def test_concept_mapping(label,expected):
    assert resolve("SQL",label)==expected
    assert resolve("Rust",label) is None


def test_question_pool():
    for skill in SKILLS:
        items = concept_questions.pool(skill,7)
        assert items==concept_questions.pool(skill,7)
        assert {q["concept"] for q in items}=={r["key"] for r in SKILLS[skill]}
        for q in items:
            assert q["concept"] in BY_KEY and q["level"] in bkt.LEVELS
            if q["options"]:
                assert len({o.lower() for o in q["options"]})==4 and 0<=q["key"]<4
            else:
                assert type(q["key"]) is int
    assert not concept_questions.from_ai("SQL","Beginner",[dict(prompt="x",options=[],key=0,explanation="",concept="Cooking")])


def quiz_row(**kw):
    items = [dict(options=list("abcd"),concept="GROUP BY",prompt="1"),dict(options=list("abcd"),concept="Validation strategy",prompt="2"),
             dict(concept="SQL calculations",prompt="3"),dict(concept="SQL application",prompt="4")]
    review = [dict(score=s,analysis="") for s in (100,100,0,0)]
    return Obj(**dict(dict(id=5,difficulty="Beginner",submitted=START,paper=dict(items=items,general=False),
        answers=dict(answers=[0,1,7,None],code=""),report=dict(topic="SQL",review=review)),**kw))


def test_unreliable_evidence_is_excluded():
    keep,excluded = evidence.from_quiz(1,quiz_row())
    assert [(r["concept"],r["correct"],r["kind"]) for r in keep]==[("sql.group-by",True,"choice"),("sql.null-handling",False,"numeric")]
    assert excluded=={"no catalogue concept":1,"unanswered":1}
    keep,excluded = evidence.from_quiz(1,quiz_row(paper=dict(items=quiz_row().paper["items"],general=True)))
    assert not keep and excluded=={"general practice":4}
    code = dict(problem={},concept="Array processing",prompt="p")
    def coding(score,analysis):
        return evidence.from_quiz(1,quiz_row(paper=dict(items=[code],general=False),answers=dict(answers=[None],code="x"),
            report=dict(topic="Python",review=[dict(score=score,analysis=analysis)])))
    assert coding(100,"")[0][0]["correct"] and not coding(86,"")[0][0]["correct"]
    assert not coding(0,"Compilation failed")[0]


def test_repeated_prompts_do_not_count_twice():
    rows = answers([0,1])
    rows[1]["question"] = "q0"
    p,steps,repeats = evidence.trace(rows)
    assert len(steps)==1 and repeats==1
    rows[1]["observed"] = START+timedelta(days=15)
    assert len(evidence.trace(rows)[1])==2


def test_weakness_rules():
    status = lambda *a,**k: evidence.summarize("sql.group-by",answers(*a,**k))["status"]
    assert evidence.summarize("sql.group-by",[])["probability"]==.25
    assert status([1,1])=="Not enough evidence"
    assert status([1,1,1,1])=="Strong"
    assert status([0,0,0])=="Weak"
    # Two misses in one sitting are not a recurring mistake, two in separate attempts are.
    one = evidence.summarize("sql.group-by",answers([1,1,1,0,0],sitting=9))
    many = evidence.summarize("sql.group-by",answers([1,1,1,0,0]))
    assert not one["recurring"] and many["recurring"]
    result = evidence.summarize("sql.group-by",answers([0,0,0,1,1,1]))
    assert result["accuracy_change"]==100 and result["change"]>0 and result["levels"]=={"Intermediate":dict(answers=6,correct=3)}
    everything = {c:evidence.summarize(c,[]) for c in BY_KEY if c.startswith("sql.")}
    everything["sql.aggregation"] = evidence.summarize("sql.aggregation",answers([0,0,0],"sql.aggregation"))
    text = evidence.advice(evidence.summarize("sql.group-by",answers([0,0,0])),everything)
    assert "3 of 3" in text and "Start with Aggregation" in text


# Adaptive selection

POOL = concept_questions.pool("SQL",1)
KEYS = [r["key"] for r in SKILLS["SQL"]]


def session(results, known=None, pool=POOL, seen=(), families=None, mistaken=(), default=0, limit=20):
    """Drive choose() with a scripted list of outcomes or a function of the question."""
    known = known or {k:(.25,0) for k in KEYS}
    asked, picks = [], []
    params = bkt.Parameters()
    for i in range(limit):
        q,why = adaptive.choose(pool,known,asked,set(seen),families or Counter(),set(mistaken),default)
        if q is None:
            break
        picks.append((q,why))
        if not callable(results) and i>=len(results):
            break
        correct = results(q) if callable(results) else results[i]
        asked.append(dict(concept=q["concept"],level_index=bkt.LEVELS.index(q["level"]),correct=correct,family=q["family"],
                          question=q["question"],kind=q["kind"],answered=True))
        p,n = known[q["concept"]]
        known = {**known,q["concept"]:(bkt.update(p,correct,*params.item(q["kind"],q["level"]),params.learn)[1],n+1)}
    return picks,asked,known


def levels(picks):
    return [bkt.LEVELS.index(q["level"]) for q,_ in picks]


def test_two_correct_medium_answers_introduce_a_harder_question():
    picks,_,_ = session([True,True],known={k:(.6,3) for k in KEYS})
    assert levels(picks)==[1,1,2] and "Harder" in picks[-1][1]["reason"]


def test_two_misses_step_down():
    assert levels(session([False,False],known={k:(.8,3) for k in KEYS})[0])==[2,2,1]


def test_difficulty_never_jumps_and_nothing_repeats():
    rng = random.Random(3)
    for _ in range(30):
        picks,_,_ = session(lambda q:rng.random()<.5)
        steps = levels(picks)
        assert all(abs(a-b)<=1 for a,b in zip(steps,steps[1:]))
        assert len({q["question"] for q,_ in picks})==len(picks)


def test_prerequisite_diagnostic():
    # GROUP BY requires Aggregation. Two misses on GROUP BY should probe it.
    pool = [q for q in POOL if q["concept"] in ("sql.group-by","sql.aggregation")]
    known = {"sql.group-by":(.3,3),"sql.aggregation":(.9,3)}
    asked = [dict(concept="sql.group-by",level_index=1,correct=False,family="f",question=f"x{i}",kind="choice",answered=True) for i in range(2)]
    q,why = adaptive.choose(pool,known,asked,set(),Counter(),set())
    assert q["concept"]=="sql.aggregation" and why["reason"].startswith("Diagnostic") and q["level"]=="Beginner"


def test_selection_is_deterministic_and_avoids_exposure():
    first = session([])[0][0][0]
    assert first==session([])[0][0][0]
    again = session([],seen=[first["question"]])[0][0]
    assert again[0]["question"]!=first["question"] and not again[1]["repeat"]
    q,why = session([],seen=[q["question"] for q in POOL])[0][0]
    assert why["repeat"] and "practice only" in why["reason"]
    assert adaptive.choose([],{},[],set(),Counter(),set())==(None,None)


def test_recent_mistakes_are_preferred():
    q,_ = session([],mistaken=["sql.having"])[0][0]
    assert q["concept"]=="sql.having"


def test_stopping_rules():
    policy = dict(maximum=10,minimum=5,precision=.1)
    picks,asked,known = session(lambda q:True)
    for n in range(1,len(asked)):
        if adaptive.finished(dict(policy,maximum=99),asked[:n],known,POOL):
            assert n>=5 and {a["concept"] for a in asked[:n]}==set(KEYS)
    assert "limit" in adaptive.finished(policy,asked[:10],known,POOL)
    sure = {k:(.99,5) for k in KEYS}
    assert adaptive.finished(policy,asked[:4],sure,POOL) is None
    covering = [dict(asked[0],concept=k) for k in KEYS]
    assert "stable" in adaptive.finished(policy,covering,sure,POOL)
    assert adaptive.finished(policy,covering,{k:(.5,5) for k in KEYS},POOL) is None
    skipped = [dict(a,answered=False) for a in covering]
    assert adaptive.finished(policy,skipped,sure,POOL) is None


# Spaced repetition

def test_sm2_intervals():
    card, seen = revision.Card(), []
    for _ in range(5):
        card = revision.sm2(card,5)
        seen.append(card.interval)
    assert seen==[1,6,17,48,140] and card.ease==3.0 and card.successes==5
    failed = revision.sm2(card,2)
    assert (failed.interval,failed.streak,failed.lapses,failed.ease)==(1,0,1,3.0)
    assert revision.sm2(revision.sm2(failed,4),4).interval==6
    for _ in range(30):
        card = revision.sm2(card,3)
    assert card.ease==1.3 and card.interval==revision.LONGEST
    for bad in (-1,6,3.5,True):
        with pytest.raises(ValueError):
            revision.sm2(card,bad)


def test_weak_concepts_return_sooner():
    assert [revision.cap(48,p) for p in (.2,.7,.95)]==[3,14,48]
    assert [revision.quality(a) for a in (1,.8,.6,.4,.1,0)]==[5,4,3,2,1,0]


def test_local_days():
    moment = datetime(2027,3,1,20,30,tzinfo=timezone.utc)
    assert revision.local_day(moment,"Asia/Kolkata")==date(2027,3,2)
    assert revision.local_day(moment,"America/Los_Angeles")==date(2027,3,1)
    # The day still advances by one across a daylight saving change.
    before,after = datetime(2027,3,14,7,30,tzinfo=timezone.utc),datetime(2027,3,15,6,30,tzinfo=timezone.utc)
    assert (revision.local_day(after,"America/New_York")-revision.local_day(before,"America/New_York")).days==1


# Roadmap changes

DAY = date(2027,2,1)


def settings(**kw):
    return dict(dict(role="Data Analyst",level="Beginner",hours=1,days=5,target=str(DAY+timedelta(days=60)),current=[],
                     excluded=[],technologies=[],advanced=False),**kw)


def topic(name, statuses, deps=(), priority=10, **detail):
    return dict(name=name,detail=dict(dict(name=name,prerequisites=list(deps),carried=0,category="Databases",
        minutes=60*len(statuses),priority=priority),**detail),
        tasks=[Obj(status=s,minutes=60,day=DAY+timedelta(days=i-2),step=i) for i,s in enumerate(statuses)])


def concept(key, status):
    row = BY_KEY[key]
    return dict(concept=key,skill=row["skill"],name=row["name"],status=status,answers=4)


def found(topics, goal=None, results=None, concepts=()):
    return replan.signals(goal or settings(),dict(goal=settings()),topics,results or {},{c["concept"]:c for c in concepts},DAY)


def test_signals():
    topics = [topic("SQL",["completed","pending","pending"]),topic("Joins",["pending"]*2,["SQL"])]
    kinds = lambda *a,**k:[s["kind"] for s in found(*a,**k)]
    assert kinds(topics)==["missed"]
    assert "hours" in kinds(topics,settings(hours=2)) and "target" in kinds(topics,settings(target="2027-03-01"))
    assert "scope" in kinds(topics,settings(role="AI Engineer"))
    assert "prerequisite" in kinds(topics,concepts=[concept("sql.group-by","Weak")])
    assert "weak" in kinds(topics,concepts=[concept("joins.left-join","Weak")])
    assert "failing" in kinds(topics,results={"Joins":[40,50,90]}) and "failing" not in kinds(topics,results={"Joins":[40,90,80]})
    strong = [concept(r["key"],"Strong") for r in SKILLS["Joins"]]
    assert "strong" in kinds(topics,concepts=strong)
    unknown = [dict(c,status="Not enough evidence") for c in strong[1:]]
    assert "strong" not in kinds(topics,concepts=strong[:1]+unknown)
    ahead = [topic("SQL",["completed"]*5)]
    assert kinds(ahead)==["early"]
    # A concept that already received extra practice is not added again while it is open.
    handled = [topic("Joins",["completed","completed","pending"],remedial=["joins.left-join"])]
    assert "weak" not in kinds(handled,concepts=[concept("joins.left-join","Weak")])


def test_adjust_keeps_completed_work():
    topics = [topic("SQL",["completed","in_progress","pending","pending","pending"]),topic("Joins",["pending"]*4,["SQL"])]
    changes = [dict(kind="prerequisite",topic="SQL",message="m",concepts=["sql.group-by"]),dict(kind="strong",topic="Joins",message="s")]
    sql,joins = replan.adjust(topics,changes)
    assert (sql["done"],sql["before"],sql["left"],sql["active"])==(60,240,300,[60])
    assert joins["left"]==120 and joins["shortened"]
    assert topics[0]["detail"].get("remedial") is None
    done = replan.adjust([topic("SQL",["completed"]*3)],changes)[0]
    assert done["done"]==180 and done["left"]==60       # A finished topic gains practice. Nothing is removed.


def test_reorder_respects_dependencies():
    def item(name,deps=(),priority=1,boost=0,active=()):
        return dict(name=name,prerequisites=deps,priority=priority,boost=boost,active=list(active))
    rows = [item("A",priority=50),item("B",["C"],99),item("C",boost=60),item("D",active=[30])]
    assert [t["name"] for t in replan.reorder(rows)]==["D","C","B","A"]
    with pytest.raises(ValueError):
        replan.reorder([item("A",["B"]),item("B",["A"])])


def test_schedule_keeps_weekly_rhythm_and_capacity():
    rng = random.Random(8)
    for _ in range(200):
        days, hours = rng.randint(1,7),rng.choice([.5,1,1.5,3])
        anchor, start = DAY,DAY+timedelta(days=rng.randint(0,20))
        spent = rng.choice([0,30,60,600])
        goal = settings(days=days,hours=hours,target=str(start+timedelta(days=rng.randint(0,40))))
        timing,(chunks,) = schedule([dict(name="SQL",minutes=30*rng.randint(1,40))],goal,start,{},anchor=anchor,spent=spent)
        load = Counter()
        for c in chunks:
            load[c["day"]] += c["minutes"]
            assert replan.study_day(anchor,c["day"],days) and c["day"]>=start
        assert max(load.values())<=60*hours
        if replan.study_day(anchor,start,days):
            assert load[start]+min(spent,60*hours)<=60*hours
        target = date.fromisoformat(goal["target"])
        open_days = sum(replan.study_day(anchor,start+timedelta(days=i),days) for i in range((target-start).days+1))
        used = min(spent,60*hours) if replan.study_day(anchor,start,days) else 0
        assert timing["capacity"]==max(0,open_days*60*hours-used)
        assert timing["remaining"]==sum(load.values())
        assert timing["shortfall"]==max(0,timing["remaining"]-timing["capacity"])


def test_feasibility():
    goal = settings(target=str(DAY+timedelta(days=6)))
    result = replan.feasibility(dict(shortfall=300,remaining=600,finish="2027-02-20"),goal,DAY)
    assert result==dict(shortfall=300,realistic="2027-02-20",hours=2.0)
    assert replan.feasibility(dict(shortfall=0),goal,DAY) is None


# Daily plan

def due(n, overdue=0):
    return [dict(concept=f"c{i}",skill="SQL",name=f"C{i}",purpose="x",overdue=overdue,probability=.4) for i in range(n)]


def work(n):
    return [dict(id=i,topic="SQL",step=i,minutes=60,activity="Read a worked example",reason="Next") for i in range(n)]


WEAK = [dict(concept="w",skill="SQL",name="W",exercise="Do it",advice="Because.",blocks=["Joins"])]
CHECK = [dict(topic="SQL",reason="Untested")]


@pytest.mark.parametrize("budget",[15,30,45,60,90,120,240,720])
@pytest.mark.parametrize("revisions",[0,1,40])
def test_allocation(budget,revisions):
    items,notes = daily.allocate(budget,due(revisions,5),work(20),WEAK,CHECK,3)
    assert sum(i["minutes"] for i in items)==budget
    learning = sum(i["minutes"] for i in items if i["kind"]=="learning")
    assert learning>=min(budget,max(10,5*(int(budget*.35)//5)))        # New learning is never crowded out.
    assert all(i["reason"] and i["minutes"]>=5 for i in items)
    assert len({i["key"] for i in items})==len(items)
    if revisions and budget>=30:
        assert items[0]["kind"]=="revision"
    if revisions==40:
        assert "stay in the queue" in notes[0]


def test_two_hour_plan_uses_every_need():
    items,_ = daily.allocate(120,due(2),work(3),WEAK,CHECK,2)
    assert [i["kind"] for i in items]==["revision","revision","foundation","learning","assessment","mistakes"]
    items,notes = daily.allocate(60,[],[],[],[],0)
    assert not items and "60 minutes are free" in notes[0]
    items,notes = daily.allocate(60,due(1),[],[],[],0)
    assert len(items)==1 and "50 minutes are free" in notes[0]


# Analytics

def test_pace_and_weeks():
    today = date(2027,3,1)
    assert learning_analytics.pace({today:600},today,today,600)["finish"] is None
    result = learning_analytics.pace({today-timedelta(days=i):60 for i in range(14)},today-timedelta(days=13),today,840)
    assert result["weekly"]==420 and result["finish"]==today+timedelta(days=14)
    weeks = learning_analytics.weekly([dict(history=[dict(day=today,correct=True),dict(day=today-timedelta(days=8),correct=False)])],{},today)
    assert [(w["answers"],w["accuracy"]) for w in weeks]==[(1,0),(1,100)]


# Coach

@pytest.mark.parametrize("question,intent",[("Why am I struggling with SQL joins?","struggling"),("What should I study today?","today"),
    ("Which topics should I revise before my interview?","revise"),("Am I improving in Python?","improving"),
    ("Can I complete my roadmap before my deadline?","deadline"),("Hello","overview")])
def test_coach_intents(question,intent):
    assert learning_coach.classify(question)==intent
    if intent!="overview":
        assert learning_coach.LEARNING.search(question)


def test_chat_keeps_ordinary_questions():
    for text in ("I applied to ExampleWorks. How should I prepare?","Improve my resume","Which skills am I missing?","More tips?"):
        assert not learning_coach.LEARNING.search(text)


def test_coach_subject():
    skills = {"SQL","Joins","Python"}
    assert learning_coach.subject("Why do left joins confuse me?",skills)==("Joins","joins.left-join")
    assert learning_coach.subject("Am I improving in Python?",skills)==("Python",None)
    assert learning_coach.subject("hello",skills)==(None,None)
    more = {"SQL","Subqueries"}
    assert learning_coach.subject("Why am I struggling with SQL?",more)==("SQL",None)
    assert learning_coach.subject("What does WITH do?",more)[0]=="Subqueries"


@pytest.mark.parametrize("reply,ok",[("You answered 3 of 4 correctly. Revise grouping next.",True),
    ("You are at 95% mastery, so keep going with practice.",False),("Read https://example.com for 3 of 4 answers.",False),("",False),(None,False)])
def test_coach_rejects_invented_numbers(monkeypatch,reply,ok):
    class Provider:
        def generate_json(self,messages,**kw):
            if reply is None:
                raise TimeoutError
            return dict(explanation=reply)
        def close(self):
            pass
    monkeypatch.setattr(learning_coach,"build_company_provider",Provider)
    assert bool(learning_coach.rephrase("struggling",["GROUP BY: 3 of 4 answers correct."]))==ok


# Evaluation

def test_metrics():
    assert kt.auc([.1,.4,.35,.8],[0,0,1,1])==.75
    assert kt.auc([.5]*4,[0,1,0,1])==.5 and kt.auc([.5],[1]) is None
    assert kt.calibration([.25]*4,[0,0,0,1])[0]==0
    assert kt.loss(0,True)<20 and kt.metrics([1,0],[1,0])["brier"]==0


def test_predictions_never_see_the_answer():
    rows = kt.simulate("logistic",1,per_archetype=3)
    class Spy(kt.Historical):
        def predict(self,q):
            assert "correct" not in q and "group" not in q
            return super().predict(q)
    kt.prequential(rows,Spy())
    # Changing outcomes from some point on cannot change earlier or current predictions.
    cut = len(rows)//2
    flipped = [dict(r,correct=not r["correct"]) if i>=cut else r for i,r in enumerate(rows)]
    for model in (kt.Historical,kt.Moving,kt.Tracing):
        assert kt.prequential(rows,model())[:cut+1]==kt.prequential(flipped,model())[:cut+1]
    with pytest.raises(ValueError):
        kt.prequential(rows[::-1],kt.Historical())


def test_fitting_uses_the_training_period_only(monkeypatch):
    rows = kt.simulate("bkt",2,per_archetype=3)
    used = []
    monkeypatch.setattr(kt,"fit",lambda early:used.extend(early) or bkt.Parameters())
    result = kt.evaluate(rows)
    assert used and max(r["time"] for r in used)<result["cutoff"] and len(used)==result["train"]
    assert result["train"]+result["test"]==len(rows)


def test_simulation():
    rows = kt.simulate("bkt",5)
    assert rows==kt.simulate("bkt",5)!=kt.simulate("bkt",6)
    assert {r["group"] for r in rows}==set(kt.ARCHETYPES)
    late = {g:[r["correct"] for r in rows if r["group"]==g][-700:] for g in kt.ARCHETYPES}
    share = {g:sum(v)/len(v) for g,v in late.items()}
    assert share["fast learner"]>share["beginner"]>share["slow learner"]
    # Where its assumptions hold, tracing should beat the historical baseline.
    result = kt.evaluate(rows,fitted=False)["results"]
    assert result["BKT (heuristic)"]["log_loss"]<result["Historical accuracy"]["log_loss"]
