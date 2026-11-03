# Blast Radius scripts

All standard-library Python 3.10+. Nothing executes repository code; files are parsed with `ast` only. Run with `python -I` so the checkout's own modules are never importable.

## blast_radius.py (the ripple walk, also the skill script)

```
python -I scripts/blast_radius.py --repo data/private/repos/httpx --issue issue.txt [--top 8] [--json]
       [--no-twin] [--no-docs] [--no-calls] [--no-async]
```

Prints at most eight lines, each a file and a one-line reason. `--json` adds seeds, scores and timings. The `--no-*` flags are the ablations: `--no-async` drops `async def` nodes from the graph (the shipped-graph gap), the others drop an edge kind.

Edge kinds and weights are constants at the top of the file (`W_*`). Fan-out damping: a name with more than 15 callers or imported by more than 6 docs examples is a staple, not a ripple, and its edges are scaled down quadratically.

## bench.py (offline benchmark, PAPER.md section 4)

```
python -I scripts/bench.py --tasks data/private/tasks.jsonl --gold data/ripple_129.csv \
       --repos data/private/repos --out data/bench [--only id1,id2]
```

Needs `tasks.jsonl` from the competition Data tab (never redistribute it) and the four clones in `data/private/repos/` (`git clone` of fastapi/fastapi, psf/requests, Textualize/rich, encode/httpx). For each task it checks out `base_commit`, builds the graph, and ranks files by: keyword search (Ember's grep, skipping tests and docs), BM25 over file contents, Blast Radius, and four ablations. Metrics over gold files that exist at base: recall@3, recall@8, full coverage at 8, ripple recall at 8 (gold files beyond the first hit). Gold files that the fix creates are counted and excluded.

Outputs `bench_per_task.csv` and `bench_summary.json`.

## smoke_issues.json

Hand-written stand-ins for five problem statements, used only to exercise the code before `tasks.jsonl` is available:

```
python -I scripts/bench.py --issues scripts/smoke_issues.json --gold data/ripple_129.csv \
       --repos data/private/repos --out data/private/bench_smoke \
       --only httpx_3672,requests_7505,fastapi_15030,rich_3934,fastapi_15280
```

Numbers from this run are not paper numbers.

## make_ripple_table.py

Builds `data/ripple_129.csv` from Jha's `tasks_index.json` (gold files per task). Already run; rerun only if the source changes.
