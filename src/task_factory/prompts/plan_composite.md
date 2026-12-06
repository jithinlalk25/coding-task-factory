You are designing ONE new feature for the Python library {{lib}}, pinned at version {{version}} (the full source of the relevant modules is below). The feature becomes a benchmark task: a coding agent receives only a short written spec plus the {{lib}} repository, must implement the feature, and is graded by hidden pytest tests. Strong models already implement single-module features reliably, even large ones with many precise rules. Their failures come from features that cut across modules: one rule handled in one place but not in the other places where the same value or state shows up.

Area to build on: {{cell}}
{{cell_desc}}
Modules in scope: {{files}}

Features already chosen in this batch (yours must differ in behaviour, not just in naming):
{{siblings}}

Requirements:
1. Cross-module feature. The feature must be observable through at least {{min_files}} different modules from the list above, and each of those modules must genuinely need a change: a new or changed public class/method/function that lives in that module, or a change to logic that only that module contains. It must not be possible to implement it correctly by editing only one file. Name these changes per file in `per_file`.
2. Consistency is the difficulty. The same new state or value must show up consistently on every surface ({{surfaces_example}}). State at least 4 interaction rules where the new feature meets an existing feature on a different surface, each with a precise outcome.
3. Hazards. List at least 4 `hazards`: secondary surfaces where the same rule must also hold and that a quick implementation would miss, from at least 3 of these categories: {{hazard_categories_text}}. Each names a real {{src}} file and one observable behaviour. Prefer these categories this time: {{hazard_focus}}. Roughly 150 to 400 changed lines under {{src}}/.
4. Precise and fair. Every behaviour can be stated as an observable rule. Exact strings (messages, help lines) are allowed only if the spec will give them verbatim. 10 to 18 rules in total. Difficulty must come from getting the cross-module combination right, not from the number of corner cases or from guessing wording.
5. Regression-prone. List existing behaviours that an obvious implementation would break (they become guard tests that must keep passing). Each must be real {{lib}} {{version}} behaviour you can see in the source below.
6. Novel: not in {{lib}} {{version}} and, to your knowledge, not in {{lib}}'s current main or an open/merged PR. Grounded: fits {{lib}}'s design and naming.
7. Testable through the public API with deterministic results ({{deterministic_hint}}).
{{block_rule}}
9. A new feature or an opt-in change to existing behaviour, never a bug fix: do not plan a task whose point is to make {{lib}} correct something it gets wrong today.
10. Realistic: a feature {{lib}} users could plausibly ask for and its maintainers could accept. Do not design any of these ideas, or a variant of one; {{lib}}'s maintainers have already turned them down:
{{declined_ideas}}
11. One main public object: build the feature around one main public class, decorator or function, and not around the same one as a feature in the list above.
Return JSON matching the schema. `slug`: 3 to 6 lowercase words joined by hyphens. `summary`: 3 to 6 sentences describing the behaviour. `interactions`: the existing features whose interplay the spec must pin down, each with the precise rule. `integration_points`: the existing functions/methods that must change and why (prefix each with its file, e.g. `{{integration_example}}`). `per_file`: one entry per module that must change, with what changes there. `breakage_risks`: existing behaviours a naive implementation would break. `touched_files`: {{src}}/ files a reference implementation would change. `hazards`: list of {category, file, behaviour}. `difficulty_notes`: why a careful but quick implementation would still get something wrong.
{{feedback}}
Frozen surfaces: {{lib}}'s own test suite asserts these verbatim. The feature must leave them unchanged, unless the new behaviour is opt-in and off by default:
{{frozen}}

=== {{lib}} {{version}} source (modules in scope) ===
{{source}}
