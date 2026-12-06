import contextlib
import os

import click
from click.core import ParameterSource
from click.shell_completion import CompletionItem, ShellComplete
from click.testing import CliRunner


@contextlib.contextmanager
def _env(**kw):
    old = {k: os.environ.get(k) for k in kw}
    os.environ.update(kw)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _comp(cli, args, incomplete, ctx_args=None):
    sc = ShellComplete(cli, dict(ctx_args or {}), "cli", "_CLI_COMPLETE")
    return [(c.value, c.type, c.help) for c in sc.get_completions(list(args), incomplete)]


def _basic():
    @click.command(context_settings={"terminal_width": 80})
    @click.option("--port", type=int, default=8080, show_default=True, help="Port.")
    @click.option("--color", type=click.Choice(["red", "green", "blue"]), default="green", show_default=True)
    @click.option("--secret", hidden=True, default="x")
    @click.option("--tag", multiple=True)
    def cli(port, color, secret, tag):
        click.echo(f"port={port} color={color}")

    return cli


def _group():
    @click.group(context_settings={"terminal_width": 80})
    @click.option("--verbose", is_flag=True)
    def grp(verbose):
        pass

    @grp.command(help="Run it.")
    @click.option("--port", type=int, default=9000)
    def run(port):
        click.echo(f"run port={port}")

    @grp.command(help="Stop it.")
    def stop():
        pass

    @grp.command(hidden=True)
    def secret():
        pass

    return grp


# Unchanged: complete_defaults=False results (int option default not offered)
def s_port_default_no_item():
    return _comp(_basic(), ["--port"], "")


# Unchanged: complete_defaults=False results (Choice keeps original order)
def s_choice_default_no_item():
    return _comp(_basic(), ["--color"], "")


# Unchanged: complete_defaults=False results with prefix
def s_choice_prefix():
    return _comp(_basic(), ["--color"], "b")


# Unchanged: complete_defaults=False ignores env var values
def s_envvar_no_item():
    @click.command()
    @click.option("--port", type=int, envvar="PROBE_PORT_X", default=1)
    def cli(port):
        pass

    with _env(PROBE_PORT_X="0080"):
        return _comp(cli, ["--port"], "")


# Unchanged: complete_defaults=False ignores default_map
def s_default_map_no_item():
    return _comp(_basic(), ["--color"], "", {"default_map": {"color": "blue", "port": "0042"}})


# Unchanged: option-name completion
def s_option_names():
    return _comp(_basic(), [], "--")


# Unchanged: option-name completion skips hidden options
def s_hidden_option_names_skipped():
    return _comp(_basic(), [], "--s")


# Unchanged: option-name completion skips used non-multiple options
def s_used_option_skipped():
    return _comp(_basic(), ["--port", "1"], "--")


# Unchanged: multiple options still offered after use
def s_multiple_option_not_skipped():
    return _comp(_basic(), ["--tag", "a"], "--t")


# Unchanged: subcommand names
def s_subcommand_names():
    return _comp(_group(), [], "")


# Unchanged: subcommand names with prefix, hidden skipped
def s_subcommand_prefix():
    return _comp(_group(), [], "s")


# Unchanged: subcommand option value completion under plain group
def s_sub_option_value():
    return _comp(_group(), ["run", "--port"], "")


# Unchanged: subcommand option names
def s_sub_option_names():
    return _comp(_group(), ["run"], "--")


# Unchanged: chained group completion of sibling commands
def s_chain_completion():
    @click.group(chain=True)
    def cli():
        pass

    @cli.command()
    @click.option("--n", type=int, default=3)
    def a(n):
        pass

    @cli.command()
    def b():
        pass

    return [_comp(cli, ["a"], ""), _comp(cli, ["a", "--n"], ""), _comp(cli, ["a", "--n", "1"], "")]


# Unchanged: help and [default: ...] text
def s_help_show_default():
    r = CliRunner().invoke(_basic(), ["--help"])
    return (r.exit_code, r.output)


# Unchanged: group help text
def s_group_help():
    r = CliRunner().invoke(_group(), ["--help"])
    return (r.exit_code, r.output)


# Unchanged: to_info_dict (no new keys) for command
def s_info_dict_command():
    cli = _basic()
    with click.Context(cli) as ctx:
        d = ctx.to_info_dict()
    return (sorted(d), sorted(d["command"]), d["command"]["params"][0])


# Unchanged: to_info_dict for group
def s_info_dict_group():
    g = _group()
    with click.Context(g) as ctx:
        d = ctx.to_info_dict()
    c = d["command"]
    return (sorted(c), sorted(c["commands"]), sorted(c["commands"]["run"]))


# Unchanged: direct param.shell_complete
def s_direct_param_shell_complete():
    cli = _basic()
    ctx = click.Context(cli)
    color = [p for p in cli.params if p.name == "color"][0]
    port = [p for p in cli.params if p.name == "port"][0]
    return ([c.value for c in color.shell_complete(ctx, "")], [c.value for c in port.shell_complete(ctx, "")])


# Unchanged: direct Choice.shell_complete (case-insensitive)
def s_direct_choice_shell_complete():
    ch = click.Choice(["Foo", "Bar", "foobar"], case_sensitive=False)
    cmd = click.Command("x", params=[click.Option(["--c"], type=ch)])
    ctx = click.Context(cmd)
    return [(c.value, c.type, c.help) for c in ch.shell_complete(ctx, cmd.params[0], "F")]


# Unchanged: CompletionItem unknown attributes return None
def s_completionitem_unknown_attr():
    item = CompletionItem("x")
    return (item.value, item.type, item.help, item.source, item.foo)


# Unchanged: CompletionItem kwargs metadata
def s_completionitem_kwargs():
    item = CompletionItem("v", type="file", help="h", extra=5)
    return (item.value, item.type, item.help, item.extra, item.source)


# Unchanged: existing positional args of Command
def s_command_positional():
    opt = click.Option(["--a"])
    cmd = click.Command("x", {"max_content_width": 50}, None, [opt], "helptext", "epi", "short", "[OPTS]", True, False, True, "dep")
    return (cmd.name, cmd.context_settings, cmd.callback, [p.name for p in cmd.params], cmd.help, cmd.epilog, cmd.short_help, cmd.options_metavar, cmd.add_help_option, cmd.no_args_is_help, cmd.hidden, cmd.deprecated)


# Unchanged: existing positional args of Group
def s_group_positional():
    sub = click.Command("sub")
    g = click.Group("g", {"sub": sub}, True, False, "CMD", False)
    return (g.name, sorted(g.commands), g.invoke_without_command, g.no_args_is_help, g.subcommand_metavar, g.chain)


# Unchanged: shell output formatting for bash
def s_bash_output():
    r = CliRunner().invoke(_basic(), prog_name="cli", env={"_CLI_COMPLETE": "bash_complete", "COMP_WORDS": "cli --color ", "COMP_CWORD": "2"})
    return (r.exit_code, r.output)


# Unchanged: shell output formatting for zsh
def s_zsh_output():
    r = CliRunner().invoke(_group(), prog_name="cli", env={"_CLI_COMPLETE": "zsh_complete", "COMP_WORDS": "cli ", "COMP_CWORD": "1"})
    return (r.exit_code, r.output)


# Unchanged: shell output formatting for fish
def s_fish_output():
    r = CliRunner().invoke(_basic(), prog_name="cli", env={"_CLI_COMPLETE": "fish_complete", "COMP_WORDS": "cli --port ", "COMP_CWORD": ""})
    return (r.exit_code, r.output)


# Unchanged: --opt= syntax without the feature
def s_equals_syntax():
    cli = _basic()
    return [_comp(cli, [], "--color="), _comp(cli, [], "--color=g"), _comp(cli, ["--color"], "=")]


# Unchanged: Path type completion marker
def s_path_completion():
    @click.command()
    @click.option("--d", type=click.Path(file_okay=False), default="here")
    @click.option("--f", type=click.Path(), default="x.txt")
    def cli(d, f):
        pass

    return [_comp(cli, ["--d"], ""), _comp(cli, ["--f"], "ab")]


# Unchanged: File type completion marker
def s_file_completion():
    @click.command()
    @click.option("--f", type=click.File(), default="-")
    def cli(f):
        pass

    return _comp(cli, ["--f"], "")


# Unchanged: custom completer returning strings
def s_custom_completer():
    def comp(ctx, param, incomplete):
        return [x for x in ["alpha", "beta", "80"] if x.startswith(incomplete)]

    @click.command()
    @click.option("--x", default="80", shell_complete=comp)
    def cli(x):
        pass

    return [_comp(cli, ["--x"], ""), _comp(cli, ["--x"], "a")]


# Unchanged: prompt option does not prompt during completion
def s_prompt_option_completion():
    @click.command()
    @click.option("--name", prompt=True, default="bob")
    @click.option("--lvl", type=click.Choice(["lo", "hi"]), prompt=True)
    def cli(name, lvl):
        pass

    return [_comp(cli, ["--name"], ""), _comp(cli, ["--lvl"], "")]


# Unchanged: argument completion without the feature
def s_argument_choice_completion():
    @click.command()
    @click.argument("mode", type=click.Choice(["fast", "slow"]), default="slow")
    def cli(mode):
        pass

    return [_comp(cli, [], ""), _comp(cli, ["fast"], "")]


# Unchanged: Choice completion with token_normalize_func
def s_choice_token_normalize():
    @click.command(context_settings={"token_normalize_func": str.upper})
    @click.option("--c", type=click.Choice(["a", "b"]), default="a")
    def cli(c):
        pass

    return _comp(cli, ["--c"], "")


# Unchanged: normal invocation uses default
def s_invoke_default():
    r = CliRunner().invoke(_basic(), [])
    return (r.exit_code, r.output)


# Unchanged: env var precedence over default_map at runtime
def s_invoke_env_over_default_map():
    @click.command()
    @click.option("--port", type=int, envvar="PROBE_P", default=1)
    @click.pass_context
    def cli(ctx, port):
        click.echo(f"{port} {ctx.get_parameter_source('port').name}")

    r1 = CliRunner().invoke(cli, [], env={"PROBE_P": "0080"}, default_map={"port": 9})
    r2 = CliRunner().invoke(cli, [], default_map={"port": "0042"})
    r3 = CliRunner().invoke(cli, [])
    r4 = CliRunner().invoke(cli, ["--port", "7"], env={"PROBE_P": "5"})
    return [(r.exit_code, r.output) for r in (r1, r2, r3, r4)]


# Unchanged: auto envvar names for subcommands at runtime
def s_auto_envvar_sub():
    r = CliRunner().invoke(_group(), ["run"], auto_envvar_prefix="CLI", env={"CLI_RUN_PORT": "5"})
    return (r.exit_code, r.output)


# Unchanged: nested default_map at runtime
def s_nested_default_map_run():
    r = CliRunner().invoke(_group(), ["run"], default_map={"run": {"port": 9}})
    return (r.exit_code, r.output)


# Unchanged: invalid env value error at runtime
def s_invalid_env_error():
    @click.command()
    @click.option("--port", type=int, envvar="PROBE_BAD")
    def cli(port):
        click.echo(port)

    r = CliRunner().invoke(cli, [], env={"PROBE_BAD": "abc"})
    return (r.exit_code, r.output)


# Unchanged: invalid env value yields no completions and no error
def s_invalid_env_completion():
    @click.command()
    @click.option("--port", type=int, envvar="PROBE_BAD2")
    def cli(port):
        pass

    with _env(PROBE_BAD2="abc"):
        return _comp(cli, ["--port"], "")


# Unchanged: ParameterSource members and ordering
def s_parameter_source_enum():
    return ([(m.name, int(m)) for m in ParameterSource], click.ParameterSource is ParameterSource)


# Unchanged: nargs=2 option value completion
def s_nargs_option_completion():
    @click.command()
    @click.option("--pt", nargs=2, type=click.Choice(["x", "y"]), default=("x", "y"))
    def cli(pt):
        pass

    return [_comp(cli, ["--pt"], ""), _comp(cli, ["--pt", "x"], "")]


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
