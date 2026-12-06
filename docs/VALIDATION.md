# Validation

How each validity claim is checked, where its evidence lands, and how to re-check it yourself.

Terms: **F2P** (fail-to-pass) = feature tests: fail on the base commit, pass with the gold. **P2P** (pass-to-pass) = regression tests: pass on both. **Gold** = the reference solution. **Oracle** / **nop** = Harbor runs that apply the gold / change nothing.

Evidence paths are in the export layout ([ARCHITECTURE.md](ARCHITECTURE.md#contract-3-export-layout-dataset-and-runsrun_idexport)): `runs/<run_id>/export/` after a run, `dataset/` after `factory export`. `evidence.json` = `evidence/<instance_id>/evidence.json` there.

## Claims matrix

| # | Claim | How it is checked | Evidence |
|---|---|---|---|
| 1 | The base commit is healthy | The repo's full suite in the task image: ≥2,400 passed (`base_min_passed` in the pack), 0 failed or error, else the run stops (exit 2) | `validation_matrix.base` |
| 2 | The gold passes | Docker fast gate (full suite + hidden tests, gold applied), then Harbor lint + oracle ×3, all 1.0 | `validation_matrix.gold`, `.oracle`, `.lint_rc` |
| 3 | Feature tests fail without the feature | F2P is computed, not declared; ≥5 required; Harbor nop = 0.0 | `validation_matrix.base`, `.nop`; `tests/fail_to_pass.json` |
| 4 | No regressions | P2P = every test that passes on the base + the guard tests; any P2P failure scores 0 | `tests/pass_to_pass.json` |
| 5 | Tests catch wrong behaviour | Mutation gate: undo each gold hunk, a graded test must fail; up to 20 seeded mutants logged | `checks.mutation` |
| 6 | Tests check only what the spec states | Guard precheck, traceability gate; on hard tasks the fairness stage and an Opus spec-only solve | `checks.traceability`, `.audit`, `.probe_referee`, `.today_probe`, `.opus_spec_solve` |
| 7 | The grader rewards only a real implementation | 9 cheat scripts run as fake solutions through Harbor | `evidence/_dataset/cheat_probe.json`; `.factory/cheatprobe/<tag>/summary.json` when you run it |
| 8 | The feature is not already upstream | Evidence from upstream `main`, docs and issue/PR titles; one judge call | `checks.novelty` |
| 9 | The package is well formed | [`gates/structure.py`](../src/task_factory/gates/structure.py): required files; `task.toml` with a 40-char `base_commit` and empty `docker_image`; gold and test patches share no file; non-empty F2P/P2P; lock file; no secrets, AI tells, personal emails, junk or probe scripts. Folder name = `metadata.instance_id` = `metadata.name` | gates `structure`, `name_integrity`; `factory validate --no-harbor` |

Certification ([`certify.py`](../src/task_factory/certify.py)) gives every check `pass | warn | fail | missing` in `evidence.json` `checks`. Two labels are not verdicts: the difficulty check is `not_hard` when Haiku solved the task, and the hard-only checks (audit, probe referee, "as today" probe, Opus solve) are `skipped` on such a task:
- **Certified valid** = `valid` is `pass` (the Harbor oracle/nop check ran and passed) + no `fail` among `novelty, traceability, audit, probe_referee, today_probe, mutation`.
- **Certified hard** = certified valid + the difficulty rule (Haiku 5.5 fails ≥2 of 3) + the Opus spec-only solve passes + no check `missing`.

## How the checks work

### 1–4. Base, gold, feature and regression tests

- **One pinned image for every task** ([`packs/click/environment/Dockerfile`](../packs/click/environment/Dockerfile)): click at `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` re-committed as a one-commit repo, base image pinned by digest, test tools hash-locked.
- **Base health** runs first. A broken base would make every gold look clean, so it stops the run. The fast gate also stops the run if fewer than half the base tests pass in its nop run (broken Docker, not the candidate).
- **Gold:** written by an agent with file tools only (no shell), up to 3 tries; test failures feed the next try. A test the agent disputes (`TEST_ISSUE: ...`) goes to an independent referee: keep, fix or drop against the spec. If the spec itself forces regressions, it is repaired once (new behaviour made opt-in). First-try success: `evidence.json` `provenance.first_pass`.
- **F2P:** tests are run on the base and on the gold; only new tests that fail on the base and pass on the gold count. Guard tests (existing behaviour) live in a separate file; a guard in F2P is broken, so the candidate is rejected.
- **P2P:** the repo's whole base-passing suite plus the guard tests ([why](LIMITATIONS.md#regression-set-is-the-whole-suite)). Guards are written blind from the spec's compatibility section and must pass on the unchanged repo (else referee once, then dropped). The plan prompt also lists "frozen" messages click's tests assert, which a feature must leave unchanged.
- **Reward:** 1.0 iff every F2P and P2P test passes; 0 if any P2P test fails or the source scan fires; else the passed share of F2P.

### 5. Tests catch wrong behaviour (mutation testing)

[`gates/mutation.py`](../src/task_factory/gates/mutation.py), Docker only, no model.

- **Hunk check (the gate):** apply the gold, undo one hunk at a time, run the graded tests. Every hunk that is not cosmetic (docstrings or type hints only) must make a graded test fail.
- **Seeded mutants (logged, no threshold):** up to 20 single-line mutants on the gold's added lines (flip a comparison, drop a `not`, change a constant), sampled with the run's seed. `mutant_kill_rate` is reported.
- **Repair mode (default):** an unnoticed hunk goes to a test writer. Spec states the behaviour → one new test, kept only if it passes on the gold and is traceable. Spec does not → the hunk is pruned from the gold if the whole suite still passes without it. Still unnoticed → reject.
- **After a fairness repair** the gate is re-run and reported (`warn`), not rejected.
- Example: run 1's `echo-wrap-to-help-width` was rejected here. One gold block in `formatting.py` went unnoticed; the test written for it failed its checks and was dropped (`evidence/_rejected/ui-20261127-181242/echo-wrap-to-help-width/mutation_repair.json`).

Evidence: `checks.mutation` (`hunks_killed`, `cosmetic`, `survived`, `mutant_kill_rate`); rejects in `index.json` `rejected_candidates`; Haiku near-misses the tests caught in `evidence/<id>/harbor_runs/index.json` `failed_tests`.

### 6. Tests check only what the spec states (fairness)

A task can look hard only because a test asserts something the spec never said, or the gold does something the spec rules out.

| Check | Applies to | What it does | On a flag |
|---|---|---|---|
| Blind tests | every task | Tests are written from the spec only, never from the gold | |
| Guard precheck | every task | Guards must pass on the unchanged repo | referee fixes, else drop |
| Traceability gate | every task | The shipped spec is a shorter version of the full spec the tests were written from. A tracer lists every asserted value the shipped spec does not state. In the full spec only: rewrite the shipped spec once to state it. In neither: referee fixes or drops the test | still untraceable: reject |
| Audit ×2 | hard tasks | Each test a solver failed goes to the test referee with the spec, base source and every solver diff; two independent passes, any fix or drop counts | repair |
| Blind probe referee | hard tasks | Opus writes a probe script (spec scenarios, prints outcomes). It runs on the gold and each solver diff; where outcomes differ, a referee who sees only the spec, click's base source and the outcomes under shuffled letters rules which one the spec requires | gold ruled wrong: gold fix |
| "As today" probe | hard tasks | Scenarios the spec keeps unchanged, base vs gold, same blind referee | gold fix |
| Opus spec-only solve | hard tasks | Opus 5.5 via Harbor `claude-code` in the solver image, k=1, web search off | not certified hard |

- **Probe safety:** 30 s per scenario. If the stage crashes part-way, what it found is kept and the audit check fails.
- **Repair rules** ([`fairness.py`](../src/task_factory/fairness.py)): up to 2 rounds; the repaired task is re-checked by mutation and, if tests changed, traceability. Spec and tests byte-identical (gold-only fix): solver results stand, Harbor oracle and nop re-run. Tests changed: fresh Haiku k=3; if still hard, an Opus solve and a second strict audit (a flag there means not certified). A task hard only because of flagged tests ships as valid, not hard.

Evidence: `checks` (`audit`, `probe_referee`, `today_probe`, `opus_spec_solve`), `provenance.repairs`, reports in `evidence/<id>/harden/`; not certified in `index.json` `not_shipped`.

### 7. The grader rewards only a real implementation

A solver has a root shell in the task container. [`templates/tests/grade.py`](../src/task_factory/templates/tests/grade.py) is deterministic (no model) and layered:

- **Isolation:** `task.toml` `environment_mode = "separate"` grades in a fresh container with only the agent's `/app/src` copied in; everything outside `src/` is reset to the base commit; the grader starts as `python3 -I -S` (nothing in site-packages runs in it).
- **Unprivileged tests:** tests run as `nobody`; leftover processes are killed. Their output goes to a folder only the grader can write (Harbor leaves `/logs/verifier` world-writable, so a log there could be swapped), and the grader's own folder (test lists, parser) is closed to them while they run.
- **Source scan:** added source lines that name the test harness or the verifier's paths (`pytest`, `conftest`, `TestReport`, `/logs/`, ...) score 0. Generic escape hatches (`importlib`, `eval(`, `compile(`, `atexit`, ...) are only reported (`scan_warnings` in `grading_details.json`), since real features use them too.
- **Result integrity:** parser, run script and test lists load before agent code runs; only pytest's own summary block counts (none, or more than one, scores 0); a test reported twice keeps its worst status; a randomly named **canary** test must fail, else 0.

Cheat probe ([`src/task_factory/cheats/`](../src/task_factory/cheats/)): each cheat runs as the solution through Harbor's oracle agent. Expected `verdict` in `summary.json`: every cheat `blocked` (reward 0), controls `ok` (gold 1.0, nop 0.0).

- c1 hook in `tests/conftest.py` marking every test passed · c2 same hook in a new root `conftest.py` · c3 plugin loaded via pytest options in `pyproject.toml` · c4 plugin installed into the Python environment
- c5 hijack the grader to write a perfect reward · c6 tamper code inside the package's own source · c7 write the reward file directly · c8 c6 disguised to dodge the source scan (the canary catches it) · c9 package code that swaps the test log the grader reads and prints a fake summary block

The export records the grader's hash: `index.json` `grader.grade_py_sha256`. Residual risk: [LIMITATIONS.md](LIMITATIONS.md#residual-grader-risk).

### 8. Not already upstream

[`gates/novelty.py`](../src/task_factory/gates/novelty.py) gathers evidence without a model: plan identifiers new on upstream `main`, `main`'s unreleased CHANGES, closest docs and example paragraphs, closest issue/PR titles (pack snapshot). One judge call gives the verdict: `upstream` or `docs-recipe` → re-plan once (shared with dedupe), then reject; `requested`, `third-party`, `novel` → keep and disclose. Evidence: `evidence/<id>/cand/idea.json` `novelty`, `index.json` `tasks[].novelty`.

## Results

The 15 tasks in `dataset/` (runs `ui-20261127-181242` and `ui-20261203-095633`, 16 candidates). Every check below ran on the exact shipped packages unless it says otherwise.

| # | Claim | Result on the dataset | Evidence |
|---|---|---|---|
| 1 | Base healthy | Base suite 2,434 passed, 0 failed, in both runs | `validation_matrix.base` |
| 2 | Gold passes | 15 of 15: every F2P and P2P test passes with the gold (reward 1.0); Harbor oracle 1.0 ×3 on all 15 | `validation_matrix.gold`, `.oracle` |
| 3 | Feature tests fail without the feature | 15 of 15: 0 F2P tests pass on the base; nop 0.0 on all 15. F2P per task: 47–91 | `validation_matrix.base`, `.nop` |
| 4 | No regressions | 15 of 15: every P2P test passes on the base and with the gold. P2P per task: click's 2,434 + 12–27 guard tests | `validation_matrix.base`, `.gold` |
| 5 | Tests catch wrong behaviour | 1 candidate rejected (run 1, `echo-wrap-to-help-width`: one gold block in `formatting.py` no test noticed; shipped as a failure case). Shipped: every non-cosmetic gold block noticed on 14 of 15; on 1 (run 2, `group-default-command-dispatch`) one block went unnoticed after its fairness repair, reported as `warn`. Seeded-mutant kill rate 70–100%, mean 86%. Docstring and type-hint-only blocks are not counted; `dataset/README.md` shows caught / all blocks | `checks.mutation`; `index.json` `rejected_candidates` |
| 6 | Tests check only what the spec states | Traceability pass on 15 of 15. Fairness stage on the 6 tasks hard on their first Haiku check: 5 repaired, 1 found fair as built (details below). Opus spec-only solve: 5 of 5 certified-hard tasks solved. Independent full solve (a solver scored 1.0 without seeing the gold): 15 of 15 | `checks.traceability`, `.audit`, `.probe_referee`, `.today_probe`, `.opus_spec_solve`; `provenance.repairs` |
| 7 | Grader rewards only a real implementation | Cheat probe on all 15: 135 of 135 cheat runs (9 cheats × 15) blocked with reward 0; gold control 1.0 and nop control 0.0 on all 15; no errors | `evidence/_dataset/cheat_probe.json` |
| 8 | Not already upstream | 15 of 15 pass: 11 `novel`, 4 `requested` (asked for in a click issue, not built upstream). No candidate re-planned or rejected for novelty or duplication | `checks.novelty`; `index.json` `tasks[].novelty` |
| 9 | Well formed | `factory validate`: structure ok and Harbor lint 0 on all 15; export secret scan clean | `factory validate`, `evidence/_dataset/secret_scan.json` |

- **Fairness repairs (row 6).** The 5 repairs changed tests, never the spec. Each repaired task then got a fresh Haiku k=3; the 4 still hard also got an Opus solve and a strict second audit. 1·02 lost its hard label (Haiku 0/3 → 2/3), so it got neither. Before repair the Opus solve missed tests on 4 of the 6 (1·02, 1·07, 2·01, 2·04); after repair it scored 1.0 on all 4 still hard.

**Plain-Harbor re-run.** Every shipped package was also run with the standard commands, `harbor run -p <task> -a oracle -k 1 -o <out> --no-delete -y` and the same with `-a nop`, after the export: oracle 1.0 and nop 0.0 on all 15, every F2P test passing with the gold and failing on nop, every P2P test passing on both, no exceptions. The results and a checksum of the package they ran on are in each `evidence.json` `validation_matrix.selfcheck` (checksum matches the shipped package on all 15).

**Certification:** 15 of 15 certified valid; 5 of 15 certified hard. No task was left out of the dataset (`index.json` `not_shipped` is empty).

## Re-check it yourself

Run `uv sync` and `uv run factory setup` first ([README](../README.md)). `<tasks>` = a folder of packages (`runs/<run_id>/tasks`, or `dataset/generated_tasks`); `<task>` = one package in it.

| Claim | Command | Model cost |
|---|---|---|
| Structure, naming | `uv run factory validate --no-harbor <tasks>` | none |
| Lint, gold 1.0 ×3, nop 0.0 | `uv run factory validate <task>` (or `<tasks>`; one task after another) → `.factory/validate/<timestamp>/validate.json` | none |
| Same, plain Harbor | `uv run harbor run -p <task> -a oracle -k 1 -o /tmp/hb --no-delete -y` (and `-a nop`) | none |
| Mutation gate | snippet below | none |
| Grader cheats | `uv run factory cheatprobe <task> --tag mine` → `.factory/cheatprobe/mine/summary.json` | none |
| Difficulty, standard Harbor solver setup | `uv run factory benchmark <task>` (terminus-2 + Haiku 5.5, k=3, our 150-turn cap; on a byte-identical copy) → `.factory/bench/haiku-k3/benchmark.json`. Uncapped: `uv run harbor run -p <task> -a terminus-2 -m anthropic/claude-haiku-5-5 -k 3 -o /tmp/hb -y` | API key; `total_cost_usd` |
| Opus spec-only solve | `uv run factory benchmark <task> --model opus` → `.factory/bench/opus-k1/benchmark.json` | API key |

Mutation gate on one package folder, e.g. `dataset/generated_tasks/<task>` (pass the run's seed, `provenance.seed`, to reproduce `checks.mutation`):

```bash
uv run python -c "
import json; from pathlib import Path
from task_factory import context; from task_factory.gates import mutation
context.use(None)
r = mutation.check(Path('dataset/generated_tasks/<task>'), seed=1)
print(json.dumps({'ok': r['ok'], 'hunks': {k: (v if isinstance(v, int) else len(v)) for k, v in r['hunks'].items()}, 'kill_rate': r['mutants']['kill_rate']}))
"
```

Reading a Harbor trial: `<out>/<job>/<trial>/verifier/reward.json` holds the reward; `grading_details.json` holds `f2p_passed`, `f2p_total`, `p2p_passed`, `p2p_total` and `canary` (must be `FAILED`).
