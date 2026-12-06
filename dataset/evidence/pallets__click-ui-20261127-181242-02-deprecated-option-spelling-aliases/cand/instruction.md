# Deprecated alias spellings for options: `Option(deprecated_opts=...)`

## Background

Renaming an option breaks every script that uses the old spelling. Today the only workaround is a second hidden option that shares the parameter name. That approach is fragile: it shows up in suggestions, it complicates feature-switch arbitration, and it produces confusing error messages. This feature lets an option keep accepting old spellings. Those spellings are invisible everywhere except the command line, and each use tells the user which spelling replaces it.

## Public interface

```python
class Option(Parameter):
    def __init__(
        self,
        param_decls=None,
        ...,                      # all existing parameters, unchanged and in the same order
        deprecated: bool | str = False,
        deprecated_opts: cabc.Sequence[str] | None = None,
        **attrs,
    ) -> None: ...

    deprecated_opts: list[str]   # entries as given, [] when None
```

- `click.Option` and `click.option(..., deprecated_opts=[...])` accept the new keyword. `@click.option` forwards it to `Option`.
- `click.Argument` does not accept `deprecated_opts` and raises `TypeError` if it is passed.

## Behaviour

1. **Declaring entries.** Each entry of `deprecated_opts` is one extra spelling for the option. Spellings are stored into the same parameter (same `name`) and behave like the option's own spellings in the parser.
2. **Validation at construction:**
   - Passing a `str` instead of a sequence raises `TypeError`.
   - A spelling whose first character is alphanumeric raises `ValueError`.
   - A spelling equal to one of the option's own `opts` or `secondary_opts` raises `ValueError`.
   - The separator is `/`, or `;` when the entry starts with `/`. An entry containing the separator on an option that is not a boolean flag with secondary opts raises `TypeError`.
3. **Boolean flags with secondary opts:**
   - An entry containing the separator is split at the first separator, with surrounding whitespace stripped.
   - The left side maps to `True`. The right side maps to `False`. Either side may be empty.
   - Entries without the separator map to `True`.
4. **Replacement spelling:**
   - For a spelling on the true side, the replacement is the longest of `opts`.
   - For a spelling on the false side, the replacement is the longest of `secondary_opts`.
   - Ties go to the spelling declared first.
5. **Warning.** When a deprecated spelling is used on the command line, Click writes this line to stderr, styled red like the existing parameter deprecation warning:

   `DeprecationWarning: The option '<alias>' is deprecated, use '<replacement>' instead.`

   - One line is printed per distinct deprecated spelling used for that option, in order of first appearance on the command line.
   - The warning is printed when the option is processed during parsing, before its value is converted or validated. It is therefore printed even if conversion then fails.
   - No warning is printed when `ctx.resilient_parsing` is true.
   - Tracking is per invocation, so a new invocation warns again.
   - Parser errors such as a missing value abort before any spelling warning is printed.
6. **Error hint.** The hint is `'<alias>' (deprecated alias of '<replacement>')`. It applies when all of these hold:
   - the option's source is `COMMANDLINE`;
   - the last spelling of this option used on the command line was a deprecated one;
   - a `BadParameter` (not `MissingParameter`) for this option escapes parsing with `param_hint is None`.

   In that case Click sets the exception's `param_hint` to the hint. If `show_envvar` is set, the hint is followed by the usual ` (env var: 'X')` suffix. Example message: `Invalid value for '--out' (deprecated alias of '--output'): 'x' is not a valid integer.`
   - This covers type conversion errors, `nargs` count errors and `BadParameter` raised from the user callback.
   - An explicit `param_hint` is left untouched.
   - If the last spelling was a primary one (`--out x --output y` with `y` invalid), the normal hint `'-o' / '--output'` is used.
   - `get_error_hint()` itself always returns the normal hint.

## Interaction with existing features

1. **Input forms.** A deprecated spelling works in every form a primary spelling supports: `--out v`, `--out=v`, `-O v`, `-Ov`, and inside short clusters (`-vO v`). The value is stored under the parameter name, and `ctx.get_parameter_source(name)` is `ParameterSource.COMMANDLINE`.
2. **Precedence:**
   - For a store option, the last occurrence wins across all spellings: `--out 1 --output 2` gives `2`, and `--output 2 --out 1` gives `1`.
   - `multiple=True` appends values in command-line order across spellings.
   - `count=True` counts uses of every spelling.
   - The invocation order used for callbacks and `is_eager` handling includes alias uses.
3. **Parameter-level deprecation.** For an option with `deprecated=True` that is given via a deprecated spelling, the spelling warning is printed first. The existing parameter-level message follows, unchanged.
4. **Sources.** Values from `envvar`, `auto_envvar_prefix`, `default_map` or the default never print the spelling warning and never use the alias hint.
   - If a deprecated spelling triggers a prompt (`prompt_required=False` and the value is omitted), the warning is printed. The source is then `PROMPT`, so errors use the normal hint.
5. **Help and introspection.** The following are identical to the same option declared without `deprecated_opts`:
   - `get_help_record`, `get_help_spec` and the help page;
   - the usage line, including usage lines in error messages;
   - `get_error_hint`;
   - `to_info_dict()`: `opts` and `secondary_opts` are unchanged, and no new key is added.

   Deprecated spellings are not included in the duplicate-opts `UserWarning` check of `get_params`.
6. **Shell completion.** `Command.shell_complete` never proposes deprecated spellings. Using one marks the option as given on the command line, so its primary names are no longer proposed unless `multiple=True`.
7. **Unknown options.** The "Did you mean" possibilities of `NoSuchOption` never include deprecated spellings. For example, `--outpt` suggests only `'--output'`.
8. **Help option.**
   - A name in `Context.help_option_names` that equals a deprecated spelling (either side) is dropped from the automatic help option, exactly as when a primary opt claims it. That name then parses as the alias.
   - The `Try '... --help' for help.` hint uses the remaining names.
   - If no names remain, there is no help option, as today.
9. **Groups:**
   - A deprecated spelling exists only in the command that declares it.
   - A group's alias given before the subcommand warns once, while the group is parsed.
   - A subcommand's alias given at group level raises `NoSuchOption` like any unknown option.
   - In chain mode all subcommands are parsed before any subcommand callback runs. All their spelling warnings therefore appear, in parse order, before any chained subcommand's callback output.
10. **Prefixes and normalization:**
    - A deprecated spelling with a new prefix character (`+O`) registers that prefix, as a primary opt does.
    - With `token_normalize_func`, deprecated spellings are normalized at registration and typed tokens are matched after normalization.
    - The warning and the hint name the alias and the replacement as declared.
    - Parser errors keep naming the matched spelling, for example `Option '--out' requires an argument.` and `Option '--out' does not take a value.`.
11. **Collisions.** A deprecated spelling that collides with another parameter's spelling is not detected. The parameter registered later wins, as with duplicate primary opts.

## Examples

```python
import click
from click.testing import CliRunner

@click.command()
@click.option("-o", "--output", type=int, deprecated_opts=["--out", "-O"])
def cli(output):
    click.echo(f"output={output}")

r = CliRunner().invoke(cli, ["--out", "3"])
print(r.output, end="")
```
```
DeprecationWarning: The option '--out' is deprecated, use '--output' instead.
output=3
```

```python
r = CliRunner().invoke(cli, ["-O", "x"])
print(r.exit_code)
print(r.output, end="")
```
```
2
DeprecationWarning: The option '-O' is deprecated, use '--output' instead.
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Invalid value for '-O' (deprecated alias of '--output'): 'x' is not a valid integer.
```

```python
@click.command()
@click.option("-o", "--output", multiple=True, deprecated_opts=["--out", "-O"])
def multi(output):
    click.echo(output)

r = CliRunner().invoke(multi, ["-O", "a", "--output", "b", "--out", "c", "-O", "d"])
print(r.output, end="")
```
```
DeprecationWarning: The option '-O' is deprecated, use '--output' instead.
DeprecationWarning: The option '--out' is deprecated, use '--output' instead.
('a', 'b', 'c', 'd')
```

```python
@click.command()
@click.option("--color/--no-color", default=True, deprecated_opts=["--colour/--no-colour"])
def paint(color):
    click.echo(f"color={color}")

r = CliRunner().invoke(paint, ["--no-colour"])
print(r.output, end="")
```
```
DeprecationWarning: The option '--no-colour' is deprecated, use '--no-color' instead.
color=False
```

## Compatibility

1. Code that does not pass `deprecated_opts` behaves exactly as before. Output, help text, error messages, signatures and `to_info_dict()` contents are all unchanged.
2. `to_info_dict()` never contains deprecated spellings in `opts` or `secondary_opts`, and gains no new key.
3. The internal option parser's `parse_args` still returns the `(opts, largs, order)` triple. Its `add_option` keeps accepting its current positional and keyword arguments.
4. The parser's order list contains the `Option` object for alias uses, so invocation-order callbacks and `is_eager` handling keep working.
5. The error hint for options used via primary spellings stays `'-o' / '--output'`, including the ` (env var: 'X')` suffix with `show_envvar`.
6. Feature-switch arbitration between several options sharing one name keeps working when one of them is reached via an alias.
7. The message `DeprecationWarning: The option '<name>' is deprecated.` and its trigger (a value not from the default or `default_map`) are unchanged.
8. `get_help_option_names` keeps its declaration order and its current dropping behaviour for options without aliases.
9. `NoSuchOption` suggestions for ordinary misspellings still include secondary opts such as `'--no-color'`.
10. The parser errors `Option {name!r} requires an argument.` and `Option {name!r} does not take a value.` keep their exact text.
11. With `ignore_unknown_options`, short-cluster recombination keeps working for unknown characters next to an alias short opt. For example, `-XO` with alias `-O` processes `-O` and leaves `-X` in the extra args.
12. Count options keep their default of `0`, and help still suppresses the default `x>=0` range.
13. `MissingParameter` messages are unchanged.
