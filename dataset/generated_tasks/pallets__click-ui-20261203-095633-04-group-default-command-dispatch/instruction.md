# Add a default subcommand to `Group`

Many of my CLIs have one main action plus a few helpers. I want `tool alice` or `tool --fast` to act like `tool run alice` without overriding `resolve_command`, because that breaks help, usage lines, `default_map` and completion. Please add a first-class fallback subcommand that behaves the same at runtime, in help and in completion.

## Interface

```python
import click
click.Group(name=None, commands=None, invoke_without_command=False, no_args_is_help=None,
            subcommand_metavar=None, chain=False, result_callback=None,
            default_command: str | None = None, **kwargs)  # also click.group(default_command=...)
Group.default_command  # plain assignable attribute (also on CommandCollection)
Group.add_command(cmd, name=None, default=False)
Group.command(*args, default=False, **kwargs); Group.group(*args, default=False, **kwargs)
click.HelpFormatter.write_usage_alternative(prog, args="")
```

## Rules

A default is **resolvable** when `default_command` is set and `get_command` finds it, including through `CommandCollection` sources. An unresolvable default behaves exactly like no default, except for `no_args_is_help`.

| Situation | Required behaviour |
|---|---|
| Setting the default | `default_command` is stored unvalidated, so the command can be added later. `default=True` sets it to the registered name (`name or cmd.name`) and replaces any previous default. `default=False` leaves it unchanged. `default` is never passed to `cls`. |
| First token matches no command (non-chain) | The lookup order is exact name, then the `token_normalize_func` name, then the default. The default gets all remaining tokens and behaves as if the user typed the registered name: group callback first, `invoked_subcommand` is the registered name, and the result callback gets the default's return value. |
| `resolve_command` | Returns `(registered_name, default_cmd, args)` with `args` unchanged, including in resilient parsing. Without a resolvable default, or in chain mode, behaviour is unchanged (`NoSuchCommand`). |
| `no_args_is_help` | If not passed or `None`, it reads `False` while `default_command` is not `None`, evaluated on each read. Otherwise it reads `not invoke_without_command`. An explicit value is returned as-is, and `True` still shows help. |
| Empty args | The default runs with no args, regardless of `invoke_without_command`. With an unresolvable default you get `Error: Missing command.` and exit 2. |
| Unknown options | Options the group does not define are passed to the default in their original order, and group options are still consumed. An option unknown to both raises the default's `NoSuchOption` after the group callback has run (exit 2). |
| Chain groups | The default runs only when no command tokens remain: `invoked_subcommand` is `'*'` and the result callback gets a one-element list. Unknown tokens or options raise `NoSuchCommand` or `NoSuchOption` as today, and the default does not run. |
| Help rows | The row shows the short help + `" (default)"`, placed after `(DEPRECATED)`. If there is no short help it shows `(default)`. |
| Usage | A second line `write_usage_alternative(command_path, <default's usage pieces>)` appears in `--help`, `get_usage()` and group usage errors. The default's own help is unchanged. |
| `write_usage_alternative` | Output is identical to `write_usage(prog, args, prefix="   or: ")`. |
| Completion | The default's item help gets the same suffix (`(default)` alone if empty). Group items come first, followed by the items from completing `cli <registered_name> <incomplete>`, with duplicate values dropped. `cli --fast <TAB>` and `cli value <TAB>` complete inside the default. |
| Registered name differs from `cmd.name` | `info_name` is the registered name, e.g. `go`. That name drives the `default_map["go"]` lookup, the `TOOL_GO_*` envvars, and error usage `Usage: tool go [OPTIONS]`. |
| Nested default groups | Empty args descend through both groups without showing help. |
| `hidden=True` default | No help row, no `or:` line and no completion merge, but dispatch still works. |
| `to_info_dict()` | No new keys. |
| No default set | Everything stays as in 8.5.1: one usage line, unknown options raise at the group, `No such command` suggestions, chain behaviour, completion, and positional constructor parameters. |

## Example

```
$ cli --help
Usage: cli [OPTIONS] COMMAND [ARGS]...
   or: cli [OPTIONS] [NAME]

Options:
  --verbose
  --help     Show this message and exit.

Commands:
  run     Run the thing. (default)
  status  Show status.
$ cli --bogus        # exit 2
cli verbose=False
Usage: cli run [OPTIONS] [NAME]
Try 'cli run --help' for help.

Error: No such option: --bogus
```
