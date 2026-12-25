"""Pair and cohort checks for similarity_external.py. Does not access the database."""
import csv
from collections import Counter
from itertools import combinations
import hashlib
import json
from pathlib import Path
from app.services import code_similarity as engine


def renamed(lang, source):
    # Lexical robustness probe, not a claim that rewritten programs compile.
    buf = source.encode()
    stack = [engine.Parser(engine.GRAMMARS[lang]).parse(buf).root_node]
    changes = []
    names = {}
    while stack:
        node = stack.pop()
        if node.type == "identifier" and not node.child_count:
            replacement = names.setdefault(node.text, f"symbol_{len(names)}".encode())
            changes.append((node.start_byte,node.end_byte,replacement))
        else:
            stack.extend(node.children)
    for a,b,v in sorted(changes,reverse=True):
        buf = buf[:a]+v+buf[b:]
    return buf.decode()


def score(corpus,tasks,languages,repos,root):
    assert engine.VERSION in ("syntax-4", "syntax-5", "syntax-6", "syntax-7")
    root.mkdir(exist_ok=False)
    manifest, pairs, groups = [],[],[]
    for task in tasks:
        for lang in languages.values():
            sources = {}
            for repo,files in corpus.items():
                code,path,sha = files.get((task,lang),("","",""))
                manifest.append(dict(task=task,language=lang,repo=repo,commit=repos[repo],
                                     path=path,blob=sha,missing=int(not code)))
                if code:
                    sources[repo] = code

            def scan(codes):
                return engine.analyze([engine.Submission(i,lang,s,str(task)) for i,s in enumerate(codes)])

            def record(kind,left,right,a,b):
                result = scan([a,b])
                p = next(iter(result["pairs"]),{})
                pairs.append(dict(task=task,language=lang,kind=kind,left=left,right=right,
                    identical_text=int(a.strip()==b.strip()),eligible=result["possible"],
                    exclusions=str(result["excluded"]),reported=int(bool(p)),score=p.get("score",""),
                    priority=int(p.get("priority",False)),helper=int(p.get("helper_only",False))))
            for first,second in combinations(sources,2):
                record("control",first,second,sources[first],sources[second])
            if len(sources)==3:
                r = scan(list(sources.values()))
                groups.append(dict(task=task,language=lang,kind="control",clusters=len(r["clusters"]),
                    priorities=sum(p["priority"] for p in r["pairs"]),repo="all"))
            for repo,src in sources.items():
                alt = renamed(lang,src)
                extra = {"java":"class Extra { static int clamp(int x) { return x < 0 ? 0 : x; } }",
                         "cpp":"int clampExtra(int x) { return x < 0 ? 0 : x; }",
                         "python":"def extra_clamp(x):\n    return max(0, x)"}[lang]
                for kind,s in [("exact",src),("rename",alt),("extended",alt+"\n"+extra+"\n")]:
                    record(kind,repo,repo,src,s)
                r = scan([src,alt,"\n"+src,"\n\n"+alt])
                groups.append(dict(task=task,language=lang,kind="derived",
                    clusters=int(any(len(c["assignments"])==4 for c in r["clusters"])),
                    priorities=sum(p["priority"] for p in r["pairs"]),repo=repo))
    for name,rows in [("sources",manifest),("pairs",pairs),("groups",groups)]:
        with (root/(name+".csv")).open("x",encoding="utf-8",newline="") as f:
            writer = csv.DictWriter(f,fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    lines = ["# External static benchmark • "+engine.VERSION,"",
        "Control labels are provisional. Priority is the endpoint. Skips count as no flag.",
        "P, R, F1, FPR and FNR are percentages. NA denotes a zero denominator.","",
        "|Language|Variant|TP|FP|TN|FN|P|R|F1|FPR|FNR|Eligible positives|Eligible controls|",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    def pct(a,b):
        return f"{100*a/b:.1f}" if b else "NA"
    for lang in ["all",*languages.values()]:
        subset = [r for r in pairs if lang=="all" or r["language"]==lang]
        controls = [r for r in subset if r["kind"]=="control"]
        for kind in ("all","exact","rename","extended"):
            pos = [r for r in subset if r["kind"]!="control" and kind in ("all",r["kind"])]
            t,b = [sum(r["priority"] for r in rows) for rows in (pos,controls)]
            m,n = len(pos)-t,len(controls)-b
            lines.append("|"+"|".join(map(str,[lang,kind,t,b,n,m,pct(t,t+b),pct(t,t+m),
                pct(2*t,2*t+b+m),pct(b,b+n),pct(m,m+t),sum(r["eligible"] for r in pos),
                sum(r["eligible"] for r in controls)]))+"|")
    for kind in ("control","derived"):
        rows = [r for r in groups if r["kind"]==kind]
        lines.append(f"\n{kind} clusters detected in {sum(r['clusters'] for r in rows)} of {len(rows)} cohorts.")
    lines.append("\nDetector SHA256 "+hashlib.sha256(Path(engine.__file__).read_bytes()).hexdigest())
    print("\n".join(lines[:10]+lines[-3:]))
    (root/"metrics.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
