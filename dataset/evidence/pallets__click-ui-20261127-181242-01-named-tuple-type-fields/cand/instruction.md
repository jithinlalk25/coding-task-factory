# Named fields for `click.Tuple`: field metavars, labelled field errors and named-tuple values

## Background

`click.Tuple` is the standard way to accept a fixed group of differently typed values, such as `--size 3 4`. Today the user sees only an opaque metavar (`<INTEGER INTEGER>...` or `SIZE...`), and errors do not say which field was wrong. Code receives a plain tuple that has to be unpacked by position. This feature lets developers name each field. Click then uses those names in help, usage and error messages, and returns a named tuple.

## Public interface

```python
class Tuple(CompositeParamType):
    def __init__(
        self,
        types: Sequence[type | ParamType],
        names: Sequence[str] | None = None,
    ) -> None: ...
    names: tuple[str, ...] | None
    def get_metavar(self, param: Parameter, ctx: Context) -> str | None: ...

class BadParameter(UsageError):
    def __init__(
        self,
        message: str,
        ctx: Context | None = None,
        param: Parameter | None = None,
        param_hint: Sequence[str] | str | None = None,
        field_hint: str | None = None,
    ) -> None: ...
    field_hint: str | None
```

Both names are importable as `click.Tuple` / `click.types.Tuple` and `click.BadParameter` / `click.exceptions.BadParameter`. The signature of `MissingParameter` is unchanged.

## Behaviour

1. **Construction.**
   - `Tuple.names` is `None` when `names` is not given.
   - Otherwise `Tuple.names` is a `tuple` of the given strings, in order.
   - `ValueError` is raised at construction in each of these cases:
     - `len(names) != len(types)`.
     - A name repeats.
     - A name is not a `str`.
     - A name is not a valid identifier (`str.isidentifier()` is false).
     - A name is a Python keyword.
     - A name starts with `_`.
   - Only the exception type is prescribed. The message text is not.
2. **Converted value.**
   - A named `Tuple` converts to an instance of a named-tuple class with the type name `Tuple`.
   - That class is created once per `Tuple` instance, and every value it converts is an instance of the same class.
   - `value._fields == names` (as a tuple). The value is a `tuple` subclass and compares equal to the plain tuple of the same items, for example `size == (3, 4)` and `size.width == 3`.
3. **Metavar.**
   - `Tuple.get_metavar` returns the upper-cased names joined by single spaces, for example `WIDTH HEIGHT`. For an unnamed Tuple it returns `None`.
   - `Tuple.name` (for example `<integer integer>`) is unchanged by `names`.
4. **Field error labelling.**
   - Fields are converted left to right.
   - When an item type raises `BadParameter`, conversion stops. The same exception is re-raised with `field_hint` set to that field's upper-cased name; any previous value is replaced. The message text itself is unchanged.
   - Exceptions other than `BadParameter` propagate unchanged.
   - Unnamed Tuples never set `field_hint`.
5. **Count check.**
   - The count check runs before any field is converted.
   - The message `{len_type} values are required, but {len_value} was given.` (plural form `were given.`) is unchanged and never carries a field label.
6. **`BadParameter.format_message`.** When `field_hint` is a non-empty string, the output is:
   - `Invalid value for {param_hint} ({field_hint}): {message}` when a `param_hint` is set or can be derived from `param`.
   - `Invalid value ({field_hint}): {message}` otherwise.
   - When `field_hint` is `None` or empty, the output is exactly as before.
7. **`MissingParameter`** output is unchanged. Its `field_hint` attribute is `None`.

## Interaction with existing features

1. **Option metavar.**
   - `type=click.Tuple([int, int], names=["width", "height"])` renders the help row spec as `--size WIDTH HEIGHT`, with no trailing `...`. This also holds with `multiple=True`.
   - An unnamed Tuple keeps `--size <INTEGER INTEGER>...`.
2. **Argument metavar.**
   - A required argument with a named Tuple renders as `WIDTH HEIGHT`. A non-required argument (one with a default) renders as `[WIDTH HEIGHT]`. No `...` is added.
   - A deprecated argument appends `!` inside the brackets, giving `[WIDTH HEIGHT!]`.
   - This metavar is used in three places: the usage line, the "Positional arguments" section and the error hint (`'WIDTH HEIGHT'`).
   - `Argument.human_readable_name` is unchanged (`SIZE`).
3. **Explicit `metavar=`.** It is used verbatim on every surface (help row, usage line, argument error hint), whether or not names are given.
4. **Nested usage.** A parent group's named-Tuple argument appears as `WIDTH HEIGHT` in a subcommand's usage line through `Context.command_path`.
5. **Error output.** The field label follows the complete param hint:
   - Option: `Invalid value for '--size' (HEIGHT): 'x' is not a valid integer.`
   - Argument: `Invalid value for 'WIDTH HEIGHT' (HEIGHT): 'x' is not a valid integer.`
   - Option with `show_envvar=True, envvar="SIZE"`: `Invalid value for '--size' (env var: 'SIZE') (HEIGHT): 'x' is not a valid integer.`
6. **Value sources.** Every source below produces the named tuple, and failures from every source carry the same field label:
   - the command line;
   - an envvar (whitespace-split);
   - `default_map` (a string, which is split, or a list);
   - the parameter default (a tuple or list);
   - defaults filled in by `Context.invoke`.
   An envvar holding one item raises the unlabelled `2 values are required, but 1 was given.`
7. **`multiple=True`.** Each occurrence becomes its own named tuple, so the value is a tuple of named tuples. A field failure in any occurrence is labelled with that field's name.
8. **Callbacks.**
   - Parameter callbacks receive the named tuple.
   - A `BadParameter` raised by a callback has no field label unless the callback passes `field_hint` itself.
   - A user-constructed `BadParameter(msg, field_hint="X")` renders ` (X)` after the hint, and `.field_hint == "X"`.
9. **Help default display (`show_default`).** These rules apply to a named Tuple option; the item text is `str(item)`.

   | Case | Rendered as |
   |---|---|
   | Non-multiple default that is a list/tuple of exactly arity items, e.g. `(1, 2)` | `default: width=1, height=2` |
   | `multiple=True` default whose every element is a list/tuple of exactly arity items, e.g. `[(1, 2), (3, 4)]` | `default: (width=1, height=2), (width=3, height=4)` |
   | Any other default value | Existing rendering |
   | String `show_default` | Shown verbatim in parentheses, as before |

10. **Introspection.**
    - `Tuple.to_info_dict()` adds `"names": [...]` (a list) only when names were given.
    - Unnamed Tuples return exactly the existing dict.

## Examples

**1. Value and help**

```python
import click
from click.testing import CliRunner

@click.command()
@click.option("--size", type=click.Tuple([int, int], names=["width", "height"]),
              default=(1, 2), show_default=True)
def cli(size):
    click.echo(f"{size.width} {size.height} {size._fields} {size == (3, 4)}")

r = CliRunner()
print(r.invoke(cli, ["--size", "3", "4"]).output, end="")
print(r.invoke(cli, ["--help"]).output, end="")
```

```
3 4 ('width', 'height') True
Usage: cli [OPTIONS]

Options:
  --size WIDTH HEIGHT  [default: width=1, height=2]
  --help               Show this message and exit.
```

`r.invoke(cli, ["--size", "3", "x"])` exits with code 2 and prints:

```
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Invalid value for '--size' (HEIGHT): 'x' is not a valid integer.
```

**2. Arguments and nested usage**

```python
@click.group()
@click.argument("size", type=click.Tuple([int, int], names=["width", "height"]))
def cli(size):
    pass

@cli.command()
def sub():
    pass
```

`r.invoke(cli, ["3", "4", "sub", "--help"]).output`:

```
Usage: cli WIDTH HEIGHT sub [OPTIONS]

Options:
  --help  Show this message and exit.
```

`r.invoke(cli, ["3", "x", "sub"])` exits with code 2 and prints:

```
Usage: cli [OPTIONS] WIDTH HEIGHT COMMAND [ARGS]...
Try 'cli --help' for help.

Error: Invalid value for 'WIDTH HEIGHT' (HEIGHT): 'x' is not a valid integer.
```

**3. Direct API**

```python
t = click.Tuple([int, str], names=["count", "label"])
assert t.to_info_dict() == {
    "types": [{"param_type": "Int", "name": "integer"},
              {"param_type": "String", "name": "text"}],
    "param_type": "Tuple", "name": "<integer text>", "names": ["count", "label"],
}
try:
    t.convert(["x", "a"], None, None)
except click.BadParameter as e:
    assert e.field_hint == "COUNT"
    assert e.format_message() == "Invalid value (COUNT): 'x' is not a valid integer."
assert click.BadParameter("bad", param_hint="'--x'", field_hint="Y").format_message() \
    == "Invalid value for '--x' (Y): bad"
```

## Compatibility

1. Unnamed Tuple options keep the metavar `<INTEGER INTEGER>...`. Unnamed Tuple arguments keep `NAME...`, for example `SIZE...`, or `[SIZE]...` when optional.
2. Unnamed Tuple conversion returns a plain tuple (`type(value) is tuple`).
3. `BadParameter` without `field_hint` formats exactly as `Invalid value for {param_hint}: {message}` or `Invalid value: {message}`, including the show_envvar hint. Existing positional and keyword constructor calls keep working.
4. The count error `{len_type} values are required, but {len_value} was given.` is unchanged and unlabelled.
5. `Tuple.to_info_dict()` for unnamed Tuples has no new key.
6. Help defaults of unnamed tuple options still render as `1, 2`. Multiple tuple defaults keep their current form, for example `(1, 2), (3, 4)`.
7. `Choice` and `DateTime` argument metavars keep their existing bracket handling (`{a|b}` / `[a|b]`, never doubled).
8. An explicit `metavar=` is returned verbatim for options and arguments. An option with `nargs>1` and a non-Tuple type still gets `...`, for example `INTEGER...`.
9. `MissingParameter` messages for required tuple parameters are unchanged.
10. Python tuple literals used as `type=` still create an unnamed `Tuple`.
