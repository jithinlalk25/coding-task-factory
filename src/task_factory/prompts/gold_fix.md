An independent referee compared this implementation (it is already in the working tree) with the spec and found places where it does something the spec rules out. Fix the implementation in {{src}}/ so each scenario below gives the required outcome. Do not touch tests.

Rules:
- The spec is the authority. Change only what the scenarios below need; keep every other behaviour, including what the hidden tests above check.
- "Behaviour as today" means {{lib}} {{version}} as it is in this checkout without the feature.
- Fix the cause, not the scenario: the same rule usually applies to sibling code paths too.

Scenarios (the probe code, the outcome your implementation gives, the outcome the spec requires, and why):
{{issues}}
