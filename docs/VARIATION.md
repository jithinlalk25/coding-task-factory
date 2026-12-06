# Variation strategy

Goal: tasks that differ in **behaviour, rules and interactions**, not in wording. "Deprecated Choice values" and "per-choice descriptions in help" are two tasks even though both touch `Choice`; the same feature under new names is one task.

Cells and hazard categories live in [`packs/click/pack.toml`](../packs/click/pack.toml). Evidence is in the export layout ([ARCHITECTURE.md](ARCHITECTURE.md#contract-3-export-layout-dataset-and-runsrun_idexport)): `runs/<run_id>/export/` or `dataset/`.

## Levers (applied to every candidate)

| # | Lever | What it does | Code |
|---|---|---|---|
| 1 | **Cell** | Each candidate gets one cell: a cross-module area of 3–4 named files. Cells are shuffled with `--seed` and cycled when `--n` exceeds the cell count | `pipeline/plan.py` `named_cells` |
| 2 | **Min files** | The plan is asked to name ≥3 existing source files that each need a real change; one re-plan with feedback if not, then logged (gate `grounding`). The gold's file count and its ≥0.3 removed-per-added-line ratio are logged targets, not failures (`spread`) | `gates/spread.py` |
| 3 | **Interaction rules** | The plan states ≥4 rules where the feature meets an existing feature on another surface (parsed value, help, usage, completion, error message, test-runner result) | `prompts/plan_composite.md` |
| 4 | **Hazard rotation** | The plan lists ≥4 hazards from ≥3 of 5 categories (below); each candidate is told to prefer 3, rotated across the batch | `pipeline/plan.py` `hazard_focus` |
| 5 | **Siblings in the prompt** | Every plan sees this run's earlier ideas and every idea from earlier runs in `runs/` ("do not repeat this capability or a variant") | `gates/dedupe.py` `prompt_siblings` |
| 6 | **Dedupe gate** | One judge call: same core capability as an earlier idea, under any name? Yes → re-plan once with a ban (shared with novelty), then reject | `gates/dedupe.py` `check` |
| 7 | **Novelty gate** | Already upstream or a docs recipe → re-plan once (shared with dedupe), then reject ([details](VALIDATION.md#8-not-already-upstream)) | `gates/novelty.py` |
| 8 | **Building block** | The plan names the one main mechanism the feature is built around, from the pack's list (below); a block an earlier idea already uses → one re-plan towards an unused block (gate `building_block`) | `pipeline/plan.py` `block_rule`, `block_check` |
| 9 | **One main object, realistic ideas** | The plan builds the feature around one main public class, decorator or function that no other feature in the batch is built around. It must be a new feature or an opt-in change (never a bug fix) and none of the ideas the maintainers turned down (`pack.toml` `declined_ideas`) | `prompts/plan_composite.md` |

- "Earlier runs" = run folders under `runs/` on this machine. A fresh checkout has none, so its first run is checked only against itself.
- Frozen surfaces (exact messages click's tests assert) must stay unchanged, so new behaviour is added, not made by rewording output.
- Building blocks (click pack): `context_setting` (only in `context_config_inheritance`) · `parameter_option` · `param_type` · `command_group` · `runner_result` · `terminal_io` · `help_rendering` · `completion`. Each idea records its block in `idea.json` `building_block` and the gate result in `block_gate`.
- Hazard categories: **(a)** another entry point or input form (decorator vs constructor, env var or `default_map` vs command line) · **(b)** rendered vs stored value (help, usage, completion vs parsed value) · **(c)** ordering and precedence · **(d)** spreading into child scopes (subcommands, chain mode, inherited context) · **(e)** introspection (`ParameterSource`, `Context`, `Result`).

## The 7 cells (click pack)

| Cell | Files it spans (`src/click/`) |
|---|---|
| `value_help_completion` | core, formatting, shell_completion, types |
| `types_errors_help` | types, exceptions, core, formatting |
| `commands_decorators_help` | decorators, core, formatting, shell_completion |
| `runner_prompts` | testing, termui, core |
| `parser_usage_errors` | parser, core, exceptions |
| `context_config_inheritance` | core, decorators, testing, globals |
| `output_styling_streams` | termui, utils, testing, formatting |

## Where the evidence lands

| Question | Source |
|---|---|
| Tasks per cell, certified hard | `variation.json` `cells[].tasks` (cells with ≥1 shipped task), `tasks[].certified_hard` |
| Per task: cell, title, files changed, F2P | `variation.json` `tasks[]` (`cell`, `title`, `files_touched`, `planned_files`, `f2p`) |
| Which golds change which file | `variation.json` `files` (path → tasks) |
| Dedupe verdicts and re-plans | `evidence/<id>/cand/idea.json` `dedupe`, `replanned`; `index.json` `funnel.per_run.<run>.replanned`, `rejected_candidates` |
| Building block per task, and the re-plans it caused | `variation.json` `building_blocks`, `tasks[].building_block`; `evidence/<id>/cand/idea.json` `block_gate` |
| Novelty verdicts | `evidence/<id>/cand/idea.json` `novelty`; `index.json` `tasks[].novelty` |

The UI's Variation page reads the same `variation.json`.

## Results

The 15 tasks in `dataset/` (source: `dataset/variation.json`, `evidence/_dataset/dedupe_report.json`).

**Cells and building blocks.** All 7 cells and all 8 building blocks are used. Both runs used `--seed 1`, so both walked the cells in the same order; run 2's ideas were checked against run 1's (siblings in the prompt and the dedupe judge).

| Cell | Tasks (run · #) [building block] | Certified hard |
|---|---|---|
| `types_errors_help` | 1·01 named `Tuple` fields [param_type], 1·08 per-choice help rows [help_rendering], 2·01 numbered choice menus [terminal_io], 2·08 `ParamType` input hints [help_rendering] | 1 (2·01) |
| `parser_usage_errors` | 1·02 deprecated option spellings, 2·02 attached-only option values [both parameter_option] | 0 |
| `value_help_completion` | 1·03 completing the effective default [completion], 2·03 `Path` suffix restrictions [param_type] | 1 (1·03) |
| `commands_decorators_help` | 1·04 command aliases, 2·04 default subcommand [both command_group] | 2 |
| `context_config_inheritance` | 1·05 context-scoped environment, 2·05 inherited `default_map` [both context_setting] | 0 |
| `runner_prompts` | 1·07 `Result` prompt records, 2·07 prompts answered by name [both runner_result] | 1 (1·07) |
| `output_styling_streams` | 2·06 `click.indent()` blocks [terminal_io] | 0 |

**Pairs that share a building block.** Seven blocks are used twice; in five of those pairs both tasks are also in the same cell. The dedupe judge compared each run 2 idea with all 8 run 1 ideas and found no duplicate. The behaviour differs in each pair (the seventh, `terminal_io`, pairs numbered choice menus with indented echo output):

| Pair | Run 1 | Run 2 |
|---|---|---|
| Commands | extra names for a command (`Command(aliases=...)`) | a fallback subcommand when none is given (`Group(default_command=...)`) |
| Runner | `Result` records which prompts were shown | tests answer prompts by name and get the unused answers reported |
| Help | per-choice description rows | one free-form input hint that any `ParamType` can supply |
| Context | an `environ` mapping scoped to a context, read for envvars | `default_map` entries inherited from ancestor contexts |
| Options | old spellings that still parse and warn | values accepted only when attached to the option token |
| Types (different cells) | named fields for `Tuple` | allowed file suffixes for `Path` |

**Files the golds change.** `core.py` in 14 of 15 golds (click routes nearly every feature through it); then `types.py` 6, `formatting.py`, `termui.py` and `testing.py` 5 each, `__init__.py`, `exceptions.py` and `shell_completion.py` 4 each, `parser.py` 2, `decorators.py`, `globals.py`, `utils.py` and `_termui_impl.py` 1 each. Files per gold: 2 (2 tasks), 3 (6), 4 (5), 5 (1), 6 (1). The two 2-file golds (1·02, 2·04) touch only 2 of the 3 files their plans named: the 3-file target is asked of the plan and checked there (`grounding` passed), not enforced on the gold (a `spread` warning).

**Duplicates caught.** None in the dataset runs: no candidate was re-planned or rejected by the novelty, dedupe or building-block gates. Every plan's first block passed the block gate. In run 2, 2·01 took the one block no valid run 1 task used (`terminal_io`); after that every block its cell allows was used, so repeats were allowed (see the limits below). Within run 1 (the first run on a fresh `runs/`) the dedupe judge had no earlier run to compare with; only the sibling list in the plan prompt kept those ideas apart ([limit](#limits-of-the-variation)).

## Limits of the variation

- **Blocks are a steer, not a hard rule.** A plan that repeats a used block after its re-plan is kept (the gate warns), and once every block a cell allows is used, repeats are allowed. Earlier runs' tasks count only when they were valid.
- **`core.py` is in almost every gold.** Click routes nearly every feature through it, so file sets overlap more than behaviours do.
- **Golds add more than they rewrite.** The spread check's rewrite target (≥0.3 removed per added line) is met by no dataset gold (highest 0.19); it is a logged target, not a failure.
- **Cells are hand-written** per repo pack; a new repo needs its own.
- **One repo.** All variation is inside click.
