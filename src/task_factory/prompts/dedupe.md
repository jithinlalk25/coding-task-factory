Decide whether a newly planned {{lib}} feature duplicates a feature we already built in an earlier run of our task generator. Each feature becomes one benchmark task; a dataset where two tasks ask for the same capability scores poorly on variety, even when the API names or side details differ.

Duplicate means: the core user-visible capability is the same. Examples of duplicates:
{{dedupe_duplicate_examples}}

NOT a duplicate:
- {{dedupe_distinct_example}}
- One feature is a small side detail of the other, and the new feature's main capability is new.

Rules:
1. Judge the core capability only: what a {{lib}} user can now do that they could not before.
2. If several earlier features are duplicates, name the closest one.
3. `reason`: one or two plain sentences naming the shared capability (or the difference).

Return JSON: duplicate (true/false), duplicate_of (the earlier feature's id, or ""), reason.

=== New feature ===
{{idea}}

=== Earlier features (closest by wording; id: title, summary) ===
{{prior}}
