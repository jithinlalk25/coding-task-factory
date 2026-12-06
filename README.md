# Coding Task Factory

Turns one Python + pytest repository into validated **Harbor feature-development task packages**: a spec, a reference solution, hidden tests that fail before and pass after, and a pinned base commit.

**A factory that checks its own work.** Every task ships with the evidence that it is valid, that its grader cannot be cheated, and that its tests check only what the spec says. How hard each task is for a small model is measured and reported, not assumed.

**Result: 15 click tasks from 2 runs of the same command, 15/15 certified valid (oracle 1.0, nop 0.0), 5 certified hard, 135/135 grader cheat runs blocked, no manual step** ([Results](#results)).

- One CLI (`factory`) and a local web UI. One credential: `ANTHROPIC_API_KEY`.
- Every task goes through a chain of gates (validity, novelty, duplicates, traceability, mutation) before it ships; tasks the solver finds hard also get the fairness checks.
- Every run prints its expected cost and time first and can be capped (`--max-usd`).
- Built for the Innodata AI Hackathon India, Track 1, on [`pallets/click`](https://github.com/pallets/click) 8.5.1.

**Contents:** [Judges: start here](#judges-start-here) · [Quickstart](#quickstart) · [How it works](#how-it-works) · [Results](#results) · [Judging criteria](#judging-criteria) · [Models](#models) · [Repo layout](#repo-layout) · [Reproducibility](#reproducibility) · [Assumptions](#assumptions) · [Limitations](#limitations) · [Credits](#credits)

**Deeper docs:** [VALIDATION](docs/VALIDATION.md) (how each validity claim is proven) · [VARIATION](docs/VARIATION.md) · [LIMITATIONS](docs/LIMITATIONS.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) (contracts, module map)

| Term | Meaning |
|---|---|
| Spec | `instruction.md`, the only file the solver reads |
| Gold | The reference solution (`solution/patch.diff`) |
| F2P / P2P | Feature tests: fail on the base commit, pass with the gold / regression tests: pass on both |
| Oracle / nop | Harbor runs that apply the gold (must score 1.0) / change nothing (must score 0.0) |
| Cell | A cross-module area of the repo that a feature must span |
| Building block | The one main mechanism a feature is built around (a new option, a new type, a new runner capability, ...) |
| Hard | Haiku 5.5 fails at least 2 of 3 attempts |
| Certified valid / hard | Valid and no validity or fairness check failed / plus hard, and Opus 5.5 solved it from the spec alone |

---

## Judges: start here

| Step | Command | Cost and time | Success looks like |
|---|---|---|---|
| 1. Set up | Clone, `cp .env.example .env` and set `ANTHROPIC_API_KEY` in it ([Quickstart](#quickstart)), then `uv sync && uv run factory setup && uv run factory doctor` | $0; a few minutes the first time (Docker images) | `doctor` prints `READY` (without a key only the `keys` check fails; steps 2–4 still work) |
| 2. Check the shipped tasks | `uv run factory validate dataset/generated_tasks` | $0, no API key needed; about 1 min per task | every task `VALID`: Harbor lint passes, oracle 1.0 three times, nop 0.0 |
| 3. Read the evidence | `dataset/README.md` (funnel and quality ledger), `dataset/evidence/<task>/evidence.json` | $0 | each task's checks, failure cases in `dataset/evidence/_rejected/` |
| 4. See the engine and the runs that made the tasks | `uv run factory ui`, then "How it works"; then Runs → either run (both marked "shipped") → Replay run | $0 | every step in order: what it does, who does it (model, Docker or plain code), what happens on a failure (arrow keys step through); the run's own event log (`dataset/run_logs/`) plays back, candidate by candidate, with no manual step |
| 5. Make one new task | `uv run factory run --max-usd 20` | about $3–6.50 and 15–45 min; up to about $15 and 90 min if the task turns hard; no new work starts past $20 | a package in `runs/<run_id>/tasks/`, or a rejected candidate with its reason |

The standard Harbor checks work on any shipped task too: `uv run harbor run -p dataset/generated_tasks/<task> -a oracle -k 1 -o <out> --no-delete -y` (reward 1.0) and the same with `-a nop` (reward 0.0).

---

## Quickstart

**You need:** Docker (running), [uv](https://docs.astral.sh/uv/), git, network access, and an Anthropic API key. No Node and no Claude CLI.

```bash
git clone https://github.com/jithinlalk25/coding-task-factory.git && cd coding-task-factory
cp .env.example .env          # then set ANTHROPIC_API_KEY=... in .env
uv sync                       # Python 3.12 + pinned deps (Harbor 0.25.x)
uv run factory setup          # clone click at the base commit, build the images, run the base suite
uv run factory doctor         # every check "pass" = ready; the API key is checked live
uv run factory run            # one task end to end; prints its cost and time estimate first
```

| Then | Command | API cost |
|---|---|---|
| Scorecard of a run | `uv run factory report <run_id>` | none |
| Re-check the shipped packages (lint, oracle ×3 = 1.0, nop = 0.0) | `uv run factory validate runs/<run_id>/export/generated_tasks` | none |
| Web UI (runs live, tasks, evidence) | `uv run factory ui` | none |
| More candidates in one run, with a spending limit | `uv run factory run --n 8 --seed 7 --max-usd 80` | yes |
| Cheap wiring test of the whole pipeline (Haiku generates; not for real tasks) | `uv run factory run --gen-model haiku` | under $1, about 20 min |
| Haiku benchmark on the shipped tasks (terminus-2, k=3) | `uv run factory benchmark runs/<run_id>/export/generated_tasks` | yes |
| Grader cheat probe (9 cheats + gold and nop controls) | `uv run factory cheatprobe runs/<run_id>/export/generated_tasks/* --workers 1` | none |
| Build a dataset folder from finished runs (refused if the secret scan finds a key; optional `--cheatprobe DIR`, `--selfcheck DIR`) | `uv run factory export runs/<id> [runs/<id> ...] --out my-dataset` | none |

**Without Python or uv (only Docker and git):** [`scripts/factory-docker`](scripts/factory-docker) runs the same CLI inside the factory image ([`Dockerfile`](Dockerfile)), using the host's Docker. It takes the same arguments:

```bash
scripts/factory-docker setup
scripts/factory-docker doctor
scripts/factory-docker run
scripts/factory-docker ui     # then open http://127.0.0.1:8321/
```

It rebuilds the image from the checkout first (cached, a few seconds) and mounts the repo at the same path inside the container, so the factory's own test and Harbor containers work. `doctor`'s `mounts` check fails if that mount is wrong. On Linux it runs as your user, so `runs/` and `.factory/` stay yours.

A run started from the UI in Docker mode lives inside the UI's container. Stopping the UI (Ctrl+C) ends that run at once, without its clean-up, and its test and Harbor containers keep running on the host (`docker ps` lists them). Press **Stop run** on the run's page before stopping the UI, or start the run with `scripts/factory-docker run` in another terminal.

- **Time and cost:** `factory run` prints its estimate before it starts (step 5 above); a rejected candidate still costs its generation; `--max-usd` stops a run before it starts new work past the limit. Real figures: [Results](#results).
- **Platform:** developed and run on macOS (arm64) with Docker Desktop, natively and through `scripts/factory-docker`. Both images also build for linux/amd64, where click's base suite passes (2434, under emulation). No run on a Linux host yet. Windows needs WSL2.
- **Where output goes:** `runs/<run_id>/` (event log, every model call with tokens and cost, gate reports, packages in `tasks/`, certification, and an export in the dataset layout under `export/`).
- **Resume:** the same `--run-id` replays finished model calls from the cache (not paid again); Harbor and solver checks that had not finished run again.
- **Flags:** `uv run factory <command> --help`.

---

## How it works

```mermaid
flowchart TD
    A["Base health: the repo's own suite passes in the task image"] --> B["Plan a cross-module feature in a cell"]
    B --> C{"Novelty and dedupe gates"}
    C -->|already exists| B
    C -->|new| D["Spec, then hidden tests written blind from the spec"]
    D --> E["Gold: an agent edits the repo until the tests pass"]
    E --> F{"Gold, nop and regression gates in Docker"}
    F -->|fail| E
    F -->|pass| G{"Traceability: every asserted value is in the spec"}
    G --> H["Package as a Harbor task"]
    H --> I{"Mutation: every gold hunk is noticed by a test"}
    I --> J{"Harbor: lint, oracle 1.0 x3, nop 0.0"}
    J --> K["Haiku 5.5 on terminus-2, k=3"]
    K -->|hard| L["Opus spec-only solve and fairness stage"]
    K -->|not hard| M["Certify from the evidence on disk"]
    L --> M
```

| Stage | What it does | On failure |
|---|---|---|
| `base_health` | The repo's suite must pass in the task image (≥2,400 passed; normal: 2,434) | the run stops |
| `plan` | One Opus call designs a feature for a cell: the obvious implementation path, the hidden traps it gets wrong, and the stated rules that close them; a building block an earlier task used triggers one re-plan while the cell still has an unused block. It is asked to name ≥3 existing source files that each need a change | one re-plan, then logged and the run goes on |
| `novelty` | New identifiers searched on upstream `main`, its unreleased changes, docs and ~3,750 issue and PR titles; a judge gives a verdict | re-plan once (shared with dedupe), then reject |
| `dedupe` | Same core capability as an idea from an earlier run, even under another name? | re-plan once (shared with novelty), then reject |
| `spec`, `tests` | The spec states every tested value; hidden tests are written from the spec only (feature tests + guard tests for existing behaviour) | |
| `guards` | Guard tests must pass on the unchanged repo | referee fixes or drops them |
| `gold` | An agent edits a git worktree (file tools, no shell), up to 3 tries; then the full suite runs in Docker without and with the gold: F2P ≥5, no regression | reject |
| `trace` | Every value a test asserts must be stated in the shipped spec | repair once, else reject |
| `package` | Pinned Dockerfile, grader, parser, F2P/P2P lists; structure and secret checks | reject |
| `mutation` | Undo each gold hunk: a test must fail. 20 seeded one-line bugs (kill rate logged) | add a spec-backed test or prune dead code, else reject |
| `harbor` | `harbor lint`, oracle ×3 = 1.0, nop = 0.0 | not valid |
| `solver` | Haiku 5.5 on Harbor `terminus-2`, k=3 | label only |
| `fairness` | Hard tasks only: Opus must solve from the spec; failed tests are audited twice; a blind probe referee and an "as today" probe check the gold | repair and re-measure (if tests changed and it is still hard: Opus solve and a second audit); flagged again = not certified |
| `certify` | A pass / warn / fail block per check, read from files on disk | |

- **The grader** (`tests/grade.py` in each package) is deterministic and uses no model. Reward = 0 if any P2P test fails, else the share of F2P tests that pass. It grades in a fresh container that receives only the agent's `src/`, scans the diff for test-harness tampering, runs tests as `nobody`, and plants a canary test that must fail. Details: [VALIDATION](docs/VALIDATION.md).
- **Repo-agnostic for Python + pytest.** Everything about click sits in one repo pack ([`packs/click/`](packs/click/)): URL, base commit, image, cells, prompt wording, novelty sources. Language-specific parts sit behind one interface ([`lang/base.py`](src/task_factory/lang/base.py)). Only click has been run, and it is not language-agnostic.

---

## Results

`dataset/` holds **15 tasks, all certified valid, 5 certified hard**, from two runs of the same command on the same engine: `factory run --n 8 --seed 1 --k 3 --workers 2` (started from the UI; no spending limit). Every task, every rejected candidate and both runs' event logs are in the repo. Sources: `dataset/index.json`, `dataset/README.md`, `dataset/evidence/_dataset/`.

**Funnel and repeatability**

| | Run 1 (`ui-20261127-181242`, 27 Nov) | Run 2 (`ui-20261203-095633`, 3 Dec) | Dataset |
|---|---|---|---|
| Candidates built | 8 | 8 | 16 |
| Rejected by a gate | 1 (mutation: one gold block no test noticed) | 0 | 1, shipped as a failure case |
| Valid = certified valid | 7 | 8 | **15** |
| Hard on the first Haiku check | 4 | 2 | 6 |
| Certified hard | 3 | 2 | **5** |
| Gold right on the first try | 3 of 7 | 7 of 8 | 10 of 15 |
| Billed cost (generation + solver) | $63.81 ($57.26 + $6.54) | $51.02 ($46.60 + $4.43) | $114.83 |
| Generation cost per valid task | $8.18 | $5.82 | $6.92 |
| Wall time (2 workers) | 115 min | 118 min | |
| Manual steps | none | none | |

Both runs started once and finished without a resume, a stop or an error. No pipeline code changed between them (only the UI and the export).

**Quality on the 15 shipped tasks**

| Check | Result |
|---|---|
| `factory validate` (lint, oracle 1.0 ×3, nop 0.0) | 15 of 15 valid |
| The standard Harbor commands (`harbor run -a oracle` / `-a nop`) | 1.0 / 0.0 on all 15; results and package checksums in each `evidence.json` |
| Grader cheat probe (9 cheats + gold and nop controls) | 135 of 135 cheat runs blocked (reward 0); gold 1.0 and nop 0.0 on all 15 |
| Mutation gate | every gold block noticed by a test on 14; 1 unnoticed block after a fairness repair (reported as `warn`); seeded-mutant kill rate 70–100%, mean 86%. Docstring and type-hint-only blocks are not counted; `dataset/README.md` shows caught / all blocks |
| Traceability, novelty | pass on all 15 (11 novel, 4 "requested" in a click issue but not built upstream) |
| Fairness stage (the 6 tasks hard on the first check) | 5 repaired (tests that asserted more than the spec said were fixed); 1 found fair as built; 1 lost its hard label after the repair (Haiku 2 of 3) |
| Tests accept a solution other than the reference | 15 of 15 (a solver scored 1.0 without seeing it) |
| Haiku 5.5 on the shipped tasks (terminus-2, k=3) | 30 of 45 attempts solved (67%, 95% CI 52–79%) |
| Opus 5.5 spec-only solve (hard tasks) | 5 of 5 solved |
| Secret scan of the export | clean |

**Per task** (cost = billed generation + solver for that candidate; Haiku = attempts solved of 3)

| Run · # | Task | Cell | Building block | Haiku | Label | Cost |
|---|---|---|---|---|---|---|
| 1 · 01 | Named fields for `click.Tuple` | types_errors_help | param_type | 3/3 | valid | $3.98 |
| 1 · 02 | Deprecated option spellings | parser_usage_errors | parameter_option | 2/3 | valid | $11.19 |
| 1 · 03 | Complete a parameter's effective default | value_help_completion | completion | 0/3 | **hard** | $11.62 |
| 1 · 04 | Command aliases in group dispatch | commands_decorators_help | command_group | 0/3 | **hard** | $9.82 |
| 1 · 05 | Context-scoped environment mapping | context_config_inheritance | context_setting | 3/3 | valid | $5.98 |
| 1 · 07 | `CliRunner` result records the prompts shown | runner_prompts | runner_result | 1/3 | **hard** | $13.71 |
| 1 · 08 | Per-choice detail rows in help | types_errors_help | help_rendering | 3/3 | valid | $4.61 |
| 2 · 01 | Numbered choice menus in prompts | types_errors_help | terminal_io | 1/3 | **hard** | $11.95 |
| 2 · 02 | Options that take only attached values | parser_usage_errors | parameter_option | 2/3 | valid | $4.09 |
| 2 · 03 | Allowed suffixes for `click.Path` | value_help_completion | param_type | 3/3 | valid | $4.14 |
| 2 · 04 | Default subcommand for a group | commands_decorators_help | command_group | 0/3 | **hard** | $14.50 |
| 2 · 05 | `default_map` inherited from ancestors | context_config_inheritance | context_setting | 3/3 | valid | $3.76 |
| 2 · 06 | `click.indent()` blocks for echo output | output_styling_streams | terminal_io | 3/3 | valid | $4.66 |
| 2 · 07 | `CliRunner` answers prompts by name | runner_prompts | runner_result | 3/3 | valid | $3.11 |
| 2 · 08 | Input hints from any `ParamType` | types_errors_help | help_rendering | 3/3 | valid | $4.82 |

- The 9 tasks that never turned hard cost $3.11–5.98; the 6 that went through the fairness stage (incl. 1·02, which lost its hard label) cost $9.82–14.50. Build time per task (plan to package; the fairness stage comes on top): 13–23 min and 14–35 min.
- Cost = everything billed to the key (generation with Opus 5.5, plus the Haiku and Opus solver attempts). The rejected candidate cost $2.88 of generation; it is in run 1's total.
- Cheat probe, oracle/nop runs and `factory validate` cost nothing (no model).

---

## Judging criteria

| Criterion | What we built | Where to check |
|---|---|---|
| **Working Implementation** (25) | 1. One CLI end to end (`setup → doctor → run → validate → report → export`), one credential, a $0 re-check of the shipped tasks. 2. Two runs of the same command gave 7 of 8 and 8 of 8 valid tasks, with no manual step. 3. Cost and time printed before a run, a spending limit (`--max-usd`), pinned environment | [Judges: start here](#judges-start-here), [Reproducibility](#reproducibility), [ARCHITECTURE](docs/ARCHITECTURE.md) |
| **Accuracy & Validation** (25) | 1. 15 of 15 valid: oracle 1.0 ×3, nop 0.0, F2P fail on the base and pass with the gold, P2P pass on both. 2. 135 of 135 grader cheat runs blocked. 3. Mutation gate: every non-cosmetic gold block caught on 14 of 15, seeded-mutant kill rate mean 86%; the rejected candidate ships as a failure case | [VALIDATION](docs/VALIDATION.md); the quality ledger in `dataset/README.md`; `evidence/<id>/evidence.json`, `evidence/_rejected/` |
| **Meaningful Variation** (20) | 1. The 15 tasks cover all 7 cross-module cells and all 8 building blocks. 2. Novelty gate against upstream and dedupe gate against every earlier idea: 0 duplicates. 3. Realistic and clearly specified: 4 asked for in click issues; traceability 15 of 15; 15 of 15 solved by a solver that never saw the gold | [VARIATION](docs/VARIATION.md); `variation.json` |
| **Originality & Engineering** (15) | 1. A factory that checks its own work: tests written blind from the spec, a grader hardened against 9 cheats, a mutation gate that repairs instead of discarding. 2. On hard tasks an audit, a blind referee and an Opus spec-only solve (5 of 5) catch unfair tests. 3. Difficulty is measured, not chased; cost logged per call, task and run | [VALIDATION](docs/VALIDATION.md), [LIMITATIONS](docs/LIMITATIONS.md) |
| **Practical Impact & Clarity** (15) | 1. Every Harbor trial is kept with its reward, failed tests, agent diff and trajectory. 2. A web UI explains every engine step ("How it works") and replays both dataset runs from their shipped event logs | `factory ui`; `dataset/run_logs/`; `evidence/<id>/harbor_runs/` |

---

## Models

Claude models only, all on `ANTHROPIC_API_KEY`.

| Job | Model | Through |
|---|---|---|
| Planning, spec, tests, gold agent, repairs, and every judge inside the pipeline | Claude Opus 5.5 (`claude-opus-5-5`), effort set per stage | Anthropic Python SDK ([`llm.py`](src/task_factory/llm.py)); the gold agent is our own file-tool loop ([`api_agent.py`](src/task_factory/api_agent.py)): paths jailed to the worktree, no shell |
| Solver to beat | Claude Haiku 5.5 (`claude-haiku-5-5`) | Harbor `terminus-2`, k=3 (one logged deviation: a 150-turn cap) |
| Spec-only solve on hard tasks | Claude Opus 5.5 | Harbor `claude-code`, k=1, inside a solver image the factory builds |

- **Cost** is what the key is billed: generation calls are priced from their token usage ([`llm.py`](src/task_factory/llm.py) `PRICES`); solver trials use the cost Harbor reports. Every call is in `runs/<run_id>/calls.jsonl`.
- `--gen-model haiku` swaps Opus for Haiku in every generation call: a wiring test, not for real tasks.

### Tools

| Tool | Used for | When |
|---|---|---|
| Claude Code (Opus 5.5) | Coding assistant while we built this repo | Development only. The pipeline does not use it, except Harbor's `claude-code` agent for the Opus spec-only solve (above) |
| Anthropic Python SDK | Every generation and judge call | Run time |
| Harbor 0.25 | Task format; oracle, nop and solver runs | Run time |
| Docker, with Compose and buildx | Task images, solver and verifier containers, the factory image | Run time |
| git | Clones click at the base commit; one worktree per candidate | Run time |
| uv | Python 3.12 and the locked dependencies | Setup |
| pytest, ruff | Unit tests, lint | Development |
| Node, npm, Vite | Build the UI into `src/task_factory/server/static/` | Development only; the built UI is in the repo, so running it needs no Node |

---

## Repo layout

| Path | What |
|---|---|
| [`src/task_factory/`](src/task_factory/) | The package and the `factory` CLI ([`cli.py`](src/task_factory/cli.py)) |
| [`src/task_factory/pipeline/`](src/task_factory/pipeline/), [`gates/`](src/task_factory/gates/) | Plan, build, run orchestration, packaging; structure, novelty, dedupe, mutation, spread gates |
| [`fairness.py`](src/task_factory/fairness.py), [`difficulty.py`](src/task_factory/difficulty.py), [`certify.py`](src/task_factory/certify.py) | Fairness stage, Harbor checks and the difficulty rule, certification |
| [`src/task_factory/prompts/`](src/task_factory/prompts/), [`templates/`](src/task_factory/templates/) | Prompt files; the grader, parser and Dockerfile templates of every package |
| [`src/task_factory/cheats/`](src/task_factory/cheats/) | The 9 grader cheat scripts |
| [`src/task_factory/server/`](src/task_factory/server/), [`ui/`](ui/) | Local web server with the built UI; UI source (React + Vite + TypeScript) |
| [`packs/click/`](packs/click/) | The repo pack: `pack.toml`, `environment/`, `novelty/` (issue and PR title snapshot) |
| [`tests/`](tests/) | Unit tests (no model, no Docker) |
| [`Dockerfile`](Dockerfile), [`scripts/factory-docker`](scripts/factory-docker) | The factory image and its launcher (run the CLI with only Docker installed) |
| [`dataset/`](dataset/) | The shipped dataset: 15 task packages, their evidence, rollouts and the two source runs' event logs (built by `factory export`) |
| `.factory/`, `runs/` | Local state and run folders (gitignored) |

---

## Reproducibility

| What | Pinned or controlled by |
|---|---|
| Target repo | `pallets/click` at `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (8.5.1), in every `task.toml` |
| Task environment | Base image by digest, `requirements.lock` with hashes, click installed offline |
| Harbor, Python, libraries | `harbor==0.25.*`, Python 3.12, everything locked in `uv.lock` |
| Factory image | Every base image by digest (multi-arch: amd64 + arm64); Docker CLI, Compose, buildx and uv at fixed versions; Python deps from `uv.lock` |
| Models | Opus 5.5 and Haiku 5.5 by id; the generation model and SDK version are logged in `pipeline_run.json` |
| Cell order, mutation sample | `--seed` |
| Novelty inputs | The pack's snapshot of issue and PR titles (`factory setup --refresh-issues` updates it) |
| Model calls | Cached in `.factory/cache/llm/`; the same run id replays them |

Not deterministic: model output (a new run id gives new tasks; the gates decide what ships), Haiku's k=3 results near the 2-of-3 line, the upstream `main` the novelty gate reads, and unpinned apt packages in the image.

---

## Assumptions

| Area | We assume |
|---|---|
| Host | Docker is running, with room for a 2-CPU, 4 GB task container (the `task.toml` limits). Platforms tried: [LIMITATIONS](docs/LIMITATIONS.md#scope) |
| Network | `factory setup` needs GitHub (click, and its upstream `main` for the novelty gate), Docker Hub and PyPI; a run also needs the Anthropic API. The shipped tests do not need the network, and `factory validate` needs no API key |
| API key | One `ANTHROPIC_API_KEY` with access to Opus 5.5 and Haiku 5.5. Every cost is billed to it |
| Target repo | Python + pytest, with a suite that runs offline in a container and passes on the base commit. One repo pack per repo; only click has been run |
| Tasks | Feature development only: no bug fixes, only click's public API, one main object per feature, and no idea the maintainers turned down |
| Solver | The solver sees only `instruction.md` and the repo at the base commit; the tests stay hidden until grading, in a separate verifier container |
| Grading | The Track 1 grading formula: any regression failure scores 0.0; otherwise the share of feature tests that pass |
| Difficulty | "Hard" (terms at the top) lets one small-model setup stand in for "a capable solver"; the label is a sample, not a property of the task ([LIMITATIONS](docs/LIMITATIONS.md#noisy-difficulty-labels)) |
| Fairness | A hard task is fair if Opus 5.5 solves it from the spec alone and the audits and blind referees find no test or gold behaviour the spec does not require. These are model judgements, not proofs ([LIMITATIONS](docs/LIMITATIONS.md#fairness-checks-limits)) |

---

## Limitations

Full list: [LIMITATIONS](docs/LIMITATIONS.md).

- Only click has been run; other Python + pytest repos need a new repo pack and are untested.
- Hard labels from k=3 are noisy near the 2-of-3 line; every label is shown with its mean reward.
- Our solver runs cap `terminus-2` at 150 turns; the plain `harbor run` command does not ([why](docs/LIMITATIONS.md#turn-cap-deviation)).
- A solver that patches pytest per test in a disguised way could still evade the grader's scan; it would show in the saved `agent.diff`.
- Fairness checks (audit, probes, Opus solve) run on hard tasks only.
- Difficulty is measured, not targeted: Haiku 5.5 solves most tasks (5 of 15 certified hard in the dataset).
- The API can refuse a request (once in development, never in the two dataset runs); that candidate is recorded as an error, not retried.

---

## Credits

| Reused | How | Licence |
|---|---|---|
| [pallets/click](https://github.com/pallets/click) | The target repository, copied into each task image at the base commit; its public issue and PR titles are snapshotted for the novelty gate | BSD-3-Clause |
| [Harbor](https://docs.harborframework.com/) 0.25 | Task format and runner; its `oracle`, `nop`, `terminus-2` and `claude-code` agents | Apache-2.0 |
| SWE-bench conventions | `fail_to_pass.json` / `pass_to_pass.json` and the parser's output format | |
| Libraries | `anthropic`, `fastapi`, `uvicorn`, `pytest`; React, React Router, Vite, TypeScript, marked, DOMPurify | their own |

`tests/parser.py` is reused unchanged from an existing example grader, and `grade.py`, `run_script.sh` and `test.sh` started from that example; the grader's hardening is ours. Everything else (pipeline, gates, fairness stage, cheat probe, exporter, UI) was written for this project.

**Licence of this repository:** Apache-2.0 ([LICENSE](LICENSE)), the same licence as Harbor and the Anthropic SDK.

**Licence of the tasks:** each package contains code from pallets/click (BSD-3-Clause, recorded in `task.toml`). The generated features, tests and reference solutions are new code written against click's API.
