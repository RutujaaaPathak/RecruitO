"""JavaScript, TypeScript and Java evidence from Tree-sitter syntax trees."""
from functools import lru_cache
import re

from app.services import code_sql

JS_ROOTS = {"react":"frontend","vue":"frontend","svelte":"frontend","@angular/core":"frontend","next":"frontend","express":"api","fastify":"api",
    "koa":"api","@nestjs/common":"api","pg":"database","mysql2":"database","mongoose":"database","mongodb":"database","@prisma/client":"database",
    "knex":"database","sequelize":"database","jsonwebtoken":"auth","bcrypt":"auth","bcryptjs":"auth","passport":"auth","jest":"testing",
    "vitest":"testing","axios":"client_data","@tanstack/react-query":"client_data","redux":"client_data","zustand":"client_data",
    "d3":"visualization","recharts":"visualization","chart.js":"visualization","prom-client":"monitoring","openai":"llm","@anthropic-ai/sdk":"llm"}
VERBS = {"get","post","put","patch","delete","all"}
DB = {"query","findMany","findUnique","findFirst","create","update","updateMany","delete","upsert","find","findOne","findById","save","insertOne",
      "insertMany","aggregate","$transaction","updateOne","deleteOne"}


@lru_cache(maxsize=None)
def parser(language):
    from tree_sitter import Language, Parser
    if language=="java":
        import tree_sitter_java as g
        grammar = g.language()
    elif language=="javascript":
        import tree_sitter_javascript as g
        grammar = g.language()
    else:
        import tree_sitter_typescript as g
        grammar = g.language_tsx() if language=="tsx" else g.language_typescript()
    return Parser(Language(grammar))


def walk(root):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def text(node):
    return node.text.decode("utf8","replace") if node is not None else ""


def quoted(node):
    return text(node).strip("'\"`") if node is not None and node.type in ("string","template_string") else ""


class Findings:
    def __init__(self):
        self.rows, self.issues = [], []

    def add(self, capability, level, node, note, symbol=None):
        start = node.start_point[0]+1
        self.rows.append(dict(capability=capability,level=level,start=start,end=min(node.end_point[0]+1,start+80),symbol=symbol,note=note))

    def issue(self, kind, node, note):
        self.issues.append(dict(kind=kind,line=node.start_point[0]+1,note=note))


BRANCHES = {"if_statement","for_statement","for_in_statement","enhanced_for_statement","while_statement","do_statement","catch_clause",
            "ternary_expression","switch_case","switch_label"}


def complexity(node):
    return 1+sum(n.type in BRANCHES or n.type in ("&&","||","??") for n in walk(node))


def script(source, path):
    language = "tsx" if path.endswith(".tsx") else "typescript" if path.endswith((".ts",".mts",".cts")) else "javascript"
    root = parser(language).parse(source.encode()).root_node
    f, imports, names, used = Findings(), {}, {}, set()
    functions, components, routes, tests, hooks, calls = [], [], [], 0, set(), []
    origins = {}        # Local variable: the package it was created from.
    for n in walk(root):
        if n.type=="import_statement":
            pack = quoted(n.child_by_field_name("source"))
            imports.setdefault(pack,n)
            for i in walk(n):
                if i.type=="identifier":
                    names[text(i)] = pack
        elif n.type=="variable_declarator":
            left, value = n.child_by_field_name("name"), n.child_by_field_name("value")
            if value is not None and value.type=="await_expression":
                value = value.named_children[0]
            base = value.child_by_field_name("function" if value.type=="call_expression" else "constructor") if value is not None and value.type in ("call_expression","new_expression") else None
            if base is not None and text(base)=="require":
                args = value.child_by_field_name("arguments").named_children
                pack = quoted(args[0]) if args else ""
                imports.setdefault(pack,n)
                for i in walk(left):
                    if i.type in ("identifier","shorthand_property_identifier_pattern"):
                        names[text(i)] = pack
            elif base is not None:
                head = text(base).split(".")[0].split("(")[0]
                pack = names.get(head) or origins.get(head)
                if pack and left.type=="identifier":
                    origins[text(left)] = pack
        if n.type in ("identifier","type_identifier","shorthand_property_identifier") and not any(p.type in ("import_statement","import_specifier","import_clause") for p in (n.parent,n.parent.parent if n.parent else None) if p):
            if not (n.parent.type=="variable_declarator" and n.parent.child_by_field_name("name")==n):
                used.add(text(n))
        if n.type in ("function_declaration","arrow_function","function_expression","method_definition","generator_function_declaration"):
            name = text(n.child_by_field_name("name"))
            if not name and n.parent is not None and n.parent.type=="variable_declarator":
                name = text(n.parent.child_by_field_name("name"))
            body = n.child_by_field_name("body")
            functions.append((name,n,body))
            if name[:1].isupper() and any(c.type in ("jsx_element","jsx_self_closing_element","jsx_fragment") for c in walk(n)):
                components.append((name,n))
        elif n.type=="call_expression":
            target, args = n.child_by_field_name("function"), n.child_by_field_name("arguments")
            arguments = args.named_children if args is not None else []
            name = text(target)
            calls.append((name,n,arguments))
            head, last = name.split(".")[0], name.split(".")[-1]
            pack = names.get(head) or origins.get(head)
            if re.fullmatch(r"use[A-Z]\w*",name.replace("React.","")):
                hooks.add(name.replace("React.",""))
            if last in VERBS and "." in name and (pack in ("express","fastify","koa","@koa/router") or head in ("app","router") and {"express","fastify"}&set(imports)) \
                    and arguments and quoted(arguments[0]).startswith("/") and arguments[-1].type in ("arrow_function","function_expression","identifier","member_expression"):
                routes.append((n,arguments[-1]))
            if head in ("it","test") and len(arguments)>=2 and re.search(r"\b(expect|assert)\b",text(arguments[-1])):
                tests += 1
                if tests==1:
                    f.add("testing",5,n,"")
            if last=="query" and arguments:
                raw = quoted(arguments[0])
                body = re.sub(r"\$\{[^}]*\}","__x__",raw)
                facts = code_sql.query(re.sub(r"\$(\d+)",r"\1",body))
                for key,note in facts.items():
                    f.add(key,5,n,note)
                if facts and ("${" in raw):
                    f.issue("sql_injection",n,"SQL text is assembled from variables. Pass values as bound parameters.")
            if name=="eval":
                f.issue("dynamic_code",n,"eval runs text as code. Use a safe parser.")
        elif n.type=="jsx_attribute" and text(n).startswith("dangerouslySetInnerHTML"):
            f.issue("unsafe_html",n,"HTML is inserted without escaping. Render text or sanitize it first.")
    for pack,node in imports.items():
        if pack in JS_ROOTS and not any(p==pack and name in used for name,p in names.items()) and not (pack=="react" and components):
            f.add(JS_ROOTS[pack],3,node,f"{pack} is imported but not used in this file.")
    if tests:
        next(r for r in f.rows if r["capability"]=="testing")["note"] = f"{tests} test{'s' if tests>1 else ''} with assertions. They were not run."
    if components:
        name,node = components[0]
        interactive = any(c.type=="jsx_expression" and c.named_child_count for _,n in components for c in walk(n))
        f.add("frontend",5 if interactive else 4,node,f"{len(components)} component{'s' if len(components)>1 else ''}: {', '.join(c for c,_ in components[:4])}."
              if interactive else "Renders fixed markup only.",name)
    fetches = [(n,a) for name,n,a in calls if name=="fetch" or (names.get(name.split(".")[0])=="axios" and (name=="axios" or name.split(".")[-1] in VERBS)) or name in ("useQuery","useSWR")]
    if components and (hooks & {"useState","useReducer","useQuery","useSWR"}) and fetches:
        f.add("client_data",5,fetches[0][0],"Loads remote data and keeps it in component state.")
    elif fetches or hooks & {"useState","useReducer","useContext"}:
        node = fetches[0][0] if fetches else next(n for name,n,_ in calls if name.replace("React.","") in hooks)
        f.add("client_data",4,node,"Requests remote data." if fetches else "Keeps local state with hooks.")
    if routes:
        solid = [r for r in routes if r[1].type not in ("arrow_function","function_expression") or len(text(r[1].child_by_field_name("body")))>60]
        note = f"{len(solid)} routed handler{'s' if len(solid)!=1 else ''} with logic." if solid else "Routes return fixed values only."
        for key in ("api","node"):
            f.add(key,5 if solid else 4,(solid or routes)[0][0],note)
    stored = [n for name,n,_ in calls if name.split(".")[-1] in DB and (JS_ROOTS.get(names.get(name.split(".")[0]) or origins.get(name.split(".")[0]) or "")=="database")]
    if stored:
        f.add("database",5,stored[0],"Reads or writes a database.")
        if "pg" in imports:
            f.add("postgres",5,stored[0],"Connects to PostgreSQL.")
    secure = {name.split(".")[-1]:n for name,n,_ in calls if names.get(name.split(".")[0]) in ("jsonwebtoken","bcrypt","bcryptjs") or name in names and names[name] in ("jsonwebtoken","bcrypt","bcryptjs")}
    if secure:
        full = {"sign","verify"}<=set(secure) or bool({"compare","compareSync"}&set(secure) and {"hash","hashSync","sign"}&set(secure))
        f.add("auth",5 if full else 4,next(iter(secure.values())),"Verifies credentials or tokens." if full else "Contains one part of an authentication flow.")
    if any(names.get(name.split("(")[0].split(".")[0]) in ("prom-client",) for name,*_ in calls) or any(n.type=="new_expression" and names.get(text(n.child_by_field_name("constructor")).split(".")[0])=="prom-client" for n in walk(root)):
        f.add("monitoring",5,imports["prom-client"],"Exports application metrics.")
    charts = [p for p in ("d3","recharts","chart.js") if any(pack==p and name in used for name,pack in names.items())]
    if charts:
        f.add("visualization",5,imports[charts[0]],f"Draws charts with {charts[0]}.")
    solid = [(name,n,b) for name,n,b in functions if name and b is not None and b.named_child_count]
    base = "typescript" if language in ("tsx","typescript") else "javascript"
    if solid or calls:
        node = solid[0][1] if solid else calls[0][1]
        note = f"{len(solid)} named function{'s' if len(solid)!=1 else ''} with logic." if solid else "Runs as a script without functions."
        f.add("javascript",5 if solid else 4,node,note,solid[0][0] if solid else None)
        if base=="typescript":
            types = [n for n in walk(root) if n.type in ("interface_declaration","type_alias_declaration")]
            annotated = [n for n in walk(root) if n.type=="type_annotation" and text(n).strip(": ")!="any"]
            level = 5 if types or len(annotated)>=3 else 4
            f.add("typescript",level,(types or annotated or [node])[0],f"{len(types)} named types and {len(annotated)} annotations." if level==5 else "TypeScript file with few types.")
    if len(solid)>=3:
        f.add("modularity",5,solid[0][1],f"Organizes work into {len(solid)} functions.",solid[0][0])
    classes(f,root,"class_declaration","method_definition")
    errors = [n for n in walk(root) if n.type=="throw_statement"]
    if errors:
        f.add("error_handling",5 if len(errors)>1 else 4,errors[0],"Raises specific errors.")
    exports = {text(n.child_by_field_name("name")) for n in walk(root) if n.type in ("function_declaration","class_declaration")}
    return result(f,imports=sorted(p for p in imports if not p.startswith(".")),modules=sorted(imports),tests=tests,
        targets=sorted({p for name,p in names.items() if name in used}) if tests else [],defines=sorted(exports|{c for c,_ in components}),
        functions=len(solid),sizes=[(name,n) for name,n,_ in solid],chunks=top(root,("function_declaration","class_declaration","lexical_declaration","export_statement")))


def classes(f, root, kind, method):
    rich = [n for n in walk(root) if n.type==kind and sum(c.type==method for c in walk(n))>=2]
    if rich:
        child = next((n for n in rich if any(c.type in ("class_heritage","superclass","super_interfaces") for c in n.children)),None)
        f.add("oop",5,child or rich[0],f"Defines {len(rich)} class{'es' if len(rich)>1 else ''} with behaviour"+(", using inheritance or interfaces." if child else "."),
              text((child or rich[0]).child_by_field_name("name")))
    return rich


def top(root, kinds):
    out = []
    for n in root.children:
        if n.type in kinds:
            inner = n.child_by_field_name("declaration") or n
            name = inner.child_by_field_name("name") or next((c.child_by_field_name("name") for c in inner.children if c.type=="variable_declarator"),None)
            out.append(dict(symbol=text(name) or None,start=n.start_point[0]+1,end=n.end_point[0]+1))
    return out


def result(f, imports, modules, tests, targets, defines, functions, sizes, chunks):
    ranked = sorted((dict(name=name,line=n.start_point[0]+1,value=complexity(n)) for name,n in sizes),key=lambda s:-s["value"])[:5]
    return dict(findings=f.rows,issues=f.issues[:20],imports=imports,modules=modules,tests=tests,targets=targets,defines=defines[:200],
                functions=functions,documented=0,complexity=ranked,chunks=chunks)


def java(source, path, test_file=False):
    root = parser("java").parse(source.encode()).root_node
    f, imports, marks, methods, invoked = Findings(), {}, {}, [], []
    for n in walk(root):
        if n.type=="import_declaration":
            name = re.sub(r"^import\s+(static\s+)?|;|\s","",text(n))
            imports[name] = n
        elif n.type in ("marker_annotation","annotation"):
            marks.setdefault(text(n.child_by_field_name("name")),[]).append(n)
        elif n.type in ("method_declaration","constructor_declaration"):
            body = n.child_by_field_name("body")
            if body is not None and body.named_child_count:
                methods.append((text(n.child_by_field_name("name")),n))
        elif n.type=="method_invocation":
            invoked.append((text(n.child_by_field_name("name")),n))
    if methods:
        f.add("java",5,methods[0][1],f"{len(methods)} method{'s' if len(methods)>1 else ''} with logic.",methods[0][0])
    if len(methods)>=3:
        f.add("modularity",5,methods[0][1],f"Organizes work into {len(methods)} methods.",methods[0][0])
    classes(f,root,"class_declaration","method_declaration")
    maps = [k for k in marks if k in ("GetMapping","PostMapping","PutMapping","DeleteMapping","PatchMapping","RequestMapping")]
    if maps and ({"RestController","Controller"} & set(marks)):
        f.add("api",5,marks[maps[0]][0],f"{sum(len(marks[k]) for k in maps)} mapped endpoint declarations.")
    if "Entity" in marks:
        keyed = {"ManyToOne","OneToMany","JoinColumn","Table"} & set(marks)
        f.add("schema",5 if keyed else 4,marks["Entity"][0],"Maps entities to tables"+(" with relations or constraints." if keyed else "."))
    repo = [n for n in walk(root) if n.type=="interface_declaration" and re.search(r"extends\s+\w*Repository",text(n))]
    sql = [n for name,n in invoked if name in ("prepareStatement","executeQuery","executeUpdate","createQuery")]
    if repo or sql:
        f.add("database",5,(repo or sql)[0],"Accesses a database.")
    for name,n in invoked:
        if name in ("prepareStatement","executeQuery","createQuery"):
            for s in walk(n):
                if s.type=="string_literal":
                    for key,note in code_sql.query(text(s).strip('"')).items():
                        f.add(key,5,n,note)
            if any(c.type=="binary_expression" for c in walk(n)):
                f.issue("sql_injection",n,"SQL text is joined with variables. Use parameters.")
    if any("security" in i for i in imports) and {"SecurityFilterChain","PasswordEncoder"} & set(re.findall(r"\w+",source)):
        f.add("auth",5,next(n for i,n in imports.items() if "security" in i),"Configures authentication rules.")
    tests = 0
    if "Test" in marks and re.search(r"\bassert\w*\s*\(",source):
        tests = len(marks["Test"])
        f.add("testing",5,marks["Test"][0],f"{tests} test{'s' if tests>1 else ''} with assertions. They were not run.")
    errors = [n for n in walk(root) if n.type=="throw_statement"]
    if errors:
        f.add("error_handling",5 if len(errors)>1 else 4,errors[0],"Raises specific errors.")
    for n in walk(root):
        if n.type=="catch_clause" and not n.child_by_field_name("body").named_child_count:
            f.issue("swallowed_error",n,"An error is caught and hidden. Handle or log it.")
    names = [text(n.child_by_field_name("name")) for n in walk(root) if n.type in ("class_declaration","interface_declaration","record_declaration","enum_declaration")]
    chunks = [dict(symbol=name,start=n.start_point[0]+1,end=n.end_point[0]+1) for name,n in methods]
    return result(f,imports=sorted({".".join(i.split(".")[:2]) for i in imports}),modules=sorted(imports),tests=tests,
        targets=sorted(set(re.findall(r"\b[A-Z]\w+",source))) if tests else [],defines=names,functions=len(methods),sizes=methods,chunks=chunks)
