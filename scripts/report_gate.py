#!/usr/bin/env python3
"""Print the Edit Gate paper's tables from gate_per_task.csv (and gate_summary.json beside it).

    python -I report_gate.py data/gate/gate_per_task.csv
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter

METHODS = [
    ("mirror", "Naming: tests/test_<stem>.py"),
    ("grep", "Grep: tests mentioning the symbol"),
    ("gate_shipped", "Walk, calls edges only, no async (shipped-like)"),
    ("gate_noasync", "Walk, all edges, no async"),
    ("gate", "Walk, all edges (the gate)"),
    ("gate_mirror", "Gate, then naming"),
]


def f(rows, key):
    vals = [float(r[key]) for r in rows if r.get(key) not in ("", None)]
    return (100.0 * sum(vals) / len(vals)) if vals else float("nan"), len(vals)


def main(path):
    rows = [r for r in csv.DictReader(open(path, encoding="utf8")) if not r.get("error")]
    n = len(rows)
    exist = [r for r in rows if r["n_test_targets_existing"] != "0"]
    ripple = [r for r in rows if int(r["n_test_targets"]) > 1]
    print(f"Tasks: {n}; with at least one Phase-2 test file that exists at base: {len(exist)}; "
          f"all Phase-2 test files new: {n - len(exist)}; with more than one Phase-2 test file: {len(ripple)}")
    med_tests = sorted(int(r["n_test_files"]) for r in rows)[n // 2]
    print(f"Median test files in a repository: {med_tests}; median graph build {sorted(float(r['build_s']) for r in rows)[n // 2]:.1f} s; "
          f"median walk {sorted(float(r.get('walk_s') or 0) for r in rows)[n // 2] * 1000:.0f} ms")

    print("\n## Table 1. Which test files to run: recall of the Phase-2 test files, percent (all 129 tasks; new test files count as misses)\n")
    print("| Ranking | R@1 | R@3 | R@5 | Any in top 5 | R@5, existing targets | Files named | Share of suite |")
    print("|---|---|---|---|---|---|---|---|")
    for m, label in METHODS:
        if f"{m}:recall@5" not in rows[0]:
            continue
        r1, _ = f(rows, f"{m}:recall@1"); r3, _ = f(rows, f"{m}:recall@3"); r5, _ = f(rows, f"{m}:recall@5")
        h5, _ = f(rows, f"{m}:hit@5"); re5, _ = f(exist, f"{m}:recall_existing@5")
        named = sum(float(r[f"{m}:named"]) for r in rows) / n
        share, _ = f(rows, f"{m}:share_of_suite")
        print(f"| {label} | {r1:.1f} | {r3:.1f} | {r5:.1f} | {h5:.1f} | {re5:.1f} | {named:.1f} | {share:.1f} |")
    print(f"| Run everything | 100 | 100 | 100 | 100 | 100 | {med_tests} | 100 |")

    print("\n## Table 2. By repository: any Phase-2 test file in the top five, percent\n")
    repos = sorted(Counter(r["repo"] for r in rows))
    print("| Ranking | " + " | ".join(f"{rp} (n={sum(1 for r in rows if r['repo'] == rp)})" for rp in repos) + " |")
    print("|---|" + "---|" * len(repos))
    for m, label in METHODS:
        if f"{m}:hit@5" not in rows[0]:
            continue
        cells = []
        for rp in repos:
            v, _ = f([r for r in rows if r["repo"] == rp], f"{m}:hit@5")
            cells.append(f"{v:.1f}")
        print(f"| {label} | " + " | ".join(cells) + " |")

    if "target_reach" in rows[0]:
        print("\n## Table 3. How an existing Phase-2 test file is linked to the edited symbols (best link per file)\n")
        classes = ["calls", "name_import", "mod_import", "docs", "indirect", "none"]
        print("| Repository | files | " + " | ".join(classes) + " |")
        print("|---|---|" + "---|" * len(classes))
        tot = Counter()
        for rp in repos + ["all"]:
            c = Counter()
            for r in rows:
                if rp != "all" and r["repo"] != rp:
                    continue
                for item in r["target_reach"].split(";"):
                    if "=" in item:
                        c[item.split("=")[1]] += 1
            k = sum(c.values())
            if k:
                print(f"| {rp} | {k} | " + " | ".join(f"{100 * c[x] / k:.0f}" for x in classes) + " |")

    if "decoy:hit@5" in rows[0]:
        print("\n## Table 4. The same walk from a near-miss edit (same name elsewhere, or the closest sibling)\n")
        pair = [r for r in rows if r.get("decoy:hit@5") not in ("", None)]
        g, _ = f(pair, "gate:hit@5"); d, _ = f(pair, "decoy:hit@5")
        gw = sum(1 for r in pair if float(r["gate:hit@5"]) > float(r["decoy:hit@5"]))
        dw = sum(1 for r in pair if float(r["decoy:hit@5"]) > float(r["gate:hit@5"]))
        same = sum(1 for r in pair if r.get("decoy_tests") is not None and set(r["gate_tests"].split(";")) == set(r["decoy_tests"].split(";")))
        print(f"Paired tasks {len(pair)}: gold edit any-in-top-5 {g:.1f}, decoy edit {d:.1f}; gold better on {gw}, decoy better on {dw}; "
              f"identical five-file lists on {same}.")
        kinds = Counter(k for r in pair for k in r["decoy_kinds"].split(";") if k)
        print(f"Decoy kinds: {dict(kinds)}")

    print("\n## Verdicts on the gold edits\n")
    print(dict(Counter(r["verdict"] for r in rows)), "| max fan-in distribution:",
          dict(Counter(min(int(r["max_fan_in"]), 20) // 5 * 5 for r in rows)))
    print(f"Edited symbols that are async: tasks {sum(1 for r in rows if int(r['n_async_targets']))}; "
          f"tasks whose edit is file-level only: {sum(1 for r in rows if r['n_sym_targets'] == '0')}; "
          f"tasks creating a source file: {sum(1 for r in rows if int(r['n_new_files']))}")

    print("\n## Misses with an existing target (first 15)\n")
    miss = [r for r in exist if float(r["gate:recall_existing@5"] or 0) < 1]
    print(f"{len(miss)} of {len(exist)} tasks")
    for r in miss[:15]:
        print(f"- {r['instance_id']}: edited {r['edited'][:80]} | targets {r['test_targets'][:70]} | gate {r['gate_tests'][:90]} | reach {r.get('target_reach', '')[:80]}")


if __name__ == "__main__":
    main(sys.argv[1])
