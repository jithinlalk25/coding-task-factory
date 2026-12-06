import enum

import pytest

import click
from click.core import ParameterSource
from click.formatting import wrap_text


class Color(enum.Enum):
    RED = "r"
    GREEN = "g"
    BLUE = "b"


COLORS = ["red", "green", "blue"]
MENU = "1) red\n2) green\n3) blue\n"
ENUM_MENU = "1) RED\n2) GREEN\n3) BLUE\n"
INVALID_TWO = (
    "Error: Invalid value for '--color': '2' is not one of 'red', 'green', 'blue'."
)


def build_prompt_command(choice_type, text="Color", context_settings=None, **kwargs):
    results = []

    @click.command(context_settings=context_settings or {})
    def cli():
        value = click.prompt(text, type=choice_type, menu=True, **kwargs)
        results.append(value)
        click.echo(f"value={value!r}")

    return cli, results


def build_color_option_command(**option_kwargs):
    @click.command()
    @click.option("--color", **option_kwargs)
    def cli(color):
        click.echo(f"color={color}")

    return cli


# Behaviour 1, Examples (write_menu)
def test_write_menu_example():
    f = click.HelpFormatter(width=20)
    assert f.write_menu(["short", "a much longer label here"]) is None
    assert f.getvalue() == "1) short\n2) a much longer\n   label here\n"


# Behaviour 1
def test_write_menu_numbers_are_not_padded():
    labels = [chr(ord("a") + i) for i in range(9)] + ["aaa bbb ccc"]
    f = click.HelpFormatter(width=12)
    f.write_menu(labels)
    expected = "".join(f"{i}) {labels[i - 1]}\n" for i in range(1, 10))
    expected += (
        wrap_text("aaa bbb ccc", 12, initial_indent="10) ", subsequent_indent="    ")
        + "\n"
    )
    assert f.getvalue() == expected
    assert f.getvalue().startswith("1) a\n2) b\n")
    assert "\n10) " in f.getvalue()


# Behaviour 1
def test_write_menu_respects_current_indent():
    f = click.HelpFormatter(width=20)
    f.indent()
    f.write_menu(["x", "a much longer label here"])
    expected = (
        "  1) x\n"
        + wrap_text(
            "a much longer label here",
            20,
            initial_indent="  2) ",
            subsequent_indent="     ",
        )
        + "\n"
    )
    assert f.getvalue() == expected


# Behaviour 1
@pytest.mark.parametrize(
    ("indent", "expected"), [(False, "1)\n2) x\n"), (True, "  1)\n  2) x\n")]
)
def test_write_menu_empty_label(indent, expected):
    f = click.HelpFormatter(width=40)
    if indent:
        f.indent()
    f.write_menu(["", "x"])
    assert f.getvalue() == expected


# Behaviour 1
def test_write_menu_empty_iterable_and_any_iterable():
    f = click.HelpFormatter(width=40)
    assert f.write_menu([]) is None
    assert f.getvalue() == ""
    f.write_menu(iter(()))
    assert f.getvalue() == ""
    f.write("head\n")
    f.write_menu(label for label in ["a", "b"])
    assert f.getvalue() == "head\n1) a\n2) b\n"


# Behaviour 2 (non-str values are returned unchanged)
@pytest.mark.parametrize("value", [2, b"1", Color.RED, None])
def test_resolve_menu_input_non_str_unchanged(value):
    choice = click.Choice(COLORS)
    assert choice.resolve_menu_input(value) is value


# Behaviour 2 (a name always wins over a number)
def test_resolve_menu_input_name_wins_over_number():
    assert click.Choice(["1", "2", "3"]).resolve_menu_input("2") == "2"
    assert click.Choice(["c", "b", "1"]).resolve_menu_input("1") == "1"
    choice = click.Choice(["Red", "Green"], case_sensitive=False)
    assert choice.resolve_menu_input("GREEN") == "GREEN"


# Behaviour 2, Interaction 2 (names are compared with the context normalization)
def test_resolve_menu_input_uses_context_normalization():
    choice = click.Choice(["a", "b", "c", "2"])
    ctx = click.Context(
        click.Command("cmd"), token_normalize_func=lambda s: s.lstrip("0")
    )
    assert choice.resolve_menu_input("02", None, ctx) == "02"
    assert choice.resolve_menu_input("02") == "b"


# Behaviour 2 (ASCII digits select the original choice object)
def test_resolve_menu_input_number_returns_original_choice():
    assert click.Choice(Color).resolve_menu_input("2") is Color.GREEN
    assert click.Choice(COLORS).resolve_menu_input("3") == "blue"
    assert click.Choice(COLORS).resolve_menu_input("001") == "red"
    result = click.Choice([10, 20, 30]).resolve_menu_input("2")
    assert result == 20
    assert isinstance(result, int)


# Behaviour 2 (out of range numbers raise BadParameter with param and ctx)
@pytest.mark.parametrize("value", ["0", "00", "4", "10"])
def test_resolve_menu_input_out_of_range(value):
    choice = click.Choice(COLORS)
    ctx = click.Context(click.Command("cmd"))
    param = click.Option(["--color"], type=choice)
    with pytest.raises(click.BadParameter) as exc_info:
        choice.resolve_menu_input(value, param, ctx)
    assert exc_info.value.message == (
        f"{value!r} is not a valid menu number. Choose a number from 1 to 3."
    )
    assert exc_info.value.param is param
    assert exc_info.value.ctx is ctx


# Behaviour 2 (out of range without param or ctx)
def test_resolve_menu_input_out_of_range_without_param_or_ctx():
    choice = click.Choice(["a", "b"])
    with pytest.raises(click.BadParameter) as exc_info:
        choice.resolve_menu_input("3")
    assert exc_info.value.message == (
        "'3' is not a valid menu number. Choose a number from 1 to 2."
    )


# Behaviour 2 (any other input is returned unchanged)
@pytest.mark.parametrize(
    "value",
    ["", " 2", "2 ", "-1", "+1", "1.0", "1_0", "abc", "\u00b2", "\u0661"],
)
def test_resolve_menu_input_other_input_unchanged(value):
    assert click.Choice(COLORS).resolve_menu_input(value) == value


# Behaviour 3 (menu, prompt line, typed number)
def test_prompt_menu_basic(runner):
    cli, results = build_prompt_command(click.Choice(COLORS))
    result = runner.invoke(cli, input="2\n")
    assert result.exit_code == 0, result.output
    assert result.output == MENU + "Color: 2\nvalue='green'\n"
    assert results == ["green"]


# Behaviour 3 (typed names and numbers return the original choice), Interaction 2
@pytest.mark.parametrize(
    ("typed", "expected"),
    [("1", Color.RED), ("BLUE", Color.BLUE), ("02", Color.GREEN)],
)
def test_prompt_menu_returns_original_enum_choice(runner, typed, expected):
    cli, results = build_prompt_command(click.Choice(Color))
    result = runner.invoke(cli, input=f"{typed}\n")
    assert result.exit_code == 0, result.output
    assert result.output.startswith(ENUM_MENU + f"Color: {typed}\n")
    assert len(results) == 1
    assert results[0] is expected


# Behaviour 2, Behaviour 3 (a name wins over a number in the prompt)
def test_prompt_menu_name_wins_over_number(runner):
    cli, results = build_prompt_command(click.Choice(["3", "2", "1"]))
    result = runner.invoke(cli, input="1\n")
    assert result.exit_code == 0, result.output
    assert result.output == "1) 3\n2) 2\n3) 1\nColor: 1\nvalue='1'\n"
    assert results == ["1"]


# Behaviour 3 (UsageError re-prompts, menu written once)
def test_prompt_menu_errors_reprompt_without_repeating_menu(runner):
    cli, results = build_prompt_command(click.Choice(COLORS))
    result = runner.invoke(cli, input="0\n9\npurple\nblue\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        MENU
        + "Color: 0\n"
        + "Error: '0' is not a valid menu number. Choose a number from 1 to 3.\n"
        + "Color: 9\n"
        + "Error: '9' is not a valid menu number. Choose a number from 1 to 3.\n"
        + "Color: purple\n"
        + "Error: 'purple' is not one of 'red', 'green', 'blue'.\n"
        + "Color: blue\nvalue='blue'\n"
    )
    assert results == ["blue"]


# Behaviour 3 (prompt line), Interaction 1
@pytest.mark.parametrize("show_choices", [True, False])
def test_prompt_menu_omits_choices_suffix(runner, show_choices):
    cli, results = build_prompt_command(
        click.Choice(COLORS), show_choices=show_choices
    )
    result = runner.invoke(cli, input="1\n")
    assert result.output == MENU + "Color: 1\nvalue='red'\n"
    assert "(red, green, blue)" not in result.output
    assert results == ["red"]


# Behaviour 3 (default preview, empty input with default), Interaction 3
@pytest.mark.parametrize(
    ("choice_type", "default", "menu", "preview", "expected"),
    [
        (click.Choice(COLORS), "green", MENU, " [2]", "green"),
        (click.Choice(COLORS), "blue", MENU, " [3]", "blue"),
        (click.Choice(COLORS, case_sensitive=False), "GREEN", MENU, " [2]", "green"),
        (click.Choice(Color), Color.BLUE, ENUM_MENU, " [3]", Color.BLUE),
    ],
)
def test_prompt_menu_default_shown_as_number(
    runner, choice_type, default, menu, preview, expected
):
    cli, results = build_prompt_command(choice_type, default=default)
    result = runner.invoke(cli, input="\n")
    assert result.exit_code == 0, result.output
    assert result.output == menu + f"Color{preview}: \nvalue={expected!r}\n"
    assert len(results) == 1
    assert results[0] == expected


# Behaviour 3 (preview fallback, empty input never a menu number), Interaction 3
@pytest.mark.parametrize(
    ("choices", "default", "menu", "error"),
    [
        (
            COLORS,
            "purple",
            MENU,
            "Error: 'purple' is not one of 'red', 'green', 'blue'.",
        ),
        (["a", "b", "c"], "3", "1) a\n2) b\n3) c\n", "Error: '3' is not one of 'a', 'b', 'c'."),
    ],
)
def test_prompt_menu_unmatched_default(runner, choices, default, menu, error):
    cli, results = build_prompt_command(click.Choice(choices), default=default)
    result = runner.invoke(cli, input="\n2\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        menu
        + f"Color [{default}]: \n{error}\n"
        + f"Color [{default}]: 2\nvalue={choices[1]!r}\n"
    )
    assert results == [choices[1]]


# Behaviour 3 (show_default False and string)
@pytest.mark.parametrize(
    ("show_default", "line"), [(False, "Color: "), ("custom", "Color [(custom)]: ")]
)
def test_prompt_menu_show_default_variants(runner, show_default, line):
    cli, results = build_prompt_command(
        click.Choice(COLORS), default="green", show_default=show_default
    )
    result = runner.invoke(cli, input="\n")
    assert result.exit_code == 0, result.output
    assert result.output == MENU + line + "\nvalue='green'\n"
    assert results == ["green"]


# Behaviour 3 (menu written to stderr with err=True)
def test_prompt_menu_err_writes_menu_to_stderr(runner):
    cli, results = build_prompt_command(click.Choice(COLORS), err=True)
    result = runner.invoke(cli, input="2\n")
    assert result.exit_code == 0, result.output
    assert MENU in result.stderr
    assert "1) red" not in result.stdout
    assert "value='green'" in result.stdout
    assert results == ["green"]


# Behaviour 3 (confirmation prompt compares raw text, menu not repeated)
def test_prompt_menu_confirmation(runner):
    cli, results = build_prompt_command(click.Choice(COLORS), confirmation_prompt=True)
    result = runner.invoke(cli, input="2\ngreen\n2\n2\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        MENU
        + "Color: 2\nRepeat for confirmation: green\n"
        + "Error: The two entered values do not match.\n"
        + "Color: 2\nRepeat for confirmation: 2\nvalue='green'\n"
    )
    assert results == ["green"]


# Behaviour 3 (value_proc converts the resolved input)
def test_prompt_menu_value_proc(runner):
    cli, results = build_prompt_command(
        click.Choice(COLORS), value_proc=lambda v: f"<{v}>"
    )
    result = runner.invoke(cli, input="3\n")
    assert result.exit_code == 0, result.output
    assert result.output == MENU + "Color: 3\nvalue='<blue>'\n"
    assert results == ["<blue>"]


# Behaviour 3 (menu ignored for non-Choice types)
def test_prompt_menu_ignored_for_other_types(runner):
    cli, results = build_prompt_command(click.INT, text="Age")
    result = runner.invoke(cli, input="x\n5\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Age: x\nError: 'x' is not a valid integer.\nAge: 5\nvalue=5\n"
    )
    assert results == [5]


# Interaction 2 (token_normalize_func labels), Behaviour 3 (menu labels)
def test_prompt_menu_token_normalize_func(runner):
    cli, results = build_prompt_command(
        click.Choice(["Red", "Green", "Blue"]),
        context_settings={"token_normalize_func": lambda s: s.lower()},
    )
    result = runner.invoke(cli, input="GREEN\n")
    assert result.exit_code == 0, result.output
    assert result.output == MENU + "Color: GREEN\nvalue='Green'\n"
    assert results == ["Green"]


# Interaction 2 (case_sensitive=False, enum names casefolded)
@pytest.mark.parametrize(
    ("choice_type", "typed", "expected"),
    [
        (click.Choice(["Red", "GREEN", "blue"], case_sensitive=False), "2", "GREEN"),
        (click.Choice(Color, case_sensitive=False), "3", Color.BLUE),
    ],
)
def test_prompt_menu_case_insensitive_labels(runner, choice_type, typed, expected):
    cli, results = build_prompt_command(choice_type)
    result = runner.invoke(cli, input=f"{typed}\n")
    assert result.exit_code == 0, result.output
    assert result.output.startswith(MENU + f"Color: {typed}\n")
    assert len(results) == 1
    assert results[0] == expected


# Interaction 8 (hide_input with menu masks errors)
def test_prompt_menu_hide_input(runner):
    cli, results = build_prompt_command(click.Choice(COLORS), hide_input=True)
    result = runner.invoke(cli, input="9\n2\n")
    assert result.exit_code == 0, result.output
    assert result.output.startswith(MENU)
    assert result.output.count("1) red\n") == 1
    assert (
        "Error: '***' is not a valid menu number. Choose a number from 1 to 3."
        in result.output
    )
    assert "9" not in result.output
    assert results == ["green"]


# Examples (first example), Behaviour 4
def test_option_menu_example_output(runner):
    cli = build_color_option_command(
        type=click.Choice(COLORS), prompt=True, prompt_menu=True, default="green"
    )
    result = runner.invoke(cli, input="7\n\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        "1) red\n"
        "2) green\n"
        "3) blue\n"
        "Color [2]: 7\n"
        "Error: '7' is not a valid menu number. Choose a number from 1 to 3.\n"
        "Color [2]: \n"
        "color=green\n"
    )


# Examples (second example), Behaviour 4
def test_option_menu_example_number_selects(runner):
    cli = build_color_option_command(
        type=click.Choice(COLORS), prompt=True, prompt_menu=True, default="green"
    )
    result = runner.invoke(cli, input="1\n")
    assert result.exit_code == 0, result.output
    assert result.output.endswith("Color [2]: 1\ncolor=red\n")


# Interaction 5, Examples (third example), Compatibility 2
@pytest.mark.parametrize(
    ("option_kwargs", "args", "invoke_kwargs"),
    [
        ({"prompt": True, "default": "green"}, ["--color", "2"], {}),
        (
            {"prompt": True, "envvar": "CLICK_MENU_TEST_COLOR"},
            [],
            {"env": {"CLICK_MENU_TEST_COLOR": "2"}},
        ),
        ({}, [], {"default_map": {"color": "2"}}),
    ],
)
def test_option_menu_numbers_not_resolved_from_non_interactive_sources(
    runner, option_kwargs, args, invoke_kwargs
):
    cli = build_color_option_command(
        type=click.Choice(COLORS), prompt_menu=True, **option_kwargs
    )
    result = runner.invoke(cli, args, **invoke_kwargs)
    assert result.exit_code == 2
    assert result.output.splitlines()[-1] == INVALID_TWO
    assert "1) red" not in result.output


# Interaction 3 (default_map entry shown as a number and selected)
def test_option_menu_default_map_preview(runner):
    cli = build_color_option_command(
        type=click.Choice(COLORS), prompt=True, prompt_menu=True
    )
    result = runner.invoke(cli, [], input="\n", default_map={"color": "blue"})
    assert result.exit_code == 0, result.output
    assert result.output == MENU + "Color [3]: \ncolor=blue\n"


# Interaction 3 (unmatched default shown raw and re-prompts)
def test_option_menu_unmatched_default(runner):
    cli = build_color_option_command(
        type=click.Choice(COLORS), prompt=True, prompt_menu=True, default="purple"
    )
    result = runner.invoke(cli, input="\n1\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        MENU
        + "Color [purple]: \n"
        + "Error: 'purple' is not one of 'red', 'green', 'blue'.\n"
        + "Color [purple]: 1\ncolor=red\n"
    )


# Interaction 4 (prompt_required=False)
def test_option_menu_prompt_required_false(runner):
    cli = build_color_option_command(
        type=click.Choice(COLORS),
        prompt=True,
        prompt_required=False,
        prompt_menu=True,
    )
    result = runner.invoke(cli, ["--color"], input="3\n")
    assert result.exit_code == 0, result.output
    assert result.output == MENU + "Color: 3\ncolor=blue\n"
    for args in (["--color", "red"], ["--color=red"]):
        result = runner.invoke(cli, args)
        assert result.exit_code == 0, result.output
        assert result.output == "color=red\n"


# Behaviour 4, Interaction 7 (callback, ctx.params, ParameterSource)
def test_option_menu_callback_and_parameter_source(runner):
    seen = {"callback": []}

    def callback(ctx, param, value):
        seen["callback"].append(value)
        return value

    @click.command()
    @click.option(
        "--color",
        type=click.Choice(Color),
        prompt=True,
        prompt_menu=True,
        callback=callback,
    )
    @click.pass_context
    def cli(ctx, color):
        seen["arg"] = color
        seen["param"] = ctx.params["color"]
        seen["source"] = ctx.get_parameter_source("color")

    result = runner.invoke(cli, input="2\n")
    assert result.exit_code == 0, result.output
    assert result.output == ENUM_MENU + "Color: 2\n"
    assert seen["callback"]
    assert all(value is Color.GREEN for value in seen["callback"])
    assert seen["arg"] is Color.GREEN
    assert seen["param"] is Color.GREEN
    assert seen["source"] is ParameterSource.PROMPT


# Behaviour 3 (UsageError re-prompts), Behaviour 4 (normal parameter processing)
def test_option_menu_callback_error_reprompts(runner):
    def callback(ctx, param, value):
        if value == "red":
            raise click.BadParameter("red is not allowed")
        return value

    cli = build_color_option_command(
        type=click.Choice(COLORS), prompt=True, prompt_menu=True, callback=callback
    )
    result = runner.invoke(cli, input="1\n2\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        MENU + "Color: 1\nError: red is not allowed\nColor: 2\ncolor=green\n"
    )


# Interaction 2, Behaviour 4 (inherited token_normalize_func applies to subcommand)
def test_option_menu_inherits_token_normalize_func(runner):
    @click.group(context_settings={"token_normalize_func": lambda s: s.lower()})
    def grp():
        pass

    @grp.command()
    @click.option(
        "--color",
        type=click.Choice(["Red", "Green", "Blue"]),
        prompt=True,
        prompt_menu=True,
    )
    def sub(color):
        click.echo(f"color={color}")

    result = runner.invoke(grp, ["sub"], input="2\n")
    assert result.exit_code == 0, result.output
    assert result.output == MENU + "Color: 2\ncolor=Green\n"


# Interaction 6 (menu width from inherited terminal_width)
def test_option_menu_uses_inherited_terminal_width(runner):
    long_label = "alpha beta gamma delta epsilon zeta"

    @click.group(context_settings={"terminal_width": 30})
    def grp():
        pass

    @grp.command()
    @click.option(
        "--item",
        type=click.Choice([long_label, "short"]),
        prompt=True,
        prompt_menu=True,
    )
    def sub(item):
        click.echo(f"item={item}")

    expected_menu = (
        wrap_text(long_label, 30, initial_indent="1) ", subsequent_indent="   ")
        + "\n2) short\n"
    )
    assert "\n   " in expected_menu
    result = runner.invoke(grp, ["sub"], input="2\n")
    assert result.exit_code == 0, result.output
    assert result.output == expected_menu + "Item: 2\nitem=short\n"


# Interaction 6 (custom Context.formatter_class is used)
def test_option_menu_uses_custom_formatter_class(runner):
    class NarrowFormatter(click.HelpFormatter):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.width = 20

    class NarrowContext(click.Context):
        formatter_class = NarrowFormatter

    class NarrowCommand(click.Command):
        context_class = NarrowContext

    @click.command(cls=NarrowCommand)
    @click.option(
        "--item",
        type=click.Choice(["short", "a much longer label here"]),
        prompt=True,
        prompt_menu=True,
    )
    def cli(item):
        click.echo(f"item={item}")

    result = runner.invoke(cli, input="1\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        "1) short\n2) a much longer\n   label here\nItem: 1\nitem=short\n"
    )


# Behaviour 4 (flag ignored for non-Choice types)
def test_option_prompt_menu_ignored_for_non_choice(runner):
    @click.command()
    @click.option("--count", type=int, prompt=True, prompt_menu=True)
    def cli(count):
        click.echo(f"count={count}")

    result = runner.invoke(cli, input="5\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Count: 5\ncount=5\n"


# Behaviour 4 (flag ignored for boolean flags)
def test_option_prompt_menu_ignored_for_bool_flag(runner):
    @click.command()
    @click.option("--flag/--no-flag", prompt=True, prompt_menu=True)
    def cli(flag):
        click.echo(f"flag={flag}")

    result = runner.invoke(cli, input="y\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Flag [y/N]: y\nflag=True\n"


# Behaviour 4 (flag ignored without prompt, with multiple or nargs != 1)
def test_option_prompt_menu_ignored_without_prompt_or_single_value(runner):
    @click.command()
    @click.option("--color", type=click.Choice(COLORS), prompt_menu=True)
    @click.option("--many", type=click.Choice(COLORS), multiple=True, prompt_menu=True)
    @click.option("--pair", type=click.Choice(COLORS), nargs=2, prompt_menu=True)
    def cli(color, many, pair):
        click.echo(f"color={color} many={many} pair={pair}")

    result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "color=None many=() pair=None\n"
    result = runner.invoke(
        cli,
        ["--color", "red", "--many", "red", "--many", "blue", "--pair", "green", "blue"],
    )
    assert result.exit_code == 0, result.output
    assert result.output == (
        "color=red many=('red', 'blue') pair=('green', 'blue')\n"
    )


# Public interface (prompt_menu attribute), Compatibility 3
def test_option_prompt_menu_attribute():
    opt = click.Option(
        ["--color"], type=click.Choice(COLORS), prompt=True, prompt_menu=True
    )
    assert opt.prompt_menu is True
    assert click.Option(["--color"]).prompt_menu is False
    assert "prompt_menu" not in opt.to_info_dict()

    @click.command()
    @click.option("--color", type=click.Choice(COLORS), prompt=True, prompt_menu=True)
    def cli(color):
        pass

    assert cli.params[0].prompt_menu is True


# Existing behaviour guards


def test_guard_choice_prompt_without_menu_shows_choices(runner):
    cli = build_color_option_command(
        type=click.Choice(COLORS), prompt=True, default="green"
    )
    result = runner.invoke(cli, input="\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Color (red, green, blue) [green]: \ncolor=green\n"


def test_guard_choice_prompt_show_choices_false(runner):
    cli = build_color_option_command(
        type=click.Choice(COLORS), prompt=True, default="green", show_choices=False
    )
    result = runner.invoke(cli, input="\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Color [green]: \ncolor=green\n"


def test_guard_choice_prompt_rejects_numbers(runner):
    @click.command()
    def cli():
        click.echo(click.prompt("Color", type=click.Choice(COLORS)))

    result = runner.invoke(cli, input="2\nblue\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Color (red, green, blue): 2\n"
        "Error: '2' is not one of 'red', 'green', 'blue'.\n"
        "Color (red, green, blue): blue\n"
        "blue\n"
    )


@pytest.mark.parametrize(
    ("args", "invoke_kwargs"),
    [
        (["--color", "2"], {}),
        ([], {"env": {"CLICK_GUARD_TEST_COLOR": "2"}}),
        ([], {"default_map": {"color": "2"}}),
    ],
)
def test_guard_choice_rejects_numbers_from_non_interactive_sources(
    runner, args, invoke_kwargs
):
    cli = build_color_option_command(
        type=click.Choice(COLORS), envvar="CLICK_GUARD_TEST_COLOR"
    )
    result = runner.invoke(cli, args, **invoke_kwargs)
    assert result.exit_code == 2
    assert result.output.splitlines()[-1] == INVALID_TWO


def test_guard_option_to_info_dict_unchanged():
    opt = click.Option(
        ["--color"], type=click.Choice(["red", "green"]), prompt=True, default="green"
    )
    assert opt.to_info_dict() == {
        "name": "color",
        "param_type_name": "option",
        "opts": ["--color"],
        "secondary_opts": [],
        "type": {
            "param_type": "Choice",
            "name": "choice",
            "choices": ("red", "green"),
            "case_sensitive": True,
        },
        "required": False,
        "nargs": 1,
        "multiple": False,
        "default": "green",
        "envvar": None,
        "help": None,
        "prompt": "Color",
        "is_flag": False,
        "flag_value": None,
        "count": False,
        "hidden": False,
    }


def test_guard_context_to_info_dict_keys_unchanged():
    @click.command()
    @click.option("--color", type=click.Choice(COLORS), prompt=True)
    def cli(color):
        pass

    with click.Context(cli) as ctx:
        info = ctx.to_info_dict()

    assert set(info) == {
        "command",
        "info_name",
        "allow_extra_args",
        "allow_interspersed_args",
        "ignore_unknown_options",
        "auto_envvar_prefix",
    }
    assert set(info["command"]) == {
        "name",
        "params",
        "help",
        "epilog",
        "short_help",
        "hidden",
        "deprecated",
    }
    option_keys = {
        "name",
        "param_type_name",
        "opts",
        "secondary_opts",
        "type",
        "required",
        "nargs",
        "multiple",
        "default",
        "envvar",
        "help",
        "prompt",
        "is_flag",
        "flag_value",
        "count",
        "hidden",
    }
    assert info["command"]["params"]
    for param in info["command"]["params"]:
        assert set(param) == option_keys


def test_guard_choice_metavar_and_messages():
    choice = click.Choice(COLORS)
    ctx = click.Context(click.Command("cmd"))
    param = click.Option(["--color"], type=choice)
    assert choice.get_metavar(param, ctx) == "[red|green|blue]"
    assert choice.get_missing_message(param, ctx) == (
        "Choose from:\n\tred,\n\tgreen,\n\tblue"
    )
    assert choice.get_invalid_choice_message("2", ctx) == (
        "'2' is not one of 'red', 'green', 'blue'."
    )


def test_guard_choice_help_page_and_missing_option(runner):
    @click.command()
    @click.option(
        "--color", type=click.Choice(COLORS), required=True, help="Pick a color."
    )
    def cli(color):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "Usage: cli [OPTIONS]\n" in result.output
    assert "  --color [red|green|blue]  Pick a color.  [required]\n" in result.output
    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert (
        "Error: Missing option '--color'. Choose from:\n\tred,\n\tgreen,\n\tblue"
        in result.output
    )


def test_guard_write_dl_and_write_usage_unchanged():
    f = click.HelpFormatter(width=40)
    f.write_dl([("--a", "help a"), ("--bb", "help b")])
    assert f.getvalue() == "--a   help a\n--bb  help b\n"

    f = click.HelpFormatter(width=40)
    f.indent()
    f.write_dl([("--a", "help a"), ("--bb", "")])
    assert f.getvalue() == "  --a   help a\n  --bb\n"

    f = click.HelpFormatter(width=40)
    f.write_usage("prog", "[OPTIONS] ARG")
    assert f.getvalue() == "Usage: prog [OPTIONS] ARG\n"

    f = click.HelpFormatter(width=40)
    f.write_usage("prog")
    assert f.getvalue() == "Usage: prog\n"


def test_guard_non_choice_prompt_error_loop(runner):
    @click.command()
    def cli():
        click.echo(click.prompt("Age", type=int))

    result = runner.invoke(cli, input="abc\n5\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Age: abc\nError: 'abc' is not a valid integer.\nAge: 5\n5\n"
    )


def test_guard_bool_flag_confirm_prompt(runner):
    @click.command()
    @click.option("--flag/--no-flag", prompt=True)
    def cli(flag):
        click.echo(f"flag={flag}")

    result = runner.invoke(cli, input="x\ny\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Flag [y/N]: x\nError: invalid input\nFlag [y/N]: y\nflag=True\n"
    )


def test_guard_hidden_prompt_masks_error(runner):
    @click.command()
    def cli():
        value = click.prompt("Pin", type=int, hide_input=True)
        click.echo(f"value={value}")

    result = runner.invoke(cli, input="abc\n5\n")
    assert result.exit_code == 0, result.output
    assert "Error: '***' is not a valid integer.\n" in result.output
    assert "abc" not in result.output
    assert result.output.endswith("value=5\n")
