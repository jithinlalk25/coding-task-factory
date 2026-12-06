import click
import pytest
from click.exceptions import NoSuchCommand
from click.shell_completion import ShellComplete


def names(ctx, param, incomplete):
    return [n for n in ("alice", "bob") if n.startswith(incomplete)]


class Recorder(click.Command):
    def __init__(self, *args, **kwargs):
        self.received = dict(kwargs)
        super().__init__(*args, **kwargs)


def completions(cli, args, incomplete):
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return comp.get_completions(list(args), incomplete)


def make_example_cli():
    @click.group(default_command="run")
    @click.option("--verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"cli verbose={verbose}")

    @cli.command()
    @click.option("--fast", is_flag=True)
    @click.argument("name", required=False, shell_complete=names)
    def run(fast, name):
        """Run the thing."""
        click.echo(f"run fast={fast} name={name}")

    @cli.command()
    def status():
        """Show status."""
        click.echo("status")

    return cli


def make_tool():
    @click.group()
    def tool():
        pass

    @click.command("run")
    @click.option("--level", default="low")
    @click.pass_context
    def run_cmd(ctx, level):
        click.echo(f"{ctx.info_name} {ctx.command_path} {level}")

    tool.add_command(run_cmd, "go", default=True)
    return tool, run_cmd


def make_chain_cli(events):
    @click.group(chain=True, default_command="a")
    @click.pass_context
    def cli(ctx):
        events.append(("cli", ctx.invoked_subcommand))

    @cli.command()
    def a():
        events.append("a")
        return "A"

    @cli.command()
    def b():
        events.append("b")
        return "B"

    @cli.result_callback()
    def rc(values):
        events.append(("result", values))

    return cli


# Behaviour 1
def test_default_command_stored_unvalidated_and_assignable(runner):
    cli = click.Group("cli", default_command="run")
    assert cli.default_command == "run"
    assert "run" not in cli.commands

    @cli.command()
    def run():
        click.echo("ran")

    @cli.command()
    def status():
        click.echo("status")

    result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "ran\n"

    cli.default_command = "status"
    assert cli.default_command == "status"
    result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "status\n"


# Behaviour 1
def test_add_command_default_registration():
    g = click.Group("cli")
    assert g.default_command is None
    a = click.Command("a")
    b = click.Command("b")
    c = click.Command("c")

    g.add_command(a, default=True)
    assert g.default_command == "a"
    assert g.commands["a"] is a

    g.add_command(b, "bee", default=True)
    assert g.default_command == "bee"
    assert g.commands["bee"] is b

    g.add_command(c)
    assert g.default_command == "bee"
    g.add_command(c, "cee", default=False)
    assert g.default_command == "bee"
    assert set(g.commands) == {"a", "bee", "c", "cee"}


# Behaviour 1, Compatibility 6
def test_group_command_and_group_default_true(runner):
    cli = click.Group("cli")

    @cli.command("go", cls=Recorder, short_help="Go.", default=True)
    def go_cmd():
        click.echo("go ran")

    assert cli.default_command == "go"
    assert "default" not in go_cmd.received
    assert go_cmd.short_help == "Go."
    assert cli.commands["go"] is go_cmd

    @cli.command(default=False)
    def other():
        pass

    assert cli.default_command == "go"

    @cli.group(default=True)
    def sub():
        click.echo("sub ran")

    assert isinstance(sub, click.Group)
    assert cli.default_command == "sub"

    @sub.command(default=True)
    def leaf():
        click.echo("leaf ran")

    assert sub.default_command == "leaf"
    result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "sub ran\nleaf ran\n"


# Behaviour 2, Behaviour 5, Examples
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], "cli verbose=False\nrun fast=False name=None\n"),
        (
            ["--verbose", "--fast", "alice"],
            "cli verbose=True\nrun fast=True name=alice\n",
        ),
        (["status"], "cli verbose=False\nstatus\n"),
        (["alice"], "cli verbose=False\nrun fast=False name=alice\n"),
        (["run", "bob"], "cli verbose=False\nrun fast=False name=bob\n"),
    ],
)
def test_example_dispatch(runner, args, expected):
    result = runner.invoke(make_example_cli(), args)
    assert result.exit_code == 0, result.output
    assert result.output == expected


# Behaviour 2
@pytest.mark.parametrize("args", [[], ["alice"], ["--fast"], ["--fast", "bob"]])
def test_dispatch_identical_to_typing_registered_name(runner, args):
    cli = make_example_cli()
    implicit = runner.invoke(cli, list(args))
    explicit = runner.invoke(cli, ["run", *args])
    assert implicit.exit_code == 0, implicit.output
    assert explicit.exit_code == 0, explicit.output
    assert implicit.output == explicit.output


# Behaviour 2
def test_dispatch_callback_order_invoked_subcommand_and_result_callback(runner):
    events = []

    @click.group(default_command="run")
    @click.pass_context
    def cli(ctx):
        events.append(("cli", ctx.invoked_subcommand))

    @cli.command()
    @click.argument("name", required=False)
    def run(name):
        events.append(("run", name))
        return f"ran {name}"

    @cli.result_callback()
    def process(value):
        events.append(("result", value))
        return value

    result = runner.invoke(cli, ["alice"], standalone_mode=False)
    assert result.exception is None
    assert result.return_value == "ran alice"
    assert events == [
        ("cli", "run"),
        ("run", "alice"),
        ("result", "ran alice"),
    ]


# Behaviour 2, Interaction 1
def test_token_normalize_func_lookup_order(runner):
    cli = click.Group("cli", context_settings={"token_normalize_func": str.lower})

    @cli.command("ABC")
    def upper_abc():
        click.echo("upper")

    @cli.command("abc")
    def lower_abc():
        click.echo("lower")

    @click.command("run")
    @click.argument("name", required=False)
    @click.pass_context
    def run_cmd(ctx, name):
        click.echo(f"{ctx.info_name} {name}")

    cli.add_command(run_cmd, "go", default=True)

    assert runner.invoke(cli, ["ABC"]).output == "upper\n"
    assert runner.invoke(cli, ["Abc"]).output == "lower\n"
    assert runner.invoke(cli, ["GO", "x"]).output == "go x\n"
    result = runner.invoke(cli, ["Alice"])
    assert result.exit_code == 0, result.output
    assert result.output == "go Alice\n"


# Behaviour 3
@pytest.mark.parametrize("resilient", [False, True])
@pytest.mark.parametrize(
    "args", [["alice"], ["alice", "--fast"], ["--bogus", "x"], ["--fast"]]
)
def test_resolve_command_falls_back_to_default(resilient, args):
    cli = make_example_cli()
    ctx = click.Context(cli, info_name="cli", resilient_parsing=resilient)
    name, cmd, rest = cli.resolve_command(ctx, list(args))
    assert name == "run"
    assert cmd is cli.commands["run"]
    assert rest == args

    name, cmd, rest = cli.resolve_command(ctx, ["status", "x"])
    assert name == "status"
    assert cmd is cli.commands["status"]
    assert rest == ["x"]


# Behaviour 3 (unresolvable default and chain mode unchanged)
def test_resolve_command_unchanged_without_resolvable_default():
    missing = click.Group("cli", default_command="missing")
    missing.add_command(click.Command("status"))
    ctx = click.Context(missing, info_name="cli")
    with pytest.raises(NoSuchCommand):
        missing.resolve_command(ctx, ["alice"])

    rctx = click.Context(missing, info_name="cli", resilient_parsing=True)
    assert missing.resolve_command(rctx, ["alice", "x"]) == (None, None, ["x"])

    chain = click.Group("cli", chain=True, default_command="a")
    chain.add_command(click.Command("a"))
    cctx = click.Context(chain, info_name="cli")
    with pytest.raises(NoSuchCommand):
        chain.resolve_command(cctx, ["alice"])


# Behaviour 4
def test_no_args_is_help_values():
    assert click.Group("cli", default_command="run").no_args_is_help is False
    assert (
        click.Group("cli", default_command="run", no_args_is_help=None).no_args_is_help
        is False
    )
    assert (
        click.Group(
            "cli", default_command="run", invoke_without_command=True
        ).no_args_is_help
        is False
    )
    assert (
        click.Group("cli", default_command="run", no_args_is_help=True).no_args_is_help
        is True
    )
    assert click.Group("cli", no_args_is_help=False).no_args_is_help is False
    assert click.Group("cli").no_args_is_help is True


# Behaviour 4
def test_no_args_is_help_evaluated_when_read():
    g = click.Group("cli")
    assert g.no_args_is_help is True
    g.add_command(click.Command("run"), default=True)
    assert g.no_args_is_help is False
    g.default_command = None
    assert g.no_args_is_help is True
    g.default_command = "run"
    assert g.no_args_is_help is False
    g.no_args_is_help = True
    assert g.no_args_is_help is True

    h = click.Group("cli", invoke_without_command=True, default_command="run")
    assert h.no_args_is_help is False
    h.default_command = None
    assert h.no_args_is_help is False


# Behaviour 4
def test_explicit_no_args_is_help_true_shows_help(runner):
    @click.group(default_command="run", no_args_is_help=True)
    def cli():
        click.echo("cli ran")

    @cli.command()
    def run():
        click.echo("run ran")

    result = runner.invoke(cli, [])
    assert "Usage: cli [OPTIONS] COMMAND [ARGS]..." in result.output
    assert "Commands:" in result.output
    assert "cli ran" not in result.output
    assert "run ran" not in result.output


# Behaviour 5
@pytest.mark.parametrize("invoke_without_command", [False, True])
def test_empty_args_invoke_default(runner, invoke_without_command):
    events = []

    @click.group(default_command="run", invoke_without_command=invoke_without_command)
    @click.pass_context
    def cli(ctx):
        events.append(("cli", ctx.invoked_subcommand))

    @cli.command()
    def run():
        events.append(("run",))
        return 7

    @cli.result_callback()
    def rc(value):
        events.append(("result", value))

    result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert events == [("cli", "run"), ("run",), ("result", 7)]


# Behaviour 6, Examples
def test_unknown_option_raises_default_no_such_option(runner):
    cli = make_example_cli()
    result = runner.invoke(cli, ["--bogus"])
    assert result.exit_code == 2
    assert result.output == (
        "cli verbose=False\n"
        "Usage: cli run [OPTIONS] [NAME]\n"
        "Try 'cli run --help' for help.\n"
        "\n"
        "Error: No such option: --bogus\n"
    )

    raw = runner.invoke(cli, ["--bogus"], standalone_mode=False)
    assert isinstance(raw.exception, click.NoSuchOption)
    assert raw.exception.ctx.command is cli.commands["run"]
    assert raw.output == "cli verbose=False\n"


# Behaviour 6
def test_unknown_options_kept_in_order_group_options_consumed(runner):
    cli = make_example_cli()
    result = runner.invoke(cli, ["--fast", "--verbose", "alice"])
    assert result.exit_code == 0, result.output
    assert result.output == "cli verbose=True\nrun fast=True name=alice\n"

    @click.group(default_command="run")
    @click.option("--verbose", is_flag=True)
    def cli2(verbose):
        click.echo(f"verbose={verbose}")

    @cli2.command(context_settings={"ignore_unknown_options": True})
    @click.argument("rest", nargs=-1, type=click.UNPROCESSED)
    def run(rest):
        click.echo(f"rest={list(rest)}")

    result = runner.invoke(cli2, ["--x", "--verbose", "--y", "--z"])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=True\nrest=['--x', '--y', '--z']\n"


# Behaviour 7
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], [("cli", "*"), "a", ("result", ["A"])]),
        (["b"], [("cli", "*"), "b", ("result", ["B"])]),
        (["b", "a"], [("cli", "*"), "b", "a", ("result", ["B", "A"])]),
    ],
)
def test_chain_default_only_without_command_tokens(runner, args, expected):
    events = []
    cli = make_chain_cli(events)
    result = runner.invoke(cli, args)
    assert result.exit_code == 0, result.output
    assert events == expected


# Behaviour 7
@pytest.mark.parametrize(
    ("args", "exc_type"),
    [
        (["nope"], NoSuchCommand),
        (["b", "nope"], NoSuchCommand),
        (["--bogus"], click.NoSuchOption),
    ],
)
def test_chain_unknown_tokens_error_as_today(runner, args, exc_type):
    events = []
    cli = make_chain_cli(events)
    raw = runner.invoke(cli, args, standalone_mode=False)
    assert isinstance(raw.exception, exc_type)
    assert "a" not in events

    standalone = runner.invoke(make_chain_cli([]), args)
    assert standalone.exit_code == 2


# Behaviour 8, Behaviour 9, Examples
def test_help_example(runner):
    result = runner.invoke(make_example_cli(), ["--help"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith(
        "Usage: cli [OPTIONS] COMMAND [ARGS]...\n   or: cli [OPTIONS] [NAME]\n"
    )
    lines = result.output.splitlines()
    assert "  --verbose" in lines
    assert "  --help     Show this message and exit." in lines
    assert "  run     Run the thing. (default)" in lines
    assert "  status  Show status." in lines
    assert "cli verbose" not in result.output


# Behaviour 8
@pytest.mark.parametrize(
    ("help_text", "deprecated", "row"),
    [
        (None, False, "  run     (default)"),
        ("Run it.", False, "  run     Run it. (default)"),
        ("Run it.", True, "  run     Run it. (DEPRECATED) (default)"),
    ],
)
def test_help_row_text(runner, help_text, deprecated, row):
    cli = click.Group("cli")
    cli.add_command(
        click.Command("run", help=help_text, deprecated=deprecated), default=True
    )
    cli.add_command(click.Command("status", help="Show status."))
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert row in lines
    assert "  status  Show status." in lines


# Behaviour 9
def test_usage_lines(runner):
    cli = make_example_cli()
    with click.Context(cli, info_name="cli") as ctx:
        assert cli.get_usage(ctx) == (
            "Usage: cli [OPTIONS] COMMAND [ARGS]...\n   or: cli [OPTIONS] [NAME]"
        )

    own = runner.invoke(cli, ["run", "--help"])
    assert own.exit_code == 0, own.output
    assert "Usage: cli run [OPTIONS] [NAME]\n" in own.output
    assert "or:" not in own.output

    @click.group(default_command="run")
    @click.option("--count", type=int)
    def cli2(count):
        click.echo("cli2 ran")

    @cli2.command()
    @click.option("--fast", is_flag=True)
    @click.argument("name", required=False)
    def run(fast, name):
        click.echo("run ran")

    result = runner.invoke(cli2, ["--count", "x"])
    assert result.exit_code == 2
    assert (
        "Usage: cli2 [OPTIONS] COMMAND [ARGS]...\n   or: cli2 [OPTIONS] [NAME]\n"
        in result.output
    )


# Behaviour terms (unresolvable default), Behaviour 4, Behaviour 8, Behaviour 9
def test_unresolvable_default_behaves_like_no_default(runner):
    @click.group(default_command="missing")
    @click.option("--verbose", is_flag=True)
    def cli(verbose):
        click.echo("cli ran")

    @cli.command()
    def status():
        """Show status."""
        click.echo("status")

    assert cli.no_args_is_help is False
    empty = runner.invoke(cli, [])
    assert empty.exit_code == 2
    assert "Error: Missing command." in empty.output

    help_result = runner.invoke(cli, ["--help"])
    assert help_result.exit_code == 0
    assert "or:" not in help_result.output
    assert "(default)" not in help_result.output
    assert "  status  Show status." in help_result.output.splitlines()

    unknown = runner.invoke(cli, ["alice"], standalone_mode=False)
    assert isinstance(unknown.exception, NoSuchCommand)

    bogus = runner.invoke(cli, ["--bogus"], standalone_mode=False)
    assert isinstance(bogus.exception, click.NoSuchOption)
    assert bogus.output == ""

    items = completions(cli, [], "")
    assert [(i.value, i.help) for i in items] == [("status", "Show status.")]


# Behaviour 10
@pytest.mark.parametrize("width", [40, 78])
@pytest.mark.parametrize(
    "args",
    ["", "[OPTIONS] NAME", " ".join(f"[ARGUMENT{i}]" for i in range(25))],
)
@pytest.mark.parametrize(
    "prog", ["cli", "a-very-long-program-name another-sub-command third-sub-command"]
)
def test_write_usage_alternative_matches_write_usage(width, args, prog):
    alt = click.HelpFormatter(width=width)
    alt.write_usage_alternative(prog, args)
    ref = click.HelpFormatter(width=width)
    ref.write_usage(prog, args, prefix="   or: ")
    assert alt.getvalue() == ref.getvalue()


# Behaviour 10
def test_write_usage_alternative_example():
    f = click.HelpFormatter(width=78)
    f.write_usage_alternative("cli", "[OPTIONS] NAME")
    assert f.getvalue() == "   or: cli [OPTIONS] NAME\n"

    g = click.HelpFormatter(width=78)
    g.write_usage_alternative("cli")
    h = click.HelpFormatter(width=78)
    h.write_usage("cli", prefix="   or: ")
    assert g.getvalue() == h.getvalue()


# Behaviour 11, Examples
def test_completion_examples():
    cli = make_example_cli()
    assert [(i.value, i.help) for i in completions(cli, [], "")] == [
        ("run", "Run the thing. (default)"),
        ("status", "Show status."),
        ("alice", None),
        ("bob", None),
    ]
    assert [i.value for i in completions(cli, [], "--")] == [
        "--verbose",
        "--help",
        "--fast",
    ]
    assert [i.value for i in completions(cli, ["--fast"], "")] == ["alice", "bob"]
    assert [i.value for i in completions(cli, [], "a")] == ["alice"]


# Behaviour 11
def test_completion_dedup_and_positional_dispatch():
    def first_values(ctx, param, incomplete):
        return [v for v in ("status", "zed") if v.startswith(incomplete)]

    def second_values(ctx, param, incomplete):
        return [v for v in ("s1", "s2") if v.startswith(incomplete)]

    @click.group(default_command="run")
    def cli():
        pass

    @cli.command()
    @click.argument("first", shell_complete=first_values)
    @click.argument("second", shell_complete=second_values)
    def run(first, second):
        """Run."""

    @cli.command()
    def status():
        """Show status."""

    items = completions(cli, [], "")
    assert [(i.value, i.help) for i in items] == [
        ("run", "Run. (default)"),
        ("status", "Show status."),
        ("zed", None),
    ]
    assert [i.value for i in completions(cli, ["somevalue"], "")] == ["s1", "s2"]


# Interaction 2, Behaviour 11, Examples
def test_registered_name_differs_from_command_name(runner):
    tool, run_cmd = make_tool()
    assert tool.default_command == "go"
    assert run_cmd.name == "run"

    result = runner.invoke(tool, [], default_map={"go": {"level": "high"}})
    assert result.exit_code == 0, result.output
    assert result.output == "go tool go high\n"

    result = runner.invoke(
        tool, [], auto_envvar_prefix="TOOL", env={"TOOL_GO_LEVEL": "mid"}
    )
    assert result.exit_code == 0, result.output
    assert result.output == "go tool go mid\n"

    result = runner.invoke(tool, [])
    assert result.output == "go tool go low\n"

    bogus = runner.invoke(tool, ["--bogus"])
    assert bogus.exit_code == 2
    assert "Usage: tool go [OPTIONS]\nTry 'tool go --help' for help.\n" in bogus.output
    assert "Error: No such option: --bogus" in bogus.output

    items = completions(tool, [], "")
    assert [(i.value, i.help) for i in items] == [("go", "(default)")]


# Interaction 3, Behaviour 1
def test_nested_defaults(runner):
    @click.group()
    def outer():
        click.echo("outer")

    @outer.group(default=True)
    @click.pass_context
    def inner(ctx):
        click.echo(f"inner {ctx.invoked_subcommand}")

    @inner.command(default=True)
    @click.argument("x", required=False)
    def leaf(x):
        click.echo(f"leaf {x}")

    @inner.command()
    def other():
        click.echo("other")

    assert outer.default_command == "inner"
    assert inner.default_command == "leaf"

    result = runner.invoke(outer, [])
    assert result.exit_code == 0, result.output
    assert result.output == "outer\ninner leaf\nleaf None\n"
    assert "Usage" not in result.output

    result = runner.invoke(outer, ["val"])
    assert result.output == "outer\ninner leaf\nleaf val\n"

    result = runner.invoke(outer, ["other"])
    assert result.output == "outer\ninner other\nother\n"


# Interaction 4
def test_hidden_default(runner):
    @click.group(default_command="run")
    def cli():
        click.echo("cli")

    @cli.command(hidden=True)
    @click.argument("name", required=False, shell_complete=names)
    def run(name):
        click.echo(f"run {name}")

    @cli.command()
    def status():
        """Show status."""
        click.echo("status")

    help_result = runner.invoke(cli, ["--help"])
    assert help_result.exit_code == 0
    assert help_result.output.startswith("Usage: cli [OPTIONS] COMMAND [ARGS]...\n\n")
    assert "or:" not in help_result.output
    assert "(default)" not in help_result.output
    lines = help_result.output.splitlines()
    assert not any(line.lstrip().startswith("run") for line in lines)
    assert "  status  Show status." in lines

    with click.Context(cli, info_name="cli") as ctx:
        assert cli.get_usage(ctx) == "Usage: cli [OPTIONS] COMMAND [ARGS]..."

    assert runner.invoke(cli, []).output == "cli\nrun None\n"
    assert runner.invoke(cli, ["alice"]).output == "cli\nrun alice\n"

    items = completions(cli, [], "")
    assert [(i.value, i.help) for i in items] == [("status", "Show status.")]


# Interaction 5
def test_command_collection_default_from_source(runner):
    src = click.Group("src")

    @src.command()
    @click.argument("name", required=False)
    def run(name):
        click.echo(f"run {name}")

    cc = click.CommandCollection("cli", sources=[src], default_command="run")
    result = runner.invoke(cc, [])
    assert result.exit_code == 0, result.output
    assert result.output == "run None\n"
    assert runner.invoke(cc, ["alice"]).output == "run alice\n"

    help_result = runner.invoke(cc, ["--help"])
    lines = help_result.output.splitlines()
    assert "   or: cli [OPTIONS] [NAME]" in lines
    assert "  run  (default)" in lines


# Interaction 6
def test_to_info_dict_gains_no_key():
    def build(**kwargs):
        g = click.Group("cli", **kwargs)
        g.add_command(click.Command("run", help="Run."))
        g.add_command(click.Command("status", help="Show status."))
        return g

    plain = build()
    with click.Context(plain, info_name="cli") as ctx:
        expected = ctx.to_info_dict()
        expected_group = plain.to_info_dict(ctx)

    late = build()
    late.add_command(late.commands["run"], default=True)

    for g in (build(default_command="run"), build(default_command="missing"), late):
        with click.Context(g, info_name="cli") as ctx:
            assert ctx.to_info_dict() == expected
            assert g.to_info_dict(ctx) == expected_group


# Existing behaviour guards


def make_plain_cli():
    @click.group()
    @click.option("--verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"cli verbose={verbose}")

    @cli.command()
    @click.option("--fast", is_flag=True)
    @click.argument("name", required=False)
    def run(fast, name):
        """Run the thing."""
        click.echo(f"run fast={fast} name={name}")

    @cli.command()
    def status():
        """Show status."""
        click.echo("status")

    return cli


def make_plain_chain(events):
    @click.group(chain=True)
    @click.pass_context
    def cli(ctx):
        events.append(("cli", ctx.invoked_subcommand))

    @cli.command()
    def a():
        events.append("a")
        return "A"

    @cli.command()
    def b():
        events.append("b")
        return "B"

    @cli.result_callback()
    def rc(values):
        events.append(("result", values))

    return cli


def test_guard_missing_command_without_default(runner):
    @click.group(no_args_is_help=False)
    def cli():
        click.echo("cli ran")

    @cli.command()
    def run():
        click.echo("run ran")

    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert "Error: Missing command." in result.output
    assert "run ran" not in result.output
    assert "   or:" not in result.output


@pytest.mark.parametrize("args", [["--bogus", "status"], ["--", "--bogus"]])
def test_guard_unknown_option_before_command_raises(runner, args):
    cli = make_plain_cli()
    raw = runner.invoke(cli, list(args), standalone_mode=False)
    assert isinstance(raw.exception, click.NoSuchOption)
    assert "--bogus" in raw.exception.format_message()
    assert raw.output == ""

    standalone = runner.invoke(cli, list(args))
    assert standalone.exit_code == 2
    assert "No such option" in standalone.output
    assert "--bogus" in standalone.output


def test_guard_no_such_command_suggestion(runner):
    cli = make_plain_cli()
    result = runner.invoke(cli, ["statu"])
    assert result.exit_code == 2
    assert "No such command 'statu'." in result.output
    assert "status" in result.output.split("No such command 'statu'.", 1)[1]
    assert "cli verbose" not in result.output

    raw = runner.invoke(cli, ["statu"], standalone_mode=False)
    assert isinstance(raw.exception, NoSuchCommand)


def test_guard_help_page_single_usage_line(runner):
    cli = make_plain_cli()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert result.output.startswith(
        "Usage: cli [OPTIONS] COMMAND [ARGS]...\n\nOptions:\n"
    )
    assert "or:" not in result.output
    assert "(default)" not in result.output
    lines = result.output.splitlines()
    assert "  run     Run the thing." in lines
    assert "  status  Show status." in lines

    with click.Context(cli, info_name="cli") as ctx:
        assert cli.get_usage(ctx) == "Usage: cli [OPTIONS] COMMAND [ARGS]..."


def test_guard_group_command_forwards_kwargs(runner):
    cli = click.Group("cli")

    @cli.command("go", cls=Recorder, short_help="Go fast.", hidden=True, epilog="End.")
    def go_cmd():
        click.echo("go ran")

    assert go_cmd.received["short_help"] == "Go fast."
    assert go_cmd.received["hidden"] is True
    assert "default" not in go_cmd.received
    assert go_cmd.hidden is True
    assert go_cmd.epilog == "End."
    assert cli.commands["go"] is go_cmd

    @cli.group("sub", chain=True, invoke_without_command=True)
    def sub():
        pass

    assert isinstance(sub, click.Group)
    assert sub.chain is True
    assert sub.invoke_without_command is True
    assert cli.commands["sub"] is sub

    result = runner.invoke(cli, ["go"])
    assert result.exit_code == 0
    assert result.output == "go ran\n"


def test_guard_chain_resolves_each_command(runner):
    events = []
    cli = make_plain_chain(events)
    result = runner.invoke(cli, ["a", "b", "a"])
    assert result.exit_code == 0, result.output
    assert events == [("cli", "*"), "a", "b", "a", ("result", ["A", "B", "A"])]


@pytest.mark.parametrize("args", [["nope"], ["a", "nope"], ["a", "b", "--bogus"]])
def test_guard_chain_leftover_tokens_terminate(runner, args):
    events = []
    cli = make_plain_chain(events)
    result = runner.invoke(cli, list(args))
    assert result.exit_code == 2
    assert events == [("cli", "*")]


def test_guard_invoke_without_command_runs_callback_only(runner):
    @click.group(invoke_without_command=True)
    @click.pass_context
    def cli(ctx):
        click.echo(f"cli {ctx.invoked_subcommand}")

    @cli.command()
    def run():
        click.echo("run ran")

    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert result.output == "cli None\n"


def test_guard_to_info_dict_keys():
    cli = make_plain_cli()
    with click.Context(cli, info_name="cli") as ctx:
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
        "commands",
        "chain",
    }
    assert set(info["command"]["commands"]) == {"run", "status"}


def test_guard_completion_items():
    cli = make_plain_cli()
    items = completions(cli, [], "")
    assert [(i.value, i.help) for i in items] == [
        ("run", "Run the thing."),
        ("status", "Show status."),
    ]
    assert [i.value for i in completions(cli, [], "--")] == ["--verbose", "--help"]
    assert [i.value for i in completions(cli, [], "s")] == ["status"]


def test_guard_constructor_positions_and_no_args_is_help_defaults():
    assert click.Group("cli").no_args_is_help is True
    assert click.Group("cli", invoke_without_command=True).no_args_is_help is False
    assert click.Group("cli", no_args_is_help=False).no_args_is_help is False

    run = click.Command("run")
    g = click.Group("cli", [run], True, None, "SUB", False)
    assert g.commands == {"run": run}
    assert g.invoke_without_command is True
    assert g.no_args_is_help is False
    assert g.subcommand_metavar == "SUB"
    assert g.chain is False

    other = click.Command("x")
    g.add_command(other, "alias")
    assert g.commands["alias"] is other


# Mutation coverage

# Behaviour 11: the default's completion item help gets the " (default)" suffix (chain sibling items)
def test_chain_sibling_completion_marks_default():
    @click.group(chain=True, default_command="a")
    def cli():
        pass

    @cli.command()
    def a():
        """Do a."""

    @cli.command()
    def b():
        """Do b."""

    items = completions(cli, ["b"], "")
    by_value = {i.value: i.help for i in items}
    assert by_value["a"] == "Do a. (default)"
