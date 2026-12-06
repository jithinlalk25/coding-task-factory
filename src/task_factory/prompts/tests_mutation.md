Some parts of the reference implementation of a {{lib}} feature are not exercised by any hidden test: reverting each part below leaves every feature test passing. For each part, decide from the specification (instruction.md) alone:

- `covered`: the spec states an observable behaviour that this code produces (an output, error, return value, help/usage text, completion item, attribute value...). Write ONE pytest test that asserts exactly that spec-stated behaviour, so that the test passes with the reference and fails if this part is reverted. Assert only values the spec states or that follow unambiguously from it plus {{lib}} {{version}}'s existing behaviour.
- `unspecified`: the spec does not state any observable behaviour that depends on this code (redundant, defensive, internal-only, or a detail the spec leaves open). Write no test.

Be strict: if you would have to assert something the spec does not state, answer `unspecified`. Never assert private attributes or helpers.

Test style: like the existing hidden test file ({{test_style}}), a comment above each test naming the spec rule, a test name not already in the file, objects using the new feature built only inside the test body.

Return JSON: `parts`, one per part: `id`, `verdict` (covered | unspecified), `reason` (one sentence citing the spec rule or saying why none applies), `test_code` (only for covered; otherwise empty). Also `imports`: import lines the new tests need that the file lacks (may be empty).

=== instruction.md ===
{{spec}}

=== Existing hidden test file ===
{{tests}}

=== Parts of the reference no test notices (unified diff hunks of the reference patch) ===
{{hunks}}
