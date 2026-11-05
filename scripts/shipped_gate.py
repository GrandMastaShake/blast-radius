#!/usr/bin/env python3
"""Edit Gate on the competition's own graphs and embeddings (runs in a Kaggle CPU notebook).

Inputs, all from the competition mount:
  tasks.jsonl                 129 tasks with patch and test_patch
  graphs/<instance_id>.json   NetworkX node-link JSON: nodes[{id, name, text}], edges[{source, target, type, key}]
  embeddings/<instance_id>.npz  one float32[256] per node id
  snapshots/<instance_id>.tgz   the checkout at base_commit (only its .py files are read, with `ast`)

For each task: map the gold patch onto the symbols it edits (edit_gate.edited_targets on the
snapshot), look those symbols up in the shipped graph, walk `calls` edges backwards to test nodes,
and rank test files. Two more rankings use the shipped embeddings (cosine from the edited nodes to
test nodes) and our own full walk on the snapshot. Scored against the test files test_patch touches.

    python -I shipped_gate.py --tasks T --graphs G --embeddings E --snapshots S --out OUT [--only ids]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import sys
import tarfile
import tempfile
import time
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blast_radius import CodeGraph  # noqa: E402
from edit_gate import edited_targets, implicated_tests, parse_patch, rank_tests  # noqa: E402

try:
    import numpy as np
except ImportError:  # the walk needs no numpy; only the embedding ranking does
    np = None

KS = (1, 3, 5)
HOP_DECAY = 0.5
REPO_SHORT = {"fastapi/fastapi": "fastapi", "psf/requests": "requests", "Textualize/rich": "rich", "encode/httpx": "httpx"}


def find_asset(folder: str, task: dict, ext: str):
    """The data page says graphs/ and embeddings/ hold a task-named copy and a commit-named copy of
    each file; on the Kaggle mount only the commit-named ones (<repo>_<base_commit>) are present."""
    short = REPO_SHORT.get(task["repo"], task["repo"].split("/")[-1])
    for name in (f"{task['instance_id']}{ext}", f"{short}_{task['base_commit']}{ext}"):
        p = os.path.join(folder, name)
        if os.path.exists(p):
            return p
    return os.path.join(folder, f"{task['instance_id']}{ext}")


# ----- snapshot -> checkout dir (py files only) ------------------------------------------------------
def extract_py(tgz_path: str, dest: str) -> str:
    """Extract only .py members (no symlinks, no absolute paths) under dest; return the repo root."""
    with tarfile.open(tgz_path, "r:*") as tf:
        members = []
        for m in tf.getmembers():
            if not m.isfile() or not m.name.endswith(".py") or m.name.startswith(("/", "..")) or ".." in m.name.split("/"):
                continue
            members.append(m)
        try:
            tf.extractall(dest, members=members, filter="data")
        except TypeError:  # Python < 3.12
            tf.extractall(dest, members=members)
    # the archive may wrap everything in one top folder
    entries = [e for e in os.listdir(dest) if not e.startswith(".")]
    if len(entries) == 1 and os.path.isdir(os.path.join(dest, entries[0])):
        return os.path.join(dest, entries[0])
    return dest


# ----- shipped graph ----------------------------------------------------------------------------------
class ShippedGraph:
    def __init__(self, path: str):
        with open(path, encoding="utf8") as fh:
            data = json.load(fh)
        self.meta = {k: data.get(k) for k in ("directed", "multigraph", "graph")}
        nodes = data.get("nodes", [])
        self.ids = {n["id"] for n in nodes}
        self.text_len = {n["id"]: len(n.get("text") or "") for n in nodes}
        self.callers: dict[str, set] = defaultdict(set)   # target -> sources (who calls it)
        self.callees: dict[str, set] = defaultdict(set)
        self.edge_types = Counter()
        for e in data.get("edges", data.get("links", [])):
            t = e.get("type", "")
            self.edge_types[t] += 1
            self.callers[e["target"]].add(e["source"])
            self.callees[e["source"]].add(e["target"])
        self.by_suffix: dict[str, set] = defaultdict(set)
        for i in self.ids:
            parts = i.split(".")
            for k in range(1, min(4, len(parts)) + 1):
                self.by_suffix[".".join(parts[-k:])].add(i)
        self.n_nodes, self.n_edges = len(self.ids), sum(self.edge_types.values())

    def lookup(self, qual: str):
        """exact id; else the id with the same trailing 2-4 segments if unique (docs_src ids drop their prefix)."""
        if qual in self.ids:
            return qual
        parts = qual.split(".")
        for k in range(min(4, len(parts)), 1, -1):
            c = self.by_suffix.get(".".join(parts[-k:]), ())
            if len(c) == 1:
                return next(iter(c))
        return None


def module_index(repo_root: str):
    """module name -> repo-relative path for every .py file (same naming as CodeGraph.module_name)."""
    idx = {}
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("__pycache__", "node_modules", "build", "dist")]
        for fn in filenames:
            if fn.endswith(".py"):
                rel = os.path.relpath(os.path.join(dirpath, fn), repo_root).replace(os.sep, "/")
                idx[CodeGraph.module_name(rel)] = rel
    return idx


def node_file(node_id: str, modules: dict[str, str]):
    parts = node_id.split(".")
    for k in range(len(parts), 0, -1):
        m = ".".join(parts[:k])
        if m in modules:
            return modules[m]
        # docs_src ids drop their top folder; try with it
        if "docs_src." + m in modules:
            return modules["docs_src." + m]
    return None


def is_test_file(rel: str) -> bool:
    parts = rel.split("/")
    return any(p in ("tests", "test") for p in parts[:-1]) or parts[-1].startswith("test_") or parts[-1].endswith("_test.py")


# ----- rankings ----------------------------------------------------------------------------------------
def walk_shipped(sg: ShippedGraph, start_nodes, modules, hops=2, max_fanout=200):
    """Reverse walk over calls edges: who calls the edited symbols, then who calls them; credit test files."""
    credits: dict[str, float] = defaultdict(float)
    reasons: dict[str, str] = {}
    frontier = [(n, 1.0) for n in start_nodes]
    seen = set(start_nodes)
    for hop in range(1, hops + 1):
        decay = HOP_DECAY ** (hop - 1)
        nxt = []
        for n, s in frontier:
            callers = sorted(sg.callers.get(n, ()))
            damp = 1.0 if len(callers) <= 40 else (40 / len(callers))
            for c in callers[:max_fanout]:
                f = node_file(c, modules)
                if f is None:
                    continue
                if is_test_file(f):
                    sc = s * decay * damp
                    if sc > credits[f]:
                        credits[f] = sc
                        reasons[f] = f"{c} calls {n.split('.')[-1]}"
                elif c not in seen:
                    seen.add(c)
                    nxt.append((c, s * 0.55 * decay * damp))
        frontier = nxt
    ranked = sorted(credits, key=lambda f: (-credits[f], f))
    return ranked, reasons


def embedding_rank(npz, start_nodes, test_nodes_by_file):
    """Cosine from each edited node's vector to every test node; a file scores its best test node."""
    if np is None or not start_nodes:
        return [], None
    vecs = []
    for n in start_nodes:
        if n in npz.files:
            v = np.asarray(npz[n], dtype=np.float32).ravel()
            if v.size:
                vecs.append(v / (np.linalg.norm(v) + 1e-9))
    if not vecs:
        return [], None
    q = np.stack(vecs)
    scores = {}
    sims_all = []
    for f, nodes in test_nodes_by_file.items():
        best = -1.0
        for n in nodes:
            if n in npz.files:
                v = np.asarray(npz[n], dtype=np.float32).ravel()
                if v.size == q.shape[1]:
                    v = v / (np.linalg.norm(v) + 1e-9)
                    s = float((q @ v).max())
                    sims_all.append(s)
                    best = max(best, s)
        if best > -1.0:
            scores[f] = best
    ranked = sorted(scores, key=lambda f: (-scores[f], f))
    spread = (float(np.percentile(sims_all, 10)), float(np.median(sims_all)), float(np.percentile(sims_all, 90))) if sims_all else None
    return ranked, spread


def metrics(ranked, targets):
    m = {}
    for k in KS:
        top = set(ranked[:k])
        m[f"recall@{k}"] = len(targets & top) / len(targets)
        m[f"hit@{k}"] = 1.0 if targets & top else 0.0
    return m


# ----- driver -------------------------------------------------------------------------------------------
def run(tasks_path, graphs_dir, emb_dir, snapshots_dir, out_dir, only=None, log=print):
    tasks = [json.loads(l) for l in open(tasks_path, encoding="utf8") if l.strip()]
    if only:
        tasks = [t for t in tasks if t["instance_id"] in only]
    os.makedirs(out_dir, exist_ok=True)
    rows = []
    schema_printed = False
    for i, t in enumerate(tasks, 1):
        iid = t["instance_id"]
        t0 = time.perf_counter()
        gpath = find_asset(graphs_dir, t, ".json")
        spath = os.path.join(snapshots_dir, f"{iid}.tgz")
        epath = find_asset(emb_dir, t, ".npz")
        if not (os.path.exists(gpath) and os.path.exists(spath)):
            rows.append({"instance_id": iid, "error": "missing graph or snapshot"})
            continue
        if os.path.getsize(gpath) < 100:
            rows.append({"instance_id": iid, "error": "empty graph file"})
            continue
        sg = ShippedGraph(gpath)
        if not schema_printed:
            log(f"schema: meta={sg.meta} edge types={dict(sg.edge_types)} sample ids={sorted(sg.ids)[:3]}")
            schema_printed = True
        with tempfile.TemporaryDirectory() as tmp:
            root = extract_py(spath, tmp)
            modules = module_index(root)
            graph = CodeGraph(root).build()
            pf = parse_patch(t["patch"])
            targets = edited_targets(graph, pf)
            tp = parse_patch(t["test_patch"])
            target_tests = {f for f in tp if f.endswith(".py")}
            if not target_tests:
                rows.append({"instance_id": iid, "error": "no test files in test_patch"})
                continue
            sym_quals = [q for k, q in targets if k == "sym"]
            found = {q: sg.lookup(q) for q in sym_quals}
            start = [n for n in found.values() if n]
            n_async_missing = sum(1 for q in sym_quals if found[q] is None and graph.symbols[q].is_async)
            ranked_ship, reasons = walk_shipped(sg, start, modules)
            # test nodes by file, for the embedding ranking
            test_nodes_by_file = defaultdict(list)
            for n in sg.ids:
                f = node_file(n, modules)
                if f and is_test_file(f):
                    test_nodes_by_file[f].append(n)
            ranked_emb, spread = [], None
            if np is not None and os.path.exists(epath) and os.path.getsize(epath) > 100:
                with np.load(epath) as npz:
                    ranked_emb, spread = embedding_rank(npz, start, test_nodes_by_file)
            ranked_ours = rank_tests(implicated_tests(graph, targets), top=5)[1]
            n_test_files = sum(1 for f in graph.files.values() if f.is_test)
        row = {
            "instance_id": iid, "repo": t["repo"].split("/")[-1], "n_nodes": sg.n_nodes, "n_edges": sg.n_edges,
            "n_sym_targets": len(sym_quals), "n_found_in_shipped": len(start), "n_missing_async": n_async_missing,
            "n_test_nodes": sum(len(v) for v in test_nodes_by_file.values()), "n_test_files": n_test_files,
            "n_test_targets": len(target_tests), "test_targets": ";".join(sorted(target_tests)),
            "shipped_tests": ";".join(ranked_ship[:5]), "shipped_reason_1": reasons.get(ranked_ship[0], "") if ranked_ship else "",
            "emb_spread_p10_p50_p90": "" if spread is None else "/".join(f"{x:.3f}" for x in spread),
            "seconds": round(time.perf_counter() - t0, 2),
        }
        for name, ranked in (("shipped", ranked_ship), ("embedding", ranked_emb), ("ours", ranked_ours)):
            for k, v in metrics(ranked, target_tests).items():
                row[f"{name}:{k}"] = round(v, 4)
        rows.append(row)
        log(f"[{i}/{len(tasks)}] {iid}: edited {len(sym_quals)} found {len(start)} (async missing {n_async_missing}) "
            f"shipped r5={row['shipped:recall@5']} emb r5={row['emb:recall@5'] if 'emb:recall@5' in row else row['embedding:recall@5']} "
            f"ours r5={row['ours:recall@5']} ({row['seconds']}s)")
    fields = sorted({k for r in rows for k in r}, key=lambda k: (k != "instance_id", k))
    with open(os.path.join(out_dir, "shipped_per_task.csv"), "w", newline="", encoding="utf8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    ok = [r for r in rows if "error" not in r]
    summary = {"n_tasks": len(ok), "errors": dict(Counter(r["error"] for r in rows if "error" in r)), "methods": {}}
    for name in ("shipped", "embedding", "ours"):
        agg = {}
        for k in [f"recall@{k}" for k in KS] + [f"hit@{k}" for k in KS]:
            vals = [float(r[f"{name}:{k}"]) for r in ok]
            agg[k] = round(sum(vals) / len(vals), 4) if vals else None
        summary["methods"][name] = agg
    summary["edited_symbols"] = sum(r["n_sym_targets"] for r in ok)
    summary["edited_symbols_found_in_shipped"] = sum(r["n_found_in_shipped"] for r in ok)
    summary["edited_symbols_missing_async"] = sum(r["n_missing_async"] for r in ok)
    summary["tasks_no_symbol_found"] = sum(1 for r in ok if r["n_sym_targets"] and not r["n_found_in_shipped"])
    with open(os.path.join(out_dir, "shipped_summary.json"), "w", encoding="utf8") as fh:
        json.dump(summary, fh, indent=1)
    log(json.dumps(summary, indent=1))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--graphs", required=True)
    ap.add_argument("--embeddings", required=True)
    ap.add_argument("--snapshots", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only")
    a = ap.parse_args(argv)
    run(a.tasks, a.graphs, a.embeddings, a.snapshots, a.out, only=set(a.only.split(",")) if a.only else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
