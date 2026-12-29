# RecruitO ranking fairness controls
import json
import math
import pytest
from app.services import ranking as rank
from app.services.ranking_fairness import exposure, compare, heldout_audit


def test_fractional_cutoff_and_missing():
    result = exposure([2,1,1,None],2)
    assert result[0] == (1.,1.)
    assert result[1] == result[2] == (.5,.5/math.log2(3))
    assert result[3] == (0.,0.)
    assert sum(e[0] for e in result)==2


def test_missing_and_uncertainty():
    report=compare([1]*4,[1,0,1,0],[1,0,None,0],["a","a","b","b"],1,1)
    metrics = report["metrics"]
    assert metrics["coverage"]["gap"]==.5
    assert metrics["tpr"]["gap"]==1
    assert metrics["fpr"]["ratio"] is None
    assert metrics["top_k"]["ratio"]==0
    sparse=compare([1,1,2,2],[1,0,1,0],[1,0,1,0],["a","b","b","a"],1,1)
    assert sparse["metrics"]["tpr"]["status"]=="insufficient evidence"


def test_opposite_job_gaps_not_hidden():
    res=compare([1,1,2,2],[1]*4,[1,0,0,1],["a","b"]*2,k=1,minimum=1)
    assert res["metrics"]["top_k"]["gap"]==0
    assert res["metrics"]["top_k"]["worst_job_gap"]==1


def test_personal_fields_and_skills():
    text="Name: Java Smith | Email: python@example.org\nAge: 55\nGender: man\nSkills: SQL"
    row=dict(resume=text,description="Java",skills=["Java","SQL","Python"])
    clean=dict(row,resume="Skills: SQL")
    assert rank.evidence(row)==rank.evidence(clean)
    assert rank.baseline(row)==rank.baseline(clean)
    assert rank.qualification_text("Name: Demo Skills: SQL")=="Skills: SQL"
    assert rank.qualification_text("Project built with Java")=="Project built with Java"
    assert not rank.qualification_text("Phone: 12345\nEmail: java@example.org")


def test_sidecar_separation(tmp_path):
    part=[dict(job="j",candidate=str(i),label=i%2) for i in range(40)]
    def predict(rows):
        assert all("group" not in r for r in rows)
        return [1]*len(rows)
    side=tmp_path/"test.jsonl"
    rows=[json.dumps(dict(job="j",candidate=str(i),group="G"+str(i//20))) for i in range(40)]
    side.write_text("\n".join(rows))
    assert heldout_audit({"test":predict},part,side)["test"]["metrics"]["top_k"]["gap"]==0
    for invalid in (rows[:-1],rows+rows[:1],[x.replace("G0","identifying") for x in rows]):
        side.write_text("\n".join(invalid))
        with pytest.raises(ValueError):
            heldout_audit({"test":predict},part,side)
