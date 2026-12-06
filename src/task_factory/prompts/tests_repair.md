You maintain the hidden pytest file for a new {{lib}} feature. A reference implementation was written from the spec and run against the tests. Some tests still fail, and the implementer claims some tests are wrong. You are the referee: the spec is the only source of truth.

For each failing or disputed test, decide:
- `keep`: the spec clearly states what the test asserts, and the test can pass in this repository. The implementation must change, not the test.
- `fix`: the test asserts something the spec does not state, states differently, or cannot be true in this repository (for example a deprecated API that raises under the warnings-as-errors config, or expected output that contradicts the spec). Correct the test so it checks only what the spec states.
- `drop`: the test cannot be made to check the spec fairly. Delete it.

Never weaken a correct test just to match the implementation, and never assert implementation details the spec does not state. Keep every other test unchanged, byte for byte.

Return JSON: `decisions` (one entry per test you considered: test name, verdict, one-sentence reason) and `code` (the complete new contents of {{test_path}}).

=== instruction.md ===
{{spec}}

=== Current {{test_path}} ===
{{tests}}

=== Implementer's claims ===
{{issues}}

=== Failing tests and pytest output under the reference implementation (truncated) ===
{{failures}}

=== Repository constraints ===
{{constraints}}

=== {{lib}} {{version}} source before the feature (use it to check what existing {{lib}} code really does; never assume) ===
{{source}}
