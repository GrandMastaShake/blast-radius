"""Build data/ripple_129.csv from Jha's tasks_index.json (gold files per public task).

Source: HIMANSHUKUMARJHA/gemma4-graph-retrieval-benchmark, results/tasks_index.json
(Apache 2.0). Downloaded 2026-11-02. gold_files = files touched by the reference patch.

Ripple kind is mechanical here (path-based). The hand labels in the paper's 25-task
table (second call site vs helper file) need the diff and come from the v5 upstream
PR study, which this script cannot see.

Usage: python -I make_ripple_table.py <tasks_index.json> <out.csv>
"""
import csv
import json
import sys
from collections import Counter

src, out = sys.argv[1], sys.argv[2]
tasks = json.load(open(src, encoding="utf8"))

V5_25 = {
    "fastapi_14962", "fastapi_14964", "fastapi_15023", "fastapi_15030", "fastapi_15280",
    "fastapi_15588", "fastapi_15589", "fastapi_15661", "httpx_3672", "requests_7205",
    "requests_7309", "requests_7315", "requests_7328", "requests_7427", "requests_7433",
    "requests_7502", "requests_7505", "rich_3718", "rich_3934", "rich_4006", "rich_4070",
    "rich_4075", "rich_4076", "rich_4077", "rich_4079",
}
V6_33 = {
    "fastapi_14258", "fastapi_14851", "fastapi_14964", "fastapi_14978", "fastapi_14986",
    "fastapi_15588", "fastapi_15589", "fastapi_15661", "httpx_3672", "requests_6589",
    "requests_6629", "requests_6644", "requests_6757", "requests_7205", "requests_7309",
    "requests_7315", "requests_7328", "requests_7427", "requests_7433", "requests_7502",
    "requests_7505", "rich_3718", "rich_3934", "rich_3938", "rich_3942", "rich_3944",
    "rich_3953", "rich_4006", "rich_4070", "rich_4075", "rich_4076", "rich_4077", "rich_4079",
}
# Tasks marked resolved in any arm of any campaign (campaign_rows.csv, 182 runs).
EVER_RESOLVED = {"rich_4077", "rich_3718", "fastapi_14851", "requests_6644", "fastapi_15589"}


def top_pkg(path):
    parts = path.split("/")
    if parts[0] == "src" and len(parts) > 1:
        return "src/" + parts[1]
    return parts[0]


rows = []
for t in sorted(tasks, key=lambda x: x["instance_id"]):
    files = t["gold_files"]
    n = len(files)
    docs = [f for f in files if f.startswith("docs_src/")]
    pkgs = {top_pkg(f) for f in files if not f.startswith("docs_src/")}
    twin = {"src/httpx", "src/ahttpx"} <= pkgs
    if n == 1:
        kind = "single file (docs_src only)" if docs else "single file"
    elif twin:
        kind = "twin package"
    elif docs:
        kind = "library + docs_src example"
    elif n >= 5:
        kind = "many files (5+)"
    else:
        kind = "second file in same package"
    rows.append({
        "instance_id": t["instance_id"],
        "repo": t["repo"].split("/")[-1],
        "n_gold_files": n,
        "n_docs_src_files": len(docs),
        "twin_httpx_ahttpx": int(twin),
        "ripple_kind_mechanical": kind,
        "in_v5_25": int(t["instance_id"] in V5_25),
        "in_v6_33": int(t["instance_id"] in V6_33),
        "ever_resolved_by_ember": int(t["instance_id"] in EVER_RESOLVED),
        "problem_len": t["problem_len"],
        "base_commit": t["base_commit"],
        "gold_files": ";".join(files),
        "test_files": ";".join(t["test_files"]),
    })

with open(out, "w", newline="", encoding="utf8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

# Summary printed for NOTES.md
n_files = Counter(min(r["n_gold_files"], 4) for r in rows)
print("tasks:", len(rows))
print("gold-file count 1/2/3/4+:", n_files[1], n_files[2], n_files[3], n_files[4])
print("ripple (>1 file):", sum(1 for r in rows if r["n_gold_files"] > 1))
print("kinds:", Counter(r["ripple_kind_mechanical"] for r in rows))
print("docs_src tasks:", sum(1 for r in rows if r["n_docs_src_files"]),
      Counter(r["repo"] for r in rows if r["n_docs_src_files"]))
for name, s in (("v5 25", V5_25), ("v6/v6.2 33", V6_33), ("union", V5_25 | V6_33)):
    sub = [r for r in rows if r["instance_id"] in s]
    rip = [r for r in sub if r["n_gold_files"] > 1]
    print(f"{name}: {len(sub)} tasks, {len(rip)} ripple, resolved among ripple:",
          sum(r["ever_resolved_by_ember"] for r in rip))
print("resolved tasks gold-file counts:",
      {r["instance_id"]: r["n_gold_files"] for r in rows if r["ever_resolved_by_ember"]})
print("problem_statement < 300 chars:", sum(1 for r in rows if r["problem_len"] < 300))
