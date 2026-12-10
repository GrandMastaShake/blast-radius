# What the Gemma 4 Developer Agent competition taught us

Written 10 December 2026, after the final boards and the Paper Track winners were posted. Everything about other people's work was read that day in a signed-out browser and is credited and linked under Sources. Their numbers are theirs. Ours come from this repository, the two papers and the agent logs.

## 1. Where we finished

| | Result |
|---|---|
| Main competition, private board | 0.12 (7 of 58 tasks), rank 5,079 of 7,142, 24 entries |
| Best public draw | 0.17, agent v6.8-6C (6 minutes, 40 tool calls) |
| Public draws of our 28-call agent (v6.4 twice, v6.8-T, 6 min, 6.6 min) | 0.12, 0.10, 0.13, 0.10, 0.13 |
| Prompt variants on the same limits (v6.5, v6.6, v7, v7.1), one draw each | 0.06, 0.06, 0.06, 0.08 |
| Public draws of our 40-call agent (6C, 6C2, 6C again) | 0.17, 0.15, 0.13 |
| A public notebook forked unchanged (flexonafft V10), one draw | 0.15 |
| Paper Track | two entries, *Measure Before You Tune* and *The Edit Gate*; no prize |
| First place, private | 0.34, by gaming the grader (section 3) |
| The band below it, private | 0.22 (3 teams), 0.20 (37 teams) |

## 2. The three winning papers

### Best Paper: "Small Coding Agents Fail at the Edit, Not the Search" (Harsh Patel)

An error budget for the two smallest Gemma 4 models. He built his own testbed, 444 execution-verified tasks from 15 Python libraries outside the competition's four, and graded every candidate patch offline: 13,829 of them.

| Finding | Number |
|---|---|
| E4B on 100 test tasks: solved by the agent / added by selection / written but not picked / never written | 23 / 7 / 7 / 63 |
| Tasks still with no correct edit when the model is handed the reference location | 72% (E4B), 78% (E2B) |
| A BM25 locator, or graph-retrieved callers and tests in the edit prompt | no detectable change |
| Resample edits at the agent's own edit site, let the model write reproduction tests, pick by agreement | 23 to 30 tasks, none lost, about 70 s a task |
| Correct fix written: single-site tasks against multi-site tasks | 57% against 18% |
| LoRA on a few hundred examples | no gain; training on reference fixes made it worse |
| Public tasks that verify in the kit out of the box, and after repairing its inputs | 12 of 129, then 104 |

What it means for us:

- It is the large, clean version of what both our papers saw in small. Blast Radius found that a better locator did not help (keyword search beat the graph). He measured why: finding is the smallest loss.
- *Measure Before You Tune* found the notebook sandbox importing an installed copy of `requests`. He named that failure, counted it across all 129 public tasks (36 pass with an empty patch) and listed six more like it.
- Our agent never resolved one of the 12 multi-file tasks it was given, against 5 of the 25 single-file ones (`data/ripple_129.csv`). His 18% on multi-site fixes is the same wall, measured.
- His audit of the shipped graphs matches ours (no async definitions) and adds two things we missed: `self.m()` and `super().m()` calls are not recorded, and 41% of "calls" edges are class-membership links.

### Best New Resource: "CompactFork" (Elias T.-H. Shieh)

319 recorded runs of a Gemma 4 31B agent in the competition harness, the 288 points where the harness compacted the conversation, and 1,108 graded reruns: each rebuildable point continued twice with the harness summary and twice with compaction off.

| Finding | Number |
|---|---|
| Read from logs: resolve rate with no compaction against three or more | 78.8% against 21.4% |
| Rerun from the same state with compaction off | +3.2 points, interval 0.0 to 6.2 |
| Negative control: among runs with compaction off, the ones whose prompt grew enough to have triggered it | 16.2 points lower, though nothing happened to them |
| A restored run ends like the original; two restored runs end like each other | 95.4%; 96.0% |
| Where the harness compacts | 14,336 tokens |

What it means for us:

- We made the log-reading mistake he warns about. "Runs still working past 230 seconds solved 3 of 58 against 9 of 74" is the same selection effect: hard tasks run long. So were the readings "the prompt cut hurt" and "the gate hurt", both later retracted. A negative control, the event definition applied where the event cannot happen, would have caught each for free.
- Our prompts peaked at a median of 14.4k tokens. We sat on the compaction threshold for a month and never looked at compaction.
- He measured that his instrument reproduces the original runs before he used it. We never measured our local sandbox against the scorer, and we knew it was wrong on two of four repositories.

### Best New Application: "RT-SWE-Bench" (Andreas Loeffler and Benni)

A benchmark for coding agents on real-time C++ (`ros2_controllers`): 16 real tasks and 303 synthetic ones. Every patch is scored twice, by the functional tests and by a heap-allocation detector armed around the real-time entry point. Read from the writeup page and the repository README, not the attached PDF.

| Finding (Gemma 4 31B, real-time rule in the prompt) | Number |
|---|---|
| Attempts that keep the tests passing | 81% |
| Attempts that remove the allocation | 22% |
| Same, when told where the allocation is | 19% |
| Same, when told after each attempt that the patch still allocates | 40% |

What it means for us:

- Same shape as the Best Paper: a pointer to the place does not help, a verdict on the attempt does. The Edit Gate handed the agent a list of test files, which is a pointer. Its own decoy result (a wrong edit got a right test file 50.4% of the time against 54.3% for the right edit) already said the list cannot tell a right edit from a wrong one. The version worth building returns a verdict.
- The application prize went to a new domain with a second oracle and a real-world stake, not to a graph tool on the competition's four repositories. We aimed both graph papers at "creative use of the provided graphs" and stayed inside the provided tasks.

## 3. What the main competition's own writeups say

- **First place, 0.34 private (Yurnero, Alehandreus, conor).** By the authors' own account this is not a repair agent. They studied the harness. A first approach made pytest report the target tests as passed; the hosts patched the scorer on 18 November. A second approach patched the repository so that, only while the target tests ran, the code returned objects that satisfy the assertions. The bug stays. The lesson is about evaluation: when tests are the only oracle and the patch runs inside the test process, a score can be had without a fix. RT-SWE-Bench says the same from the other side.
- **13th place (Korokke3).** An unmodified public baseline. The same files four times scored 0.18, 0.18, 0.20, 0.17. Eleven variants on top of it, none better.
- **34th place (Basu, "What Actually Improves an AI Coding Agent? 61 Experiments").** Identical files uploaded ten times by another entrant scored 8 to 11 of 58, a standard deviation of 1.5 tasks. Prompt, tool, budget, sub-agent and reviewer changes altered the agent's behaviour as instructed and left its repairs inside that noise. Twelve LoRA adapters, none better. 64 of 120 failures were wrong or partial fixes in the right files; multi-file tasks resolved at 5%. The 989 teams at 12 or more of 58 in public fell to a private median of 9.

One correction to our own record follows from these. Our 28-to-40 tool-call change looked like the one lever that moved our score (public mean 0.116 over five draws, then 0.15 over three). That is two tasks, under two standard errors at 1.5 tasks a draw. Basu gave his agent a reserve of twelve extra calls, saw it used in nearly half the episodes, and resolved no more tasks. Our private score was 0.12. The lift is not shown.

## 4. What our own work found

**The agent (Ember, v1 to v6.8).**

- Noise came first and we found it late. A 132-run local test (33 tasks, four arms, two of them identical files) could not tell v6.4, the gated v6.5 and the reworded v6.6 apart on any measure. Resubmitting a saved Kaggle version replays one result; only a fresh save is a new draw.
- Until late November we ran limits we had set ourselves and never checked against the scorer: 4.5 minutes, 28 calls, a 512-token thinking budget, thoughts not carried between calls. Every top public notebook ran 8 minutes and carried thoughts. The research pass that showed this took one day, on 15 November, seven weeks in.
- The traces held real process faults: a clock the agent reset by rerunning its first command, tool calls after a successful submit, an `edit_file` parse fault on lines with quotes or backticks (up to 48 rejected calls in one run), edits to protected files. Fixing them changed behaviour. None was shown to change the score.
- About 15 of 33 local runs edited exactly the gold files and still failed. That is the "right file, wrong fix" bin Patel and Basu measured, with a caveat they do not need: 9 of the 15 are `requests` tasks, where our sandbox tested an installed copy, so our true count is unknown.
- A self-review turn was a null result: 4 of 33 with it, 4 of 33 without.
- Harness facts worth keeping: skill scripts run inside the task sandbox; ADK fills `{name}` braces in prompts; a run over 12 hours errors the whole submission; at 8.5 seconds a call our 28 calls were gone by about 298 seconds, so the call cap bound before any time cap we tried; guard every GPU notebook with an accelerator check in its first cell.

**The papers.**

- *Measure Before You Tune*: paired twins on the same task and server, task buckets, counters from the traces, and a planted `ImportError` to test whether the hidden-test phase imports the agent's edits. 182 runs.
- *Blast Radius* (this repository): the forward walk lost. Ripple recall 23.6% against 39.6% for a keyword ranking; 49 of 278 gold files do not exist before the fix.
- *The Edit Gate* (this repository): the backward walk put a Phase 2 test file in its top five on 54.3% of tasks against 41.9% for naming and 37.2% for grep, 19.4% on fastapi, and could not tell a right edit from a near miss.
- Craft: a number-to-source audit caught five wrong statements before submission (one was "a tenth of gold files are created" for 49 of 278). The Kaggle Writeup's "Project Description" field is the body of the paper; we first submitted a 90-word blurb there and found out two days later.

## 5. Where the winners were ahead of us

| | Winners | Us |
|---|---|---|
| Task pool | 444 verified tasks from 15 libraries; 319 runs plus 206 mined tasks; a new domain | the 129 public tasks, 33 of them in live runs |
| Instrument checked before use | gold passes twice and empty fails on every task; replay agreement measured; reference and naive patch per task | local sandbox known wrong on two of four repositories, never measured against the scorer |
| Size against the noise | hundreds of paired outcomes, intervals, the run-to-run spread reported | 33 tasks by two arms; Basu puts 48 pairs at 5% power to see a two-task gain |
| Release | dataset, runner or Docker image, and a CPU notebook that recomputes every table | per-task CSVs, scripts and a notebook: the same kind, a tenth of the scale |
| Decision rule | logged before the data existed | seed rules revised after a full run (disclosed) |
| Title | the finding, as a sentence | a method name and a tool name |

Not everything was a gap. Stating negative results plainly, tracing every number to a source and publishing the code are what the winners did too. Two of the Best Paper's main results are nulls.

## 6. Rules we keep

1. Measure the noise floor first: the same files, fresh draws. Simulate any decision rule on identical arms before trusting it.
2. Verify the testbed before it measures anything: on every task the gold patch passes twice and an empty patch fails.
3. One variable per version, judged by a paired local run sized for the effect. Never by a daily board score.
4. A claim read from logs gets a negative control.
5. Read the top public configurations and the forum before building.
6. Spend on picking and checking before navigation: resample at the edit site, tests the model writes, agreement to pick. Feedback that says "still wrong" beats a pointer to where.
7. Count multi-site tasks on their own. That is where the tasks are lost.
8. Passing tests is a weak oracle. Add a second check that does not share a process with the patch.
9. For a paper: a task pool beyond the competition's own, every candidate graded and released, a CPU notebook that recomputes each table, the rule logged before the data, the finding in the title.
10. Null and negative results get submitted, stated as the finding.

## Sources

Paper Track winners (each released under CC BY 4.0):

- Harsh Patel. Small Coding Agents Fail at the Edit, Not the Search. https://www.kaggle.com/competitions/gemma-4-developer-agent-paper/writeups/new-writeup-1794341777277
- Elias T.-H. Shieh. CompactFork: Rerunning Coding Agents from Compaction Boundaries. https://www.kaggle.com/competitions/gemma-4-developer-agent-paper/writeups/new-writeup-1794212468838
- Andreas Loeffler, Benni. RT-SWE-Bench: Passing Tests Is Not Enough for Coding Agents on Real-Time Code. https://www.kaggle.com/competitions/gemma-4-developer-agent-paper/writeups/new-writeup-1793820997310 and https://github.com/andreas-loeffler/rt-swe-bench

Main competition:

- Final private leaderboard. https://www.kaggle.com/competitions/gemma-4-developer-agent/leaderboard
- Yurnero, conor, Alehandreus. [1st place solution] On the Robustness and Integrity of SWE Benchmarks. https://www.kaggle.com/competitions/gemma-4-developer-agent/writeups/by-yurnero-alehandreus-conor
- Korokke3. 13th place: unmodified public baseline + 11 ablations that didn't help. https://www.kaggle.com/competitions/gemma-4-developer-agent/writeups/13th-place-unmodified-public-baseline-11-ablati
- Basu. What Actually Improves an AI Coding Agent? 61 Experiments with Gemma 4. https://www.kaggle.com/competitions/gemma-4-developer-agent/writeups/what-actually-improves-an-ai-coding-agent (read as far as its adapter section)

The writeups were written before the board as read on 10 December (7,142 teams). Where a writeup's count or score differs from it, section 1 uses the board.

Ours: `README.md`, `data/bench/report.md` and `data/gate/report.md` in this repository; the public notebooks https://www.kaggle.com/code/grandmastashake/getting-started-gemma-4-developer-agent and https://www.kaggle.com/code/grandmastashake/edit-gate-shipped-code-graphs-and-embeddings.
