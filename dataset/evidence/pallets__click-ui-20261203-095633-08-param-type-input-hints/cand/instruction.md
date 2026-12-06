# ParamType.get_input_hint(): one expected-input hint across help, errors and prompts

## Background

Custom parameter types often want to tell users what input they expect, for example "an integer 1-65535" or "ISO date". Today this text has to be repeated by hand in help strings, in error messages and in prompt text, and the copies drift apart. This feature adds a single hook on `ParamType`. Click then shows its result consistently in option and argument help, in `BadParameter`/`MissingParameter` error messages, and in interactive prompt retries.

## Public interface

```python
class ParamType:
    def get_input_hint(
        self, param: Parameter | None, ctx: Context | None
    ) -> str | None: ...

class BadParameter(UsageError):
    def __init__(
        self,
        message: str,
        ctx: Context | None = None,
        param: Parameter | None = None,
        param_hint: cabc.Sequence[str] | str | None = None,
        input_hint: str | None = None,
    ) -> None: ...
    input_hint: str | None
    @property
    def effective_input_hint(self) -> str | None: ...  # read-only

class MissingParameter(BadParameter):
    def __init__(
        self,
        message: str | None = None,
        ctx: Context | None = None,
        param: Parameter | None = None,
        param_hint: cabc.Sequence[str] | str | None = None,
        param_type: str | None = None,
        input_hint: str | None = None,
    ) -> None: ...

class OptionHelpExtra(t.TypedDict, total=False):
    ...  # existing keys
    expected: str
```

- `ParamType` and `OptionHelpExtra` are importable from `click.types`, and `ParamType` is also importable from `click`.
- `BadParameter` and `MissingParameter` are importable from `click.exceptions` and from `click`.

## Behaviour

1. `ParamType.get_input_hint(param, ctx)` returns `None` in the base class. Every built-in type also returns `None`. This includes STRING, INT, FLOAT, BOOL, UUID, UNPROCESSED, `Choice`, `IntRange`, `FloatRange`, `DateTime`, `File`, `Path`, `Tuple` and `FuncParamType`. Both `param` and `ctx` can be `None`, for example during `click.prompt(type=...)`.
2. A hint is considered present only when it is a non-empty string. Both `None` and `""` mean "no hint" on every surface.
3. `input_hint` is stored unchanged as the attribute `exc.input_hint`, and its default is `None`.
4. `effective_input_hint` is evaluated each time it is accessed, using these rules in order:
   - If `exc.input_hint` is not `None`, it returns `exc.input_hint`. An explicit `""` is returned as `""`, so it suppresses the hint.
   - Otherwise, if `exc.param` is not `None`, it returns `exc.param.type.get_input_hint(exc.param, exc.ctx)`.
   - Otherwise it returns `None`.
5. `ParamType.fail(message, param=None, ctx=None)` keeps its signature. It raises `BadParameter(message, ctx=ctx, param=param, input_hint=self.get_input_hint(param, ctx))`. As a result, conversion errors carry the hint even when `param` is `None`.
6. `BadParameter.format_message()` first builds today's text:
   - `Invalid value for {param_hint}: {message}`, or
   - `Invalid value: {message}`.

   It then appends `"\nExpected: " + hint` when `effective_input_hint` is non-empty.
7. `MissingParameter.format_message()` first builds today's text, which already includes the type's `get_missing_message` text. It then appends `"\nExpected: " + hint` when `effective_input_hint` is non-empty.
8. `str(exc)` and `exc.message` never include the hint. This applies to both classes. `MissingParameter.__str__` is unchanged, including `Missing parameter: {name}`.
9. Because `UsageError.show()` prints `Error: {format_message()}`, the `Expected: HINT` line appears directly under the error line. The exit code stays `2`.

## Interaction with existing features

1. **Option help extras.**
   - `Option.get_help_extra(ctx)` adds the key `"expected"` holding the raw hint from `self.type.get_input_hint(self, ctx)`, for example `{"expected": "N"}`.
   - The key is absent when the hint is `None` or `""`.
   - The keys `envvars`, `default`, `range` and `required` are unchanged.
2. **Option help rendering.**
   - The item `expected: HINT` is placed after `env var: ...`, `default: ...` and the range item, and before `required`. Items are joined with `"; "`, for example `[default: 3; 1<=x<=9; expected: N; required]`.
   - With no help text, the brackets stand alone (`[expected: N]`).
   - The count-option range skip still applies.
3. **Hidden options.** Options with `hidden=True` still produce no help record. Their errors still end with the `Expected: HINT` line.
4. **Argument help.**
   - When an argument's type has a hint, `Argument.get_help_record(ctx)` returns `(metavar, "<help>  [expected: HINT]")`. When `help` is `None` or empty, it returns `(metavar, "[expected: HINT]")`.
   - Without a hint it still returns `(metavar, help or "")`.
   - The "Positional arguments" section is still written only when at least one argument has `help is not None`. A hint alone never makes the section appear.
   - The usage line and metavars are unchanged.
5. **show_envvar.** The `(env var: ...)` suffix stays inside the parameter hint, before the colon. Example: `Invalid value for '--x' (env var: 'X'): msg\nExpected: N`.
6. **Input sources.** Values from the command line (both `--opt=value` and `--opt value`), from an envvar, from `default_map`, and from the parameter default all show the same `Expected: HINT` line when conversion fails.
7. **Core-raised parameter errors.** Errors such as `Takes 2 values but 1 was given.` and `Value must be an iterable.` have `param` set, so they end with the hint of the parameter's type.
8. **Callbacks.**
   - A `BadParameter` raised from a parameter callback without `input_hint` gets the hint of the parameter's type once Click attaches the parameter to the error.
   - An explicit `input_hint` wins over that fallback, and `input_hint=""` suppresses it.
9. **Prompts.**
   - In `click.prompt`'s retry loop, a `BadParameter` raised by value conversion is still reported with the existing `Error: ...` line. If its `effective_input_hint` is non-empty, the line `Expected: HINT` is echoed immediately after it, on the same stream (the `err` flag), and the prompt repeats.
   - With `hide_input=True`, the existing error line is printed exactly as today, with the rejected input masked as `'***'`. The `Expected: HINT` line follows it, and that line is printed verbatim without masking.
   - This applies to `Option` prompts and to `click.prompt(type=...)` without a parameter.
   - Within the prompt loop, a callback error that carries neither `param` nor `input_hint` prints no hint line.
10. **Tuple.**
    - `Tuple.get_input_hint` is the base implementation and returns `None`.
    - When an item type that has a hint fails, the error carries that item's hint explicitly and shows it.
    - A tuple length mismatch shows no hint.
    - Help for a tuple option shows no `expected` item.
11. **Non-parameter usage errors.** `NoSuchOption`, `NoSuchCommand`, `BadOptionUsage`, `BadArgumentUsage`, plain `UsageError` and `ctx.fail()` never get a hint line.
12. **Introspection.** `to_info_dict()` output of types, parameters and contexts is unchanged, and the hint is not added to it.

## Examples

These examples share the following setup:

```python
import click
from click.testing import CliRunner

class Port(click.ParamType):
    name = "port"
    def convert(self, value, param, ctx):
        try:
            return int(value)
        except ValueError:
            self.fail(f"{value!r} is not a port.", param, ctx)
    def get_input_hint(self, param, ctx):
        return "an integer 1-65535"

@click.command()
@click.option("--port", type=Port(), default=80, show_default=True, help="Port.")
def cli(port):
    click.echo(port)
```

1. `CliRunner().invoke(cli, ["--help"]).output` is:
   ```
   Usage: cli [OPTIONS]

   Options:
     --port PORT  Port.  [default: 80; expected: an integer 1-65535]
     --help       Show this message and exit.
   ```

2. `CliRunner().invoke(cli, ["--port", "x"])` has `exit_code == 2`, and its output is:
   ```
   Usage: cli [OPTIONS]
   Try 'cli --help' for help.

   Error: Invalid value for '--port': 'x' is not a port.
   Expected: an integer 1-65535
   ```

3. Exception API:
   ```python
   e = click.BadParameter("bad", input_hint="N")
   assert e.format_message() == "Invalid value: bad\nExpected: N"
   assert str(e) == "bad" and e.effective_input_hint == "N"
   assert click.BadParameter("bad", input_hint="").format_message() == "Invalid value: bad"
   ```

4. Prompt retry:
   ```python
   @click.command()
   @click.option("--port", type=Port(), prompt=True)
   def ask(port):
       click.echo(port)
   ```
   `CliRunner().invoke(ask, input="x\n8080\n").output` is:
   ```
   Port: x
   Error: 'x' is not a port.
   Expected: an integer 1-65535
   Port: 8080
   8080
   ```

## Compatibility

1. Error output for every built-in type stays byte-identical, with no trailing line. Example: `Error: Invalid value for '--x': 'a' is not a valid integer.`
2. `str(BadParameter)` and `str(MissingParameter)` are unchanged, including `Missing parameter: {name}` for a `MissingParameter` without a message.
3. The range help item, for example `[0<=x<=5]`, keeps its position, and the count-option range skip still applies.
4. `Argument.get_help_record` still returns `(metavar, "")` for undocumented arguments whose type has no hint. The "Positional arguments" section still appears only when some argument has help.
5. Prompt retry output for built-in types is unchanged:
   - `Error: 'a' is not a valid integer.` for visible input;
   - the existing masked error line for hidden input.
6. Positional construction keeps working:
   - `MissingParameter(message, ctx, param, param_hint, param_type)`;
   - `BadParameter(message, ctx, param, param_hint)`.
7. Click keeps filling `e.ctx` and `e.param` on raised errors exactly as before.
8. `to_info_dict()` dictionaries are unchanged.
9. Code that does not override `get_input_hint` and does not pass `input_hint` behaves exactly as before. That covers help text, error messages, prompts, exit codes and signatures.
