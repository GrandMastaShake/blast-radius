#!/usr/bin/env python3
"""Build a local fixture in the competition's shipped format (graphs/, embeddings/, snapshots/) for a
few tasks, so shipped_gate.py can be tested without the Kaggle mount. The graph is our own ast
graph written as node-link JSON with `calls` edges only and no async defs, which is what the
shipped graphs hold; the embeddings are random unit vectors (the real ones are near-collapsed; this
fixture only checks the code path). Uses `git archive`, so it never touches the clone's worktree.

    python -I make_shipped_fixture.py --tasks T --repos R --out FIX --only id1,id2
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tarfile
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blast_radius import CodeGraph  # noqa: E402

REPO_DIR = {"fastapi/fastapi": "fastapi", "psf/requests": "requests", "Textualize/rich": "rich", "encode/httpx": "httpx"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--repos", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", required=True)
    a = ap.parse_args(argv)
    only = set(a.only.split(","))
    for d in ("graphs", "embeddings", "snapshots"):
        os.makedirs(os.path.join(a.out, d), exist_ok=True)
    tasks = [json.loads(l) for l in open(a.tasks, encoding="utf8") if l.strip()]
    kept = [t for t in tasks if t["instance_id"] in only]
    with open(os.path.join(a.out, "tasks.jsonl"), "w", encoding="utf8") as fh:
        for t in kept:
            fh.write(json.dumps(t) + "\n")
    rng = np.random.default_rng(0)
    for t in kept:
        iid = t["instance_id"]
        repo = os.path.join(a.repos, REPO_DIR[t["repo"]])
        tgz = os.path.join(a.out, "snapshots", f"{iid}.tgz")
        subprocess.run(["git", "-C", repo, "archive", "--format=tar.gz", "-o", os.path.abspath(tgz), t["base_commit"]], check=True)
        with tempfile.TemporaryDirectory() as tmp:
            with tarfile.open(tgz, "r:gz") as tf:
                members = [m for m in tf.getmembers() if m.isfile() and m.name.endswith(".py")]
                try:
                    tf.extractall(tmp, members=members, filter="data")
                except TypeError:
                    tf.extractall(tmp, members=members)
            g = CodeGraph(tmp, include_async=False).build()
            nodes, edges = [], []
            for mod, rel in g.module_to_file.items():
                nodes.append({"id": mod, "name": mod, "text": ""})
            for q, s in g.symbols.items():
                src = g.text[s.file].decode("utf8", errors="replace").splitlines()
                nodes.append({"id": q, "name": q, "text": "\n".join(src[s.lineno - 1: s.lineno + 3])})
                for c in sorted(s.calls):
                    quals = g.by_name.get(c, ())
                    if 1 <= len(quals) <= 3:
                        for tq in quals:
                            if tq != q:
                                edges.append({"source": q, "target": tq, "type": "calls", "key": 0})
            # docs_src ids drop their top folder in the shipped graphs; mimic that
            for n in nodes:
                if n["id"].startswith("docs_src."):
                    n["id"] = n["name"] = n["id"][len("docs_src."):]
            for e in edges:
                for k in ("source", "target"):
                    if e[k].startswith("docs_src."):
                        e[k] = e[k][len("docs_src."):]
            with open(os.path.join(a.out, "graphs", f"{iid}.json"), "w", encoding="utf8") as fh:
                json.dump({"directed": True, "multigraph": True, "graph": {}, "nodes": nodes, "edges": edges}, fh)
            vecs = {n["id"]: rng.standard_normal(256).astype(np.float32) for n in nodes}
            np.savez_compressed(os.path.join(a.out, "embeddings", f"{iid}.npz"), **vecs)
        print(iid, len(nodes), "nodes", len(edges), "edges", "async dropped", g.n_async_dropped)
    return 0


if __name__ == "__main__":
    sys.exit(main())
