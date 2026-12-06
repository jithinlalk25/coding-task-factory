# Offer an option's effective default as the first TAB completion

When I press TAB on an option value, Click only offers what the type or a custom completer suggests. It ignores the value the option would actually get from an env var, `default_map`, or its default. I'd like an opt-in, per-command setting that offers that value first, labelled with where it came from, so configured defaults are visible and quick to accept.

## Interface

```python
import click
from click.core import ParameterSource          # also click.ParameterSource (same object)
from click.shell_completion import CompletionItem, ShellComplete

click.Command(name, ..., deprecated=False, complete_defaults=False)  # new last kwarg; .complete_defaults attribute
# Also accepted by Group, CommandCollection, @click.command, @click.group,
# Group.command(), Group.group()

ParamType.format_value(value, param, ctx) -> str | None   # Choice, BoolParamType and File override it
```

## Rules

| Situation | Required behaviour |
|---|---|
| `format_value` on base types | `None` → `None`; otherwise `str(value)` (`80`→`"80"`, `1.5`→`"1.5"`, `""`→`""`) |
| `Choice.format_value` | `None` → `None`; otherwise the normalized choice, using ctx normalization (enum `Color.RED`→`"RED"`; case-insensitive `"Foo"`→`"foo"`; `token_normalize_func=str.upper` makes `"a"`→`"A"`) |
| `BoolParamType.format_value` | `True`→`"true"`, `False`→`"false"`; strings parsed as bool (`"yes"`, `" On "`→`"true"`; `"0"`, `"FALSE"`→`"false"`); unrecognised strings, `None`, `1`, `0`, `1.0` → `None` |
| `File.format_value` | Always `None` |
| Completing a value of an option or argument whose own command has `complete_defaults=True` | If the source is env var, `default_map` or default, the value is not `None`, and its formatted string starts with `incomplete` (case-sensitive), prepend `CompletionItem(s, type="plain", help=label, source=<ParameterSource member>)` |
| Value rendered | The converted value, e.g. env `0080` or `default_map` `"0042"` for `int` → `"80"` / `"42"`; callable default `lambda: 42` → `"42"` |
| Label | `"default"` (DEFAULT), `"configured default"` (DEFAULT_MAP), `"from env var NAME"` (ENVIRONMENT). NAME is the explicit envvar if non-empty; for a list, the first non-empty one; otherwise the auto name, e.g. `CLI_PORT` or `CLI_SUB_PORT` for a subcommand |
| Precedence | env var > `default_map` (incl. nested `{"sub": {"port": 9}}`) > default |
| Remaining items | Keep their original order after the default item. Drop only `"plain"` items whose value equals `s`. `"file"`/`"dir"` markers are kept |
| Value given on the command line, `multiple=True`, `nargs != 1`, `expose_value=False`, value `None`, failed conversion (invalid env/`default_map`), `File` type, or prefix mismatch | No default item and no error; results exactly as today |
| Hidden option | Still gets the default item |
| `prompt=True` option | No prompting during completion; default item offered as normal |
| `--port=` / `--port=80` | Same results as `--port ""` / `--port 80` |
| Scope | Only the owning command's setting counts. A group's setting is not inherited; a subcommand's setting works under a plain group; chained subcommands use their own setting |
| Shell output | Formatted like any other item: bash `plain,8080`, zsh `plain\n8080\ndefault`, fish `plain,8080\tdefault` |
| Unchanged | Option-name completion (still skips hidden options and used non-multiple options), subcommand names, help and `[default: ...]` text, `to_info_dict` (no new keys), direct `param.shell_complete` / `Choice.shell_complete`, `complete_defaults=False` results, existing positional args of `Command`/`Group`, and `CompletionItem` unknown attributes such as `.source` returning `None` |

## Example

```python
@click.command(complete_defaults=True)
@click.option("--port", type=int, default=8080)
@click.option("--color", type=click.Choice(["red", "green", "blue"]), default="green")
def cli(port, color): pass
# (value, help, source name)
# ["--port"], ""  -> [('8080', 'default', 'DEFAULT')]
# ["--color"], "" -> [('green', 'default', 'DEFAULT'), ('red', None, None), ('blue', None, None)]
# ["--color"], "b"-> [('blue', None, None)]
```
