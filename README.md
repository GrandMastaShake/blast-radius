# Blast Radius

Code and data behind *Blast Radius* (Alexander Smith, Gemma 4 Developer Agent Paper Track, Kaggle, November 2026): a ripple walk over a code graph rebuilt from a repository checkout, meant to predict every file a bug fix will touch, and the offline benchmark on which it lost to a keyword ranking of the issue's words.

The paper is a Kaggle Writeup (link to be added once submitted). This repository is here so every number in it can be checked.

## The result in one table

Edit-set prediction on the 129 public tasks, percent. Denominators: 128 tasks with a gold file at the base commit; ripple recall over the 37 tasks with more than one.

| Method | Recall@3 | Recall@8 | Full coverage@8 | Ripple recall@8 |
|---|---|---|---|---|
| Keyword search (the agent's grep) | 41.3 | **68.4** | **60.2** | **39.6** |
| File BM25 | 36.9 | 52.6 | 46.9 | 32.7 |
| Blast Radius | **43.7** | 54.4 | 45.3 | 23.6 |
| - no twin edges | 43.7 | 54.4 | 45.3 | 23.6 |
| - no docs edges | 43.8 | 55.2 | 46.1 | 26.3 |
| - no call edges | 40.4 | 51.8 | 43.8 | 21.8 |
| - no async recovery | 42.5 | 58.0 | 49.2 | 22.1 |

The walk wins recall@3 on single-file tasks and loses everything that measures ripples. Why, in short: 49 of the 278 gold files do not exist at the base commit (21 of them `docs_src/` examples), the one twin task resolves by name, and second-file ripples are new helpers with no edges yet. The full breakdown is `data/bench/report.md`.

## Layout

| Path | What |
|---|---|
| `scripts/blast_radius.py` | The ripple walk. Standard library only. Builds a code graph from a checkout with `ast` (functions, classes, async definitions, imports, docs examples, twin packages), seeds it from issue text, walks two hops with a reason per edge, prints a ranked map of at most eight files. Also usable as the agent's skill script. |
| `scripts/bench.py` | The benchmark: keyword and BM25 baselines, four ablations, recall@3, recall@8, full coverage@8, ripple recall@8, one git checkout per task. |
| `scripts/report.py` | Prints the paper's tables and the per-task diagnostics from `bench_per_task.csv`. |
| `scripts/make_ripple_table.py` | Builds `data/ripple_129.csv` from Jha's task index. |
| `scripts/make_notebook.py` | Builds the self-contained Kaggle notebook from the scripts and the gold-file table. |
| `scripts/smoke_issues.json` | Stand-in issue texts for five rippling tasks, written for smoke tests. Not competition text, not paper numbers. |
| `data/ripple_129.csv` | One row per public task: repo, gold files, counts, `docs_src` count, twin flag, mechanical ripple kind, which Detective campaign saw it, whether the agent ever resolved it, base commit. |
| `data/jha_tasks_index.json`, `data/jha_bench_summary.json` | Gold files and retrieval baselines from HIMANSHUKUMARJHA/gemma4-graph-retrieval-benchmark (Hugging Face, Apache 2.0), downloaded 2026-11-02. |
| `data/bench/` | Run 2, the one in the paper: `bench_per_task.csv` (every metric for every method and task, plus the eight-line map), `bench_summary.json`, `report.md`, `run.log`. |
| `data/bench/run1_seeds_v1/` | Run 1, with the first seed rules (code spans and identifiers only), kept because the paper discloses the revision between runs. |
| `notebook/blast-radius-benchmark.ipynb` | A Kaggle CPU notebook that writes the scripts and the gold table from embedded cells, clones the four repositories, reads `tasks.jsonl` from the competition mount and prints the tables. No saved outputs. |

Not here: `tasks.jsonl` (competition data, not redistributable) and the repository clones. The `map` column of the per-task CSVs holds file paths, symbol names and the single identifier or quoted string a seed matched, nothing more of the problem statements.

## Rerun it

You need the competition's `tasks.jsonl` (from the Kaggle Data tab) and clones of fastapi, requests, rich and httpx.

```bash
mkdir -p private/repos && cd private/repos
git clone https://github.com/fastapi/fastapi.git
git clone https://github.com/psf/requests.git
git clone https://github.com/Textualize/rich.git
git clone https://github.com/encode/httpx.git
cd ../..
python -I -X utf8 scripts/bench.py --tasks private/tasks.jsonl --gold data/ripple_129.csv --repos private/repos --out bench_rerun
python -I -X utf8 scripts/report.py bench_rerun/bench_per_task.csv data/ripple_129.csv
```

About 25 minutes on a laptop CPU; the clones are checked out at each task's `base_commit`, so results match unless upstream history is rewritten. One map for one issue:

```bash
python -I -X utf8 scripts/blast_radius.py --repo private/repos/rich --issue my_issue.txt
```

`--no-twin`, `--no-docs`, `--no-calls`, `--no-async` are the ablations; `--json` gives the full ranking with scores and reasons.

## License

Apache License 2.0 (see `LICENSE`). Gold-file labels derive from Himanshu Kumar Jha's Apache 2.0 dataset; the harness and task set are Google DeepMind's Gemma 4 Developer Agent competition on Kaggle (Markowitz et al., 2026).
