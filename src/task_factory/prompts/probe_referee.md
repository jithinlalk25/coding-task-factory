You are the referee for a {{lib}} feature task. The spec below is the only source of truth. Several independent implementations of the spec were run on the same probe scenarios. For each scenario below they printed different outcomes, labelled with letters (the labels are random and say nothing about which implementation is better or more common).

For each scenario, decide from the spec alone which outcome the spec requires:
- an outcome letter: the spec states (directly, or as an unambiguous consequence of its rules plus {{lib}} {{version}}'s existing behaviour) exactly that outcome, and every other listed outcome contradicts it.
- `unspecified`: the spec does not settle it (more than one outcome is defensible), or the difference is only incidental (message wording the spec does not fix, ordering the spec does not state, object reprs).
- `none`: the spec requires something that none of the outcomes shows.

When a decision depends on what existing {{lib}} code does, read it in the source below; do not rely on memory. Be strict: if a reasonable engineer reading only the spec could produce another listed outcome, answer `unspecified`.

Return JSON: `verdicts`, one per scenario: `id`, `required` (an outcome letter, `unspecified` or `none`), `reason` (one sentence citing the spec rule).

=== instruction.md ===
{{spec}}

=== Scenarios with differing outcomes ===
{{diffs}}

=== {{lib}} {{version}} source before the feature (use it to check what existing {{lib}} code really does; never assume) ===
{{source}}
