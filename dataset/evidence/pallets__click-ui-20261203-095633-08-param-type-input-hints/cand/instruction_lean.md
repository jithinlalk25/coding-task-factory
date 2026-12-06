# Let custom param types declare an "expected input" hint shown in help, errors and prompts

Custom types often need to say what input they accept, such as "an integer 1-65535". Today I have to copy that text into help strings, error messages and prompts, and the copies drift apart. I'd like a single hook on `ParamType` that Click shows consistently on every surface.

## Interface

```python
from click.types import ParamType, OptionHelpExtra   # ParamType also from click
from click.exceptions import BadParameter, MissingParameter  # also from click

class ParamType:
    def get_input_hint(self, param: Parameter | None, ctx: Context | None) -> str | None: ...

BadParameter(message, ctx=None, param=None, param_hint=None, input_hint=None)
MissingParameter(message=None, ctx=None, param=None, param_hint=None, param_type=None, input_hint=None)
exc.input_hint            # stored unchanged, default None
exc.effective_input_hint  # read-only property (setting raises AttributeError)
OptionHelpExtra["expected"]: str
```

## Rules

| Situation | Required behaviour |
|---|---|
| Base `ParamType` and every built-in type (STRING, INT, FLOAT, BOOL, UUID, UNPROCESSED, Choice, IntRange, FloatRange, DateTime, File, Path, Tuple, FuncParamType) | `get_input_hint` returns `None`. `param` and `ctx` may be `None`. |
| Hint is `None` or `""` | Treated as no hint on every surface. |
| `effective_input_hint` | Recomputed on each access. If `input_hint` is not `None`, return it (`""` suppresses the hint). Otherwise, if `param` is set, return `param.type.get_input_hint(param, ctx)`. Otherwise return `None`. |
| `ParamType.fail(msg, param=None, ctx=None)` | Raises `BadParameter` with `input_hint=self.get_input_hint(param, ctx)`, even when `param` is `None`. |
| `format_message()` of `BadParameter` / `MissingParameter` | The existing text (`Invalid value for {hint}: msg`, `Invalid value: msg`, `Missing option '--x'. <missing message>`) plus `"\nExpected: " + hint` when the hint is non-empty. |
| `str(exc)`, `exc.message` | Never include the hint. `Missing parameter: x` is unchanged. |
| `exc.show()` | Prints `Error: ...` followed by `Expected: HINT`. Exit code stays `2`. |
| `Option.get_help_extra` | Adds `"expected": hint`, placed after `envvars`/`default`/`range` and before `required`. The key is absent when there is no hint. |
| Option help text | `Num.  [env var: NV; default: 3; 1<=x<=9; expected: N; required]`. With no help text: `[expected: N]`. The count option still skips the range item. |
| Hidden option | Has no help record, but its errors still show the hint. |
| `Argument.get_help_record` | Returns `("NAME", "The name.  [expected: N]")`, or `("NAME", "[expected: N]")` when help is `None` or `""`. Without a hint it returns `(metavar, help or "")`. |
| "Positional arguments" section | Shown only if some argument has `help`. A hint alone never adds it. The usage line is unchanged. |
| `show_envvar` | `Invalid value for '--x' (env var: 'X'): msg\nExpected: N` |
| Value from `--x=a`, `--x a`, envvar, `default_map`, or default | All show the same `Expected:` line. |
| Core errors (`Takes 2 values but 1 was given.`, `Value must be an iterable.`) | End with the param type's hint. |
| Callback raises `BadParameter` | With no `input_hint`, it falls back to the param type's hint once Click attaches the param (also with `standalone_mode=False`). An explicit `input_hint` wins, and `""` suppresses the hint. |
| Prompt retry (Option prompt or `click.prompt(type=...)`) | `Expected: HINT` is echoed right after the `Error: ...` line, on the same stream (honours `err`). With `hide_input`, the error still shows `'***'` and the hint is printed unmasked. A callback error that has no param and no `input_hint` prints no hint line. |
| `Tuple` | An item type's hint is shown when that item fails. A length mismatch (`2 values are required, but 1 was given.`) shows no hint. No `expected` item appears in help. |
| `UsageError`, `ctx.fail`, `BadOptionUsage`, `BadArgumentUsage`, `NoSuchOption`, `NoSuchCommand`, missing option value | No hint line. |
| `to_info_dict()` | Unchanged for types, params and contexts. |
| Built-in types, no override | Help, errors, prompts and exit codes are byte-identical to today. Positional construction of both exceptions still works. Click still fills `ctx`/`param` on errors as before. |

## Example

```python
class Port(click.ParamType):
    name = "port"
    def convert(self, value, param, ctx):
        try: return int(value)
        except ValueError: self.fail(f"{value!r} is not a port.", param, ctx)
    def get_input_hint(self, param, ctx):
        return "an integer 1-65535"

@click.command()
@click.option("--port", type=Port(), default=80, show_default=True, help="Port.")
def cli(port): ...
```

Help output:

```
  --port PORT  Port.  [default: 80; expected: an integer 1-65535]
```

Running `cli --port x` exits with code 2:

```
Error: Invalid value for '--port': 'x' is not a port.
Expected: an integer 1-65535
```

A prompt retry looks like this:

```
Port: x
Error: 'x' is not a port.
Expected: an integer 1-65535
Port: 8080
```
