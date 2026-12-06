Write a probe script that checks EXISTING {{lib}} behaviour a new feature must not change. The spec below describes a new {{lib}} feature and says which existing behaviour stays as it is today (Compatibility / unchanged-behaviour rules, "as today", "unchanged", "existing behaviour" rows). The script will run on unmodified {{lib}} {{version}} and on {{lib}} with the feature implemented; we compare what they print.

Write 20 to 50 small scenarios that exercise ONLY behaviour the spec says is unchanged, especially next to the new feature (same commands, groups, options, help, completion and errors, used WITHOUT the new feature). Do not use any new name, argument or behaviour the spec introduces: every scenario must run on {{lib}} {{version}} as it is.

Format (follow exactly):
- A single Python file. Imports at the top ({{probe_imports}}).
- Each scenario is a function `def s_<short_name>():` with a one-line comment above it naming the spec rule that keeps it unchanged, returning the observable outcome: for CLI runs return `(result.exit_code, result.output)`; otherwise plain data. No memory addresses in reprs.
- No assertions, no randomness, no time, no network, no files outside `tempfile`.
- End the file with exactly this runner:

```python
if __name__ == "__main__":
    import json, sys
    for _name, _fn in list(globals().items()):
        if _name.startswith("s_") and callable(_fn):
            try:
                _out = repr(_fn())
            except BaseException as _e:  # noqa: BLE001
                _out = f"EXC {type(_e).__name__}: {_e}"
            print(json.dumps({"id": _name, "out": _out[:2000]}))
            sys.stdout.flush()
```

Return JSON with one field `code`: the complete script.

=== instruction.md ===
{{spec}}

=== Repository constraints ===
{{constraints}}

=== {{lib}} {{version}} source (what exists today) ===
{{source}}
