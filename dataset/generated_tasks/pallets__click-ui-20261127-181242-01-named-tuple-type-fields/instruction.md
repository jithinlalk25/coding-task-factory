# Let `click.Tuple` name its fields

Today `--size 3 4` shows an opaque `<INTEGER INTEGER>...` in help. A bad value doesn't say which field was wrong, and my code has to unpack a plain tuple by position. I'd like to name each field, have Click use those names in help, usage and errors, and get a named tuple back.

## Interface

```python
click.Tuple(types, names: Sequence[str] | None = None)  # also click.types.Tuple
Tuple.names                       # tuple[str, ...] | None
Tuple.get_metavar(param, ctx)     # str | None

click.BadParameter(message, ctx=None, param=None, param_hint=None, field_hint=None)
BadParameter.field_hint           # str | None; also click.exceptions.BadParameter
```

## Rules

| Situation | Required behaviour |
|---|---|
| `names` omitted, or `type=(int, int)` literal | `.names is None`. Value is a plain `tuple`. Everything behaves exactly as today. |
| `names` given | `.names` is a `tuple` of the strings, in order. |
| Invalid names | Raise `ValueError` if the length differs from `types`, a name is duplicated, not a `str`, not an identifier, a keyword (`class`, `None`), or starts with `_`. |
| Converted value | Instance of a named-tuple class whose type name is `Tuple`. It is a `tuple` subclass, `_fields == names`, `== (3, 4)`, and supports `.width`. There is one class per `Tuple` instance, also when called via `t(value)`. |
| `get_metavar` | Upper-cased names joined by spaces (`COUNT LABEL`). Returns `None` when unnamed. `.name` is unchanged (`<integer integer>`). |
| Field conversion fails with `BadParameter` | Fields convert left to right and stop at the first failure. Re-raise the same exception object with `field_hint` set to the upper-cased field name, overwriting any existing hint. The message is unchanged. |
| Field conversion raises another exception | It propagates untouched. Unnamed Tuples never set `field_hint`. |
| Wrong item count | Checked before converting any field. The error is unlabelled: `2 values are required, but 3 were given.` / `... but 1 was given.` |
| `format_message` with a non-empty `field_hint` | `Invalid value for '--x' (Y): bad` (with an explicit, list `'--a' / '--b'`, or param-derived hint), otherwise `Invalid value (Y): bad`. A `None` or `""` hint gives today's output. |
| `MissingParameter` | `field_hint is None`. The message is unchanged (`Missing option '--size'.`). |
| Option help | `--size WIDTH HEIGHT` with no `...`, also with `multiple=True`. Unnamed stays `<INTEGER INTEGER>...`. |
| Argument metavar | `WIDTH HEIGHT` when required, `[WIDTH HEIGHT]` with a default, `[WIDTH HEIGHT!]` when deprecated, never `...`. It is used in the usage line, the "Positional arguments" section, the error hint `'WIDTH HEIGHT'`, and the parent part of a subcommand's usage. `human_readable_name` stays `SIZE`. |
| Explicit `metavar="DIMS"` | Used verbatim everywhere, e.g. `Invalid value for 'DIMS' (HEIGHT): ...`. |
| `show_envvar=True, envvar="SIZE"` | `Invalid value for '--size' (env var: 'SIZE') (HEIGHT): 'x' is not a valid integer.` |
| Value sources | Command line, envvar (whitespace-split), `default_map` (string or list), default (tuple, list, or strings) and `ctx.invoke` defaults all yield the named tuple. Failures from any source carry the label and exit with code 2. |
| `multiple=True` | The value is a tuple of named tuples. A bad field in any occurrence is labelled. |
| Callbacks | They receive the named tuple. A callback's `BadParameter` is unlabelled unless the callback passes `field_hint` itself (`Invalid value for '--size' (X): too big`). |
| `show_default` on a named Tuple | `(1, 2)` or `[1, 2]` → `[default: width=1, height=2]`. A multiple default where every item has full arity → `[default: (width=1, height=2), (width=3, height=4)]`. Anything else renders as today (`[default: 1, 2, 3]`, `[default: (1, 2), (3,)]`, `[default: (dynamic)]`). A string `show_default` → `[default: (computed)]`. |
| `to_info_dict()` | Adds `"names": [...]` (a list) only when names are given. |
| Unchanged | Unnamed args `SIZE...` / `[SIZE]...`. Unnamed defaults `1, 2` / `(1, 2), (3, 4)`. Choice `{a\|b}` / `[a\|b]`. DateTime `[%Y-%m-%d]`. `nargs=2` int option `INTEGER...`. |

## Example

```python
@click.command()
@click.option("--size", type=click.Tuple([int, int], names=["width", "height"]),
              default=(1, 2), show_default=True)
def cli(size): ...
```

`--help` shows `  --size WIDTH HEIGHT  [default: width=1, height=2]`. Running `--size 3 x` exits with code 2:

```
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Invalid value for '--size' (HEIGHT): 'x' is not a valid integer.
```
