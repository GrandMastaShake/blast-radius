#!/usr/bin/env python3
"""Turn data/bench/bench_per_task.csv into the paper's tables (markdown on stdout).

    python -I -X utf8 scripts/report.py data/bench/bench_per_task.csv data/ripple_129.csv

Tables: all tasks; the 38 rippling tasks (more than one gold file); the 25 hand-read v5 tasks;
by ripple kind; no-seed tasks; runtime medians; tasks where Blast Radius and BM25 differ at full@8.
"""
import csv
import statistics
import sys
from collections import defaultdict

METHODS = ["keyword", "bm25", "blast", "blast_no_twin", "blast_no_docs", "blast_no_calls", "blast_no_async"]
LABEL = {"keyword": "Keyword search (Ember's grep)", "bm25": "File BM25", "blast": "Blast Radius",
         "blast_no_twin": "- no twin edges", "blast_no_docs": "- no docs edges",
         "blast_no_calls": "- no call edges", "blast_no_async": "- no async recovery"}
METRICS = ["recall@3", "recall@8", "full@8", "ripple@8"]


def mean(vals):
    vals = [v for v in vals if v != ""]
    return (sum(float(v) for v in vals) / len(vals), len(vals)) if vals else (None, 0)


def table(rows, title):
    print(f"\n**{title}** (n = {len(rows)})\n")
    print("| Method | Recall@3 | Recall@8 | Full coverage@8 | Ripple recall@8 |")
    print("|---|---|---|---|---|")
    for m in METHODS:
        cells = []
        for k in METRICS:
            v, n = mean(r[f"{m}:{k}"] for r in rows)
            cells.append("-" if v is None else f"{100 * v:.1f}" + (f" (n={n})" if k == "ripple@8" and n != len(rows) else ""))
        print(f"| {LABEL[m]} | " + " | ".join(cells) + " |")


def main(per_task, gold_csv):
    rows = [r for r in csv.DictReader(open(per_task, encoding="utf8")) if not r.get("error")]
    gold = {r["instance_id"]: r for r in csv.DictReader(open(gold_csv, encoding="utf8"))}
    for r in rows:
        g = gold[r["instance_id"]]
        r["kind"] = g["ripple_kind_mechanical"]
        r["in_v5"] = g["in_v5_25"] == "1"
        r["ripple"] = int(g["n_gold_files"]) > 1
    errors = [r for r in csv.DictReader(open(per_task, encoding="utf8")) if r.get("error")]
    print(f"tasks scored: {len(rows)}; checkout errors: {len(errors)} {[e['instance_id'] for e in errors]}")

    table(rows, "Table 2. Edit-set prediction, all tasks")
    table([r for r in rows if r["ripple"]], "Table 3. Rippling tasks only (more than one gold file)")
    table([r for r in rows if not r["ripple"]], "Single-file tasks only")
    table([r for r in rows if r["in_v5"]], "The 25 hand-read tasks")

    print("\n**Full coverage@8 by ripple kind** (Blast Radius / BM25 / keyword, percent)\n")
    print("| Kind | n | Blast Radius | File BM25 | Keyword |")
    print("|---|---|---|---|---|")
    by_kind = defaultdict(list)
    for r in rows:
        by_kind[r["kind"]].append(r)
    for kind, rs in sorted(by_kind.items(), key=lambda kv: -len(kv[1])):
        cells = [f"{100 * mean(x[f'{m}:full@8'] for x in rs)[0]:.0f}" for m in ("blast", "bm25", "keyword")]
        print(f"| {kind} | {len(rs)} | " + " | ".join(cells) + " |")

    no_seed = [r["instance_id"] for r in rows if r["n_seeds"] == "0"]
    print(f"\nNo-seed tasks: {len(no_seed)} {no_seed}")
    new_files = [r for r in rows if int(r["n_new_files"]) > 0]
    print(f"Tasks whose fix creates files: {len(new_files)} (gold files created: {sum(int(r['n_new_files']) for r in new_files)}, "
          f"of which docs_src: {sum(int(r.get('n_new_docs_files', 0) or 0) for r in new_files)})")
    docs_tasks = [r for r in rows if "docs_src/" in gold[r["instance_id"]]["gold_files"]]
    docs_gold = sum(gold[r["instance_id"]]["gold_files"].count("docs_src/") for r in docs_tasks)
    docs_new = sum(int(r.get("n_new_docs_files", 0) or 0) for r in docs_tasks)
    print(f"docs_src tasks: {len(docs_tasks)}; docs_src gold files: {docs_gold}, created by the fix: {docs_new}, existing at base: {docs_gold - docs_new}")
    print(f"Tasks with no gold file at base (all new): {[r['instance_id'] for r in rows if int(r['n_gold_at_base']) == 0]}")
    for k in ("build_s", "walk_s", "seconds_total"):
        vals = sorted(float(r[k]) for r in rows)
        print(f"{k}: median {statistics.median(vals):.3f}, max {vals[-1]:.3f}")
    for repo in ("fastapi", "requests", "rich", "httpx"):
        vals = sorted(float(r["build_s"]) for r in rows if r["repo"] == repo)
        if vals:
            print(f"  build_s {repo}: median {statistics.median(vals):.2f}")

    print("\nTasks where full@8 differs between Blast Radius and BM25:")
    for r in rows:
        a, b = r["blast:full@8"], r["bm25:full@8"]
        if a != b:
            print(f"  {r['instance_id']} ({r['kind']}, gold {r['n_gold_at_base']}): blast {a} bm25 {b} keyword {r['keyword:full@8']}")

    print("\nRippling tasks Ember was given (12) and whether each method covers them fully:")
    for r in rows:
        if r["ripple"] and (gold[r["instance_id"]]["in_v5_25"] == "1" or gold[r["instance_id"]]["in_v6_33"] == "1"):
            print(f"  {r['instance_id']} gold {r['n_gold_at_base']}(+{r['n_new_files']} new): blast r8 {r['blast:recall@8']} full {r['blast:full@8']} | bm25 r8 {r['bm25:recall@8']} | kw r8 {r['keyword:recall@8']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
