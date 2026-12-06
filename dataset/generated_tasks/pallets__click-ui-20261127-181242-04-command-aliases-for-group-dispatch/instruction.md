# Command aliases for subcommands

I want subcommands to have alternative spellings, such as `rm`/`del` for `remove`. Today I have to register the same command several times. That duplicates help rows, and usage lines, `default_map` keys and envvar names then change depending on the spelling used. Aliases should resolve to one canonical name everywhere, while the spelling the user actually typed stays available.

## Interface

```python
click.Command(name, ..., aliases: Sequence[str] | None = None)  # last kwarg; Group, CommandCollection, @command, @group, Group.command/.group forward it
Command.aliases: tuple[str, ...]
click.Context(command, ..., invoked_as: str | None = None)      # last kwarg
Context.invoked_as: str | None
from click.formatting import join_command_names  # (name, aliases) -> str
CompletionItem.alias_of  # canonical name, or None
```

## Rules

| Situation | Required behaviour |
|---|---|
| `aliases` value | Always a tuple in declared order. `None`, `[]`, `()` and omitted give `()`. |
| Registered names | `commands`, `get_command`, `list_commands` ignore aliases. `get_command(ctx, "rm")` is `None`. |
| `resolve_command` order | 1. Exact name. 2. Normalized name. 3. Aliases. Then existing failure handling. A registered name always beats an equal alias. |
| Alias lookup | Walk `list_commands(ctx)` in order and call `get_command`, skipping `None`. Hidden commands are included. The first match wins. With `token_normalize_func`, compare `normalize(alias) == normalize(token)`; otherwise compare exactly (`RM` ≠ `rm`). Also works for `CommandCollection` and lazy groups. |
| Alias match result | `(registered_name, cmd, args[1:])`. The name comes from `list_commands`, not `Command.name`. Exact and normalized results are unchanged. |
| Resilient parsing, unknown name | `(None, None, args[1:])`, as today. |
| Dispatch (normal and chain) | Sub-context `info_name` is the canonical name. `invoked_as` is the raw token (`remove`, `rm`, `RM`, `Del`). The parent's `invoked_subcommand` is canonical; in chain mode it stays `"*"`, and results arrive in command-line order. |
| Other contexts | `invoked_as` is `None` for the root context, `ctx.invoke`, `ctx.forward`, and contexts built by `Group.to_info_dict`. |
| Usage and errors | Always canonical: `Usage: cli remove [OPTIONS]` and `Try 'cli remove --help' for help.`. Output is identical to the canonical spelling, exit code 2. Nested paths are canonical (`cli subgroup leaf`). |
| `default_map` / envvars | Keyed by canonical name: `{"remove": {...}}` and `CLI_REMOVE_FORCE` (prefix `CLI_REMOVE`). `{"rm": ...}` and `CLI_RM_FORCE` are ignored. `get_parameter_source` gives the same result (`DEFAULT_MAP`/`ENVIRONMENT`) as the canonical spelling. |
| Help listing | Each row's first column is `join_command_names(name, aliases)`, e.g. `remove (rm, del)`. The short-help limit is `width - 6 - max(len(first column))`. Hidden commands and their aliases are not shown. Groups without aliases render byte-identically to today. |
| `join_command_names` | Returns `name` if there are no aliases, otherwise `"name (a, b)"`. |
| Unknown command | Output and exit code 2 are identical to an alias-free CLI. `NoSuchCommand` is raised. Suggestions come only from registered names, never aliases. |
| Completion of names | Per visible command in `list_commands` order: the canonical item (`alias_of=None`) if it matches the prefix, then each matching alias in declared order (`alias_of=name`). Alias items carry the same help as the command. An alias is offered even if its canonical name doesn't match. Hidden commands are excluded. |
| Completion through alias | `cli rm --` completes `remove`'s options. The context has the canonical `info_name` and the raw `invoked_as`. |
| Chain sibling completion | Skip a canonical item whose name was already given. Skip an alias item whose alias string was already given. |
| `to_info_dict` | A command adds `"aliases": [...]` (a list) only when it has aliases. `Group` `"commands"` stays keyed by canonical names. `Context.to_info_dict` gains no key. |
| Deprecated command via alias | The warning names `Command.name`: `DeprecationWarning: The command 'old-remove' is deprecated.` |
| Unchanged | `CommandCollection` lookup order (self, then sources) and its nested-chain `RuntimeError`. Option-like unknown tokens still re-parse group args (`cli foo --help` works). `context_settings` forwarding. |

## Example

```python
@click.group()
def cli(): pass

@cli.command("list")
def list_cmd():
    """List items."""

@cli.command(aliases=["rm", "del"])
def remove():
    """Remove an item."""
```

`cli --help` shows:

```
Commands:
  list              List items.
  remove (rm, del)  Remove an item.
```

Completion with an empty prefix yields `[('list', None), ('remove', None), ('rm', 'remove'), ('del', 'remove')]`. With prefix `d`, it yields `[('del', 'remove')]`.
