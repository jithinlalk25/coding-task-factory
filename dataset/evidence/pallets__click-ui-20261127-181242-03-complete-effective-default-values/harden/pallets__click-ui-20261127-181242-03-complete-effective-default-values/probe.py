import contextlib
import enum
import os

import click
from click.core import ParameterSource
from click.shell_completion import CompletionItem, ShellComplete
from click.testing import CliRunner


class Color(enum.Enum):
    RED = "r"
    GREEN = "g"
    BLUE = "b"


@contextlib.contextmanager
def envset(**kw):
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


def _src(i):
    s = i.source
    if s is None:
        return None
    return getattr(s, "name", repr(s))


def _items(lst, full=False):
    out = []
    for i in lst:
        t = (i.value, i.help, _src(i))
        if full:
            t = (i.type,) + t
        out.append(t)
    return out


def comp(cli, args, incomplete, ctx_args=None, env=None, full=False):
    with envset(**(env or {})):
        sc = ShellComplete(cli, dict(ctx_args or {}), "cli", "_CLI_COMPLETE")
        res = sc.get_completions(list(args), incomplete)
    return _items(res, full)


def shell(cli, sh, words, cword, env=None, **extra):
    e = {"_CLI_COMPLETE": f"{sh}_complete", "COMP_WORDS": words, "COMP_CWORD": cword}
    e.update(env or {})
    r = CliRunner().invoke(cli, [], env=e, prog_name="cli", **extra)
    return (r.exit_code, r.output)


def ex_cmd(cd=True):
    @click.command("cli", complete_defaults=cd)
    @click.option("--port", type=int, default=8080)
    @click.option("--color", type=click.Choice(["red", "green", "blue"]), default="green")
    def cli(port, color):
        pass

    return cli


def port_cmd(cd=True, **kw):
    @click.command("cli", complete_defaults=cd)
    @click.option("--port", type=int, **kw)
    def cli(port):
        pass

    return cli


# format_value on base types
def s_fmt_base():
    return [
        click.INT.format_value(80, None, None),
        click.FLOAT.format_value(1.5, None, None),
        click.STRING.format_value("", None, None),
        click.STRING.format_value(None, None, None),
        click.INT.format_value(None, None, None),
        click.IntRange(0, 9).format_value(3, None, None),
        click.Path().format_value("a/b", None, None),
    ]


# Choice.format_value with enum and None
def s_fmt_choice_enum():
    ctx = click.Context(click.Command("x"))
    t = click.Choice(Color)
    return [t.format_value(Color.RED, None, ctx), t.format_value(None, None, ctx)]


# Choice.format_value case-insensitive normalization
def s_fmt_choice_casefold():
    ctx = click.Context(click.Command("x"))
    t = click.Choice(["foo", "bar"], case_sensitive=False)
    return [t.format_value("Foo", None, ctx), t.format_value("foo", None, ctx)]


# Choice.format_value uses ctx token_normalize_func
def s_fmt_choice_token_normalize():
    ctx = click.Context(click.Command("x"), token_normalize_func=str.upper)
    t = click.Choice(["A", "B"])
    return t.format_value("a", None, ctx)


# Choice.format_value plain case-sensitive
def s_fmt_choice_plain():
    ctx = click.Context(click.Command("x"))
    return click.Choice(["red", "Green"]).format_value("Green", None, ctx)


# BoolParamType.format_value rules
def s_fmt_bool():
    vals = [True, False, "yes", " On ", "0", "FALSE", "maybe", None, 1, 0, 1.0, ""]
    out = []
    for v in vals:
        try:
            out.append(click.BOOL.format_value(v, None, None))
        except Exception as e:
            out.append("EXC " + type(e).__name__)
    return out


# File.format_value always None
def s_fmt_file():
    f = click.File()
    return [f.format_value("-", None, None), f.format_value("x.txt", None, None), f.format_value(None, None, None)]


# Example: --port default
def s_ex_port():
    return comp(ex_cmd(), ["--port"], "")


# Example: --color default first, dedup
def s_ex_color():
    return comp(ex_cmd(), ["--color"], "", full=True)


# Example: prefix mismatch on color
def s_ex_color_b():
    return comp(ex_cmd(), ["--color"], "b")


# Prefix match with dedup leaves only default item
def s_color_g():
    return comp(ex_cmd(), ["--color"], "g", full=True)


# Prefix match on port partial
def s_port_prefix():
    c = ex_cmd()
    return [comp(c, ["--port"], "80"), comp(c, ["--port"], "8080"), comp(c, ["--port"], "9"), comp(c, ["--port"], "80801")]


# Prefix check is case-sensitive
def s_prefix_case_sensitive():
    @click.command("cli", complete_defaults=True)
    @click.option("--name", default="Hello")
    def cli(name):
        pass

    return [comp(cli, ["--name"], "h"), comp(cli, ["--name"], "H")]


# complete_defaults=False unchanged
def s_disabled():
    c = ex_cmd(False)
    return [comp(c, ["--port"], ""), comp(c, ["--color"], "", full=True)]


# Explicit env var label and converted value
def s_env_explicit():
    c = port_cmd(envvar="PROBE_PORT", default=1)
    return comp(c, ["--port"], "", env={"PROBE_PORT": "0080"})


# Envvar list: first non-empty name
def s_env_list_first():
    c = port_cmd(envvar=["", "PROBE_PA", "PROBE_PB"], default=1)
    return comp(c, ["--port"], "", env={"PROBE_PA": "5"})


# Envvar list: value from later var, label is first non-empty
def s_env_list_second_set():
    c = port_cmd(envvar=["", "PROBE_QA", "PROBE_QB"], default=1)
    return comp(c, ["--port"], "", env={"PROBE_QB": "6"})


# Auto envvar name
def s_env_auto():
    c = port_cmd(default=1)
    return comp(c, ["--port"], "", ctx_args={"auto_envvar_prefix": "CLI"}, env={"CLI_PORT": "7"})


# Empty explicit envvar falls back to auto name
def s_env_empty_explicit_auto():
    c = port_cmd(envvar="", default=1)
    return comp(c, ["--port"], "", ctx_args={"auto_envvar_prefix": "CLI"}, env={"CLI_PORT": "17"})


# Auto envvar name in subcommand
def s_env_auto_sub():
    @click.group("cli")
    def cli():
        pass

    @cli.command("sub", complete_defaults=True)
    @click.option("--port", type=int, default=1)
    def sub(port):
        pass

    return comp(cli, ["sub", "--port"], "", ctx_args={"auto_envvar_prefix": "CLI"}, env={"CLI_SUB_PORT": "0011"})


# default_map label and conversion
def s_default_map():
    c = port_cmd(default=1)
    return comp(c, ["--port"], "", ctx_args={"default_map": {"port": "0042"}})


# default_map without a default
def s_default_map_no_default():
    c = port_cmd()
    return comp(c, ["--port"], "", ctx_args={"default_map": {"port": 3}})


# Nested default_map for subcommand
def s_default_map_nested():
    @click.group("cli")
    def cli():
        pass

    @cli.command("sub", complete_defaults=True)
    @click.option("--port", type=int, default=1)
    def sub(port):
        pass

    return comp(cli, ["sub", "--port"], "", ctx_args={"default_map": {"sub": {"port": 9}}})


# Nested default_map three levels deep
def s_default_map_deep():
    @click.group("cli")
    def cli():
        pass

    @cli.group("inner")
    def inner():
        pass

    @inner.command("leaf", complete_defaults=True)
    @click.option("--port", type=int, default=1)
    def leaf(port):
        pass

    return comp(cli, ["inner", "leaf", "--port"], "", ctx_args={"default_map": {"inner": {"leaf": {"port": "07"}}}})


# Precedence env > default_map > default
def s_precedence_env():
    c = port_cmd(envvar="PROBE_PREC", default=3)
    return comp(c, ["--port"], "", ctx_args={"default_map": {"port": 2}}, env={"PROBE_PREC": "1"})


# Precedence default_map > default
def s_precedence_map():
    c = port_cmd(envvar="PROBE_PREC2", default=3)
    return comp(c, ["--port"], "", ctx_args={"default_map": {"port": 2}})


# Empty env var is treated as unset
def s_env_empty_value():
    c = port_cmd(envvar="PROBE_EMPTY", default=3)
    return comp(c, ["--port"], "", ctx_args={"default_map": {"port": 2}}, env={"PROBE_EMPTY": ""})


# Callable default rendered
def s_callable_default():
    c = port_cmd(default=lambda: 42)
    return comp(c, ["--port"], "")


# Callable default returning None -> no item
def s_callable_default_none():
    c = port_cmd(default=lambda: None)
    return comp(c, ["--port"], "")


# Falsy values still offered (0, '', False)
def s_falsy_defaults():
    @click.command("cli", complete_defaults=True)
    @click.option("--n", type=int, default=0)
    @click.option("--s", default="")
    @click.option("--b", type=bool, default=False)
    def cli(n, s, b):
        pass

    return [comp(cli, ["--n"], ""), comp(cli, ["--s"], ""), comp(cli, ["--b"], ""), comp(cli, ["--b"], "f"), comp(cli, ["--b"], "t")]


# Float and IntRange clamp converted values
def s_converted_types():
    @click.command("cli", complete_defaults=True)
    @click.option("--f", type=float, default="1.50")
    @click.option("--r", type=click.IntRange(0, 10, clamp=True), envvar="PROBE_R", default=5)
    def cli(f, r):
        pass

    return [comp(cli, ["--f"], ""), comp(cli, ["--r"], "", env={"PROBE_R": "50"})]


# Bool from default_map and env
def s_bool_sources():
    @click.command("cli", complete_defaults=True)
    @click.option("--b", type=bool, envvar="PROBE_B")
    def cli(b):
        pass

    return [comp(cli, ["--b"], "", ctx_args={"default_map": {"b": "yes"}}), comp(cli, ["--b"], "", env={"PROBE_B": "0"})]


# Value given on command line -> no default item
def s_cmdline_given():
    return comp(ex_cmd(), ["--port", "5", "--port"], "")


# Other option given on command line does not affect
def s_other_given():
    return comp(ex_cmd(), ["--port", "5", "--color"], "")


# multiple=True -> no item
def s_multiple():
    @click.command("cli", complete_defaults=True)
    @click.option("--c", type=click.Choice(["a", "b"]), multiple=True, default=["a"])
    @click.option("--p", type=int, multiple=True, default=[1])
    def cli(c, p):
        pass

    return [comp(cli, ["--c"], "", full=True), comp(cli, ["--p"], "", ctx_args={"default_map": {"p": [3]}})]


# nargs != 1 -> no item
def s_nargs2():
    @click.command("cli", complete_defaults=True)
    @click.option("--c", type=click.Choice(["a", "b"]), nargs=2, default=("a", "b"))
    @click.option("--pair", type=(str, int), default=("x", 1))
    def cli(c, pair):
        pass

    return [comp(cli, ["--c"], "", full=True), comp(cli, ["--pair"], "")]


# expose_value=False -> no item
def s_expose_false():
    c = click.Command("cli", complete_defaults=True, params=[click.Option(["--port"], type=int, default=5, expose_value=False)])
    return comp(c, ["--port"], "")


# default None -> no item
def s_none_default():
    return comp(port_cmd(), ["--port"], "")


# Invalid env var -> no item, no error
def s_invalid_env():
    c = port_cmd(envvar="PROBE_BAD", default=1)
    return comp(c, ["--port"], "", env={"PROBE_BAD": "abc"})


# Invalid default_map -> no item, no error
def s_invalid_default_map():
    c = port_cmd(default=1)
    return comp(c, ["--port"], "", ctx_args={"default_map": {"port": "xyz"}})


# Invalid default -> no item, no error
def s_invalid_default():
    c = port_cmd(default="abc")
    return comp(c, ["--port"], "")


# Invalid Choice default_map -> choices unchanged
def s_invalid_choice_map():
    return comp(ex_cmd(), ["--color"], "", ctx_args={"default_map": {"color": "purple"}}, full=True)


# File type -> no item, file marker kept
def s_file_type():
    @click.command("cli", complete_defaults=True)
    @click.option("--f", type=click.File(), default="-")
    def cli(f):
        pass

    return comp(cli, ["--f"], "", full=True)


# Path type: default item then file marker kept
def s_path_type():
    @click.command("cli", complete_defaults=True)
    @click.option("--p", type=click.Path(), default="foo")
    @click.option("--d", type=click.Path(file_okay=False), default="dd")
    def cli(p, d):
        pass

    return [comp(cli, ["--p"], "", full=True), comp(cli, ["--p"], "fo", full=True), comp(cli, ["--d"], "", full=True)]


# Hidden option still gets default item
def s_hidden_value():
    @click.command("cli", complete_defaults=True)
    @click.option("--secret", default="s3", hidden=True)
    def cli(secret):
        pass

    return comp(cli, ["--secret"], "")


# Option-name completion unchanged (hidden skipped, used skipped)
def s_option_names():
    def mk(cd):
        @click.command("cli", complete_defaults=cd)
        @click.option("--port", type=int, default=1)
        @click.option("--tag", multiple=True, default=["a"])
        @click.option("--secret", default="s", hidden=True)
        def cli(port, tag, secret):
            pass

        return cli

    a = [comp(mk(True), [], "--"), comp(mk(True), ["--port", "1", "--tag", "x"], "--")]
    b = [comp(mk(False), [], "--"), comp(mk(False), ["--port", "1", "--tag", "x"], "--")]
    return [a, a == b]


# prompt=True: no prompting, default offered
def s_prompt_option():
    @click.command("cli", complete_defaults=True)
    @click.option("--port", type=int, default=5, prompt=True)
    def cli(port):
        pass

    with CliRunner().isolation(input="99\n") as (out, err):
        r = comp(cli, ["--port"], "")
        printed = out.getvalue()
    return [r, printed]


# --port= and --port=80 equivalent
def s_equals_form():
    c = ex_cmd()
    return [comp(c, [], "--port="), comp(c, [], "--port=80"), comp(c, [], "--color="), comp(c, [], "--color=g")]


# Equals form equality check
def s_equals_same():
    c = ex_cmd()
    return [comp(c, [], "--port=") == comp(c, ["--port"], ""), comp(c, [], "--color=b") == comp(c, ["--color"], "b")]


# Scope: group setting not inherited
def s_scope_group_not_inherited():
    @click.group("cli", complete_defaults=True)
    @click.option("--gport", type=int, default=1)
    def cli(gport):
        pass

    @cli.command("sub")
    @click.option("--port", type=int, default=2)
    def sub(port):
        pass

    return [comp(cli, ["sub", "--port"], ""), comp(cli, ["--gport"], ""), comp(cli, ["sub", "--port"], "", ctx_args={"default_map": {"sub": {"port": 4}}})]


# Scope: subcommand setting works under plain group
def s_scope_sub_under_plain():
    @click.group("cli")
    @click.option("--gport", type=int, default=1)
    def cli(gport):
        pass

    @cli.command("sub", complete_defaults=True)
    @click.option("--port", type=int, default=2)
    def sub(port):
        pass

    return [comp(cli, ["sub", "--port"], ""), comp(cli, ["--gport"], ""), comp(cli, ["--gport", "3", "sub", "--port"], "")]


# Scope: Group.group(complete_defaults=True) with plain leaf
def s_scope_nested_group():
    @click.group("cli")
    def cli():
        pass

    @cli.group("mid", complete_defaults=True)
    @click.option("--m", default="mm")
    def mid(m):
        pass

    @mid.command("leaf")
    @click.option("--port", type=int, default=2)
    def leaf(port):
        pass

    return [comp(cli, ["mid", "--m"], ""), comp(cli, ["mid", "leaf", "--port"], "")]


# Chain mode uses each subcommand's own setting
def s_chain():
    @click.group("cli", chain=True)
    def cli():
        pass

    @cli.command("a", complete_defaults=True)
    @click.option("--x", type=int, default=1)
    def a(x):
        pass

    @cli.command("b")
    @click.option("--y", type=int, default=2)
    def b(y):
        pass

    return [comp(cli, ["a", "b", "--y"], ""), comp(cli, ["b", "a", "--x"], ""), comp(cli, ["a", "--x"], ""), comp(cli, ["b", "--y"], "")]


# Chain group with complete_defaults on group only
def s_chain_group_only():
    @click.group("cli", chain=True, complete_defaults=True)
    def cli():
        pass

    @cli.command("a")
    @click.option("--x", type=int, default=1)
    def a(x):
        pass

    return comp(cli, ["a", "--x"], "")


# CommandCollection: subcommand's own setting counts
def s_command_collection():
    @click.group()
    def src():
        pass

    @src.command("run", complete_defaults=True)
    @click.option("--n", type=int, default=3)
    def run(n):
        pass

    @src.command("walk")
    @click.option("--n", type=int, default=4)
    def walk(n):
        pass

    cc = click.CommandCollection("cli", sources=[src], complete_defaults=True)
    return [comp(cc, ["run", "--n"], ""), comp(cc, ["walk", "--n"], ""), comp(cc, [], "")]


# Argument default offered
def s_argument_default():
    @click.command("cli", complete_defaults=True)
    @click.argument("name", default="bob", required=False)
    def cli(name):
        pass

    return [comp(cli, [], ""), comp(cli, [], "b"), comp(cli, [], "x")]


# Argument envvar and default_map
def s_argument_sources():
    @click.command("cli", complete_defaults=True)
    @click.argument("name", default="bob", required=False, envvar="PROBE_ARGN")
    def cli(name):
        pass

    return [comp(cli, [], "", env={"PROBE_ARGN": "alice"}), comp(cli, [], "", ctx_args={"default_map": {"name": "carol"}})]


# Second argument default after first given
def s_argument_second():
    @click.command("cli", complete_defaults=True)
    @click.argument("a", default="x", required=False)
    @click.argument("b", default="y", required=False)
    def cli(a, b):
        pass

    return [comp(cli, ["foo"], ""), comp(cli, [], "")]


# Argument nargs=-1 -> no item
def s_argument_variadic():
    @click.command("cli", complete_defaults=True)
    @click.argument("items", nargs=-1, type=click.Choice(["p", "q"]))
    def cli(items):
        pass

    return comp(cli, [], "", ctx_args={"default_map": {"items": ["p"]}})


# Enum Choice default
def s_choice_enum_default():
    @click.command("cli", complete_defaults=True)
    @click.option("--c", type=click.Choice(Color), default=Color.GREEN)
    def cli(c):
        pass

    return [comp(cli, ["--c"], ""), comp(cli, ["--c"], "G"), comp(cli, ["--c"], "g")]


# Case-insensitive Choice default normalized and deduped
def s_choice_casefold_default():
    @click.command("cli", complete_defaults=True)
    @click.option("--c", type=click.Choice(["red", "green"], case_sensitive=False), default="GREEN")
    def cli(c):
        pass

    return [comp(cli, ["--c"], "", full=True), comp(cli, ["--c"], "G")]


# token_normalize_func Choice default
def s_choice_token_normalize_default():
    @click.command("cli", complete_defaults=True, context_settings={"token_normalize_func": str.upper})
    @click.option("--c", type=click.Choice(["A", "B"]), default="a")
    def cli(c):
        pass

    return comp(cli, ["--c"], "", full=True)


# Choice prefix case mismatch
def s_choice_prefix_case():
    return comp(ex_cmd(), ["--color"], "G")


# Custom completer: order kept, only plain duplicates dropped
def s_custom_completer_dedup():
    def sc(ctx, param, incomplete):
        return [
            CompletionItem("9000"),
            CompletionItem("8080", type="file"),
            "8080",
            CompletionItem("8080", help="dup"),
            CompletionItem("8080", type="dir"),
            CompletionItem("1"),
        ]

    @click.command("cli", complete_defaults=True)
    @click.option("--port", type=int, default=8080, shell_complete=sc)
    def cli(port):
        pass

    return comp(cli, ["--port"], "", full=True)


# Custom completer with prefix-mismatched default -> unchanged
def s_custom_completer_mismatch():
    def sc(ctx, param, incomplete):
        return ["9000", "8080"]

    @click.command("cli", complete_defaults=True)
    @click.option("--port", type=int, default=8080, shell_complete=sc)
    def cli(port):
        pass

    return comp(cli, ["--port"], "9", full=True)


# Custom type format_value used
def s_custom_format_value():
    class Up(click.ParamType):
        name = "up"

        def convert(self, value, param, ctx):
            return str(value).upper()

        def format_value(self, value, param, ctx):
            return None if value is None else f"<{value}>"

    class Never(click.ParamType):
        name = "never"

        def format_value(self, value, param, ctx):
            return None

    @click.command("cli", complete_defaults=True)
    @click.option("--u", type=Up(), default="a")
    @click.option("--n", type=Never(), default="z")
    def cli(u, n):
        pass

    return [comp(cli, ["--u"], ""), comp(cli, ["--u"], "<A"), comp(cli, ["--u"], "A"), comp(cli, ["--n"], "")]


# Source is the ParameterSource member
def s_source_identity():
    c = port_cmd(envvar="PROBE_ID", default=1)
    with envset(PROBE_ID="2"):
        e = ShellComplete(c, {}, "cli", "_CLI_COMPLETE").get_completions(["--port"], "")
    d = ShellComplete(c, {}, "cli", "_CLI_COMPLETE").get_completions(["--port"], "")
    m = ShellComplete(c, {"default_map": {"port": 3}}, "cli", "_CLI_COMPLETE").get_completions(["--port"], "")
    return [e[0].source is ParameterSource.ENVIRONMENT, d[0].source is ParameterSource.DEFAULT, m[0].source is ParameterSource.DEFAULT_MAP, e[0].type, len(e), len(d), len(m)]


# ParameterSource exported
def s_parameter_source_export():
    return click.ParameterSource is ParameterSource


# CompletionItem unknown attributes return None
def s_completion_item_attrs():
    i = CompletionItem("x")
    j = CompletionItem("y", source=ParameterSource.DEFAULT)
    return [i.source, i.foo, i.type, i.help, j.source is ParameterSource.DEFAULT]


# Shell output bash
def s_shell_bash():
    c = ex_cmd()
    return [shell(c, "bash", "cli --port ", "2"), shell(c, "bash", "cli --color ", "2")]


# Shell output zsh
def s_shell_zsh():
    c = ex_cmd()
    return [shell(c, "zsh", "cli --port ", "2"), shell(c, "zsh", "cli --color ", "2")]


# Shell output fish
def s_shell_fish():
    c = ex_cmd()
    return [shell(c, "fish", "cli --port ", ""), shell(c, "fish", "cli --port 80", "80"), shell(c, "fish", "cli --color ", "")]


# Shell output with env label and file markers
def s_shell_env_path():
    @click.command("cli", complete_defaults=True)
    @click.option("--p", type=click.Path(), envvar="PROBE_SP")
    def cli(p):
        pass

    env = {"PROBE_SP": "abc"}
    return [shell(cli, "bash", "cli --p ", "2", env=env), shell(cli, "zsh", "cli --p ", "2", env=env), shell(cli, "fish", "cli --p ", "", env=env)]


# Shell completion with standalone_mode=False
def s_shell_standalone_false():
    return shell(ex_cmd(), "bash", "cli --port ", "2", standalone_mode=False)


# Normal invocation unaffected (standalone_mode=False)
def s_invoke_standalone_false():
    @click.command("cli", complete_defaults=True)
    @click.option("--port", type=int, default=8080)
    def cli(port):
        return port * 2

    return [cli.main(["--port", "5"], standalone_mode=False), cli.main([], standalone_mode=False)]


# Subcommand names unchanged
def s_subcommand_names():
    def mk(cd):
        @click.group("cli", complete_defaults=cd)
        def cli():
            pass

        @cli.command("alpha", complete_defaults=cd)
        def alpha():
            pass

        @cli.command("beta", hidden=True)
        def beta():
            pass

        return cli

    return [comp(mk(True), [], ""), comp(mk(True), [], "") == comp(mk(False), [], "")]


# Flag options unchanged
def s_flags():
    def mk(cd):
        @click.command("cli", complete_defaults=cd)
        @click.option("--verbose", is_flag=True, default=False)
        @click.option("--shout/--no-shout", default=True)
        @click.argument("name", default="n", required=False)
        def cli(verbose, shout, name):
            pass

        return cli

    return [comp(mk(True), ["--verbose"], ""), comp(mk(False), ["--verbose"], ""), comp(mk(True), ["--shout"], "")]


# Help output unchanged
def s_help_unchanged():
    def mk(cd):
        @click.command("cli", complete_defaults=cd)
        @click.option("--port", type=int, default=8080, show_default=True, envvar="PROBE_H", show_envvar=True)
        @click.option("--color", type=click.Choice(["red", "green"]), default="green", show_default=True)
        def cli(port, color):
            pass

        return cli

    a = CliRunner().invoke(mk(True), ["--help"])
    b = CliRunner().invoke(mk(False), ["--help"])
    return [a.exit_code, a.output, a.output == b.output]


# to_info_dict unchanged
def s_info_dict():
    def mk(cd):
        @click.command("cli", complete_defaults=cd)
        @click.option("--port", type=int, default=8080)
        def cli(port):
            pass

        return cli

    a = mk(True)
    b = mk(False)
    da = a.to_info_dict(click.Context(a))
    db = b.to_info_dict(click.Context(b))
    return [sorted(da.keys()), da == db, sorted(da["params"][0].keys())]


# Direct param.shell_complete unchanged
def s_direct_shell_complete():
    c = ex_cmd()
    ctx = click.Context(c)
    color = [p for p in c.params if p.name == "color"][0]
    port = [p for p in c.params if p.name == "port"][0]
    return [
        _items(color.shell_complete(ctx, "")),
        _items(port.shell_complete(ctx, "")),
        _items(color.type.shell_complete(ctx, color, "")),
    ]


# complete_defaults attribute across constructors
def s_attribute():
    @click.group()
    def g():
        pass

    @g.group(complete_defaults=True)
    def h():
        pass

    @g.command(complete_defaults=True)
    def c():
        pass

    @g.command()
    def d():
        pass

    @click.command(complete_defaults=True)
    def e():
        pass

    return [
        g.complete_defaults, h.complete_defaults, c.complete_defaults, d.complete_defaults, e.complete_defaults,
        click.Command("y").complete_defaults, click.Command("y", complete_defaults=True).complete_defaults,
        click.Group("x", complete_defaults=True).complete_defaults,
        click.CommandCollection("cc", complete_defaults=True).complete_defaults,
        click.CommandCollection("cc").complete_defaults,
    ]


# Existing positional args unchanged
def s_positional_args():
    def cb():
        return 1

    c = click.Command("x", None, cb, [click.Option(["--a"])], "Some help")
    sub = click.Command("s")
    g = click.Group("g", {"s": sub})
    return [c.name, c.callback is cb, [p.name for p in c.params], c.help, c.complete_defaults, sorted(g.commands), g.complete_defaults]


# Env var for option on disabled command -> nothing
def s_env_disabled():
    c = port_cmd(cd=False, envvar="PROBE_DIS", default=1)
    return comp(c, ["--port"], "", env={"PROBE_DIS": "3"}, ctx_args={"default_map": {"port": 4}})


# Required option without default -> no item
def s_required_no_default():
    @click.command("cli", complete_defaults=True)
    @click.option("--name", required=True, type=click.Choice(["x", "y"]))
    def cli(name):
        pass

    return comp(cli, ["--name"], "", full=True)


# Hidden option with env label
def s_hidden_env():
    @click.command("cli", complete_defaults=True)
    @click.option("--secret", hidden=True, envvar=["PROBE_S1", "PROBE_S2"])
    def cli(secret):
        pass

    return comp(cli, ["--secret"], "", env={"PROBE_S1": "tok"})


# Repeated completion is stable
def s_repeat_stable():
    c = ex_cmd()
    return comp(c, ["--color"], "") == comp(c, ["--color"], "")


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
