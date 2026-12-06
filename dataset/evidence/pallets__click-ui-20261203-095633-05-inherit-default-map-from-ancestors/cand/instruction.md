# Inherit parent `default_map` entries with `Context(inherit_default_map=...)`

## Background

`default_map` is nested by subcommand name. A value for `--verbose` set at the top of the map only applies to the root command. Every subcommand that declares the same option must repeat the value inside its own section. Configuration files often hold "global" settings that apply to every level. Today the only way to support that is to copy those settings into each section. This feature adds an opt-in setting: when a parameter's name is missing from a context's own `default_map`, Click falls back to the `default_map` entries of the ancestor contexts.

## Public interface

```python
class Context:
    def __init__(
        self,
        command, parent=None, info_name=None, obj=None, auto_envvar_prefix=None,
        default_map=None, terminal_width=None, max_content_width=None,
        resilient_parsing=False, allow_extra_args=None, allow_interspersed_args=None,
        ignore_unknown_options=None, help_option_names=None,
        token_normalize_func=None, color=None, show_default=None,
        inherit_default_map: bool | None = None,   # new, appended last
    ) -> None: ...

    inherit_default_map: bool                       # new attribute

    def lookup_default(self, name: str, call: bool = True) -> Any | None: ...  # signature unchanged
    def get_default_map_origin(self, name: str) -> Context | None: ...         # new

def pass_default_map_key(key: str) -> Callable[[Callable[..., R]], Callable[..., R]]: ...

class CliRunner:
    def __init__(
        self, charset="utf-8", env=None, echo_stdin=False,
        catch_exceptions=True, capture="sys",
        context_settings: Mapping[str, Any] | None = None,  # new, appended last
    ) -> None: ...

    context_settings: dict[str, Any]                # new attribute
```

You can import `pass_default_map_key` from `click` and from `click.decorators`. `CliRunner` stays in `click.testing`.

## Behaviour

1. **Setting.** `inherit_default_map` is accepted in three places:
   - a command's `context_settings`;
   - `Command.main(**extra)` and `Command.make_context(**extra)`;
   - the `Context` constructor.
   
   The value is resolved as follows:
   - If the value is `None`, the context copies `parent.inherit_default_map`.
   - If the value is `None` and there is no parent, the context gets `False`.
   - Any other value is stored as `bool(value)`.
   
   The attribute is always a `bool`.

2. **Which flag counts.** Only the flag of the context doing the lookup matters. The flags of its ancestors are never checked during the walk.

3. **`Context.lookup_default(name, call=True)`** resolves `name` in two steps.
   - **Own map first.** If the context's own `default_map` contains `name` with a value other than the internal unset sentinel, that value is used. This is exactly today's rule. It applies to any value, including `None`, `0`, `False`, `""` and Mapping values.
   - **Ancestor walk.** If the own map does not provide the name and `inherit_default_map` is `True`, Click visits `parent`, then `parent.parent`, and so on up to the root. It uses the first ancestor whose `default_map` is not `None` and contains `name` with a value that is:
     - not the unset sentinel, and
     - not an instance of `collections.abc.Mapping`.
     
     Mapping values are subcommand sections. They are skipped and the walk continues.
   - **Not found.** If no value is found, the method returns `None`.
   - **Callables.** With `call=True`, a callable value is called with no arguments and its result is returned. With `call=False`, the callable itself is returned.

4. **`Context.get_default_map_origin(name)`** returns the context whose `default_map` supplies the value under the rules of rule 3:
   - `self` when the own map provides the name;
   - the ancestor that supplies the value;
   - `None` when no context supplies it.
   
   When the flag is `False`, the result is either `self` or `None`.

5. **An inherited value counts as present, even when it is `None`.** The parameter's value is the inherited value and its source is `ParameterSource.DEFAULT_MAP`. The parameter's own `default` is not used. This applies to both options and arguments.

6. **`pass_default_map_key(key)`** returns a decorator.
   - The wrapped function calls `get_current_context().lookup_default(key)`.
   - It passes the result as the first positional argument, followed by the other arguments, through `ctx.invoke`. This matches how `pass_meta_key` works.
   - All rules of rule 3 apply: inheritance, a callable value is called, and a key found nowhere passes `None`.
   - The wrapper keeps the wrapped function's metadata, such as `__name__` and `__doc__`.

7. **`CliRunner(context_settings=...)`**
   - The setting is stored as a new dict on `CliRunner.context_settings`. The default is `{}`.
   - On every `invoke`, the runner's settings are merged with the per-call `**extra`. When both name the same key, the per-call keyword wins for that key. There is no deep merge: passing `default_map=` to `invoke` replaces the runner's `default_map` entirely.
   - The merged mapping is passed as the extras to `Command.main`.
   - `invoke` never modifies `runner.context_settings`.

## Interaction with existing features

1. **Sections and falsy values.** An own `default_map` key that is present always wins, even when its value is `None`, `0`, `False` or `""`. In that case ancestors are not consulted. An ancestor value that is a Mapping, such as the `{"sub": {...}}` section, is skipped.

2. **Precedence.** From highest to lowest:
   1. the command line;
   2. an environment variable (explicit `envvar` or `auto_envvar_prefix`);
   3. the context's own `default_map`;
   4. the nearest ancestor's `default_map`, then each further ancestor up to the root's `default_map`;
   5. the parameter's own `default`.
   
   When the flag is `False`, ancestors are never consulted.

3. **Help.** With `show_default` enabled, an inherited value is rendered in an option's help as `[default: <value>]`, exactly like an own `default_map` value. An inherited function, including a lambda, is not called when rendering help and shows as `[default: (dynamic)]`. When the value is needed for parsing, it is called with no arguments.

4. **Prompts.** An option with `prompt=True` whose value comes from an ancestor still prompts, as `default_map` values do today. The inherited value is offered as the prompt default. For example, `--name` with the inherited value `Ada` prompts `Name [Ada]: `. Accepting it with an empty line gives the value `Ada` with `ParameterSource.PROMPT`.

5. **Chain mode.** Each chained subcommand's context looks up inherited values in the chain group's context first, then in that context's ancestors. Every chained command whose flag is `True` sees the same ancestor values.

6. **`Context.invoke(other_cmd)` and `Context.forward`.**
   - The sub-context created for `other_cmd` inherits `inherit_default_map` from the invoking context. As today, `other_cmd.context_settings` are not applied to it.
   - Parameters not passed as keyword arguments are filled through the lookup of rule 3. The invoking context is the nearest ancestor.
   - An inherited `None` for a parameter with `nargs=1` and `multiple=False` is passed as `None`.

7. **Deprecated parameters.** A deprecated parameter whose value is inherited prints no `DeprecationWarning`, because its source is `DEFAULT_MAP`.

8. **Multi-value parameters.** An inherited `str` value for a parameter with `nargs != 1` is split with `self.type.split_envvar_value`, the same as an own `default_map` string. For example, `"a b"` with `nargs=2` becomes `("a", "b")`.

9. **Setting inheritance across levels.**
   - A subcommand whose `context_settings` contain `inherit_default_map=False` turns off the fallback for itself. It also turns it off for every descendant that does not set the key.
   - A deeper descendant that sets the key to `True` again walks all of its ancestors. This includes the context that turned the fallback off.

10. **Runner settings as main extras.** `CliRunner.context_settings` arrive as `main` extras. They therefore override the root command's own `context_settings`, but not a subcommand's `context_settings`.

## Examples

**Example 1: an inherited value and its source.**

```python
import click
from click.testing import CliRunner

@click.group(context_settings={"inherit_default_map": True})
@click.option("--verbose", is_flag=True)
def cli(verbose):
    pass

@cli.command()
@click.option("--verbose", is_flag=True)
@click.option("--name", default="world")
@click.pass_context
def greet(ctx, verbose, name):
    click.echo(f"verbose={verbose} name={name}")
    click.echo(ctx.get_parameter_source("verbose").name)
    click.echo(ctx.get_default_map_origin("verbose") is ctx.parent)

r = CliRunner().invoke(cli, ["greet"], default_map={"verbose": True, "greet": {"name": "Ada"}})
print(r.output, end="")
```

Output:

```
verbose=True name=Ada
DEFAULT_MAP
True
```

If `context_settings` is removed from `cli`, the output is `verbose=False name=Ada`, then `DEFAULT`, then `False`.

**Example 2: an inherited value in help.**

```python
@click.group(context_settings={"inherit_default_map": True, "show_default": True})
def cli():
    pass

@cli.command()
@click.option("--port", type=int, default=80, help="Port.")
def serve(port):
    click.echo(port)

print(CliRunner().invoke(cli, ["serve", "--help"], default_map={"port": 8080}).output, end="")
```

Output:

```
Usage: cli serve [OPTIONS]

Options:
  --port INTEGER  Port.  [default: 8080]
  --help          Show this message and exit.
```

**Example 3: `pass_default_map_key` with runner settings.**

```python
@click.group()
def cli():
    pass

@cli.command()
@click.pass_default_map_key("region")
def show(region):
    click.echo(f"region={region}")

runner = CliRunner(context_settings={"inherit_default_map": True, "default_map": {"region": "eu"}})
print(runner.invoke(cli, ["show"]).output, end="")
print(runner.invoke(cli, ["show"], inherit_default_map=False).output, end="")
```

Output:

```
region=eu
region=None
```

## Compatibility

1. Without the setting, behaviour is unchanged. A subcommand whose parent section lacks its name keeps `default_map` as `None`, and its parameters use their own defaults with `ParameterSource.DEFAULT`.
2. For the context's own `default_map`, `Context.lookup_default` behaves as before:
   - it returns `None` for a missing key;
   - it returns the callable itself when `call=False`.
3. An own `default_map` key holding `None` still counts as present. The parameter gets source `DEFAULT_MAP` and value `None`; it does not fall back to the parameter default.
4. `Context.to_info_dict()` does not gain an `inherit_default_map` key. Its contents are unchanged.
5. The existing positional parameter order of the `Context` constructor is unchanged. The new parameter is appended last. The existing parameters of `CliRunner.__init__` are also unchanged.
6. `CliRunner.invoke` still behaves as before:
   - it pops `prog_name` from the extras;
   - when `prog_name` is not given, it defaults to `cli.name` or `"root"`;
   - a runner without `context_settings` passes exactly the same extras to `main` as before.
7. Deprecated parameters fed from `default_map` still emit no `DeprecationWarning`.
8. A `str` `default_map` value for an option with `nargs > 1` is still split with `split_envvar_value`.
9. Help pages of commands that do not use the setting stay byte-identical, including `(dynamic)` for callable defaults.
