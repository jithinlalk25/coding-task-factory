import pytest

import click
from click.shell_completion import ShellComplete

CHOICES = ["always", "auto", "never"]


def _completions(cli, args, incomplete):
    comp = ShellComplete(cli, {}, cli.name or "cli", "_CLI_COMPLETE")
    return [item.value for item in comp.get_completions(list(args), incomplete)]


def _context(*params):
    return click.Context(click.Command("cmd", params=list(params)))


def _attached_message(name, metavar):
    return (
        f"Option {name!r} requires its value attached with '=',"
        f" for example '{name}={metavar}'."
    )


def _value_cmd(*decls, **kwargs):
    @click.command()
    @click.option(*decls, "value", **kwargs)
    @click.argument("rest", nargs=-1)
    @click.pass_context
    def cmd(ctx, value, rest):
        source = ctx.get_parameter_source("value")
        name = source.name if source is not None else None
        click.echo(f"value={value!r} rest={list(rest)!r} source={name}")

    return cmd


def _cluster_cmd(**kwargs):
    @click.command()
    @click.option("-v", "verbose", is_flag=True)
    @click.option("-c", "--color", require_equals=True, **kwargs)
    @click.argument("rest", nargs=-1)
    def cmd(verbose, color, rest):
        click.echo(f"verbose={verbose} color={color!r} rest={list(rest)!r}")

    return cmd


def _example_cmd():
    @click.command()
    @click.option(
        "-c",
        "--color",
        require_equals=True,
        flag_value="always",
        default="auto",
        type=click.Choice(CHOICES),
        metavar="WHEN",
        help="When to color.",
    )
    @click.argument("path", required=False)
    def cmd(color, path):
        click.echo(f"color={color} path={path}")

    return cmd


def _level_cmd():
    @click.command()
    @click.option("--level", require_equals=True, metavar="N")
    def lvl(level):
        click.echo(level)

    return lvl


def _group_cli():
    @click.group()
    @click.option("--color", require_equals=True, flag_value="always")
    def cli(color):
        click.echo(f"group color={color}")

    @cli.command()
    def sub():
        click.echo("sub")

    @cli.command()
    def other():
        click.echo("other")

    return cli


def _completion_cmd(**color_kwargs):
    def _path_complete(ctx, param, incomplete):
        return ["pfile1", "pfile2"]

    @click.command()
    @click.option("-c", "--color", require_equals=True, **color_kwargs)
    @click.option("--level", require_equals=True)
    @click.argument("path", required=False, shell_complete=_path_complete)
    def cmd(color, level, path):
        pass

    return cmd


def _env_cmd(**kwargs):
    @click.command()
    @click.option("--color", require_equals=True, flag_value="always", **kwargs)
    @click.pass_context
    def cmd(ctx, color):
        source = ctx.get_parameter_source("color")
        click.echo(f"color={color!r} source={source.name}")

    return cmd


# Public interface: require_equals attribute and decorator forwarding
def test_require_equals_attribute_default_and_forwarding():
    assert click.Option(["--x"]).require_equals is False
    assert click.Option(["--x"], require_equals=True).require_equals is True
    assert click.Option(["--x"], require_equals=False).require_equals is False

    @click.command()
    @click.option("--x", require_equals=True)
    def cmd(x):
        pass

    assert cmd.params[0].require_equals is True


# Public interface: AttachedValueRequired
def test_attached_value_required_exception_api():
    from click.exceptions import AttachedValueRequired

    assert click.AttachedValueRequired is AttachedValueRequired
    assert issubclass(AttachedValueRequired, click.BadOptionUsage)

    exc = AttachedValueRequired("--x", "custom text")
    assert exc.exit_code == 2
    assert exc.option_name == "--x"
    assert exc.message == "custom text"
    assert exc.ctx is None
    assert exc.param is None
    assert exc.format_message() == "custom text"

    opt = click.Option(["--x"])
    ctx = _context(opt)
    exc = AttachedValueRequired("--x", "other text", ctx=ctx, param=opt)
    assert exc.ctx is ctx
    assert exc.param is opt
    assert exc.format_message() == "other text"


# Behaviour 1, Behaviour 8
@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({}, "--opt=TEXT"),
        ({"flag_value": "x"}, "--opt[=TEXT]"),
        ({"prompt": True, "prompt_required": False}, "--opt[=TEXT]"),
        ({"prompt": True}, "--opt=TEXT"),
        ({"is_flag": False}, "--opt=TEXT"),
        ({"is_flag": False, "flag_value": "x"}, "--opt[=TEXT]"),
        ({"default": "d"}, "--opt=TEXT"),
    ],
)
def test_value_may_be_omitted_rendering(kwargs, expected):
    opt = click.Option(["--opt"], require_equals=True, **kwargs)
    assert opt.get_help_spec(_context(opt)) == expected


# Behaviour 1, Behaviour 6
@pytest.mark.parametrize(
    "kwargs", [{}, {"prompt": True}, {"is_flag": False}, {"default": "d"}]
)
def test_value_may_not_be_omitted_bare_raises(kwargs):
    opt = click.Option(["--opt"], require_equals=True, **kwargs)
    cmd = click.Command("cmd", params=[opt])

    with pytest.raises(click.AttachedValueRequired) as exc_info:
        cmd.make_context("cmd", ["--opt"])

    assert exc_info.value.message == _attached_message("--opt", "TEXT")


# Behaviour 1, Behaviour 5: explicit is_flag=False with flag_value may be omitted
def test_is_flag_false_with_flag_value_bare_gives_flag_value(runner):
    cmd = _value_cmd("--opt", require_equals=True, is_flag=False, flag_value="x")
    result = runner.invoke(cmd, ["--opt", "file"])
    assert result.exit_code == 0, result.output
    assert result.output == "value='x' rest=['file'] source=COMMANDLINE\n"


# Behaviour 2
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--color=auto"], "value='auto' rest=[] source=COMMANDLINE"),
        (["--color="], "value='' rest=[] source=COMMANDLINE"),
        (["--color=a=b"], "value='a=b' rest=[] source=COMMANDLINE"),
        (["--color=auto", "file"], "value='auto' rest=['file'] source=COMMANDLINE"),
    ],
)
def test_long_spelling_attached_values(runner, args, expected):
    cmd = _value_cmd("--color", require_equals=True)
    result = runner.invoke(cmd, args)
    assert result.exit_code == 0, result.output
    assert result.output == f"{expected}\n"


# Behaviour 2: spellings that are not prefix + one character count as long
@pytest.mark.parametrize("decl", ["-col", "--c"])
def test_other_spellings_are_long(runner, decl):
    cmd = _value_cmd(decl, require_equals=True)

    result = runner.invoke(cmd, [f"{decl}=x"])
    assert result.exit_code == 0, result.output
    assert result.output == "value='x' rest=[] source=COMMANDLINE\n"

    result = runner.invoke(cmd, [f"{decl}=a=b"])
    assert result.exit_code == 0, result.output
    assert result.output == "value='a=b' rest=[] source=COMMANDLINE\n"

    with pytest.raises(click.AttachedValueRequired) as exc_info:
        cmd.make_context("cmd", [decl, "y"])

    assert exc_info.value.option_name == decl
    assert exc_info.value.message == _attached_message(decl, "TEXT")


# Behaviour 3
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["-cauto"], "value='auto' rest=[] source=COMMANDLINE"),
        (["-c=auto"], "value='auto' rest=[] source=COMMANDLINE"),
        (["-c="], "value='' rest=[] source=COMMANDLINE"),
        (["-c==x"], "value='=x' rest=[] source=COMMANDLINE"),
        (["-c=auto", "file"], "value='auto' rest=['file'] source=COMMANDLINE"),
    ],
)
def test_short_spelling_attached_values(runner, args, expected):
    cmd = _value_cmd("-c", "--color", require_equals=True)
    result = runner.invoke(cmd, args)
    assert result.exit_code == 0, result.output
    assert result.output == f"{expected}\n"


# Behaviour 3: clusters
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["-vcauto"], "verbose=True color='auto' rest=[]"),
        (["-vc=auto"], "verbose=True color='auto' rest=[]"),
        (["-vcauto", "file"], "verbose=True color='auto' rest=['file']"),
    ],
)
def test_short_cluster_attached_value(runner, args, expected):
    result = runner.invoke(_cluster_cmd(), args)
    assert result.exit_code == 0, result.output
    assert result.output == f"{expected}\n"


# Behaviour 4, Behaviour 5, Interaction 2
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--color", "file.txt"], "value='always' rest=['file.txt'] source=COMMANDLINE"),
        (["-c", "file.txt"], "value='always' rest=['file.txt'] source=COMMANDLINE"),
        (["--color"], "value='always' rest=[] source=COMMANDLINE"),
        (["-c"], "value='always' rest=[] source=COMMANDLINE"),
    ],
)
def test_bare_spelling_never_consumes_next_token(runner, args, expected):
    cmd = _value_cmd("-c", "--color", require_equals=True, flag_value="always")
    result = runner.invoke(cmd, args)
    assert result.exit_code == 0, result.output
    assert result.output == f"{expected}\n"


# Behaviour 4: bare at the end of a cluster, and followed by another option
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["-vc", "file.txt"], "verbose=True color='always' rest=['file.txt']"),
        (["-vc"], "verbose=True color='always' rest=[]"),
        (["-c", "-v"], "verbose=True color='always' rest=[]"),
        (["--color", "-v", "x"], "verbose=True color='always' rest=['x']"),
    ],
)
def test_bare_spelling_in_cluster_and_before_option(runner, args, expected):
    result = runner.invoke(_cluster_cmd(flag_value="always"), args)
    assert result.exit_code == 0, result.output
    assert result.output == f"{expected}\n"


# Behaviour 5: the flag_value goes through the parameter type
def test_bare_flag_value_is_type_converted(runner):
    cmd = _value_cmd("--n", require_equals=True, flag_value="3", type=click.INT)
    result = runner.invoke(cmd, ["--n"])
    assert result.exit_code == 0, result.output
    assert result.output == "value=3 rest=[] source=COMMANDLINE\n"


# Behaviour 6
@pytest.mark.parametrize(
    ("args", "name"),
    [
        (["--color"], "--color"),
        (["--color", "x"], "--color"),
        (["-c"], "-c"),
        (["-c", "x"], "-c"),
        (["-vc"], "-c"),
        (["-vc", "x"], "-c"),
    ],
)
def test_bare_spelling_without_omittable_value_raises(args, name):
    cmd = _cluster_cmd()

    with pytest.raises(click.AttachedValueRequired) as exc_info:
        cmd.make_context("cmd", args)

    exc = exc_info.value
    assert exc.option_name == name
    assert exc.message == _attached_message(name, "TEXT")
    assert exc.format_message() == exc.message
    assert exc.param is cmd.params[1]
    assert exc.ctx is not None
    assert exc.ctx.command is cmd


# Behaviour 6: exception details in non-standalone mode
def test_attached_value_required_non_standalone():
    cmd = _level_cmd()

    with pytest.raises(click.AttachedValueRequired) as exc_info:
        cmd.main(["--level", "3"], prog_name="lvl", standalone_mode=False)

    exc = exc_info.value
    assert isinstance(exc, click.BadOptionUsage)
    assert exc.exit_code == 2
    assert exc.option_name == "--level"
    assert exc.param is cmd.params[0]
    assert exc.ctx.command is cmd
    assert exc.message == (
        "Option '--level' requires its value attached with '=',"
        " for example '--level=N'."
    )


# Behaviour 6: name after token_normalize_func
def test_attached_value_required_uses_normalized_name():
    @click.command(context_settings={"token_normalize_func": lambda s: s.lower()})
    @click.option("--level", require_equals=True, metavar="N")
    def cmd(level):
        pass

    with pytest.raises(click.AttachedValueRequired) as exc_info:
        cmd.make_context("cmd", ["--LEVEL", "3"])

    assert exc_info.value.option_name == "--level"
    assert exc_info.value.message == _attached_message("--level", "N")


# Behaviour 6: metavar comes from make_metavar
def test_attached_value_required_metavar_from_make_metavar():
    opt = click.Option(["--mode"], require_equals=True, type=click.Choice(["a", "b"]))
    cmd = click.Command("cmd", params=[opt])
    expected_metavar = opt.make_metavar(click.Context(cmd))

    with pytest.raises(click.AttachedValueRequired) as exc_info:
        cmd.make_context("cmd", ["--mode"])

    assert exc_info.value.message == _attached_message("--mode", expected_metavar)


# Behaviour 6, Examples (second example)
@pytest.mark.parametrize("args", [["--level", "3"], ["--level"]])
def test_attached_value_required_standalone_output(runner, args):
    result = runner.invoke(_level_cmd(), args)
    assert result.exit_code == 2
    assert result.output == (
        "Usage: lvl [OPTIONS]\n"
        "Try 'lvl --help' for help.\n"
        "\n"
        "Error: Option '--level' requires its value attached with '=',"
        " for example '--level=N'.\n"
    )


# Behaviour 7
@pytest.mark.parametrize(
    ("decls", "kwargs", "message"),
    [
        (["--x"], {"is_flag": True}, "'require_equals' is not valid with 'is_flag'."),
        (["--x"], {"count": True}, "'require_equals' is not valid with 'count'."),
        (
            ["--x/--no-x"],
            {},
            "'require_equals' is not valid with secondary option names.",
        ),
        (["--x"], {"nargs": 2}, "'require_equals' is not valid with 'nargs' other than 1."),
        (
            ["--x"],
            {"type": (str, int)},
            "'require_equals' is not valid with 'nargs' other than 1.",
        ),
        (
            ["--x"],
            {"nargs": -1},
            "'require_equals' is not valid with 'nargs' other than 1.",
        ),
        (
            ["--x/--no-x"],
            {"is_flag": True, "count": True, "nargs": 2},
            "'require_equals' is not valid with 'is_flag'.",
        ),
        (
            ["--x/--no-x"],
            {"count": True, "nargs": 2},
            "'require_equals' is not valid with 'count'.",
        ),
        (
            ["--x/--no-x"],
            {"nargs": 2},
            "'require_equals' is not valid with secondary option names.",
        ),
        (
            ["--x"],
            {"count": True, "multiple": True},
            "'require_equals' is not valid with 'count'.",
        ),
        (
            ["--x"],
            {"is_flag": True, "prompt": True, "deprecated": True},
            "'require_equals' is not valid with 'is_flag'.",
        ),
    ],
)
def test_construction_validation(decls, kwargs, message):
    with pytest.raises(TypeError) as exc_info:
        click.Option(decls, require_equals=True, **kwargs)

    assert str(exc_info.value) == message


# Behaviour 7: allowed combinations construct fine
def test_construction_allowed_combinations():
    opt = click.Option(["--x"], require_equals=True, is_flag=False, multiple=True)
    assert opt.require_equals is True
    assert opt.is_flag is False


# Behaviour 8
def test_help_spec_with_equals():
    opt = click.Option(["-c", "--color"], require_equals=True, metavar="WHEN")
    assert opt.get_help_spec(_context(opt)) == "-c, --color=WHEN"

    opt = click.Option(
        ["-c", "--color"], require_equals=True, metavar="WHEN", flag_value="always"
    )
    assert opt.get_help_spec(_context(opt)) == "-c, --color[=WHEN]"

    opt = click.Option(["--color"], require_equals=True, type=click.Choice(CHOICES))
    assert opt.get_help_spec(_context(opt)) == "--color=[always|auto|never]"


# Behaviour 8: help extras unchanged
def test_help_extras_unchanged():
    kwargs = dict(
        default=3,
        show_default=True,
        type=click.IntRange(0, 5),
        required=True,
        envvar="LVL",
        show_envvar=True,
        metavar="N",
        help="Level.",
    )
    plain = click.Option(["--level"], **kwargs)
    attached = click.Option(["--level"], require_equals=True, **kwargs)

    plain_record = plain.get_help_record(_context(plain))
    attached_record = attached.get_help_record(_context(attached))

    assert attached_record[0] == "--level=N"
    assert attached_record[1] == plain_record[1]


# Behaviour 9
@pytest.mark.parametrize("args", [["--color"], ["-c"], ["--level"]])
def test_completion_after_detached_option_uses_argument(args):
    cmd = _completion_cmd(flag_value="always", type=click.Choice(CHOICES))
    assert _completions(cmd, args, "") == ["pfile1", "pfile2"]


# Behaviour 9: group resolves subcommands and option names
def test_completion_after_detached_option_in_group():
    cli = _group_cli()
    assert _completions(cli, ["--color"], "") == ["other", "sub"]

    values = _completions(cli, ["--color"], "--")
    assert "--help" in values
    assert "always" not in values


# Behaviour 9: attached incomplete values complete the option's type
@pytest.mark.parametrize(
    ("incomplete", "expected"),
    [
        ("--color=a", ["always", "auto"]),
        ("-c=n", ["never"]),
        ("--color=", CHOICES),
    ],
)
def test_completion_attached_value_type(incomplete, expected):
    cmd = _completion_cmd(flag_value="always", type=click.Choice(CHOICES))
    assert _completions(cmd, [], incomplete) == expected


# Behaviour 9: attached incomplete values use a custom shell_complete
@pytest.mark.parametrize("incomplete", ["--color=", "-c="])
def test_completion_attached_value_custom(incomplete):
    def _complete(ctx, param, value):
        return ["x1", "x2"]

    cmd = _completion_cmd(flag_value="always", shell_complete=_complete)
    assert _completions(cmd, [], incomplete) == ["x1", "x2"]


# Behaviour 9, Compatibility 8: resilient parsing does not raise
@pytest.mark.parametrize("args", [["--level"], ["--level", "3"], ["-c"]])
def test_resilient_parsing_does_not_raise(args):
    cmd = _completion_cmd()
    ctx = cmd.make_context("cmd", args, resilient_parsing=True)
    assert ctx.command is cmd


# Interaction 1
def test_flag_value_inference():
    opt = click.Option(["--x"], require_equals=True, flag_value=5)
    assert opt.is_flag is False
    assert isinstance(opt.type, click.types.StringParamType)

    opt = click.Option(["--x"], require_equals=True, is_flag=False, flag_value="a")
    assert opt.is_flag is False

    opt = click.Option(["--x"], require_equals=True, flag_value="a", default=3)
    assert isinstance(opt.type, click.types.IntParamType)

    opt = click.Option(["--x"], require_equals=True, flag_value="a", type=click.FLOAT)
    assert opt.type is click.FLOAT

    assert click.Option(["--x"], require_equals=False, flag_value="v").is_flag is True


# Interaction 1: bare gives flag_value (through STRING), attached gives value
def test_flag_value_bare_and_attached(runner):
    cmd = _value_cmd("--x", require_equals=True, flag_value=5)
    result = runner.invoke(cmd, ["--x"])
    assert result.exit_code == 0, result.output
    assert result.output == "value='5' rest=[] source=COMMANDLINE\n"

    result = runner.invoke(cmd, ["--x=x"])
    assert result.exit_code == 0, result.output
    assert result.output == "value='x' rest=[] source=COMMANDLINE\n"


# Interaction 2, Examples (third example)
def test_group_option_does_not_eat_subcommand(runner):
    result = runner.invoke(_group_cli(), ["--color", "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "group color=always\nsub\n"


# Interaction 3, Behaviour 5
def test_prompt_bare_prompts_without_consuming(runner):
    @click.command()
    @click.option("--name", prompt=True, prompt_required=False, require_equals=True)
    @click.argument("rest", nargs=-1)
    @click.pass_context
    def cmd(ctx, name, rest):
        source = ctx.get_parameter_source("name")
        label = source.name if source is not None else None
        click.echo(f"name={name!r} rest={list(rest)!r} source={label}")

    result = runner.invoke(cmd, ["--name", "foo"], input="bob\n")
    assert result.exit_code == 0, result.output
    assert "Name: " in result.output
    assert "name='bob' rest=['foo'] source=PROMPT" in result.output

    result = runner.invoke(cmd, ["--name=x", "foo"])
    assert result.exit_code == 0, result.output
    assert result.output == "name='x' rest=['foo'] source=COMMANDLINE\n"

    result = runner.invoke(cmd, [])
    assert result.exit_code == 0, result.output
    assert "Name:" not in result.output
    assert "name=None rest=[]" in result.output


# Interaction 4: envvar used as-is
@pytest.mark.parametrize("raw", ["1", "true", "never"])
def test_envvar_value_used_as_is(runner, monkeypatch, raw):
    monkeypatch.delenv("APP_COLOR", raising=False)
    cmd = _env_cmd(envvar="APP_COLOR")
    result = runner.invoke(cmd, [], env={"APP_COLOR": raw})
    assert result.exit_code == 0, result.output
    assert result.output == f"color={raw!r} source=ENVIRONMENT\n"


# Interaction 4: auto_envvar_prefix and default_map
def test_auto_envvar_and_default_map_used_as_is(runner, monkeypatch):
    monkeypatch.delenv("APP_COLOR", raising=False)
    cmd = _env_cmd()

    result = runner.invoke(cmd, [], env={"APP_COLOR": "yes"}, auto_envvar_prefix="APP")
    assert result.exit_code == 0, result.output
    assert result.output == "color='yes' source=ENVIRONMENT\n"

    result = runner.invoke(cmd, [], default_map={"color": "1"})
    assert result.exit_code == 0, result.output
    assert result.output == "color='1' source=DEFAULT_MAP\n"


# Interaction 4: command line reports COMMANDLINE
def test_commandline_source(runner, monkeypatch):
    monkeypatch.delenv("APP_COLOR", raising=False)
    cmd = _env_cmd(envvar="APP_COLOR")

    result = runner.invoke(cmd, ["--color"], env={"APP_COLOR": "never"})
    assert result.exit_code == 0, result.output
    assert result.output == "color='always' source=COMMANDLINE\n"

    result = runner.invoke(cmd, ["--color=x"], env={"APP_COLOR": "never"})
    assert result.exit_code == 0, result.output
    assert result.output == "color='x' source=COMMANDLINE\n"


# Interaction 5
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--color", "--color=x"], "value=('always', 'x') rest=[] source=COMMANDLINE"),
        (["-c", "-c=y", "f"], "value=('always', 'y') rest=['f'] source=COMMANDLINE"),
    ],
)
def test_multiple_occurrences(runner, args, expected):
    cmd = _value_cmd(
        "-c", "--color", require_equals=True, flag_value="always", multiple=True
    )
    result = runner.invoke(cmd, args)
    assert result.exit_code == 0, result.output
    assert result.output == f"{expected}\n"


# Interaction 6
@pytest.mark.parametrize("args", [["--color=purple"], ["-c=purple"]])
def test_attached_value_is_validated(runner, args):
    result = runner.invoke(_example_cmd(), args)
    assert result.exit_code == 2
    assert "Error: Invalid value for '-c' / '--color': " in result.output


# Interaction 6: empty attached value never falls back to flag_value
def test_empty_attached_value(runner):
    cmd = _value_cmd("--color", require_equals=True, flag_value="always")
    result = runner.invoke(cmd, ["--color="])
    assert result.exit_code == 0, result.output
    assert result.output == "value='' rest=[] source=COMMANDLINE\n"


# Interaction 7
def test_defaults_when_absent(runner):
    cmd = _value_cmd("--color", require_equals=True, flag_value="always", default="auto")
    result = runner.invoke(cmd, [])
    assert result.exit_code == 0, result.output
    assert result.output == "value='auto' rest=[] source=DEFAULT\n"

    cmd = _value_cmd("--color", require_equals=True, flag_value="always")
    result = runner.invoke(cmd, [])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("value=None rest=[]")


# Interaction 8
def test_to_info_dict():
    opt = click.Option(["--color"], require_equals=True, flag_value="always")
    info = opt.to_info_dict()
    assert set(info) == set(click.Option(["--name"]).to_info_dict())
    assert info["is_flag"] is False
    assert info["flag_value"] == "always"


# Examples (first example), Interaction 2, Behaviour 8
def test_example_command(runner):
    cmd = _example_cmd()

    result = runner.invoke(cmd, ["--color", "file.txt"])
    assert result.exit_code == 0, result.output
    assert result.output == "color=always path=file.txt\n"

    result = runner.invoke(cmd, ["--color=never", "file.txt"])
    assert result.exit_code == 0, result.output
    assert result.output == "color=never path=file.txt\n"

    result = runner.invoke(cmd, ["-c=never"])
    assert result.exit_code == 0, result.output
    assert result.output == "color=never path=None\n"

    result = runner.invoke(cmd, ["--help"])
    assert result.exit_code == 0, result.output
    assert "Usage: cmd [OPTIONS] [PATH]\n" in result.output
    assert "  -c, --color[=WHEN]  When to color.\n" in result.output
    assert "  --help              Show this message and exit.\n" in result.output


# Existing behaviour guards


def test_guard_short_option_equals_keeps_equals(runner):
    @click.command()
    @click.option("-c")
    def cmd(c):
        click.echo(repr(c))

    result = runner.invoke(cmd, ["-c=auto"])
    assert result.exit_code == 0, result.output
    assert result.output == "'=auto'\n"


@pytest.mark.parametrize(
    ("nargs", "args", "message"),
    [
        (1, ["--name"], "Option '--name' requires an argument."),
        (2, ["--name", "a"], "Option '--name' requires 2 arguments."),
    ],
)
def test_guard_missing_argument_message(runner, nargs, args, message):
    @click.command()
    @click.option("--name", nargs=nargs)
    def cmd(name):
        pass

    result = runner.invoke(cmd, args)
    assert result.exit_code == 2
    assert f"Error: {message}\n" in result.output
    assert "attached" not in result.output


def test_guard_flag_value_without_is_flag_is_flag():
    opt = click.Option(["--x"], flag_value="v")
    assert opt.is_flag is True
    assert opt.to_info_dict() == {
        "name": "x",
        "param_type_name": "option",
        "opts": ["--x"],
        "secondary_opts": [],
        "type": {"param_type": "String", "name": "text"},
        "required": False,
        "nargs": 1,
        "multiple": False,
        "default": None,
        "envvar": None,
        "help": None,
        "prompt": None,
        "is_flag": True,
        "flag_value": "v",
        "count": False,
        "hidden": False,
    }


def test_guard_plain_option_info_dict():
    opt = click.Option(["--name"], default="x", help="Name.")
    assert opt.to_info_dict() == {
        "name": "name",
        "param_type_name": "option",
        "opts": ["--name"],
        "secondary_opts": [],
        "type": {"param_type": "String", "name": "text"},
        "required": False,
        "nargs": 1,
        "multiple": False,
        "default": "x",
        "envvar": None,
        "help": "Name.",
        "prompt": None,
        "is_flag": False,
        "flag_value": None,
        "count": False,
        "hidden": False,
    }


def test_guard_is_flag_false_flag_value_consumes_next_token(runner):
    @click.command()
    @click.option("--x", is_flag=False, flag_value="fv")
    def cmd(x):
        click.echo(repr(x))

    result = runner.invoke(cmd, ["--x", "val"])
    assert result.exit_code == 0, result.output
    assert result.output == "'val'\n"

    result = runner.invoke(cmd, ["--x"])
    assert result.exit_code == 0, result.output
    assert result.output == "'fv'\n"


def test_guard_prompt_required_false_consumes_next_token(runner):
    @click.command()
    @click.option("--name", prompt=True, prompt_required=False)
    def cmd(name):
        click.echo(repr(name))

    result = runner.invoke(cmd, ["--name", "foo"])
    assert result.exit_code == 0, result.output
    assert result.output == "'foo'\n"


def test_guard_bool_flag_rejects_attached_value(runner):
    @click.command()
    @click.option("--flag", is_flag=True)
    def cmd(flag):
        pass

    result = runner.invoke(cmd, ["--flag=x"])
    assert result.exit_code == 2
    assert "Error: Option '--flag' does not take a value.\n" in result.output


def test_guard_help_spec_space_form(runner):
    opt = click.Option(["-c", "--color"], metavar="WHEN")
    assert opt.get_help_spec(_context(opt)) == "-c, --color WHEN"

    opt = click.Option(["--name"])
    assert opt.get_help_spec(_context(opt)) == "--name TEXT"

    @click.command()
    @click.option("--name", help="Name.")
    def cmd(name):
        pass

    result = runner.invoke(cmd, ["--help"])
    assert result.exit_code == 0, result.output
    assert "--name TEXT" in result.output
    assert "--name=TEXT" not in result.output


def test_guard_completion_of_separate_value_token():
    @click.command()
    @click.option("-n", "--name", type=click.Choice(["alpha", "beta"]))
    def cmd(name):
        pass

    assert _completions(cmd, ["--name"], "") == ["alpha", "beta"]
    assert _completions(cmd, ["-n"], "b") == ["beta"]
    assert _completions(cmd, [], "--name=a") == ["alpha"]


def test_guard_resilient_parsing_swallows_parse_errors():
    @click.command()
    @click.option("--name")
    def cmd(name):
        pass

    ctx = cmd.make_context("cmd", ["--name"], resilient_parsing=True)
    assert ctx.params["name"] is None

    ctx = cmd.make_context("cmd", ["--bogus"], resilient_parsing=True)
    assert ctx.command is cmd


def test_guard_short_cluster_ordinary_value(runner):
    @click.command()
    @click.option("-v", "verbose", is_flag=True)
    @click.option("-c")
    def cmd(verbose, c):
        click.echo(f"{verbose} {c!r}")

    result = runner.invoke(cmd, ["-vcauto"])
    assert result.exit_code == 0, result.output
    assert result.output == "True 'auto'\n"

    result = runner.invoke(cmd, ["-vc", "auto"])
    assert result.exit_code == 0, result.output
    assert result.output == "True 'auto'\n"


def test_guard_long_option_attached_and_separate(runner):
    @click.command()
    @click.option("--name")
    def cmd(name):
        click.echo(repr(name))

    result = runner.invoke(cmd, ["--name=a=b"])
    assert result.output == "'a=b'\n"

    result = runner.invoke(cmd, ["--name="])
    assert result.output == "''\n"

    result = runner.invoke(cmd, ["--name", "val"])
    assert result.output == "'val'\n"
