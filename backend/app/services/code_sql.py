"""SQL evidence from parsed statements. Nothing is executed."""
import logging
import re

logging.getLogger("sqlglot").setLevel(logging.CRITICAL)     # Parse failures are expected in untrusted files.
START = re.compile(r"\s*(--[^\n]*\n\s*)*(select|insert|update|delete|with|create|merge|alter)\b",re.I)


def statements(text):
    import sqlglot
    if len(text)>100_000 or not START.match(text):
        return []
    for dialect in ("postgres","mysql","tsql"):
        try:
            return [s for s in sqlglot.parse(text,dialect=dialect) if s is not None]
        except (sqlglot.errors.SqlglotError,RecursionError,ValueError):
            continue
    return []


def query(text):
    """Capabilities shown by one query, each with a short note."""
    from sqlglot import exp
    out = {}
    for s in statements(text):
        if isinstance(s,(exp.Command,exp.Column,exp.Identifier)):
            continue
        if isinstance(s,exp.Select) and not s.find(exp.From):
            continue        # A constant such as SELECT 1 reads nothing.
        if isinstance(s,(exp.Select,exp.Insert,exp.Update,exp.Delete,exp.Merge,exp.Union)):
            grouped = s.find(exp.Group)
            out.setdefault("sql_query","Groups and filters rows in SQL." if grouped else "Queries or changes rows in SQL.")
        joined = [j for j in s.find_all(exp.Join) if j.args.get("on") or j.args.get("using")]
        if joined:
            out["sql_joins"] = "Joins tables on explicit conditions."
        if s.find(exp.Window):
            out["sql_windows"] = "Uses a window function."
        if s.find(exp.CTE) or s.find(exp.Subquery) or s.find(exp.Exists):
            out["sql_subqueries"] = "Uses a named step or nested query."
        if isinstance(s,exp.Create) and s.args.get("kind")=="TABLE":
            keyed = any(s.find(k) for k in (exp.PrimaryKey,exp.ForeignKey,exp.Reference,exp.PrimaryKeyColumnConstraint,
                                             exp.UniqueColumnConstraint,exp.CheckColumnConstraint))
            if keyed or "schema" not in out:
                out["schema"] = "Creates tables with keys or constraints." if keyed else "Creates tables without keys."
    return out


def analyze(source):
    findings, chunks, line = [], [], 1
    for part in re.split(r"(?<=;)",source):
        lead = part[:len(part)-len(part.lstrip())].count("\n")
        start, end = line+lead, line+part.rstrip().count("\n")
        line += part.count("\n")
        if not part.strip():
            continue
        facts = query(part.strip())
        for key,note in facts.items():
            findings.append(dict(capability=key,level=4 if note.endswith("without keys.") else 5,start=start,end=max(start,end),symbol=None,note=note))
        if facts:
            chunks.append(dict(symbol=None,start=start,end=max(start,end)))
        if re.search(r"on conflict|merge into|insert or (ignore|replace)",part,re.I) and facts:
            findings.append(dict(capability="idempotent_load",level=5,start=start,end=max(start,end),symbol=None,note="Handles repeated rows with an upsert."))
    return dict(findings=findings,issues=[],imports=[],tests=0,targets=[],defines=[],functions=0,documented=0,complexity=[],chunks=chunks)
