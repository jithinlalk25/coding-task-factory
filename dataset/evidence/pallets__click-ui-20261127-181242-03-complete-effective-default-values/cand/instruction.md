# Offer a parameter's effective fallback value as the first completion item

## Background

When a user presses TAB to complete an option value, Click only shows what the type or a custom completion function suggests. It ignores the value the option would actually get if left alone. That value can come from an environment variable, from `default_map`, or from the parameter default. Showing it first, and labelling where it came from, saves typing and makes configured defaults visible. This feature is opt-in per command.

## Public interface

```python
class Command:
    def __init__(self, name, ..., deprecated: bool | str = False,
                 complete_defaults: bool = False) -> None: ...
    complete_defaults: bool  # instance attribute, stores the argument

class ParamType:
    def format_value(self, value: t.Any, param: Parameter | None,
                     ctx: Context | None) -> str | None: ...

class Choice(ParamType):        # overrides format_value
class BoolParamType(ParamType): # overrides format_value
class File(ParamType):          # overrides format_value
```

- `Group`, `CommandCollection`, `@click.command`, `@click.group`, `Group.command()` and `Group.group()` all accept `complete_defaults` and forward it to `Command.__init__`.
- `ParameterSource` is importable from `click` and from `click.core`.
- `CompletionItem` and `ShellComplete` are importable from `click.shell_completion`.

## Behaviour

1. **`ParamType.format_value` (base implementation).** Returns `None` when `value` is `None`. Otherwise it returns `str(value)`.

2. **`Choice.format_value`.** Returns `None` for `None`. Otherwise it returns `self.normalize_choice(value, ctx)`.

3. **`BoolParamType.format_value`.** Returns the following:
   - `"true"` for `True` and `"false"` for `False`.
   - For a `str`, it first converts the string with `BoolParamType.str_to_bool`, then returns `"true"` or `"false"`, or `None` if the string is not recognised.
   - `None` for `None` and for any other value.

4. **`File.format_value`.** Always returns `None`.

5. **When the default item is added.** The item is added by `ShellComplete.get_completions(args, incomplete)` when all of the following hold:
   - The object resolved to complete the incomplete value is a `Parameter` (an option value or an argument value).
   - The command that owns that parameter (`ctx.command` of the resolved completion context) has `complete_defaults` set to `True`.
   - The parameter has `multiple=False`, `nargs == 1` and `expose_value=True`.
   - `ctx.get_parameter_source(param.name)` is `ParameterSource.ENVIRONMENT`, `ParameterSource.DEFAULT_MAP` or `ParameterSource.DEFAULT`.
   - `ctx.params.get(param.name)` is not `None`.
   - `param.type.format_value(value, param, ctx)` returns a string `s`, and `s.startswith(incomplete)` is true. This check is case-sensitive.

6. **The value used.** The value is the converted value stored in `ctx.params` for the completion context, not the raw string. For example, env var `0080` for an `int` option renders as `"80"`.

7. **The default item.** It is `CompletionItem(s, type="plain", help=<label>, source=<source>)`:
   - `item.value` is `s`.
   - `item.type` is `"plain"`.
   - `item.source` is the `ParameterSource` member from rule 5.
   - `item.help` depends on the source:
     - `"default"` for `DEFAULT`.
     - `"configured default"` for `DEFAULT_MAP`.
     - `"from env var NAME"` for `ENVIRONMENT`, where `NAME` is chosen as follows:
       - If `envvar` is a string and its value is non-empty, `NAME` is that string.
       - If `envvar` is a sequence, `NAME` is the first listed variable with a non-empty value.
       - Otherwise (no explicit envvar, or all explicit ones empty), `NAME` is the auto-generated `f"{ctx.auto_envvar_prefix}_{param.name.upper()}"`.

8. **Result order and deduplication.** The result is the default item, followed by the items from `param.shell_complete(ctx, incomplete)` in their original order. From those items, any item with `type == "plain"` and `value == s` is removed. Strings returned by a custom `shell_complete` function are turned into `CompletionItem`s first, as today. Items of other types, such as the `"file"` or `"dir"` markers, are never removed.

9. **When no item is added.** If any condition in rule 5 fails, `get_completions` returns exactly what it returns today. No error is raised.

10. **Hidden options.** The `hidden` flag of an option does not affect value completion. A hidden option gets the default item like any other option.

11. **Shell output.** `ShellComplete.complete()` and every shell class format the default item exactly like other items. For example, Bash output is `plain,8080` and Zsh output is `plain\n8080\ndefault`.

## Interaction with existing features

1. **Precedence.** The item reflects Click's normal resolution order: env var, then `default_map`, then the parameter default.
   - With both an env var and a `default_map` entry set, the item is the env var value, with help `from env var NAME` and `item.source is ParameterSource.ENVIRONMENT`.
   - With only `default_map`, the help is `configured default` and the source is `DEFAULT_MAP`.
   - With only the Python default, the help is `default` and the source is `DEFAULT`.

2. **Value already given on the command line.** If the value came from the command line, its source is `COMMANDLINE` and no item is added. For example, `--port 1 --port <TAB>` adds nothing. A `PROMPT` source never occurs during completion because completion parsing is resilient.

3. **Choice.** The rendered value is `normalize_choice(value, ctx)`:
   - An enum default `Color.RED` renders as `RED`.
   - A `case_sensitive=False` default `"Foo"` renders as `foo`.
   - The default appears exactly once, at index 0. The remaining choices keep their relative order.

4. **Custom `shell_complete` functions.** Their results are deduplicated by rule 8, and the default item is placed first.

5. **`=` forms.** `--port=<TAB>` and `--port=80<TAB>` behave exactly like `--port <TAB>` and `--port 80<TAB>`.

6. **Scope of the setting.** Only the setting of the command that owns the parameter counts. It is not inherited.
   - A group with `complete_defaults=True` whose subcommand does not set it gives no default items for the subcommand's options.
   - A subcommand with `complete_defaults=True` under a group without it does get default items.
   - In chain mode, completing an option of a chained subcommand uses that subcommand's setting.
   - Nested `default_map` entries apply as in normal invocation. For example, `{"sub": {"port": 9}}` gives `9` for `sub --port`.
   - The auto envvar prefix is extended for subcommands, for example `CLI_SUB_PORT` when the root has `auto_envvar_prefix="CLI"`.

7. **Skipped parameters.** The following produce no item and no error:
   - parameters with `multiple=True`;
   - parameters with `nargs != 1`;
   - parameters with `expose_value=False`;
   - values that are `None`;
   - values that failed conversion during resilient parsing, such as an invalid env var;
   - `File` types.

8. **Surfaces that do not change.** The following behave exactly as before:
   - completing option names and subcommand names;
   - help pages and usage lines;
   - `Command.to_info_dict` and `Context.to_info_dict`;
   - commands with `complete_defaults=False`;
   - direct calls to `param.shell_complete(ctx, incomplete)`.

## Examples

All examples use this helper:

```python
import os
import click
from click.shell_completion import ShellComplete

def complete(cli, args, incomplete, **ctx_args):
    comp = ShellComplete(cli, ctx_args, "cli", "_CLI_COMPLETE")
    return [(i.value, i.help, i.source and i.source.name)
            for i in comp.get_completions(args, incomplete)]
```

**Example 1: parameter default and Choice**

```python
@click.command(complete_defaults=True)
@click.option("--port", type=int, default=8080)
@click.option("--color", type=click.Choice(["red", "green", "blue"]), default="green")
def cli(port, color): pass

print(complete(cli, ["--port"], ""))
print(complete(cli, ["--color"], ""))
print(complete(cli, ["--color"], "b"))
```

```
[('8080', 'default', 'DEFAULT')]
[('green', 'default', 'DEFAULT'), ('red', None, None), ('blue', None, None)]
[('blue', None, None)]
```

**Example 2: env var and default_map on a subcommand**

```python
@click.group()
def cli(): pass

@cli.command(complete_defaults=True)
@click.option("--port", type=int, default=8080)
def sub(port): pass

dm = {"sub": {"port": 9}}
print(complete(cli, ["sub", "--port"], "", auto_envvar_prefix="CLI", default_map=dm))
os.environ["CLI_SUB_PORT"] = "9000"
print(complete(cli, ["sub", "--port"], "", auto_envvar_prefix="CLI", default_map=dm))
```

```
[('9', 'configured default', 'DEFAULT_MAP')]
[('9000', 'from env var CLI_SUB_PORT', 'ENVIRONMENT')]
```

**Example 3: custom completion, with and without the setting**

```python
def names(ctx, param, incomplete):
    return ["alice", "bob"]

@click.command(complete_defaults=True)
@click.option("--user", default="bob", shell_complete=names)
def cli(user): pass

print(complete(cli, ["--user"], ""))
cli.complete_defaults = False
print(complete(cli, ["--user"], ""))
```

```
[('bob', 'default', 'DEFAULT'), ('alice', None, None)]
[('alice', None, None), ('bob', None, None)]
```

## Compatibility

1. Completion lists for commands that leave `complete_defaults` at `False` are byte-identical to before.
2. `Command.to_info_dict()` and `Context.to_info_dict()` do not gain a `complete_defaults` key or any other new key.
3. `Choice.shell_complete` called directly keeps returning only the normalized choices, filtered and ordered as today.
4. Option-name completion still skips non-multiple options whose source is `COMMANDLINE`, and still hides hidden options.
5. Resilient completion parsing never raises when an env var or `default_map` value fails conversion, whether or not `complete_defaults` is set.
6. `CompletionItem.__getattr__` keeps returning `None` for unknown attributes, so `item.source` is `None` on ordinary items.
7. Help pages and `[default: ...]` strings are unchanged. `format_value` is not used for help output or prompts.
8. Existing positional and keyword arguments of `Command`, `Group` and the decorators keep their meaning. `complete_defaults` is a new keyword argument placed after all existing ones.
