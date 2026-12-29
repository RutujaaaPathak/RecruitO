# RecruitO ranking — tie expectations, repeatability and signed release checks
import json
import itertools

import numpy as np
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as ser
from sklearn.metrics import ndcg_score

from app.services import ranking as rank, ranking_provenance as proof
from train_ranking import metrics, canonical, train
from approve_ranking import approve


def test_exact_tie_averages():
    labels = [0,0,1,0,1,0,0,0,0,1,0,1]
    scores = [4,4,4,3,3,3,2,2,1,1,1,0]
    rows = [dict(job="a",candidate=str(i),label=v) for i,v in enumerate(labels)]
    observed = metrics(rows,scores)
    blocks = [labels[:3],labels[3:6],labels[6:8],labels[8:11],labels[-1:]]
    values = []
    for perm in itertools.product(*(set(itertools.permutations(b)) for b in blocks)):
        y = sum(perm,())
        dcg = [ndcg_score([y],[np.arange(12,0,-1)],k=k) for k in (5,10)]
        values.append(dcg+[sum(y[:5])/5,sum(y[:10])/sum(y),1/(1+y.index(1))])
    assert list(observed.values()) == np.mean(values,axis=0).round(5).tolist()
    assert metrics(rows[::-1],scores[::-1]) == observed


def test_precision_and_competition_rank(monkeypatch):
    fake = [dict(application_id=i,name="x") for i in [3,1,2]]
    monkeypatch.setattr(rank,"features",lambda rows:[{"values":[0]*5} for _ in rows])
    monkeypatch.setattr(rank,"predict",lambda m,x:(np.array([1,1+4.44e-16,0.999999]),np.zeros((3,5))))
    items,*_ = rank.rank(fake,lambda:({"kind":"lightgbm"},"v"))
    assert [(i["application_id"],i["rank"]) for i in items] == [(1,1),(3,1),(2,3)]
    assert items[0]["score"] == items[1]["score"]


def test_independent_aliases():
    rows = [dict(job=str(j),candidate=str(i),label=i%2,resume=str(i),split="train")
            for j in range(2) for i in range(10)]
    renamed = [dict(x,candidate=str(40-int(x["candidate"])),job=str(20-int(x["job"]))) for x in rows[::-1]]
    assert [x["resume"] for x in canonical(rows)] == [x["resume"] for x in canonical(renamed)]


def test_provenance(tmp_path,monkeypatch):
    def provision(role):
        key = Ed25519PrivateKey.generate()
        pub = tmp_path/(role+".pub")
        pub.write_bytes(key.public_key().public_bytes(ser.Encoding.PEM,ser.PublicFormat.SubjectPublicKeyInfo))
        monkeypatch.setenv("RECRUITO_"+role+"_PUBLIC_KEY",str(pub))
        path = tmp_path/role
        path.write_bytes(key.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,ser.NoEncryption()))
        return path

    reviews, release = provision("REVIEWS"), provision("RELEASE")
    dataset = tmp_path/"review.jsonl"
    data = b'{"label":1}\n'
    dataset.write_bytes(data)
    with pytest.raises(FileNotFoundError):
        train(dataset,tmp_path,"reviewed")
    with pytest.raises(ValueError):
        train([],tmp_path,"reviewed")
    sidecar = tmp_path/"review.jsonl.proof.json"
    sidecar.write_text(json.dumps(proof.attest(data,proof.private(release))))
    with pytest.raises(ValueError):
        proof.reviewed_file(dataset)
    signature = proof.attest(data,proof.private(reviews))
    sidecar.write_text(json.dumps(signature))
    dataset.write_bytes(data+b" ")
    with pytest.raises(ValueError):
        train(dataset,tmp_path,"reviewed")
    dataset.write_bytes(data)
    payload = dict(features=rank.FEATURES,kind="logistic",schema=rank.SCHEMA,
                   source="reviewed",reviews=signature,coef=[1]*5,median=[0]*5,intercept=0)
    path = tmp_path/"model"
    version = rank.fingerprint(payload)
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        rank.load_model(path,version)
    with pytest.raises(ValueError):
        approve(path,dataset,version,reviews)
    approve(path,dataset,version,release)
    assert rank.load_model(path,version)["kind"]=="logistic"
    changed = dict(payload,intercept=2)
    path.write_text(json.dumps(changed))
    with pytest.raises(ValueError):
        rank.load_model(path,rank.fingerprint(changed))
    path.write_text(json.dumps(payload))
    (tmp_path/"model.approval").write_bytes(b"revoked")
    with pytest.raises(ValueError):
        rank.load_model(path,version)
