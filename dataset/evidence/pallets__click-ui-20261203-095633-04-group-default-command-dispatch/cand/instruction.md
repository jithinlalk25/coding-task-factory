# Add `default_command` to `Group`: a fallback subcommand

## Background

Many CLIs have one primary action and a few auxiliary subcommands. Users want to type `tool alice` or `tool --fast` instead of `tool run alice`. Click has no supported way to name a fallback subcommand today. Workarounds that override `resolve_command` break help output, usage lines, `default_map` lookups and shell completion. This change adds a first-class default subcommand to `Group` that behaves the same at runtime, in help and in completion.

## Public interface

```python
class Group(Command):
    def __init__(self, name=None, commands=None, invoke_without_command=False,
                 no_args_is_help=None, subcommand_metavar=None, chain=False,
                 result_callback=None, default_command: str | None = None,
                 **kwargs): ...
    default_command: str | None   # plain, assignable attribute

    def add_command(self, cmd: Command, name: str | None = None,
                    default: bool = False) -> None: ...
    def command(self, *args, default: bool = False, **kwargs): ...
    def group(self, *args, default: bool = False, **kwargs): ...

class HelpFormatter:
    def write_usage_alternative(self, prog: str, args: str = "") -> None: ...
```

- `click.Group` and `click.HelpFormatter` are importable from `click`.
- `@click.group(default_command="run")` forwards the argument to `Group`.

## Behaviour

Terms used below:
- The **registered name** is the value of `default_command`.
- The group has a **resolvable default** when `default_command is not None` and `group.get_command(ctx, default_command)` returns a command.
- A group whose `default_command` is set but not resolvable behaves exactly like a group without a default. The only exception is rule 4.

1. **Registration.**
   - `default_command` is stored unvalidated. The command may be added later.
   - `add_command(cmd, name, default=True)` registers the command as before. It then sets `default_command` to the name it was registered under (`name or cmd.name`), replacing any previous default.
   - `default=False` leaves `default_command` untouched.
   - `Group.command(default=True)` and `Group.group(default=True)` do the same for the created command. `default` is never forwarded to the command class.

2. **Dispatch (non-chain).** Look at the first token left after the group parses its own parameters.
   - If it names a command, directly or after `token_normalize_func`, that command runs as before.
   - Otherwise the default runs and receives **all** remaining tokens, including the unmatched first one.
   - The result is identical to the user having typed the registered name before those tokens. The group callback runs first, `ctx.invoked_subcommand` is the registered name, and the result callback receives the default's return value.

3. **`resolve_command`.** For a non-chain group with a resolvable default, `Group.resolve_command(ctx, args)` returns `(registered_name, default_cmd, args)` with `args` unchanged whenever both lookups of `args[0]` fail. This includes resilient parsing. Otherwise it is unchanged.

4. **`no_args_is_help`.**
   - If `no_args_is_help` was not passed (or was `None`), reading `Group.no_args_is_help` returns `False` while `default_command is not None`. Otherwise it returns `not invoke_without_command`, computed at construction as before.
   - This is evaluated when read, so it also covers a default set later via `default=True` or by assigning `default_command`.
   - An explicitly passed or assigned value is returned as-is. `no_args_is_help=True` still shows the help page for empty args.

5. **Empty command position (non-chain).** With a resolvable default and no remaining tokens, the group callback runs with `ctx.invoked_subcommand` equal to the registered name. The default is then invoked with no arguments, as in rule 2. This happens regardless of `invoke_without_command`.

6. **Unknown options (non-chain).**
   - With a resolvable default, option tokens the group does not define are kept, in their original order, and passed to the default. Options the group defines are still consumed by the group.
   - An option unknown to both raises the default command's `NoSuchOption` (message `No such option: --bogus`, usage `Usage: cli run [OPTIONS] ...`, exit code 2). The group callback has already run at that point.

7. **Chain mode.**
   - The default is used only when no command tokens remain at all. It is invoked once, `ctx.invoked_subcommand` is `'*'`, and the result callback receives a one-element list.
   - An unknown token still raises `NoSuchCommand`, and an unknown option still raises `NoSuchOption`, exactly as today. Unknown options are not passed through.

8. **Help listing.**
   - In the group's `Commands` section, the default's row text is its usual short help followed by `" (default)"`. This comes after any `(DEPRECATED)` label.
   - If the short help is empty, the row text is exactly `(default)`.
   - A hidden default has no row.

9. **Usage.**
   - When the group has a resolvable, non-hidden default, `Group.format_usage` writes the normal usage line. It then writes `formatter.write_usage_alternative(ctx.command_path, " ".join(pieces))`, where `pieces` is the default's `collect_usage_pieces` evaluated in a sub-context whose `info_name` is the registered name.
   - The second line therefore appears in the group's `--help` page, in `get_usage()`, and in every usage error raised in the group's context.
   - The default command's own help and usage are unaffected.

10. **`write_usage_alternative(prog, args="")`** writes exactly what `write_usage(prog, args, prefix="   or: ")` writes, with the same wrapping rules. In English the result is, for example, `   or: cli [OPTIONS] NAME`.

11. **Shell completion.**
    - The default's `CompletionItem` keeps its value (the registered name). Its `help` is `get_short_help_str()` followed by `" (default)"`, or exactly `(default)` when the short help is empty.
    - When `Group.shell_complete` runs for a group with a resolvable, non-hidden default (command names or option names), the group's items come first. They are followed by the items that completing the same incomplete value as `cli <registered_name> <incomplete>` would produce, that is, completion in a resilient sub-context of the default with no args. Items whose `value` already appeared are dropped.
    - Because completion follows rule 2, `cli --run-opt <TAB>` and `cli somevalue <TAB>` complete inside the default command.

## Interaction with existing features

1. `token_normalize_func`: the exact lookup is tried first, then the normalized lookup, and only then the default. The default always runs under its registered name.
2. Sub-context identity: the default's context `info_name` is the registered name. For example, `add_command(cmd, "go", default=True)` with `cmd.name == "run"` gives `info_name` `go`. The default therefore reads `default_map["go"]`, uses the auto envvar prefix `<PREFIX>_GO`, and its errors show `cli go`.
3. Nested defaults: if the default is a `Group` with its own default, an empty invocation descends through both. The intermediate group's help page is not shown.
4. `hidden=True` on the default removes the help row, the `or:` line and the completion merge. Dispatch still uses it.
5. `CommandCollection`: a default found through a source via `get_command` is resolvable.
6. `Group.to_info_dict` and `Context.to_info_dict` gain no key, with or without a default.

## Examples

```python
import click
from click.testing import CliRunner
from click.shell_completion import ShellComplete

def names(ctx, param, incomplete):
    return [n for n in ("alice", "bob") if n.startswith(incomplete)]

@click.group(default_command="run")
@click.option("--verbose", is_flag=True)
def cli(verbose):
    click.echo(f"cli verbose={verbose}")

@cli.command()
@click.option("--fast", is_flag=True)
@click.argument("name", required=False, shell_complete=names)
def run(fast, name):
    """Run the thing."""
    click.echo(f"run fast={fast} name={name}")

@cli.command()
def status():
    """Show status."""
    click.echo("status")

r = CliRunner()
```

Dispatch:

```
>>> r.invoke(cli, []).output
'cli verbose=False\nrun fast=False name=None\n'
>>> r.invoke(cli, ["--verbose", "--fast", "alice"]).output
'cli verbose=True\nrun fast=True name=alice\n'
>>> r.invoke(cli, ["status"]).output
'cli verbose=False\nstatus\n'
>>> res = r.invoke(cli, ["--bogus"]); res.exit_code
2
>>> res.output
"cli verbose=False\nUsage: cli run [OPTIONS] [NAME]\nTry 'cli run --help' for help.\n\nError: No such option: --bogus\n"
```

Output of `r.invoke(cli, ["--help"]).output`:

```
Usage: cli [OPTIONS] COMMAND [ARGS]...
   or: cli [OPTIONS] [NAME]

Options:
  --verbose
  --help     Show this message and exit.

Commands:
  run     Run the thing. (default)
  status  Show status.
```

Completion:

```
>>> comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
>>> [(i.value, i.help) for i in comp.get_completions([], "")]
[('run', 'Run the thing. (default)'), ('status', 'Show status.'), ('alice', None), ('bob', None)]
>>> [i.value for i in comp.get_completions([], "--")]
['--verbose', '--help', '--fast']
>>> [i.value for i in comp.get_completions(["--fast"], "")]
['alice', 'bob']
```

Registered name differing from `cmd.name`:

```python
@click.group()
def tool():
    pass

@click.command("run")
@click.option("--level", default="low")
@click.pass_context
def run_cmd(ctx, level):
    click.echo(f"{ctx.info_name} {ctx.command_path} {level}")

tool.add_command(run_cmd, "go", default=True)
```

```
>>> tool.default_command
'go'
>>> r.invoke(tool, [], default_map={"go": {"level": "high"}}).output
'go tool go high\n'
>>> r.invoke(tool, [], auto_envvar_prefix="TOOL", env={"TOOL_GO_LEVEL": "mid"}).output
'go tool go mid\n'
```

## Compatibility

Groups whose `default_command` is `None` behave exactly as in 8.5.1:

1. With `invoke_without_command=False` and an explicit `no_args_is_help=False`, empty args fail with `Missing command.`
2. With `no_args_is_help` not passed, empty args show the help page, because it defaults to `not invoke_without_command`.
3. Unknown option tokens before the command raise `NoSuchOption` at the group level. They are never ignored.
4. `NoSuchCommand` messages, including close-match suggestions, are unchanged.
5. Usage output and full help pages keep a single usage line. `Commands` rows are unchanged.
6. `Group.command(**kwargs)` and `Group.group(**kwargs)` forward every other keyword to the command class. `default` is never forwarded, so `Command.__init__` never receives it.
7. Chain groups resolve each command in turn as before and terminate on leftover tokens.
8. `to_info_dict()` output is unchanged.
9. Shell completion items keep the same values, order and help text.
10. All existing positional parameters of `Group.__init__`, `add_command`, `command` and `group` keep their positions and defaults.
