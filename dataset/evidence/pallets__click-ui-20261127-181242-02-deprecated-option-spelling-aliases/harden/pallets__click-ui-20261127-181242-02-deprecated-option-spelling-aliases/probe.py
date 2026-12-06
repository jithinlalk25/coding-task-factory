import click
import io
import contextlib
from click.testing import CliRunner
from click.shell_completion import ShellComplete


def _run(cli, args, **kw):
    r = CliRunner().invoke(cli, args, **kw)
    return (r.exit_code, r.output)


def _exc(fn):
    try:
        fn()
        return "ok"
    except Exception as e:  # noqa: BLE001
        return type(e).__name__


def _example():
    @click.command()
    @click.option("-o", "--output", type=int, deprecated_opts=["--out", "-O"])
    def cli(output):
        click.echo(f"output={output}")
    return cli


def _src_cli():
    @click.command()
    @click.option("-v", is_flag=True)
    @click.option("-o", "--output", deprecated_opts=["--out", "-O"])
    @click.pass_context
    def cli(ctx, v, output):
        click.echo(f"output={output} v={v} src={ctx.get_parameter_source('output').name}")
    return cli


def _color_cli(entries):
    @click.command()
    @click.option("--color/--no-color", default=None, deprecated_opts=entries)
    def cli(color):
        click.echo(f"color={color}")
    return cli


def _complete(cli, args, incomplete):
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return [c.value for c in comp.get_completions(args, incomplete)]


# Example: conversion error through alias, warning + alias hint
def s_example_bad_int():
    return _run(_example(), ["-O", "x"])


# Warning text + replacement for long alias
def s_example_good_long():
    return _run(_example(), ["--out", "5"])


# Argument with deprecated_opts -> TypeError
def s_argument_typeerror():
    return _exc(lambda: click.Argument(["x"], deprecated_opts=["--x"]))


# deprecated_opts as str -> TypeError
def s_str_typeerror():
    return _exc(lambda: click.Option(["--output"], deprecated_opts="--out"))


# entry starting with alnum -> ValueError
def s_alnum_valueerror():
    return _exc(lambda: click.Option(["--output"], deprecated_opts=["out"]))


# split side starting with alnum -> ValueError
def s_alnum_split_side_valueerror():
    return _exc(lambda: click.Option(["--color/--no-color"], deprecated_opts=["--colour/no-colour"]))


# entry equals own opt -> ValueError
def s_equals_own_opt():
    return _exc(lambda: click.Option(["-o", "--output"], deprecated_opts=["-o"]))


# split side equals own secondary opt -> ValueError
def s_equals_secondary_split():
    return _exc(lambda: click.Option(["--color/--no-color"], deprecated_opts=["--colour/--no-color"]))


# unsplit entry equals secondary opt -> ValueError
def s_equals_secondary_unsplit():
    return _exc(lambda: click.Option(["--color/--no-color"], deprecated_opts=["--no-color"]))


# separator on non-flag -> TypeError
def s_sep_non_flag_typeerror():
    return _exc(lambda: click.Option(["--output"], deprecated_opts=["--a/--b"]))


# separator on is_flag without secondary -> TypeError
def s_sep_flag_no_secondary_typeerror():
    return _exc(lambda: click.Option(["--verbose"], is_flag=True, deprecated_opts=["--a/--b"]))


# valid construction does not raise
def s_valid_construction():
    return _exc(lambda: click.Option(["--color/--no-color"], deprecated_opts=["--colour/--no-colour", "-C"]))


# Option.deprecated_opts attribute: list, entries as given
def s_attr_list():
    o = click.Option(["--output"], deprecated_opts=("--out", "-O"))
    return (type(o.deprecated_opts).__name__, list(o.deprecated_opts))


# Option.deprecated_opts None -> []
def s_attr_none():
    a = click.Option(["--output"]).deprecated_opts
    b = click.Option(["--output"], deprecated_opts=None).deprecated_opts
    return (a, b)


# attribute keeps split entries as given (unstripped)
def s_attr_split_as_given():
    o = click.Option(["--color/--no-color"], deprecated_opts=[" --colour / --no-colour "])
    return list(o.deprecated_opts)


# split entry: right side means False, replacement is secondary
def s_flag_false_side():
    return _run(_color_cli(["--colour/--no-colour"]), ["--no-colour"])


# split entry: left side means True
def s_flag_true_side():
    return _run(_color_cli(["--colour/--no-colour"]), ["--colour"])


# empty left side
def s_flag_empty_left():
    cli = _color_cli(["/--nocolour"])
    return [_run(cli, ["--nocolour"]), _run(cli, ["--colour"])]


# empty right side
def s_flag_empty_right():
    cli = _color_cli(["--colour/"])
    return [_run(cli, ["--colour"]), _run(cli, ["--no-colour"])]


# no separator on bool flag with secondary -> True
def s_flag_no_sep_true():
    return _run(_color_cli(["--colour"]), ["--colour"])


# whitespace stripped around split sides
def s_flag_whitespace_strip():
    cli = _color_cli([" --colour / --no-colour "])
    return [_run(cli, ["--colour"]), _run(cli, ["--no-colour"])]


# split at first separator only
def s_flag_first_separator():
    return _exc(lambda: _color_cli(["--a/--b/--c"]))


# ';' separator when entry starts with '/'
def s_semicolon_separator():
    @click.command()
    @click.option("/debug;/nodebug", default=None, deprecated_opts=["/dbg;/nodbg"])
    def cli(debug):
        click.echo(f"debug={debug}")
    return [_run(cli, ["/nodbg"]), _run(cli, ["/dbg"])]


# replacement: longest opt
def s_replacement_longest():
    @click.command()
    @click.option("-o", "--output", "--outfile", deprecated_opts=["-O"])
    def cli(output):
        click.echo(f"output={output}")
    return _run(cli, ["-O", "a"])


# replacement: tie goes to first declared
def s_replacement_tie():
    @click.command()
    @click.option("--xyz", "--abc", "v", deprecated_opts=["--old"])
    def cli(v):
        click.echo(f"v={v}")
    return _run(cli, ["--old", "a"])


# replacement for false side: longest secondary, tie first declared
def s_replacement_false_tie():
    @click.command()
    @click.option("--on/--off", "--yes/--nah", "v", default=None, deprecated_opts=["--old-on/--old-off"])
    def cli(v):
        click.echo(f"v={v}")
    return [_run(cli, ["--old-off"]), _run(cli, ["--old-on"])]


# replacement for false side: longest secondary
def s_replacement_false_longest():
    @click.command()
    @click.option("-c/-C", "--color/--no-color", "v", default=None, deprecated_opts=["-k/-K"])
    def cli(v):
        click.echo(f"v={v}")
    return [_run(cli, ["-K"]), _run(cli, ["-k"])]


# warn once per distinct spelling, in order of first appearance
def s_warn_once_order():
    @click.command()
    @click.option("-o", "--output", multiple=True, deprecated_opts=["--out", "-O"])
    def cli(output):
        click.echo(f"output={output}")
    return [_run(cli, ["--out", "a", "--out", "b", "-O", "c"]), _run(cli, ["-O", "a", "--out", "b", "-O", "c"])]


# multiple appends in command-line order across spellings
def s_multiple_order():
    @click.command()
    @click.option("-o", "--output", multiple=True, deprecated_opts=["--out", "-O"])
    def cli(output):
        click.echo(f"output={output}")
    return _run(cli, ["--output", "a", "-O", "b", "--out", "c", "-o", "d"])


# warn again on each new invocation of same command object
def s_warn_each_invocation():
    cli = _example()
    return [_run(cli, ["-O", "1"]), _run(cli, ["-O", "2"])]


# resilient_parsing: no warning
def s_resilient_no_warn():
    cli = _example()
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf), contextlib.redirect_stdout(io.StringIO()):
        ctx = cli.make_context("cli", ["-O", "5"], resilient_parsing=True)
    return (buf.getvalue(), ctx.params)


# parser error: no warnings at all, names typed alias
def s_parser_error_requires_arg():
    return [_run(_example(), ["--out"]), _run(_example(), ["-O", "1", "--out"])]


# parser error: flag alias does not take a value
def s_parser_error_no_value():
    return _run(_color_cli(["--colour/--no-colour"]), ["--colour=1"])


# parser error on unknown option after alias: no warnings
def s_parser_error_unknown_after_alias():
    return _run(_example(), ["-O", "1", "--bogus"])


# last spelling primary -> normal hint
def s_hint_last_primary():
    return _run(_example(), ["-O", "1", "--output", "x"])


# last spelling alias -> alias hint
def s_hint_last_alias():
    return _run(_example(), ["--output", "1", "--out", "x"])


# callback BadParameter without hint -> alias hint
def s_hint_callback():
    def cb(ctx, param, value):
        if value is not None:
            raise click.BadParameter("nope")
        return value
    @click.command()
    @click.option("-o", "--output", callback=cb, deprecated_opts=["-O"])
    def cli(output):
        click.echo("ran")
    return _run(cli, ["-O", "1"])


# explicit param_hint kept
def s_hint_explicit():
    def cb(ctx, param, value):
        if value is not None:
            raise click.BadParameter("nope", param_hint="'custom'")
        return value
    @click.command()
    @click.option("-o", "--output", callback=cb, deprecated_opts=["-O"])
    def cli(output):
        click.echo("ran")
    return _run(cli, ["-O", "1"])


# MissingParameter from callback -> normal message
def s_hint_missing_parameter():
    def cb(ctx, param, value):
        if value is not None:
            raise click.MissingParameter(ctx=ctx, param=param)
        return value
    @click.command()
    @click.option("-o", "--output", callback=cb, deprecated_opts=["-O"])
    def cli(output):
        click.echo("ran")
    return _run(cli, ["-O", "1"])


# nargs/tuple conversion error -> alias hint
def s_hint_nargs_conversion():
    @click.command()
    @click.option("--pt", nargs=2, type=int, deprecated_opts=["--point"])
    def cli(pt):
        click.echo(f"pt={pt}")
    return [_run(cli, ["--point", "1", "x"]), _run(cli, ["--point", "1"]), _run(cli, ["--point", "1", "2"])]


# show_envvar appended to alias hint
def s_hint_show_envvar():
    @click.command()
    @click.option("-o", "--output", type=int, envvar="OUT", show_envvar=True, deprecated_opts=["-O"])
    def cli(output):
        click.echo(f"output={output}")
    return _run(cli, ["-O", "x"])


# envvar source -> no warning, normal hint
def s_envvar_source():
    @click.command()
    @click.option("-o", "--output", type=int, envvar="OUT", deprecated_opts=["-O"])
    def cli(output):
        click.echo(f"output={output}")
    return [_run(cli, [], env={"OUT": "x"}), _run(cli, [], env={"OUT": "3"}), _run(cli, ["-O", "4"], env={"OUT": "3"})]


# auto envvar -> no warning
def s_auto_envvar():
    return _run(_example(), [], auto_envvar_prefix="CLI", env={"CLI_OUTPUT": "5"})


# default_map and default -> no warning
def s_default_map_and_default():
    @click.command(context_settings={"default_map": {"output": "7"}})
    @click.option("-o", "--output", type=int, deprecated_opts=["-O"])
    @click.option("--other", default="d", deprecated_opts=["--oth"])
    def cli(output, other):
        click.echo(f"output={output} other={other}")
    return _run(cli, [])


# get_error_hint always normal
def s_get_error_hint():
    seen = []
    def cb(ctx, param, value):
        seen.append(param.get_error_hint(ctx))
        return value
    @click.command()
    @click.option("-o", "--output", callback=cb, deprecated_opts=["-O"])
    def cli(output):
        pass
    r = _run(cli, ["-O", "1"])
    return (r, seen)


# standalone_mode=False: BadParameter param_hint set
def s_standalone_false():
    cli = _example()
    buf = io.StringIO()
    try:
        with contextlib.redirect_stderr(buf), contextlib.redirect_stdout(io.StringIO()):
            cli.main(["-O", "x"], prog_name="cli", standalone_mode=False)
        return ("noexc", buf.getvalue())
    except click.BadParameter as e:
        return (type(e).__name__, e.param_hint, e.format_message(), buf.getvalue())


# input forms and source COMMANDLINE
def s_input_forms():
    cli = _src_cli()
    return [_run(cli, a) for a in (["--out", "a"], ["--out=b"], ["-O", "c"], ["-Od"], ["-vO", "e"])]


# last occurrence wins across spellings
def s_last_wins():
    return [_run(_example(), ["-O", "1", "--output", "2", "--out", "3"]), _run(_example(), ["--out", "1", "-o", "2"])]


# flag last wins across spellings
def s_flag_last_wins():
    cli = _color_cli(["--colour/--no-colour"])
    return [_run(cli, ["--colour", "--no-color"]), _run(cli, ["--no-colour", "--color"]), _run(cli, ["--colour", "--no-colour"])]


# count counts every spelling; warn once per spelling
def s_count():
    @click.command()
    @click.option("-v", "--verbose", count=True, deprecated_opts=["-V", "--verb"])
    def cli(verbose):
        click.echo(f"verbose={verbose}")
    return _run(cli, ["-vVV", "--verb", "--verbose"])


# is_eager and callback order include alias uses
def s_eager_order():
    order = []
    def cb(ctx, param, value):
        order.append((param.name, value))
        return value
    @click.command()
    @click.option("--a", is_eager=True, callback=cb, deprecated_opts=["--aa"])
    @click.option("--b", is_eager=True, callback=cb, deprecated_opts=["--bb"])
    @click.option("--c", callback=cb, deprecated_opts=["--cc"])
    @click.option("--d", callback=cb, deprecated_opts=["--dd"])
    def cli(a, b, c, d):
        pass
    r = _run(cli, ["--dd", "4", "--bb", "1", "--a", "2", "--c", "3"])
    return (r, order)


# deprecated=True: spelling warning first, then option warning
def s_deprecated_true():
    @click.command()
    @click.option("-o", "--output", deprecated=True, deprecated_opts=["-O"])
    def cli(output):
        click.echo(f"output={output}")
    return [_run(cli, ["-O", "1"]), _run(cli, ["-o", "1"])]


# prompt_required=False alias without value: warn then prompt, source PROMPT
def s_prompt_alias():
    @click.command()
    @click.option("-o", "--output", prompt=True, prompt_required=False, deprecated_opts=["-O"])
    @click.pass_context
    def cli(ctx, output):
        click.echo(f"output={output} src={ctx.get_parameter_source('output').name}")
    return [_run(cli, ["-O"], input="7\n"), _run(cli, ["-O", "8"]), _run(cli, [])]


# prompt invalid value: no alias hint (source PROMPT)
def s_prompt_alias_invalid():
    @click.command()
    @click.option("-o", "--output", type=int, prompt=True, prompt_required=False, deprecated_opts=["-O"])
    def cli(output):
        click.echo(f"output={output}")
    return _run(cli, ["-O"], input="x\n5\n")


# help output identical
def s_help_identical():
    @click.command()
    @click.option("-o", "--output", type=int, help="Out.", show_default=True, default=1)
    @click.option("--color/--no-color")
    def a(output, color):
        pass
    @click.command()
    @click.option("-o", "--output", type=int, help="Out.", show_default=True, default=1, deprecated_opts=["--out", "-O"])
    @click.option("--color/--no-color", deprecated_opts=["--colour/--no-colour"])
    def b(output, color):
        pass
    ra = _run(a, ["--help"], prog_name="cli") if False else _run(a, ["--help"])
    rb = _run(b, ["--help"])
    return (ra[1].replace("Usage: a", "Usage: X") == rb[1].replace("Usage: b", "Usage: X"), rb)


# to_info_dict, help record, help option names identical
def s_info_dict_identical():
    pa = click.Option(["-o", "--output"], type=int)
    pb = click.Option(["-o", "--output"], type=int, deprecated_opts=["--out", "-O"])
    ca = click.Command("cli", params=[pa])
    cb = click.Command("cli", params=[pb])
    ctxa = click.Context(ca, info_name="cli")
    ctxb = click.Context(cb, info_name="cli")
    da = pa.to_info_dict()
    db = pb.to_info_dict()
    return {
        "info_equal": da == db,
        "keys": sorted(db.keys()),
        "cmd_info_equal": ca.to_info_dict(ctxa) == cb.to_info_dict(ctxb),
        "help_record": [pa.get_help_record(ctxa), pb.get_help_record(ctxb)],
        "help_names": [ca.get_help_option_names(ctxa), cb.get_help_option_names(ctxb)],
        "opts": [pb.opts, pb.secondary_opts],
    }


# usage / missing error output identical
def s_missing_identical():
    @click.command()
    @click.option("-o", "--output", required=True, deprecated_opts=["-O"])
    def cli(output):
        pass
    return _run(cli, [])


# completion never proposes aliases
def s_completion_no_alias():
    cli = _example()
    return [_complete(cli, [], "-"), _complete(cli, [], "--o"), _complete(cli, [], "-O")]


# completion: alias use counts as using option
def s_completion_used_alias():
    cli = _example()
    return [_complete(cli, ["--out", "1"], "-"), _complete(cli, ["-O", "1"], "--")]


# completion: multiple=True still proposes primary after alias use
def s_completion_multiple():
    @click.command()
    @click.option("-o", "--output", multiple=True, deprecated_opts=["--out"])
    def cli(output):
        pass
    return _complete(cli, ["--out", "1"], "-")


# completion: flag alias used hides primary/secondary names
def s_completion_flag_alias():
    cli = _color_cli(["--colour/--no-colour"])
    return [_complete(cli, [], "--"), _complete(cli, ["--no-colour"], "--")]


# completion: value after alias
def s_completion_alias_value():
    @click.command()
    @click.option("--output", type=click.Choice(["aa", "bb"]), deprecated_opts=["--out"])
    def cli(output):
        pass
    return _complete(cli, ["--out"], "")


# did you mean excludes aliases
def s_did_you_mean():
    return [_run(_example(), ["--outpt", "1"]), _run(_example(), ["--outt", "1"])]


# help option name equal to alias: dropped, parses as alias
def s_help_option_alias():
    @click.command(context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("--height", type=int, deprecated_opts=["-h"])
    def cli(height):
        click.echo(f"height={height}")
    return [_run(cli, ["-h", "3"]), _run(cli, ["-h", "x"]), _run(cli, ["--help"])]


# Try line uses remaining help name
def s_help_option_try_remaining():
    @click.command(context_settings={"help_option_names": ["--help", "-h"]})
    @click.option("--hh", deprecated_opts=["--help"])
    def cli(hh):
        click.echo(f"hh={hh}")
    return [_run(cli, ["--bogus"]), _run(cli, ["--help", "v"]), _run(cli, ["-h"])]


# all help names dropped: no help option
def s_help_option_none_left():
    @click.command(context_settings={"help_option_names": ["--help"]})
    @click.option("--hh", deprecated_opts=["--help"])
    def cli(hh):
        click.echo(f"hh={hh}")
    ctx = click.Context(cli, info_name="cli", help_option_names=["--help"])
    return [_run(cli, ["--help", "3"]), _run(cli, ["--bogus"]), [p.name for p in cli.get_params(ctx)], cli.get_help(ctx)]


# help option name equal to false side of split alias
def s_help_option_false_side():
    @click.command(context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("--x/--no-x", default=None, deprecated_opts=["--yes-x/-h"])
    def cli(x):
        click.echo(f"x={x}")
    return [_run(cli, ["-h"]), _run(cli, ["--help"])]


# group alias scope: not available in subcommand
def s_group_scope():
    @click.group()
    @click.option("--output", deprecated_opts=["--out"])
    def grp(output):
        click.echo(f"grp output={output}")
    @grp.command()
    def sub():
        click.echo("sub")
    return [_run(grp, ["sub", "--out", "1"]), _run(grp, ["--out", "1", "sub"])]


# subcommand alias not available at group level
def s_sub_scope():
    @click.group()
    def grp():
        pass
    @grp.command()
    @click.option("--output", deprecated_opts=["--out"])
    def sub(output):
        click.echo(f"sub output={output}")
    return [_run(grp, ["--out", "1", "sub"]), _run(grp, ["sub", "--out", "1"])]


# nested groups: group and sub warnings in order
def s_nested_groups():
    @click.group()
    @click.option("--g", deprecated_opts=["--gg"])
    def outer(g):
        click.echo(f"outer g={g}")
    @outer.group()
    @click.option("--h", deprecated_opts=["--hh"])
    def inner(h):
        click.echo(f"inner h={h}")
    @inner.command()
    @click.option("--k", deprecated_opts=["--kk"])
    def leaf(k):
        click.echo(f"leaf k={k}")
    return _run(outer, ["--gg", "1", "inner", "--hh", "2", "leaf", "--kk", "3"])


# chain mode: all warnings before callbacks
def s_chain_mode():
    @click.group(chain=True)
    def grp():
        pass
    @grp.command()
    @click.option("--a-val", deprecated_opts=["--aa"])
    def a(a_val):
        click.echo(f"a={a_val}")
    @grp.command()
    @click.option("--b-val", deprecated_opts=["--bb"])
    def b(b_val):
        click.echo(f"b={b_val}")
    return [_run(grp, ["a", "--aa", "1", "b", "--bb", "2"]), _run(grp, ["b", "--bb", "2", "a", "--aa", "1", "a", "--aa", "3"])]


# alias with new prefix
def s_new_prefix():
    @click.command()
    @click.option("-o", "--output", deprecated_opts=["+O"])
    def cli(output):
        click.echo(f"output={output}")
    return [_run(cli, ["+O", "3"]), _run(cli, ["+O3"])]


# token_normalize_func: matched after normalization, warning names declared alias
def s_token_normalize():
    @click.command(context_settings={"token_normalize_func": lambda s: s.lower()})
    @click.option("--output", deprecated_opts=["--Out"])
    def cli(output):
        click.echo(f"output={output}")
    return [_run(cli, ["--OUT", "3"]), _run(cli, ["--out", "4"])]


# alias collides with later option: later wins, no error
def s_collision_later_primary():
    pa = click.Option(["--a"], deprecated_opts=["--x"])
    pb = click.Option(["--x"])
    cmd = click.Command("cli", params=[pa, pb], callback=lambda a, x: click.echo(f"a={a} x={x}"))
    return _run(cmd, ["--x", "1"])


# alias registered later wins over primary
def s_collision_later_alias():
    pb = click.Option(["--x"])
    pa = click.Option(["--a"], deprecated_opts=["--x"])
    cmd = click.Command("cli", params=[pb, pa], callback=lambda x, a: click.echo(f"a={a} x={x}"))
    return _run(cmd, ["--x", "1"])


# feature switch via alias
def s_feature_switch():
    @click.command()
    @click.option("--json", "fmt", flag_value="json", deprecated_opts=["--js"])
    @click.option("--xml", "fmt", flag_value="xml", default=True)
    def cli(fmt):
        click.echo(f"fmt={fmt}")
    return [_run(cli, ["--js"]), _run(cli, []), _run(cli, ["--js", "--xml"])]


# ignore_unknown_options with -XO
def s_ignore_unknown():
    @click.command(context_settings={"ignore_unknown_options": True, "allow_extra_args": True})
    @click.option("-o", "--output", deprecated_opts=["-O"])
    @click.pass_context
    def cli(ctx, output):
        click.echo(f"output={output} args={ctx.args}")
    return _run(cli, ["-XO", "5"])


# is_flag without secondary, alias without separator
def s_flag_no_secondary_alias():
    @click.command()
    @click.option("--verbose", is_flag=True, deprecated_opts=["--verb", "-V"])
    def cli(verbose):
        click.echo(f"verbose={verbose}")
    return [_run(cli, ["--verb"]), _run(cli, ["-V"]), _run(cli, [])]


# group alias + sub alias warnings both, group first
def s_group_and_sub_warnings():
    @click.group()
    @click.option("--g", deprecated_opts=["--gg"])
    def grp(g):
        click.echo(f"grp g={g}")
    @grp.command()
    @click.option("--s", deprecated_opts=["--ss"])
    def sub(s):
        click.echo(f"sub s={s}")
    return _run(grp, ["--gg", "1", "sub", "--ss", "2"])


# warning styled red
def s_warning_red():
    r = CliRunner().invoke(_example(), ["-O", "5"], color=True)
    return (r.exit_code, r.output)


# warning goes to stderr, not stdout
def s_warning_stderr():
    r = CliRunner().invoke(_example(), ["-O", "5"])
    try:
        return (r.exit_code, r.stdout, r.stderr)
    except Exception as e:  # noqa: BLE001
        return (r.exit_code, "stderr-unavailable", type(e).__name__)


# parser parse_args returns 3-tuple with alias mapped to dest
def s_parser_parse_args():
    cmd = _example()
    ctx = click.Context(cmd, info_name="cli")
    parser = cmd.make_parser(ctx)
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        r = parser.parse_args(["-O", "1", "--out=2", "rest"])
    opts, largs, order = r
    return (len(r), opts, largs, [p.name for p in order])


# add_option keeps positional signature
def s_parser_add_option_positional():
    cmd = _example()
    ctx = click.Context(cmd, info_name="cli")
    parser = cmd.make_parser(ctx)
    parser.add_option(click.Option(["--zz"]), ["--zz"], "zz", "store", 1)
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        opts, largs, order = parser.parse_args(["--zz", "q"])
    return (opts, largs, [p.name for p in order])


# multiple nargs through alias
def s_multiple_nargs():
    @click.command()
    @click.option("--pt", nargs=2, type=int, multiple=True, deprecated_opts=["--point"])
    def cli(pt):
        click.echo(f"pt={pt}")
    return _run(cli, ["--point", "1", "2", "--pt", "3", "4", "--point", "5", "6"])


# conversion error on flag-value via choice through alias in multiple
def s_choice_alias_error():
    @click.command()
    @click.option("-m", "--mode", type=click.Choice(["a", "b"]), multiple=True, deprecated_opts=["--md"])
    def cli(mode):
        click.echo(f"mode={mode}")
    return [_run(cli, ["--md", "a", "-m", "z"]), _run(cli, ["-m", "a", "--md", "z"])]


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
