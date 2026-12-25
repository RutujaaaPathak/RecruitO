"""Static, local similarity evidence. No execution, network calls or hiring actions."""
from collections import Counter, defaultdict
from array import array
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import blake2b
from itertools import combinations
from math import ceil
from time import monotonic

from tree_sitter import Language, Parser
import re
import tree_sitter_cpp
import tree_sitter_java
import tree_sitter_python

from app.services.coding_guides import GUIDES

VERSION = "syntax-7"
GRAMMARS = {name: Language(module.language()) for name, module in (
    ("python", tree_sitter_python), ("cpp", tree_sitter_cpp), ("java", tree_sitter_java))}
IGNORE = {"import_statement", "import_from_statement", "import_declaration",
          "package_declaration", "preproc_include", "using_declaration", "using_directive"}
WINDOW = 12
MAX_PAIRS = 12000


@dataclass(frozen=True)
class Submission:
    assignment: int
    language: str
    code: str
    problem: str
    starter: str = ""


def digest(items):
    return blake2b("\0".join(items).encode(), digest_size=16).digest()


def windows(seq, size):
    for i in range(len(seq)-size+1):
        yield digest(seq[i:i+size])


@dataclass
class Features:
    raw: Counter
    syntax: Counter
    normalized: dict
    lines: array
    size: int
    signature: bytes
    functions: dict
    nested: bool
    calls: int
    controls: int
    prefixes: frozenset
    recovered: bool
    routine: bool


def ignored(kind):
    return kind in IGNORE or "comment" in kind


class _PatternPool(dict):
    """Bounded, per-cohort reuse of equal keys. No global candidate cache."""
    def share(self, item):
        if len(self) < 8192:
            return self.setdefault(item, item)
        return self.get(item, item)


def missing_final_class_brace(root, source):
    # Permit only a single zero-width missing token at the end of the last
    # top-level class. Never insert text, repair a method or accept ERROR nodes.
    node = root
    for kind in ("class_declaration", "class_body", "}"):
        errors = [child for child in node.children if child.has_error]
        if len(errors) != 1 or errors[0].type != kind or errors[0] != node.children[-1]:
            return False
        node = errors[0]
    return node.is_missing and node.start_byte == len(source.rstrip())


def parse(language, code, *, pool=None):
    if language not in GRAMMARS or not code.strip():
        return None
    parser = Parser(GRAMMARS[language])
    source = code.encode()
    root = parser.parse(source).root_node
    recovered = False
    if root.has_error and language == "java" and missing_final_class_brace(root, source):
        recovered = True
    elif root.has_error and language == "java":
        # Only standalone dividers between complete top-level Java types.
        parts = re.split(rb"(?m)^[ \t]*-{8,}[ \t]*\r?$", source)
        if not 2 <= len(parts) <= 8:
            return None
        for part in parts:
            unit = parser.parse(part).root_node
            if unit.has_error or not any(n.type in {"class_declaration","interface_declaration",
                    "enum_declaration","record_declaration"} for n in unit.named_children):
                return None
        source = b"".join(parts)  # preserve newlines for evidence coordinates
        root = parser.parse(source).root_node
        recovered = True
        if root.has_error:
            return None
    elif root.has_error:
        return None
    stack = [(root, 0)]
    blocks, offsets, canonical, names = [], [], [], {}
    nested = False
    calls = controls = 0
    raw, normalized, lines, syntax = [], [], array("I"), []
    while stack:
        node, depth = stack.pop()
        kind = node.type
        if ignored(kind):
            continue
        if kind in {"call","method_invocation","call_expression"}:
            calls += 1
        if kind in {"function_definition", "method_declaration"}:
            blocks.append((node.start_byte, node.end_byte))
        if kind in {"if_statement","while_statement","for_statement","enhanced_for_statement",
                    "for_range_loop","switch_expression","conditional_expression","ternary_expression"}:
            controls += 1
        if kind in {"if_statement", "while_statement", "for_statement"}:
            depth += 1
            nested |= depth >= 3
        if node.is_named and node.child_count:
            syntax.append((kind, *(n.type for n in node.named_children if not ignored(n.type))))
        if node.child_count and kind not in {"string", "string_literal", "char_literal"}:
            stack.extend((child, depth) for child in reversed(node.children))
            continue
        token = source[node.start_byte:node.end_byte].decode()
        if not token.strip():
            continue
        offsets.append(node.start_byte)
        # A type, field and local can share a spelling without sharing an alias.
        # Preserve repeated uses within each grammar role and all non-name tokens.
        if kind.endswith("identifier"):
            alias = names.setdefault((kind, token), len(names))
            canonical.append(f"{kind}:{alias}")
        else:
            canonical.append(":"+token)
        raw.append(token)
        normalized.append("$id" if kind.endswith("identifier") else token)
        lines.append(node.start_point.row+1)
        lines.append(node.end_point.row+1)
        if len(raw) > 6000:
            return None
    if len(raw) < WINDOW:
        return None
    anchors = {}
    for pos, key in enumerate(windows(normalized, WINDOW)):
        anchors.setdefault(key if pool is None else pool.share(key), pos)
    from bisect import bisect_left
    functions = {}
    end = 0
    for lo, hi in blocks:
        if lo < end:  # nested definitions belong to their outer function
            continue
        end = hi
        i, j = bisect_left(offsets, lo), bisect_left(offsets, hi)
        if j-i >= WINDOW:
            functions[digest(raw[i:j])] = (i,j)
    signature = digest(canonical)
    prefixes = {signature}
    # Fingerprint only complete top-level declarations, never arbitrary fragments.
    if len(raw) <= 140:
        for child in root.named_children:
            if child.type in {"function_definition","class_definition","class_declaration","class_specifier"}:
                j = bisect_left(offsets,child.end_byte)
                if child.type == "class_specifier" and j < len(raw) and raw[j] == ";":
                    j += 1
                if 30 <= j < min(70,len(raw)):
                    prefixes.add(digest(canonical[:j]))
    # Keep trivial accessors and multi-exit search idioms out of the short path.
    routine = raw.count("return") == 1 and (controls > 0 or calls >= 2 or
        any(t in {"^","&","|","<<",">>",">>>","%"} for t in raw))
    grams = zip(raw,raw[1:],raw[2:],raw[3:])
    if pool is not None:
        grams = map(pool.share, grams)
        syntax = map(pool.share, syntax)
    return Features(Counter(grams), Counter(syntax), anchors, lines,
                    len(raw), signature, functions, nested, calls, controls, frozenset(prefixes), recovered, routine)


def helper_dominated(a, b, shared):
    """Require corroboration outside identical functions when both bodies differ."""
    common = a.functions.keys() & b.functions.keys()
    if not common:
        return False
    def residual(f):
        masked = set()
        for key in common:
            i,j = f.functions[key]
            masked.update(range(max(0,i-WINDOW+1),j))
        size = f.size - sum(f.functions[k][1]-f.functions[k][0] for k in common)
        return size, {k for k in shared if f.normalized[k] not in masked}
    left, x = residual(a)
    right, y = residual(b)
    return min(left,right) >= 40 and len(x & y) < .35 * min(left,right)


@lru_cache(maxsize=3)
def published(language):
    """Only public learning content is cached. Never retain submissions here."""
    anchors = set()
    for guide in GUIDES.values():
        f = parse(language, guide.get(language, ""))
        if f:
            anchors.update(f.normalized)
    return frozenset(anchors)


def dice(a, b):
    return round(200 * sum((a & b).values()) / max(1, a.total()+b.total()))


def regions(a, b, keys):
    # Merge contiguous exact normalized token runs, preserving moved blocks.
    runs = []
    for i, j in sorted((a.normalized[k], b.normalized[k]) for k in keys):
        if runs and i == runs[-1][1]+1 and j == runs[-1][3]+1:
            runs[-1][1], runs[-1][3] = i, j
        else:
            runs.append([i, i, j, j])
    return [[a.lines[2*i], a.lines[2*(x+WINDOW)-1],
             b.lines[2*j], b.lines[2*(y+WINDOW)-1]]
            for i,x,j,y in sorted(runs, key=lambda r: r[0]-r[1])[:5]]


class BudgetExceeded(Exception):
    pass


def analyze(rows):
    deadline = monotonic()+30
    groups = defaultdict(list)
    skipped = Counter()
    pairs, clusters = [], []
    matches = 0
    def order(pair):
        return (-pair["priority"], -pair["score"], pair["left"], pair["right"])

    def retain(pair):
        nonlocal matches
        matches += 1
        pairs.append(pair)
        if len(pairs) >= 200:
            pairs.sort(key=order)
            del pairs[100:]

    considered = common = possible = 0
    total_tokens = recovered_count = 0
    for row in rows:
        groups[row.problem, row.language].append(row)
    for (_, language), group in groups.items():
        by_id, index, starters = {}, defaultdict(list), {}
        # Request-local reuse only. Cohort filtering mutates each anchor map.
        seen = {}
        pool = _PatternPool()
        for row in sorted(group, key=lambda item: item.assignment):
            if monotonic() > deadline:
                raise BudgetExceeded
            cache_key = (row.code,row.starter)
            previous = seen.get(cache_key)
            f = (replace(previous,normalized=previous.normalized.copy())
                 if previous else parse(language, row.code, pool=pool))
            if not f:
                skipped["unsupported, invalid, very short or oversized"] += 1
                continue
            for key in f.normalized.keys() & published(language):
                del f.normalized[key]
            if row.starter:
                if row.starter not in starters:
                    template = parse(language, row.starter)
                    starters[row.starter] = set(template.normalized) if template else set()
                for key in starters[row.starter]:
                    f.normalized.pop(key, None)
            if f.size < 30 or len(f.normalized) < max(18, .3 * f.size):
                skipped["short or template dominated"] += 1
                continue
            recovered_count += int(f.recovered)
            total_tokens += f.size
            if total_tokens > 250000:
                raise BudgetExceeded
            seen[cache_key] = f
            by_id[row.assignment] = f
            for key in f.normalized:
                index[key].append(row.assignment)

        del pool, seen, starters
        possible += len(by_id)*(len(by_id)-1)//2
        # Full-stream equality with consistent identifier aliases survives cohort
        # suppression. Retain one representative comparison per repeated solution.
        buckets = defaultdict(list)
        for aid, f in by_id.items():
            buckets[f.signature].append(aid)
        representatives = set()
        for ids in buckets.values():
            if len(ids) < 3:
                continue
            a,b = (by_id[i] for i in ids[:2])
            shared = a.normalized.keys() & b.normalized.keys()
            if len(shared) < max(18 if a.size < 40 and a.routine else 28,.35*a.size):
                continue
            representatives.add((ids[0],ids[1]))
            clusters.append(dict(language=language, assignments=ids))
            tokens = dice(a.raw,b.raw)
            ast = dice(a.syntax,b.syntax)
            norm = round(200*len(shared)/(len(a.normalized)+len(b.normalized)))
            retain(dict(left=ids[0],right=ids[1],language=language,
                score=round(.55*norm+.30*ast+.15*tokens), structural=ast,tokens=tokens,
                normalized=norm, containment=round(100*len(shared)/min(len(a.normalized),len(b.normalized))),
                shared=len(shared),cohort=len(by_id),priority=False,group_size=len(ids),
                regions=regions(a,b,shared)))
            considered += 1
        # Never expand common buckets.
        cutoff = min(24, max(2, ceil(len(by_id)*0.35)))
        counts = Counter()
        del buckets
        for key, ids in index.items():
            if len(ids) > cutoff:
                common += 1
                for i in ids:
                    del by_id[i].normalized[key]
            elif len(ids) > 1:
                counts.update(combinations(ids, 2))
                if len(counts) > 150000:
                    raise BudgetExceeded
        del index
        for (left, right), overlap in counts.items():
            if (left,right) in representatives or overlap < 8:
                continue
            considered += 1
            if considered > MAX_PAIRS or monotonic() > deadline:
                raise BudgetExceeded
            a, b = by_id[left], by_id[right]
            na, nb = len(a.normalized), len(b.normalized)
            norm = round(200*overlap/(na+nb))
            containment = round(100*overlap/min(na, nb))
            if norm < 25 and containment < 60:
                continue
            ast, tokens = dice(a.syntax, b.syntax), dice(a.raw, b.raw)
            score = round(.55*norm + .30*ast + .15*tokens)
            compact = language == "python" and a.nested and b.nested
            length = min(a.size, b.size)
            # Concise routines need nearly complete evidence beyond a shared idiom.
            concise = (language == "python" and length >= 50 and min(a.calls,b.calls) >= 2
                       and containment >= 95 and ast >= 75)
            shorter,longer = (a,b) if a.size <= b.size else (b,a)
            # Only grant the compact exception for consistent aliases and a
            # strong residual match after starter, guide and cohort suppression.
            whole = (length < 70 and shorter.routine and longer.size <= 2*length
                     and overlap == len(shorter.normalized) and ast >= 65
                     and shorter.signature in longer.prefixes)
            enough = length >= (60 if compact else 70) or concise or whole
            supported = overlap >= max(18 if whole else 28, .35 * length) and enough
            # Structural overlap alone is common in standard algorithm solutions.
            borderline = (supported and 65 <= score < 70 and tokens < 75
                          and not (containment >= 80 and ast >= 60))
            # Standard single-pass library idioms can have nearly identical ASTs.
            idiom = (supported and max(a.controls,b.controls) <= 1
                     and min(a.calls,b.calls) >= 3 and containment < 95 and tokens < 75)
            structure_only = supported and ast >= 90 and tokens < 60 and containment < 80
            strong = supported and not (borderline or idiom or structure_only) and (
                score >= 65 or (containment >= 80 and ast >= 60))
            shared = a.normalized.keys() & b.normalized.keys()
            helpers = strong and helper_dominated(a,b,shared)
            retain(dict(helper_only=helpers, limited_support=borderline or idiom or structure_only, left=left, right=right, language=language, score=score,
                              structural=ast, tokens=tokens, normalized=norm,
                              containment=containment, shared=overlap, cohort=len(by_id),
                              priority=strong and not helpers, regions=regions(a,b,shared)))
    pairs.sort(key=order)
    return dict(recovered_java=recovered_count, clusters=clusters, submissions=len(rows), possible=possible, compared=considered,
                excluded=dict(skipped), common=common, matches=matches, pairs=pairs[:100])
