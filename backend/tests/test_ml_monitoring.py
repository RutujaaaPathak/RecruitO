# RecruitO ranking — synthetic files and in-memory usage only.
import json
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as ser
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from app.services import ranking as rank, ranking_provenance as proof, ml_monitoring as ml
from approve_ranking import approve


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    monkeypatch.setenv("RECRUITO_RANK_REPORTS",str(tmp_path))
    monkeypatch.delenv("RECRUITO_RANK_MODEL",raising=False)
    monkeypatch.delenv("RECRUITO_RANK_SHA256",raising=False)
    with Session(create_engine("sqlite://")) as db:
        db.execute(text("CREATE TABLE ranking_history (id INTEGER,job_id INTEGER, application_id INTEGER, score FLOAT, model TEXT, version TEXT, created_at DATETIME,run_id TEXT)"))
        from app import models
        models.AdminSettings.__table__.create(db.connection())
        yield lambda: ml.monitor(db)


def report():
    result = {name:dict(ndcg5=.52,stable=True,ms_pair=2) for name in ml.MODELS}
    return dict(source="synthetic",schema=rank.SCHEMA,versions={},
                counts=dict(train=100,validation=30,test=20),
                results=dict(validation=result,test=result))


def test_empty_and_invalid_reports(tmp_path,dashboard):
    assert dashboard()["reports"]==[]
    (tmp_path/"x.report.json").write_text("broken")
    (tmp_path/"y.report.json").write_text(json.dumps(report()))
    result=dashboard()
    assert result["skipped"]==2 and not result["reports"]


def test_aggregate_fields_only(tmp_path,dashboard):
    doc=report()
    doc["audit"]={"ATS":{"missing":{"changed":2,"axes":{"age":{"k":5,
        "metrics":{"coverage":{"gap":.1,"ratio":.9,"rates":{"SECRET":.9}}}}}}}}
    doc["reviews"]={"signature":"SECRET"}
    doc["results"]["test"]["ATS"]["raw"]="SECRET"
    (tmp_path/(rank.fingerprint(doc)+".report.json")).write_text(json.dumps(doc))
    result=dashboard()
    assert "SECRET" not in json.dumps(result)
    run=result["reports"][0]
    assert run["fairness"]["ATS"]["missing"]["axes"]["age"]["metrics"]["coverage"]["gap"]==.1
    assert run["models"]["logistic"]["status"]=="Synthetic only"


def test_signed_and_revoked(tmp_path,monkeypatch,dashboard):
    def provision(role):
        key = Ed25519PrivateKey.generate()
        pub = tmp_path/(role+".pub")
        pub.write_bytes(key.public_key().public_bytes(ser.Encoding.PEM,ser.PublicFormat.SubjectPublicKeyInfo))
        monkeypatch.setenv("RECRUITO_"+role+"_PUBLIC_KEY",str(pub))
        path = tmp_path/role
        path.write_bytes(key.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,ser.NoEncryption()))
        return path

    reviews, release = provision("REVIEWS"), provision("RELEASE")
    dataset=tmp_path/"pairs"
    dataset.write_bytes(b'{"label":1}\n')
    signature=proof.attest(dataset.read_bytes(),proof.private(reviews))
    (tmp_path/"pairs.proof.json").write_text(json.dumps(signature))
    payload=dict(features=rank.FEATURES,kind="logistic",schema=rank.SCHEMA,source="reviewed",
                 reviews=signature,coef=[1]*5,median=[0]*5,intercept=0)
    digest=rank.fingerprint(payload)
    artifact=tmp_path/(digest+".json")
    artifact.write_text(json.dumps(payload))
    doc=dict(report(),source="reviewed",reviews=signature,versions={"logistic":digest})
    (tmp_path/(rank.fingerprint(doc)+".report.json")).write_text(json.dumps(doc))
    def status():
        return dashboard()["reports"][0]["models"]["logistic"]["status"]
    assert status()=="No approval"
    approve(artifact,dataset,digest,release)
    assert status()=="Approved"
    monkeypatch.setenv("RECRUITO_RANK_MODEL",str(artifact))
    monkeypatch.setenv("RECRUITO_RANK_SHA256",digest)
    assert status()=="Approved · active" and dashboard()["active"]["model"]=="logistic"
    (tmp_path/(digest+".json.approval")).write_bytes(b"revoked")
    assert status()=="Unverified" and dashboard()["active"]["model"]=="ATS"
    assert dashboard()["active"]["status"]=="Verification failed"
