import os
import tempfile

import click
from click.testing import CliRunner
from click.shell_completion import ShellComplete
from click.exceptions import NoSuchCommand, UsageError


def make_cli(**kw):
    @click.group(**kw)
    @click.option("--verbose", is_flag=True)
    @click.pass_context
    def cli(ctx, verbose):
        click.echo(f"cli verbose={verbose} sub={ctx.invoked_subcommand}")

    @cli.command()
    @click.argument("name", required=False)
    @click.option("--fast", is_flag=True)
    def run(name, fast):
        """Run the thing."""
        click.echo(f"run name={name} fast={fast}")
        return f"ran:{name}"

    @cli.command()
    def status():
        """Show status."""
        click.echo("status")
        return "st"

    return cli


def make_chain(**kw):
    @click.group(chain=True, **kw)
    @click.pass_context
    def cli(ctx):
        click.echo(f"cli sub={ctx.invoked_subcommand}")

    @cli.command()
    @click.option("--n", default=1)
    def a(n):
        """Do a."""
        click.echo(f"a n={n}")
        return "A"

    @cli.command()
    def b():
        """Do b."""
        click.echo("b")
        return "B"

    @cli.result_callback()
    def rc(value):
        click.echo(f"rc={value!r}")

    return cli


def run_cli(cli, args, **kw):
    r = CliRunner().invoke(cli, args, **kw)
    return (r.exit_code, r.output)


def complete(cli, args, incomplete):
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return [(i.value, i.help) for i in comp.get_completions(list(args), incomplete)]


# No default set: help shows one usage line and plain command rows
def s_help_no_default():
    return run_cli(make_cli(), ["--help"])


# No default set: unknown options raise at the group
def s_unknown_option_group():
    return run_cli(make_cli(), ["--bogus"])


# No default set: No such command suggestions
def s_no_such_command_suggestion():
    return run_cli(make_cli(), ["stat"])


# No default set: unknown positional token raises NoSuchCommand
def s_no_such_command_plain():
    return run_cli(make_cli(), ["alice"])


# no_args_is_help without default: empty args shows help
def s_empty_args_shows_help():
    return run_cli(make_cli(), [])


# no_args_is_help reads not invoke_without_command; group callback runs alone
def s_empty_args_invoke_without_command():
    return run_cli(make_cli(invoke_without_command=True), [])


# no_args_is_help attribute values without default
def s_no_args_is_help_attr():
    g4 = click.Group(no_args_is_help=False)
    g5 = click.Group(invoke_without_command=True)
    g5.no_args_is_help = True
    return (
        click.Group().no_args_is_help,
        click.Group(invoke_without_command=True).no_args_is_help,
        click.Group(no_args_is_help=True, invoke_without_command=True).no_args_is_help,
        g4.no_args_is_help,
        g5.no_args_is_help,
    )


# Empty args with explicit no_args_is_help=False and no default: Missing command
def s_missing_command():
    return run_cli(make_cli(no_args_is_help=False), [])


# Normal dispatch: group callback first, invoked_subcommand is the name
def s_dispatch_normal():
    return run_cli(make_cli(), ["--verbose", "run", "alice", "--fast"])


# Result callback gets subcommand return value
def s_result_callback():
    cli = make_cli()

    @cli.result_callback()
    def rc(value, verbose):
        click.echo(f"rc={value!r} verbose={verbose}")

    return run_cli(cli, ["run", "bob"])


# Lookup order exact then token_normalize_func
def s_token_normalize():
    cli = make_cli(context_settings={"token_normalize_func": str.lower})
    return run_cli(cli, ["RUN", "x"])


# Token normalize miss still raises NoSuchCommand without default
def s_token_normalize_miss():
    cli = make_cli(context_settings={"token_normalize_func": str.lower})
    return run_cli(cli, ["NOPE"])


# resolve_command for a known command
def s_resolve_command_known():
    cli = make_cli()
    ctx = click.Context(cli, info_name="cli")
    name, cmd, args = cli.resolve_command(ctx, ["run", "x", "--fast"])
    return (name, cmd.name, args)


# resolve_command without default raises NoSuchCommand
def s_resolve_command_unknown():
    cli = make_cli()
    ctx = click.Context(cli, info_name="cli")
    try:
        cli.resolve_command(ctx, ["zzz", "y"])
    except NoSuchCommand as e:
        return ("NoSuchCommand", e.format_message())
    return "no error"


# resolve_command in resilient parsing without default
def s_resolve_command_resilient():
    cli = make_cli()
    ctx = click.Context(cli, info_name="cli", resilient_parsing=True)
    name, cmd, args = cli.resolve_command(ctx, ["zzz", "y"])
    return (name, cmd, args)


# Chain groups: normal behaviour
def s_chain_basic():
    return run_cli(make_chain(), ["a", "--n", "3", "b"])


# Chain groups: unknown token raises NoSuchCommand as today
def s_chain_unknown_token():
    return run_cli(make_chain(), ["a", "zzz"])


# Chain groups: unknown option raises NoSuchOption as today
def s_chain_unknown_option():
    return run_cli(make_chain(), ["--bogus"])


# Chain groups with invoke_without_command and empty args
def s_chain_empty_invoke_without():
    return run_cli(make_chain(invoke_without_command=True), [])


# Chain group empty args without invoke_without_command shows help
def s_chain_empty_help():
    return run_cli(make_chain(), [])


# Hidden command: no help row, dispatch works
def s_hidden_command():
    cli = make_cli()

    @cli.command(hidden=True)
    def secret():
        """Secret."""
        click.echo("secret ran")

    return (run_cli(cli, ["--help"]), run_cli(cli, ["secret"]))


# Help rows: deprecated label and missing short help unchanged
def s_help_rows_deprecated_and_empty():
    cli = make_cli()

    @cli.command(deprecated=True)
    def old():
        """Old thing."""

    @cli.command()
    def bare():
        pass

    @cli.command(deprecated="use run")
    def older():
        pass

    return run_cli(cli, ["--help"])


# get_usage: one usage line without default
def s_get_usage():
    cli = make_cli()
    ctx = click.Context(cli, info_name="cli", terminal_width=80)
    return ctx.get_usage()


# Subcommand help unchanged
def s_subcommand_help():
    return run_cli(make_cli(), ["run", "--help"])


# Unknown option inside subcommand reports subcommand usage
def s_subcommand_unknown_option():
    return run_cli(make_cli(), ["run", "--bogus"])


# Group option consumed then unknown command
def s_group_option_then_unknown():
    return run_cli(make_cli(), ["--verbose", "zzz"])


# write_usage output unchanged (default and custom prefix)
def s_write_usage():
    f = click.HelpFormatter(width=60)
    f.write_usage("cli", "[OPTIONS] COMMAND [ARGS]...")
    f.write_usage("cli", "[OPTIONS] [NAME]", prefix="   or: ")
    f.write_usage("cli")
    f.write_usage("cli", "", prefix="   or: ")
    return f.getvalue()


# write_usage wrapping with a long prog name
def s_write_usage_wrap():
    f = click.HelpFormatter(width=50)
    f.write_usage("a-very-long-program-name sub-command-name", "[OPTIONS] " + " ".join(f"ARG{i}" for i in range(12)), prefix="   or: ")
    return f.getvalue()


# to_info_dict: no new keys
def s_to_info_dict_keys():
    cli = make_cli()
    ctx = click.Context(cli, info_name="cli")
    info = ctx.to_info_dict()
    return (sorted(info), sorted(info["command"]), sorted(info["command"]["commands"]["run"]))


# to_info_dict for chain group
def s_to_info_dict_chain():
    cli = make_chain()
    ctx = click.Context(cli, info_name="cli")
    info = cli.to_info_dict(ctx)
    return (sorted(info), info["chain"], sorted(info["commands"]))


# add_command with a registered name drives info_name
def s_add_command_name():
    @click.group()
    def tool():
        pass

    @click.command()
    @click.option("--x", default="1")
    @click.pass_context
    def run(ctx, x):
        click.echo(f"info={ctx.info_name} path={ctx.command_path} x={x}")

    tool.add_command(run, "go")
    return (sorted(tool.commands), run_cli(tool, ["go"]))


# default_map lookup by registered name
def s_default_map_registered_name():
    @click.group()
    def tool():
        pass

    @click.command()
    @click.option("--x", default="1")
    def run(x):
        click.echo(f"x={x}")

    tool.add_command(run, "go")
    return run_cli(tool, ["go"], default_map={"go": {"x": "5"}})


# auto envvar uses registered name
def s_auto_envvar_registered_name():
    @click.group()
    def tool():
        pass

    @click.command()
    @click.option("--x", default="1")
    def run(x):
        click.echo(f"x={x}")

    tool.add_command(run, "go")
    return run_cli(tool, ["go"], auto_envvar_prefix="TOOL", env={"TOOL_GO_X": "7"})


# Error usage uses registered name
def s_error_usage_registered_name():
    @click.group()
    def tool():
        pass

    @click.command()
    def run():
        pass

    tool.add_command(run, "go")
    return run_cli(tool, ["go", "--bogus"])


# Completion: command names and help without default
def s_completion_commands():
    return complete(make_cli(), [], "")


# Completion: group option names
def s_completion_group_options():
    return complete(make_cli(), [], "--")


# Completion inside subcommand
def s_completion_subcommand_options():
    return complete(make_cli(), ["run"], "--")


# Completion: positional after unknown token without default
def s_completion_unknown_token():
    return complete(make_cli(), ["zzz"], "")


# Completion after group option
def s_completion_after_group_option():
    return complete(make_cli(), ["--verbose"], "")


# Completion: hidden commands excluded
def s_completion_hidden():
    cli = make_cli()

    @cli.command(hidden=True)
    def secret():
        pass

    return complete(cli, [], "s")


# Completion in chain mode
def s_completion_chain():
    return (complete(make_chain(), ["a"], ""), complete(make_chain(), [], ""))


# Positional constructor parameters unchanged
def s_positional_ctor():
    cmd = click.Command("c", callback=lambda: click.echo("c ran"))
    rc = lambda v: v
    g = click.Group("g", [cmd], True, None, "SUB", False, rc)
    return (
        g.name,
        sorted(g.commands),
        g.invoke_without_command,
        g.no_args_is_help,
        g.subcommand_metavar,
        g.chain,
        g._result_callback is rc,
        run_cli(g, ["c"]),
    )


# subcommand_metavar defaults unchanged
def s_subcommand_metavar():
    return (
        click.Group().subcommand_metavar,
        click.Group(invoke_without_command=True).subcommand_metavar,
        click.Group(chain=True).subcommand_metavar,
        click.Group(chain=True, invoke_without_command=True).subcommand_metavar,
    )


# CommandCollection without default: dispatch and help
def s_command_collection():
    src = make_cli()
    cc = click.CommandCollection("cc", sources=[src])
    return (run_cli(cc, ["run", "zed"]), run_cli(cc, ["--help"]))


# CommandCollection without default: unknown command
def s_command_collection_unknown():
    src = make_cli()
    cc = click.CommandCollection("cc", sources=[src])
    return (run_cli(cc, ["nope"]), run_cli(cc, []))


# Nested groups without default: empty args show sub help
def s_nested_groups_empty():
    cli = make_cli()

    @cli.group()
    def sub():
        """Sub group."""

    @sub.command()
    def x():
        click.echo("x ran")

    return (run_cli(cli, ["sub"]), run_cli(cli, ["sub", "x"]))


# Group.command / Group.group decorators unchanged
def s_decorators_names():
    @click.group()
    def cli():
        pass

    @cli.command("named")
    def f1():
        pass

    @cli.command
    def plain_cmd():
        pass

    @cli.group()
    def inner_group():
        pass

    return (sorted(cli.commands), type(cli.commands["inner"]).__name__)


# command_class / group_class unchanged
def s_command_and_group_class():
    class MyCmd(click.Command):
        pass

    class MyGroup(click.Group):
        command_class = MyCmd
        group_class = type

    @click.group(cls=MyGroup)
    def cli():
        pass

    @cli.command()
    def c():
        pass

    @cli.group()
    def g():
        pass

    return (type(cli.commands["c"]).__name__, type(cli.commands["g"]).__name__)


# shell_complete directly on group without default
def s_group_shell_complete_direct():
    cli = make_cli()
    ctx = click.Context(cli, info_name="cli")
    return [(i.value, i.help) for i in cli.shell_complete(ctx, "")]


# Group help via main with --help after group option
def s_help_after_option():
    return run_cli(make_cli(), ["--verbose", "--help"])


if __name__ == "__main__":
    import json, sys
    for _name, _fn in list(globals().items()):
        if _name.startswith("s_") and callable(_fn):
            try:
                _out = repr(_fn())
            except BaseException as _e:  # noqa: BLE001
                _out = f"EXC {type(_e).__name__}: {_e}"
            print(json.dumps({"id": _name, "out": _out[:2000]}))
            sys.stdout.flush()
