# Add `require_equals` so an option's value must be attached with `=`

Options with an optional value, such as GNU-style `--color[=WHEN]`, cannot be expressed safely today. `cli --color sub` reads `sub` as the value of `--color` instead of as the subcommand. I'd like a `require_equals` option where the value only ever comes from the option's own token (`--color=auto`, `-cauto`, `-c=auto`), so the next token is never consumed.

## Interface

```python
click.Option(param_decls=None, ..., require_equals: bool = False, **attrs)
@click.option(..., require_equals=True)       # forwarded; stored as Option.require_equals

from click import AttachedValueRequired       # also in click.exceptions
class AttachedValueRequired(click.BadOptionUsage):   # exit_code 2
    def __init__(self, option_name: str, message: str,
                 ctx: Context | None = None, param: Parameter | None = None): ...
    # attributes: option_name, message, ctx, param
    # format_message() returns message unchanged
```

## Rules

| Situation | Required behaviour |
|---|---|
| When the value "may be omitted" | Only if `flag_value` is given, or `prompt` is set with `prompt_required=False`. An explicit `is_flag=False` does not change this. |
| Long spelling (anything that is not one prefix character plus one character, e.g. `--color`, `-col`, `--c`) | Value comes only from `--color=V`, taking everything after the first `=`. `--color=` gives `''` (never `flag_value`). `--color=a=b` gives `'a=b'`. |
| Short spelling | `-cauto` gives `'auto'`. One leading `=` is stripped: `-c=auto` gives `'auto'`, `-c=` gives `''`, `-c==x` gives `'=x'`. In a cluster, `-vcauto` and `-vc=auto` give `'auto'`. |
| Bare spelling (`--color`, or `-c`/`-vc` at the end of its token) | Never consumes the next token. That token stays a positional argument, subcommand or option. Example: `cmd --color file.txt` gives `flag_value` plus argument `file.txt`. |
| Bare spelling, value may be omitted | With a prompt: the user is prompted and the source is `PROMPT`. Otherwise the value is `flag_value` with source `COMMANDLINE`. Either way it is converted by the type (`flag_value="3"` with `INT` gives `3`). |
| Bare spelling, value may not be omitted (with or without a following token) | Raise `AttachedValueRequired` with message ``Option {name!r} requires its value attached with '=', for example '{name}={metavar}'.`` Here `name` is the spelling as typed after `token_normalize_func` (`'-c'` inside a cluster), and `metavar` is `option.make_metavar(ctx)`. Also set `option_name=name`, `param` to the Option, and `ctx` to the command's context. Standalone mode shows the usage, `Try '<path> --help' for help.`, a blank line, `Error: <message>`, and exits with code 2. |
| Invalid construction combinations | Raise `TypeError`, checked in this order and before other validations: `is_flag=True` gives `'require_equals' is not valid with 'is_flag'.`; `count=True` gives `'require_equals' is not valid with 'count'.`; a `/` secondary name gives `'require_equals' is not valid with secondary option names.`; `nargs != 1` (including tuple types and `-1`) gives `'require_equals' is not valid with 'nargs' other than 1.` `is_flag=False` combined with `multiple=True` is allowed. |
| `get_help_spec` | Renders `-c, --color=WHEN`, or `-c, --color[=WHEN]` when the value may be omitted. The metavar is inserted literally, e.g. `--color=[always\|auto\|never]`. Help extras and the usage line are unchanged. |
| Completion | After a detached `--color` or `-c`, the next word completes as a non-option word: the first argument still lacking a value, otherwise subcommands, or option names when the word starts with `--`. `--color=<inc>` and `-c=<inc>` complete from the option's type or its custom `shell_complete`. Resilient parsing never raises. |
| `flag_value` with `require_equals=True` | `is_flag` is `False`. The type comes from `type`, else `default`, else `STRING`; `flag_value` is ignored for inference (`flag_value=5` bare gives `'5'`). `to_info_dict()` gains no new key, and reports `is_flag` as `False` and `flag_value` unchanged. |
| Envvar, `auto_envvar_prefix`, `default_map` | Values are used as-is, with source `ENVIRONMENT` or `DEFAULT_MAP`. Values from the command line report `COMMANDLINE`. |
| `multiple=True` | Each occurrence is handled independently: `--color --color=x` gives `('always', 'x')`. |
| Attached value fails validation | Usual error, e.g. `Invalid value for '-c' / '--color': ...` |
| Option absent | `default` applies, otherwise `None`. With a prompt, no prompt is shown. |
| Without `require_equals` (must not change) | `-c=auto` gives `'=auto'`. The errors `Option '--name' requires an argument.` and `requires 2 arguments.` are kept. `flag_value` alone still makes a flag, and `to_info_dict` is identical to today. `is_flag=False, flag_value=...` and `prompt_required=False` still consume the next token. `--flag=x` gives `Option '--flag' does not take a value.` Help still uses `--name TEXT`. Completing a separate value token still works. Resilient parsing still swallows errors. |

## Example

```python
@click.group()
@click.option("--color", require_equals=True, flag_value="always")
def cli(color): click.echo(f"group color={color}")

@cli.command()
def sub(): click.echo("sub")
```

`cli --color sub` prints `group color=always` then `sub`. With `--level` defined as `require_equals=True, metavar="N"`, `lvl --level 3` exits with code 2 and prints `Error: Option '--level' requires its value attached with '=', for example '--level=N'.`
