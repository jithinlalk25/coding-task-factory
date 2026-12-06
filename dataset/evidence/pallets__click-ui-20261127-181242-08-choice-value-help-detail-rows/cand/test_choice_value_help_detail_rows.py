import enum
import types as pytypes

import pytest

import click
import click.formatting
from click.formatting import HelpFormatter

MODES = {"fast": "Use the fast path.", "safe": "Validate everything."}
ROWS = [("fast", "Use the fast path."), ("safe", "Validate everything.")]
ERROR_TAIL = (
    "Error: Invalid value for '--mode': 'x' is not one of 'fast', 'safe'.\n"
    "  fast  Use the fast path.\n"
    "  safe  Validate everything.\n"
)


class Color(enum.Enum):
    RED = "r"
    GREEN = "g"


def make_mode_command(**option_kwargs):
    option_kwargs.setdefault("help", "Execution mode.")

    @click.command()
    @click.option(
        "--mode", type=click.Choice(["fast", "safe"], help=MODES), **option_kwargs
    )
    def cli(mode):
        click.echo(mode)

    return cli


# Examples (help page), Behaviour 8, Behaviour 5
def test_example_help_page(runner):
    cli = make_mode_command()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --mode [fast|safe]  Execution mode.\n"
        + " " * 24
        + "fast  Use the fast path.\n"
        + " " * 24
        + "safe  Validate everything.\n"
        "  --help              Show this message and exit.\n"
    )


# Examples (invalid value), Behaviour 6, Behaviour 7, Interaction 6
def test_example_invalid_value(runner):
    cli = make_mode_command()
    result = runner.invoke(cli, ["--mode", "x"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n" + ERROR_TAIL
    )


# Examples (missing value and completion), Behaviour 9, Behaviour 10, Interaction 1
def test_example_missing_value_and_completion(runner):
    @click.command()
    @click.argument(
        "mode",
        type=click.Choice(
            ["Fast", "Safe"], case_sensitive=False, help={"Fast": "Use the fast path."}
        ),
    )
    def run(mode):
        pass

    result = runner.invoke(run, [])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: run [OPTIONS] {fast|safe}\n"
        "Try 'run --help' for help.\n"
        "\n"
        "Error: Missing argument '{fast|safe}'. Choose from:\n"
        "  fast  Use the fast path.\n"
        "  safe\n"
    )
    with click.Context(run) as ctx:
        items = run.params[0].type.shell_complete(ctx, run.params[0], "f")
    assert [(i.value, i.help) for i in items] == [("fast", "Use the fast path.")]


class _Plain(click.ParamType):
    name = "plain"


# Behaviour 1
@pytest.mark.parametrize(
    "make_type",
    [
        lambda: _Plain(),
        lambda: click.STRING,
        lambda: click.INT,
        lambda: click.FLOAT,
        lambda: click.BOOL,
        lambda: click.UUID,
        lambda: click.UNPROCESSED,
        lambda: click.Path(),
        lambda: click.File(),
        lambda: click.DateTime(),
        lambda: click.IntRange(0, 5),
        lambda: click.FloatRange(0, 1),
        lambda: click.Choice(["a", "b"]),
        lambda: click.Choice(["a", "b"], help={}),
        lambda: click.Tuple([click.Choice(["a"], help={"a": "A"}), click.INT]),
    ],
)
def test_get_value_help_returns_empty_list(make_type):
    assert make_type().get_value_help(None, None) == []


# Behaviour 2
def test_choice_help_storage():
    assert click.Choice(["a", "b"]).help is None
    assert click.Choice(["a", "b"], help=None).help is None
    assert click.Choice(["a", "b"], help={}).help is None
    proxy = pytypes.MappingProxyType({"a": "A"})
    c = click.Choice(["a", "b"], help=proxy)
    assert type(c.help) is dict
    assert c.help == {"a": "A"}


# Behaviour 2, Behaviour 3, Interaction 1 (enum labels)
def test_choice_help_enum_keys():
    c = click.Choice(Color, help={Color.RED: "Red things."})
    assert c.help == {Color.RED: "Red things."}
    assert c.get_value_help(None, None) == [("RED", "Red things."), ("GREEN", "")]


# Behaviour 3
def test_choice_get_value_help_rows():
    c = click.Choice(
        ["a", "b", "c"], help={"c": "Charlie", "a": "Alpha", "zzz": "ignored"}
    )
    expected = [("a", "Alpha"), ("b", ""), ("c", "Charlie")]
    assert c.get_value_help(None, None) == expected
    assert c.get_value_help(click.Option(["--m"]), None) == expected
    assert c.get_value_help(click.Argument(["m"]), None) == expected


# Behaviour 3, Interaction 1
def test_choice_labels_normalized():
    c = click.Choice(["Fast", "Safe"], case_sensitive=False, help={"Fast": "F"})
    assert c.get_value_help(None, None) == [("fast", "F"), ("safe", "")]

    c2 = click.Choice(["fast", "safe"], help={"fast": "F"})
    param = click.Option(["--mode"], type=c2)
    ctx = click.Context(click.Command("c"), token_normalize_func=str.upper)
    assert c2.get_value_help(param, ctx) == [("FAST", "F"), ("SAFE", "")]
    items = c2.shell_complete(ctx, param, "F")
    assert [(i.value, i.help) for i in items] == [("FAST", "F")]
    assert c2.get_missing_message(param, ctx) == "Choose from:\n  FAST  F\n  SAFE"


# Interaction 1
def test_token_normalize_func_labels_in_error(runner):
    @click.command(context_settings={"token_normalize_func": str.upper})
    @click.option("--mode", type=click.Choice(["fast", "safe"], help=MODES))
    def cli(mode):
        pass

    result = runner.invoke(cli, ["--mode", "x"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '--mode': 'x' is not one of 'FAST', 'SAFE'.\n"
        "  FAST  Use the fast path.\n"
        "  SAFE  Validate everything.\n"
    )


# Behaviour 4
def test_format_details_example_and_empty():
    fd = click.formatting.format_details
    assert (
        fd([("fast", "Use the fast path."), ("safe", "")])
        == "  fast  Use the fast path.\n  safe"
    )
    assert fd([]) == ""
    assert fd([("a", "")]) == "  a"


# Behaviour 4
def test_format_details_indent_spacing_and_no_wrap():
    fd = click.formatting.format_details
    assert (
        fd([("a", "x"), ("long", "y")], indent=4, col_spacing=3)
        == "    a      x\n    long   y"
    )
    long_desc = "word " * 60
    long_desc = long_desc.strip()
    assert fd([("a", long_desc)]) == "  a  " + long_desc


# Behaviour 4 (visible width)
def test_format_details_visible_width():
    fd = click.formatting.format_details
    styled = click.style("ab", fg="red")
    assert (
        fd([(styled, "d"), ("abc", "e")]) == "  " + styled + "   d\n  abc  e"
    )


# Behaviour 5
def test_write_dl_details_shorter_and_extra_entries():
    for details in ([[("x", "X")]], [[("x", "X")], [], [("z", "Z")]]):
        f = HelpFormatter(width=80)
        f.indent()
        f.write_dl([("--a", "Help A"), ("--bb", "Help B")], details=details)
        assert f.getvalue() == (
            "  --a   Help A\n" + " " * 10 + "x  X\n" + "  --bb  Help B\n"
        )


# Behaviour 5
def test_write_dl_details_col_spacing():
    f = HelpFormatter(width=80)
    f.write_dl([("--a", "Help")], col_spacing=4, details=[[("x", "X"), ("yy", "Y")]])
    assert f.getvalue() == ("--a    Help\n" + " " * 9 + "x   X\n" + " " * 9 + "yy  Y\n")


# Behaviour 5
@pytest.mark.parametrize(
    ("row", "indent", "multi_line"),
    [
        (("--opt", "word " * 20), 11, True),
        (("--opt", ""), 11, False),
        (("--" + "x" * 40, "Help text"), 36, True),
    ],
    ids=["wrapped", "empty-second", "long-first"],
)
def test_write_dl_details_after_row(row, indent, multi_line):
    base = HelpFormatter(width=40)
    base.indent()
    base.write_dl([row])
    baseline = base.getvalue()
    assert (baseline.count("\n") > 1) == multi_line

    f = HelpFormatter(width=40)
    f.indent()
    f.write_dl([row], details=[[("a", "A"), ("bb", "")]])
    assert f.getvalue() == baseline + " " * indent + "a   A\n" + " " * indent + "bb\n"


# Behaviour 5
def test_write_dl_empty_or_none_details_identical():
    rows = [("--a", "Alpha"), ("--b", ""), ("x" * 35, "Long")]
    base = HelpFormatter(width=80)
    base.write_dl(rows)
    for details in (None, [[], [], []], []):
        f = HelpFormatter(width=80)
        f.write_dl(rows, details=details)
        assert f.getvalue() == base.getvalue()


# Behaviour 6
def test_bad_parameter_details_attribute():
    assert click.BadParameter("bad.").details == []
    e = click.BadParameter("bad.", details=(r for r in [("a", "A")]))
    assert e.details == [("a", "A")]
    assert isinstance(e.details, list)


# Behaviour 6
def test_bad_parameter_format_message_with_details():
    details = [("a", "A"), ("bb", "")]
    tail = "\n  a   A\n  bb"
    e1 = click.BadParameter("bad.", param_hint="'--x'", details=details)
    assert e1.format_message() == "Invalid value for '--x': bad." + tail
    e2 = click.BadParameter("bad.", param=click.Option(["--mode"]), details=details)
    assert e2.format_message() == "Invalid value for '--mode': bad." + tail
    e3 = click.BadParameter("bad.", details=details)
    assert e3.format_message() == "Invalid value: bad." + tail
    for e in (e1, e2, e3):
        assert str(e) == "bad."
        assert e.message == "bad."


# Behaviour 6 (MissingParameter never appends details)
def test_missing_parameter_never_appends_details():
    e = click.MissingParameter(param_hint="'--x'", param_type="option")
    e.details = [("a", "A")]
    assert e.format_message() == "Missing option '--x'."


# Behaviour 7
def test_fail_attaches_type_rows():
    with pytest.raises(click.BadParameter) as exc:
        click.Choice(["fast", "safe"], help=MODES).fail("nope")
    assert exc.value.details == ROWS
    assert exc.value.message == "nope"
    with pytest.raises(click.BadParameter) as exc2:
        click.INT.fail("nope")
    assert exc2.value.details == []


# Behaviour 8, Interaction 5
def test_positional_arguments_section_with_detail_rows(runner):
    @click.command()
    @click.argument("mode", type=click.Choice(["fast", "safe"], help=MODES))
    def cli(mode):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert (
        "Positional arguments:\n  {fast|safe}\n"
        + " " * 17
        + "fast  Use the fast path.\n"
        + " " * 17
        + "safe  Validate everything.\n"
    ) in result.output


# Behaviour 8 (Group.format_commands passes no details)
def test_group_help_commands_without_details(runner):
    @click.group()
    @click.option("--mode", type=click.Choice(["fast", "safe"], help=MODES))
    def cli(mode):
        pass

    @cli.command(help="Do things.")
    def sub():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "fast  Use the fast path." in result.output
    assert result.output.endswith("Commands:\n  sub  Do things.\n")


# Behaviour 9, Behaviour 6
def test_missing_message_with_help(runner):
    c = click.Choice(["fast", "safe"], help=MODES)
    param = click.Option(["--mode"], type=c)
    assert c.get_missing_message(param, None) == (
        "Choose from:\n  fast  Use the fast path.\n  safe  Validate everything."
    )
    cli = make_mode_command(required=True)
    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Missing option '--mode'. Choose from:\n"
        "  fast  Use the fast path.\n"
        "  safe  Validate everything.\n"
    )


# Behaviour 10
def test_shell_complete_help_and_filtering():
    c = click.Choice(["fast", "safe", "slow"], help={"fast": "F", "slow": "S"})
    param = click.Option(["--mode"], type=c)
    ctx = click.Context(click.Command("c"))
    items = c.shell_complete(ctx, param, "s")
    assert [(i.value, i.help) for i in items] == [("safe", None), ("slow", "S")]
    items = c.shell_complete(ctx, param, "")
    assert [(i.value, i.help) for i in items] == [
        ("fast", "F"),
        ("safe", None),
        ("slow", "S"),
    ]


# Behaviour 11
def test_to_info_dict_help_key():
    info = click.Choice(["a", "b"], help={"a": "A"}).to_info_dict()
    assert info["help"] == {"a": "A"}
    assert info["choices"] == ("a", "b")
    assert "help" not in click.Choice(["a", "b"]).to_info_dict()
    assert "help" not in click.Choice(["a", "b"], help={}).to_info_dict()


# Interaction 2
def test_child_scope_inherits_normalizer(runner):
    @click.group(context_settings={"token_normalize_func": str.upper})
    def cli():
        pass

    @cli.command()
    @click.option(
        "--mode",
        type=click.Choice(["fast", "safe"], help=MODES),
        help="Execution mode.",
    )
    def sub(mode):
        pass

    result = runner.invoke(cli, ["sub", "--help"])
    assert result.exit_code == 0
    assert (
        "  --mode [FAST|SAFE]  Execution mode.\n"
        + " " * 24
        + "FAST  Use the fast path.\n"
        + " " * 24
        + "SAFE  Validate everything.\n"
    ) in result.output

    result = runner.invoke(cli, ["sub", "--mode", "x"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '--mode': 'x' is not one of 'FAST', 'SAFE'.\n"
        "  FAST  Use the fast path.\n"
        "  SAFE  Validate everything.\n"
    )

    with cli.make_context("cli", ["sub"], resilient_parsing=True) as ctx:
        sub_ctx = sub.make_context("sub", [], parent=ctx, resilient_parsing=True)
        param = sub.params[0]
        items = param.type.shell_complete(sub_ctx, param, "")
    assert [(i.value, i.help) for i in items] == [
        ("FAST", "Use the fast path."),
        ("SAFE", "Validate everything."),
    ]


# Interaction 3
def test_show_choices_false_only_suppresses_help_rows(runner):
    cli = make_mode_command(show_choices=False)
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Use the fast path." not in result.output
    assert "Validate everything." not in result.output

    result = runner.invoke(cli, ["--mode", "x"])
    assert result.exit_code == 2
    assert result.output.endswith(ERROR_TAIL)

    req = make_mode_command(show_choices=False, required=True)
    result = runner.invoke(req, [])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Missing option '--mode'. Choose from:\n"
        "  fast  Use the fast path.\n"
        "  safe  Validate everything.\n"
    )

    param = cli.params[0]
    with click.Context(cli) as ctx:
        items = param.type.shell_complete(ctx, param, "")
    assert [(i.value, i.help) for i in items] == ROWS


# Interaction 4
def test_hidden_option_has_no_detail_rows(runner):
    @click.command()
    @click.option(
        "--mode", type=click.Choice(["fast", "safe"], help=MODES), hidden=True
    )
    @click.option("--name", help="A name.")
    def cli(mode, name):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "--mode" not in result.output
    assert "Use the fast path." not in result.output


# Interaction 4
def test_custom_metavar_keeps_detail_rows(runner):
    cli = make_mode_command(metavar="MODE")
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert (
        "  --mode MODE  Execution mode.\n"
        + " " * 17
        + "fast  Use the fast path.\n"
        + " " * 17
        + "safe  Validate everything.\n"
    ) in result.output


# Interaction 6
@pytest.mark.parametrize(
    ("args", "option_kwargs", "extra", "env"),
    [
        (["--mode", "x"], {}, {}, None),
        (["--mode=x"], {}, {}, None),
        ([], {"envvar": "CLICK_TEST_MODE_VALUE"}, {}, "x"),
        ([], {}, {"default_map": {"mode": "x"}}, None),
        ([], {"default": "x"}, {}, None),
    ],
    ids=["cmdline", "cmdline-eq", "envvar", "default-map", "default"],
)
def test_error_sources_carry_details(
    runner, monkeypatch, args, option_kwargs, extra, env
):
    if env is not None:
        monkeypatch.setenv("CLICK_TEST_MODE_VALUE", env)
    cli = make_mode_command(**option_kwargs)
    result = runner.invoke(cli, args, **extra)
    assert result.exit_code == 2
    assert result.output.endswith(ERROR_TAIL)

    with pytest.raises(click.BadParameter) as exc:
        cli.main(list(args), prog_name="cli", standalone_mode=False, **extra)
    assert exc.value.details == ROWS


# Interaction 6 (Context.invoke)
def test_error_from_context_invoke(runner):
    target = make_mode_command(default="x")

    @click.command()
    @click.pass_context
    def outer(ctx):
        ctx.invoke(target)

    with pytest.raises(click.BadParameter) as exc:
        outer.main([], prog_name="outer", standalone_mode=False)
    assert exc.value.details == ROWS

    result = runner.invoke(outer, [])
    assert result.exit_code == 2
    assert result.output.endswith(
        "'x' is not one of 'fast', 'safe'.\n"
        "  fast  Use the fast path.\n"
        "  safe  Validate everything.\n"
    )


# Interaction 7
def test_prompt_reask_line_has_no_details(runner):
    @click.command()
    @click.option(
        "--mode", type=click.Choice(["fast", "safe"], help=MODES), prompt=True
    )
    def cli(mode):
        click.echo(f"got {mode}")

    result = runner.invoke(cli, [], input="x\nfast\n")
    assert result.exit_code == 0
    assert "Error: 'x' is not one of 'fast', 'safe'." in result.output.splitlines()
    assert "Error: 'x' is not one of 'fast', 'safe'.\n  fast" not in result.output
    assert "got fast" in result.output


# Interaction 8
def test_tuple_details(runner):
    choice = click.Choice(["fast", "safe"], help=MODES)

    @click.command()
    @click.option("--pair", type=click.Tuple([choice, click.INT]), help="Pair.")
    def cli(pair):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Use the fast path." not in result.output

    with pytest.raises(click.BadParameter) as exc:
        cli.main(["--pair", "x", "1"], prog_name="cli", standalone_mode=False)
    assert exc.value.details == ROWS

    with pytest.raises(click.BadParameter) as exc2:
        click.Tuple([choice, click.INT]).convert(("fast",), None, None)
    assert exc2.value.details == []


# Interaction 9
def test_callback_bad_parameter_details(runner):
    def cb_plain(ctx, param, value):
        raise click.BadParameter("bad.")

    def cb_details(ctx, param, value):
        raise click.BadParameter("bad.", details=[("a", "A")])

    @click.command()
    @click.option("--name", callback=cb_plain)
    def plain(name):
        pass

    @click.command()
    @click.option("--name", callback=cb_details)
    def detailed(name):
        pass

    with pytest.raises(click.BadParameter) as exc:
        plain.main(["--name", "v"], prog_name="plain", standalone_mode=False)
    assert exc.value.details == []

    result = runner.invoke(plain, ["--name", "v"])
    assert result.exit_code == 2
    assert result.output.endswith("Error: Invalid value for '--name': bad.\n")

    result = runner.invoke(detailed, ["--name", "v"])
    assert result.exit_code == 2
    assert result.output.endswith("Error: Invalid value for '--name': bad.\n  a  A\n")


# Interaction 10
def test_custom_type_get_value_help(runner):
    class Level(click.ParamType):
        name = "level"

        def get_value_help(self, param, ctx):
            return [("low", "Quiet."), ("high", "Loud.")]

        def convert(self, value, param, ctx):
            if value in ("low", "high"):
                return value
            self.fail(f"{value!r} is not a level.", param, ctx)

    @click.command()
    @click.option("--level", type=Level(), help="Level.")
    def cli(level):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert (
        "  --level LEVEL  Level.\n"
        + " " * 19
        + "low   Quiet.\n"
        + " " * 19
        + "high  Loud.\n"
    ) in result.output

    result = runner.invoke(cli, ["--level", "x"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '--level': 'x' is not a level.\n"
        "  low   Quiet.\n"
        "  high  Loud.\n"
    )


# Existing behaviour guards


def test_guard_choice_metavar_and_error_without_help(runner):
    @click.command()
    @click.option("--mode", type=click.Choice(["a", "b"]))
    def cli(mode):
        pass

    result = runner.invoke(cli, ["--help"])
    assert "--mode [a|b]" in result.output
    result = runner.invoke(cli, ["--mode", "x"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '--mode': 'x' is not one of 'a', 'b'.\n"
    )


def test_guard_choice_missing_message_without_help(runner):
    c = click.Choice(["a", "b"])
    param = click.Option(["--mode"], type=c)
    assert c.get_missing_message(param, None) == "Choose from:\n\ta,\n\tb"

    @click.command()
    @click.option("--mode", type=click.Choice(["a", "b"]), required=True)
    def cli(mode):
        pass

    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Missing option '--mode'. Choose from:\n\ta,\n\tb\n"
    )


def test_guard_choice_completion_and_info_dict_without_help():
    c = click.Choice(["a", "b"])
    param = click.Option(["--mode"], type=c)
    ctx = click.Context(click.Command("c"))
    items = c.shell_complete(ctx, param, "")
    assert [(i.value, i.help) for i in items] == [("a", None), ("b", None)]
    assert c.to_info_dict() == {
        "choices": ("a", "b"),
        "case_sensitive": True,
        "param_type": "Choice",
        "name": "choice",
    }


def test_guard_choice_dict_choices_iterates_keys():
    c = click.Choice({"a": "Alpha", "b": "Beta"})
    assert c.choices == ("a", "b")
    assert c.convert("a", None, None) == "a"
    param = click.Option(["--mode"], type=c)
    assert c.get_missing_message(param, None) == "Choose from:\n\ta,\n\tb"
    ctx = click.Context(click.Command("c"))
    items = c.shell_complete(ctx, param, "")
    assert [(i.value, i.help) for i in items] == [("a", None), ("b", None)]


def test_guard_int_error_no_trailing_lines(runner):
    @click.command()
    @click.option("--n", type=int)
    def cli(n):
        pass

    result = runner.invoke(cli, ["--n", "x"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "\nError: Invalid value for '--n': 'x' is not a valid integer.\n"
    )


@pytest.mark.parametrize(
    ("kind", "expected_start", "expected_end"),
    [
        ("path", "Error: Invalid value for '--v': Path ", "does not exist."),
        (
            "datetime",
            "Error: Invalid value for '--v': 'x' does not match the formats",
            "'%Y-%m-%d %H:%M:%S'.",
        ),
        (
            "bool",
            "Error: Invalid value for '--v': 'x' is not a valid boolean.",
            "yes",
        ),
    ],
)
def test_guard_other_type_errors_no_trailing_lines(
    runner, tmp_path, kind, expected_start, expected_end
):
    if kind == "path":
        ty = click.Path(exists=True)
        value = str(tmp_path / "missing.txt")
    elif kind == "datetime":
        ty = click.DateTime()
        value = "x"
    else:
        ty = click.BOOL
        value = "x"

    @click.command()
    @click.option("--v", type=ty)
    def cli(v):
        pass

    result = runner.invoke(cli, ["--v", value])
    assert result.exit_code == 2
    last = result.output.splitlines()[-1]
    assert last.startswith(expected_start)
    assert last.endswith(expected_end)
    assert result.output.endswith(last + "\n")


def test_guard_bad_parameter_format_message_unchanged():
    assert (
        click.BadParameter("bad.", param_hint="'--x'").format_message()
        == "Invalid value for '--x': bad."
    )
    assert (
        click.BadParameter("bad.", param_hint=["--a", "--b"]).format_message()
        == "Invalid value for '--a' / '--b': bad."
    )
    assert click.BadParameter("bad.").format_message() == "Invalid value: bad."


def test_guard_str_bad_parameter_and_missing_parameter():
    assert str(click.BadParameter("bad.", param_hint="'--x'")) == "bad."
    assert str(click.MissingParameter()) == "Missing parameter: None"
    assert str(click.MissingParameter(param=click.Option(["--x"]))) == (
        "Missing parameter: x"
    )
    assert str(click.MissingParameter("msg")) == "msg"
    assert (
        click.MissingParameter(param_hint="'--x'", param_type="option").format_message()
        == "Missing option '--x'."
    )


def test_guard_positional_section_omitted(runner):
    @click.command()
    @click.argument("name")
    @click.argument("mode", type=click.Choice(["a", "b"]))
    def cli(name, mode):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Positional arguments" not in result.output
    assert result.output == (
        "Usage: cli [OPTIONS] NAME {a|b}\n"
        "\n"
        "Options:\n"
        "  --help  Show this message and exit.\n"
    )


def test_guard_write_dl_without_details():
    f = HelpFormatter(width=80)
    f.write_dl([("--a", "Alpha"), ("--b", ""), ("x" * 35, "Long")])
    assert f.getvalue() == (
        "--a" + " " * 29 + "Alpha\n"
        "--b\n" + "x" * 35 + "\n" + " " * 32 + "Long\n"
    )


def test_guard_write_dl_three_columns_raises():
    f = HelpFormatter(width=80)
    with pytest.raises(TypeError, match="Expected two columns for definition list"):
        f.write_dl([("a", "b", "c")])


def test_guard_prompt_reask_line(runner):
    @click.command()
    @click.option("--mode", type=click.Choice(["a", "b"]), prompt=True)
    def cli(mode):
        click.echo(f"got {mode}")

    result = runner.invoke(cli, [], input="x\na\n")
    assert result.exit_code == 0
    assert "Error: 'x' is not one of 'a', 'b'.\n" in result.output
    assert "got a" in result.output


def test_guard_usage_error_exit_code(runner):
    @click.command()
    def cli():
        pass

    result = runner.invoke(cli, ["--nope"])
    assert result.exit_code == 2
    assert "Error: No such option '--nope'." in result.output


def test_guard_group_commands_section(runner):
    @click.group()
    def cli():
        pass

    @cli.command(help="Do things.")
    def sub():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert result.output.endswith(
        "Options:\n  --help  Show this message and exit.\n\nCommands:\n  sub  Do things.\n"
    )
