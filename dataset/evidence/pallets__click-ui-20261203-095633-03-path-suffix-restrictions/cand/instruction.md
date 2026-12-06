# Path(suffixes=...): restrict file suffixes consistently in validation, help and completion

## Background

CLIs often accept only certain kinds of files, such as configuration files ending in `.json` or `.yml`. Today each project writes its own callback for this check. That check runs after Click's existence checks, never appears in `--help`, and the shell offers every file during completion. This feature adds a declarative `suffixes` restriction to `click.Path`. The same restriction is applied when converting values, shown in help output and passed to shell completion.

## Public interface

```python
class click.Path(  # also click.types.Path
    exists: bool = False,
    file_okay: bool = True,
    dir_okay: bool = True,
    writable: bool = False,
    readable: bool = True,
    resolve_path: bool = False,
    allow_dash: bool = False,
    path_type: type | None = None,
    executable: bool = False,
    suffixes: collections.abc.Sequence[str] | None = None,  # new, last
)
Path.suffixes: tuple[str, ...]          # normalized, () when unrestricted

click.types.OptionHelpExtra             # gains optional key "suffixes": tuple[str, ...]
click.shell_completion.CompletionItem   # unchanged signature; `suffixes` passed as metadata kwarg
```

## Behaviour

1. **Normalization.**
   - Every entry that does not start with `"."` gets a `"."` prepended.
   - Order is preserved. Duplicates after normalization are removed, and the first occurrence is kept.
   - The result is stored as a tuple on `Path.suffixes`. For example, `Path(suffixes=["json", ".yml"]).suffixes == (".json", ".yml")`.
   - `None` or an empty sequence gives `()`, which means there is no restriction.
2. **Constructor errors.**
   - An empty-string entry raises `ValueError("Suffixes must be non-empty strings.")`.
   - Passing a single `str` instead of a sequence raises `TypeError`.
   - Non-empty `suffixes` together with `file_okay=False` raises `ValueError("'suffixes' requires 'file_okay=True'.")`.
3. **What is checked.** When `Path.suffixes` is non-empty, conversion checks the value as given, before any `resolve_path` processing.
   - The value is decoded with `os.fsdecode`.
   - Its final path component (`os.path.basename`) must end with one of the suffixes, using a case-sensitive `str.endswith`.
   - So `"a/b.tar.gz"` matches `".gz"` and `".tar.gz"`, `".json"` matches `".json"`, and `"x.JSON"` does not match `".json"`.
4. **Failure.** A failing value raises `click.BadParameter` with exactly this message:
   `File {filename!r} must end with one of: {suffixes}.`
   - `filename` is the full value as given, formatted with `click.format_filename`.
   - `suffixes` is the normalized tuple joined by `", "`.
   - The word is always `File`, whatever the type's `name` is.
   - Examples: `File 'notes.txt' must end with one of: .json, .yml.` and `File 'x.txt' must end with one of: .json.`
5. **Check order.**
   - The suffix check runs before the existence, file/directory and permission checks.
   - A value that does not exist is still checked, even when `exists=False`.

## Interaction with existing features

1. **Existence and permissions.** For any value that is not an existing directory, the suffix check runs first.
   - With `exists=True`, a missing `notes.txt` fails with `File 'notes.txt' must end with one of: .json, .yml.`, not with "does not exist".
   - An unreadable `x.txt` with `readable=True` also fails with the suffix message.
2. **Existing directories.** If the given value names an existing directory (it is `stat`ed as given, following symlinks), the suffix check is skipped and the existing rules apply.
   - With `dir_okay=True`, an existing directory `cfg.d` is accepted.
   - With `dir_okay=False`, it fails with the unchanged message `File 'cfg.d' is a directory.`
3. **allow_dash.** With `allow_dash=True` and `file_okay=True`, the value `-` (or `b"-"`) is accepted without a suffix check and returned unchanged, converted by `path_type`. Without `allow_dash`, `-` is suffix-checked like any other value.
4. **resolve_path and path_type.** The check uses the given name. The returned value is the resolved path when `resolve_path=True`, converted by `path_type`.
   - A symlink `link.json` pointing to `data.bin` is accepted, and the returned value is the resolved `data.bin` path. With `path_type=pathlib.Path`, it is a `pathlib.Path`.
   - A given `data.bin` that resolves to a `.json` target is rejected.
5. **Value sources.** The same check and message apply to `--cfg x.txt`, `--cfg=x.txt`, environment variables, `default_map` values and the parameter default.
   - On the command line the failure reads `Error: Invalid value for '--cfg': File 'x.txt' must end with one of: .json.` and exits with code 2.
   - With `multiple=True`, an environment-variable string is split on `os.pathsep` and each item is checked. On POSIX, `a.json:b.txt` fails with `File 'b.txt' must end with one of: .json.`
6. **Prompts.** A prompted value that fails prints `Error: File 'x.txt' must end with one of: .json.` and prompts again.
7. **Help with an invalid default.** Rendering `--help` never fails because of an invalid default.
8. **Option help extra.**
   - `Option.get_help_extra(ctx)` returns the key `"suffixes"` holding the normalized tuple when `option.type` is a `click.Path` instance (including subclasses) with non-empty `suffixes`.
   - `Option.get_help_record` renders the item as `suffixes: .json, .yml`. It comes after the env var, default and range items and before `required`, for example `[env var: APP_CFG; default: app.json; suffixes: .json, .yml; required]`.
   - Hidden options still return `None` from `get_help_record`.
9. **Argument help rows.** For an argument whose type is a `click.Path` with non-empty `suffixes`, `Argument.get_help_record` returns `(metavar, "<help>  [suffixes: .json]")`. The separator is two spaces. When `help` is unset, the description is `"[suffixes: .json]"`. The "Positional arguments" section is still shown only when at least one argument has `help`.
10. **Completion items.**
    - When restricted, `Path.shell_complete` returns `[CompletionItem(incomplete, type="file", suffixes=(".json", ".yml"))]`.
    - When unrestricted, the item is unchanged and `item.suffixes is None`.
    - A parameter's custom `shell_complete` callback still replaces type completion entirely.
11. **Per-shell `format_completion`.** These rules apply to any item whose `suffixes` attribute is non-empty. `S` denotes the suffixes joined by single spaces.
    - Bash: `file,<value>,<S>`. Example: `file,co,.json .yml`.
    - Fish: `file,<value>,<S>`. If `help` is set, it is followed by a tab and the help, escaped exactly as today.
    - Zsh and PowerShell: the three lines `<type>\n<value>\n<S>`. The third line replaces the help/`_` sentinel. The Zsh value is never colon-escaped for these items.
    - The completion source scripts are unchanged.
12. **Introspection.** `Path.to_info_dict()` includes `"suffixes": <normalized tuple>` only when the tuple is non-empty.

## Examples

```python
import click
from click.testing import CliRunner

@click.command()
@click.option("--cfg", type=click.Path(exists=True, suffixes=["json", ".yml"]))
def cli(cfg):
    click.echo(cfg)

print(cli.params[0].type.suffixes)
r = CliRunner().invoke(cli, ["--cfg", "notes.txt"])
print(r.exit_code)
print(r.output, end="")
```
```
('.json', '.yml')
2
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Invalid value for '--cfg': File 'notes.txt' must end with one of: .json, .yml.
```

```python
@click.command()
@click.option("--cfg", type=click.Path(suffixes=[".json", ".yml"]), default="app.json",
              show_default=True, envvar="APP_CFG", show_envvar=True, required=True,
              help="Config file.")
@click.argument("src", type=click.Path(suffixes=["json"]))
def cli2(cfg, src):
    pass

ctx = click.Context(cli2)
print(cli2.params[0].get_help_record(ctx))
print(cli2.params[1].get_help_record(ctx))
```
```
('--cfg PATH', 'Config file.  [env var: APP_CFG; default: app.json; suffixes: .json, .yml; required]')
('SRC', '[suffixes: .json]')
```

```python
from click.shell_completion import BashComplete, ZshComplete
(item,) = cli2.params[0].type.shell_complete(ctx, cli2.params[0], "co")
print(repr(BashComplete(cli2, {}, "cli2", "_CLI2_COMPLETE").format_completion(item)))
print(repr(ZshComplete(cli2, {}, "cli2", "_CLI2_COMPLETE").format_completion(item)))
```
```
'file,co,.json .yml'
'file\nco\n.json .yml'
```

## Compatibility

1. A `Path` without suffixes keeps the exact existing error messages and check order (`does not exist`, `is a file`, `is a directory`, `is not readable/writable/executable`).
2. `to_info_dict()` of an unrestricted `Path` is unchanged and contains only `exists`, `file_okay`, `dir_okay`, `writable`, `readable`, `allow_dash`, `param_type` and `name`. There is no `suffixes` key.
3. `File` and unrestricted `Path` completion still serialize as `file,<value>` (Bash/Fish, plus a tab and help on Fish when help is set) and `file\n<value>\n_` (Zsh/PowerShell).
4. `ZshComplete` still escapes colons in the value only when help is set, for ordinary plain items.
5. The help extra content and ordering for options whose type is not a restricted `Path` are unchanged. Examples are `[default: 1; x>=0]` and count options that hide their default range.
6. `Argument.get_help_record` still returns `(metavar, help or "")` for arguments without a restricted `Path` type. The "Positional arguments" section is still omitted when no argument has help.
7. `Path(path_type=bytes)` and `Path(path_type=pathlib.Path)` conversion, and `allow_dash` behaviour, are unchanged. Existing positional parameters of `Path` keep their order. `suffixes` is added last.
