"""The ATS score, the meaning score and the one-request endpoint behind My Applications."""
from threading import Thread
import sys
import time
import types

import pytest

from app.services import match_score as k, semantic_matcher as s
from app.services.resume_parser import compute_match_score
from app.services.skill_gap import analyze_skill_gap


def states(resume, skills, description=None):
    return {r["name"]:r["state"] for r in k.report(resume,skills,description)["skills"]}


@pytest.mark.parametrize("asked,line",[("PostgreSQL","Tuned Postgres indexes for reports"),("React js","Built pages in React for shops"),("Kubernetes","Ran every service on k8s in two regions"),
    ("Gen AI","Built an assistant on large language models"),("FastApi","Wrote services with FastAPI for orders"),("Kubeflow","Scheduled training jobs with Kubeflow"),("Machine learning","Built machine learning models for demand")])
def test_other_spellings_count(asked, line):
    assert k.report(line,[asked],None)["score"]==100
    assert analyze_skill_gap(line,[asked]).matched_count==1


def test_full_match_without_description_is_100():
    # The old formula kept 30 points for description words, so this stopped at 70.
    assert compute_match_score("Python and Django developer",["Python","Django"],None)==100


def test_filler_words_do_not_count():
    text = "We are looking for a person who is able to work with the team and the customers of our company"
    assert compute_match_score("I am a person who can work with the team and the customers",["Python"],text)==0


def test_nothing_to_compare_is_not_zero():
    assert compute_match_score("Python developer",[],None) is None
    assert compute_match_score("Python developer",[],"Join us, it is fun.") is None


def test_wording_decides():
    assert states("No experience with Kafka\nCurrently learning Docker\nBuilt FastAPI services for clinics",["Kafka","Docker","Python"])=={"Kafka":"missing","Docker":"learning","Python":"related"}
    assert states("Skills: Java, Go, Ruby\nMoved the site to JavaScript",["Java","R"])=={"Java":"found","R":"missing"}


def test_required_counts_more_than_nice_to_have():
    job = "Python is required. Docker is a plus."
    assert k.report("Wrote Python tools for reports",[],job)["score"]>k.report("Packed tools with Docker images",[],job)["score"]>0


def test_listed_skill_is_marked_until_it_is_described():
    row = lambda text: k.report(text,["Python"],None)["skills"][0]
    assert row("Skills: Python, SQL, Git")["listed"]
    assert not row("Skills: Python, SQL, Git\nWrote Python tools for the finance team")["listed"]


def test_job_text_completes_a_short_description():
    assert "Python" in k.job_text("Backend Developer",["Python"],"Join our team.") and k.job_text("Backend Developer",["Python"],None)==""
    long = "word "*60
    assert k.job_text("Title",["Python"],long)==long.strip()


def test_whole_resume_is_read():
    # The model ignores what follows its first 256 word pieces, so the last line used to be lost.
    lines = [f"Sold item {i} at the counter" for i in range(200)]
    assert any("Kubernetes" in p for p in s.resume_passages("\n".join(lines[:100]+["Ran Kubernetes clusters for a bank"])))
    assert all(len(p.split())<=60 for p in s.resume_passages(" ".join(lines)))


def test_one_load_for_many_requests(monkeypatch):
    made = []
    class Model:
        def __init__(self, name, **kw):
            made.append(kw)
            time.sleep(.05)
    monkeypatch.setitem(sys.modules,"sentence_transformers",types.SimpleNamespace(SentenceTransformer=Model))
    monkeypatch.setattr(s,"_model",None)
    all_ = [Thread(target=s.get_embedding_model) for _ in range(12)]
    [t.start() for t in all_]
    [t.join() for t in all_]
    assert made==[dict(local_files_only=True)]


def test_one_batch_and_a_cache(monkeypatch):
    calls = []
    class Model:
        def encode(self, texts):
            calls.append(len(texts))
            return [s._fallback_embedding(t) for t in texts]
    monkeypatch.setattr(s,"get_embedding_model",lambda *a: Model())
    monkeypatch.setattr(s,"_results",type(s._results)())
    pairs = [("Python developer for shops","Python developer"),("Python developer for shops","Cook for a hotel")]
    first = s.compute_many(pairs)
    assert len(calls)==1 and first[0].score>first[1].score
    assert [r.score for r in s.compute_many(pairs)]==[r.score for r in first] and len(calls)==1


def test_strong_resumes_score_above_unrelated_ones():
    """Held-out labelled pairs. None of them was used to choose the range."""
    if s.get_embedding_model() is None:
        pytest.skip("SentenceTransformer model unavailable (offline?)")
    from tests.resume_eval import JOBS, RESUMES, pairs
    by = {}
    for job,name in pairs("held"):
        by.setdefault(RESUMES[name][1][job][0],[]).append(s.compute_semantic_score(RESUMES[name][0],JOBS[job][1]).score)
    mean = {g:sum(v)/len(v) for g,v in by.items()}
    assert mean[3]>=60 and mean[0]<=25 and mean[3]>mean[2]>mean[1]>mean[0]
