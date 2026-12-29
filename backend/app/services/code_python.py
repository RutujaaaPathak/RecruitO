"""Python evidence from the syntax tree. Code is parsed, never imported or run.

Names are resolved to the library they came from, so `df.dropna()` counts only when
df can be traced to pandas (or carries a pandas-only method in a file that uses it).
"""
import ast
import re
from collections import defaultdict

from app.services import code_sql

CLEAN = set("dropna fillna drop_duplicates interpolate isna isnull notna to_datetime to_numeric clip".split())
COMBINE = set("groupby agg aggregate merge join pivot_table pivot melt resample rolling crosstab concat value_counts corr describe transform cumsum".split())
# Methods specific enough to trust on a parameter whose origin is unknown.
FRAME_ONLY = CLEAN | set("groupby merge pivot_table value_counts resample rolling iterrows sort_values reset_index set_index".split()) - {"clip"}
LOAD = set("read_csv read_parquet read_excel read_json read_sql read_sql_query load_dataset read_feather".split())
MODEL_MODULES = set("linear_model ensemble tree svm neighbors naive_bayes cluster neural_network discriminant_analysis gaussian_process".split())
BOOSTERS = {"xgboost","lightgbm","catboost"}
METHODS = {"get","post","put","patch","delete","route","websocket","api_route"}
LLM = {"openai","anthropic","ollama","google","litellm"}
IMPORTS = {     # Library root: the capability its use belongs to.
    "pandas":"data_analysis","polars":"data_analysis","numpy":"arrays","matplotlib":"visualization","seaborn":"visualization",
    "plotly":"visualization","sklearn":"training","xgboost":"training","lightgbm":"training","catboost":"training","torch":"deep_learning",
    "tensorflow":"deep_learning","keras":"deep_learning","nltk":"text_processing","spacy":"text_processing","transformers":"text_processing",
    "sentence_transformers":"embeddings","faiss":"vector_db","chromadb":"vector_db","pgvector":"vector_db","qdrant_client":"vector_db",
    "pinecone":"vector_db","openai":"llm","anthropic":"llm","ollama":"llm","langchain":"rag","llama_index":"rag","fastapi":"api",
    "flask":"api","django":"api","sqlalchemy":"database","psycopg2":"database","psycopg":"database","sqlite3":"database","pymongo":"database",
    "asyncpg":"database","pyspark":"spark","airflow":"orchestration","prefect":"orchestration","dagster":"orchestration","jwt":"auth","jose":"auth",
    "passlib":"auth","bcrypt":"auth","pytest":"testing","unittest":"testing","prometheus_client":"monitoring","opentelemetry":"monitoring",
}


def real(body):
    """Whether a function body does something beyond a placeholder."""
    rest = [s for s in body if not (isinstance(s,ast.Expr) and isinstance(s.value,ast.Constant)) and not isinstance(s,ast.Pass)]
    if not rest or all(isinstance(s,ast.Raise) and "NotImplemented" in ast.dump(s) for s in rest):
        return False
    return True


def complexity(node):
    """Cyclomatic complexity: one plus each decision, without nested functions."""
    count, stack = 1, list(ast.iter_child_nodes(node))
    while stack:
        n = stack.pop()
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            continue
        if isinstance(n,(ast.If,ast.For,ast.AsyncFor,ast.While,ast.ExceptHandler,ast.IfExp,ast.comprehension,ast.match_case)):
            count += 1
        elif isinstance(n,ast.BoolOp):
            count += len(n.values)-1
        stack.extend(ast.iter_child_nodes(n))
    return count


class Reader:
    def __init__(self, tree):
        self.imports, self.used, self.calls = {}, set(), []     # calls: (dotted, node, symbol, enclosing function)
        self.functions, self.classes, self.symbols, self.strings, self.handlers = [], [], [], [], []
        self.attributes = {}
        self.block(tree.body,{},None)
        for node in ast.walk(tree):
            if isinstance(node,ast.Name) and isinstance(node.ctx,ast.Load):
                self.used.add(node.id)

    def origin(self, node, env):
        """Dotted path of an expression, following assignments. None when unknown."""
        if isinstance(node,ast.Name):
            return env.get(node.id) or self.imports.get(node.id)
        if isinstance(node,ast.Attribute):
            if isinstance(node.value,ast.Name) and node.value.id=="self":
                return self.attributes.get(node.attr)
            base = self.origin(node.value,env)
            return base and f"{base}.{node.attr}"
        if isinstance(node,ast.Call):
            base = self.origin(node.func,env)
            return base and base[-300:]+"()"
        if isinstance(node,(ast.Subscript,ast.Await,ast.Starred)):
            return self.origin(node.value,env)
        if isinstance(node,ast.BinOp):
            return self.origin(node.left,env) or self.origin(node.right,env)
        if isinstance(node,(ast.List,ast.Tuple)) and node.elts:
            return self.origin(node.elts[0],env)
        return None

    def bind(self, target, value, env):
        if isinstance(target,(ast.Tuple,ast.List)):
            for t in target.elts:
                self.bind(t,value,env)
        elif isinstance(target,ast.Name):
            if value:
                env[target.id] = value
            else:
                env.pop(target.id,None)
        elif isinstance(target,ast.Attribute) and isinstance(target.value,ast.Name) and target.value.id=="self" and value:
            self.attributes[target.attr] = value

    def scan(self, node, env, where):
        """Record the calls and strings of one expression, inner calls first."""
        for child in ast.iter_child_nodes(node):
            if not isinstance(child,ast.stmt):
                self.scan(child,env,where)
        if isinstance(node,ast.Call):
            name = self.origin(node.func,env)
            if not name:
                f = node.func
                name = "?."+f.attr if isinstance(f,ast.Attribute) else f.id if isinstance(f,ast.Name) else "?"
            self.calls.append((name,node,where))
        elif isinstance(node,(ast.Constant,ast.JoinedStr)):
            self.strings.append((node,where))

    def block(self, body, env, where):
        for node in body:
            if isinstance(node,ast.If) and isinstance(node.test,ast.Constant) and not node.test.value:
                continue        # `if False:` never runs.
            if isinstance(node,ast.Import):
                for a in node.names:
                    self.imports[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
                    self.symbols.append((a.name,a.asname or a.name.split(".")[0],node.lineno))
            elif isinstance(node,ast.ImportFrom):
                base = "."*node.level+(node.module or "")
                for a in node.names:
                    self.imports[a.asname or a.name] = f"{base}.{a.name}"
                    self.symbols.append((f"{base}.{a.name}",a.asname or a.name,node.lineno))
            elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
                self.functions.append((node,where))
                for d in node.decorator_list:
                    self.scan(d,env,node)
                inner = dict(env)
                args = node.args
                for a in args.posonlyargs+args.args+args.kwonlyargs:
                    inner.pop(a.arg,None)
                    if a.annotation is not None and (kind := self.origin(a.annotation,env)):
                        inner[a.arg] = kind+"()"
                for d in args.defaults+[d for d in args.kw_defaults if d]:
                    self.scan(d,env,node)
                self.block(node.body,inner,node)
            elif isinstance(node,ast.ClassDef):
                self.classes.append(node)
                outer, self.attributes = self.attributes, {}
                marks = [len(v) for v in (self.calls,self.functions,self.classes,self.symbols,self.strings,self.handlers)]
                self.block(node.body,dict(env),node)        # First pass learns self.* attributes.
                for v,n in zip((self.calls,self.functions,self.classes,self.symbols,self.strings,self.handlers),marks):
                    del v[n:]
                self.block(node.body,dict(env),node)
                self.attributes = outer
            else:
                for child in ast.iter_child_nodes(node):
                    if isinstance(child,ast.expr) or isinstance(child,(ast.withitem,ast.keyword)):
                        self.scan(child,env,where)
                if isinstance(node,ast.Assign):
                    value = self.origin(node.value,env)
                    for t in node.targets:
                        self.bind(t,value,env)
                elif isinstance(node,ast.AnnAssign):
                    self.bind(node.target,(node.value and self.origin(node.value,env)) or self.origin(node.annotation,env),env)
                elif isinstance(node,(ast.For,ast.AsyncFor)):
                    self.bind(node.target,self.origin(node.iter,env),env)
                elif isinstance(node,(ast.With,ast.AsyncWith)):
                    for item in node.items:
                        if item.optional_vars is not None:
                            self.bind(item.optional_vars,self.origin(item.context_expr,env),env)
                if isinstance(node,ast.Try):
                    self.handlers += [(h,where) for h in node.handlers]
                for name in ("body","orelse","finalbody"):
                    self.block(getattr(node,name,None) or [],env,where)
                for h in getattr(node,"handlers",[]):
                    self.block(h.body,env,where)
                for case in getattr(node,"cases",[]):
                    self.block(case.body,env,where)


def text_of(node):
    """Literal text of a string or f-string. Interpolations become a marker."""
    if isinstance(node,ast.Constant):
        return node.value if isinstance(node.value,str) else ""
    if isinstance(node,ast.JoinedStr):
        return "".join(v.value if isinstance(v,ast.Constant) else "__x__" for v in node.values)
    if isinstance(node,ast.BinOp):
        return text_of(node.left)+text_of(node.right)
    if isinstance(node,ast.Call) and node.args:     # text("...") or "...".format()
        return text_of(node.args[0]) or (text_of(node.func.value) if isinstance(node.func,ast.Attribute) else "")
    return ""


def analyze(source, path):
    tree = ast.parse(source)
    r = Reader(tree)
    out, issues = [], []

    def add(capability, level, node, note, symbol=None):
        end = getattr(node,"end_lineno",None) or node.lineno
        out.append(dict(capability=capability,level=level,start=node.lineno,end=min(end,node.lineno+80),
                        symbol=getattr(symbol,"name",None),note=note))

    def issue(kind, node, note):
        issues.append(dict(kind=kind,line=node.lineno,note=note))

    roots = {}
    for dotted,name,line in r.symbols:
        root = dotted.lstrip(".").split(".")[0]
        if not dotted.startswith(".") and root in IMPORTS:
            roots.setdefault(root,[line,False])
            roots[root][1] |= name in r.used
    ops, first, where = defaultdict(set), {}, defaultdict(set)      # Distinct operations per kind.

    def op(kind, name, node, symbol):
        ops[kind].add(name)
        first.setdefault(kind,(node,symbol))
        where[kind].add(symbol)

    loads = []
    for name,node,symbol in r.calls:
        parts = name.replace("()","").split(".")
        root, last = parts[0], parts[-1]
        frame = root in ("pandas","polars") or (root=="?" and last in FRAME_ONLY and ("pandas" in roots or "polars" in roots))
        if frame:
            if last in CLEAN:
                op("clean",last,node,symbol)
            if last in COMBINE:
                op("combine",last,node,symbol)
            op("frame",last,node,symbol)
        if last in LOAD and root in ("pandas","polars","datasets") or root=="sklearn" and "datasets" in parts and last.startswith(("load_","fetch_")) \
                or root in ("requests","httpx") and last in ("get","stream") or root=="csv" and last in ("reader","DictReader") \
                or root in ("torchvision","torch") and ("datasets" in parts or last=="DataLoader") and last[:1].isupper():
            loads.append((node,symbol,last))
        if root=="numpy":
            op("array",last,node,symbol)
        if root in ("matplotlib","seaborn","plotly") and last not in ("show","savefig","figure","subplots","use","set_theme","tight_layout","legend","title","xlabel","ylabel"):
            op("plot",last,node,symbol)
        elif root in ("pandas","?") and last=="plot" and "pandas" in roots:
            op("plot",last,node,symbol)
        if root=="sklearn":
            module = parts[1] if len(parts)>1 else ""
            maker = len(parts)==3 and last[:1].isupper()
            if module in ("preprocessing","impute","feature_selection","decomposition","compose","feature_extraction") or last in ("Pipeline","make_pipeline","ColumnTransformer","make_column_transformer"):
                op("transform",parts[2] if len(parts)>2 else last,node,symbol)
                if module=="feature_extraction":
                    op("text",last,node,symbol)
                if last in ("fit","fit_transform"):
                    op("fit_transform",last,node,symbol)
            if last in ("train_test_split","TimeSeriesSplit","KFold","StratifiedKFold","GroupKFold","GroupShuffleSplit","cross_val_score","cross_validate","GridSearchCV","RandomizedSearchCV"):
                op("split",last,node,symbol)
            if module=="metrics" or last in ("cross_val_score","cross_validate"):
                op("metric",last,node,symbol)
            if maker and (module in MODEL_MODULES or module=="dummy"):
                op("model",last,node,symbol)
                if module=="dummy" or last in ("LinearRegression","LogisticRegression"):
                    op("baseline",last,node,symbol)
        if root in BOOSTERS and last[:1].isupper():
            op("model",last,node,symbol)
        if last=="fit" and (root in {"sklearn"}|BOOSTERS and not {"preprocessing","impute"}&set(parts) or root=="?" and ops["model"]):
            op("fit",name[-60:],node,symbol)
        if last=="train" and root in ("xgboost","lightgbm"):
            op("model",root,node,symbol)
            op("fit",last,node,symbol)
        if root in ("torch","tensorflow","keras"):
            op("deep",last,node,symbol)
            if last in ("fit","backward","compile"):
                op("deep_fit",last,node,symbol)
        elif last=="backward" and "torch" in roots:
            op("deep_fit",last,node,symbol)
        if root in ("nltk","spacy","transformers"):
            op("text",last,node,symbol)
        if root=="sentence_transformers" or last in ("embed_documents","embed_query") or root in LLM and "embeddings" in parts:
            op("embed",last,node,symbol)
            if last in ("encode","embed_documents","embed_query","create"):
                op("embed_run",last,node,symbol)
        if root in ("faiss","chromadb","qdrant_client","pinecone") and last in ("add","search","query","upsert","query_points","similarity_search") \
                or last in ("cosine_distance","l2_distance","max_inner_product"):
            op("vector",last,node,symbol)
        if root in LLM and last in ("create","generate","chat","generate_content","completion","stream","parse") and "embeddings" not in parts:
            op("llm",last,node,symbol)
        if root in ("sqlalchemy","psycopg2","psycopg","sqlite3","pymongo","asyncpg","sqlmodel") or last in ("commit","flush") and "sqlalchemy" in roots:
            op("db",last,node,symbol)
            if last in ("execute","executemany","commit","add","query","insert_one","insert_many","find","find_one","update_one","scalars","fetch","fetchall"):
                op("db_run",last,node,symbol)
        elif last in ("execute","executemany","commit","scalars","add") and root=="?" and {"sqlalchemy","psycopg2","psycopg","sqlite3","asyncpg"}&set(roots):
            op("db_run",last,node,symbol)
        if root in ("psycopg2","psycopg","asyncpg") or root=="sqlalchemy" and last=="create_engine" and node.args and "postgres" in text_of(node.args[0]):
            op("postgres",last,node,symbol)
        if root in ("passlib","bcrypt","argon2") and last in ("hash","verify","hashpw","checkpw") or root=="werkzeug" and "password" in last:
            op("password",last,node,symbol)
        if root in ("jwt","jose") and last in ("encode","decode"):
            op("token",last,node,symbol)
        if root=="fastapi" and last in ("Depends","Security","OAuth2PasswordBearer","HTTPBearer"):
            op("guard",last,node,symbol)
        if root=="pyspark":
            op("spark",last,node,symbol)
        if root in ("airflow","prefect","dagster","apscheduler"):
            op("flow",last,node,symbol)
        if root in ("prometheus_client","opentelemetry") or root=="logging" and last in ("getLogger","info","warning","error","exception"):
            op("log" if root=="logging" else "metrics",last,node,symbol)
        if last in ("execute","executemany","text","read_sql","read_sql_query") and node.args:
            query = text_of(node.args[0])
            facts = code_sql.query(query)
            for key,note in facts.items():
                add(key,5 if key!="sql_query" or len(query)>60 else 4,node,note,symbol)
            if facts:
                op("db_run",last,node,symbol)
                arg = node.args[0]
                if "__x__" in query or isinstance(arg,ast.BinOp) and not all(isinstance(x,ast.Constant) for x in (arg.left,arg.right)) \
                        or isinstance(arg,ast.Call) and isinstance(arg.func,ast.Attribute) and arg.func.attr=="format":
                    issue("sql_injection",node,"SQL text is assembled from variables. Pass values as bound parameters.")
            if re.search(r"on conflict|merge into|insert or (ignore|replace)",query,re.I):
                op("upsert",last,node,symbol)
        if last in ("on_conflict_do_update","on_conflict_do_nothing"):
            op("upsert",last,node,symbol)
        if last in ("eval","exec") and root==last:
            issue("dynamic_code",node,"eval or exec runs text as code. Use a safe parser.")
        if root=="flask" and last=="run" and any(k.arg=="debug" and isinstance(k.value,ast.Constant) and k.value.value for k in node.keywords):
            issue("debug",node,"Debug mode is switched on in code. Read it from configuration.")

    for name,(line,used) in roots.items():
        if not used:
            node = ast.Pass(lineno=line,end_lineno=line,col_offset=0)
            add(IMPORTS[name],3,node,f"{name} is imported but not used in this file.")

    def report(capability, kind, needed, done, partial, count=True):
        """Implemented once enough distinct operations appear, otherwise only used."""
        if not ops[kind]:
            return
        node,symbol = first[kind]
        names = ", ".join(sorted(ops[kind])[:6])
        enough = len(ops[kind])>=needed
        add(capability,5 if enough else 4,node,(done if enough else partial).format(names),symbol)

    report("data_cleaning","clean",2,"Cleans data with {}.","Uses one cleaning step: {}.")
    report("data_analysis","combine",2,"Aggregates or combines tables with {}.","Uses one table operation: {}.")
    if ops["frame"] and not ops["combine"]:
        add("data_analysis",4,first["frame"][0],"Works with data frames, without aggregation or joins.",first["frame"][1])
    report("arrays","array",3,"Computes on arrays with {}.","Uses {}.")
    report("visualization","plot",1,"Draws charts with {}.","")
    report("data_split","split",1,"Separates training and evaluation data with {}.","")
    report("baseline","baseline",1,"Includes a simple reference model: {}.","")
    report("features","transform",2,"Builds features with {}.","Uses one transformer: {}.")
    if ops["transform"] and {"Pipeline","make_pipeline","ColumnTransformer"}&ops["transform"]:
        out[-1].update(level=5,note=f"Builds features in a reusable pipeline: {', '.join(sorted(ops['transform'])[:6])}.")
    if ops["model"]:
        node,symbol = first["fit"] if ops["fit"] else first["model"]
        add("training",5 if ops["fit"] else 4,node,(f"Trains {', '.join(sorted(ops['model'])[:4])}." if ops["fit"] else
            f"Creates {', '.join(sorted(ops['model'])[:4])} but no fit call was found."),symbol)
    if ops["metric"]:
        node,symbol = first["metric"]
        held = bool(ops["split"])
        add("evaluation",5 if held or len(ops["metric"])>1 else 4,node,f"Calculates {', '.join(sorted(ops['metric'])[:6])}"
            +(" with a separate evaluation split." if held else ". No data split was found in this file."),symbol)
    if ops["deep"]:
        nets = [c for c in r.classes if any("Module" in ast.dump(b) or "Model" in ast.dump(b) for b in c.bases)
                and any(isinstance(f,ast.FunctionDef) and f.name in ("forward","call") and real(f.body) for f in c.body)]
        node,symbol = first["deep_fit"] if ops["deep_fit"] else first["deep"]
        good = bool(ops["deep_fit"]) and (nets or len(ops["deep"])>=4)
        add("deep_learning",5 if good else 4,nets[0] if good and nets else node,
            "Defines a network and trains it." if good else "Uses tensor or layer operations without a visible training step.",symbol)
        if good:
            add("training",5,node,"Contains a neural network training step.",symbol)
    report("text_processing","text",2,"Processes text with {}.","Uses one text tool: {}.")
    if ops["embed"]:
        node,symbol = first["embed_run"] if ops["embed_run"] else first["embed"]
        add("embeddings",5 if ops["embed_run"] else 4,node,"Turns text into vectors." if ops["embed_run"] else "Loads an embedding model.",symbol)
    if ops["vector"]:
        report("vector_db","vector",1,"Stores or searches vectors with {}.","")
    if ops["llm"]:
        report("llm","llm",1,"Calls a language model with {}.","")
        if ops["vector"] and ops["embed_run"]:
            add("rag",5,first["llm"][0],"Embeds, searches and passes results to a language model in one module.",first["llm"][1])
    for f,_ in r.functions:
        if re.search(r"chunk|split_(text|doc)",f.name,re.I) and real(f.body) and any(isinstance(n,(ast.For,ast.While,ast.ListComp,ast.GeneratorExp)) for n in ast.walk(f)):
            add("chunking",5,f,"Splits documents with its own logic.",f)
            break
    names = " ".join(f.name for f,_ in r.functions).lower()
    if re.search(r"recall_at|recall_at_k|\bmrr\b|reciprocal_rank|hit_rate|ndcg",names):
        f = next(f for f,_ in r.functions if re.search(r"recall|mrr|reciprocal|hit_rate|ndcg",f.name.lower()))
        if real(f.body):
            add("retrieval_eval",5,f,"Calculates a retrieval metric.",f)

    # HTTP endpoints: a routed function with a body, or a Django URL table.
    routes = []
    for f,_ in r.functions:
        for d in f.decorator_list:
            name = next((n for n,node,_ in r.calls if node is d),"").replace("()","")
            root, last = name.split(".")[0], name.split(".")[-1]
            if last in METHODS and (root in ("fastapi","flask","starlette") or root in ("?",) and isinstance(d.func.value,ast.Name)
                                    and d.func.value.id in ("app","router","api","bp") and d.args and text_of(d.args[0]).startswith("/")) or root in METHODS:
                routes.append((f,root))
                break
    if "django" in roots and any(n.endswith(("urls.path","urls.re_path")) for n,*_ in r.calls):
        node = next(node for n,node,_ in r.calls if n.endswith(("urls.path","urls.re_path")))
        add("api",5,node,"Declares Django routes.")
    good = [(f,root) for f,root in routes if real(f.body)]
    if routes:
        f,root = (good or routes)[0]
        trivial = good and all(len(f.body)==1 and isinstance(f.body[0],ast.Return) and isinstance(f.body[0].value,(ast.Dict,ast.Constant)) for f,_ in good)
        level = 4 if not good or trivial else 5
        note = f"{len(good)} routed handler{'s' if len(good)!=1 else ''} with logic." if level==5 else "Routes return fixed values only."
        add("api",level,f,note,f)
        if any(root=="fastapi" for _,root in routes) or "fastapi" in roots:
            add("fastapi",level,f,note,f)
    models = [c for c in r.classes if any((r.origin(b,{}) or "").startswith("pydantic.BaseModel") for b in c.bases)]
    if models and routes:
        out[-1]["note"] += f" Requests are validated with {len(models)} typed model{'s' if len(models)>1 else ''}."
    if ops["db_run"]:
        report("database","db_run",1,"Reads or writes a database with {}.","")
    elif ops["db"]:
        node,symbol = first["db"]
        add("database",4,node,"Configures a database without a visible read or write.",symbol)
    if ops["postgres"]:
        node,symbol = first["postgres"]
        add("postgres",5 if ops["db_run"] else 4,node,"Connects to PostgreSQL.",symbol)
    tables = [c for c in r.classes if any(isinstance(s,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="__tablename__" for t in s.targets) for s in c.body)]
    keyed = [c for c in tables if re.search(r"ForeignKey|UniqueConstraint|CheckConstraint|unique=True|'unique'",ast.dump(c))]
    if tables:
        add("schema",5 if keyed else 4,(keyed or tables)[0],f"Defines {len(tables)} mapped table{'s' if len(tables)>1 else ''}"
            +(" with keys or constraints." if keyed else " without foreign keys or constraints."),(keyed or tables)[0])
    if ops["password"] or ops["token"]:
        kind = "token" if ops["token"] else "password"
        both = bool(ops["password"] and (ops["token"] or ops["guard"])) or {"encode","decode"}<=ops["token"] or {"hash","verify"}<=ops["password"]
        add("auth",5 if both else 4,first[kind][0],"Verifies credentials or tokens." if both else "Contains one part of an authentication flow.",first[kind][1])
    if ops["spark"]:
        report("spark","spark",4,"Processes data with Spark: {}.","Uses Spark briefly: {}.")
    if ops["flow"]:
        report("orchestration","flow",2,"Defines scheduled steps with {}.","Mentions a scheduler: {}.")
    if ops["metrics"]:
        report("monitoring","metrics",2,"Exports metrics with {}.","Creates one metric: {}.")
    elif len(ops["log"])>=2:
        report("monitoring","log",9,"","Writes log messages with {}.")
    if loads:
        node,symbol,last = loads[0]
        add("data_loading",5,node,f"Loads data with {last}.",symbol)
    stages = [f for f,_ in r.functions if re.match(r"(extract|load|ingest|download|transform|upsert)",f.name) and real(f.body)]
    if len({re.match(r"[a-z]+",f.name).group() for f in stages})>=2 and loads and (ops["db_run"] or any(n.split(".")[-1].startswith("to_") for n,*_ in r.calls)):
        add("etl",5,stages[0],f"Separates {', '.join(sorted({f.name for f in stages})[:4])}.",stages[0])
    if ops["upsert"]:
        report("idempotent_load","upsert",1,"Handles repeated rows with an upsert.","")

    own = [(f,p) for f,p in r.functions if real(f.body) and not f.name.startswith("test")]
    if len(own)>=3:
        add("modularity",5,own[0][0],f"Organizes work into {len(own)} functions.",own[0][0])
    # Accessors and stubs are not behaviour, and a network layer is credited as deep learning.
    plain = lambda f: len(f.body)==1 and isinstance(f.body[0],ast.Return) and isinstance(f.body[0].value,(ast.Name,ast.Constant,type(None)))
    kinds = [c for c in r.classes if not any((r.origin(b,{}) or "").startswith(("torch.","tensorflow.","keras.")) for b in c.bases)
             and sum(isinstance(s,(ast.FunctionDef,ast.AsyncFunctionDef)) and real(s.body) and not plain(s) and not s.name.startswith("test") for s in c.body)>=2]
    if kinds:
        child = next((c for c in kinds if any(isinstance(b,ast.Name) and b.id in {k.name for k in r.classes} for b in c.bases)),None)
        add("oop",5,child or kinds[0],f"Defines {len(kinds)} class{'es' if len(kinds)>1 else ''} with behaviour"+(", using inheritance." if child else "."),child or kinds[0])
    raised = [n for n in ast.walk(tree) if isinstance(n,ast.Raise) and n.exc is not None]
    specific = [h for h,_ in r.handlers if h.type is not None and not (isinstance(h.type,ast.Name) and h.type.id in ("Exception","BaseException"))]
    if raised or specific:
        add("error_handling",5 if len(raised)+len(specific)>=2 else 4,(raised or specific)[0],"Raises or catches specific errors.")
    if own or r.calls:
        node = own[0][0] if own else r.calls[0][1]
        add("python",5 if own else 4,node,f"{len(own)} function{'s' if len(own)!=1 else ''} with logic." if own else "Runs as a script without functions.",own[0][0] if own else None)

    # Tests need a check, not just a name.
    tests, targets = [], set()
    for f,parent in r.functions:
        if f.name.startswith("test") and any(isinstance(n,ast.Assert) or isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)
                                             and (n.func.attr.startswith("assert") or n.func.attr=="raises") for n in ast.walk(f)):
            tests.append(f)
    if tests:
        add("testing",5,tests[0],f"{len(tests)} test{'s' if len(tests)>1 else ''} with assertions. They were not run.",tests[0])
        targets = {d for d,name,_ in r.symbols if name in r.used}

    for h,_ in r.handlers:
        if h.type is None or (len(h.body)==1 and isinstance(h.body[0],ast.Pass) and isinstance(h.type,ast.Name) and h.type.id=="Exception"):
            issue("swallowed_error",h,"An error is caught and hidden. Catch the specific error and handle or log it.")
    for f,_ in r.functions:
        if any(isinstance(d,(ast.List,ast.Dict,ast.Set)) for d in f.args.defaults):
            issue("mutable_default",f,"A mutable default value is shared between calls. Default to None.")
    if ops["fit_transform"] and ops["split"]:
        fit, split = first["fit_transform"], first["split"]
        if fit[1] is split[1] and fit[0].lineno<split[0].lineno:
            issue("possible_leakage",fit[0],"A transformer is fitted before the data is split. Check that test rows do not influence it.")
    sizes = [dict(name=f.name,line=f.lineno,value=complexity(f)) for f,_ in r.functions]
    documented = sum(bool(ast.get_docstring(f)) for f,_ in own)
    top = {f.name for f,p in r.functions if p is None}|{c.name for c in r.classes}
    return dict(findings=out,issues=issues[:20],imports=sorted({d.split(".")[0] for d,_,_ in r.symbols if not d.startswith(".")}),
        modules=sorted({d for d,_,_ in r.symbols}),tests=len(tests),targets=sorted(targets),defines=sorted(top)[:200],
        functions=len(own),documented=documented,complexity=sorted(sizes,key=lambda s:-s["value"])[:5],
        chunks=[dict(symbol=n.name,start=n.lineno,end=n.end_lineno) for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))])
