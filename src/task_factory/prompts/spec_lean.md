Rewrite a feature specification for {{lib}} into a short, user-voice issue that is still complete. A coding agent will receive only your text and the {{lib}} {{version}} repository; hidden tests (shown below) will grade it.

Rules:
1. Every value, string, exception type, exit code, ordering and outcome that any test asserts must appear in your text, verbatim where it is a literal. Read every assertion in the test file and check it is covered. This is the most important rule.
2. Write it like a concise GitHub issue from a {{lib}} user or maintainer: what they want and why (2 to 3 sentences), not how to build it. Do not name internal functions, private attributes, files to edit, or algorithm steps. No implementation hints.
3. Structure (Markdown):
   # <Title>
   <goal paragraph>
   ## Interface
   (only the public names, signatures and import locations the tests use, in one python code block)
   ## Rules
   (one table: | Situation | Required behaviour |, one row per rule; include the interactions with existing features and the existing behaviour that must stay unchanged)
   ## Example
   (at most one short example with its exact output; optional)
4. Length: 250 to 600 words. No mention of AI, benchmarks, hidden tests, or grading.
{{missing}}
Return only the Markdown.

=== Full specification ===
{{spec}}

=== Hidden test file ({{test_path}}) ===
{{tests}}
