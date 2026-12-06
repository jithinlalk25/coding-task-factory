# Architecture

Coding Task Factory turns one Python + pytest repository into validated Harbor 0.25 feature-development task packages.

- Every UI action is a CLI command: the UI starts `factory` commands and reads the files they write.
- Three file contracts connect the parts: the **CLI** (Contract 1), the **run folder** (Contract 2), the **export layout** (Contract 3).
- What each check means and proves: [VALIDATION.md](VALIDATION.md).

## Layout

| Path | What | Committed |
|---|---|---|
| `src/task_factory/` | The Python package (CLI `factory`) | yes |
| `src/task_factory/prompts/`, `templates/`, `cheats/` | Prompt files; package templates (grader, parser, run script, `solve.sh`, solver-image Dockerfile); the 9 grader cheats | yes |
| `src/task_factory/server/` | FastAPI server; built UI bundle in `server/static/`; UI help pages in `server/content/` | yes |
| `ui/` | UI source (React + Vite + TypeScript); `npm run build` writes `server/static/` | yes |
| `packs/click/` | The repo pack (below) | yes |
| `tests/` | Unit tests (no model, no Docker) | yes |
| `Dockerfile`, `scripts/factory-docker` | Factory image (CLI + Docker CLI, Compose, buildx, Harbor) and its launcher: host Docker through the socket, repo mounted at the same path | yes |
| `dataset/` | The shipped export (Contract 3), built by `factory export runs/<id>... --out dataset` | yes, once built |
| `.factory/` | Local state: repo checkouts, worktrees, LLM cache, novelty caches, `validate/`, `bench/`, `cheatprobe/` outputs | no |
| `runs/<run_id>/` | One folder per pipeline run (Contract 2) | no |

## Modules (`src/task_factory/`)

| Module | Job |
|---|---|
| `cli.py` | `factory setup · doctor · run · validate · benchmark · export · report · ui · cheatprobe · pack` |
| `config.py`, `context.py` | Paths, `.env` loading, repo-pack loader (`RepoPack`); the active pack, local-state root and language |
| `setup.py` | `factory setup` and `factory doctor` |
| `llm.py` | Model client on `ANTHROPIC_API_KEY` (Anthropic SDK): JSON/text calls (`ask`), file-editing agent (`agent`), response cache, per-call log, cost from `PRICES` |
| `api_agent.py` | The agent's tool loop: list, glob, grep, read, write, edit; paths jailed to the worktree; no shell |
| `harbor.py` | The only caller of the `harbor` command (pinned 0.25.*) |
| `workspace.py`, `procs.py` | Repo checkout, git worktrees, test runs in the task image (`--network none`); child-process registry for clean stops |
| `lang/base.py`, `lang/python_pytest.py` | Language interface: test command, log parser, test-file editing, mutation operators, probe runner. Only Python + pytest is built |
| `pipeline/` | `plan.py` (cells, plan, plan gates), `build.py` (spec, blind tests, guards, gold, fast gates, trace, mutation repair), `package.py`, `prompting.py`, `run.py` (the driver) |
| `gates/` | `structure`, `novelty`, `dedupe`, `mutation`, `spread` |
| `difficulty.py` | Harbor check (lint, oracle ×3, nop), solver trials (`solve`), the difficulty rule (`judge`) |
| `fairness.py` | Audit, blind probe referee, "as today" probe, fair repair |
| `certify.py` | Certification block per task (`verdict` = the rule) |
| `validate.py`, `benchmark.py`, `cheatprobe.py`, `report.py` | `factory validate`, `factory benchmark`, `factory cheatprobe`, `pipeline_run.json` + scorecard |
| `export.py`, `grader.py` | Run folders → export layout; `add_benchmark`. Installs the current grader into exported packages |
| `server/` | REST + SSE over Contracts 2 and 3; starts CLI commands as subprocesses |

## Repo pack (`packs/<name>/`)

- `pack.toml` holds every repo-specific value: repo URL, base commit, licence, source and test dirs, language, instance prefix, image names, `base_min_passed`, novelty sources, frozen-message rules, hazard categories, prompt wording (`[prompt_vars]`), the cells and the building blocks (`[[blocks]]`: name, description, optional `cells`).
- `environment/Dockerfile` + `environment/requirements.lock`: the task image, copied into every package.
- `novelty/<issues_cache>`: a snapshot of the repo's issue and PR titles, so `factory setup` needs no GitHub API call.
- Pipeline code reads repo values only from the pack (the UI server's default pack name is the one hard-coded `click`).

## Contract 1: CLI

Global option: `factory --pack NAME|PATH <cmd>` (default: `FACTORY_PACK`, else the only pack under `packs/`). Full flags: `factory <cmd> --help`.

| Command | Does | Exit |
|---|---|---|
| `factory doctor [--json]` | Checks Docker, Harbor version, API key (free models-endpoint call), repo checkout, images, that Docker can mount the repo folder, novelty caches | 0 = ready |
| `factory setup [--rebuild] [--refresh-issues]` | Clones the repo at the base commit, builds the env and solver images, runs the base suite, prepares novelty caches (upstream `main` clone; issue titles from the pack snapshot, or GitHub with `--refresh-issues`) | 0 ok, 1 failed |
| `factory run [--run-id ID] [--n 1] [--seed N] [--cells a,b] [--k 3] [--no-solver] [--workers 3] [--gen-model opus\|haiku\|<id>] [--max-usd USD] [--fresh]` | One pipeline run into `runs/<run_id>/`. Fixed behaviour: novelty and dedupe reject (after one re-plan), mutation repair then reject, ≥3 files asked of the plan (one re-plan, then logged), gold file count and rewrite ratio logged (`spread` warn, never a reject), every valid package gets a Harbor check (also with `--no-solver`), on hard tasks the Opus solve and the fairness stage, export on finish. `--gen-model haiku` (or `FACTORY_GEN_MODEL`) is a cheap wiring test; `--fresh` ignores cached model calls | 0 ok, 2 aborted, 143 stopped |
| `factory validate PATH... [--no-harbor] [--out DIR]` | Structure + name integrity; with Harbor: lint, oracle ×3 = 1.0, nop = 0.0. Writes `DIR/validate.json`, `DIR/events.jsonl` (default `DIR` = `.factory/validate/<timestamp>`) | 0 = all valid |
| `factory benchmark PATH... [--k K] [--model haiku\|opus] [--out DIR] [--into EXPORT]` | Solver trials on packaged tasks (below) | 0 = every task has k graded trials |
| `factory export RUN_DIR... --out DIR [--cheatprobe DIR]... [--selfcheck DIR]` | Writes the export layout (Contract 3). `--cheatprobe`: `factory cheatprobe` output folders, summarised into `evidence/_dataset/cheat_probe.json`. `--selfcheck`: Harbor oracle and nop runs on the exported packages as `DIR/<instance_id>/{oracle,nop}` (the `-o` folders of the plain `harbor run` command), recorded in each task's `validation_matrix.selfcheck`. Refused (old export kept) if the secret scan finds a key | 0; 1 = refused or bad input |
| `factory report RUN_ID [--json]` | Run scorecard (`--json`: the run's `pipeline_run.json`) | 0 |
| `factory ui [--port 8321] [--no-browser] [--host 127.0.0.1]` | Starts the web UI (`--host 0.0.0.0` inside the factory container) | |
| `factory cheatprobe TASK... [--tag T] [--workers 3]` | 9 grader cheats + gold/nop controls through Harbor → `.factory/cheatprobe/<tag>/summary.json` | 0 = all `blocked`/`ok` |
| `factory pack [--json]` | Prints the loaded pack ([fields](#field-reference)) | 0 |

**`factory doctor`** checks: `docker, harbor, keys, repo, env_image, mounts` (only once the env image exists), `solver_image` (warn only), `novelty_main, novelty_issues`. `ok` = no `fail` ([JSON fields](#field-reference)).

**`factory run`:**
- Creates `runs/<id>/`. A run id held by a live process is refused (exit 1); any other existing folder resumes (same id = same LLM cache salt; finished calls replay for free).
- Exit 2 = aborted: broken infra, missing or rejected API key, or a rate/spend limit still hit after retries.
- `--no-solver` = `--k 0`: no solver, no fairness stage; packages are still confirmed with Harbor.
- SIGTERM/SIGINT: kills child processes, containers labelled `task-factory.run=<run_id>` and this run's Harbor containers; emits `run_finished {status: stopped}`; exit 143.

**`factory benchmark`** (`benchmark.py`) runs `difficulty.solve`, the pipeline's solver code, on a byte-identical copy of each package (`OUT/tasks/<task>`, so Harbor's `task_checksum` equals the package's):
- `--model haiku` (k=3): terminus-2 + `anthropic/claude-haiku-5-5`, `--ak max_turns=150` (the one logged deviation), infra-only retries. `--model opus` (k=1): the spec-only `claude-code` solve on the solver image (`OUT/solver_view/`). Both on `ANTHROPIC_API_KEY`. Default `OUT` = `.factory/bench/<model>-k<k>`.
- Judging: `difficulty.judge` (hard = fails ≥2 of 3 graded trials; a timeout is a graded fail, infra is excluded). No oracle/nop check (use `factory validate`).
- Resumable: a trial counts when finished, on the package's current `task_checksum` and not infra; only missing trials run. A changed package starts over; an `OUT` holding another model or k is refused.
- Writes `OUT/events.jsonl` (`cand: null`), `OUT/history.jsonl` (one `difficulty_history` row per job, section `shipped:<model>:<agent>`), `OUT/jobs/`, `OUT/benchmark.json`.
- `benchmark.json`: one row per task with its trials, judged label and cost ([fields](#field-reference)).
- `--into EXPORT` calls `export.add_benchmark` (Contract 3).

## Contract 2: run folder (`runs/<run_id>/`)

| File | Content |
|---|---|
| `run.json` | `{run_id, pid, status: running\|ok\|aborted\|error\|stopped, config, pack, base_commit, backend, started_at, finished_at, summary}`. `config` = `RunOptions`; `summary` = `run_finished.summary` |
| `events.jsonl` | The live event log (below) |
| `calls.jsonl` | One row per model call (below) |
| `cand/<slug>/` | Candidate files: `idea.json` (incl. `plan_gate`, `novelty`, `dedupe`, `replanned`), `instruction.md`, `instruction_lean.md`, test file, `gold.diff`, `gold_attempts.json`, `trace.json`, `mutation.json`, `mutation_repair.json`, `record.json`, `error.txt` on a crash |
| `cand/<slug>/record.json` | `{cand, cell, slug, title, status, reason?, task?, f2p, p2p, attempts, first_pass, plan_secs, gen_secs, wall_seconds, spread, trace, mutation, difficulty?, ...}`; rewritten with `difficulty` after the checks of a valid package |
| `tasks/<task>/`, `repaired/<task>/` | Harbor packages as packaged, and after a fair repair |
| `jobs/` | Harbor job folders |
| `difficulty_history.jsonl` | One row per Harbor check (source of truth); `difficulty*.json` = per-section views derived from it |
| `harden/` | Fairness reports: `<task>[@repaired]/audit_report.json`, probes, `repair_<task>.json`; `mutation_repaired.json` beside it |
| `certification.json` | `{task: {version, checks, failed, missing, certified_valid, certified_hard}}` |
| `pipeline_run.json` | Telemetry (below) |
| `export/` | The export layout of this run, written when the run finishes with a valid task |

**`calls.jsonl` row:** one model call ([fields](#field-reference)). Solver trials are `kind: eval` rows with `task` and `solver`. `cost_usd` = token usage × `llm.PRICES`; a cached replay logs the original call's cost again. A call that failed after billing tokens (refusal, timeout, turn cap, spending limit inside an agent) is logged with `error`, `key: null` and its cache key in `call_key`, so it counts once and never hides a later success of the same call.

**Spending limit:** `RunOptions.max_usd` (`--max-usd`). `llm.check_budget` runs before every live API call, agent turn and solver check; billed spend = every non-cached `calls.jsonl` row of the run id (a resume keeps what was already spent). Reaching it raises `llm.BudgetReached`, a `RunAbort`: no new work starts and valid tasks are kept. `run.estimate` prints the expected $ and minutes per candidate before the first API call. An API refusal raises `llm.Refused` (a plain error: that candidate fails, the run goes on).

**`difficulty_history.jsonl` row:** one Harbor check (lint, oracle, nop, and the solver trials with their rewards, cost and judged label; [fields](#field-reference)). A gold-only fair repair adds rows with `carried_from`.

**`pipeline_run.json`:** `{pipeline, tasks: [row], factory}`.
- Row: one per candidate ([fields](#field-reference)). Counts every model call tagged with the candidate id (planning, gates, generation, repairs, fairness referees), not the solver. `model_calls` includes cached replays; `attempts` = gold generate-and-check cycles; `wall_seconds` = planning + building + gates; `n_input_tokens` includes cache reads and writes; `n_cache_tokens` = cache reads.
- `factory`: run-level totals (yield, cost, generation and solver setup, difficulty, certification) and every candidate's record ([fields](#field-reference)).

### Event log

One JSON object per line: `seq` (from 1), `ts` (unix seconds), `type`, `cand` (`c01`, `c02`… or `null` for run-level events).

| `type` | Extra fields |
|---|---|
| `run_started` | `run_id, config, pack, base_commit, backend, cells: [{cand, cell}]` |
| `cand_started` | `index` (1-based), `cell` |
| `stage` | `stage, status: started\|ok\|failed\|retry, secs?, detail?` |
| `gate` | `gate, status: pass\|warn\|fail, detail?` |
| `llm_call` | `stage, kind: gen\|eval, model, cost_usd, input_tokens, output_tokens, cache_tokens, secs, cached` |
| `trial` | `task, agent, model, trial, reward, f2p, tag, cost_usd, secs` |
| `cand_finished` | `status: valid\|rejected\|error\|aborted, reason?, task?, slug?, title?` |
| `cand_checked` | `task, hard, resolved_at_k, fairness, error`: the candidate's checks (Harbor, solver, Opus, fairness) are over; `hard` is the final version's label |
| `cand_certified` | `task, label, certified_valid, certified_hard, failed, missing`: one per valid candidate, right after its `cand_checked` (at the end of the run if it had no checks or a check failed) |
| `log` | `level, msg` |
| `run_finished` | `status, summary` |
| `check` (`factory validate` only) | `task, check: structure\|lint\|oracle\|nop, status: started\|pass\|fail, detail?` |

- Stages: `base_health, plan, novelty, dedupe, spec, tests, guards, gold, trace, package, mutation, harbor, solver, opus_solve, fairness, certify`. `solver` = Haiku k trials (it carries the `hard=` note); `opus_solve` = the Opus spec-only solve on hard tasks.
- Gates: `backend, base_health, grounding, building_block, novelty, dedupe, gold, nop, regression, spread, traceability, structure, name_integrity, mutation, fairness`. Run-level (`cand: null`): `backend` (API key check before anything else), `base_health`, and `novelty` when the caches from `factory setup` are missing.
- `stage` events pair (`started`, then `ok`/`failed`); `gold` may emit `retry` between. `cand_finished` ends the build (a valid task's validity is final); `harbor`/`solver`/`fairness` run after it, their `detail` names the task, and `cand_checked` ends them. Each valid candidate gets its own `certify` stage (label as `detail`) right after its checks; the run-level `certify` (`cand: null`) at the end writes `certification.json` and certifies any candidate not yet certified.
- `detail` is a short string, except `stage: plan, status: ok`, where it is `{slug, title, cell}`. A re-planned candidate emits a second `plan` pair; the last wins.
- `trial.model` is Harbor's model string (`anthropic/claude-haiku-5-5`); `trial.secs` is agent time.
- `run_finished.summary` = `{candidates, valid, certified_valid, certified_hard, hard_tasks, generation_usd_api_equiv, wall_seconds, aborted}`; a stopped run has `{reason, containers_killed}`.

## Contract 3: export layout (`dataset/` and `runs/<run_id>/export/`)

Written by `export.export_runs` (no model, no Docker) into a temp folder and swapped in, so readers never see half an export. Missing values are `null`, never left out.

| Path | Content |
|---|---|
| `index.json` | The catalogue (below) |
| `generated_tasks/<iid>/` | Harbor package: `instruction.md`, `task.toml`, `environment/`, `solution/`, `tests/` |
| `evidence/<iid>/evidence.json` | Every check for one task (below) |
| `evidence/<iid>/cand/`, `harden/`, `mutation/` | Raw reports: idea, specs, tests, gold, gold attempts, trace, mutation, audit, probes, repair reports, `gold_before_*.diff` |
| `evidence/<iid>/harbor_runs/index.json` | Every Harbor trial of the task, any version: `[{job, trial, agent, model, version_dir, version_source, task_checksum, matches_shipped, reward, f2p, p2p, canary, exception, cost_usd, n_input_tokens, n_output_tokens, n_cache_tokens, episodes, max_turns, started_at, finished_at, failed_tests: {f2p, p2p}, files}]` |
| `evidence/<iid>/harbor_runs/<job>/<trial>/` | `result.json`, `verifier/{reward.json, grading_details.json, agent.diff, test-stdout.txt}`, `agent/trajectory.json.gz` |
| `evidence/_dataset/` | Dataset-level evidence, rebuilt by every export (below) |
| `evidence/_rejected/<run>/<slug>/` | Failure cases: every rejected or failed candidate's generation files (idea, specs, tests, gold, gold attempts, gate reports) plus `rejection.json` (its `index.json` row) |
| `trajectory/<iid>/<model>/rollout_N/` | `result.json`, `verifier/reward.json`, `verifier/grading_details.json`, `agent.diff`. Only rollouts whose Harbor `task_checksum` equals the shipped package (`export.task_checksum`); all others stay in `harbor_runs/` |
| `pipeline_run.json` | Telemetry rows of the shipped tasks, copied from each run's own `pipeline_run.json`; extras under `factory` |
| `variation.json` | Cells × tasks, building blocks × tasks, files touched |
| `run_logs/<run>/` | Each source run's `events.jsonl`, `run.json` (without `pid`) and its own `pipeline_run.json` saved as `run_telemetry.json` (so the dataset has one `pipeline_run.json`), paths sanitized. The UI lists these runs as "shipped" (read-only, `runs/<id>` wins a shared name) and replays them; their tasks open from `dataset/`. Not named `runs/`: `.gitignore` drops any `runs/` folder |
| `README.md` | Short guide to the folder |

`evidence/_dataset/`:
- `dedupe_report.json`: every packaged task's dedupe verdict and re-plans.
- `secret_scan.json`: the whole export scanned, `.gz` members too. `key_shapes`, `key_values_found` and `env_assignments` (`SOME_API_KEY=<value>`) must be empty or the export is refused; `assignment_lookalikes` lists variable name and value length only. `factory benchmark --into` scans again after adding its files.
- `cheat_probe.json`: with `--cheatprobe` (pass it on every export that should carry the probe), the worst reward per cheat over the probed tasks.
- `gzipped_files.json`: evidence files the secret-lookalike filter stored gzipped.
- `qa_ledger.json`: the quality ledger. Per task: certification, gold attempts, mutation blocks caught, novelty, fairness repair, Haiku solved/attempts on the shipped spec and tests, independent full solves. For the dataset: failure causes, gold right on the first try, a pooled Haiku solve rate with a Wilson 95% interval, the cheat-probe result. Summed up in `README.md`.

**Shipping rule:** every certified-valid task ships (the plan-time dedupe gate keeps duplicates out); latest version of each task (`repaired` > `tasks`).

**`index.json`**, **`evidence.json`**, **`variation.json`** and the export **`pipeline_run.json`** are self-describing JSON; their keys are in the [Field reference](#field-reference). `evidence.json` `checks` has `status: pass|warn|fail|missing` per check, plus `not_hard` / `skipped` labels (see [VALIDATION.md](VALIDATION.md#claims-matrix)).

**`add_benchmark(export_dir, benchmark, jobs_root, *, only=None)`** (behind `factory benchmark --into`) updates an export in place, idempotently (a trial already in `harbor_runs/` is skipped):
- every trial → `evidence/<iid>/harbor_runs/`; judged trials on the shipped checksum → `trajectory/<iid>/<model>/rollout_N/` (N continues);
- `evidence.difficulty` gets a row (`section: shipped:<model>:<agent>`, `source: "factory benchmark"`);
- a complete terminus-2 + Haiku k=3 run on the shipped bytes becomes the latest label (`difficulty_label`, `checks.difficulty`, index `haiku`); a complete Opus run becomes `checks.opus_spec_solve` and index `opus`;
- certification is re-derived with `certify.verdict`; every label or `certified_hard` change goes to the command output, `index.json` `notes` and `benchmarks`, and the task's `notes`; counts, funnel, solver spend, `variation.json` and `README.md` follow.

## Field reference

<details>
<summary>JSON keys of every file above</summary>

**`factory pack --json`** = `{name, display_name, version, slug, url, base_commit, license, source_dir, test_dir, language, instance_prefix, image, solver_image, base_min_passed, cells: [{name, description, files}], blocks: [{name, description, cells}]}`.

**`factory doctor --json`** = `{ok, backend: api|none, pack, checks: [{name, status: pass|warn|fail, detail}], models: {generation, solver}, keys: {ANTHROPIC_API_KEY: set|not set}}`.

**`benchmark.json`** = `{generated_at, agent, model, k, tag, rule, infra_retries, harbor, litellm, max_turns?, effort, deviation?, total_cost_usd, spent_last_invocation_usd, counts: {tasks, complete, hard}, tasks: [{task, instance_id, source, source_checksum, task_checksum, ran_on, model, agent, k, judged, ran_now, spent_now_usd, complete, resolved_at_k, resolve_rate, mean_reward, graded, fails, timeouts, infra_failures, hard, cost_usd, date, jobs, trials: [{trial, job, dir, used, reward, f2p, p2p_ok, tag, error, cost_usd, secs, n_input_tokens, n_output_tokens, task_checksum, started_at, finished_at}]}]}`. `used` = one of the k judged trials (first k graded by start time).

**`calls.jsonl` row** = `{ts, cand, stage, kind: gen|eval, model, backend, cached, salt, cost_usd, secs, turns, usage: {input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens}, key?, effort?, error?, call_key?}`.

**`difficulty_history.jsonl` row** = `{ts, cand, task, tag, dir: tasks|repaired, model: haiku|opus, section: "<dir>:<model>:<solver>" (or "<dir>:check:harbor"), lint_rc, oracle: [..], nop: [..], harbor_valid, harbor_rc, error?}`; when a solver ran, also `{solver_job, k, trials: [{trial, reward, f2p: "a/b", p2p_ok, error, tag, cost_usd, agent_secs, setup_secs, agent_version, n_input_tokens, n_output_tokens}], solver: {agent, model, effort, max_turns?, deviation?, infra_retries, harbor, litellm, agent_version?}, resolved_at_k, resolve_rate, mean_reward, graded, fails, timeouts, infra_failures, hard}`.

**Run `pipeline_run.json` `factory`** = `{run_id, seed, repo, base_commit, pack, options, candidates, valid, aborted_candidates, yield, first_pass_yield, usd_generation_api_equiv, usd_per_valid_task_api_equiv, wall_secs, aborted, generation: {backend, model, effort, anthropic_sdk, system_prompt}, solver, cache, cost, difficulty, hard, certification, tasks: [record]}`.

**Run `pipeline_run.json` row** = `{instance_id, model, wall_seconds, model_calls, attempts, n_input_tokens, n_output_tokens, n_cache_tokens, cost_usd_api_equiv}`.

**`index.json`:**
- Top level: `{generated_at, repo, base_commit, source_runs, counts, tasks, funnel, qa, rejected_candidates: [{run, cand, slug, status, cell, title, building_block, gate, reason, reached: {f2p, p2p, attempts, gold_stats, spread, trace, mutation}, generation_usd, generation_usd_api_equiv, model_calls, evidence, files}], not_shipped: [{id, task, run, version, certified_valid, certified_hard, reason}], grader: {source, grade_py_sha256}, trajectory: {rollouts, tasks, by_task}, dataset_evidence, run_logs, notes, benchmarks?}`. `run_logs` lists the runs shipped under `run_logs/`; `qa` = the quality-ledger summary (same as `evidence/_dataset/qa_ledger.json`).
- `counts` = `{tasks, certified_valid, certified_hard, hard_label_flipped, trajectory_rollouts, tasks_with_trajectory_rollouts}`.
- `tasks[]` = `{instance_id, title, summary, cell, building_block, run, version, certified_valid, certified_hard, f2p, p2p, gold: {files, hunks, added, removed, file_names}, haiku: {k, resolved_at_k, mean_reward, hard, date, flipped, history}, opus: {solved, date}, mutation: {hunks_killed, kill_rate, status, cosmetic, survived}, novelty, spec_words, cost: {generation_usd, generation_usd_api_equiv, solver_usd, solver_usd_by_model}, wall_seconds, checks: {name: status}, trajectory_rollouts, task_checksum, repaired, notes}`. `generation_usd` is the billed cost; `generation_usd_api_equiv` also prices the calls answered from the cache (not billed). The UI shows the billed figure.
- `funnel` = `{stages, definitions, total, per_run: {<run>: row}, dataset: {packaged, shipped, shipped_certified_hard}}`; row = `{candidates, rejected: {total, by_gate}, valid, certified_valid, hard, certified_hard, replanned}`.
- `benchmarks` (after `factory benchmark --into`): `[{date, agent, model, k, harbor, max_turns, tasks, judged, rollouts_added, cost_added_usd, label_changes: [{instance_id, from, to, resolved_at_k, date}], certified_hard_changes: [{instance_id, from, to, missing}]}]`.

**`evidence.json`** = `{instance_id, title, idea, checks, certification, validation_matrix, difficulty, difficulty_label, trajectories, cost, provenance, raw_files, notes}`:
- `checks`: `valid, novelty, traceability, mutation, audit, probe_referee, today_probe, difficulty, opus_spec_solve`, each with `status: pass|warn|fail|missing`; `difficulty` is `pass` (hard), `not_hard` or `missing` (never judged), and `audit, probe_referee, today_probe, opus_spec_solve` are `skipped` (with a `reason`) on a task that was never hard, since they run only on hard tasks; a task that lost its hard label after a repair keeps its audit and probe results and shows `opus_spec_solve` `skipped`. `certification` = `{certified_valid, certified_hard, version, failed, missing, source, rule}`.
- `validation_matrix` = `{base, gold: {f2p_pass, f2p_total, p2p_pass, p2p_total, reward}, oracle: [x3], nop: [x1], lint_rc, harbor_check: {date, tag, version, what, grader_current}, selfcheck, source}`. `base`/`gold` come from the latest Harbor nop/oracle trial. `selfcheck` = `{oracle_reward, nop_reward, checksum_matches_shipped, canary}` from `factory export --selfcheck` (then `base`/`gold` come from those runs); `null` without it.
- `difficulty` = every solver check: `[{date, ts, section, version, tag, model, agent, k, resolved_at_k, mean_reward, hard, timeouts, infra_failures, harbor, max_turns, job, carried_from, ran_on_version, same_spec_and_tests_as_shipped, same_gold_as_shipped, on_shipped_bytes, used_for_label, trials: [{trial, reward, f2p, p2p_ok, tag, cost_usd, secs, episodes, failed_f2p, task_checksum}]}]`.
- `difficulty_label` = `{current, history, flipped, matches_certification, note}`; `trajectories` = `{rollouts, shipped_checksum, note}`.
- `cost` = `{generation: {calls, cached_calls, n_input_tokens, n_output_tokens, n_cache_tokens, usd_api_equiv, usd_spent, llm_secs, models}, generation_usd, generation_usd_api_equiv, solver_usd, solver_usd_by_model, solver_calls, solver_note, attribution, wall_seconds}`. `attribution` counts how calls were matched to the task; for factory runs every call carries its candidate id.
- `provenance` = `{run, seed, cell, shape, slug, task, version, latest_version_on_disk, versions_on_disk, source_folder, repairs: [{kind: fair_repair|gold_fix|diff_vs_packaged, ...}], grader, gold_tries, first_pass}`.

**`variation.json`** = `{cells: [{name, description, files, tasks}], building_blocks: [{name, description, cells, tasks}], tasks: [{instance_id, cell, building_block, shape, run, title, files_touched, planned_files, gold, f2p, certified_hard}], files: {path: [iid]}, dedupe_source}`. From the CLI (and a run's own export), `cells` and `building_blocks` list every one of the pack's, with descriptions.

**Export `pipeline_run.json`** = `{pipeline, tasks: [row], factory: {source_runs, runs, tasks: {iid: {run, slug, row_source, cached_calls, usd_api_equiv, usd_spent, llm_secs, models, solver_usd, solver_calls, attribution}}, generation_total, generation_not_shipped, attribution_methods, notes}}`.

</details>
