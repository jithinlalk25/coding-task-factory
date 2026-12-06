import inspect
import click
import click.termui
from click.testing import CliRunner, Result


def _run(cli, args=None, **kw):
    r = CliRunner().invoke(cli, args or [], **kw)
    return (r.exit_code, r.output)


# Unchanged: output bytes for option prompt with retry + confirm (spec example)
def s_example_output():
    @click.command()
    @click.option("--count", type=int, prompt=True)
    def cli(count):
        click.echo(f"c={count} go={click.confirm('Continue?')}")
    return _run(cli, input="abc\n3\ny\n")


# Unchanged: output bytes including 'Repeat for confirmation'
def s_confirmation_prompt_mismatch():
    @click.command()
    @click.option("--pw", prompt=True, confirmation_prompt=True)
    def cli(pw):
        click.echo(pw)
    return _run(cli, input="a\nb\nc\nc\n")


# Unchanged: masked errors for hidden input
def s_hidden_masked_error():
    @click.command()
    @click.option("--num", type=int, prompt=True, hide_input=True)
    def cli(num):
        click.echo(num)
    return _run(cli, input="abc\n5\n")


# Unchanged: hidden input with confirmation output
def s_hidden_confirmation():
    @click.command()
    @click.option("--pw", prompt=True, hide_input=True, confirmation_prompt=True)
    def cli(pw):
        click.echo(pw)
    return _run(cli, input="s1\ns2\nok\nok\n")


# Unchanged: confirm with default output
def s_confirm_default():
    @click.command()
    def cli():
        click.echo(repr(click.confirm("Go?", default=True)))
    return _run(cli, input="\n")


# Unchanged: confirm invalid input retry output
def s_confirm_invalid():
    @click.command()
    def cli():
        click.echo(repr(click.confirm("Go?")))
    return _run(cli, input="maybe\ny\n")


# Unchanged: confirm answer whitespace/case handling
def s_confirm_whitespace_yes():
    @click.command()
    def cli():
        click.echo(repr(click.confirm("Go?")))
    return _run(cli, input=" YES \n")


# Unchanged: confirm(abort=True) false -> Aborted, exit 1
def s_confirm_abort():
    @click.command()
    def cli():
        click.confirm("Go?", abort=True)
        click.echo("after")
    r = CliRunner().invoke(cli, [], input="n\n")
    return (r.exit_code, r.output, r.stderr)


# Unchanged: end of input -> exit 1 with Aborted!
def s_eof_prompt():
    @click.command()
    @click.option("--name", prompt=True)
    def cli(name):
        click.echo(name)
    r = CliRunner().invoke(cli, [], input="")
    return (r.exit_code, r.output, r.stderr, r.stdout)


# Unchanged: input runs out during confirmation read
def s_eof_confirmation_read():
    @click.command()
    @click.option("--pw", prompt=True, confirmation_prompt=True)
    def cli(pw):
        click.echo(pw)
    r = CliRunner().invoke(cli, [], input="a\n")
    return (r.exit_code, r.output, r.stderr)


# Unchanged: err=True prompt text goes to stderr
def s_err_prompt_streams():
    @click.command()
    def cli():
        v = click.prompt("Name", err=True)
        click.echo(f"v={v}")
    r = CliRunner().invoke(cli, [], input="bob\n")
    return (r.exit_code, r.output, r.stdout, r.stderr)


# Unchanged: err=True confirm text and error to stderr
def s_err_confirm_streams():
    @click.command()
    def cli():
        click.echo(repr(click.confirm("Go?", err=True)))
    r = CliRunner().invoke(cli, [], input="x\ny\n")
    return (r.exit_code, r.stdout, r.stderr)


# Unchanged: Choice prompt text with default
def s_choice_prompt():
    @click.command()
    def cli():
        click.echo(click.prompt("Pick", type=click.Choice(["a", "b"]), default="a"))
    return _run(cli, input="c\n\n")


# Unchanged: custom prompt_suffix
def s_prompt_suffix():
    @click.command()
    def cli():
        click.echo(click.prompt("Name", prompt_suffix="> "))
    return _run(cli, input="x\n")


# Unchanged: show_default string
def s_show_default_string():
    @click.command()
    def cli():
        click.echo(click.prompt("Name", default="z", show_default="dyn"))
    return _run(cli, input="\n")


# Unchanged: empty re-reads without default
def s_empty_reread():
    @click.command()
    def cli():
        click.echo(click.prompt("Name"))
    return _run(cli, input="\n\nok\n")


# Unchanged: default used on empty answer, typed
def s_default_used_int():
    @click.command()
    def cli():
        v = click.prompt("N", default=7, type=int)
        click.echo(repr(v))
    return _run(cli, input="\n")


# Unchanged: default_map value prompted, source PROMPT
def s_default_map_prompt():
    @click.command()
    @click.option("--name", prompt=True)
    @click.pass_context
    def cli(ctx, name):
        click.echo(f"{name} {ctx.get_parameter_source('name').name}")
    return _run(cli, input="\n", default_map={"name": "dm"})


# Unchanged: parameter default prompted, source PROMPT
def s_param_default_prompt():
    @click.command()
    @click.option("--name", prompt=True, default="dflt")
    @click.pass_context
    def cli(ctx, name):
        click.echo(f"{name} {ctx.get_parameter_source('name').name}")
    return _run(cli, input="\n")


# Unchanged: command line value -> no prompt
def s_cmdline_no_prompt():
    @click.command()
    @click.option("--name", prompt=True)
    @click.pass_context
    def cli(ctx, name):
        click.echo(f"{name} {ctx.get_parameter_source('name').name}")
    return _run(cli, ["--name", "x"])


# Unchanged: envvar value -> no prompt
def s_envvar_no_prompt():
    @click.command()
    @click.option("--name", prompt=True, envvar="PROBE_NAME_X")
    @click.pass_context
    def cli(ctx, name):
        click.echo(f"{name} {ctx.get_parameter_source('name').name}")
    return _run(cli, env={"PROBE_NAME_X": "ev"})


# Unchanged: auto_envvar_prefix value -> no prompt
def s_auto_envvar_no_prompt():
    @click.command()
    @click.option("--name", prompt=True)
    def cli(name):
        click.echo(name)
    return _run(cli, env={"PRB_NAME": "auto"}, auto_envvar_prefix="PRB")


# Unchanged: prompt_required=False variants
def s_prompt_required_false():
    @click.command()
    @click.option("--name", prompt=True, prompt_required=False)
    def cli(name):
        click.echo(repr(name))
    return [_run(cli, a, input="typed\n") for a in (["--name"], ["--name=x"], ["--name", "x"], [])]


# Unchanged: boolean flag prompt shows [y/N]/[Y/n]/[y/n]
def s_bool_flag_prompt():
    out = []
    for d in (False, True, None):
        kw = {} if d is None else {"default": d}
        @click.command()
        @click.option("--force/--no-force", prompt="Force?", **kw)
        def cli(force):
            click.echo(repr(force))
        out.append(_run(cli, input="\ny\n"))
    return out


# Unchanged: option prompt order (eager, cmdline order, declaration)
def s_prompt_order():
    @click.command()
    @click.option("--a", prompt=True)
    @click.option("--b", prompt=True)
    @click.option("--e", prompt=True, is_eager=True)
    def cli(a, b, e):
        click.echo(f"{a}{b}{e}")
    return _run(cli, input="1\n2\n3\n")


# Unchanged: chain group prompt output order
def s_chain_group_order():
    @click.group(chain=True)
    def cli():
        pass

    @cli.command()
    @click.option("--x", prompt=True)
    def a(x):
        click.echo(f"a {x} {click.prompt('inner a')}")

    @cli.command()
    @click.option("--y", prompt=True)
    def b(y):
        click.echo(f"b {y}")
    return _run(cli, ["a", "b"], input="1\n2\n3\n")


# Unchanged: subcommand prompt output
def s_subcommand_prompt():
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--user-name", "uname", prompt=True)
    def sub(uname):
        click.echo(uname)
    return _run(cli, ["sub"], input="joe\n")


# Unchanged: callback runs on each attempt
def s_callback_each_attempt():
    calls = []

    def cb(ctx, param, value):
        calls.append(value)
        if value == "bad":
            raise click.BadParameter("nope")
        return value.replace("_", "-")

    @click.command()
    @click.option("--v", prompt=True, callback=cb)
    def cli(v):
        click.echo(v)
    res = _run(cli, input="bad\nx_y\n")
    return (res, calls)


# Unchanged: conversion runs on each attempt via custom type
def s_conversion_each_attempt():
    seen = []

    class T(click.ParamType):
        name = "t"

        def convert(self, value, param, ctx):
            seen.append(value)
            if value != "ok":
                self.fail("not ok", param, ctx)
            return value

    @click.command()
    @click.option("--v", type=T(), prompt=True)
    def cli(v):
        click.echo(v)
    return (_run(cli, input="a\nb\nok\n"), seen)


# Unchanged: nested prompt inside option callback output order
def s_nested_callback_prompt():
    def cb(ctx, param, value):
        extra = click.prompt("Extra")
        return f"{value}+{extra}"

    @click.command()
    @click.option("--v", prompt=True, callback=cb)
    def cli(v):
        click.echo(v)
    return _run(cli, input="a\nb\n")


# Unchanged: value_proc raising ValueError propagates as exception
def s_value_proc_raises():
    def bad(x):
        raise ValueError("boom")

    @click.command()
    def cli():
        click.prompt("N", value_proc=bad)
    r = CliRunner().invoke(cli, [], input="1\n")
    return (r.exit_code, r.output, type(r.exception).__name__, str(r.exception), repr(r))


# Unchanged: Abort raised in command -> Aborted!
def s_abort_in_command():
    @click.command()
    def cli():
        click.prompt("N")
        raise click.Abort()
    r = CliRunner().invoke(cli, [], input="1\n")
    return (r.exit_code, r.output, r.stderr)


# Unchanged: non-zero exit after prompt
def s_exit_after_prompt():
    @click.command()
    @click.pass_context
    def cli(ctx):
        click.prompt("N")
        ctx.exit(3)
    return _run(cli, input="1\n")


# Unchanged: ANSI stripped when color=False, kept when color=True
def s_ansi_prompt():
    @click.command()
    def cli():
        click.echo(click.prompt(click.style("Name", fg="red")))
    return [_run(cli, input="x\n", color=False), _run(cli, input="x\n", color=True)]


# Unchanged: click.termui.* calls behave like click.*
def s_termui_functions():
    @click.command()
    def cli():
        a = click.termui.prompt("A", default="d")
        b = click.termui.confirm("B?", default=None)
        click.echo(f"{a} {b}")
    return _run(cli, input="\n\nn\n")


# Unchanged: prompting inside isolation() works, yields 3-tuple
def s_isolation_prompt():
    runner = CliRunner()
    with runner.isolation(input="hi\n") as streams:
        v = click.prompt("Q")
        kinds = [type(s).__name__ for s in streams]
        n = len(streams)
    return (v, n, kinds, streams[0].getvalue(), streams[2].getvalue())


# Unchanged: isolation restores visible/hidden prompt funcs
def s_isolation_restores():
    v0 = click.termui.visible_prompt_func
    h0 = click.termui.hidden_prompt_func
    runner = CliRunner()
    with runner.isolation(input="x\n"):
        inside = (click.termui.visible_prompt_func is v0, click.termui.hidden_prompt_func is h0)
    runner.invoke(click.Command("c", callback=lambda: click.prompt("x")), input="y\n")
    return (inside, click.termui.visible_prompt_func is v0, click.termui.hidden_prompt_func is h0, v0 is input)


# Unchanged: positional Result construction and repr
def s_result_positional():
    runner = CliRunner()
    r = Result(runner, b"o", b"e", b"oe", 5, 0, None)
    return (repr(r), r.output, r.stdout, r.stderr, r.return_value, r.exit_code, r.exception, r.exc_info)


# Unchanged: Result repr with exception
def s_result_repr_exc():
    runner = CliRunner()
    r = Result(runner, b"", b"", b"", None, 1, ValueError("x"), None)
    return repr(r)


# Unchanged: invoke Result repr on success after prompts
def s_invoke_repr_okay():
    @click.command()
    @click.option("--n", prompt=True)
    def cli(n):
        return n
    r = CliRunner().invoke(cli, [], input="q\n", standalone_mode=False)
    return (repr(r), r.return_value, r.output)


# Unchanged: to_info_dict keys
def s_info_dict_keys():
    @click.command()
    @click.option("--n", prompt=True, default="d")
    def cli(n):
        pass
    with click.Context(cli) as ctx:
        info = ctx.to_info_dict()
    p = info["command"]["params"][0]
    return (sorted(info), sorted(info["command"]), sorted(p), p["prompt"], p["default"])


# Unchanged: signatures of prompt, confirm, invoke
def s_signatures():
    return (
        str(inspect.signature(click.prompt)),
        str(inspect.signature(click.confirm)),
        str(inspect.signature(CliRunner.invoke)),
    )


# Unchanged: help output for command with prompt options
def s_help_output():
    @click.command()
    @click.option("--name", prompt=True, help="The name.")
    @click.option("--force/--no-force", prompt=True)
    def cli(name, force):
        pass
    return _run(cli, ["--help"])


# Unchanged: separate invocations have independent output
def s_independent_results():
    @click.command()
    def cli():
        click.echo(click.prompt("V"))
    runner = CliRunner()
    r1 = runner.invoke(cli, [], input="a\n")
    r2 = runner.invoke(cli, [], input="b\n")
    return (r1.output, r2.output)


# Unchanged: prompt with show_default=False and default
def s_show_default_false():
    @click.command()
    @click.option("--n", prompt=True, default="dd", show_default=False)
    def cli(n):
        click.echo(n)
    return _run(cli, input="\n")


# Unchanged: echo_stdin runner with prompt
def s_echo_stdin_prompt():
    @click.command()
    def cli():
        click.echo(click.prompt("V"))
    r = CliRunner(echo_stdin=True).invoke(cli, [], input="zz\n")
    return (r.exit_code, r.output)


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
