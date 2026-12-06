import io

import pytest

import click
from click.exceptions import BadParameter
from click.exceptions import MissingParameter
from click.types import OptionHelpExtra
from click.types import ParamType


class Port(click.ParamType):
    name = "port"

    def convert(self, value, param, ctx):
        try:
            return int(value)
        except ValueError:
            self.fail(f"{value!r} is not a port.", param, ctx)

    def get_input_hint(self, param, ctx):
        return "an integer 1-65535"


class HintType(click.ParamType):
    name = "n"

    def __init__(self, hint="N"):
        self.hint = hint

    def convert(self, value, param, ctx):
        try:
            return int(value)
        except (TypeError, ValueError):
            self.fail(f"{value!r} is bad.", param, ctx)

    def get_input_hint(self, param, ctx):
        return self.hint


class MissingHintType(HintType):
    def get_missing_message(self, param, ctx):
        return "Pick one"


class ContextHintType(click.ParamType):
    name = "ctxhint"

    def convert(self, value, param, ctx):
        self.fail("nope", param, ctx)

    def get_input_hint(self, param, ctx):
        p = "none" if param is None else param.name
        c = "none" if ctx is None else ctx.info_name
        return f"{p}/{c}"


class HintRange(click.IntRange):
    def get_input_hint(self, param, ctx):
        return "N"


class PlainType(click.ParamType):
    name = "plain"


def make_ctx(name="prog"):
    return click.Context(click.Command(name), info_name=name)


def make_cmd(*params, name="cli"):
    return click.Command(name, params=list(params), callback=lambda **kwargs: None)


def make_example_cli():
    @click.command()
    @click.option("--port", type=Port(), default=80, show_default=True, help="Port.")
    def cli(port):
        click.echo(port)

    return cli


ERROR_PREFIX = "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"


# Public interface
def test_public_names_importable():
    assert click.ParamType is ParamType
    assert click.BadParameter is BadParameter
    assert click.MissingParameter is MissingParameter
    assert OptionHelpExtra is click.types.OptionHelpExtra
    assert callable(ParamType.get_input_hint)


# Behaviour 1
def test_base_param_type_returns_none():
    ty = PlainType()
    assert ty.get_input_hint(None, None) is None
    ctx = make_ctx()
    assert ty.get_input_hint(click.Option(["--x"], type=ty), ctx) is None


BUILTIN_TYPES = [
    pytest.param(click.STRING, id="STRING"),
    pytest.param(click.INT, id="INT"),
    pytest.param(click.FLOAT, id="FLOAT"),
    pytest.param(click.BOOL, id="BOOL"),
    pytest.param(click.UUID, id="UUID"),
    pytest.param(click.UNPROCESSED, id="UNPROCESSED"),
    pytest.param(click.Choice(["a", "b"]), id="Choice"),
    pytest.param(click.IntRange(0, 5), id="IntRange"),
    pytest.param(click.FloatRange(0.0, 1.0), id="FloatRange"),
    pytest.param(click.DateTime(), id="DateTime"),
    pytest.param(click.File(), id="File"),
    pytest.param(click.Path(), id="Path"),
    pytest.param(click.Tuple([int, str]), id="Tuple"),
    pytest.param(click.types.FuncParamType(int), id="FuncParamType"),
]


# Behaviour 1, Interaction 10
@pytest.mark.parametrize("ty", BUILTIN_TYPES)
def test_builtin_types_return_none(ty):
    assert ty.get_input_hint(None, None) is None
    ctx = make_ctx()
    assert ty.get_input_hint(click.Option(["--x"]), ctx) is None


# Behaviour 2, Behaviour 4
def test_empty_string_hint_means_no_hint_everywhere(runner):
    ctx = make_ctx()
    opt = click.Option(["--x"], type=HintType(""))
    assert "expected" not in opt.get_help_extra(ctx)
    assert opt.get_help_record(ctx)[1] == ""
    arg = click.Argument(["name"], type=HintType(""))
    assert arg.get_help_record(ctx) == ("NAME", "")
    e = click.BadParameter("b", param=opt)
    assert e.effective_input_hint == ""
    assert e.format_message() == "Invalid value for '--x': b"
    assert click.MissingParameter(param=opt).format_message() == (
        "Missing option '--x'."
    )
    result = runner.invoke(make_cmd(click.Option(["--x"], type=HintType(""))), ["--x", "a"])
    assert result.exit_code == 2
    assert result.output.endswith("Error: Invalid value for '--x': 'a' is bad.\n")
    assert "Expected" not in result.output

    @click.command()
    @click.option("--v", type=HintType(""), prompt="Value")
    def ask(v):
        click.echo(v)

    result = runner.invoke(ask, input="a\n5\n")
    assert result.output == "Value: a\nError: 'a' is bad.\nValue: 5\n5\n"


# Behaviour 3
def test_input_hint_attribute_stored_unchanged():
    assert click.BadParameter("m").input_hint is None
    assert click.MissingParameter().input_hint is None
    assert click.BadParameter("m", input_hint="X").input_hint == "X"
    assert click.BadParameter("m", input_hint="").input_hint == ""
    assert click.MissingParameter("m", input_hint="Y").input_hint == "Y"


# Behaviour 4
def test_effective_input_hint_resolution_order():
    assert click.BadParameter("bad").effective_input_hint is None
    opt = click.Option(["--x"], type=HintType("N"))
    assert click.BadParameter("bad", param=opt).effective_input_hint == "N"
    assert click.BadParameter("bad", param=opt, input_hint="E").effective_input_hint == "E"
    assert click.BadParameter("bad", param=opt, input_hint="").effective_input_hint == ""
    int_opt = click.Option(["--y"], type=int)
    assert click.BadParameter("bad", param=int_opt).effective_input_hint is None


# Behaviour 4
def test_effective_input_hint_uses_param_and_ctx():
    opt = click.Option(["--x"], type=ContextHintType())
    ctx = make_ctx("prog")
    e = click.BadParameter("bad", ctx=ctx, param=opt)
    assert e.effective_input_hint == "x/prog"
    e2 = click.BadParameter("bad", param=opt)
    assert e2.effective_input_hint == "x/none"


# Behaviour 4
def test_effective_input_hint_evaluated_on_each_access():
    ty = HintType("N")
    opt = click.Option(["--x"], type=ty)
    e = click.BadParameter("bad", param=opt)
    assert e.effective_input_hint == "N"
    ty.hint = "M"
    assert e.effective_input_hint == "M"
    assert e.format_message() == "Invalid value for '--x': bad\nExpected: M"
    e.input_hint = "Z"
    assert e.effective_input_hint == "Z"
    e.input_hint = ""
    assert e.effective_input_hint == ""
    assert e.format_message() == "Invalid value for '--x': bad"
    e.input_hint = None
    e.param = None
    assert e.effective_input_hint is None
    assert e.format_message() == "Invalid value: bad"


# Behaviour 4 (read-only property)
def test_effective_input_hint_is_read_only():
    e = click.BadParameter("bad", input_hint="N")
    with pytest.raises(AttributeError):
        e.effective_input_hint = "other"


# Behaviour 5
def test_fail_attaches_hint_without_param():
    ty = HintType()
    with pytest.raises(click.BadParameter) as ei:
        ty.fail("broken")
    e = ei.value
    assert e.param is None
    assert e.ctx is None
    assert e.input_hint == "N"
    assert e.effective_input_hint == "N"
    assert e.format_message() == "Invalid value: broken\nExpected: N"
    assert str(e) == "broken"


# Behaviour 5, Behaviour 1
def test_fail_passes_param_and_ctx_to_hint(runner):
    ty = ContextHintType()
    with pytest.raises(click.BadParameter) as ei:
        ty.convert("v", None, None)
    assert ei.value.input_hint == "none/none"
    opt = click.Option(["--x"], type=ty)
    ctx = make_ctx("prog")
    with pytest.raises(click.BadParameter) as ei:
        ty.fail("nope", param=opt, ctx=ctx)
    e = ei.value
    assert e.param is opt
    assert e.ctx is ctx
    assert e.input_hint == "x/prog"
    assert e.format_message() == "Invalid value for '--x': nope\nExpected: x/prog"
    result = runner.invoke(make_cmd(click.Option(["--x"], type=ContextHintType())), ["--x", "v"])
    assert result.exit_code == 2
    assert result.output.endswith("Error: Invalid value for '--x': nope\nExpected: x/cli\n")


# Behaviour 6
def test_bad_parameter_format_message_with_param_hint():
    e = click.BadParameter("bad", param_hint="'--a'", input_hint="N")
    assert e.format_message() == "Invalid value for '--a': bad\nExpected: N"
    e = click.BadParameter("bad", param_hint=["--a", "-a"], input_hint="N")
    assert e.format_message() == "Invalid value for '--a' / '-a': bad\nExpected: N"
    opt = click.Option(["--x"], type=HintType())
    assert click.BadParameter("bad", param=opt).format_message() == (
        "Invalid value for '--x': bad\nExpected: N"
    )


# Behaviour 7
def test_missing_parameter_format_message_appends_hint():
    opt = click.Option(["--x"], type=HintType())
    assert click.MissingParameter(param=opt).format_message() == (
        "Missing option '--x'.\nExpected: N"
    )
    opt2 = click.Option(["--x"], type=MissingHintType())
    assert click.MissingParameter(param=opt2).format_message() == (
        "Missing option '--x'. Pick one\nExpected: N"
    )
    e = click.MissingParameter(param_hint="'--y'", param_type="option", input_hint="H")
    assert e.format_message() == "Missing option '--y'.\nExpected: H"
    e = click.MissingParameter(param=opt, input_hint="")
    assert e.format_message() == "Missing option '--x'."


# Behaviour 7, Behaviour 9
def test_missing_required_option_shows_hint(runner):
    cmd = make_cmd(click.Option(["--x"], type=HintType(), required=True))
    result = runner.invoke(cmd, [])
    assert result.exit_code == 2
    assert result.output == ERROR_PREFIX + "Error: Missing option '--x'.\nExpected: N\n"


# Behaviour 8
def test_str_and_message_never_include_hint():
    e = click.BadParameter("bad", input_hint="N")
    assert str(e) == "bad"
    assert e.message == "bad"
    opt = click.Option(["--x"], type=HintType())
    e = click.BadParameter("bad", param=opt)
    assert str(e) == "bad"
    assert e.message == "bad"
    m = click.MissingParameter("need it", input_hint="N")
    assert str(m) == "need it"
    assert m.message == "need it"
    m = click.MissingParameter(param=opt)
    assert str(m) == "Missing parameter: x"


# Behaviour 9
def test_show_prints_expected_line_under_error():
    buf = io.StringIO()
    e = click.BadParameter("bad", input_hint="N")
    e.show(file=buf)
    assert buf.getvalue() == "Error: Invalid value: bad\nExpected: N\n"
    assert e.exit_code == 2


# Interaction 1
def test_help_extra_expected_key():
    ctx = make_ctx()
    opt = click.Option(["--x"], type=HintType())
    assert opt.get_help_extra(ctx) == {"expected": "N"}
    assert "expected" not in click.Option(["--x"], type=HintType("")).get_help_extra(ctx)
    assert "expected" not in click.Option(["--x"], type=int).get_help_extra(ctx)
    full = click.Option(
        ["--n"],
        type=HintRange(1, 9),
        default=3,
        show_default=True,
        required=True,
        envvar="NV",
        show_envvar=True,
    )
    assert full.get_help_extra(ctx) == {
        "envvars": ("NV",),
        "default": "3",
        "range": "1<=x<=9",
        "expected": "N",
        "required": "required",
    }


# Interaction 2
def test_help_record_item_order():
    ctx = make_ctx()
    opt = click.Option(
        ["--n"],
        type=HintRange(1, 9),
        default=3,
        show_default=True,
        required=True,
        help="Num.",
        metavar="N",
    )
    assert opt.get_help_record(ctx) == (
        "--n N",
        "Num.  [default: 3; 1<=x<=9; expected: N; required]",
    )
    opt_env = click.Option(
        ["--n"],
        type=HintRange(1, 9),
        default=3,
        show_default=True,
        required=True,
        envvar="NV",
        show_envvar=True,
        help="Num.",
        metavar="N",
    )
    assert opt_env.get_help_record(ctx)[1] == (
        "Num.  [env var: NV; default: 3; 1<=x<=9; expected: N; required]"
    )


# Interaction 2
def test_help_record_without_help_text():
    ctx = make_ctx()
    opt = click.Option(["--x"], type=HintType())
    assert opt.get_help_record(ctx) == ("--x N", "[expected: N]")


# Interaction 2 (count-option range skip)
def test_count_option_range_skip_still_applies():
    ctx = make_ctx()
    opt = click.Option(["-v"], count=True, type=HintRange(min=0), help="Verbose.")
    assert opt.get_help_extra(ctx) == {"expected": "N"}
    assert opt.get_help_record(ctx) == ("-v", "Verbose.  [expected: N]")


# Interaction 3
def test_hidden_option_no_record_but_error_has_hint(runner):
    ctx = make_ctx()
    hidden = click.Option(["--x"], type=HintType(), hidden=True)
    assert hidden.get_help_record(ctx) is None
    cmd = make_cmd(click.Option(["--x"], type=HintType(), hidden=True))
    result = runner.invoke(cmd, ["--help"])
    assert "--x" not in result.output
    result = runner.invoke(cmd, ["--x", "a"])
    assert result.exit_code == 2
    assert result.output == (
        ERROR_PREFIX + "Error: Invalid value for '--x': 'a' is bad.\nExpected: N\n"
    )


# Interaction 4
def test_argument_help_record_with_hint():
    ctx = make_ctx()
    arg = click.Argument(["name"], type=HintType(), help="The name.")
    assert arg.get_help_record(ctx) == ("NAME", "The name.  [expected: N]")
    assert click.Argument(["name"], type=HintType()).get_help_record(ctx) == (
        "NAME",
        "[expected: N]",
    )
    assert click.Argument(["name"], type=HintType(), help="").get_help_record(ctx) == (
        "NAME",
        "[expected: N]",
    )
    assert click.Argument(["name"], help="Doc.").get_help_record(ctx) == ("NAME", "Doc.")
    assert click.Argument(["name"]).get_help_record(ctx) == ("NAME", "")


# Interaction 4
def test_positional_section_not_triggered_by_hint_alone(runner):
    cmd = make_cmd(click.Argument(["b"], type=HintType()))
    result = runner.invoke(cmd, ["--help"])
    assert result.exit_code == 0
    assert "Positional arguments" not in result.output
    assert "expected" not in result.output
    assert result.output.startswith("Usage: cli [OPTIONS] B\n")


# Interaction 4
def test_positional_section_shows_hint_for_undocumented_argument(runner):
    cmd = make_cmd(
        click.Argument(["a"], type=int, help="A doc."),
        click.Argument(["b"], type=HintType()),
    )
    result = runner.invoke(cmd, ["--help"])
    assert result.exit_code == 0
    assert result.output.startswith("Usage: cli [OPTIONS] A B\n")
    assert "Positional arguments:\n" in result.output
    assert "  A  A doc.\n" in result.output
    assert "  B  [expected: N]\n" in result.output


# Interaction 5
def test_show_envvar_suffix_stays_in_param_hint(runner):
    opt = click.Option(["--x"], type=HintType(), envvar="X", show_envvar=True)
    e = click.BadParameter("msg", param=opt)
    assert e.format_message() == "Invalid value for '--x' (env var: 'X'): msg\nExpected: N"
    cmd = make_cmd(click.Option(["--x"], type=HintType(), envvar="X", show_envvar=True))
    result = runner.invoke(cmd, ["--x", "a"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '--x' (env var: 'X'): 'a' is bad.\nExpected: N\n"
    )


# Interaction 6
@pytest.mark.parametrize("source", ["equals", "space", "envvar", "default_map", "default"])
def test_input_sources_show_same_hint(runner, source):
    kwargs = {}
    args = []
    extra = {}
    if source == "equals":
        args = ["--x=a"]
    elif source == "space":
        args = ["--x", "a"]
    elif source == "envvar":
        kwargs["envvar"] = "X"
        extra["env"] = {"X": "a"}
    elif source == "default_map":
        extra["default_map"] = {"x": "a"}
    else:
        kwargs["default"] = "a"
    cmd = make_cmd(click.Option(["--x"], type=HintType(), **kwargs))
    result = runner.invoke(cmd, args, **extra)
    assert result.exit_code == 2
    assert result.output == (
        ERROR_PREFIX + "Error: Invalid value for '--x': 'a' is bad.\nExpected: N\n"
    )


# Interaction 6, Behaviour 9
def test_argument_conversion_error_shows_hint(runner):
    cmd = make_cmd(click.Argument(["name"], type=HintType()))
    result = runner.invoke(cmd, ["a"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for 'NAME': 'a' is bad.\nExpected: N\n"
    )


# Interaction 7
def test_core_raised_nargs_mismatch_has_hint(runner):
    cmd = make_cmd(click.Option(["--x"], type=HintType(), nargs=2, envvar="X"))
    result = runner.invoke(cmd, [], env={"X": "a"})
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '--x': Takes 2 values but 1 was given.\nExpected: N\n"
    )


# Interaction 7
def test_core_raised_not_iterable_has_hint(runner):
    cmd = make_cmd(click.Option(["--x"], type=HintType(), nargs=2, default=5))
    result = runner.invoke(cmd, [])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '--x': Value must be an iterable.\nExpected: N\n"
    )


# Interaction 8
@pytest.mark.parametrize(
    ("exc_kwargs", "tail"),
    [
        ({}, "Error: Invalid value for '--x': cb fail\nExpected: N\n"),
        ({"input_hint": "CB"}, "Error: Invalid value for '--x': cb fail\nExpected: CB\n"),
        ({"input_hint": ""}, "Error: Invalid value for '--x': cb fail\n"),
    ],
)
def test_callback_errors(runner, exc_kwargs, tail):
    def cb(ctx, param, value):
        raise click.BadParameter("cb fail", **exc_kwargs)

    cmd = make_cmd(click.Option(["--x"], type=HintType(), callback=cb))
    result = runner.invoke(cmd, ["--x", "5"])
    assert result.exit_code == 2
    assert result.output == ERROR_PREFIX + tail


# Interaction 8
def test_callback_error_attached_param_in_non_standalone():
    def cb(ctx, param, value):
        raise click.BadParameter("cb fail")

    cmd = make_cmd(click.Option(["--x"], type=HintType(), callback=cb))
    with pytest.raises(click.BadParameter) as ei:
        cmd.main(["--x", "5"], prog_name="cli", standalone_mode=False)
    e = ei.value
    assert e.input_hint is None
    assert e.param is cmd.params[0]
    assert e.effective_input_hint == "N"
    assert e.format_message() == "Invalid value for '--x': cb fail\nExpected: N"


# Interaction 9, Behaviour 1
def test_click_prompt_without_param_shows_hint(runner):
    @click.command()
    def cli():
        click.echo(click.prompt("Value", type=HintType()))

    result = runner.invoke(cli, input="a\n5\n")
    assert result.exit_code == 0
    assert result.output == "Value: a\nError: 'a' is bad.\nExpected: N\nValue: 5\n5\n"


# Interaction 9
def test_prompt_hint_follows_err_stream(runner):
    @click.command()
    def cli():
        click.echo(click.prompt("Value", type=HintType(), err=True))

    result = runner.invoke(cli, input="a\n5\n")
    assert result.exit_code == 0
    assert "Error: 'a' is bad.\nExpected: N\n" in result.stderr
    assert "Expected" not in result.stdout
    assert result.stdout.endswith("5\n")


# Interaction 9
def test_hidden_prompt_hint_not_masked(runner):
    @click.command()
    @click.option("--v", type=HintType("N, not x"), prompt="Value", hide_input=True)
    def cli(v):
        click.echo(v)

    result = runner.invoke(cli, input="x\n5\n")
    assert result.exit_code == 0
    assert "Error: '***' is bad.\nExpected: N, not x\n" in result.output
    assert result.output.endswith("5\n")


# Interaction 9
def test_prompt_callback_error_without_param_has_no_hint(runner):
    def cb(ctx, param, value):
        if value == 1:
            raise click.BadParameter("no good")
        return value

    @click.command()
    @click.option("--v", type=HintType(), prompt="Value", callback=cb)
    def cli(v):
        click.echo(v)

    result = runner.invoke(cli, input="1\n2\n")
    assert result.exit_code == 0
    assert result.output == "Value: 1\nError: no good\nValue: 2\n2\n"


# Interaction 10
def test_tuple_item_hint_and_length_mismatch(runner):
    def build():
        return make_cmd(
            click.Option(["--p"], type=click.Tuple([HintType(), int]), envvar="P")
        )

    result = runner.invoke(build(), ["--p", "a", "1"])
    assert result.exit_code == 2
    assert result.output == (
        ERROR_PREFIX + "Error: Invalid value for '--p': 'a' is bad.\nExpected: N\n"
    )
    result = runner.invoke(build(), [], env={"P": "a"})
    assert result.exit_code == 2
    assert result.output == (
        ERROR_PREFIX
        + "Error: Invalid value for '--p': 2 values are required, but 1 was given.\n"
    )


# Interaction 10
def test_tuple_help_has_no_expected_item():
    ctx = make_ctx()
    ty = click.Tuple([HintType(), int])
    assert ty.get_input_hint(None, None) is None
    opt = click.Option(["--p"], type=ty, help="Pair.")
    assert "expected" not in opt.get_help_extra(ctx)
    assert opt.get_help_record(ctx)[1] == "Pair."


# Interaction 11
@pytest.mark.parametrize("kind", ["usage", "ctx_fail", "bad_option", "bad_argument", "no_such_option"])
def test_non_parameter_errors_raised_in_command_have_no_hint(runner, kind):
    def body(**kwargs):
        ctx = click.get_current_context()
        if kind == "usage":
            raise click.UsageError("plain failure")
        if kind == "ctx_fail":
            ctx.fail("plain failure")
        if kind == "bad_option":
            raise click.BadOptionUsage("--x", "plain failure")
        if kind == "bad_argument":
            raise click.BadArgumentUsage("plain failure")
        raise click.NoSuchOption("--zzz", message="plain failure")

    cmd = click.Command("cli", params=[click.Option(["--x"], type=HintType())], callback=body)
    result = runner.invoke(cmd, ["--x", "1"])
    assert result.exit_code == 2
    assert result.output == ERROR_PREFIX + "Error: plain failure\n"


# Interaction 11
def test_parser_usage_errors_have_no_hint(runner):
    cmd = make_cmd(click.Option(["--x"], type=HintType()))
    result = runner.invoke(cmd, ["--nope"])
    assert result.exit_code == 2
    assert "Expected" not in result.output
    result = runner.invoke(make_cmd(click.Option(["--x"], type=HintType())), ["--x"])
    assert result.exit_code == 2
    assert "Expected" not in result.output
    grp = click.Group(
        "cli",
        params=[click.Option(["--x"], type=HintType())],
        commands=[click.Command("sub", callback=lambda: None)],
        callback=lambda **kwargs: None,
    )
    result = runner.invoke(grp, ["nope"])
    assert result.exit_code == 2
    assert "Expected" not in result.output


# Interaction 12
def test_info_dict_unchanged_with_hint():
    ty = HintType()
    type_dict = {"param_type": "HintType", "name": "n"}
    assert ty.to_info_dict() == type_dict
    opt = click.Option(["--x"], type=ty)
    expected = {
        "name": "x",
        "param_type_name": "option",
        "opts": ["--x"],
        "secondary_opts": [],
        "type": type_dict,
        "required": False,
        "nargs": 1,
        "multiple": False,
        "default": None,
        "envvar": None,
        "help": None,
        "prompt": None,
        "is_flag": False,
        "flag_value": None,
        "count": False,
        "hidden": False,
    }
    assert opt.to_info_dict() == expected
    arg = click.Argument(["name"], type=ty)
    assert arg.to_info_dict() == {
        "name": "name",
        "param_type_name": "argument",
        "opts": ["name"],
        "secondary_opts": [],
        "type": type_dict,
        "required": True,
        "nargs": 1,
        "multiple": False,
        "default": None,
        "envvar": None,
        "help": None,
    }
    ctx = click.Context(make_cmd(opt), info_name="cli")
    info = ctx.to_info_dict()
    assert set(info) == {
        "command",
        "info_name",
        "allow_extra_args",
        "allow_interspersed_args",
        "ignore_unknown_options",
        "auto_envvar_prefix",
    }
    assert info["command"]["params"][0] == expected


# Examples 1
def test_example_help_output(runner):
    result = runner.invoke(make_example_cli(), ["--help"])
    assert result.exit_code == 0
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --port PORT  Port.  [default: 80; expected: an integer 1-65535]\n"
        "  --help       Show this message and exit.\n"
    )


# Examples 2, Behaviour 9
def test_example_error_output(runner):
    result = runner.invoke(make_example_cli(), ["--port", "x"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "Try 'cli --help' for help.\n"
        "\n"
        "Error: Invalid value for '--port': 'x' is not a port.\n"
        "Expected: an integer 1-65535\n"
    )


# Examples 3
def test_example_exception_api():
    e = click.BadParameter("bad", input_hint="N")
    assert e.format_message() == "Invalid value: bad\nExpected: N"
    assert str(e) == "bad" and e.effective_input_hint == "N"
    assert click.BadParameter("bad", input_hint="").format_message() == "Invalid value: bad"


# Examples 4, Interaction 9
def test_example_prompt_retry(runner):
    @click.command()
    @click.option("--port", type=Port(), prompt=True)
    def ask(port):
        click.echo(port)

    result = runner.invoke(ask, input="x\n8080\n")
    assert result.exit_code == 0
    assert result.output == (
        "Port: x\n"
        "Error: 'x' is not a port.\n"
        "Expected: an integer 1-65535\n"
        "Port: 8080\n"
        "8080\n"
    )


# Existing behaviour guards


@pytest.mark.parametrize(
    ("ty", "value", "message"),
    [
        (int, "a", "'a' is not a valid integer."),
        (float, "a", "'a' is not a valid float."),
        (click.UUID, "a", "'a' is not a valid UUID."),
        (click.IntRange(0, 5), "9", "9 is not in the range 0<=x<=5."),
        (click.Choice(["a", "b"]), "c", "'c' is not one of 'a', 'b'."),
        (
            click.DateTime(),
            "a",
            "'a' does not match the formats '%Y-%m-%d', '%Y-%m-%dT%H:%M:%S',"
            " '%Y-%m-%d %H:%M:%S'.",
        ),
    ],
)
def test_guard_builtin_type_error_output(runner, ty, value, message):
    cmd = click.Command(
        "cli", params=[click.Option(["--x"], type=ty)], callback=lambda **kwargs: None
    )
    result = runner.invoke(cmd, ["--x", value])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"
        f"Error: Invalid value for '--x': {message}\n"
    )


def test_guard_missing_parameter_output(runner):
    cmd = click.Command(
        "cli",
        params=[click.Option(["--x"], type=int, required=True)],
        callback=lambda **kwargs: None,
    )
    result = runner.invoke(cmd, [])
    assert result.exit_code == 2
    assert result.output.endswith("Error: Missing option '--x'.\n")
    cmd = click.Command(
        "cli",
        params=[click.Option(["--x"], type=click.Choice(["a", "b"]), required=True)],
        callback=lambda **kwargs: None,
    )
    result = runner.invoke(cmd, [])
    assert result.exit_code == 2
    assert result.output.endswith("Error: Missing option '--x'. Choose from:\n\ta,\n\tb\n")
    cmd = click.Command(
        "cli", params=[click.Argument(["name"], type=int)], callback=lambda **kwargs: None
    )
    result = runner.invoke(cmd, [])
    assert result.exit_code == 2
    assert result.output.endswith("Error: Missing argument 'NAME'.\n")


def test_guard_str_of_exceptions():
    assert str(click.BadParameter("bad")) == "bad"
    assert click.BadParameter("bad").format_message() == "Invalid value: bad"
    assert str(click.MissingParameter()) == "Missing parameter: None"
    opt = click.Option(["--x"], type=int)
    assert str(click.MissingParameter(param=opt)) == "Missing parameter: x"
    assert str(click.MissingParameter("custom")) == "custom"


def test_guard_positional_construction():
    ctx = click.Context(click.Command("c"), info_name="c")
    param = click.Argument(["name"])
    m = click.MissingParameter("msg", ctx, param, "hint", "argument")
    assert m.ctx is ctx
    assert m.param is param
    assert m.param_hint == "hint"
    assert m.param_type == "argument"
    assert m.format_message() == "Missing argument hint. msg"
    b = click.BadParameter("msg", ctx, param, "hint")
    assert b.ctx is ctx
    assert b.param is param
    assert b.param_hint == "hint"
    assert b.format_message() == "Invalid value for hint: msg"


def test_guard_intrange_help_item_position():
    ctx = click.Context(click.Command("c"), info_name="c")
    opt = click.Option(["--n"], type=click.IntRange(0, 5), help="Num.")
    assert opt.get_help_record(ctx)[1] == "Num.  [0<=x<=5]"
    opt = click.Option(
        ["--n"],
        type=click.IntRange(0, 5),
        default=3,
        show_default=True,
        required=True,
        help="Num.",
    )
    assert opt.get_help_record(ctx)[1] == "Num.  [default: 3; 0<=x<=5; required]"


def test_guard_count_range_skip():
    ctx = click.Context(click.Command("c"), info_name="c")
    opt = click.Option(["-v"], count=True, help="Verbose.")
    assert opt.get_help_extra(ctx) == {}
    assert opt.get_help_record(ctx) == ("-v", "Verbose.")


def test_guard_help_extra_keys_unchanged():
    ctx = click.Context(click.Command("c"), info_name="c")
    assert click.Option(["--x"], type=int).get_help_extra(ctx) == {}
    opt = click.Option(["--x"], type=int, default=1, show_default=True)
    assert opt.get_help_extra(ctx) == {"default": "1"}
    assert opt.get_help_record(ctx) == ("--x INTEGER", "[default: 1]")


def test_guard_argument_help_record():
    ctx = click.Context(click.Command("c"), info_name="c")
    assert click.Argument(["name"]).get_help_record(ctx) == ("NAME", "")
    assert click.Argument(["name"], type=int).get_help_record(ctx) == ("NAME", "")
    assert click.Argument(["name"], help="Doc.").get_help_record(ctx) == ("NAME", "Doc.")


def test_guard_positional_section_only_with_help(runner):
    cmd = click.Command(
        "cli", params=[click.Argument(["name"])], callback=lambda **kwargs: None
    )
    result = runner.invoke(cmd, ["--help"])
    assert "Positional arguments" not in result.output
    cmd = click.Command(
        "cli",
        params=[click.Argument(["name"], help="Doc.")],
        callback=lambda **kwargs: None,
    )
    result = runner.invoke(cmd, ["--help"])
    assert "Positional arguments:\n" in result.output
    assert "  NAME  Doc.\n" in result.output


def test_guard_prompt_retry_builtin(runner):
    @click.command()
    @click.option("--v", type=int, prompt="Value")
    def cli(v):
        click.echo(v)

    result = runner.invoke(cli, input="a\n5\n")
    assert result.exit_code == 0
    assert result.output == "Value: a\nError: 'a' is not a valid integer.\nValue: 5\n5\n"


def test_guard_prompt_retry_hidden_builtin(runner):
    @click.command()
    @click.option("--v", type=int, prompt="Value", hide_input=True)
    def cli(v):
        click.echo(v)

    result = runner.invoke(cli, input="x\n5\n")
    assert result.exit_code == 0
    assert "Error: '***' is not a valid integer.\n" in result.output
    assert "Expected" not in result.output
    assert result.output.endswith("5\n")


def test_guard_augment_usage_errors_fills_ctx_and_param():
    def cb(ctx, param, value):
        raise click.BadParameter("cb")

    cmd = click.Command(
        "cli", params=[click.Option(["--x"], callback=cb)], callback=lambda **kwargs: None
    )
    with pytest.raises(click.BadParameter) as ei:
        cmd.main(["--x", "1"], prog_name="cli", standalone_mode=False)
    assert ei.value.param is cmd.params[0]
    assert ei.value.ctx is not None
    assert ei.value.ctx.command is cmd

    other = click.Option(["--y"])

    def cb2(ctx, param, value):
        raise click.BadParameter("cb", param=other)

    cmd2 = click.Command(
        "cli", params=[click.Option(["--x"], callback=cb2)], callback=lambda **kwargs: None
    )
    with pytest.raises(click.BadParameter) as ei:
        cmd2.main(["--x", "1"], prog_name="cli", standalone_mode=False)
    assert ei.value.param is other

    def body():
        raise click.UsageError("u")

    cmd3 = click.Command("cli", callback=body)
    with pytest.raises(click.UsageError) as ei:
        cmd3.main([], prog_name="cli", standalone_mode=False)
    assert ei.value.ctx is not None
    assert ei.value.ctx.command is cmd3


def test_guard_to_info_dict():
    assert click.INT.to_info_dict() == {"param_type": "Int", "name": "integer"}
    opt = click.Option(["--x"], type=int)
    expected = {
        "name": "x",
        "param_type_name": "option",
        "opts": ["--x"],
        "secondary_opts": [],
        "type": {"param_type": "Int", "name": "integer"},
        "required": False,
        "nargs": 1,
        "multiple": False,
        "default": None,
        "envvar": None,
        "help": None,
        "prompt": None,
        "is_flag": False,
        "flag_value": None,
        "count": False,
        "hidden": False,
    }
    assert opt.to_info_dict() == expected
    cmd = click.Command("cli", params=[opt])
    ctx = click.Context(cmd, info_name="cli")
    info = ctx.to_info_dict()
    assert info["info_name"] == "cli"
    assert info["allow_extra_args"] is False
    assert info["allow_interspersed_args"] is True
    assert info["ignore_unknown_options"] is False
    assert info["auto_envvar_prefix"] is None
    assert info["command"]["params"][0] == expected
