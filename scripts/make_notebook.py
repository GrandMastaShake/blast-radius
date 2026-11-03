"""Build notebook/blast-radius-benchmark.ipynb: a public Kaggle CPU notebook that reruns the
offline benchmark. It embeds blast_radius.py, bench.py, report.py and ripple_129.csv as
%%writefile cells so the notebook is self-contained, clones the four public repositories
(Internet must be on in the kernel settings), reads tasks.jsonl from the competition mount,
and prints the paper's tables.

    python -I make_notebook.py <paper_folder>
"""
import json
import os
import sys

root = sys.argv[1]
S = os.path.join(root, "scripts")


def read(p):
    with open(p, encoding="utf8") as fh:
        return fh.read()


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text}


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": text}


cells = [
    md(
        "# Blast Radius: offline edit-set benchmark (companion to the Paper Track writeup)\n\n"
        "Reruns the benchmark behind Tables 2 and 3 of *Blast Radius* (Alexander Smith, Gemma 4 Developer Agent "
        "Paper Track, November 2026). CPU only, standard library only, about 25 minutes.\n\n"
        "**Before running:** attach the competition data (`gemma-4-developer-agent`) and turn **Internet on** in the "
        "kernel settings. The repositories are cloned from GitHub at each task's `base_commit`; the competition "
        "snapshot archives are not used, so nothing here depends on the snapshot format.\n\n"
        "What it does: for each of the 129 public tasks, build a code graph from the checkout with `ast`, seed it from "
        "the problem statement, walk two hops, and rank files; compare with a keyword ranking of the issue's words "
        "(the agent's grep) and BM25 over file contents; score recall@3, recall@8, full coverage and ripple recall "
        "against the files the reference patch touched. The result in the paper is negative: the walk loses to the "
        "keyword ranking on every metric that measures ripples.\n\n"
        "Files written: `blast_radius.py` (the ripple walk, also usable as a skill script), `bench.py`, `report.py`, "
        "`ripple_129.csv` (gold files per task, derived from HIMANSHUKUMARJHA/gemma4-graph-retrieval-benchmark, "
        "Apache 2.0), then `bench/bench_per_task.csv` and `bench/bench_summary.json`."
    ),
    code("%%writefile blast_radius.py\n" + read(os.path.join(S, "blast_radius.py"))),
    code("%%writefile bench.py\n" + read(os.path.join(S, "bench.py"))),
    code("%%writefile report.py\n" + read(os.path.join(S, "report.py"))),
    code("%%writefile ripple_129.csv\n" + read(os.path.join(root, "data", "ripple_129.csv"))),
    md("## Clone the four repositories (public, from GitHub)"),
    code(
        "import subprocess, os\n"
        "os.makedirs('repos', exist_ok=True)\n"
        "for url, name in [('https://github.com/fastapi/fastapi.git', 'fastapi'),\n"
        "                  ('https://github.com/psf/requests.git', 'requests'),\n"
        "                  ('https://github.com/Textualize/rich.git', 'rich'),\n"
        "                  ('https://github.com/encode/httpx.git', 'httpx')]:\n"
        "    if not os.path.isdir(os.path.join('repos', name)):\n"
        "        subprocess.run(['git', 'clone', '--quiet', url, os.path.join('repos', name)], check=True)\n"
        "    print(name, subprocess.run(['git', '-C', os.path.join('repos', name), 'rev-list', '--count', 'HEAD'],\n"
        "                               capture_output=True, text=True).stdout.strip(), 'commits')\n"
    ),
    md("## Run the benchmark (129 tasks, about 25 minutes on the CPU tier)"),
    code(
        "TASKS = '/kaggle/input/competitions/gemma-4-developer-agent/tasks.jsonl'\n"
        "import os; assert os.path.exists(TASKS), 'attach the competition data'\n"
        "!python -I -X utf8 bench.py --tasks $TASKS --gold ripple_129.csv --repos repos --out bench\n"
    ),
    md("## The paper's tables"),
    code("!python -I -X utf8 report.py bench/bench_per_task.csv ripple_129.csv\n"),
    md(
        "## Notes\n\n"
        "- The numbers in the writeup come from the run of 2 November 2026 on the author's PC with the same code. "
        "Small differences can come from upstream repository history (clones are checked out at the stored "
        "`base_commit`, so file contents are identical unless a commit has been rewritten).\n"
        "- The seed rules were revised once after a first full run (code spans and identifiers only, which found "
        "no seeds in 67 of 129 statements); the writeup states this. The first run's per-task table is kept with "
        "the paper's data folder.\n"
        "- `blast_radius.py --repo <checkout> --issue <file>` prints the eight-line map for one issue; "
        "`--no-twin`, `--no-docs`, `--no-calls`, `--no-async` are the ablations."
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
out = os.path.join(root, "notebook", "blast-radius-benchmark.ipynb")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf8") as fh:
    json.dump(nb, fh, indent=1)
print("wrote", out, os.path.getsize(out), "bytes,", len(cells), "cells")

# check the embedded copies match the sources byte for byte
for name, src in (("blast_radius.py", read(os.path.join(S, "blast_radius.py"))),
                  ("bench.py", read(os.path.join(S, "bench.py"))),
                  ("report.py", read(os.path.join(S, "report.py"))),
                  ("ripple_129.csv", read(os.path.join(root, "data", "ripple_129.csv")))):
    cell = next(c for c in cells if c["cell_type"] == "code" and c["source"].startswith(f"%%writefile {name}\n"))
    assert cell["source"][len(f"%%writefile {name}\n"):] == src, name
print("embedded copies match sources")
