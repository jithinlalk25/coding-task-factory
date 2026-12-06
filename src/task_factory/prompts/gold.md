You are working in a checkout of {{lib}} {{version}} (the current directory). Implement the feature specified below, as a careful {{lib}} maintainer would.

Rules:
- Change only files under {{src}}/. Do not create or edit tests, docs or CHANGES.
- Follow the spec exactly, including exact strings, and keep all existing behaviour and public signatures working.
- Keep {{lib}}'s code style (type hints, docstrings in the same style; add a `.. versionadded:: {{next_version}}` note to new public APIs).
- You cannot run commands. Read the code carefully instead, including every code path the spec mentions.
- The hidden tests below will be run against your change. Make them pass by implementing the spec, not by special-casing tests.

When you are done, reply with a short summary of the change.

=== instruction.md ===
{{spec}}

=== Tests that must pass ({{test_path}}) ===
{{tests}}
