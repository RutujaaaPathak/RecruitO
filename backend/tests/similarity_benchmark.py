"""Run from backend with PYTHONPATH=. and offline MiniLM. Synthetic fixtures only."""
import os, csv, re, sys
from pathlib import Path
from collections import Counter
from itertools import combinations
from time import perf_counter
from app.services.code_similarity import Submission, analyze, parse, dice, published, VERSION

LANG = ["python","java","cpp"]
# Array length n >= 1. Return sum of squared lengths of all maximal
# qualifying runs (or other finalization as below). Small bounded inputs.
def examples(lang, condition, value):
    py = lang=="python"
    def wrap(body):
        if py:
            return "def solve(a, n):\n"+"\n".join("    "+s for s in body.splitlines())
        out = ["int solve(int a[], int n) {"]
        depth = 0
        for s in body.splitlines():
            d = (len(s)-len(s.lstrip()))//4
            while depth>d:
                out.append("    "*depth+"}")
                depth-=1
            s = s.strip().replace(" and "," && ").replace(" or "," || ")
            if s.endswith(":"):
                s = s[:-1].replace("for i in range(n)", "for (int i=0; i<n; ++i)").replace("for k in range(n)", "for (int k=0; k<n; ++k)")
                s = re.sub(r"^(if|while) (.*)",r"\1 (\2)",s)+" {"
                depth+=1
            else:
                if (not d or s.startswith(("bonus =", "x =", "start =", "span ="))) and re.match(r"(length|total|x|i|start|width|result|bonus|p|span|answer|k|run|acc) = ",s):
                    s = "int "+s
                s += ";"
            out.append("    "*(d+1)+s)
        src = "\n".join(out)+"\n}"
        return "class Main { static "+src+" }" if lang=="java" else src
    base = f"""length = 0
total = 0
for i in range(n):
    x = a[i]
    if {condition}:
        length += 1
    else:
        if length > 0:
            total += {value}
        length = 0
if length > 0:
    total += {value}
return total"""
    # Separate designs with a canonical accumulator and a nested run scan.
    direct = condition.replace("x","a[k]")
    canonical = f"""acc = 0
run = 0
for k in range(n):
    if {direct}:
        run += 1
    else:
        if run != 0:
            acc += {value.replace("length","run")}
        run = 0
if run != 0:
    acc += {value.replace("length","run")}
return acc"""
    nested = f"""p = 0
answer = 0
while p < n:
    start = p
    while p < n and ({condition.replace("x","a[p]")}):
        p += 1
    span = p - start
    if span != 0:
        answer += {value.replace("length","span")}
    p += 1
return answer"""
    alternate = f"""result = 0
width = 0
i = n
while i > 0:
    i -= 1
    if {condition.replace("x","a[i]")}:
        width += 1
        continue
    if width > 0:
        result += {value.replace("length","width")}
        width = 0
if width > 0:
    result += {value.replace("length","width")}
return result"""
    src = wrap(base)
    rename = re.sub(r"\b(length|total|x|i|a|n)\b",r"local_\1",src).replace(" = ","=")
    changed = base.replace("for i in range(n):","i = 0\nwhile i < n:").replace("x = a[i]","x = a[i]\n    i += 1")
    modified = base.replace("total += "+value,"bonus = "+value+"\n            total += bonus",1)
    header = "\n".join(wrap("return n + "+str(j)).replace("solve","util"+str(j)).replace("Main","Tool"+str(j)) for j in range(10))
    return dict(original=src,renamed=rename,modified=wrap(modified),
        reordered=wrap(base.replace("length = 0\ntotal = 0","total = 0\nlength = 0")),
        control=wrap(changed),canonical=wrap(canonical),reverse=wrap(alternate),
        different=wrap(nested),starter=header,short=wrap("return a[0]"))

def fixtures():
    tasks = [("x > 0","length * length"),("x % 2 == 0","length * (length + 1)"),
             ("x >= 2 and x < 9","length * length * length"),
             ("x < -3 or x > 3","length + 1")]
    for task,params in enumerate(tasks):
        sets = {lang:examples(lang,*params) for lang in LANG}
        for lang,d in sets.items():
            a = d["original"]
            for key in ("original","renamed","modified","reordered","control"):
                yield task,lang,lang,key,1,a,d[key],""
            for key in ("canonical","reverse","different"):
                yield task,lang,lang,key,0,a,d[key],""
            h = d["starter"]+"\n"
            for supplied in (True,False):
                yield task,lang,lang,"starter" if supplied else "unknown_template",0,h+a,h+d["different"],h if supplied else ""
            if task==0:
                yield task,lang,lang,"short",1,d["short"],d["short"],""
        for x,y in combinations(LANG,2):
            yield task,x,y,"port",1,sets[x]["original"],sets[y]["original"],""
            yield task,x,y,"cross_control",0,sets[x]["original"],sets[y]["different"],""

def measure(row,v):
    task,x,y,kind,label,a,b,h = row
    f,g = parse(x,a),parse(y,b)
    assert f and g,(task,x,y,kind)
    def keys(lang,z):
        return z.normalized.keys()-published(lang)-(set(parse(lang,h).normalized) if h else set())
    u,w = keys(x,f),keys(y,g)
    norm = round(200*len(u&w)/max(1,len(u)+len(w)))
    ast,tok = dice(f.syntax,g.syntax),dice(f.raw,g.raw)
    emb = round(100*float(v[a]@v[b]))
    blend = round(.55*norm+.30*ast+.15*tok)
    result = analyze([Submission(1,x,a,"p",h),Submission(2,y,b,"p",h)])
    p = next(iter(result["pairs"]),{})
    if p:
        assert p["score"]==blend
    return dict(task=task,language=x if x==y else x+"-"+y,variant=kind,copy=label,
        ast=ast,token=tok,normalized=norm,embedding=emb,blend=blend,
        experimental=round(.75*blend+.25*emb),reported=p.get("score",""),
        priority=int(p.get("priority",False)),context=int(bool(p)))

def main():
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1")
    from sentence_transformers import SentenceTransformer
    import torch
    torch.set_num_threads(2)
    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2",local_files_only=True,device="cpu")
    cases = list(fixtures())
    sources = list(dict.fromkeys(s for r in cases for s in r[5:7]))
    start = perf_counter()
    vectors = dict(zip(sources,model.encode(sources,normalize_embeddings=True,show_progress_bar=False)))
    print(len(sources),"sources",round(perf_counter()-start,3),"seconds",model.max_seq_length,"token limit")
    rows = [measure(r,vectors) for r in cases]
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=False)
    with (root/"pairs.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    with (root/"metrics.md").open("w") as f:
        def log(*args):
            print(*args,file=f)
        log("# Synthetic diagnostic results",VERSION)
        log("\nTP, FP, TN, FN are counts. P, R, F1, false positive and negative rates are percentages. NA means undefined. Context includes any reported pair. Priority is the deployed review rule. Other rows use 65 as a diagnostic cutoff.\n")
        def rate(a,b):
            return f"{100*a/b:.1f}" if b else "NA"
        for group in ["same",*LANG,"cross","python-java","python-cpp","java-cpp","all"]:
            sub = [r for r in rows if group in ("all",r["language"],"cross" if "-" in r["language"] else "same")]
            log("\n##",group,len(sub),"pairs\n")
            log("|Method|TP|FP|TN|FN|P|R|F1|FPR|FNR|\n|---|---|---|---|---|---|---|---|---|---|")
            for method in ("ast","token","normalized","embedding","blend","experimental","context","priority"):
                c = Counter((r["copy"],r[method]>=(1 if method in ("context","priority") else 65)) for r in sub)
                t,b,n,m = c[1,True],c[0,True],c[0,False],c[1,False]
                log(f"|{method}|{t}|{b}|{n}|{m}|{rate(t,t+b)}|{rate(t,t+m)}|{rate(2*t,2*t+b+m)}|{rate(b,b+n)}|{rate(m,m+t)}|")
        log("\n## Review priority counts by variant\n")
        for kind in dict.fromkeys(r["variant"] for r in rows):
            sub = [r for r in rows if r["variant"]==kind]
            log("-",kind,sum(r["priority"] for r in sub),"/",len(sub),"label",sub[0]["copy"])
        log("\n## Reported index and positive labels\n")
        for lo,hi in [(0,49),(50,64),(65,79),(80,89),(90,99),(100,100)]:
            sub=[r for r in rows if r["reported"]!="" and lo<=r["reported"]<=hi]
            log("-",lo,"to",hi,sum(r["copy"] for r in sub),"/",len(sub))
if __name__=="__main__":
    main()
