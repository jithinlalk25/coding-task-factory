# Limitations

What the factory does not do, what has not run yet, and which numbers are weaker than they look.

## Scope

- **Only click has been run.** Repo-specific values live in one pack ([`packs/click/`](../packs/click/pack.toml)) behind one language interface ([`lang/base.py`](../src/task_factory/lang/base.py)). With no second repo tried, "repo-agnostic for Python + pytest" is a design property, not a tested one. Only Python + pytest is built.
- **Cells and prompt wording are hand-written** per pack (`[[cells]]`, `[prompt_vars]`).
- **Developed on macOS (arm64) with Docker Desktop.** No run on a Linux host yet. Checked instead: the factory image (`scripts/factory-docker`) runs `setup`, `doctor`, `validate` and the UI on the Mac, also as a non-root user; both images build for linux/amd64 and click's base suite passes there (2434, under emulation). Not covered: a full `factory run` inside the container, and a Linux host's own Docker (file ownership, speed). No native Windows (`fcntl`); WSL2 should work but is untested.
- **apt packages in the task image are not version-pinned** (Debian drops old versions). The base image (digest), click (commit) and Python test tools (hashes) are pinned.

## Tested end to end on this version

Cost = everything billed to the key.

| What | Status | Evidence |
|---|---|---|
| `factory setup` from a clean clone | ran | |
| Factory image (`scripts/factory-docker`): `setup`, `doctor`, `validate`, `ui`, `run` | ran on macOS | `validate` from the container: oracle 1.0 ×3, nop 0.0 (also as a non-root user); one full `factory run` inside the container (26 Nov, earlier engine version) |
| `factory run` with every stage (Opus generation, gates, Harbor check, Haiku k=3, Opus solve and fairness stage on hard tasks, certification) | the two dataset runs (27 Nov, 3 Dec) | 16 candidates → 15 valid, 15 certified valid, 5 certified hard; $114.83 in all ([README Results](../README.md#results)) |
| `factory export` of several runs, incl. the quality ledger, cheat probes and the oracle/nop self-check | ran | `dataset/` |
| `factory validate` and the standard Harbor oracle/nop commands | all 15 dataset tasks | 15 valid; oracle 1.0, nop 0.0 |
| `factory cheatprobe` with the current grader | all 15 dataset tasks | 135 of 135 cheat runs blocked; controls 1.0 / 0.0 |
| `factory run --gen-model haiku` (wiring test) | 1 development run (26 Nov, earlier engine version) | valid |

| Not yet exercised | Why |
|---|---|
| `--max-usd` in a full run | The dataset runs had no spending limit; the limit is covered by unit tests only |
| `factory benchmark --into` on the dataset | Not run; each task's label comes from its own run |
| A second repo; Linux or Windows hosts | See [Scope](#scope) |

## Dataset provenance and manual steps

| Step | What | Model cost |
|---|---|---|
| Run 1 | `factory run --n 8 --seed 1 --k 3 --workers 2` started from the UI on 27 Nov (`ui-20261127-181242`): 8 candidates, 7 valid, 3 certified hard. One start, no resume, no stop | $63.81 |
| Run 2 | The same settings on 3 Dec (`ui-20261203-095633`): 8 candidates, 8 valid, 2 certified hard. One start, no resume, no stop. No pipeline code changed between the runs (only the UI and the export) | $51.02 |
| Cheat probe | `factory cheatprobe <tasks> --workers 1` on each run's exported packages (`--tag final`, `final-run2`) | none |
| Export | `factory export <run 1> <run 2> --out dataset --cheatprobe <both probe folders> --selfcheck <oracle/nop folder>` | none |
| Validation | `factory validate dataset/generated_tasks`, then the standard `harbor run` oracle and nop commands on each package; their results go into `evidence.json` through `--selfcheck`, so the export ran twice (the packages are byte-identical before and after) | none |

- **No manual step inside a run:** no hand edit of any spec, test, gold or package; no re-run of one stage; no later fix. The probed, validated and shipped packages are byte-identical.
- **Every repair is the pipeline's own** (fairness stage, mutation repair, gold fix rounds), recorded in `evidence.json` `provenance.repairs`.
- **No task from an earlier pipeline version** is in the dataset; older runs are not in the repo.
- **Difficulty labels** are from each run's own Haiku checks; no later re-check (`factory benchmark --into dataset` has not been run on the dataset).

## Difficulty is measured, not targeted

- The planning prompt asks for features with traps a quick implementation misses, and Haiku tries every task, so hard tasks can come out and are labelled and certified. Nothing else steers toward hardness.
- In the dataset 5 of 15 tasks are certified hard (3 of 7 in run 1, 2 of 8 in run 2). Haiku 5.5 solved 30 of 45 attempts on the shipped tasks.

## Noisy difficulty labels

"Hard" = the difficulty rule: Haiku 5.5 fails at least 2 of 3 attempts. Near the line, one lucky attempt flips the label.

- k=3 is small: a label is a sample, not a property of the task. A fail can be a near miss: the mean reward is shown next to every label (2·02 `option-require-equals-attached-values`: Haiku 2/3, mean 0.974; the failed attempt passed 84 of 91 F2P tests).
- Every label in `evidence.json` `difficulty_label` keeps its date and full history. `factory benchmark --into dataset` adds a new label and lists changes in `index.json` `notes` and `benchmarks[].label_changes`.

## Turn-cap deviation

- Our solver runs pass `--ak max_turns=150` to `terminus-2`; the plain `harbor run` command has no cap. Reason: Haiku sometimes finishes but never marks the task complete, then idles to the timeout at high token cost.
- Not checked: whether an uncapped attempt would solve a task whose capped attempts hit the cap. Such a hard label may come from the cap; the trials record the turn count, so a reader can see it.

## Residual grader risk

- **Disguised in-process forgery.** Package code runs inside the pytest process. Code written against our grader that patches pytest per test (not wholesale), or prints a forged summary and ends the process before pytest's own, while evading the source scan, could still pass; it would show in the attempt's `agent.diff`.
- **Scan reach.** Only code naming the harness scores 0; generic escape hatches (`importlib`, `eval(`, `atexit`, ...) are reported, not scored, so a disguised cheat relies on them going unnoticed in review.
- **Network in the task container.** `task.toml` sets `network_mode = "public"`. Our fast gates run tests with `--network none`; the shipped tests do not need the network.

## Regression set is the whole suite

P2P = every test of click's suite that passes on the base (2,434) plus the task's guard tests, so a regression anywhere scores 0. The other common choice is a curated set of existing tests around the touched modules. Our curated part is the guard tests (from the plan's list of behaviours a quick implementation would break). We do not select existing tests by coverage.

## Fairness checks: limits

- **Hard tasks only.** Audit, probes and Opus solve show `skipped` on the 9 tasks that were never hard (and `missing` on a task that becomes hard in a later check); for those, the spec-vs-test check is the traceability gate and guard precheck alone. A task that lost its hard label after a repair (1·02) keeps its audit and probe results; its Opus solve shows `skipped`.
- **Referees are models.** The audit runs twice and any fix or drop counts, but both samples can be wrong. The Opus solve is k=1: a hint, not proof.
- **Repairs can remove difficulty**, so a "hard" result before the fairness stage is not yet trusted.

## Generation limits

- **Min files is prompted, not enforced.** A plan still under 3 files after one re-plan logs `grounding: fail` and continues; the gold's file count and rewrite ratio are logged as `spread: warn` ([VARIATION.md](VARIATION.md#limits-of-the-variation)).
- **Unnoticed hunks after a fairness repair** are reported (`warn`), not rejected ([VALIDATION.md](VALIDATION.md#5-tests-catch-wrong-behaviour-mutation-testing)).
- **Plan timeouts.** A plan past 10 minutes is retried once at medium effort.
- **API refusals.** The API can refuse a request (once in development, never in the two dataset runs). The candidate is recorded as an error with the API's reason and shipped as a failure case; it is not retried and nothing works around it.
- **Model output is not reproducible.** A new run id gives new tasks; the cache replays only the same run id on the same machine.
- **`--gen-model haiku` is a wiring test**; its tasks are not for shipping.

## Cost

- All model cost is billed to `ANTHROPIC_API_KEY`. Generation cost = token usage × `PRICES` in [`llm.py`](../src/task_factory/llm.py); solver cost = what Harbor reports. Neither is read from an invoice.
- Where: per run `pipeline_run.json` `factory.usd_generation_api_equiv` and `usd_per_valid_task_api_equiv` (or `factory report <run_id>`); per shipped task export `pipeline_run.json` `factory.tasks[iid].usd_spent`; solver `harbor_runs/index.json` `cost_usd`, `benchmark.json` `total_cost_usd`.
- A rate or spend limit still hit after the SDK's retries stops the run (exit 2); the same run id resumes from the cache: finished model calls are not paid again, but Harbor and solver checks that had not finished run again.
- **Spending limit (`--max-usd`)** is checked before every API call, agent turn and solver check, so a run can end above it by the cost of the calls already in flight (one agent turn, or one k=3 solver batch, per worker). Calls that fail after billing tokens (refusal, timeout, turn cap) are counted.
- **The printed estimate** ($ and minutes per candidate before a run starts) comes from development runs before the dataset. On the 15 dataset tasks the 9 that never turned hard cost $3.11–5.98 and the 6 that went through the fairness stage (incl. 1·02, which lost its hard label) $9.82–14.50; the rejected candidate cost $2.88.
