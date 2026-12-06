Write the task specification (`instruction.md`) for a new {{lib}} feature. A coding agent will receive ONLY this file and the {{lib}} {{version}} repository (source below). Hidden pytest tests, written later from this spec alone, will grade the agent.

Feature:
{{idea}}

Rules for the spec:
1. It is the single source of truth. Every behaviour the tests may check must be stated: names and signatures, defaults, return values, ordering, exact exception types, exact user-visible strings (error messages, help text, output lines), and how the feature interacts with each existing feature listed under `interactions`. If a value would be asserted by a test, it must appear verbatim in the spec.
2. Be precise but not an implementation guide. Describe observable behaviour, not which internal functions to edit. Never require a private name (one starting with `_`) to exist, be called or change. Do not give the code.
3. Resolve every ambiguity yourself. Never write "may", "should probably", "implementation-defined" or "e.g." for anything testable.
4. Write it like a well-specified GitHub feature request from a {{lib}} maintainer. Plain Markdown. No mention of AI, models, benchmarks, hidden tests, grading, or "generated".
5. Structure:
   # <Title>
   ## Background            (why the feature is needed, 1 short paragraph)
   ## Public interface      (signatures in a python code block; where names are importable from)
   ## Behaviour             (numbered rules, sub-bullets allowed)
   ## Interaction with existing features   (numbered rules)
   ## Examples              (2 to 4 short runnable examples with their exact output)
   ## Compatibility         (what must stay unchanged for existing code; state each listed breakage risk as a rule)
6. Existing behaviour is frozen. Code that does not use the new feature must behave exactly as before: {{unchanged_surfaces}}. {{lib}}'s existing test suite must keep passing unchanged, so do not specify any change that an existing test would observe.
7. Length: 500 to 1300 words.

Return only the Markdown of instruction.md, nothing else.

=== {{lib}} {{version}} source (relevant modules) ===
{{source}}
