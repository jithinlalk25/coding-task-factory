# Let subcommands fall back to parent `default_map` values

Our config files hold "global" settings such as `verbose` or `region`. Because `default_map` is nested by subcommand name, we must copy these settings into every subcommand section. We would like an opt-in setting where a missing key falls back to the ancestors' `default_map` entries. We would also like a way to pass `context_settings` to `CliRunner` once instead of on every call.

## Interface
```python
import click
from click.decorators import pass_default_map_key  # also click.pass_default_map_key
from click.testing import CliRunner

click.Context(command, ..., show_default=None, inherit_default_map=None)  # new param appended last
ctx.inherit_default_map            # always a bool
ctx.lookup_default(name, call=True)  # signature unchanged
ctx.get_default_map_origin(name)   # -> Context | None

@click.pass_default_map_key("region")
def show(region, ...): ...

CliRunner(charset="utf-8", env=None, echo_stdin=False, catch_exceptions=True,
          capture="sys", context_settings=None)  # new param appended last
runner.context_settings            # dict
```

## Rules
| Situation | Required behaviour |
|---|---|
| Where the setting is accepted | `context_settings`, `main(**extra)`, `make_context(**extra)`, and the `Context` constructor. |
| Value is `None` | Copy the parent's flag. With no parent, use `False`. Any other value is stored as `bool(value)`. |
| Whose flag counts | Only the flag of the context doing the lookup. Ancestor flags are ignored. |
| Own `default_map` has the key | That value wins, including `None`, `0`, `False`, `""` and Mapping values. The origin is `self`. |
| Key missing and flag `True` | Walk parent, grandparent, and so on up to the root. Skip contexts whose map is `None` and values that are Mappings (subcommand sections). The nearest match wins and its context is the origin. |
| Key found nowhere, or flag `False` with no own key | `lookup_default` returns `None`. `get_default_map_origin` returns `None`. |
| Value is callable | Call it when `call=True`. Return the callable itself when `call=False`. |
| Inherited value, including `None` | Used as the parameter value with source `DEFAULT_MAP` for both options and arguments. The parameter's own `default` is ignored. |
| Precedence | Command line > envvar (explicit or `auto_envvar_prefix`) > own map > nearest ancestor > … > root > parameter `default`. |
| Help with `show_default` | An inherited value shows as `[default: 8080]`. An inherited callable shows `[default: (dynamic)]` and is not called. It is called when parsing. |
| `prompt=True` option | Still prompts, offering the inherited value (e.g. `Name [Ada]: `). Accepting it with an empty line gives source `PROMPT`. |
| Chain mode | Chained commands look in the chain group's context first, then its ancestors. |
| `ctx.invoke(cmd)` / `ctx.forward(cmd)` | The new context takes the flag from the invoking context; `cmd.context_settings` are not applied. Missing params are filled by the lookup, with the invoking context as the nearest ancestor. An inherited `None` is passed as `None`. |
| Deprecated option with inherited value | No `DeprecationWarning`. |
| `nargs != 1` with an inherited `str` | Split like an own value, e.g. `"a b"` becomes `('a', 'b')`. |
| Subcommand sets `False` | Turns the fallback off for itself and for descendants that don't set the key. A deeper `True` walks all ancestors again, including the one that turned it off. |
| `pass_default_map_key(key)` | Passes `lookup_default(key)` as the first positional argument, followed by the other args and kwargs, through `ctx.invoke`. Keeps `__name__` and `__doc__`. |
| `CliRunner(context_settings=…)` | Stored as a new dict; the default is `{}`. Each `invoke` merges it with the per-call extras; the per-call key wins, with no deep merge. `runner.context_settings` is never mutated. |
| Runner settings | Passed to `main` as extras, so they override the root's `context_settings` but not a subcommand's. |
| Unchanged: setting not used | A subcommand without its section keeps `default_map` as `None` and uses source `DEFAULT`. Help output is identical to today. |
| Unchanged: own map | A missing key gives `None`. An own `None` counts as present (source `DEFAULT_MAP`). |
| Unchanged: `to_info_dict()` | Gains no new key. |
| Unchanged: signatures | Existing `Context` positional order and existing `CliRunner.__init__` params are unchanged. |
| Unchanged: `CliRunner.invoke` | `prog_name` is popped from the extras and defaults to `cli.name` or `"root"`. A runner without settings passes the same extras as before. |

## Example
```python
@click.group(context_settings={"inherit_default_map": True})
@click.option("--verbose", is_flag=True)
def cli(verbose): pass

@cli.command()
@click.option("--verbose", is_flag=True)
@click.option("--name", default="world")
@click.pass_context
def greet(ctx, verbose, name):
    click.echo(f"verbose={verbose} name={name}")
    click.echo(ctx.get_parameter_source("verbose").name)
    click.echo(ctx.get_default_map_origin("verbose") is ctx.parent)

CliRunner().invoke(cli, ["greet"], default_map={"verbose": True, "greet": {"name": "Ada"}})
```
Output: `verbose=True name=Ada`, `DEFAULT_MAP`, `True`.

Without the setting, the output is `verbose=False name=Ada`, `DEFAULT`, `False`.
