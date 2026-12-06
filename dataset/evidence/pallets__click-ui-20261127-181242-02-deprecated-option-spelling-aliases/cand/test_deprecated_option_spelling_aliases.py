import click
import pytest
from click.shell_completion import ShellComplete

USAGE_CLI = "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"


def warn(alias, replacement):
    return (
        f"DeprecationWarning: The option '{alias}' is deprecated,"
        f" use '{replacement}' instead.\n"
    )


def make_output_cli():
    @click.command("cli")
    @click.option("-o", "--output", type=int, deprecated_opts=["--out", "-O"])
    def cli(output):
        click.echo(f"output={output}")

    return cli


def make_paint_cli(deprecated_opts):
    @click.command("paint")
    @click.option("--color/--no-color", default=True, deprecated_opts=deprecated_opts)
    def paint(color):
        click.echo(f"color={color}")

    return paint


def completion_values(cli, args, incomplete):
    comp = ShellComplete(cli, {}, cli.name, "_CLI_COMPLETE")
    return [item.value for item in comp.get_completions(args, incomplete)]


# Public interface
def test_option_stores_deprecated_opts_as_list():
    opt = click.Option(["-o", "--output"], deprecated_opts=("--out", "-O"))
    assert opt.deprecated_opts == ["--out", "-O"]
    assert click.Option(["-o", "--output"]).deprecated_opts == []
    assert click.Option(["-o", "--output"], deprecated_opts=None).deprecated_opts == []
    flag = click.Option(
        ["--color/--no-color"], deprecated_opts=["--colour/--no-colour"]
    )
    assert flag.deprecated_opts == ["--colour/--no-colour"]


# Public interface
def test_option_decorator_forwards_deprecated_opts():
    @click.command("cli")
    @click.option("-o", "--output", deprecated_opts=["--out"])
    def cli(output):
        pass

    (param,) = cli.params
    assert isinstance(param, click.Option)
    assert param.deprecated_opts == ["--out"]


# Public interface
def test_argument_rejects_deprecated_opts():
    with pytest.raises(TypeError):
        click.Argument(["name"], deprecated_opts=["--name"])


# Behaviour 2
@pytest.mark.parametrize(
    ("decls", "kwargs", "deprecated_opts", "exc"),
    [
        (["-o", "--output"], {}, "--out", TypeError),
        (["-o", "--output"], {}, ["out"], ValueError),
        (["-o", "--output"], {}, ["--output"], ValueError),
        (["-o", "--output"], {}, ["-o"], ValueError),
        (["--color/--no-color"], {}, ["--no-color"], ValueError),
        (["--color/--no-color"], {}, ["--color"], ValueError),
        (["--color/--no-color"], {}, ["--colour/--no-color"], ValueError),
        (["-o", "--output"], {}, ["--out/--no-out"], TypeError),
        (["-o", "--output"], {}, ["/out;/no-out"], TypeError),
        (["--verbose"], {"is_flag": True}, ["--verb/--no-verb"], TypeError),
    ],
)
def test_construction_validation(decls, kwargs, deprecated_opts, exc):
    with pytest.raises(exc):
        click.Option(decls, deprecated_opts=deprecated_opts, **kwargs)


# Examples 1, Behaviour 1, Behaviour 5
def test_example_warning_and_value(runner):
    result = runner.invoke(make_output_cli(), ["--out", "3"])
    assert result.exit_code == 0
    assert result.output == warn("--out", "--output") + "output=3\n"
    assert warn("--out", "--output") in result.stderr
    assert "DeprecationWarning" not in result.stdout


# Examples 2, Behaviour 5, Behaviour 6
def test_example_conversion_error_uses_alias_hint(runner):
    result = runner.invoke(make_output_cli(), ["-O", "x"])
    assert result.exit_code == 2
    assert result.output == (
        warn("-O", "--output")
        + USAGE_CLI
        + "Error: Invalid value for '-O' (deprecated alias of '--output'):"
        " 'x' is not a valid integer.\n"
    )


# Examples 3, Behaviour 5, Interaction 2
def test_example_multiple_across_spellings(runner):
    @click.command()
    @click.option("-o", "--output", multiple=True, deprecated_opts=["--out", "-O"])
    def multi(output):
        click.echo(output)

    result = runner.invoke(
        multi, ["-O", "a", "--output", "b", "--out", "c", "-O", "d"]
    )
    assert result.exit_code == 0
    assert result.output == (
        warn("-O", "--output")
        + warn("--out", "--output")
        + "('a', 'b', 'c', 'd')\n"
    )


# Examples 4, Behaviour 3, Behaviour 4
def test_example_bool_flag_false_side(runner):
    paint = make_paint_cli(["--colour/--no-colour"])
    result = runner.invoke(paint, ["--no-colour"])
    assert result.exit_code == 0
    assert result.output == warn("--no-colour", "--no-color") + "color=False\n"


# Behaviour 3
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--colour"], warn("--colour", "--color") + "color=True\n"),
        (["--no-colour"], warn("--no-colour", "--no-color") + "color=False\n"),
    ],
)
def test_bool_split_strips_whitespace(runner, args, expected):
    paint = make_paint_cli(["--colour / --no-colour"])
    result = runner.invoke(paint, args)
    assert result.exit_code == 0
    assert result.output == expected


# Behaviour 3
def test_bool_entry_without_separator_maps_to_true(runner):
    @click.command("paint")
    @click.option("--color/--no-color", default=False, deprecated_opts=["--colour"])
    def paint(color):
        click.echo(f"color={color}")

    result = runner.invoke(paint, ["--colour"])
    assert result.exit_code == 0
    assert result.output == warn("--colour", "--color") + "color=True\n"


# Behaviour 3
def test_bool_entry_with_empty_right_side(runner):
    @click.command("paint")
    @click.option("--color/--no-color", default=False, deprecated_opts=["--colour/"])
    def paint(color):
        click.echo(f"color={color}")

    result = runner.invoke(paint, ["--colour"])
    assert result.exit_code == 0
    assert result.output == warn("--colour", "--color") + "color=True\n"

    result = runner.invoke(paint, ["--no-colour"])
    assert result.exit_code == 2
    assert "No such option '--no-colour'" in result.output


# Behaviour 2, Behaviour 3
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["/dbg"], warn("/dbg", "/debug") + "debug=True\n"),
        (["/no-dbg"], warn("/no-dbg", "/no-debug") + "debug=False\n"),
    ],
)
def test_bool_semicolon_separator_for_slash_entries(runner, args, expected):
    @click.command("cli")
    @click.option("/debug;/no-debug", deprecated_opts=["/dbg;/no-dbg"])
    def cli(debug):
        click.echo(f"debug={debug}")

    result = runner.invoke(cli, args)
    assert result.exit_code == 0
    assert result.output == expected


# Behaviour 4
@pytest.mark.parametrize(
    ("decls", "expected"),
    [
        (("-x", "--ext", "--extended", "val"), "--extended"),
        (("--abc", "--xyz", "val"), "--abc"),
        (("--xyz", "--abc", "val"), "--xyz"),
    ],
)
def test_replacement_longest_and_first_on_tie(runner, decls, expected):
    @click.command("cli")
    @click.option(*decls, deprecated_opts=["--old"])
    def cli(val):
        click.echo(f"val={val}")

    result = runner.invoke(cli, ["--old", "1"])
    assert result.exit_code == 0
    assert result.output == warn("--old", expected) + "val=1\n"


# Behaviour 4
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--colour"], warn("--colour", "--color") + "color=True\n"),
        (["--no-colour"], warn("--no-colour", "--no-color") + "color=False\n"),
    ],
)
def test_replacement_longest_secondary_opt(runner, args, expected):
    @click.command("cli")
    @click.option(
        "-c/-C",
        "--color/--no-color",
        "color",
        default=None,
        deprecated_opts=["--colour/--no-colour"],
    )
    def cli(color):
        click.echo(f"color={color}")

    result = runner.invoke(cli, args)
    assert result.exit_code == 0
    assert result.output == expected


# Behaviour 5
def test_one_warning_per_distinct_spelling(runner):
    result = runner.invoke(make_output_cli(), ["--out", "1", "--out", "2"])
    assert result.exit_code == 0
    assert result.output == warn("--out", "--output") + "output=2\n"


# Behaviour 5
def test_warning_per_invocation(runner):
    cli = make_output_cli()
    first = runner.invoke(cli, ["--out", "1"])
    second = runner.invoke(cli, ["--out", "2"])
    assert first.output == warn("--out", "--output") + "output=1\n"
    assert second.output == warn("--out", "--output") + "output=2\n"


# Behaviour 5
def test_no_warning_with_resilient_parsing(capsys):
    cli = make_output_cli()
    ctx = cli.make_context("cli", ["--out", "3"], resilient_parsing=True)
    assert ctx.params["output"] == 3
    captured = capsys.readouterr()
    assert "DeprecationWarning" not in captured.err
    assert "DeprecationWarning" not in captured.out


# Behaviour 5, Interaction 10
def test_parser_error_aborts_before_warning(runner):
    cli = make_output_cli()
    result = runner.invoke(cli, ["--out"])
    assert result.exit_code == 2
    assert result.output == (
        USAGE_CLI + "Error: Option '--out' requires an argument.\n"
    )

    result = runner.invoke(cli, ["--out", "1", "--output"])
    assert result.exit_code == 2
    assert "DeprecationWarning" not in result.output
    assert "Error: Option '--output' requires an argument." in result.output


# Interaction 10
def test_parser_error_does_not_take_value_names_alias(runner):
    paint = make_paint_cli(["--colour/--no-colour"])
    result = runner.invoke(paint, ["--colour=1"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: paint [OPTIONS]\nTry 'paint --help' for help.\n\n"
        "Error: Option '--colour' does not take a value.\n"
    )


# Behaviour 6
def test_hint_from_callback_bad_parameter(runner):
    def check(ctx, param, value):
        if value == "bad":
            raise click.BadParameter("nope")
        return value

    @click.command("cli")
    @click.option("-o", "--output", callback=check, deprecated_opts=["--out"])
    def cli(output):
        click.echo(f"output={output}")

    result = runner.invoke(cli, ["--out", "bad"])
    assert result.exit_code == 2
    assert result.output == (
        warn("--out", "--output")
        + USAGE_CLI
        + "Error: Invalid value for '--out' (deprecated alias of '--output'): nope\n"
    )


# Behaviour 6
def test_explicit_param_hint_untouched(runner):
    def check(ctx, param, value):
        raise click.BadParameter("nope", param_hint="custom")

    @click.command("cli")
    @click.option("-o", "--output", callback=check, deprecated_opts=["--out"])
    def cli(output):
        pass

    result = runner.invoke(cli, ["--out", "v"])
    assert result.exit_code == 2
    assert "Error: Invalid value for custom: nope\n" in result.output
    assert "deprecated alias of" not in result.output


# Behaviour 6
@pytest.mark.parametrize(
    ("args", "hint"),
    [
        (["--out", "1", "--output", "y"], "'-o' / '--output'"),
        (["--output", "1", "--out", "y"], "'--out' (deprecated alias of '--output')"),
    ],
)
def test_hint_depends_on_last_spelling(runner, args, hint):
    result = runner.invoke(make_output_cli(), args)
    assert result.exit_code == 2
    assert result.output == (
        warn("--out", "--output")
        + USAGE_CLI
        + f"Error: Invalid value for {hint}: 'y' is not a valid integer.\n"
    )


# Behaviour 6
def test_hint_with_show_envvar(runner):
    @click.command("cli")
    @click.option(
        "-o",
        "--output",
        type=int,
        envvar="CLICK_DEP_HINT_OUT",
        show_envvar=True,
        deprecated_opts=["--out"],
    )
    def cli(output):
        pass

    result = runner.invoke(cli, ["--out", "x"], env={"CLICK_DEP_HINT_OUT": None})
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--out' (deprecated alias of '--output')"
        " (env var: 'CLICK_DEP_HINT_OUT'): 'x' is not a valid integer.\n"
    ) in result.output


# Behaviour 6
def test_param_hint_set_on_exception_non_standalone():
    cli = make_output_cli()
    with pytest.raises(click.BadParameter) as exc_info:
        cli.main(["--out", "x"], prog_name="cli", standalone_mode=False)
    assert exc_info.value.param_hint == "'--out' (deprecated alias of '--output')"
    assert exc_info.value.format_message() == (
        "Invalid value for '--out' (deprecated alias of '--output'):"
        " 'x' is not a valid integer."
    )


# Behaviour 6, Interaction 5
def test_get_error_hint_stays_normal(capsys):
    cli = make_output_cli()
    ctx = cli.make_context("cli", ["--out", "3"])
    (opt,) = cli.params
    assert opt.get_error_hint(ctx) == "'-o' / '--output'"
    assert opt.get_error_hint(None) == "'-o' / '--output'"
    capsys.readouterr()


# Behaviour 6, Compatibility 13
def test_missing_parameter_message_unchanged(runner):
    @click.command("cli")
    @click.option("-o", "--output", required=True, deprecated_opts=["--out"])
    def cli(output):
        pass

    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert result.output == USAGE_CLI + "Error: Missing option '-o' / '--output'.\n"


# Interaction 1
@pytest.mark.parametrize(
    ("args", "alias"),
    [
        (["--out", "5"], "--out"),
        (["--out=5"], "--out"),
        (["-O", "5"], "-O"),
        (["-O5"], "-O"),
        (["-vO", "5"], "-O"),
    ],
)
def test_input_forms(runner, args, alias):
    @click.command("cli")
    @click.option("-v", "--verbose", is_flag=True)
    @click.option("-o", "--output", type=int, deprecated_opts=["--out", "-O"])
    @click.pass_context
    def cli(ctx, verbose, output):
        source = ctx.get_parameter_source("output")
        click.echo(f"output={output} source={source.name}")

    result = runner.invoke(cli, args)
    assert result.exit_code == 0
    assert result.output == warn(alias, "--output") + "output=5 source=COMMANDLINE\n"


# Interaction 2
@pytest.mark.parametrize(
    ("args", "value"),
    [
        (["--out", "1", "--output", "2"], "2"),
        (["--output", "2", "--out", "1"], "1"),
    ],
)
def test_last_occurrence_wins(runner, args, value):
    result = runner.invoke(make_output_cli(), args)
    assert result.exit_code == 0
    assert result.output == warn("--out", "--output") + f"output={value}\n"


# Interaction 2
def test_count_counts_all_spellings(runner):
    @click.command("cli")
    @click.option("-v", "--verbose", count=True, deprecated_opts=["-V", "--loud"])
    def cli(verbose):
        click.echo(f"count={verbose}")

    result = runner.invoke(cli, ["-v", "-V", "--loud", "-vV"])
    assert result.exit_code == 0
    assert result.output == (
        warn("-V", "--verbose") + warn("--loud", "--verbose") + "count=5\n"
    )


# Interaction 2, Compatibility 4
def test_callbacks_follow_invocation_order_with_alias(runner):
    def make_cb(label):
        def cb(ctx, param, value):
            if value:
                click.echo(f"cb {label}")
            return value

        return cb

    @click.command("cli")
    @click.option("--a", callback=make_cb("a"))
    @click.option("--b", callback=make_cb("b"), deprecated_opts=["--old-b"])
    def cli(a, b):
        pass

    result = runner.invoke(cli, ["--old-b", "1", "--a", "2"])
    assert result.exit_code == 0
    assert result.output == warn("--old-b", "--b") + "cb b\ncb a\n"


# Interaction 2, Compatibility 4
def test_eager_order_includes_alias_uses(runner):
    def make_cb(label):
        def cb(ctx, param, value):
            if value:
                click.echo(f"cb {label}")
            return value

        return cb

    @click.command("cli")
    @click.option("--e1", is_flag=True, is_eager=True, callback=make_cb("e1"))
    @click.option(
        "--e2",
        is_flag=True,
        is_eager=True,
        callback=make_cb("e2"),
        deprecated_opts=["--old-e2"],
    )
    @click.option("--plain", callback=make_cb("plain"))
    def cli(e1, e2, plain):
        pass

    result = runner.invoke(cli, ["--plain", "p", "--old-e2", "--e1"])
    assert result.exit_code == 0
    assert result.output == warn("--old-e2", "--e2") + "cb e2\ncb e1\ncb plain\n"


# Interaction 3
def test_parameter_level_deprecation_follows_spelling_warning(runner):
    @click.command("cli")
    @click.option("-o", "--output", deprecated=True, deprecated_opts=["--out"])
    def cli(output):
        click.echo(f"output={output}")

    result = runner.invoke(cli, ["--out", "1"])
    assert result.exit_code == 0
    assert result.output == (
        warn("--out", "--output")
        + "DeprecationWarning: The option 'output' is deprecated.\n"
        + "output=1\n"
    )


# Interaction 4
@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"env": {"CLICK_DEP_OUTPUT": "7"}}, "output=7\n"),
        (
            {
                "auto_envvar_prefix": "APP",
                "env": {"CLICK_DEP_OUTPUT": None, "APP_OUTPUT": "8"},
            },
            "output=8\n",
        ),
        (
            {"default_map": {"output": 9}, "env": {"CLICK_DEP_OUTPUT": None}},
            "output=9\n",
        ),
        ({"env": {"CLICK_DEP_OUTPUT": None}}, "output=4\n"),
    ],
)
def test_other_sources_never_warn(runner, kwargs, expected):
    @click.command("cli")
    @click.option(
        "-o",
        "--output",
        type=int,
        default=4,
        envvar="CLICK_DEP_OUTPUT",
        deprecated_opts=["--out"],
    )
    def cli(output):
        click.echo(f"output={output}")

    result = runner.invoke(cli, [], **kwargs)
    assert result.exit_code == 0
    assert result.output == expected


# Interaction 4
def test_envvar_error_uses_normal_hint(runner):
    @click.command("cli")
    @click.option(
        "-o", "--output", type=int, envvar="CLICK_DEP_OUTPUT", deprecated_opts=["--out"]
    )
    def cli(output):
        pass

    result = runner.invoke(cli, [], env={"CLICK_DEP_OUTPUT": "x"})
    assert result.exit_code == 2
    assert result.output == (
        USAGE_CLI
        + "Error: Invalid value for '-o' / '--output': 'x' is not a valid integer.\n"
    )


# Interaction 4
def test_alias_triggering_prompt_warns(runner):
    @click.command("cli")
    @click.option(
        "-o",
        "--output",
        type=int,
        prompt=True,
        prompt_required=False,
        deprecated_opts=["--out"],
    )
    @click.pass_context
    def cli(ctx, output):
        source = ctx.get_parameter_source("output")
        click.echo(f"output={output} source={source.name}")

    result = runner.invoke(cli, ["--out"], input="3\n")
    assert result.exit_code == 0
    assert warn("--out", "--output") in result.output
    assert "output=3 source=PROMPT\n" in result.output


# Interaction 5, Compatibility 2
def test_help_and_introspection_identical(runner):
    def build(with_alias):
        extra_o = {"deprecated_opts": ["--out", "-O"]} if with_alias else {}
        extra_c = {"deprecated_opts": ["--colour/--no-colour"]} if with_alias else {}

        @click.command("cli")
        @click.option("-o", "--output", type=int, help="Output number.", **extra_o)
        @click.option(
            "--color/--no-color",
            default=True,
            show_default=True,
            help="Colorize.",
            **extra_c,
        )
        @click.argument("name", required=False)
        def cli(output, color, name):
            pass

        return cli

    plain = build(False)
    aliased = build(True)

    for args in (["--help"], ["--bogus"], ["-o", "x"]):
        r_plain = runner.invoke(plain, args)
        r_alias = runner.invoke(aliased, args)
        assert r_alias.exit_code == r_plain.exit_code
        assert r_alias.output == r_plain.output

    ctx_plain = click.Context(plain, info_name="cli")
    ctx_alias = click.Context(aliased, info_name="cli")
    assert aliased.get_usage(ctx_alias) == plain.get_usage(ctx_plain)
    assert ctx_alias.to_info_dict() == ctx_plain.to_info_dict()
    assert aliased.get_help_option_names(ctx_alias) == plain.get_help_option_names(
        ctx_plain
    )

    for p_plain, p_alias in zip(plain.params, aliased.params, strict=True):
        assert p_alias.to_info_dict() == p_plain.to_info_dict()
        assert p_alias.get_error_hint(ctx_alias) == p_plain.get_error_hint(ctx_plain)
        assert p_alias.get_help_record(ctx_alias) == p_plain.get_help_record(
            ctx_plain
        )
        if isinstance(p_plain, click.Option):
            assert p_alias.get_help_spec(ctx_alias) == p_plain.get_help_spec(ctx_plain)

    out_info = aliased.params[0].to_info_dict()
    assert out_info["opts"] == ["-o", "--output"]
    assert out_info["secondary_opts"] == []
    color_info = aliased.params[1].to_info_dict()
    assert color_info["opts"] == ["--color"]
    assert color_info["secondary_opts"] == ["--no-color"]


# Interaction 6
def test_shell_completion_never_proposes_aliases():
    cli = make_output_cli()
    values = completion_values(cli, [], "-")
    assert "-o" in values
    assert "--output" in values
    assert "-O" not in values
    assert "--out" not in values

    values = completion_values(cli, ["--out", "1"], "--")
    assert "--output" not in values
    assert "--out" not in values


# Interaction 6
def test_shell_completion_multiple_still_proposes_primary():
    @click.command("cli")
    @click.option("-o", "--output", multiple=True, deprecated_opts=["--out"])
    def cli(output):
        pass

    values = completion_values(cli, ["--out", "a"], "--")
    assert "--output" in values
    assert "--out" not in values


# Interaction 6
def test_shell_completion_bool_aliases_hidden():
    paint = make_paint_cli(["--colour/--no-colour"])
    values = completion_values(paint, [], "--")
    assert "--color" in values
    assert "--no-color" in values
    assert "--colour" not in values
    assert "--no-colour" not in values


# Interaction 7
def test_no_such_option_suggestions_exclude_aliases(runner):
    result = runner.invoke(make_output_cli(), ["--outpt"])
    assert result.exit_code == 2
    assert result.output == (
        USAGE_CLI + "Error: No such option '--outpt'. Did you mean '--output'?\n"
    )


# Interaction 8
def test_help_name_claimed_by_alias(runner):
    @click.command("cli", context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("--manual", is_flag=True, deprecated_opts=["--help"])
    def cli(manual):
        click.echo(f"manual={manual}")

    ctx = click.Context(cli, info_name="cli", help_option_names=["-h", "--help"])
    assert cli.get_help_option_names(ctx) == ["-h"]

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert result.output == warn("--help", "--manual") + "manual=True\n"

    result = runner.invoke(cli, ["-h"])
    assert result.exit_code == 0
    assert "Usage: cli [OPTIONS]" in result.output
    assert "DeprecationWarning" not in result.output

    result = runner.invoke(cli, ["--bogus"])
    assert result.exit_code == 2
    assert "Try 'cli -h' for help." in result.output


# Interaction 8
def test_help_name_claimed_by_false_side_alias(runner):
    @click.command("cli", context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("--color/--no-color", default=True, deprecated_opts=["--colour/-h"])
    def cli(color):
        click.echo(f"color={color}")

    ctx = click.Context(cli, info_name="cli", help_option_names=["-h", "--help"])
    assert cli.get_help_option_names(ctx) == ["--help"]

    result = runner.invoke(cli, ["-h"])
    assert result.exit_code == 0
    assert result.output == warn("-h", "--no-color") + "color=False\n"


# Interaction 8
def test_no_help_option_when_all_names_claimed(runner):
    @click.command("cli")
    @click.option("--manual", is_flag=True, deprecated_opts=["--help"])
    def cli(manual):
        click.echo(f"manual={manual}")

    ctx = click.Context(cli, info_name="cli")
    assert cli.get_help_option(ctx) is None

    result = runner.invoke(cli, ["--bogus"])
    assert result.exit_code == 2
    assert "Try " not in result.output
    assert "Error: No such option '--bogus'." in result.output


# Interaction 9
def test_group_alias_warns_once(runner):
    @click.group("cli")
    @click.option("--level", deprecated_opts=["--lvl"])
    def cli(level):
        click.echo(f"level={level}")

    @cli.command("sub")
    def sub():
        click.echo("sub")

    result = runner.invoke(cli, ["--lvl", "2", "sub"])
    assert result.exit_code == 0
    assert result.output == warn("--lvl", "--level") + "level=2\nsub\n"


# Interaction 9
def test_subcommand_alias_only_in_declaring_command(runner):
    @click.group("cli")
    def cli():
        pass

    @cli.command("sub")
    @click.option("--output", deprecated_opts=["--out"])
    def sub(output):
        click.echo(f"output={output}")

    @cli.command("other")
    def other():
        click.echo("other")

    result = runner.invoke(cli, ["--out", "1", "sub"])
    assert result.exit_code == 2
    assert "Error: No such option '--out'." in result.output
    assert "DeprecationWarning" not in result.output

    result = runner.invoke(cli, ["other", "--out", "1"])
    assert result.exit_code == 2
    assert "Error: No such option '--out'." in result.output

    with pytest.raises(click.NoSuchOption):
        cli.main(["--out", "1", "sub"], prog_name="cli", standalone_mode=False)

    result = runner.invoke(cli, ["sub", "--out", "1"])
    assert result.exit_code == 0
    assert result.output == warn("--out", "--output") + "output=1\n"


# Interaction 9
def test_chain_mode_warnings_before_callbacks(runner):
    @click.group("cli", chain=True)
    def cli():
        pass

    @cli.command("a")
    @click.option("--x", deprecated_opts=["--old-x"])
    def a(x):
        click.echo(f"a {x}")

    @cli.command("b")
    @click.option("--y", deprecated_opts=["--old-y"])
    def b(y):
        click.echo(f"b {y}")

    result = runner.invoke(cli, ["a", "--old-x", "1", "b", "--old-y", "2"])
    assert result.exit_code == 0
    assert result.output == (
        warn("--old-x", "--x") + warn("--old-y", "--y") + "a 1\nb 2\n"
    )


# Interaction 10
def test_new_prefix_from_alias(runner):
    @click.command("cli")
    @click.option("-o", "--output", deprecated_opts=["+O"])
    def cli(output):
        click.echo(f"output={output}")

    result = runner.invoke(cli, ["+O", "5"])
    assert result.exit_code == 0
    assert result.output == warn("+O", "--output") + "output=5\n"


# Interaction 10
def test_token_normalization(runner):
    @click.command("cli", context_settings={"token_normalize_func": str.lower})
    @click.option("-o", "--output", deprecated_opts=["--Out"])
    def cli(output):
        click.echo(f"output={output}")

    result = runner.invoke(cli, ["--OUT", "5"])
    assert result.exit_code == 0
    assert result.output == warn("--Out", "--output") + "output=5\n"


# Interaction 11, Interaction 5
def test_collision_later_registered_wins(runner):
    @click.command("cli")
    @click.option("--alpha")
    @click.option("--beta", deprecated_opts=["--alpha"])
    def first(alpha, beta):
        click.echo(f"alpha={alpha} beta={beta}")

    result = runner.invoke(first, ["--alpha", "x"])
    assert result.exit_code == 0
    assert result.output == warn("--alpha", "--beta") + "alpha=None beta=x\n"

    @click.command("cli")
    @click.option("--beta", deprecated_opts=["--alpha"])
    @click.option("--alpha")
    def second(alpha, beta):
        click.echo(f"alpha={alpha} beta={beta}")

    result = runner.invoke(second, ["--alpha", "x"])
    assert result.exit_code == 0
    assert result.output == "alpha=x beta=None\n"

    result = runner.invoke(second, ["--help"])
    assert result.exit_code == 0


# Compatibility 6
def test_feature_switch_via_alias(runner):
    @click.command("cli")
    @click.option("--upper", "transform", flag_value="upper", default=True)
    @click.option("--lower", "transform", flag_value="lower", deprecated_opts=["--lo"])
    def cli(transform):
        click.echo(f"transform={transform}")

    result = runner.invoke(cli, ["--lo"])
    assert result.exit_code == 0
    assert result.output == warn("--lo", "--lower") + "transform=lower\n"

    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert result.output == "transform=upper\n"


# Compatibility 11
def test_ignore_unknown_cluster_with_alias(runner):
    @click.command(
        "cli",
        context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
    )
    @click.option("-o", "--output", is_flag=True, deprecated_opts=["-O"])
    @click.pass_context
    def cli(ctx, output):
        click.echo(f"output={output} args={ctx.args}")

    result = runner.invoke(cli, ["-XO"])
    assert result.exit_code == 0
    assert result.output == warn("-O", "--output") + "output=True args=['-X']\n"


# Existing behaviour guards


def test_guard_info_dict_int_option():
    opt = click.Option(["-o", "--output"], type=int)
    assert opt.to_info_dict() == {
        "name": "output",
        "param_type_name": "option",
        "opts": ["-o", "--output"],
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


def test_guard_info_dict_bool_flag():
    opt = click.Option(["--color/--no-color"], default=True)
    assert opt.to_info_dict() == {
        "name": "color",
        "param_type_name": "option",
        "opts": ["--color"],
        "secondary_opts": ["--no-color"],
        "type": {"param_type": "Bool", "name": "boolean"},
        "required": False,
        "nargs": 1,
        "multiple": False,
        "default": True,
        "envvar": None,
        "help": None,
        "prompt": None,
        "is_flag": True,
        "flag_value": True,
        "count": False,
        "hidden": False,
    }


def test_guard_parser_parse_args_triple():
    @click.command("cli")
    @click.option("-o", "--output")
    def cli(output):
        pass

    ctx = click.Context(cli, info_name="cli")
    parser = cli.make_parser(ctx)
    result = parser.parse_args(["-o", "3", "extra"])
    assert isinstance(result, tuple)
    assert len(result) == 3
    opts, largs, order = result
    assert opts == {"output": "3"}
    assert largs == ["extra"]
    assert order == [cli.params[0]]


def test_guard_parser_add_option_signature():
    cmd = click.Command("cli")
    ctx = click.Context(cmd, info_name="cli")
    parser = cmd.make_parser(ctx)
    extra = click.Option(["--extra"])
    flag = click.Option(["--flag"], is_flag=True)
    parser.add_option(extra, ["--extra"], "extra", "store", 1, None)
    parser.add_option(
        obj=flag, opts=["--flag"], dest="flag", action="store_const", const=True
    )
    opts, largs, order = parser.parse_args(["--extra", "v", "--flag"])
    assert opts == {"extra": "v", "flag": True}
    assert largs == []
    assert order == [extra, flag]


def test_guard_callbacks_and_eager_follow_invocation_order(runner):
    def make_cb(label):
        def cb(ctx, param, value):
            if value:
                click.echo(f"cb {label}")
            return value

        return cb

    @click.command("cli")
    @click.option("--a", callback=make_cb("a"))
    @click.option("--b", callback=make_cb("b"))
    @click.option("--e1", is_flag=True, is_eager=True, callback=make_cb("e1"))
    @click.option("--e2", is_flag=True, is_eager=True, callback=make_cb("e2"))
    def cli(a, b, e1, e2):
        pass

    result = runner.invoke(cli, ["--b", "1", "--a", "2", "--e2", "--e1"])
    assert result.exit_code == 0
    assert result.output == "cb e2\ncb e1\ncb b\ncb a\n"


@pytest.mark.parametrize(
    ("show_envvar", "hint"),
    [
        (False, "'-o' / '--output'"),
        (True, "'-o' / '--output' (env var: 'CLICK_GUARD_OUT')"),
    ],
)
def test_guard_bad_parameter_hint_primary(runner, show_envvar, hint):
    @click.command("cli")
    @click.option(
        "-o", "--output", type=int, envvar="CLICK_GUARD_OUT", show_envvar=show_envvar
    )
    def cli(output):
        pass

    result = runner.invoke(cli, ["--output", "x"], env={"CLICK_GUARD_OUT": None})
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"
        f"Error: Invalid value for {hint}: 'x' is not a valid integer.\n"
    )


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], "transform=upper\n"),
        (["--upper"], "transform=upper\n"),
        (["--lower"], "transform=lower\n"),
    ],
)
def test_guard_feature_switch_arbitration(runner, args, expected):
    @click.command("cli")
    @click.option("--upper", "transform", flag_value="upper", default=True)
    @click.option("--lower", "transform", flag_value="lower")
    def cli(transform):
        click.echo(f"transform={transform}")

    result = runner.invoke(cli, args)
    assert result.exit_code == 0
    assert result.output == expected


def test_guard_parameter_deprecation_message(runner):
    @click.command("cli")
    @click.option("--x", deprecated=True, envvar="CLICK_GUARD_X")
    def cli(x):
        click.echo(f"x={x}")

    result = runner.invoke(cli, ["--x", "1"], env={"CLICK_GUARD_X": None})
    assert result.exit_code == 0
    assert result.output == "DeprecationWarning: The option 'x' is deprecated.\nx=1\n"

    result = runner.invoke(cli, [], env={"CLICK_GUARD_X": "2"})
    assert result.output == "DeprecationWarning: The option 'x' is deprecated.\nx=2\n"

    result = runner.invoke(
        cli, [], default_map={"x": "5"}, env={"CLICK_GUARD_X": None}
    )
    assert result.output == "x=5\n"

    result = runner.invoke(cli, [], env={"CLICK_GUARD_X": None})
    assert result.output == "x=None\n"


def test_guard_help_option_names_order_and_dropping():
    cmd = click.Command("cli", params=[click.Option(["-h", "--host"])])
    ctx = click.Context(cmd, help_option_names=["-?", "-h", "--help"])
    assert cmd.get_help_option_names(ctx) == ["-?", "--help"]

    plain = click.Command("cli")
    ctx = click.Context(plain, help_option_names=["--help", "-h", "--help"])
    assert plain.get_help_option_names(ctx) == ["--help", "-h"]

    claimed = click.Command("cli", params=[click.Option(["--help"], is_flag=True)])
    ctx = click.Context(claimed)
    assert claimed.get_help_option_names(ctx) == []
    assert claimed.get_help_option(ctx) is None


def test_guard_no_such_option_suggests_secondary_opts(runner):
    @click.command("cli")
    @click.option("--color/--no-color", default=True)
    def cli(color):
        pass

    result = runner.invoke(cli, ["--no-colr"])
    assert result.exit_code == 2
    assert "No such option '--no-colr'." in result.output
    assert "'--no-color'" in result.output


def test_guard_parser_error_messages(runner):
    @click.command("cli")
    @click.option("-o", "--output")
    @click.option("--verbose", is_flag=True)
    def cli(output, verbose):
        pass

    result = runner.invoke(cli, ["--output"])
    assert result.exit_code == 2
    assert "Error: Option '--output' requires an argument.\n" in result.output

    result = runner.invoke(cli, ["-o"])
    assert result.exit_code == 2
    assert "Error: Option '-o' requires an argument.\n" in result.output

    result = runner.invoke(cli, ["--verbose=1"])
    assert result.exit_code == 2
    assert "Error: Option '--verbose' does not take a value.\n" in result.output


def test_guard_ignore_unknown_short_cluster(runner):
    @click.command(
        "cli",
        context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
    )
    @click.option("-v", "--verbose", is_flag=True)
    @click.pass_context
    def cli(ctx, verbose):
        click.echo(f"verbose={verbose} args={ctx.args}")

    result = runner.invoke(cli, ["-Xv"])
    assert result.exit_code == 0
    assert result.output == "verbose=True args=['-X']\n"


def test_guard_count_default_and_help_range(runner):
    @click.command("cli")
    @click.option("-v", "--verbose", count=True, help="Verbosity.")
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert result.output == "verbose=0\n"

    result = runner.invoke(cli, ["-vvv"])
    assert result.output == "verbose=3\n"

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "-v, --verbose" in result.output
    assert "x>=0" not in result.output


def test_guard_missing_parameter_message(runner):
    @click.command("cli")
    @click.option("-o", "--output", required=True)
    def cli(output):
        pass

    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"
        "Error: Missing option '-o' / '--output'.\n"
    )
