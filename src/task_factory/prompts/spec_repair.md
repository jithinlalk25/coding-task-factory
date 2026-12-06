A feature specification for {{lib}} conflicts with {{lib}}'s existing behaviour: implementing it as written breaks existing tests in {{lib}}'s own suite, and those tests must keep passing unchanged (they protect behaviour real users rely on).

Revise the specification so that every behaviour checked by the existing tests below stays exactly as it is today:
- Prefer making the new behaviour opt-in (a new parameter, flag or setting whose default keeps today's behaviour), or narrow the rule so it no longer touches the existing behaviour.
- Keep everything else in the spec unchanged: same feature, same names, same structure, same level of precision. Do not add hints about how to implement it.
- Add the preserved behaviour to the Compatibility section as an explicit rule.

Return only the complete revised Markdown of instruction.md.

=== Current instruction.md ===
{{spec}}

=== Existing tests that the spec currently breaks ===
{{regressions}}

=== Implementer's explanation of the conflict ===
{{issues}}

=== pytest output for the broken existing tests (truncated) ===
{{failures}}

=== {{lib}} {{version}} source before the feature ===
{{source}}
