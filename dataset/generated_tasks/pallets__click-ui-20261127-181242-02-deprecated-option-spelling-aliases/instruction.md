# Let options keep accepting old spellings: `deprecated_opts`

Renaming an option breaks every script that uses the old spelling. Today the only workaround is a hidden second option that shares the parameter name, which leaks into suggestions and error messages. I'd like an option to accept old spellings that work only on the command line and tell the user which spelling replaces them.

## Interface

```python
click.Option(param_decls, ..., deprecated_opts: Sequence[str] | None = None, **attrs)
click.option(*decls, deprecated_opts=[...])  # forwarded to Option
Option.deprecated_opts: list[str]            # entries as given; [] when None
```

## Rules

| Situation | Required behaviour |
|---|---|
| `click.Argument(..., deprecated_opts=...)` | `TypeError` |
| `deprecated_opts` is a `str` | `TypeError` |
| An entry, or either side of a split entry, starts with an alphanumeric character | `ValueError` |
| An entry, or either side of a split entry, equals one of the option's own opts or secondary opts | `ValueError` |
| Separator | `/`, or `;` when the entry starts with `/` |
| Entry contains the separator, but the option is not a boolean flag with secondary opts (this includes `is_flag=True` without a secondary) | `TypeError` |
| Boolean flag with secondary opts | Split the entry at the first separator and strip whitespace. The left side means True and the right side means False. Either side may be empty. An entry with no separator means True. |
| Replacement spelling | True side: the longest of `opts`. False side: the longest of `secondary_opts`. A tie goes to the spelling declared first. |
| A deprecated spelling is used | Print `DeprecationWarning: The option '<alias>' is deprecated, use '<replacement>' instead.` to stderr, styled red. Print it once per distinct spelling, in order of first appearance. Print it before conversion, so it still appears if conversion fails. Warn again in every new invocation. Never warn when `resilient_parsing` is set. |
| Parser error (e.g. `Option '--out' requires an argument.`) | No spelling warnings are printed at all |
| A `BadParameter` escapes with `param_hint=None`, the source is COMMANDLINE, and the last spelling used for this option was deprecated | Set the exception's `param_hint` to `'<alias>' (deprecated alias of '<replacement>')`. With `show_envvar`, append ` (env var: 'X')`. This covers conversion errors, nargs errors and callback errors. |
| An explicit `param_hint`, the last spelling was a primary one, the source is envvar or prompt, or the error is `MissingParameter` | Use the normal hint/message, e.g. `'-o' / '--output'` |
| `get_error_hint()` | Always returns the normal hint |
| Input forms `--out v`, `--out=v`, `-O v`, `-Ov`, `-vO v` | Work as usual. The source is `COMMANDLINE`. |
| Precedence across spellings | The last occurrence wins. `multiple` appends in command-line order. `count` counts every spelling. Callback and `is_eager` invocation order include alias uses. |
| `deprecated=True` combined with an alias | The spelling warning comes first, then `DeprecationWarning: The option 'output' is deprecated.` |
| Value from envvar, auto envvar, `default_map` or default | No spelling warning |
| Alias with `prompt_required=False` and no value given | Warn, then prompt. The source is `PROMPT`. |
| Help, usage, `get_help_record`, `get_help_spec`, `to_info_dict`, `get_help_option_names`, error output | Identical to the option without aliases. No new info-dict key. |
| Shell completion | Never proposes aliases. Using an alias counts as using the option, so primary names are no longer proposed unless `multiple=True`. |
| "Did you mean" suggestions | Exclude aliases. `--outpt` gives `Did you mean '--output'?` |
| A `help_option_names` entry equals an alias (either side) | Drop that name from the help option; it now parses as the alias. `Try '...'` uses the remaining names. If none remain, there is no help option. |
| Groups | An alias exists only in the command that declares it; elsewhere it is `No such option '--out'.` A group alias warns once. In chain mode, all warnings appear, in parse order, before any subcommand callback output. |
| Alias with a new prefix (e.g. `+O`) | Works |
| `token_normalize_func` | Aliases are matched after normalization. The warning names the alias as declared. |
| Parser errors | Name the typed alias: `Option '--out' requires an argument.`, `Option '--colour' does not take a value.` |
| Alias collides with another option | The later-registered parameter wins, with no error |
| Feature switches | Reaching a switch through an alias selects it as usual |
| `ignore_unknown_options` with `-XO` | `-O` is processed; `-X` is left in extra args |
| Everything else | Unchanged. The parser's `parse_args` still returns `(opts, largs, order)`. `add_option` keeps its current positional and keyword arguments. |

## Example

```python
@click.command()
@click.option("-o", "--output", type=int, deprecated_opts=["--out", "-O"])
def cli(output):
    click.echo(f"output={output}")
```

Running `cli -O x` exits with code 2 and prints:

```
DeprecationWarning: The option '-O' is deprecated, use '--output' instead.
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Invalid value for '-O' (deprecated alias of '--output'): 'x' is not a valid integer.
```
