#!/usr/bin/env python3
"""Build notebook/edit-gate-shipped.ipynb: a public Kaggle CPU notebook that runs the Edit Gate on
the competition's own graphs, embeddings and snapshots. No internet needed: everything comes from
the competition mount. Embeds blast_radius.py, edit_gate.py and shipped_gate.py as %%writefile
cells so the notebook is self-contained.

    python -I make_gate_notebook.py <paper_folder>
"""
import json
import os
import sys

root = sys.argv[1]
S = os.path.join(root, "scripts")
MOUNT = "/kaggle/input/competitions/gemma-4-developer-agent"


def read(p):
    with open(p, encoding="utf8") as fh:
        return fh.read()


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text}


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": text}


cells = [
    md(
        "# Edit Gate on the shipped code graphs and embeddings\n\n"
        "Companion to *The Edit Gate* (Alexander Smith, Gemma 4 Developer Agent Paper Track, November 2026). "
        "CPU only, no internet, about 20 to 40 minutes.\n\n"
        "**Before running:** attach the competition data (`gemma-4-developer-agent`). Accelerator: None. "
        "Internet can stay off.\n\n"
        "For each of the 129 public tasks this notebook: unpacks the task's snapshot (`.py` files only, read "
        "with `ast`), maps the reference patch onto the functions, methods and classes it edits, looks those "
        "symbols up in the shipped graph `graphs/<instance_id>.json`, walks its `calls` edges backwards to "
        "test functions, and ranks test files. Two more rankings: cosine over the shipped embeddings from the "
        "edited nodes to test nodes, and our own full walk (test calls, test imports, docs examples, twins) "
        "on a graph rebuilt from the snapshot with async definitions kept. All three are scored against the "
        "test files the task's `test_patch` touches, the tests the competition runs in Phase 2.\n\n"
        "It also measures directly how many edited symbols the shipped graph holds at all, and how many of "
        "the missing ones are `async def`.\n\n"
        "Files written: `blast_radius.py`, `edit_gate.py`, `shipped_gate.py`, then "
        "`gate/shipped_per_task.csv` and `gate/shipped_summary.json`."
    ),
    code("%%writefile blast_radius.py\n" + read(os.path.join(S, "blast_radius.py"))),
    code("%%writefile edit_gate.py\n" + read(os.path.join(S, "edit_gate.py"))),
    code("%%writefile shipped_gate.py\n" + read(os.path.join(S, "shipped_gate.py"))),
    md("## What the mount holds"),
    code(
        f"import os, json\n"
        f"MOUNT = '{MOUNT}'\n"
        "for d in ('tasks.jsonl', 'graphs', 'embeddings', 'snapshots'):\n"
        "    p = os.path.join(MOUNT, d)\n"
        "    if os.path.isdir(p):\n"
        "        names = sorted(os.listdir(p))\n"
        "        small = sum(1 for n in names if os.path.getsize(os.path.join(p, n)) < 100)\n"
        "        print(f'{d}: {len(names)} files, {small} under 100 bytes, e.g. {names[:2]}')\n"
        "    else:\n"
        "        print(d, 'exists' if os.path.exists(p) else 'MISSING', os.path.getsize(p) if os.path.exists(p) else '')\n"
        "g = sorted(os.listdir(os.path.join(MOUNT, 'graphs')))[0]\n"
        "with open(os.path.join(MOUNT, 'graphs', g), encoding='utf8') as fh:\n"
        "    data = json.load(fh)\n"
        "print('graph keys:', sorted(data))\n"
        "print('node keys:', sorted(data['nodes'][0]) if data.get('nodes') else None, '| n nodes', len(data.get('nodes', [])))\n"
        "edges = data.get('edges', data.get('links', []))\n"
        "print('edge keys:', sorted(edges[0]) if edges else None, '| n edges', len(edges))\n"
        "from collections import Counter\n"
        "print('edge types:', Counter(e.get('type') for e in edges).most_common(10))\n"
        "print('sample ids:', [n['id'] for n in data['nodes'][:5]])\n"
        "tests = [n['id'] for n in data['nodes'] if n['id'].startswith('tests.') or '.test_' in n['id']]\n"
        "print('test-looking nodes:', len(tests), tests[:3])\n"
    ),
    md("## Smoke test on three tasks"),
    code(
        "import shipped_gate\n"
        "s = shipped_gate.run(os.path.join(MOUNT, 'tasks.jsonl'), os.path.join(MOUNT, 'graphs'), os.path.join(MOUNT, 'embeddings'),\n"
        "                     os.path.join(MOUNT, 'snapshots'), 'gate_smoke', only={'fastapi_11194', 'requests_6589', 'rich_2725'})\n"
    ),
    md("## All 129 tasks"),
    code(
        "s = shipped_gate.run(os.path.join(MOUNT, 'tasks.jsonl'), os.path.join(MOUNT, 'graphs'), os.path.join(MOUNT, 'embeddings'),\n"
        "                     os.path.join(MOUNT, 'snapshots'), 'gate')\n"
    ),
    md("## The table"),
    code(
        "import csv, json\n"
        "s = json.load(open('gate/shipped_summary.json'))\n"
        "print(f\"tasks {s['n_tasks']}  errors {s['errors']}\")\n"
        "print(f\"edited symbols {s['edited_symbols']}, found in the shipped graph {s['edited_symbols_found_in_shipped']}, \"\n"
        "      f\"missing and async {s['edited_symbols_missing_async']}, tasks with no edited symbol in the graph {s['tasks_no_symbol_found']}\")\n"
        "print()\n"
        "print('| Ranking of test files | Recall@1 | Recall@3 | Recall@5 | Any target in top 5 |')\n"
        "print('|---|---|---|---|---|')\n"
        "for name, label in (('shipped', 'shipped graph, calls edges backwards'), ('embedding', 'shipped embeddings, cosine to test nodes'), ('ours', 'our graph from the snapshot, full walk')):\n"
        "    m = s['methods'][name]\n"
        "    if m['recall@5'] is None:\n"
        "        print(f'| {label} | no tasks scored |'); continue\n"
        "    print(f\"| {label} | {100*m['recall@1']:.1f} | {100*m['recall@3']:.1f} | {100*m['recall@5']:.1f} | {100*m['hit@5']:.1f} |\")\n"
        "rows = list(csv.DictReader(open('gate/shipped_per_task.csv', encoding='utf8')))\n"
        "ok = [r for r in rows if not r.get('error')]\n"
        "sp = [r['emb_spread_p10_p50_p90'] for r in ok if r.get('emb_spread_p10_p50_p90')]\n"
        "print()\n"
        "print('embedding cosine spread (p10/p50/p90) on the first tasks:', sp[:5])\n"
        "from collections import Counter\n"
        "by = Counter(r['repo'] for r in ok)\n"
        "for repo in sorted(by):\n"
        "    sub = [r for r in ok if r['repo'] == repo]\n"
        "    f = lambda k: 100 * sum(float(r[k]) for r in sub) / len(sub)\n"
        "    print(f\"{repo}: n={len(sub)} shipped r5={f('shipped:recall@5'):.1f} embedding r5={f('embedding:recall@5'):.1f} ours r5={f('ours:recall@5'):.1f} \"\n"
        "          f\"edited found {sum(int(r['n_found_in_shipped']) for r in sub)}/{sum(int(r['n_sym_targets']) for r in sub)}\")\n"
    ),
    md(
        "## Notes\n\n"
        "- `edit_gate.py --repo <checkout> --patch <diff>` prints the gate's verdict and test list for one edit; "
        "`--symbol <name>` does the same for a symbol.\n"
        "- The numbers in the writeup for the shipped assets come from this notebook's run; the local benchmark "
        "(`bench_gate.py`, same repository) holds the baselines and the near-miss study on git clones."
    ),
]

nb = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
out = os.path.join(root, "notebook", "edit-gate-shipped.ipynb")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf8") as fh:
    json.dump(nb, fh, indent=1)
print("wrote", out, os.path.getsize(out), "bytes,", len(cells), "cells")
for name in ("blast_radius.py", "edit_gate.py", "shipped_gate.py"):
    cell = next(c for c in cells if c["cell_type"] == "code" and c["source"].startswith(f"%%writefile {name}\n"))
    assert cell["source"][len(f"%%writefile {name}\n"):] == read(os.path.join(S, name)), name
print("embedded copies match sources")
