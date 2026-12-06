# Per-value descriptions for `click.Choice`

## Background

`click.Choice` shows the allowed values, but not what each value means. CLI authors end up repeating that information in the option's help text, and error messages never include it. This feature lets a `Choice` carry a description for each value. It also adds a generic hook so any parameter type can supply `(label, description)` rows. Click renders those rows consistently on help pages, in invalid-value errors, in missing-value messages and in shell completion.

## Public interface

```python
# click.types (also click.Choice, click.ParamType)
class ParamType:
    def get_value_help(
        self, param: Parameter | None, ctx: Context | None
    ) -> list[tuple[str, str]]: ...

class Choice(ParamType):
    def __init__(
        self,
        choices: Iterable[T],
        case_sensitive: bool = True,
        help: Mapping[T, str] | None = None,
    ) -> None: ...
    help: dict[T, str] | None

# click.exceptions (also click.BadParameter)
class BadParameter(UsageError):
    def __init__(
        self, message, ctx=None, param=None, param_hint=None,
        details: Iterable[tuple[str, str]] | None = None,
    ) -> None: ...
    details: list[tuple[str, str]]

# click.formatting
def format_details(
    rows: Iterable[tuple[str, str]], indent: int = 2, col_spacing: int = 2
) -> str: ...

class HelpFormatter:
    def write_dl(
        self, rows, col_max: int = 30, col_spacing: int = 2,
        details: Sequence[Sequence[tuple[str, str]]] | None = None,
    ) -> None: ...
```

## Behaviour

1. **`ParamType.get_value_help`**
   - The base implementation returns `[]`.
   - `Tuple.get_value_help` returns `[]`.
   - Every built-in type returns `[]`, except a `Choice` that has help.
2. **`Choice` help storage**
   - `Choice.help` is `dict(help)` when `help` is a non-empty mapping. Otherwise it is `None`.
   - A `Choice` "has help" when `Choice.help` is not `None`.
   - The mapping is keyed by the original choice objects. For an Enum this is the member itself, not its name.
3. **`Choice.get_value_help(param, ctx)`**
   - Without help, it returns `[]`.
   - With help, it returns one row per choice, in `choices` order: `(self.normalize_choice(choice, ctx), self.help.get(choice, ""))`.
   - Mapping keys that are not among the choices are ignored.
   - The result does not depend on `param`.
4. **`format_details(rows, indent=2, col_spacing=2)`**
   - Returns one line per row, joined with `"\n"`, with no trailing newline. Empty `rows` gives `""`.
   - Each line is `indent` spaces followed by the label.
   - If the description is non-empty, the line continues with spaces up to the longest label's width plus `col_spacing`, then the description.
   - If the description is empty, the line is the bare label with no trailing spaces.
   - Widths are measured in visible characters. Descriptions are never wrapped.
   - Example: `format_details([("fast", "Use the fast path."), ("safe", "")])` returns `"  fast  Use the fast path.\n  safe"`.
5. **`HelpFormatter.write_dl(..., details=...)`**
   - `details[i]` holds the detail rows for `rows[i]`.
   - If `details` is shorter than `rows`, the remaining rows have no details. Extra entries are ignored.
   - A row with non-empty details is followed by `format_details(details[i], indent=current_indent + first_col + 2, col_spacing=2)` and a newline.
     - Here `first_col = min(widest first column, col_max) + col_spacing`.
     - The details come after every wrapped line of the second column.
     - The same applies when the second column is empty, and when a long first column pushed the text onto its own line.
   - With `details=None`, or with all entries empty, output is identical to 8.5.1.
6. **`BadParameter.details`**
   - The attribute is `list(details)` when `details` is given, otherwise `[]`.
   - `format_message()` returns the 8.5.1 text. When `details` is non-empty, it appends `"\n" + format_details(details)` (indent 2).
     - This applies to all three forms: `param_hint`, `param`, and the bare `Invalid value: ...` form.
   - `str(e)` and `e.message` stay the bare message.
   - `MissingParameter.format_message` never appends `details`.
7. **`ParamType.fail(message, param, ctx)`** raises `BadParameter(message, ctx=ctx, param=param, details=self.get_value_help(param, ctx))`.
8. **Help pages**
   - For each `Option` with a help record, `Command.format_options` passes that parameter's rows to `write_dl`. The rows come from `param.type.get_value_help(param, ctx)`.
   - The "Positional arguments" section does the same for arguments.
   - `Group.format_commands` passes no details.
9. **`Choice.get_missing_message`**
   - With help, it returns `"Choose from:\n" + format_details(rows)`.
   - Without help, it returns the 8.5.1 text unchanged.
10. **`Choice.shell_complete`** returns `CompletionItem(label, help=self.help.get(choice))` for each matching choice.
    - The help is `None` when there is no entry or no help.
    - Filtering by the incomplete prefix is unchanged.
11. **`Choice.to_info_dict()`** gains a `"help"` key equal to `dict(self.help)` only when the choice has help.

## Interaction with existing features

1. **Labels are normalized.** Labels are always `normalize_choice(choice, ctx)`, in `choices` order.
   - With `case_sensitive=False`, `'Fast'` is labelled `fast`.
   - With `token_normalize_func=str.upper`, it is labelled `FAST`.
   - Enum choices are labelled by member name.
   - The same label is used in help rows, error details, the missing message and the completion value.
2. **Child scopes.** A `token_normalize_func` in a group's `context_settings` is inherited by subcommand contexts. A subcommand's help (`cli sub --help`), its error details and its completion labels therefore use normalized labels, even though the subcommand declares no normalizer.
3. **`show_choices=False`.** On an `Option`, this suppresses the detail rows on the help page only. Errors, the missing message and completion still include the descriptions.
4. **Hidden options and custom metavars.**
   - Hidden options produce no help row and therefore no detail rows.
   - A custom `metavar` changes only the left column. Detail rows are still rendered.
5. **"Positional arguments" section.** It is shown when at least one argument has `help` or has non-empty detail rows. With neither, it is omitted.
6. **Error sources.** An invalid value raises a `BadParameter` whose `details` equals the type's rows, whatever its source:
   - the command line (`--mode x` or `--mode=x`)
   - an envvar
   - `default_map`
   - a Python default
   - `Context.invoke`

   The exit code stays 2.
7. **Prompts.** When a prompted `Choice` option gets an invalid answer, the re-ask line stays `Error: {message}`, without details.
8. **`Tuple`.** A `Tuple` contributes no help detail rows. A failing `Choice` item inside a `Tuple` raises `BadParameter` with that `Choice`'s rows. `Tuple`'s own length error has `details == []`.
9. **Callbacks.** A `BadParameter` raised by a user callback has `details == []` unless `details=` is passed.
10. **Custom types.** A custom type that overrides `get_value_help` gets the same help-page and error behaviour.

## Examples

**Help page**

```python
import click
from click.testing import CliRunner

MODES = {"fast": "Use the fast path.", "safe": "Validate everything."}

@click.command()
@click.option("--mode", type=click.Choice(["fast", "safe"], help=MODES),
              help="Execution mode.")
def cli(mode):
    click.echo(mode)

runner = CliRunner()
print(runner.invoke(cli, ["--help"]).output, end="")
```

```
Usage: cli [OPTIONS]

Options:
  --mode [fast|safe]  Execution mode.
                        fast  Use the fast path.
                        safe  Validate everything.
  --help              Show this message and exit.
```

**Invalid value**

```python
result = runner.invoke(cli, ["--mode", "x"])
print(result.exit_code)
print(result.output, end="")
```

```
2
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Invalid value for '--mode': 'x' is not one of 'fast', 'safe'.
  fast  Use the fast path.
  safe  Validate everything.
```

**Missing value and completion**

```python
@click.command()
@click.argument("mode", type=click.Choice(
    ["Fast", "Safe"], case_sensitive=False, help={"Fast": "Use the fast path."}))
def run(mode):
    pass

print(runner.invoke(run, []).output, end="")
with click.Context(run) as ctx:
    items = run.params[0].type.shell_complete(ctx, run.params[0], "f")
print([(i.value, i.help) for i in items])
```

```
Usage: run [OPTIONS] {fast|safe}
Try 'run --help' for help.

Error: Missing argument '{fast|safe}'. Choose from:
  fast  Use the fast path.
  safe
[('fast', 'Use the fast path.')]
```

## Compatibility

1. A `Choice` without help behaves exactly as in 8.5.1 on every surface, byte for byte:
   - the metavar `[a|b]`
   - the error `'x' is not one of 'a', 'b'.`
   - the missing message `Choose from:\n\ta,\n\tb`
   - completion items with `help=None`
   - `to_info_dict()`
2. Errors from other types gain no trailing lines. This covers INT (`'x' is not a valid integer.`), Path, DateTime and BOOL. `BadParameter.format_message` with `param_hint` is unchanged when `details` is empty.
3. The "Positional arguments" section is still omitted when no argument has help or detail rows.
4. `write_dl` without details produces identical output. This includes rows with an empty second column and long first columns pushed onto their own line. Three-column rows still raise `TypeError('Expected two columns for definition list')`.
5. A dict passed as `choices` is still iterated for its keys. It is never treated as `help`.
6. The prompt re-ask line stays `Error: {message}`. The usage-error exit code stays 2.
7. `str(BadParameter)` returns only the message. `MissingParameter.__str__` and the `MissingParameter` signature are unchanged.
