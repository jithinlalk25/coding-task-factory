import inspect
import warnings

import click
from click.testing import CliRunner
from click.shell_completion import ShellComplete


def _run(cli, args, **kw):
    r = CliRunner().invoke(cli, args, **kw)
    return (r.exit_code, r.output)


def _out_cmd():
    @click.command()
    @click.option("-o", "--output", type=int)
    @click.option("-v", "--verbose", is_flag=True)
    def cli(output, verbose):
        src = click.get_current_context().get_parameter_source("output")
        click.echo(f"output={output!r} verbose={verbose} src={src.name if src else None}")
    return cli


def _colour_cmd():
    @click.command()
    @click.option("--colour/--no-colour", default=None)
    def cli(colour):
        click.echo(f"colour={colour!r}")
    return cli


def _completions(cli, args, incomplete):
    sc = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return [c.value for c in sc.get_completions(args, incomplete)]


# Rule: Help output identical to option without aliases
def s_help_output():
    return _run(_out_cmd(), ["--help"])


# Rule: Input forms --out v / --out=v work as usual (primary spelling)
def s_long_space_form():
    return _run(_out_cmd(), ["--output", "5"])


# Rule: Input forms --opt=v work as usual
def s_long_equals_form():
    return _run(_out_cmd(), ["--output=6"])


# Rule: Input forms -Ov work as usual
def s_short_attached_form():
    return _run(_out_cmd(), ["-o7"])


# Rule: Input forms -vO v work as usual
def s_short_combined_form():
    return _run(_out_cmd(), ["-vo", "8"])


# Rule: Error output identical; normal hint for primary spelling
def s_invalid_int_error():
    return _run(_out_cmd(), ["-o", "x"])


# Rule: Error output identical (long primary spelling)
def s_invalid_int_error_long():
    return _run(_out_cmd(), ["--output", "x"])


# Rule: Parser errors name the typed option
def s_requires_argument():
    return _run(_out_cmd(), ["--output"])


# Rule: Parser errors: does not take a value
def s_flag_does_not_take_value():
    return _run(_colour_cmd(), ["--colour=x"])


# Rule: Boolean secondary flags work as today
def s_bool_secondary():
    cli = _colour_cmd()
    return [_run(cli, ["--colour"]), _run(cli, ["--no-colour"]), _run(cli, ["--no-colour", "--colour"])]


# Rule: Did you mean suggestions unchanged
def s_did_you_mean():
    return _run(_out_cmd(), ["--outpt", "3"])


# Rule: Unknown option without declaration stays No such option
def s_no_such_option_out():
    return _run(_out_cmd(), ["--out", "3"])


# Rule: Precedence: last occurrence wins
def s_last_wins():
    return _run(_out_cmd(), ["-o", "1", "--output", "2"])


# Rule: multiple appends in command-line order
def s_multiple_order():
    @click.command()
    @click.option("-i", "--include", multiple=True)
    def cli(include):
        click.echo(repr(include))
    return _run(cli, ["-i", "a", "--include", "b", "-ic"])


# Rule: count counts every spelling
def s_count():
    @click.command()
    @click.option("-v", "--verbose", count=True)
    def cli(verbose):
        click.echo(f"v={verbose}")
    return _run(cli, ["-v", "-vv", "--verbose"])


# Rule: deprecated=True warning unchanged
def s_deprecated_option():
    @click.command()
    @click.option("--output", deprecated=True)
    def cli(output):
        click.echo(f"output={output}")
    return _run(cli, ["--output", "x"])


# Rule: deprecated with reason unchanged
def s_deprecated_option_reason():
    @click.command()
    @click.option("--output", deprecated="Use --dest.")
    def cli(output):
        click.echo(f"output={output}")
    return _run(cli, ["--output", "x"])


# Rule: Value from envvar: no warning, source ENVIRONMENT
def s_envvar_source():
    @click.command()
    @click.option("-o", "--output", type=int, envvar="OUT_X")
    def cli(output):
        src = click.get_current_context().get_parameter_source("output")
        click.echo(f"output={output} src={src.name}")
    return _run(cli, [], env={"OUT_X": "3"})


# Rule: Envvar conversion error uses normal hint
def s_envvar_bad_value():
    @click.command()
    @click.option("-o", "--output", type=int, envvar="OUT_X", show_envvar=True)
    def cli(output):
        click.echo(f"output={output}")
    return _run(cli, [], env={"OUT_X": "nope"})


# Rule: auto envvar gives no warning
def s_auto_envvar():
    cli = _out_cmd()
    return _run(cli, [], env={"APP_OUTPUT": "9"}, auto_envvar_prefix="APP")


# Rule: default_map gives no warning
def s_default_map():
    cli = _out_cmd()
    return _run(cli, [], default_map={"output": 4})


# Rule: plain default, source DEFAULT
def s_default_source():
    return _run(_out_cmd(), [])


# Rule: prompt_required=False prompts with source PROMPT
def s_prompt_required_false():
    @click.command()
    @click.option("-o", "--output", type=int, prompt=True, prompt_required=False)
    def cli(output):
        src = click.get_current_context().get_parameter_source("output")
        click.echo(f"output={output} src={src.name}")
    return [_run(cli, ["--output"], input="7\n"), _run(cli, ["-o", "3"]), _run(cli, [])]


# Rule: MissingParameter uses normal message
def s_missing_required():
    @click.command()
    @click.option("-o", "--output", required=True)
    def cli(output):
        click.echo(output)
    return _run(cli, [])


# Rule: show_envvar appended to normal hint
def s_show_envvar_hint_cli():
    @click.command()
    @click.option("-o", "--output", type=int, envvar="OUT_Y", show_envvar=True)
    def cli(output):
        click.echo(output)
    return _run(cli, ["-o", "bad"])


# Rule: get_error_hint always returns normal hint
def s_get_error_hint():
    opt = click.Option(["-o", "--output"], envvar="E", show_envvar=True)
    opt2 = click.Option(["--colour/--no-colour"])
    return [opt.get_error_hint(None), opt2.get_error_hint(None)]


# Rule: to_info_dict has no new key
def s_to_info_dict():
    opt = click.Option(["-o", "--output"], type=int, help="Out.")
    d = opt.to_info_dict()
    return sorted(d.items(), key=lambda kv: kv[0])


# Rule: get_help_record / get_help_spec unchanged
def s_help_record_spec():
    cli = _colour_cmd()
    opt = click.Option(["-o", "--output"], type=int, help="Out.")
    with click.Context(cli) as ctx:
        return [opt.get_help_record(ctx), opt.get_help_spec(ctx), cli.params[0].get_help_record(ctx)]


# Rule: get_help_option_names unchanged
def s_help_option_names():
    @click.command(context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("-o", "--output")
    def cli(output):
        pass
    with click.Context(cli, help_option_names=["-h", "--help"]) as ctx:
        names = cli.get_help_option_names(ctx)
    return [names, _run(cli, ["-h"]), _run(cli, ["--bogus"])]


# Rule: help name taken by a real option is dropped as today
def s_help_name_taken_by_option():
    @click.command(context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("-h", "--host")
    def cli(host):
        click.echo(f"host={host}")
    return [_run(cli, ["-h", "x"]), _run(cli, ["--nope"])]


# Rule: Shell completion proposes option names as today
def s_completion_names():
    return _completions(_out_cmd(), [], "-")


# Rule: Completion: used option not proposed again
def s_completion_used_option():
    return _completions(_out_cmd(), ["--output", "3"], "--")


# Rule: Completion: multiple=True still proposed
def s_completion_multiple():
    @click.command()
    @click.option("-i", "--include", multiple=True)
    def cli(include):
        pass
    return _completions(cli, ["--include", "a"], "--")


# Rule: Groups: option only exists in declaring command
def s_group_option_scope():
    @click.group()
    def grp():
        click.echo("grp")

    @grp.command()
    @click.option("--output")
    def sub(output):
        click.echo(f"sub output={output}")
    return [_run(grp, ["sub", "--output", "x"]), _run(grp, ["--output", "x", "sub"])]


# Rule: Chain mode ordering unchanged
def s_chain_mode():
    @click.group(chain=True)
    @click.option("--level")
    def grp(level):
        click.echo(f"grp level={level}")

    @grp.command()
    @click.option("--name")
    def a(name):
        click.echo(f"a {name}")

    @grp.command()
    @click.option("--name")
    def b(name):
        click.echo(f"b {name}")
    return _run(grp, ["--level", "2", "a", "--name", "x", "b", "--name", "y"])


# Rule: token_normalize_func unchanged
def s_token_normalize():
    @click.command(context_settings={"token_normalize_func": lambda s: s.lower()})
    @click.option("-o", "--output")
    def cli(output):
        click.echo(f"output={output}")
    return [_run(cli, ["--OUTPUT", "a"]), _run(cli, ["-O", "b"])]


# Rule: Option with custom prefix works
def s_plus_prefix():
    @click.command()
    @click.option("+w", "--width", type=int)
    def cli(width):
        click.echo(f"width={width}")
    return [_run(cli, ["+w", "3"]), _run(cli, ["--width=4"])]


# Rule: Feature switches unchanged
def s_feature_switch():
    @click.command()
    @click.option("--upper", "transform", flag_value="upper", default=True)
    @click.option("--lower", "transform", flag_value="lower")
    def cli(transform):
        click.echo(f"t={transform}")
    return [_run(cli, []), _run(cli, ["--lower"]), _run(cli, ["--upper"])]


# Rule: ignore_unknown_options with combined short opts
def s_ignore_unknown():
    @click.command(context_settings={"ignore_unknown_options": True, "allow_extra_args": True})
    @click.option("-v", is_flag=True)
    @click.pass_context
    def cli(ctx, v):
        click.echo(f"v={v} args={ctx.args}")
    return _run(cli, ["-Xv"])


# Rule: parser parse_args still returns (opts, largs, order)
def s_parser_parse_args():
    @click.command()
    @click.option("-o", "--output")
    @click.argument("thing", required=False)
    def cli(output, thing):
        pass
    ctx = click.Context(cli)
    parser = cli.make_parser(ctx)
    res = parser.parse_args(["-o", "3", "a", "--output=4"])
    return [len(res), res[0], res[1], [p.name for p in res[2]]]


# Rule: add_option keeps positional and keyword arguments
def s_add_option_signature():
    sig = inspect.signature(click.parser._OptionParser.add_option)
    return [(n, p.kind.name, repr(p.default) if p.default is not p.empty else None) for n, p in sig.parameters.items()]


# Rule: callback BadParameter uses normal hint
def s_callback_error():
    def cb(ctx, param, value):
        if value == "bad":
            raise click.BadParameter("nope")
        return value

    @click.command()
    @click.option("-o", "--output", callback=cb)
    def cli(output):
        click.echo(output)
    return _run(cli, ["--output", "bad"])


# Rule: explicit param_hint is kept
def s_explicit_param_hint():
    def cb(ctx, param, value):
        raise click.BadParameter("nope", param_hint="'custom'")

    @click.command()
    @click.option("-o", "--output", callback=cb)
    def cli(output):
        click.echo(output)
    return _run(cli, ["-o", "x"])


# Rule: nargs errors unchanged
def s_nargs_error():
    @click.command()
    @click.option("-p", "--point", nargs=2, type=int)
    def cli(point):
        click.echo(repr(point))
    return [_run(cli, ["-p", "1"]), _run(cli, ["-p", "1", "x"]), _run(cli, ["--point", "1", "2"])]


# Rule: callback and is_eager invocation order
def s_callback_order():
    seen = []

    def mk(n):
        def cb(ctx, param, value):
            seen.append((n, value))
            return value
        return cb

    @click.command()
    @click.option("--a", callback=mk("a"))
    @click.option("--b", callback=mk("b"))
    @click.option("--e", is_eager=True, callback=mk("e"))
    def cli(a, b, e):
        pass
    r = _run(cli, ["--b", "1", "--a", "2", "--e", "3"])
    return [r, seen]


# Rule: resilient_parsing never fails/warns
def s_resilient_parsing():
    cli = _out_cmd()
    ctx = cli.make_context("cli", ["-o", "x"], resilient_parsing=True)
    return sorted(ctx.params.items())


# Rule: Secondary opts on non-bool option still TypeError
def s_secondary_non_bool():
    try:
        click.Option(["--a/--b"], type=int)
    except TypeError as e:
        return ("TypeError", str(e))
    return "no error"


# Rule: Argument still rejects unknown kwargs with TypeError
def s_argument_unknown_kwarg():
    try:
        click.Argument(["x"], multiple=True)
    except TypeError as e:
        return ("TypeError", str(e))
    return "no error"


# Rule: Option collision: later-registered wins (existing behaviour)
def s_option_collision():
    @click.command()
    @click.option("--x", "first")
    @click.option("--x", "second")
    def cli(first, second):
        click.echo(f"first={first} second={second}")
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        r = _run(cli, ["--x", "v"])
    return [r, sorted(set(str(x.message) for x in w))]


# Rule: Group help and usage unchanged
def s_group_help():
    @click.group()
    @click.option("-o", "--output", help="Out.")
    def grp(output):
        pass

    @grp.command()
    def sub():
        """Sub command."""
    return [_run(grp, ["--help"]), _run(grp, ["sub", "--help"])]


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
