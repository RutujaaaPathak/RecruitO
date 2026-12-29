"""Run from backend after similarity_external.py, passing its output directory."""
import sys,csv,collections
sys.path.insert(0,"tests")
from similarity_external import *
from similarity_external_score import renamed
from app.services.code_similarity import *
corpus=freeze()
stats=Counter()
out=[]
for repo,files in corpus.items():
 for (task,lang),(s,path,sha) in files.items():
    alt=renamed(lang,s)
    f,g=parse(lang,s),parse(lang,alt)
    if task==102 and lang!='cpp' or task==215 and lang=='python' and repo.startswith('walk'):
        print(task,lang,repo,f.size, 'nested',f.nested, re.findall(r'\b(?:deque|Queue|ArrayDeque|LinkedList|poll|offer|popleft|append|heappush|heappop|heapify|left|right|add|remove|for|while|PriorityQueue)\b',s)[:28])
    exact=analyze([Submission(i,lang,s,'same') for i in range(4)])
    count=len(re.findall(r'\bclass\s+Solution\b',s))
    stats[lang,count>1,bool(exact['clusters']),f.signature==g.signature]+=1
    out.append(dict(task=task,language=lang,repo=repo,tokens=f.size,exact_group=int(bool(exact['clusters'])),alias_equal=int(f.signature==g.signature),solution_classes=count))
print(stats)
with open("%s/diagnostics.csv"%sys.argv[1],"x",newline="") as h:
 w=csv.DictWriter(h,fieldnames=out[0]);w.writeheader();w.writerows(out)
import sys,csv
sys.path.insert(0,"tests")
from similarity_external import freeze
from app.services.code_similarity import *
out=[]
for repo,files in corpus.items():
 for (task,lang),(src,path,sha) in files.items():
    buf=src.encode()
    stack=[Parser(GRAMMARS[lang]).parse(buf).root_node]
    names={}; changes=[]; untouched=set()
    while stack:
        node=stack.pop()
        if node.type.endswith("identifier") and not node.child_count:
            if node.type!="identifier":
                untouched.add(node.text)
            else:
                names.setdefault(node.text,f"symbol_{len(names)}".encode())
                changes.append((node.start_byte,node.end_byte,node.text))
        else:
            stack.extend(node.children)
    for a,b,tok in sorted(changes,reverse=True):
        if tok not in untouched:
            buf=buf[:a]+names[tok]+buf[b:]
    alt=buf.decode()
    g=analyze([Submission(i,lang,s,'same') for i,s in enumerate([src,alt,"\n"+src,"\n"+alt])])
    out.append(dict(task=task,language=lang,repo=repo,changed=int(src!=alt),detected=int(bool(g['clusters']))))
print(Counter((r['language'],r['changed'],r['detected']) for r in out))
with open("%s/alias_check.csv"%sys.argv[1],"x",newline="") as h:
 w=csv.DictWriter(h,fieldnames=out[0]);w.writeheader();w.writerows(out)
