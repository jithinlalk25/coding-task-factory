import os
import tempfile
import click
from click.testing import CliRunner
from click.shell_completion import ShellComplete
from click.core import ParameterSource


def _run(cli, args, **kw):
    env = kw.pop("env", None)
    r = CliRunner().invoke(cli, args, terminal_width=80, env=env, **kw)
    return (r.exit_code, r.output)


def _comp(cli, args, incomplete):
    c = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return [(i.value, i.help) for i in c.get_completions(list(args), incomplete)]


def _make_cli(**gkw):
    @click.group(**gkw)
    def cli():
        pass

    @cli.command("list", help="List items.")
    def list_cmd():
        click.echo("list ran")

    @cli.command(help="Remove an item.")
    @click.option("--force", is_flag=True, help="Force it.")
    @click.option("--level", default=1, type=int)
    @click.pass_context
    def remove(ctx, force, level):
        click.echo(
            f"remove info={ctx.info_name} force={force} level={level}"
            f" parent_sub={ctx.parent.invoked_subcommand}"
            f" src={ctx.get_parameter_source('force').name}"
            f" lsrc={ctx.get_parameter_source('level').name}"
            f" prefix={ctx.auto_envvar_prefix} path={ctx.command_path}"
        )

    @cli.command(hidden=True, help="Secret thing.")
    def secret():
        click.echo("secret ran")

    return cli


# Help listing: groups without aliases render byte-identically to today
def s_help_basic():
    return _run(_make_cli(), ["--help"])


# Help listing: hidden commands are not shown (unchanged for alias-free groups)
def s_help_hidden_absent():
    code, out = _run(_make_cli(), ["--help"])
    return (code, "secret" in out)


# Help listing: short-help limit width - 6 - max(len(name)) for alias-free groups
def s_help_long_short_help():
    @click.group()
    def cli():
        pass

    @cli.command("a-very-long-command-name-here", help="This is a long help text that goes on and on and on to exercise truncation of short help in listings. Second sentence.")
    def x():
        pass

    @cli.command("b", help="Short one.")
    def y():
        pass

    return _run(cli, ["--help"])


# Help listing: registering same command twice (today's workaround) still shows two rows
def s_help_duplicate_registration():
    @click.group()
    def cli():
        pass

    @click.command(help="Remove an item.")
    @click.pass_context
    def remove(ctx):
        click.echo(f"info={ctx.info_name}")

    cli.add_command(remove)
    cli.add_command(remove, "rm")
    return [_run(cli, ["--help"]), _run(cli, ["rm"]), _run(cli, ["remove"])]


# Dispatch: canonical name, info_name and invoked_subcommand as today
def s_dispatch_canonical():
    return _run(_make_cli(), ["remove", "--force"])


# Dispatch: hidden command is still invocable
def s_dispatch_hidden():
    return _run(_make_cli(), ["secret"])


# Usage and errors: usage error in subcommand uses canonical path, exit 2
def s_usage_error_subcommand():
    return _run(_make_cli(), ["remove", "--bogus"])


# Usage and errors: bad value type error
def s_usage_error_bad_value():
    return _run(_make_cli(), ["remove", "--level", "abc"])


# Usage: subcommand help output
def s_subcommand_help():
    return _run(_make_cli(), ["remove", "--help"])


# Unknown command: output and exit code 2 identical to alias-free CLI
def s_unknown_command():
    return _run(_make_cli(), ["nope"])


# Unknown command: suggestions only from registered names
def s_unknown_command_suggestion():
    return _run(_make_cli(), ["remov"])


# Unknown command: NoSuchCommand raised (non-standalone)
def s_unknown_command_exception():
    cli = _make_cli()
    try:
        cli.main(["remve"], prog_name="cli", standalone_mode=False)
    except click.exceptions.NoSuchCommand as e:
        return (type(e).__name__, e.format_message(), e.exit_code)
    return "no exception"


# Unchanged: cli foo --help behaviour
def s_unknown_then_help():
    return _run(_make_cli(), ["foo", "--help"])


# Unchanged: option-like tokens re-parse group args
def s_group_help_option():
    return _run(_make_cli(), ["--help", "remove"])


# Unchanged: option-like unknown token on group with ignore_unknown_options
def s_option_like_reparse():
    cli = _make_cli(context_settings={"ignore_unknown_options": True})
    return _run(cli, ["--zzz"])


# Missing command error unchanged
def s_missing_command():
    cli = _make_cli(no_args_is_help=False)
    return _run(cli, [])


# no_args_is_help on group unchanged
def s_no_args_is_help():
    code, out = _run(_make_cli(), [])
    return (code, out)


# resolve_command order: exact name result unchanged
def s_resolve_exact():
    cli = _make_cli()
    ctx = click.Context(cli, info_name="cli")
    name, cmd, rest = cli.resolve_command(ctx, ["remove", "--force", "x"])
    return (name, cmd.name if cmd else None, rest)


# resolve_command: normalized result unchanged
def s_resolve_normalized():
    cli = _make_cli(context_settings={"token_normalize_func": lambda s: s.lower()})
    ctx = click.Context(cli, info_name="cli", token_normalize_func=lambda s: s.lower())
    name, cmd, rest = cli.resolve_command(ctx, ["REMOVE", "a"])
    return (name, cmd.name if cmd else None, rest)


# Dispatch through token_normalize_func unchanged
def s_dispatch_normalized():
    cli = _make_cli(context_settings={"token_normalize_func": lambda s: s.lower()})
    return _run(cli, ["ReMoVe"])


# Without normalize func comparison is exact
def s_dispatch_case_mismatch():
    return _run(_make_cli(), ["REMOVE"])


# Resilient parsing, unknown name: (None, None, args[1:]) as today
def s_resolve_resilient_unknown():
    cli = _make_cli()
    ctx = click.Context(cli, info_name="cli", resilient_parsing=True)
    return cli.resolve_command(ctx, ["nope", "a", "b"])


# Registered names: commands/get_command/list_commands unchanged
def s_registered_names():
    cli = _make_cli()
    ctx = click.Context(cli, info_name="cli")
    return (
        sorted(cli.commands),
        cli.list_commands(ctx),
        repr(cli.get_command(ctx, "remove")),
        cli.get_command(ctx, "rm"),
    )


# default_map keyed by canonical name
def s_default_map():
    cli = _make_cli()
    return _run(cli, ["remove"], default_map={"remove": {"force": True, "level": 7}})


# default_map with non-matching key is ignored
def s_default_map_other_key():
    cli = _make_cli()
    return _run(cli, ["remove"], default_map={"rm": {"force": True, "level": 7}})


# envvars keyed by canonical name (prefix CLI_REMOVE)
def s_auto_envvar():
    cli = _make_cli()
    return _run(cli, ["remove"], auto_envvar_prefix="CLI", env={"CLI_REMOVE_FORCE": "1", "CLI_REMOVE_LEVEL": "5"})


# envvars with other names ignored
def s_auto_envvar_ignored():
    cli = _make_cli()
    return _run(cli, ["remove"], auto_envvar_prefix="CLI", env={"CLI_RM_FORCE": "1"})


# Chain dispatch: invoked_subcommand "*" and results in command-line order
def s_chain_dispatch():
    @click.group(chain=True)
    @click.pass_context
    def cli(ctx):
        click.echo(f"group sub={ctx.invoked_subcommand}")

    @cli.command()
    @click.pass_context
    def a(ctx):
        return f"a:{ctx.info_name}"

    @cli.command()
    @click.pass_context
    def b(ctx):
        return f"b:{ctx.info_name}"

    @cli.result_callback()
    def done(results):
        click.echo(repr(results))

    return _run(cli, ["b", "a", "b"])


# Nested paths are canonical in usage/errors
def s_nested_usage_error():
    @click.group()
    def cli():
        pass

    @cli.group()
    def subgroup():
        pass

    @subgroup.command()
    @click.argument("x")
    @click.pass_context
    def leaf(ctx, x):
        click.echo(ctx.command_path)

    return [_run(cli, ["subgroup", "leaf"]), _run(cli, ["subgroup", "leaf", "v"]), _run(cli, ["subgroup", "nope"])]


# Completion of names: canonical items in list_commands order, hidden excluded
def s_complete_names_empty():
    return _comp(_make_cli(), [], "")


# Completion of names with prefix
def s_complete_names_prefix():
    return [_comp(_make_cli(), [], "r"), _comp(_make_cli(), [], "l"), _comp(_make_cli(), [], "s")]


# Completion of subcommand options unchanged
def s_complete_subcommand_options():
    return _comp(_make_cli(), ["remove"], "--")


# Completion: unknown command name yields nothing special
def s_complete_after_unknown():
    return _comp(_make_cli(), ["nope"], "")


# Chain sibling completion: skip canonical item already given
def s_complete_chain_siblings():
    @click.group(chain=True)
    def cli():
        pass

    @cli.command(help="Do a.")
    def a():
        pass

    @cli.command(help="Do b.")
    def b():
        pass

    @cli.command(help="Do c.")
    def c():
        pass

    return [_comp(cli, [], ""), _comp(cli, ["a"], ""), _comp(cli, ["a", "b"], "")]


# to_info_dict: commands without aliases gain no key; Group commands keyed by name
def s_to_info_dict():
    cli = _make_cli()
    with click.Context(cli, info_name="cli") as ctx:
        return ctx.to_info_dict()


# Context.to_info_dict gains no key
def s_context_info_keys():
    cli = _make_cli()
    with click.Context(cli, info_name="cli") as ctx:
        d = ctx.to_info_dict()
    return (sorted(d), sorted(d["command"]), sorted(d["command"]["commands"]["remove"]))


# Deprecated command warning names Command.name
def s_deprecated_command():
    @click.group()
    def cli():
        pass

    @cli.command("old-remove", deprecated=True, help="Old.")
    def old_remove():
        click.echo("ran")

    return [_run(cli, ["old-remove"]), _run(cli, ["--help"])]


# Deprecated command registered under another name: warning uses Command.name
def s_deprecated_other_name():
    @click.group()
    def cli():
        pass

    cmd = click.Command("old-remove", callback=lambda: click.echo("ran"), deprecated="Use remove.")
    cli.add_command(cmd, "orm")
    return _run(cli, ["orm"])


# CommandCollection lookup order (self, then sources) unchanged
def s_command_collection_order():
    src = click.Group("src")
    src.add_command(click.Command("x", callback=lambda: click.echo("from source")))
    src.add_command(click.Command("y", callback=lambda: click.echo("y from source")))
    cc = click.CommandCollection("cc", sources=[src])
    cc.add_command(click.Command("x", callback=lambda: click.echo("from self")))
    return [_run(cc, ["x"]), _run(cc, ["y"]), _run(cc, ["--help"]), _run(cc, ["z"])]


# CommandCollection nested-chain RuntimeError unchanged
def s_command_collection_nested_chain():
    src = click.Group("src")
    src.add_command(click.Group("sub"))
    cc = click.CommandCollection("cc", sources=[src], chain=True)
    ctx = click.Context(cc, info_name="cc")
    try:
        cc.get_command(ctx, "sub")
    except RuntimeError as e:
        return f"RuntimeError: {e}"
    return "no error"


# Lazy groups: list_commands/get_command dispatch unchanged
def s_lazy_group():
    class Lazy(click.Group):
        def list_commands(self, ctx):
            return ["b", "a"]

        def get_command(self, ctx, name):
            if name in ("a", "b"):
                return click.Command(name, callback=lambda: click.echo(f"lazy {name}"), help=f"Cmd {name}.")
            return None

    cli = Lazy("cli")
    return [_run(cli, ["--help"]), _run(cli, ["a"]), _run(cli, ["c"]), _comp(cli, [], "")]


# Other contexts: ctx.invoke and ctx.forward info_name unchanged
def s_invoke_forward():
    @click.command()
    @click.option("--n", default=1)
    @click.pass_context
    def other(ctx, n):
        click.echo(f"other info={ctx.info_name} n={n} parent={ctx.parent.info_name}")

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--n", default=3)
    @click.pass_context
    def main_(ctx, n):
        ctx.invoke(other)
        ctx.forward(other)

    return _run(cli, ["main-", "--n", "9"]) if "main-" in cli.commands else (sorted(cli.commands), _run(cli, ["main", "--n", "9"]))


# Root context info_name unchanged
def s_root_context():
    @click.command()
    @click.pass_context
    def cli(ctx):
        click.echo(f"root info={ctx.info_name} parent={ctx.parent}")

    return _run(cli, [], prog_name="prog")


# context_settings forwarding unchanged
def s_context_settings_forwarding():
    @click.group(context_settings={"help_option_names": ["-h", "--help"]})
    def cli():
        pass

    @cli.command(context_settings={"max_content_width": 60}, help="Do the thing.")
    @click.argument("items", nargs=-1)
    def run(items):
        click.echo(repr(items))

    return [_run(cli, ["run", "-h"]), _run(cli, ["-h"]), _run(cli, ["run", "a", "b"])]


# Function-name derived command names unchanged
def s_derived_names():
    @click.group()
    def cli():
        pass

    @cli.command()
    def init_data_command():
        pass

    @cli.group()
    def tools_grp():
        pass

    return sorted(cli.commands)


# Command construction: to_info_dict keys for plain command
def s_command_info_plain():
    cmd = click.Command("plain", help="H", hidden=False)
    with click.Context(cmd, info_name="plain") as ctx:
        return cmd.to_info_dict(ctx)


# get_parameter_source DEFAULT_MAP and ENVIRONMENT unchanged (non-standalone)
def s_param_source_direct():
    cli = _make_cli()
    out = []
    r = CliRunner().invoke(cli, ["remove"], default_map={"remove": {"level": 2}}, auto_envvar_prefix="CLI", env={"CLI_REMOVE_FORCE": "true"}, terminal_width=80)
    out.append((r.exit_code, r.output))
    out.append([s.name for s in ParameterSource])
    return out


# Usage line formatting via get_usage unchanged
def s_get_usage_sub():
    cli = _make_cli()
    with click.Context(cli, info_name="cli", terminal_width=80) as ctx:
        sub = cli.get_command(ctx, "remove")
        sctx = sub.make_context("remove", [], parent=ctx)
        return (sctx.get_usage(), sctx.command_path, sctx.info_name)


# Usage and errors: invalid choice error in subcommand path
def s_tempfile_arg():
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.argument("path", type=click.Path(exists=True, dir_okay=False))
    def show(path):
        click.echo("ok")

    with tempfile.TemporaryDirectory() as d:
        missing = os.path.join(d, "missing.txt")
        code, out = _run(cli, ["show", missing])
        return (code, out.replace(d, "<TMP>"))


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
