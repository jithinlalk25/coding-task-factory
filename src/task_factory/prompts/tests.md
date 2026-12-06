Write the hidden pytest test file for a new {{lib}} feature. You see ONLY the specification; no implementation exists yet. The tests will run against {{lib}} {{version}} plus an implementation written by someone else from the same spec.

Rules:
1. Test only what the spec states. Every asserted value (strings, numbers, orders, exception types, exit codes) must appear in the spec or follow directly and unambiguously from it. If the spec leaves something open, do not assert it.
2. Prefix every test function with a comment naming the spec rule(s) it checks, e.g. `# Behaviour 3, Interaction 2`.
3. Cover every numbered rule of Behaviour and Interaction with existing features, including the edge cases and error paths, and every example in Examples. Aim for 12 to 30 focused tests; parametrize where natural.
4. Use {{lib}}'s public API. {{tests_api_rule}} Test only behaviour a user can observe: never assert on private attributes or functions (names starting with `_`), and never spy on or monkeypatch {{lib}}'s own internal functions to check how or with what they are called.
5. Deterministic and isolated: no network, no sleeping, no real terminal, no reliance on test order; use `tmp_path` / `monkeypatch` when needed. Each test must take well under a second.
6. Self-contained module: imports at the top ({{tests_imports}}), no helpers imported from other test files. Do not mention AI, generation, or hidden tests.
7. Assertions on help output: only assert lines the spec states exactly; prefer `in` checks for those lines over comparing the full help screen.

10. Existing-behaviour guards: after the feature tests, add a section starting with the comment `# Existing behaviour guards`, with 5 to 15 tests of EXISTING {{lib}} behaviour (no new feature used) that the spec's Compatibility / unchanged-behaviour rules protect and that a careless implementation of this feature would break. Name each one `test_guard_<what>`. They must pass on {{lib}} {{version}} today; check them against the source below. Guards are moved into a separate file that has only your imports and the module-level helpers they call, so a guard (and every helper or fixture it uses) must use only names that exist in {{lib}} {{version}} today. Guards for these risks:
{{guards}}
11. Build objects that use the new feature (commands, parameters, new keyword arguments) only inside test bodies or fixtures, never at module level: the module must import cleanly on {{lib}} {{version}}, where the feature does not exist yet.
8. The suite runs with warnings turned into errors (see constraints below). Do not use deprecated APIs ({{deprecated_example}}), and do not trigger warnings.
9. Derive expected output from the spec only. Before asserting an exact output, check that it is consistent with every rule in the spec, including callbacks that run earlier in the invocation. Where the spec refers to existing {{lib}} behaviour ({{existing_ref_example}}), read that code in the source below and assert what it really does.

Return JSON with one field `code`: the complete contents of `{{test_path}}`.

=== instruction.md ===
{{spec}}

=== Conventions: tests/conftest.py ===
{{conftest}}

=== Repository constraints ===
{{constraints}}

=== {{lib}} {{version}} source before the feature (use it to check what existing {{lib}} code really does; never assume) ===
{{source}}
