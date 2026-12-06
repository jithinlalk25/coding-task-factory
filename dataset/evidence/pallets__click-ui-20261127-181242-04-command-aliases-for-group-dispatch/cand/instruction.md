# Command aliases: extra command names that dispatch, list, complete and introspect consistently

## Background

Many CLIs accept short or alternative spellings for subcommands, such as `rm` for `remove` or `ls` for `list`. Today the only option is to register the same command object under several names. That duplicates rows in `--help`, changes usage lines and `default_map`/envvar keys depending on the spelling used, and clutters completion. This feature adds first-class aliases. They resolve to one canonical command name everywhere, while the exact spelling the user typed stays available.

## Public interface

```python
class Command:
    def __init__(self, name, ..., deprecated: bool | str = False,
                 aliases: cabc.Sequence[str] | None = None) -> None: ...
    aliases: tuple[str, ...]          # () by default

class Context:
    def __init__(self, command, ..., show_default: bool | None = None,
                 invoked_as: str | None = None) -> None: ...
    invoked_as: str | None            # None by default

# click.formatting
def join_command_names(name: str, aliases: cabc.Sequence[str]) -> str: ...
```

- `aliases` is a new last keyword parameter of `Command.__init__`. `Group`, `CommandCollection`, `@click.command`, `@click.group`, `Group.command` and `Group.group` accept it through their existing keyword forwarding.
- `invoked_as` is a new last keyword parameter of `Context.__init__`.
- `join_command_names` is importable from `click.formatting`.

## Behaviour

1. `Command.aliases` is always a tuple. `None` and empty sequences give `()`. Any other sequence is converted with `tuple(aliases)`, keeping the declared order.
2. Aliases are not registered names:
   - `Group.commands`, `Group.get_command` and `Group.list_commands` are unchanged and know nothing about aliases.
   - `Group.get_command(ctx, "rm")` returns `None`.
3. `Group.resolve_command(ctx, args)` resolves the first token in this order:
   1. Exact lookup of the raw token via `get_command`.
   2. If `ctx.token_normalize_func` is set, lookup of the normalized token via `get_command`.
   3. Alias lookup. Iterate `self.list_commands(ctx)` in order and call `get_command` for each name, skipping `None` results. Hidden commands are included. A command matches if any of its aliases equals the raw token, or, when `ctx.token_normalize_func` is set, if `normalize(alias) == normalize(raw_token)`. The first matching command wins.
   4. If nothing matches, apply the existing failure handling unchanged.
4. On an alias match, `resolve_command` returns `(canonical_name, command, args[1:])`. The canonical name is the registered name taken from `list_commands`, not `Command.name`. Return values for exact and normalized matches are unchanged.
5. Group dispatch, in both normal and chain mode, creates each subcommand context with:
   - `info_name` set to the name returned by `resolve_command`;
   - `invoked_as` set to the raw command-line token, before normalization. The token can be the canonical name, an alias, or an un-normalized spelling such as `RM`.
6. In non-chain mode, `ctx.invoked_subcommand` on the group context is the canonical name.
7. `join_command_names(name, aliases)` returns `name` when `aliases` is empty. Otherwise it returns `f"{name} ({', '.join(aliases)})"`. Example: `join_command_names("remove", ["rm", "del"]) == "remove (rm, del)"`.
8. `Command.to_info_dict(ctx)` adds the key `"aliases": list(self.aliases)` only when `self.aliases` is non-empty.

## Interaction with existing features

1. **token_normalize_func:** a registered name always wins over an equal alias of another command, because alias lookup runs only after the exact and normalized lookups fail.
2. **Usage and errors:** usage lines and error hints use the canonical name. For `@cli.command(aliases=["rm"]) def remove`:
   - `cli rm --help` prints `Usage: cli remove [OPTIONS]`.
   - A bad option after `cli rm` reports `Usage: cli remove [OPTIONS]` and `Try 'cli remove --help' for help.`.
3. **default_map and envvars:** the sub-context `info_name` is canonical, so:
   - `default_map={"remove": {"force": True}}` applies when the command is invoked as `rm`.
   - With `auto_envvar_prefix="CLI"`, the envvar for `--force` is `CLI_REMOVE_FORCE`, never `CLI_RM_FORCE`.
   - `get_parameter_source` reports `DEFAULT_MAP` or `ENVIRONMENT` exactly as it does for the canonical spelling.
4. **Chain mode:** every chained command may be given by alias.
   - Each sub-context gets the canonical `info_name` and its own `invoked_as`.
   - The parent's `invoked_subcommand` stays `"*"`.
   - The result callback receives the return values in command-line order.
5. **Hidden commands:** aliases of a `hidden=True` command are not shown in help or offered in completion, but `cli <alias>` still dispatches to it.
6. **Help listing:** `Group.format_commands` renders each visible row's first column as `join_command_names(name, cmd.aliases)`.
   - The short-help limit is `formatter.width - 6 - max(len(first_column))` over the rendered first columns.
   - Commands without aliases render exactly as before.
7. **NoSuchCommand:** unknown tokens raise `NoSuchCommand` with the same message as today. "Did you mean" suggestions come only from registered names (`possibilities=self.commands`). Aliases are never suggested.
8. **Shell completion of subcommand names:** for each visible command in `list_commands` order, Click yields:
   - `CompletionItem(name, help=cmd.get_short_help_str())` if the canonical name starts with the incomplete value;
   - then each alias that starts with the incomplete value, in declared order, as `CompletionItem(alias, help=cmd.get_short_help_str(), alias_of=name)`.

   An alias is offered even when its canonical name does not match. Canonical items have `alias_of` equal to `None`.

   Sibling-command completion inside chained groups follows the same rule. A canonical item is skipped when its name is among the subcommand tokens already given to the chained group (unchanged). An alias item is skipped when that alias string is among those tokens.

   Completion's context resolution resolves aliases the same way as dispatch: canonical `info_name`, raw token as `invoked_as`. For example, `cli rm --` completes options of `remove`.
9. **Other contexts:** `invoked_as` is `None` for contexts not created by group dispatch or completion resolution. This covers the root context, `ctx.invoke(cmd)`, `ctx.forward(cmd)` and the sub-contexts built by `Group.to_info_dict`.
10. **Introspection:**
    - `Group.to_info_dict()["commands"]` stays keyed by canonical names only.
    - `Context.to_info_dict()` gains no new key.
11. **Deprecation:** the deprecation warning for a deprecated command invoked through an alias still names `Command.name`.

## Examples

```python
import click
from click.testing import CliRunner
from click.shell_completion import ShellComplete

@click.group()
def cli():
    pass

@cli.command()
def list():
    """List items."""

@cli.command(aliases=["rm", "del"])
@click.option("--force", is_flag=True, help="Do not prompt.")
@click.pass_context
def remove(ctx, force):
    """Remove an item."""
    click.echo(f"{ctx.info_name} {ctx.invoked_as} {ctx.parent.invoked_subcommand} {force}")

r = CliRunner()
print(r.invoke(cli, ["rm"]).output, end="")
print(r.invoke(cli, ["del", "--force"]).output, end="")
print(r.invoke(cli, ["rm"], default_map={"remove": {"force": True}}).output, end="")
print(r.invoke(cli, ["rm"], auto_envvar_prefix="CLI", env={"CLI_REMOVE_FORCE": "1"}).output, end="")
```

Output:

```
remove rm remove False
remove del remove True
remove rm remove True
remove rm remove True
```

`r.invoke(cli, ["--help"]).output`:

```
Usage: cli [OPTIONS] COMMAND [ARGS]...

Options:
  --help  Show this message and exit.

Commands:
  list              List items.
  remove (rm, del)  Remove an item.
```

`r.invoke(cli, ["rm", "--help"]).output`:

```
Usage: cli remove [OPTIONS]

  Remove an item.

Options:
  --force  Do not prompt.
  --help   Show this message and exit.
```

`r.invoke(cli, ["rm", "--zzz"]).output` (exit code 2):

```
Usage: cli remove [OPTIONS]
Try 'cli remove --help' for help.

Error: No such option: --zzz
```

Completion:

```python
comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
[(i.value, i.alias_of) for i in comp.get_completions([], "")]
# [('list', None), ('remove', None), ('rm', 'remove'), ('del', 'remove')]
[(i.value, i.alias_of) for i in comp.get_completions([], "d")]
# [('del', 'remove')]
```

## Compatibility

1. Code that does not use `aliases` behaves exactly as before: same output, help text, error messages, signatures and `to_info_dict()` contents.
2. `Group.resolve_command` still returns `(None, None, args[1:])` for unknown names in resilient parsing mode. For option-looking unknown tokens it still re-parses `args` (so `cli --help` after a group argument works) before raising `NoSuchCommand`.
3. `NoSuchCommand` suggestions still use only registered names (`possibilities=self.commands`).
4. Help pages of groups whose commands have no aliases are byte-identical, including the short-help limit `formatter.width - 6 - max(len(name))`.
5. `Command.to_info_dict` adds no key for commands without aliases. `Context.to_info_dict` is unchanged.
6. Adding `invoked_as` to `Context` does not affect any existing constructor parameter, `context_settings` forwarding through `make_context`, or the derivation of `default_map` and `auto_envvar_prefix` from `info_name`.
7. `CommandCollection` still looks up commands on itself first, then on its sources in order. It still raises the nested-chain `RuntimeError` for groups found in sources of a chained collection.
8. Hidden commands stay out of help listings and completion. `token_normalize_func` lookup of registered names keeps working.
9. Chain-mode sibling completion still skips command names already given to the chained group.
