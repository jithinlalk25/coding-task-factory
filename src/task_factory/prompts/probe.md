Write a probe script for a new {{lib}} feature. Several independent implementations of the spec below exist. The script will run against each of them, and we compare what they print. Your goal is to expose every place where two implementations could behave differently on something the spec states.

Write many small scenarios (40 to 80). Cover every numbered rule of the spec, its edge cases, error paths, and each listed interaction with existing {{lib}} features ({{probe_interactions}}). Prefer scenarios where a plausible but careless implementation would differ.

Format (follow exactly):
- A single Python file. Imports at the top ({{probe_imports}}).
- Each scenario is a function `def s_<short_name>():` with a one-line comment above it naming the spec rule(s), returning a value that captures the observable outcome: for CLI runs return `(result.exit_code, result.output)`; otherwise return plain data (lists, dicts, strings, numbers, booleans). Do not return objects whose repr contains memory addresses.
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
