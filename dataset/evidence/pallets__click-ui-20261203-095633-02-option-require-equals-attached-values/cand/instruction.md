# Option values that must be attached with `=` (`require_equals`)

## Background

Some options take an optional value. One example is `--color[=WHEN]`, as in GNU tools. With today's parser, `cli --color sub` reads `sub` as the value of `--color` instead of as a subcommand, unless the token looks like an option. Click needs a way to say that an option only takes a value from its own token (`--color=auto`, `-cauto`, `-c=auto`), so the following token is never consumed.

## Public interface

```python
click.Option(param_decls=None, ..., require_equals: bool = False, **attrs)
@click.option(*param_decls, require_equals=True, ...)  # forwarded to Option

class AttachedValueRequired(BadOptionUsage):
    def __init__(
        self,
        option_name: str,
        message: str,
        ctx: Context | None = None,
        param: Parameter | None = None,
    ) -> None: ...
```

- `require_equals` is a keyword argument. Its value is stored as the public attribute `Option.require_equals` (`False` by default).
- `AttachedValueRequired` can be imported from `click` and from `click.exceptions`.
  - It is a subclass of `click.BadOptionUsage`, so `exit_code` is `2`.
  - It has the attributes `option_name`, `param`, `ctx` and `message`.
  - `format_message()` returns `message` unchanged.

## Behaviour

1. **Value may be omitted.** A `require_equals=True` option's value "may be omitted" if and only if one of these holds:
   - `flag_value` was given, or
   - `prompt` is set and `prompt_required=False`.

   Passing `is_flag=False` explicitly does not change this.
2. **Long spellings** take a value only as `--color=VALUE`. Everything after the first `=` is the value, so `--color=` gives `""` and `--color=a=b` gives `"a=b"`. Any spelling that is not one prefix character plus one character counts as long.
3. **Short spellings** take a value only from the rest of the same token: `-cauto` gives `"auto"`.
   - A single leading `=` is stripped: `-c=auto` gives `"auto"`, `-c=` gives `""`, and `-c==x` gives `"=x"`.
   - In a cluster such as `-vcauto` (where `-v` is a flag), the characters after `c` are its value.
4. **Bare spelling.** A bare spelling is one with nothing attached: `--color`, or `-c` at the end of its token (including `-vc`). A separate following token is never consumed as the value. The following token stays a positional argument, a subcommand or the next option.
5. **Bare spelling when the value may be omitted:**
   - If the option has a prompt (and parsing is not resilient), the user is prompted and the source is `ParameterSource.PROMPT`.
   - Otherwise the value is `flag_value` and the source is `ParameterSource.COMMANDLINE`.
   - The value then goes through the parameter type like any other value.
6. **Bare spelling when the value may not be omitted.** Parsing raises `AttachedValueRequired`. This happens whether or not another token follows. The message is exactly:

   `Option {name!r} requires its value attached with '=', for example '{name}={metavar}'.`

   - `name` is the spelling as typed, after `token_normalize_func`. Inside a cluster it is the single short spelling, such as `'-c'`.
   - `metavar` is `option.make_metavar(ctx)`.
   - `option_name` is `name`, `param` is the `Option`, and `ctx` is the command's context.
   - In standalone mode the output is the usage line, the `Try '<command path> --help' for help.` hint, a blank line, then `Error: <message>`. The exit code is `2`.
7. **Construction validation.** With `require_equals=True`, constructing the `Option` raises `TypeError` for the combinations below. Checks run in this order, before Click's other option validations, and the first failure is raised:
   1. `is_flag=True`: `'require_equals' is not valid with 'is_flag'.`
   2. `count=True`: `'require_equals' is not valid with 'count'.`
   3. Secondary option names (a `/` declaration): `'require_equals' is not valid with secondary option names.`
   4. `nargs != 1`, including `nargs` derived from a tuple type: `'require_equals' is not valid with 'nargs' other than 1.`
8. **Help rendering.** `get_help_spec(ctx)` joins the metavar to the spellings with `=` instead of a space, for example `-c, --color=WHEN`.
   - When the value may be omitted, it renders `-c, --color[=WHEN]`.
   - The metavar is inserted literally. For a `Choice` without a custom metavar this gives `--color=[always|auto|never]`.
   - Help text extras (default, env var, range, required) are unchanged, and so is the usage line.
9. **Shell completion.**
   - After a detached `--color` or `-c` token, the next incomplete word is not completed with the option's values. It is resolved like any word that does not belong to an option: by the first argument still lacking a value, otherwise by the command (subcommand names, and option names when the word starts with an option prefix).
   - `--color=<incomplete>` and `-c=<incomplete>` complete the option's values (its type or its custom `shell_complete`).
   - During resilient parsing (completion), `AttachedValueRequired` is not raised.

## Interaction with existing features

1. **`flag_value` inference.**
   - With `require_equals=True`, giving `flag_value` while `is_flag` is `None` (or `False`) makes an optional-value option, not a flag. `is_flag` is `False`.
   - The type is inferred as for a normal option: the `type` argument, else from `default`, else `STRING`. `flag_value` takes no part in type inference.
   - Bare `--color` gives `flag_value`, and `--color=x` gives `"x"`.
   - With `require_equals=False`, a `flag_value` without `is_flag` still makes a flag, exactly as today.
2. **Groups and positionals.**
   - Given a group option `--color` with `require_equals=True, flag_value="always"`, `cli --color sub` gives the group `color="always"` and invokes `sub`.
   - On a command with an argument, `cmd --color file.txt` gives `color=flag_value` and the argument `"file.txt"`.
3. **Prompts.** With `prompt=True, prompt_required=False, require_equals=True`:
   - Bare `--name` prompts (`PROMPT`) and does not consume the next token.
   - `--name=x` stores `"x"` without prompting.
   - Omitting the option does not prompt.
4. **Envvar and `default_map`.**
   - Values from `envvar`, or from `auto_envvar_prefix`, are used as-is. No `=` is involved, and they are not interpreted as flag activation. The source is `ENVIRONMENT`.
   - Values from `default_map` are likewise used as-is, with source `DEFAULT_MAP`.
   - Bare `--color` and `--color=x` both report `COMMANDLINE`.
5. **`multiple=True`.** Each occurrence follows the rules independently. `--color --color=x` with `flag_value="always"` gives `("always", "x")`.
6. **Type conversion.**
   - Attached values are converted and validated normally. For example, `--color=purple` on a `Choice` gives the usual `Invalid value for '-c' / '--color': ...` error.
   - `--color=` stores `""` and never falls back to `flag_value`.
7. **Defaults.** When the option is absent, its `default` applies. If there is no default, the value is `None`.
8. **`to_info_dict()`** gains no new key. For a `require_equals` option with `flag_value`, `"is_flag"` is `False` and `"flag_value"` is the given value.

## Examples

```python
import click
from click.testing import CliRunner

@click.command()
@click.option("-c", "--color", require_equals=True, flag_value="always",
              default="auto", type=click.Choice(["always", "auto", "never"]),
              metavar="WHEN", help="When to color.")
@click.argument("path", required=False)
def cmd(color, path):
    click.echo(f"color={color} path={path}")

r = CliRunner()
print(r.invoke(cmd, ["--color", "file.txt"]).output, end="")
print(r.invoke(cmd, ["--color=never", "file.txt"]).output, end="")
print(r.invoke(cmd, ["-c=never"]).output, end="")
print(r.invoke(cmd, ["--help"]).output, end="")
```

Output:

```
color=always path=file.txt
color=never path=file.txt
color=never path=None
Usage: cmd [OPTIONS] [PATH]

Options:
  -c, --color[=WHEN]  When to color.
  --help              Show this message and exit.
```

```python
@click.command()
@click.option("--level", require_equals=True, metavar="N")
def lvl(level):
    click.echo(level)

res = CliRunner().invoke(lvl, ["--level", "3"])
print(res.exit_code)
print(res.output, end="")
```

Output:

```
2
Usage: lvl [OPTIONS]
Try 'lvl --help' for help.

Error: Option '--level' requires its value attached with '=', for example '--level=N'.
```

```python
@click.group()
@click.option("--color", require_equals=True, flag_value="always")
def cli(color):
    click.echo(f"group color={color}")

@cli.command()
def sub():
    click.echo("sub")

print(CliRunner().invoke(cli, ["--color", "sub"]).output, end="")
```

Output:

```
group color=always
sub
```

## Compatibility

Code that does not pass `require_equals=True` behaves exactly as before. In particular:

1. An ordinary short option given as `-c=auto` still stores `"=auto"`. Only `require_equals` options strip the `=`.
2. An ordinary option with no following token still fails with `Option '--name' requires an argument.` (or `Option '--name' requires 2 arguments.` for `nargs=2`), never with the new message.
3. `Option("--x", flag_value="v")` without `require_equals` and without `is_flag` remains a flag (`is_flag` is `True`). `to_info_dict()` of existing options keeps exactly the same keys and values.
4. `Option(is_flag=False, flag_value=...)` without `require_equals` still consumes the next non-option token as its value.
5. A boolean flag given `--flag=x` still raises `Option '--flag' does not take a value.`
6. `get_help_spec` and help pages of existing options keep the `spelling METAVAR` form with a space.
7. Shell completion of a separate value token after an ordinary option (`--name <TAB>` completing the type's values) keeps working.
8. During resilient parsing (completion), parse errors, including `AttachedValueRequired`, are still swallowed and never propagate.
