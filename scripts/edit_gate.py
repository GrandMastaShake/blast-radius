#!/usr/bin/env python3
"""Edit Gate: the Blast Radius walk run backwards, from an edit to the tests it puts at risk.

Pure Python 3.10+, standard library only. Builds on blast_radius.CodeGraph (ast over the checkout).

    python -I edit_gate.py --repo /workspace --patch my.diff [--top 5] [--json]
    python -I edit_gate.py --repo /workspace --symbol fastapi.routing.APIRoute.__init__

Given an edit (a unified diff against the checkout, or a symbol name), the gate answers three
questions an agent cannot answer from the diff alone:
  1. which symbols the edit touches (functions, methods, classes; or the whole file)
  2. which test files reach those symbols, best first, with a one-line reason each
  3. a verdict: ALLOW (private, few callers), WARN (run the named tests before submitting),
     ASK (public symbol with many callers and no test reaches it: stop and check)

Edges walked, all from `ast`: tests that call the symbol by name, tests that import the symbol or
its module, tests that import a docs example using the symbol, tests of the twin package, and one
further hop through non-test callers and importers. Nothing here executes repository code.
"""
from __future__ import annotations

import argparse
import difflib
import json
import math
import os
import re
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blast_radius import CodeGraph  # noqa: E402

import ast

W_TEST_CALL = 1.00        # a test function calls the edited symbol by name
W_TEST_NAME_IMPORT = 0.80  # a test file imports the edited symbol's name
W_TEST_MOD_IMPORT = 0.50   # a test file imports the edited symbol's module
W_DOCS_TEST = 0.70         # a docs example uses the symbol and a test imports that example
W_TWIN = 0.60              # the twin package's symbol, then its tests
W_CALLED_BY = 0.55         # hop through a non-test caller
W_IMPORTED_BY = 0.35       # hop through a non-test importer
HOP_DECAY = 0.5
MAX_FANOUT = 40
ASK_FAN_IN = 5             # public symbol with at least this many non-test callers and no test: ASK

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


# ----- 1. the edit: unified diff -> files and old-line ranges --------------------------------------
def parse_patch(text: str) -> dict[str, dict]:
    """Return {file: {"hunks": [(old_start, old_len)], "new": bool}} from a unified diff.
    Accepts both `diff --git` style and bare `--- a/x` / `+++ b/x` style (the competition's)."""
    files: dict[str, dict] = {}
    cur = None
    for line in text.splitlines():
        if line.startswith("+++ "):
            p = line[4:].strip()
            if p.startswith("b/"):
                p = p[2:]
            if p == "/dev/null":
                cur = None
                continue
            cur = files.setdefault(p, {"hunks": [], "new": False})
            continue
        if cur is None:
            continue
        m = HUNK_RE.match(line)
        if m:
            s, n = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            cur["hunks"].append((s, n))
    for f in files.values():
        f["new"] = bool(f["hunks"]) and all(s == 0 and n == 0 for s, n in f["hunks"])
    return files


def symbol_spans(graph: CodeGraph, rel: str) -> list[tuple[int, int, str]]:
    """(lineno, end_lineno, qual) for every graph symbol in a file, innermost last."""
    src = graph.text.get(rel)
    if src is None:
        return []
    try:
        tree = ast.parse(src, filename=rel)
    except (SyntaxError, ValueError):
        return []
    by_line = {}
    for q in graph.files[rel].symbols:
        s = graph.symbols[q]
        by_line.setdefault((s.lineno, s.name), q)
    spans = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            q = by_line.get((n.lineno, n.name))
            if q and getattr(n, "end_lineno", None):
                spans.append((n.lineno, n.end_lineno, q))
    spans.sort(key=lambda t: (t[0], -t[1]))
    return spans


def edited_targets(graph: CodeGraph, patch_files: dict[str, dict]):
    """Map a parsed patch onto graph targets: ("sym", qual) for the innermost symbol each hunk
    touches, ("file", rel) when a hunk falls outside every symbol (module-level code) or the file
    has no symbols, ("newfile", rel) when the patch creates the file (nothing to look up)."""
    targets: list[tuple[str, str]] = []
    seen = set()

    def add(t):
        if t not in seen:
            seen.add(t)
            targets.append(t)

    for rel, info in patch_files.items():
        if not rel.endswith(".py"):
            continue
        if info["new"] or rel not in graph.files:
            add(("newfile", rel))
            continue
        spans = symbol_spans(graph, rel)
        for s, n in info["hunks"]:
            lo, hi = (max(1, s - 1), s) if n == 0 else (s, s + n - 1)  # an insertion sits between s-1 and s
            hit = None
            for a, b, q in spans:               # spans sorted outer first; the last overlap is innermost
                if a <= hi and b >= lo:
                    hit = q
            add(("sym", hit) if hit else ("file", rel))
    return targets


# ----- 2. the walk backwards: targets -> test files ----------------------------------------------
def name_rarity(graph: CodeGraph, name: str) -> float:
    """IDF-style weight in [0, 1] for a called short name: 1 when no test file calls it, near 0 when
    most do. `get`, `patch` (mock.patch) and `run` are called from most test files and mean nothing;
    `_prepare_response_content` is called from one and means everything. Cached on the graph."""
    cache = getattr(graph, "_gate_rarity", None)
    if cache is None:
        tests = [f for f, n in graph.files.items() if n.is_test]
        per_name: dict[str, set] = defaultdict(set)
        for n, quals in graph.callers.items():
            for q in quals:
                f = graph.symbols[q].file
                if graph.files[f].is_test:
                    per_name[n].add(f)
        n_tests = max(1, len(tests))
        cache = {n: max(0.0, math.log(n_tests / (1 + len(fs))) / math.log(n_tests + 1)) for n, fs in per_name.items()}
        graph._gate_rarity = cache
    return cache.get(name, 1.0)


def implicated_tests(graph: CodeGraph, targets, hops=2, use_imports=True, use_docs=True, use_twin=True,
                     use_calls=True):
    """Return {test_file: (score, [(score, reason), ...])}."""
    credits: dict[str, dict] = defaultdict(dict)
    reasons: dict[str, dict] = defaultdict(dict)

    def credit(f, score, reason, kind, src):
        key = (kind, src)
        if score > credits[f].get(key, 0.0):
            credits[f][key] = score
            reasons[f][key] = reason

    def is_test(f):
        return graph.files[f].is_test

    frontier = [(t, 1.0) for t in targets if t[0] != "newfile"]
    for hop in range(1, hops + 1):
        decay = HOP_DECAY ** (hop - 1)
        nxt = []
        for target, strength in frontier:
            if target[0] == "sym":
                sym = graph.symbols[target[1]]
                n_same_name = max(1, len(graph.by_name.get(sym.name, ())))
                damp = min(1.0, 2.0 / n_same_name)  # callers are keyed by short name; same-named symbols dilute it
                dunder = sym.name.startswith("__") and sym.name.endswith("__")
                if use_calls and not dunder:
                    callers = sorted(graph.callers.get(sym.name, ()))
                    for q in callers[:MAX_FANOUT * 4]:
                        cs = graph.symbols[q]
                        if cs.qual == sym.qual:
                            continue
                        if is_test(cs.file):
                            credit(cs.file, strength * W_TEST_CALL * decay * damp * name_rarity(graph, sym.name), f"{cs.qual} calls {sym.name}", "test_call", sym.qual)
                        elif hop < hops:
                            nxt.append((("sym", q), strength * W_CALLED_BY * decay * damp))
                if use_imports:
                    for f in sorted(graph.name_importers.get(sym.name, ())):
                        if is_test(f):
                            credit(f, strength * W_TEST_NAME_IMPORT * decay * damp, f"imports the name {sym.name}", "test_name_import", sym.qual)
                    for f in sorted(graph.importers.get(sym.file, ())):
                        fn = graph.files[f]
                        if fn.is_test:
                            w = W_TEST_MOD_IMPORT * (1.0 if sym.name in fn.used_names else 0.5)
                            credit(f, strength * w * decay, f"imports {sym.file}", "test_mod_import", sym.file)
                        elif not fn.is_docs and hop < hops and sym.name in fn.used_names:
                            nxt.append((("file", f), strength * W_IMPORTED_BY * decay))
                if use_docs:
                    for d in sorted(graph.name_importers.get(sym.name, ())):
                        if graph.files[d].is_docs:
                            for t in sorted(graph.docs_tested_by.get(d, ())):
                                credit(t, strength * W_DOCS_TEST * decay * damp, f"imports docs example {d}, which uses {sym.name}", "docs_test", d)
                if use_twin:
                    tw = graph.twin_of.get(sym.file)
                    if tw:
                        twins = [q for q in graph.files[tw].symbols if graph.symbols[q].name == sym.name]
                        if twins and hop < hops:
                            nxt.append((("sym", twins[0]), strength * W_TWIN * decay))
            else:  # ("file", rel)
                rel = target[1]
                for f in sorted(graph.importers.get(rel, ())):
                    fn = graph.files[f]
                    if fn.is_test:
                        credit(f, strength * W_TEST_MOD_IMPORT * decay, f"imports {rel}", "test_mod_import", rel)
                    elif fn.is_docs and use_docs:
                        for t in sorted(graph.docs_tested_by.get(f, ())):
                            credit(t, strength * W_DOCS_TEST * decay, f"imports docs example {f}, which imports {rel}", "docs_test", f)
                    elif hop < hops and not rel.endswith("__init__.py"):
                        nxt.append((("file", f), strength * W_IMPORTED_BY * decay))
                if use_twin and rel in graph.twin_of and hop < hops:
                    nxt.append((("file", graph.twin_of[rel]), strength * W_TWIN * decay))
        frontier = nxt
    out = {}
    for f, edges in credits.items():
        ranked = sorted(edges.items(), key=lambda kv: -kv[1])
        best = ranked[0][1]
        rest = sum(v for _, v in ranked[1:])
        out[f] = (best + 0.3 * rest, [(v, reasons[f][k]) for k, v in ranked])
    return out


def rank_tests(scored, top=5):
    rows = sorted(((s, f, rs[0][1] if rs else "") for f, (s, rs) in scored.items()), key=lambda r: (-r[0], r[1]))
    return [(f, round(s, 3), r) for s, f, r in rows[:top]], [f for _, f, _ in rows]


# ----- 3. the verdict --------------------------------------------------------------------------------
def symbol_features(graph: CodeGraph, qual: str):
    sym = graph.symbols[qual]
    callers = {q for q in graph.callers.get(sym.name, ()) if q != qual and not graph.files[graph.symbols[q].file].is_test}
    n_same = len(graph.by_name.get(sym.name, ()))
    fan_in = len(callers) if n_same <= 1 else round(len(callers) / n_same)
    importers = {f for f in graph.importers.get(sym.file, ()) if not graph.files[f].is_test and not graph.files[f].is_docs}
    private = sym.name.startswith("_") or any(p.startswith("_") for p in sym.qual.split(".")[:-1]) or graph.files[sym.file].is_test
    return {"qual": qual, "file": sym.file, "kind": sym.kind, "is_async": sym.is_async, "public": not private,
            "fan_in": fan_in, "n_importers": len(importers), "n_same_name": n_same}


def verdict(graph: CodeGraph, targets, scored, top=5) -> dict:
    tests, _ = rank_tests(scored, top=top)
    feats = [symbol_features(graph, t[1]) for t in targets if t[0] == "sym"]
    n_new = sum(1 for t in targets if t[0] == "newfile")
    exposed = [f for f in feats if f["public"] and (f["fan_in"] + f["n_importers"]) >= ASK_FAN_IN]
    if tests:
        v = "WARN"
    elif exposed:
        v = "ASK"
    else:
        v = "ALLOW"
    return {"verdict": v, "tests": tests, "symbols": feats, "n_new_files": n_new,
            "n_test_files_in_repo": sum(1 for f in graph.files.values() if f.is_test)}


def format_verdict(res: dict) -> str:
    lines = [f"EDIT GATE: {res['verdict']}"]
    if res["symbols"]:
        lines.append("edited: " + ", ".join(f"{s['qual']} ({'public' if s['public'] else 'private'}, {s['fan_in']} callers)" for s in res["symbols"][:6]))
    if res["n_new_files"]:
        lines.append(f"{res['n_new_files']} new file(s): nothing in the graph to check yet")
    if res["tests"]:
        lines.append(f"run these before you submit ({len(res['tests'])} of {res['n_test_files_in_repo']} test files):")
        for i, (f, s, r) in enumerate(res["tests"], 1):
            lines.append(f"  {i}. {f}  --  {r}")
    elif res["verdict"] == "ASK":
        lines.append("a public symbol with many callers and no test reaches it: check the callers before you submit")
    else:
        lines.append("no test reaches this edit; it is private with few callers")
    return "\n".join(lines)


# ----- 4. near-miss decoys (the edits an agent makes by mistake) -------------------------------------
def decoy_for(graph: CodeGraph, qual: str) -> tuple[str, str] | None:
    """The symbol an agent would edit by mistake: the same short name in another file if one exists
    (the ambiguity Ember hit), else the sibling in the same file whose name is closest."""
    sym = graph.symbols[qual]
    same = sorted(q for q in graph.by_name.get(sym.name, ()) if q != qual and graph.symbols[q].file != sym.file
                  and not graph.files[graph.symbols[q].file].is_test and not graph.files[graph.symbols[q].file].is_docs)
    if same:
        return same[0], "same_name_other_file"
    sibs = [q for q in graph.files[sym.file].symbols if q != qual and graph.symbols[q].kind == sym.kind]
    if not sibs:
        sibs = [q for q in graph.files[sym.file].symbols if q != qual]
    if not sibs:
        return None
    best = max(sibs, key=lambda q: (difflib.SequenceMatcher(None, graph.symbols[q].name, sym.name).ratio(), -len(q)))
    return best, "closest_sibling"


# ----- CLI -----------------------------------------------------------------------------------------
def gate(repo: str, patch_text: str | None = None, symbol: str | None = None, top=5, graph: CodeGraph | None = None):
    g = graph or CodeGraph(repo).build()
    t0 = time.perf_counter()
    if symbol:
        if symbol not in g.symbols:
            cands = sorted(q for q in g.symbols if q.endswith("." + symbol) or q == symbol)
            if not cands:
                return {"error": f"symbol not found: {symbol}"}
            symbol = cands[0]
        targets = [("sym", symbol)]
    else:
        targets = edited_targets(g, parse_patch(patch_text or ""))
    scored = implicated_tests(g, targets)
    res = verdict(g, targets, scored, top=top)
    res["targets"] = targets
    res["walk_seconds"] = round(time.perf_counter() - t0, 4)
    res["build_seconds"] = round(g.build_seconds, 3)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--patch", help="unified diff file, or - for stdin")
    ap.add_argument("--symbol", help="a qualified or short symbol name instead of a patch")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.patch and not a.symbol:
        ap.error("give --patch or --symbol")
    text = None
    if a.patch:
        text = sys.stdin.read() if a.patch == "-" else open(a.patch, encoding="utf8", errors="replace").read()
    res = gate(a.repo, patch_text=text, symbol=a.symbol, top=a.top)
    if "error" in res:
        print(res["error"], file=sys.stderr)
        return 1
    print(json.dumps(res, indent=1) if a.json else format_verdict(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
