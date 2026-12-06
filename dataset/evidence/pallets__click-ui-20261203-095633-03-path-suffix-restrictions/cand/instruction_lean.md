# Add `suffixes=` to `click.Path` for validation, help and completion

My CLIs often accept only files of certain types, such as `.json` or `.yml` config files. Right now I write a callback for this check. It runs after Click's existence checks, it never shows up in `--help`, and shell completion offers every file. I'd like `click.Path` to accept a declarative suffix restriction that is applied the same way in conversion, help output and completion.

## Interface

```python
click.Path(exists=False, file_okay=True, dir_okay=True, writable=False, readable=True,
           resolve_path=False, allow_dash=False, path_type=None, executable=False,
           suffixes=None)            # new, last positional; also click.types.Path
Path.suffixes: tuple[str, ...]       # normalized; () = unrestricted
Option.get_help_extra(ctx)           # may include "suffixes": tuple
click.shell_completion.CompletionItem(value, type="file", help=None, suffixes=(...))
```

## Rules

| Situation | Required behaviour |
|---|---|
| Normalization | Prepend `.` to any entry that lacks one. Keep the order. Drop duplicates and keep the first one. Store the result as a tuple: `["json", ".json", "yml"]` → `(".json", ".yml")`. `None`, `[]` and `()` all give `()`. |
| Empty entry | `ValueError("Suffixes must be non-empty strings.")` |
| Single `str` passed | `TypeError` |
| Non-empty suffixes with `file_okay=False` | `ValueError("'suffixes' requires 'file_okay=True'.")`. Empty suffixes are allowed. |
| Matching | Bytes values are decoded. The final path component must end with a suffix, compared case-sensitively. `a/b.tar.gz` matches `.gz` and `.tar.gz`. `.json` matches `.json`. `x.JSON`, `json` and `dir.json/file.txt` do not match `.json`. |
| Failure | Raise `BadParameter` with the message `File '<name>' must end with one of: .json, .yml.` `<name>` is the full value as given, shown as a decoded string. For example, `b"a.txt"` gives `File 'a.txt' must end with one of: .json.` The word is always `File`, regardless of the type's `name` or other flags. |
| Order | The suffix check runs before the existence, file/dir and readable/writable checks, and also when `exists=False`. With `exists=True`, a missing `notes.txt` gets the suffix message. |
| Existing directory, including a symlink to one | Skip the suffix check. Accept it when `dir_okay=True`. When `dir_okay=False`, give `File 'cfg.d' is a directory.` |
| `allow_dash=True` | `-` and `b"-"` are returned unchanged without a suffix check, converted by `path_type`. Without `allow_dash`, `-` is checked: `File '-' must end with one of: .json.` |
| `resolve_path=True` | Check the given name, then return the resolved path, converted by `path_type`. A symlink `link.json` → `data.bin` is accepted. A symlink `data.bin` → `target.json` is rejected. |
| Command line, env var, `default_map`, default | Fail with exit code 2 and `Error: Invalid value for '--cfg': File 'x.txt' must end with one of: .json.` |
| `multiple=True` env var | Split on `os.pathsep` and check each item. `a.json:b.txt` fails on `'b.txt'`. Valid items give `('a.json', 'c.json')`. |
| Prompt | Print `Error: File 'x.txt' must end with one of: .json.` and prompt again. |
| `--help` with an invalid default | Still renders, e.g. `[default: x.txt; suffixes: .json]`. |
| Option help | Add `suffixes: .json, .yml` after env var, default and range, and before `required`. Example: `Config file.  [env var: APP_CFG; default: app.json; suffixes: .json, .yml; required]`. This also applies to `Path` subclasses. The key is absent when the type is unrestricted. Hidden options still return `None`. |
| Argument help | `("SRC", "Source file.  [suffixes: .json]")` with two spaces before the bracket. Without help: `("BARE", "[suffixes: .json, .yml]")`. The "Positional arguments" section still appears only if some argument has help. |
| `Path.shell_complete` | Restricted: one item of type `"file"` with `suffixes=(".json", ".yml")`. Unrestricted: `item.suffixes is None`. A custom `shell_complete` callback still replaces type completion (`plain` items, `suffixes is None`). |
| Bash format | `file,co,.json .yml`, ignoring help. |
| Fish format | `file,co,.json .yml`, plus `\t<help>` when help is set, escaped as today. For example, help `"a\nb\tc"` gives `file,co,.json .yml\ta\\nb c`. |
| Zsh and PowerShell format | `file\nco\n.json .yml`, ignoring help. Zsh never colon-escapes these items: `file\nc:o\n.json`. |
| Completion source scripts | Unchanged. |
| `to_info_dict()` | Include `"suffixes": (...)` only when the tuple is non-empty. |
| Unrestricted `Path` and `File` | All of these stay unchanged: the messages `Path/File/Directory '<x>' does not exist.`, `is a file.`, `is a directory.`, `is not readable/writable/executable.`; the info dict keys; the completion formats `file,co` and `file\nco\n_`; Zsh colon escaping only when help is set; help extras such as `[default: 1; x>=0]`; count options hiding their range; argument help `(metavar, help or "")`; `path_type` and `allow_dash` behaviour. |

## Example

```
$ cli --cfg notes.txt     # Path(exists=True, suffixes=["json", ".yml"])
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Invalid value for '--cfg': File 'notes.txt' must end with one of: .json, .yml.
```
