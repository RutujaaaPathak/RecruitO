"""Pure checks of repository analysis on small labelled synthetic files. No network, no database.

The labels were written by hand from what each file does. They measure the analyzer on
these cases only, not on public repositories in general.
"""
from time import perf_counter

import pytest

from app.services import code_analysis as code

PY_API = "from fastapi import FastAPI\nfrom pydantic import BaseModel\napp = FastAPI()\nclass Order(BaseModel):\n    total: float\n@app.post('/orders')\ndef create(order: Order):\n    tax = order.total*0.2\n    if tax > 100:\n        tax = 100\n    return {'tax': tax}\n"
EXPRESS = "const express = require('express');\nconst { Pool } = require('pg');\nconst pool = new Pool();\nconst app = express();\napp.get('/users/:id', async (req, res) => {\n  const r = await pool.query('SELECT id, name FROM users WHERE id = $1', [req.params.id]);\n  if (!r.rows.length) return res.status(404).json({ error: 'missing' });\n  res.json(r.rows[0]);\n});\n"
REACT = "import { useEffect, useState } from 'react';\ntype Item = { id: number; name: string };\nexport function Items({ url }: { url: string }) {\n  const [items, setItems] = useState<Item[]>([]);\n  useEffect(() => { fetch(url).then(r => r.json()).then(setItems); }, [url]);\n  return <ul>{items.map(i => <li key={i.id}>{i.name}</li>)}</ul>;\n}\n"
JAVA = "import org.springframework.web.bind.annotation.*;\n@RestController\npublic class StockController {\n  private final StockService service;\n  public StockController(StockService service) { this.service = service; }\n  @GetMapping(\"/stock/{id}\")\n  public int stock(@PathVariable int id) {\n    if (id < 0) { throw new IllegalArgumentException(\"id\"); }\n    return service.count(id);\n  }\n  public void move(int id) { service.move(id); }\n}\n"
SQL = "CREATE TABLE customers (id int PRIMARY KEY, name text NOT NULL);\nCREATE TABLE orders (id int PRIMARY KEY, customer int REFERENCES customers(id), total numeric);\nWITH t AS (SELECT customer, sum(total) AS s FROM orders GROUP BY customer)\nSELECT c.name, t.s, rank() OVER (ORDER BY t.s DESC) FROM customers c JOIN t ON t.customer = c.id;\n"
RAG = "import faiss\nfrom openai import OpenAI\nfrom sentence_transformers import SentenceTransformer\nmodel = SentenceTransformer('all-MiniLM-L6-v2')\nclient = OpenAI()\ndef chunk_text(text, size=500):\n    return [text[i:i+size] for i in range(0, len(text), size)]\ndef answer(question, index, chunks):\n    vector = model.encode([question])\n    _, ids = index.search(vector, 3)\n    index2 = faiss.IndexFlatIP(384)\n    index2.add(vector)\n    context = [chunks[i] for i in ids[0]]\n    return client.chat.completions.create(model='x', messages=[{'role':'user','content':str(context)+question}])\n"
TORCH = "import torch\nfrom torch import nn\nclass Net(nn.Module):\n    def __init__(self):\n        super().__init__()\n        self.a = nn.Linear(4, 2)\n    def forward(self, x):\n        return self.a(x)\ndef train(loader):\n    net = Net()\n    opt = torch.optim.Adam(net.parameters())\n    for x, y in loader:\n        loss = nn.functional.cross_entropy(net(x), y)\n        opt.zero_grad()\n        loss.backward()\n        opt.step()\n    return net\n"
AUTH = "import bcrypt\nimport jwt\ndef register(password):\n    return bcrypt.hashpw(password.encode(), bcrypt.gensalt())\ndef login(password, stored, key):\n    if not bcrypt.checkpw(password.encode(), stored):\n        raise PermissionError('no')\n    return jwt.encode({'sub': '1'}, key, algorithm='HS256')\n"
PANDAS = "import pandas as pd\ndef clean(path):\n    df = pd.read_csv(path).drop_duplicates()\n    return df.fillna(0)\ndef report(df):\n    return df.groupby('city').agg({'sales':'sum'}).merge(df, on='city')\n"
PIPE = "import requests\nimport psycopg2\ndef extract(url):\n    return requests.get(url, timeout=5).json()\ndef load(rows, dsn):\n    with psycopg2.connect(dsn) as c:\n        cur = c.cursor()\n        for r in rows:\n            cur.execute('INSERT INTO t (id, v) VALUES (%s, %s) ON CONFLICT (id) DO UPDATE SET v = EXCLUDED.v', (r['id'], r['v']))\n"

# file name, source, capabilities really implemented there
CASES = [
    ("api.py",PY_API,{"api","fastapi"}), ("server.js",EXPRESS,{"api","node","database","sql_query"}), ("Items.tsx",REACT,{"frontend","client_data","typescript"}),
    ("StockController.java",JAVA,{"api","oop"}), ("schema.sql",SQL,{"schema","sql_joins","sql_windows","sql_subqueries","sql_query"}),
    ("rag.py",RAG,{"rag","embeddings","vector_db","llm","chunking"}), ("net.py",TORCH,{"deep_learning","training"}), ("auth.py",AUTH,{"auth"}),
    ("sales.py",PANDAS,{"data_cleaning","data_analysis","data_loading"}), ("pipeline.py",PIPE,{"etl","idempotent_load","database","data_loading","sql_query"}),
    # Traps: names, comments, strings, dead code and unused imports are not implementations.
    ("names.py","# trains a transformer with RAG and FastAPI\ntrain_model = 'RandomForestClassifier().fit(X, y)'\nrag_pipeline = 'faiss.search'\n",set()),
    ("unused.py","import torch\nimport sklearn\nimport fastapi\nprint('hello')\n",set()),
    ("stub.py","from fastapi import FastAPI\napp = FastAPI()\n@app.get('/')\ndef root():\n    pass\n",set()),
    ("dead.py","import pandas as pd\nif False:\n    df = pd.read_csv('x').dropna().drop_duplicates()\n",set()),
    ("fake.py","class DataFrame:\n    def dropna(self): return self\n    def fillna(self, x): return self\ndf = DataFrame().dropna().fillna(0)\n",set()),
    ("fixed.py","from flask import Flask\napp = Flask(__name__)\n@app.route('/')\ndef home():\n    return 'ok'\n",set()),
    ("words.js","// express react jwt\nconst text = \"app.get('/x', (req,res) => res.json(1))\";\nconsole.log(text);\n",set()),
    ("select.sql","SELECT 1;\n",set()),
]
GENERIC = {"python","javascript","java","modularity","error_handling","postgres"}       # Broad facts that are not labelled per case.


def implemented(name, source):
    return {f["capability"] for f in code.analyze_file(name,source.encode())["findings"] if f["level"]>=5}-GENERIC


# Written after the rules were fixed and not used to change them.
UNSEEN = [
    ("inventory.py","import sqlite3\n\ndef low_stock(path, limit):\n    con = sqlite3.connect(path)\n    rows = con.execute('SELECT p.name, s.qty FROM stock s JOIN product p ON p.id = s.product WHERE s.qty < ?', (limit,)).fetchall()\n    con.close()\n    return rows\n",{"database","sql_query","sql_joins"}),
    ("app.py","from flask import Flask, request, jsonify\napp = Flask(__name__)\nnotes = {}\n@app.route('/notes', methods=['POST'])\ndef add():\n    body = request.get_json()\n    if not body.get('text'):\n        return jsonify(error='empty'), 400\n    notes[len(notes)] = body['text']\n    return jsonify(id=len(notes)-1), 201\n",{"api"}),
    ("segments.py","from sklearn.cluster import KMeans\nfrom sklearn.preprocessing import StandardScaler\nfrom sklearn.pipeline import make_pipeline\nfrom sklearn.metrics import silhouette_score\ndef segment(X):\n    pipe = make_pipeline(StandardScaler(), KMeans(n_clusters=4))\n    pipe.fit(X)\n    return pipe, silhouette_score(X, pipe[-1].labels_)\n",{"training","features"}),
    ("bank.py","class Account:\n    def __init__(self, owner):\n        self.owner = owner\n        self.balance = 0\n    def deposit(self, amount):\n        if amount <= 0:\n            raise ValueError('amount')\n        self.balance += amount\n    def withdraw(self, amount):\n        if amount > self.balance:\n            raise ValueError('funds')\n        self.balance -= amount\n",{"oop"}),
    ("plots.py","import matplotlib.pyplot as plt\nimport pandas as pd\ndef draw(path):\n    df = pd.read_csv(path)\n    monthly = df.groupby('month').sum()\n    plt.bar(monthly.index, monthly.total)\n    plt.savefig('out.png')\n",{"visualization","data_loading"}),
    ("Login.jsx","import React, { useState } from 'react';\nexport default function Login({ onSubmit }) {\n  const [name, setName] = useState('');\n  return <form onSubmit={() => onSubmit(name)}><input value={name} onChange={e => setName(e.target.value)} /></form>;\n}\n",{"frontend"}),
    ("auth.ts","import jwt from 'jsonwebtoken';\nimport bcrypt from 'bcrypt';\nexport async function login(password: string, hash: string, key: string): Promise<string> {\n  if (!(await bcrypt.compare(password, hash))) throw new Error('denied');\n  return jwt.sign({ ok: true }, key);\n}\nexport const read = (token: string, key: string) => jwt.verify(token, key);\n",{"auth","typescript"}),
    ("Repo.java","import java.sql.*;\npublic class Repo {\n  private Connection c;\n  public Repo(Connection c) { this.c = c; }\n  public int count() throws SQLException {\n    PreparedStatement s = c.prepareStatement(\"SELECT count(*) FROM items\");\n    ResultSet r = s.executeQuery(); r.next(); return r.getInt(1);\n  }\n  public void close() throws SQLException { c.close(); }\n}\n",{"oop","database","sql_query"}),
    ("dag.py","from airflow import DAG\nfrom airflow.operators.python import PythonOperator\nwith DAG('daily') as dag:\n    a = PythonOperator(task_id='a', python_callable=print)\n    b = PythonOperator(task_id='b', python_callable=print)\n    a >> b\n",{"orchestration"}),
    ("comment.py","# df.groupby('x').agg('sum').merge(other)\n\"\"\"uses torch and jwt.encode\"\"\"\nprint(1)\n",set()),
    ("own.py","def fit(x):\n    return x\ndef groupby(x):\n    return x\nfit(groupby([1]))\n",set()),
    ("todo.js","import express from 'express';\n// TODO add routes\nconsole.log('soon');\n",set()),
    ("Static.jsx","export default function Logo() {\n  return <b>Logo</b>;\n}\n",set()),
]


@pytest.mark.parametrize("name,cases",[("tuned",CASES),("unseen",UNSEEN)])
def test_detection_quality(name, cases):
    start = perf_counter()
    tp = fp = fn = negatives = wrong = 0
    errors = []
    for file,source,truth in cases:
        found = implemented(file,source)
        tp, fp, fn = tp+len(found&truth), fp+len(found-truth), fn+len(truth-found)
        if not truth:
            negatives += 1
            wrong += bool(found)
        if found!=truth:
            errors.append((file,"extra",sorted(found-truth),"missed",sorted(truth-found)))
    p, r = tp/(tp+fp), tp/(tp+fn)
    print(f"\nPROJECTS detection {name} cases={len(cases)} labels={tp+fn} precision={p:.3f} recall={r:.3f} f1={2*p*r/(p+r):.3f} trap_false_positive_rate={wrong}/{negatives} ms={1000*(perf_counter()-start):.0f}",errors)
    assert p>=(.9 if name=="tuned" else .8) and r>=(.9 if name=="tuned" else .75) and wrong==0


def test_levels_and_tests():
    files = {"README.md":"# X\nUses Docker and PyTorch.","requirements.txt":"torch\nredis\n","src/api.py":PY_API,
             "tests/test_api.py":"from src.api import create, Order\ndef test_tax():\n    assert create(Order(total=10))['tax'] == 2\n"}
    r = code.combine({p:code.analyze_file(p,s.encode()) for p,s in files.items()})
    assert {k:r["capabilities"][k]["level"] for k in ("docker","deep_learning","api","testing")}=={"docker":1,"deep_learning":2,"api":6,"testing":5}
    assert r["unused"]==["redis","torch"] and r["tests"]==1 and r["tested_files"]==1
    # A test file does not make its own contents a feature.
    r = code.combine({"tests/test_x.py":code.analyze_file("tests/test_x.py",(PANDAS+"def test_a():\n    assert 1\n").encode())})
    assert r["capabilities"]["data_cleaning"]["level"]==4


def test_untrusted_input():
    for name,raw in (("a.py",b"\xff\xfe\x00bad"),("a.py",b"def broken(:\n"),("a.py",b"("*5000),("a.py",b"x = "+b"-"*20000+b"1"),("a.js",b"{{{{"*3000),("a.ipynb",b"[]"),("a.ipynb",b'{"cells":[{"cell_type":"code","source":5}]}'),
                     ("package.json",b"[1]"),("pyproject.toml",b"= ="),("a.yml",b"a: &a [x]\nb: "+b"*a "*50),("A.java",b"class {"),("a.sql",b"SELECT "+b"("*4000),("requirements.txt",b"\x00")):
        data = code.analyze_file(name,raw)
        assert isinstance(data["findings"],list) and not [f for f in data["findings"] if f["level"]>5],name
    start = perf_counter()
    code.analyze_file("deep.py",("x = "+"["*90+"]"*90+"\n").encode()*200)
    assert perf_counter()-start<5
    for path in ("../x.py","/etc/x.py","a/.env","config/credentials.json","id_rsa","k.pem","node_modules/a.js","dist/app.js","package-lock.json","app.min.js","photo.png",".env.local"):
        assert code.excluded(path,10),path
    assert code.excluded("src/app.py",300_000)=="too large" and code.excluded("src/app.py",10) is None
    keep,skipped = code.select([dict(path=f"m{i}.py",size=30_000,sha="x") for i in range(900)])
    assert len(keep)<=code.MAX_FILES and sum(f["size"] for f in keep)<=code.MAX_TOTAL and skipped["over the analysis limit"]==900-len(keep)


def test_secrets_and_redaction():
    key = "AKIA"+"ABCDEFGHIJKLMNOP"
    found = code.analyze_file("a.py",f"k = '{key}'\n".encode())
    assert found["secret"] and found["issues"][0]["kind"]=="secret" and key not in str(found)
    assert key not in code.redact(f"x {key} me@site.org") and "me@site.org" not in code.redact("me@site.org")
    assert not code.analyze_file("tests/test_a.py",b"password = 'correct-horse'\n").get("secret")
    assert not code.analyze_file("a.py",b"password = os.environ['PASSWORD']\n").get("secret")


def test_issues():
    kinds = lambda name,s: {i["kind"] for i in code.analyze_file(name,s.encode())["issues"]}
    assert "sql_injection" in kinds("a.py","import sqlite3\nc = sqlite3.connect('x')\nc.execute(f\"SELECT * FROM users WHERE name = '{n}'\")\n")
    assert "sql_injection" not in kinds("a.py","import sqlite3\nc = sqlite3.connect('x')\nc.execute('SELECT * FROM users WHERE name = ?', (n,))\n")
    assert "dynamic_code" in kinds("a.py","eval(input())\n")
    assert "possible_leakage" in kinds("a.py","from sklearn.preprocessing import StandardScaler\nfrom sklearn.model_selection import train_test_split\ndef f(X):\n    X = StandardScaler().fit_transform(X)\n    return train_test_split(X)\n")
    assert "swallowed_error" in kinds("a.py","try:\n    x()\nexcept Exception:\n    pass\n")


def test_client_is_read_only(monkeypatch):
    """The client has no way to write, follows no other host and never sends its token to the archive host."""
    import ast
    from pathlib import Path
    import httpx
    from app.services import github_client as g
    tree = ast.parse(Path(g.__file__).read_text(encoding="utf8"))
    used = {n.attr for n in ast.walk(tree) if isinstance(n,ast.Attribute) and isinstance(n.value,ast.Attribute) and n.value.attr=="client"}
    assert used=={"get","stream","close"}
    monkeypatch.setenv("GITHUB_TOKEN","synthetic-token")
    seen = []
    def answer(r):
        seen.append((r.url.host,r.headers.get("authorization")))
        if "tarball" in r.url.path:
            return httpx.Response(302,headers={"location":"https://evil.example/x"})
        if r.url.path=="/users/moved":
            return httpx.Response(301,headers={"location":"https://evil.example"})
        return httpx.Response(429,headers={"retry-after":"30"}) if r.url.path=="/users/busy" else httpx.Response(200,json={"login":"x"})
    monkeypatch.setattr(g,"transport",httpx.MockTransport(answer))
    with g.GitHub() as hub:
        assert hub.user("fine")=={"login":"x"}
        for call in (lambda:hub.archive("a/b","c",{}),lambda:hub.user("moved"),lambda:hub.user("busy"),lambda:hub.json("//evil.example"),lambda:hub.json("/repos/../x"),lambda:hub.user("a/b")):
            with pytest.raises(g.GitHubError):
                call()
    assert {h for h,_ in seen}=={"api.github.com"} and all(a=="Bearer synthetic-token" for _,a in seen)


# question start: (correct in other words, wrong, about something else)
VIVA = {
    "How does {where} separate":("The test rows are kept unseen while the model and preprocessing are fitted. Otherwise leakage makes the test score look better than real performance.",
        "The model and preprocessing are fitted on all rows including the test data, and leakage does not change the test score."),
    "How would you tune":("I pick hyperparameters with validation data, not with the test data. If I tuned on the test set again and again, its score would be too optimistic.",
        "Hyperparameters should be chosen with the test data because repeated tuning on the test set keeps its score honest."),
    "Why did you choose the evaluation metric":("Our metric reflects the cost of the different kinds of errors. Accuracy is misleading because one class is rare.",
        "Accuracy is never misleading, even when one class is rare, so the metric does not depend on the cost of errors."),
    "Explain how a request":("The endpoint first validates the input before doing any work. Bad input gets a clear client error instead of failing later in the code.",
        "The endpoint does all of the work first and never validates the input, so there is no client error."),
    "What must happen in one transaction":("Within a transaction all of the changes succeed together or fail together. Without a transaction a failure could leave partial data behind.",
        "A transaction makes only one change at a time, and a failure without a transaction never leaves partial data."),
    "The query in":("I read the execution plan to see whether the database scans the whole table. An index makes the reads faster, but writes become slower.",
        "An index speeds up writes and makes reads slower, so the execution plan does not matter."),
    "How does {where} protect":("Passwords are stored as salted hashes, never as plain text. The slow hash makes stolen password data harder to crack.",
        "Passwords are stored as plain text because a slow hash makes stolen password data easier to crack."),
    "What does the test in":("A test only proves the behaviour of the cases it covers. Boundary cases and failure cases often reveal more than normal input.",
        "A test proves that all behaviour is correct, even for cases that it does not cover."),
}
OFF = "I enjoyed working on the colours of the start page because my friends liked the logo. We chose blue instead of red."


def test_viva_grading():
    """The real local grader on hand-written answers. Skipped when its model is not installed."""
    from app.services import viva
    from app.services.viva_bank import QUESTIONS
    scores = {"correct":[],"wrong":[],"unrelated":[]}
    for start,(good,wrong) in VIVA.items():
        q = next(q for q in QUESTIONS if q["question"].startswith(start))
        item = dict(guide=dict(points=q["points"]),source=None)
        for kind,text in (("correct",good),("wrong",wrong),("unrelated",OFF)):
            e = viva.grade(item,text)
            if e["score"] is None:
                pytest.skip("The local grading model is not installed")
            scores[kind].append(e["score"])
            if kind=="unrelated":
                assert e["score"]==0 and not any(c["state"]=="Shown" for c in e["criteria"]),e
    print("PROJECTS viva grading",{k:dict(mean=round(sum(v)/len(v),2),values=v) for k,v in scores.items()})
    assert all(g>w for g,w in zip(scores["correct"],scores["wrong"])),scores
