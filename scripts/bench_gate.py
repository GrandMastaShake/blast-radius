#!/usr/bin/env python3
"""Offline benchmark for the Edit Gate. CPU only, standard library only.

For each of the 129 public tasks: check the clone out at base_commit, map the gold patch onto the
symbols it edits, and ask every method for the test files to run. Score against the test files the
task's test_patch touches (the tests the competition runs in Phase 2).

Methods
  mirror        naming only: tests/test_<stem>.py and friends for each edited file
  grep          Ember's habit: test files that mention an edited symbol's name, most names first
  gate_shipped  the walk on a graph like the competition's: calls edges only, async defs dropped
  gate_noasync  the full walk, async defs dropped (isolates the async hole)
  gate          the full walk: test calls, test imports, docs examples, twins, one hop through callers

Also, per task: the gate's verdict on the gold edit (friction), and the same walk from a near-miss
decoy edit (the same short name in another file, or the closest sibling), to see whether the test
list separates the right edit from the wrong one.

    python -I bench_gate.py --tasks data/private/tasks.jsonl --repos data/private/repos --out data/gate
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blast_radius import CodeGraph  # noqa: E402
from edit_gate import decoy_for, edited_targets, implicated_tests, parse_patch, rank_tests, verdict  # noqa: E402

REPO_DIR = {"fastapi/fastapi": "fastapi", "psf/requests": "requests", "Textualize/rich": "rich", "encode/httpx": "httpx"}
METHODS = ["mirror", "grep", "gate_shipped", "gate_noasync", "gate", "gate_mirror"]
KS = (1, 3, 5)
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def git(repo_dir, *args):
    return subprocess.run(["git", "-C", repo_dir, *args], check=True, capture_output=True, text=True).stdout


def mirror_rank(graph: CodeGraph, targets):
    """Test files whose name mirrors an edited file: test_<stem>.py beats a path match beats a stem substring."""
    scores = Counter()
    tests = [f for f, n in graph.files.items() if n.is_test]
    for kind, t in targets:
        rel = graph.symbols[t].file if kind == "sym" else t
        stem = os.path.basename(rel)[:-3].lstrip("_").lower()
        if stem == "__init__" or not stem:
            stem = rel.split("/")[-2].lower() if "/" in rel else stem
        parts = [p.lower() for p in rel[:-3].split("/") if p not in ("src",)]
        for f in tests:
            fs = os.path.basename(f)[:-3].lower()
            if fs in (f"test_{stem}", f"{stem}_test"):
                scores[f] += 3
            elif stem in fs.split("_") or fs.replace("test_", "") == stem:
                scores[f] += 2
            elif len(stem) >= 4 and stem in fs:
                scores[f] += 1
            elif len(parts) > 1 and parts[-2] in f.lower().split("/"):
                scores[f] += 0.5
    return [f for f, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))]


def grep_rank(graph: CodeGraph, targets):
    names = set()
    for kind, t in targets:
        if kind == "sym":
            s = graph.symbols[t]
            if not (s.name.startswith("__") and s.name.endswith("__")):
                names.add(s.name)
        else:
            names.add(os.path.basename(t)[:-3])
    names = {n for n in names if len(n) >= 3}
    scores = Counter()
    for f, n in graph.files.items():
        if not n.is_test or not names:
            continue
        words = set(WORD.findall(graph.text[f].decode("utf8", errors="replace")))
        hit = len(names & words)
        if hit:
            scores[f] = hit
    return [f for f, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))]


def interleave(a, b):
    """a's ranking first, b's filling the gaps: the practical gate (graph, then naming)."""
    out, seen = [], set()
    for x in a + b:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def reach_class(graph: CodeGraph, targets, test_file, reached=frozenset()):
    """How, if at all, a test file is linked to the edited symbols in the graph: the best of
    calls > name_import > mod_import > docs > indirect (reached only through a hop) > none.
    Says why a miss is a miss."""
    best = "indirect" if test_file in reached else "none"
    order = {"none": 0, "indirect": 1, "docs": 2, "mod_import": 3, "name_import": 4, "calls": 5}
    tnode = graph.files[test_file]
    tsyms = set(tnode.symbols)
    for kind, t in targets:
        if kind == "sym":
            sym = graph.symbols[t]
            c = "none"
            if tsyms & graph.callers.get(sym.name, set()):
                c = "calls"
            elif sym.name in tnode.imported_names:
                c = "name_import"
            elif test_file in graph.importers.get(sym.file, set()):
                c = "mod_import"
            elif any(test_file in graph.docs_tested_by.get(d, set()) for d in graph.name_importers.get(sym.name, set()) if graph.files[d].is_docs):
                c = "docs"
        elif kind == "file":
            c = "mod_import" if test_file in graph.importers.get(t, set()) else "none"
        else:
            c = "none"
        if order[c] > order[best]:
            best = c
    return best


def metrics(ranked, targets_all, targets_existing, n_tests):
    m = {}
    for k in KS:
        top = set(ranked[:k])
        m[f"recall@{k}"] = len(targets_all & top) / len(targets_all)
        m[f"hit@{k}"] = 1.0 if targets_all & top else 0.0
    m["recall_existing@5"] = (len(targets_existing & set(ranked[:5])) / len(targets_existing)) if targets_existing else None
    m["named"] = min(5, len(ranked))
    m["share_of_suite"] = (min(5, len(ranked)) / n_tests) if n_tests else None
    return m


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--repos", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only")
    a = ap.parse_args(argv)
    tasks = [json.loads(l) for l in open(a.tasks, encoding="utf8") if l.strip()]
    only = set(a.only.split(",")) if a.only else None
    tasks = [t for t in tasks if only is None or t["instance_id"] in only]
    os.makedirs(a.out, exist_ok=True)

    rows = []
    for i, t in enumerate(tasks, 1):
        iid = t["instance_id"]
        repo_dir = os.path.join(a.repos, REPO_DIR[t["repo"]])
        t0 = time.perf_counter()
        try:
            git(repo_dir, "checkout", "-q", "--force", t["base_commit"])
        except subprocess.CalledProcessError as e:
            print(f"{iid}: cannot checkout ({e.stderr.strip()[:80]})", file=sys.stderr)
            rows.append({"instance_id": iid, "error": "checkout"})
            continue
        graph = CodeGraph(repo_dir).build()
        graph_noasync = CodeGraph(repo_dir, include_async=False).build()
        n_tests = sum(1 for f in graph.files.values() if f.is_test)

        pf = parse_patch(t["patch"])
        targets = edited_targets(graph, pf)
        targets_na = edited_targets(graph_noasync, pf)
        tp = parse_patch(t["test_patch"])
        targets_tests_all = {f for f in tp if f.endswith(".py")}
        targets_tests_existing = {f for f in targets_tests_all if f in graph.files}
        if not targets_tests_all:
            rows.append({"instance_id": iid, "error": "no test files in test_patch"})
            continue

        ranked = {
            "mirror": mirror_rank(graph, targets),
            "grep": grep_rank(graph, targets),
            "gate_shipped": rank_tests(implicated_tests(graph_noasync, targets_na, use_imports=False, use_docs=False, use_twin=False), top=5)[1],
            "gate_noasync": rank_tests(implicated_tests(graph_noasync, targets_na), top=5)[1],
        }
        t_walk = time.perf_counter()
        scored_gold = implicated_tests(graph, targets)
        walk_s = time.perf_counter() - t_walk
        ranked["gate"] = rank_tests(scored_gold, top=5)[1]
        ranked["gate_mirror"] = interleave(ranked["gate"][:5], ranked["mirror"])
        v = verdict(graph, targets, scored_gold, top=5)

        # near-miss decoy: swap every edited symbol for its decoy, keep file-level targets
        decoy_targets, decoy_kinds = [], []
        for kind, q in targets:
            if kind == "sym":
                d = decoy_for(graph, q)
                if d:
                    decoy_targets.append(("sym", d[0]))
                    decoy_kinds.append(d[1])
            elif kind == "file":
                decoy_targets.append((kind, q))
        decoy_ranked = rank_tests(implicated_tests(graph, decoy_targets), top=5)[1] if decoy_targets else []
        decoy_v = verdict(graph, decoy_targets, implicated_tests(graph, decoy_targets), top=5) if decoy_targets else None

        row = {
            "instance_id": iid, "repo": REPO_DIR[t["repo"]], "base_commit": t["base_commit"],
            "n_edit_files": len([f for f in pf if f.endswith(".py")]), "n_new_files": sum(1 for f in pf.values() if f["new"]),
            "n_targets": len(targets), "n_sym_targets": sum(1 for k, _ in targets if k == "sym"),
            "n_file_targets": sum(1 for k, _ in targets if k == "file"),
            "n_async_targets": sum(1 for k, q in targets if k == "sym" and graph.symbols[q].is_async),
            "edited": ";".join(q for _, q in targets),
            "n_test_targets": len(targets_tests_all), "n_test_targets_existing": len(targets_tests_existing),
            "test_targets": ";".join(sorted(targets_tests_all)), "n_test_files": n_tests,
            "verdict": v["verdict"], "gate_tests": ";".join(f for f, _, _ in v["tests"]),
            "gate_reason_1": v["tests"][0][2] if v["tests"] else "",
            "max_fan_in": max((s["fan_in"] for s in v["symbols"]), default=0),
            "any_public": int(any(s["public"] for s in v["symbols"])),
            "decoy_kinds": ";".join(decoy_kinds), "decoy_edited": ";".join(q for _, q in decoy_targets),
            "decoy_verdict": decoy_v["verdict"] if decoy_v else "",
            "seconds": round(time.perf_counter() - t0, 2), "build_s": round(graph.build_seconds, 3), "walk_s": round(walk_s, 4),
            "decoy_tests": ";".join(decoy_ranked[:5]),
            "target_reach": ";".join(f"{f}={reach_class(graph, targets, f, set(scored_gold))}" for f in sorted(targets_tests_existing)),
        }
        for m in METHODS:
            met = metrics(ranked[m], targets_tests_all, targets_tests_existing, n_tests)
            for k, val in met.items():
                row[f"{m}:{k}"] = "" if val is None else round(val, 4)
        if decoy_targets:
            met = metrics(decoy_ranked, targets_tests_all, targets_tests_existing, n_tests)
            for k, val in met.items():
                row[f"decoy:{k}"] = "" if val is None else round(val, 4)
        rows.append(row)
        print(f"[{i}/{len(tasks)}] {iid}: targets {len(targets)} ({row['n_sym_targets']} sym) tests {len(targets_tests_all)}"
              f" ({len(targets_tests_existing)} exist) gate r5={row['gate:recall@5']} shipped r5={row['gate_shipped:recall@5']}"
              f" grep r5={row['grep:recall@5']} mirror r5={row['mirror:recall@5']} verdict {v['verdict']} ({row['seconds']}s)", flush=True)

    fields = sorted({k for r in rows for k in r}, key=lambda k: (k != "instance_id", k))
    with open(os.path.join(a.out, "gate_per_task.csv"), "w", newline="", encoding="utf8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    ok = [r for r in rows if "error" not in r]
    summary = {"n_tasks": len(ok), "n_errors": len(rows) - len(ok), "methods": {}, "by_repo": {}}

    def agg(subset, prefix):
        out = {}
        for key in [f"recall@{k}" for k in KS] + [f"hit@{k}" for k in KS] + ["recall_existing@5", "share_of_suite", "named"]:
            vals = [float(r[f"{prefix}:{key}"]) for r in subset if r.get(f"{prefix}:{key}") not in ("", None)]
            out[key] = round(sum(vals) / len(vals), 4) if vals else None
        out["n"] = len([r for r in subset if r.get(f"{prefix}:recall@5") not in ("", None)])
        return out

    for m in METHODS:
        summary["methods"][m] = agg(ok, m)
    summary["methods"]["decoy"] = agg(ok, "decoy")
    for repo in sorted({r["repo"] for r in ok}):
        sub = [r for r in ok if r["repo"] == repo]
        summary["by_repo"][repo] = {m: agg(sub, m) for m in METHODS + ["decoy"]}
        summary["by_repo"][repo]["n"] = len(sub)
    summary["verdicts_gold"] = dict(Counter(r["verdict"] for r in ok))
    summary["verdicts_decoy"] = dict(Counter(r["decoy_verdict"] for r in ok if r["decoy_verdict"]))
    summary["decoy_kinds"] = dict(Counter(k for r in ok for k in r["decoy_kinds"].split(";") if k))
    summary["tasks_all_test_targets_new"] = sum(1 for r in ok if r["n_test_targets_existing"] == 0)
    reach = Counter()
    reach_by_repo = {}
    for r in ok:
        for item in r["target_reach"].split(";"):
            if "=" in item:
                c = item.split("=")[1]
                reach[c] += 1
                reach_by_repo.setdefault(r["repo"], Counter())[c] += 1
    summary["target_reach"] = dict(reach)
    summary["target_reach_by_repo"] = {k: dict(v) for k, v in reach_by_repo.items()}
    same = [set(r["gate_tests"].split(";")) == set(r["decoy_tests"].split(";")) for r in ok if r["decoy_tests"]]
    summary["decoy_same_list"] = sum(same)
    summary["decoy_n"] = len(same)
    summary["median_walk_s"] = sorted(r["walk_s"] for r in ok)[len(ok) // 2] if ok else None
    summary["tasks_with_new_src_files"] = sum(1 for r in ok if r["n_new_files"])
    summary["tasks_with_async_targets"] = sum(1 for r in ok if r["n_async_targets"])
    summary["tasks_file_level_only"] = sum(1 for r in ok if r["n_sym_targets"] == 0)
    summary["median_test_files"] = sorted(r["n_test_files"] for r in ok)[len(ok) // 2] if ok else None
    summary["median_seconds"] = sorted(r["seconds"] for r in ok)[len(ok) // 2] if ok else None
    with open(os.path.join(a.out, "gate_summary.json"), "w", encoding="utf8") as fh:
        json.dump(summary, fh, indent=1)
    print(json.dumps(summary["methods"], indent=1))
    print({k: v for k, v in summary.items() if k not in ("methods", "by_repo")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
