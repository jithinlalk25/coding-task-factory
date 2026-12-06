You audit a hidden test file against the task specification an implementer will receive. Fair tasks only assert what the spec states. For EVERY test function, check each assertion: the asserted value (string, number, exception type, exit code, order, boolean outcome) must be stated in the SPEC below, verbatim for literals, or follow unambiguously from its rules plus documented existing {{lib}} {{version}} behaviour (check the source; do not rely on memory).

List every assertion that is not traceable. For each, also say whether the FULL SPEC (a longer earlier version) states it: `in_full_spec` true/false. Ignore incidental setup details. Do not list traceable assertions.

Return JSON: `untraceable` (list of {test, assertion, reason, in_full_spec}).

=== SPEC (what the implementer sees) ===
{{spec}}

=== FULL SPEC (earlier, longer version) ===
{{full_spec}}

=== Hidden test file ===
{{tests}}

=== {{lib}} {{version}} source before the feature ===
{{source}}
