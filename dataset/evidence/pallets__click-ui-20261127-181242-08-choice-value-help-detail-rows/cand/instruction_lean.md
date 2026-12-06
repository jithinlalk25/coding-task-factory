# Let `click.Choice` describe each allowed value

`click.Choice` lists the allowed values but not what each one means. I end up repeating that in the option's help text, and error messages never show it. I'd like a `Choice` to accept a per-value description, plus a generic hook any type can use to supply `(label, description)` rows. Click would then show those rows on help pages, in invalid-value errors, in missing-value messages and in shell completion.

## Interface

```python
click.ParamType.get_value_help(self, param, ctx) -> list[tuple[str, str]]
click.Choice(choices, case_sensitive=True, help: Mapping | None = None)  # .help attribute
click.BadParameter(message, ctx=None, param=None, param_hint=None, details=None)  # .details attribute
click.formatting.format_details(rows, indent=2, col_spacing=2) -> str
click.formatting.HelpFormatter.write_dl(rows, col_max=30, col_spacing=2, details=None)
```

## Rules

| Situation | Required behaviour |
|---|---|
| `get_value_help` on any built-in type, a custom type, `Tuple`, or a `Choice` without help | Returns `[]` |
| `Choice.help` | A plain `dict(help)` copy when `help` is a non-empty mapping. `None` for `None` or `{}`. Enum choices are keyed by the member itself |
| `Choice` with help: `get_value_help` | One row per choice, in `choices` order: `(normalized label, description or "")`. Unknown keys are ignored. The result does not depend on `param` |
| Labels | Use the normalized form everywhere: `case_sensitive=False` gives `fast`, `token_normalize_func=str.upper` gives `FAST`, and Enum choices use the member name. A normalizer set in a group's `context_settings` also applies inside subcommands |
| `format_details` | Each row becomes `indent` spaces + label. If the description is non-empty, pad the label to the widest label + `col_spacing`, then add the description. If it is empty, output the bare label with no trailing spaces. Width is measured in visible characters (ignore ANSI styling). Never wrap. Join lines with `"\n"`, no trailing newline. `[]` gives `""` |
| `write_dl(details=...)` | `details[i]` belongs to `rows[i]`. Missing entries mean no details, and extra entries are ignored. Non-empty details are printed after the row's last wrapped line, including rows with an empty second column or a long first column. Detail indent = current indent + `min(widest first col, col_max)` + `col_spacing` + 2. Detail rows use `col_spacing` 2 |
| `write_dl` with `details=None`, `[]` or all-empty entries | Output is byte-identical to today. Three-column rows still raise `TypeError('Expected two columns for definition list')` |
| `BadParameter.details` | `list(details)`, or `[]` if not given. `format_message()` appends `"\n" + format_details(details)` when non-empty. This applies to the `param_hint`, `param` and bare `Invalid value: ...` forms. `str(e)` and `e.message` stay the bare message |
| `MissingParameter` | Never appends details. Its `str()`, signature and messages are unchanged |
| `ParamType.fail` | The raised `BadParameter` carries `details=self.get_value_help(param, ctx)` |
| Help page | Options and the "Positional arguments" section show each parameter's rows under its entry. The group "Commands" section shows none |
| "Positional arguments" section | Shown if any argument has `help` or detail rows. Otherwise omitted, as today |
| `show_choices=False` | Hides the detail rows on the help page only. Errors, missing messages and completion still include them |
| Hidden option / custom `metavar` | A hidden option shows no rows. A custom metavar changes only the left column, and the rows are still shown |
| Missing value, `Choice` with help | `"Choose from:\n" + format_details(rows)` |
| Missing value, `Choice` without help | Unchanged: `Choose from:\n\ta,\n\tb` |
| Completion | Each item is `CompletionItem(label, help=<description or None>)`. Prefix filtering is unchanged |
| `to_info_dict()` | Adds `"help": dict(help)` only when the choice has help |
| Invalid value from command line (`--mode x`, `--mode=x`), envvar, `default_map`, default, or `ctx.invoke` | `BadParameter.details` equals the type's rows. Exit code is 2 |
| Prompt re-ask | Still the single line `Error: {message}`, with no details |
| `Tuple` | Contributes no help-page rows. A failing `Choice` item carries that choice's rows. Tuple's own length error has `details == []` |
| Callback raising `BadParameter` | `details == []` unless `details=` is passed |
| Dict passed as `choices` | Still iterated for its keys, and never treated as help |
| Other types' errors (INT, Path, DateTime, BOOL) | No extra lines |

## Example

```python
MODES = {"fast": "Use the fast path.", "safe": "Validate everything."}

@click.command()
@click.option("--mode", type=click.Choice(["fast", "safe"], help=MODES), help="Execution mode.")
def cli(mode): ...
```

`cli --help`:
```
Usage: cli [OPTIONS]

Options:
  --mode [fast|safe]  Execution mode.
                        fast  Use the fast path.
                        safe  Validate everything.
  --help              Show this message and exit.
```

`cli --mode x` (exit code 2) ends with:
```
Error: Invalid value for '--mode': 'x' is not one of 'fast', 'safe'.
  fast  Use the fast path.
  safe  Validate everything.
```
