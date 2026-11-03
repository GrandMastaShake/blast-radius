#!/usr/bin/env python3
"""Offline edit-set benchmark for Blast Radius (PAPER.md section 4). CPU only, standard library only.

Inputs
  --tasks   tasks.jsonl from the competition (instance_id, repo, base_commit, problem_statement).
            Competition data: keep it under data/private/, never redistribute.
  --gold    data/ripple_129.csv (gold files per task, from Jha's index)
  --repos   folder holding clones named fastapi/ requests/ rich/ httpx/
  --out     folder for bench_per_task.csv and bench_summary.json
  --only    optional comma list of instance_ids (smoke runs)
  --issues  optional JSON {instance_id: issue_text} used instead of tasks.jsonl (smoke runs)

For each task the clone is checked out at base_commit (git checkout, read-only use), then:
  keyword      grep-style: issue words, files ranked by distinct words hit (Ember's search today;
               skips tests/ and docs/ like Ember's prompt does)
  bm25         BM25 over file contents, query = issue tokens (Jha's strongest baseline, re-implemented)
  blast        Blast Radius; ablations: blast_no_twin, blast_no_docs, blast_no_async, blast_no_calls

Metrics per task: recall@3, recall@8 over gold files that exist at base_commit; full coverage at 8;
ripple recall (gold files beyond the first-ranked gold hit) at 8. Gold files that do not exist at
base (new modules) are counted and excluded from the denominators.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blast_radius import CodeGraph, STOPWORDS, blast_radius  # noqa: E402

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
REPO_DIR = {"fastapi/fastapi": "fastapi", "psf/requests": "requests", "Textualize/rich": "rich", "encode/httpx": "httpx"}


def issue_tokens(text: str):
    toks = []
    for t in TOKEN_RE.findall(text):
        for part in re.split(r"_|(?<=[a-z0-9])(?=[A-Z])", t):
            p = part.lower()
            if len(p) >= 3 and p not in STOPWORDS:
                toks.append(p)
        tl = t.lower()
        if len(tl) >= 3 and tl not in STOPWORDS:
            toks.append(tl)
    return toks


def read_corpus(graph: CodeGraph, skip_tests_docs: bool):
    corpus = {}
    for rel, node in graph.files.items():
        if skip_tests_docs and (node.is_test or rel.startswith("docs")):
            continue
        try:
            with open(os.path.join(graph.root, rel), "r", encoding="utf8", errors="replace") as fh:
                corpus[rel] = fh.read()
        except OSError:
            pass
    return corpus


def keyword_rank(issue: str, corpus: dict[str, str]):
    words = sorted({w for w in issue_tokens(issue) if len(w) >= 4})[:40]
    scores = []
    for rel, text in corpus.items():
        low = text.lower()
        distinct = sum(1 for w in words if w in low)
        if distinct:
            total = sum(low.count(w) for w in words)
            scores.append((distinct, total, rel))
    scores.sort(key=lambda r: (-r[0], -r[1], r[2]))
    return [r[2] for r in scores]


def bm25_rank(issue: str, corpus: dict[str, str], k1=1.5, b=0.75):
    docs = {}
    df = Counter()
    for rel, text in corpus.items():
        toks = [t.lower() for t in TOKEN_RE.findall(text)]
        tf = Counter(toks)
        docs[rel] = (tf, len(toks))
        df.update(tf.keys())
    n = len(docs) or 1
    avgdl = (sum(l for _, l in docs.values()) / n) or 1
    q = Counter(issue_tokens(issue))
    scores = []
    for rel, (tf, dl) in docs.items():
        s = 0.0
        for term, qf in q.items():
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            f = tf[term]
            s += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / avgdl))
        if s > 0:
            scores.append((s, rel))
    scores.sort(key=lambda r: (-r[0], r[1]))
    return [r[1] for r in scores]


def metrics(ranked: list[str], gold: set[str]):
    if not gold:
        return None
    top3, top8 = set(ranked[:3]), set(ranked[:8])
    r3 = len(gold & top3) / len(gold)
    r8 = len(gold & top8) / len(gold)
    full = 1.0 if gold <= top8 else 0.0
    # ripple recall: on tasks with more than one gold file, the share of the OTHER gold files in the
    # top 8 (the best-ranked gold hit, if any, is the splash and does not count). Denominator |gold|-1,
    # the same for every method, so the column is comparable across rows.
    hits = len(gold & top8)
    ripple = ((hits - 1) / (len(gold) - 1)) if len(gold) > 1 and hits else (0.0 if len(gold) > 1 else None)
    return {"recall@3": r3, "recall@8": r8, "full@8": full, "ripple@8": ripple}


def git(repo_dir, *args):
    return subprocess.run(["git", "-C", repo_dir, *args], check=True, capture_output=True, text=True).stdout


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tasks")
    ap.add_argument("--issues")
    ap.add_argument("--gold", required=True)
    ap.add_argument("--repos", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only")
    ap.add_argument("--top", type=int, default=8)
    a = ap.parse_args(argv)

    gold_rows = {r["instance_id"]: r for r in csv.DictReader(open(a.gold, encoding="utf8"))}
    issues = {}
    if a.tasks:
        for line in open(a.tasks, encoding="utf8"):
            if line.strip():
                t = json.loads(line)
                issues[t["instance_id"]] = t.get("problem_statement", "")
    if a.issues:
        issues.update(json.load(open(a.issues, encoding="utf8")))
    only = set(a.only.split(",")) if a.only else None
    ids = [i for i in gold_rows if (only is None or i in only) and i in issues]
    missing = [i for i in gold_rows if (only is None or i in only) and i not in issues]
    if missing:
        print(f"no issue text for {len(missing)} tasks (skipped)", file=sys.stderr)
    os.makedirs(a.out, exist_ok=True)

    methods = ["keyword", "bm25", "blast", "blast_no_twin", "blast_no_docs", "blast_no_calls", "blast_no_async"]
    per_task = []
    for i, iid in enumerate(ids, 1):
        g = gold_rows[iid]
        repo_dir = os.path.join(a.repos, g["repo"])
        try:
            git(repo_dir, "checkout", "-q", "--force", g["base_commit"])
        except subprocess.CalledProcessError as e:
            print(f"{iid}: cannot checkout {g['base_commit'][:10]} ({e.stderr.strip()[:80]})", file=sys.stderr)
            per_task.append({"instance_id": iid, "error": "checkout"})
            continue
        gold_all = set(g["gold_files"].split(";"))
        gold = {f for f in gold_all if os.path.exists(os.path.join(repo_dir, f))}
        new_files = len(gold_all - gold)
        new_docs = sum(1 for f in gold_all - gold if f.startswith("docs_src/"))
        issue = issues[iid]
        t0 = time.perf_counter()
        graph = CodeGraph(repo_dir).build()
        graph_noasync = None
        corpus_agent = read_corpus(graph, skip_tests_docs=True)
        corpus_all = {rel: txt for rel, txt in read_corpus(graph, skip_tests_docs=False).items() if not graph.files[rel].is_test}
        ranked = {
            "keyword": keyword_rank(issue, corpus_agent),
            "bm25": bm25_rank(issue, corpus_all),
        }
        br = blast_radius(repo_dir, issue, top=a.top, graph=graph)
        ranked["blast"] = br["ranked_all"]
        ranked["blast_no_twin"] = blast_radius(repo_dir, issue, top=a.top, graph=graph, use_twin=False)["ranked_all"]
        ranked["blast_no_docs"] = blast_radius(repo_dir, issue, top=a.top, graph=graph, use_docs=False)["ranked_all"]
        ranked["blast_no_calls"] = blast_radius(repo_dir, issue, top=a.top, graph=graph, use_calls=False)["ranked_all"]
        graph_noasync = CodeGraph(repo_dir, include_async=False).build()
        ranked["blast_no_async"] = blast_radius(repo_dir, issue, top=a.top, graph=graph_noasync)["ranked_all"]
        row = {
            "instance_id": iid, "repo": g["repo"], "n_gold": len(gold_all), "n_gold_at_base": len(gold),
            "n_new_files": new_files, "n_new_docs_files": new_docs, "n_seeds": br["n_seeds"], "build_s": br["build_seconds"],
            "walk_s": br["walk_seconds"], "n_files": br["n_files"], "n_symbols": br["n_symbols"],
            "seconds_total": round(time.perf_counter() - t0, 2),
            "map": " | ".join(f"{m['file']} ({m['reason'][:50]})" for m in br["map"]),
        }
        for m in methods:
            met = metrics(ranked[m], gold)
            for k in ("recall@3", "recall@8", "full@8", "ripple@8"):
                row[f"{m}:{k}"] = "" if (met is None or met[k] is None) else round(met[k], 4)
        per_task.append(row)
        print(f"[{i}/{len(ids)}] {iid}: gold {len(gold)}(+{new_files} new) seeds {br['n_seeds']} "
              f"blast r8={row['blast:recall@8']} bm25 r8={row['bm25:recall@8']} kw r8={row['keyword:recall@8']} "
              f"({row['seconds_total']}s)", flush=True)

    fields = sorted({k for r in per_task for k in r}, key=lambda k: (k != "instance_id", k))
    with open(os.path.join(a.out, "bench_per_task.csv"), "w", newline="", encoding="utf8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(per_task)

    summary = {"n_tasks": len([r for r in per_task if "error" not in r]), "methods": {}}
    ok = [r for r in per_task if "error" not in r]
    for m in methods:
        agg = {}
        for k in ("recall@3", "recall@8", "full@8", "ripple@8"):
            vals = [float(r[f"{m}:{k}"]) for r in ok if r.get(f"{m}:{k}") not in ("", None)]
            agg[k] = round(sum(vals) / len(vals), 4) if vals else None
            agg[k + "_n"] = len(vals)
        summary["methods"][m] = agg
    summary["no_seed_tasks"] = sum(1 for r in ok if r["n_seeds"] == 0)
    summary["tasks_with_new_files"] = sum(1 for r in ok if r["n_new_files"])
    summary["median_build_s"] = sorted(r["build_s"] for r in ok)[len(ok) // 2] if ok else None
    summary["median_walk_s"] = sorted(r["walk_s"] for r in ok)[len(ok) // 2] if ok else None
    with open(os.path.join(a.out, "bench_summary.json"), "w", encoding="utf8") as fh:
        json.dump(summary, fh, indent=1)
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
