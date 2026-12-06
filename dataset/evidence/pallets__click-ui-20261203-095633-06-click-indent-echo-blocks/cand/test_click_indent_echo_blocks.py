import io
import os
import shutil
import sys

import pytest

import click

AB_HELP = " ".join(["ab"] * 60)


class FlushCounter(io.StringIO):
    def __init__(self):
        super().__init__()
        self.flushes = 0

    def flush(self):
        self.flushes += 1
        super().flush()


def current_total():
    with click.indent(0) as total:
        return total


def prefixed(text, amount):
    pad = " " * amount
    return "\n".join(pad + line if line else line for line in text.split("\n"))


@pytest.fixture
def greet_group():
    @click.group()
    @click.pass_context
    def cli(ctx):
        ctx.with_resource(click.indent(2))

    @cli.command()
    @click.option("--name", help="Who to greet.")
    def sub(name):
        """Greet someone."""

    return cli


# Behaviour 1, Behaviour 3
def test_indent_yields_running_total():
    cm = click.indent(2)
    assert hasattr(cm, "__enter__") and hasattr(cm, "__exit__")
    assert current_total() == 0
    with cm as a:
        assert a == 2
        assert isinstance(a, int)
        with click.indent(3) as b:
            assert b == 5
            assert isinstance(b, int)
        assert current_total() == 2
    assert current_total() == 0


# Behaviour 1 (default amount), Public interface (click.utils.indent)
def test_indent_default_amount_and_utils_import():
    from click.utils import indent as utils_indent

    with click.indent() as a:
        assert a == 2
        with utils_indent(3) as b:
            assert b == 5
        with utils_indent() as c:
            assert c == 4
    assert current_total() == 0


# Behaviour 1 (amount=0 changes nothing)
def test_indent_zero_changes_nothing(runner):
    @click.command()
    def cli():
        with click.indent(0) as a:
            click.echo(a)
            click.echo("x\ny")
        with click.indent(2):
            with click.indent(0) as b:
                click.echo(b)

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == "0\nx\ny\n  2\n"


# Behaviour 2
@pytest.mark.parametrize("amount", [-1, -7])
def test_negative_amount_raises_on_call(amount):
    with pytest.raises(ValueError) as excinfo:
        click.indent(amount)
    assert str(excinfo.value) == f"indent amount must be >= 0, got {amount}"
    assert current_total() == 0


# Behaviour 3
def test_exit_restores_total_on_exception():
    buf = io.StringIO()
    with click.indent(2):
        with pytest.raises(RuntimeError, match="boom"):
            with click.indent(3) as inner:
                assert inner == 5
                raise RuntimeError("boom")
        assert current_total() == 2
        click.echo("x", file=buf)
    assert current_total() == 0
    click.echo("y", file=buf)
    assert buf.getvalue() == "  x\ny\n"


# Behaviour 4
def test_indent_is_process_wide(runner):
    buf = io.StringIO()
    assert click.get_current_context(silent=True) is None
    with click.indent(3):
        click.echo("x", file=buf)
    assert buf.getvalue() == "   x\n"

    @click.command()
    def other():
        click.echo("other")

    @click.command()
    @click.pass_context
    def cli(ctx):
        with click.indent(2):
            ctx.invoke(other)

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == "  other\n"


# Behaviour 5 (stdout and stderr tracked separately), Interaction 2
def test_line_start_tracked_per_standard_stream(runner):
    @click.command()
    def cli():
        click.echo("a", nl=False)
        with click.indent(2):
            click.echo("b", err=True)
            click.echo("c")

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.stdout == "ac\n"
    assert result.stderr == "  b\n"


# Behaviour 5 (explicit file= objects by identity, unwritten stream at line start)
def test_line_start_tracked_per_file_object():
    buf1 = io.StringIO()
    buf2 = io.StringIO()
    click.echo("a", file=buf1, nl=False)
    with click.indent(2):
        click.echo("b", file=buf2)
        click.echo("c", file=buf1)
        click.echo("d", file=buf1)
    assert buf1.getvalue() == "ac\n  d\n"
    assert buf2.getvalue() == "  b\n"


# Behaviour 6, Interaction 2
def test_echo_prefix_rules(runner):
    @click.command()
    def cli():
        click.echo("a", nl=False)
        with click.indent(2):
            click.echo("b")
            click.echo("a", nl=False)
            click.echo("b")
            click.echo("x\n\ny")
            click.echo()
            click.echo("p\n", nl=False)
            click.echo("q", nl=False)
            click.echo("r\ns")
            click.echo("t\n")

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == (
        "ab\n"
        "  ab\n"
        "  x\n\n  y\n"
        "\n"
        "  p\n"
        "  qr\n  s\n"
        "  t\n\n"
    )


# Behaviour 6 (ANSI codes count as characters), Interaction 1 (prefix before stripping)
@pytest.mark.parametrize(
    ("color", "expected"),
    [(False, "  x\n  \n"), (True, "  x\n  \x1b[0m\n")],
)
def test_ansi_only_line_gets_prefix(runner, color, expected):
    @click.command()
    def cli():
        with click.indent(2):
            click.echo("x\n\x1b[0m")

    result = runner.invoke(cli, color=color)
    assert result.exit_code == 0
    assert result.output == expected


# Behaviour 7
def test_empty_output_writes_nothing_and_keeps_state():
    buf = FlushCounter()
    with click.indent(2):
        click.echo("", file=buf, nl=False)
        assert buf.getvalue() == ""
        assert buf.flushes >= 1
        click.echo(None, file=buf, nl=False)
        assert buf.getvalue() == ""
        click.echo("a", file=buf, nl=False)
        click.echo("", file=buf, nl=False)
        click.echo(None, file=buf, nl=False)
        click.echo("b", file=buf)
        click.echo(None, file=buf, nl=False)
        click.echo("", file=buf, nl=False)
        click.echo("c", file=buf)
    assert buf.getvalue() == "  ab\n  c\n"


# Behaviour 8
def test_bytes_unprefixed_and_update_line_start(runner):
    @click.command()
    def cli():
        with click.indent(2):
            click.echo(b"raw")
            click.echo("x")
            click.echo(b"a", nl=False)
            click.echo("b")
            click.echo(bytearray(b"c\n"), nl=False)
            click.echo("d")
            click.echo("s", nl=False)
            click.echo(b"t")
            click.echo("u")

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == "raw\n  x\nab\nc\n  d\n  st\n  u\n"


# Behaviour 9
def test_no_standard_stream_writes_nothing(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    with click.indent(2):
        click.echo("x")
        click.echo("y", nl=False)
    monkeypatch.undo()
    buf = io.StringIO()
    with click.indent(2):
        click.echo("z", file=buf)
    assert buf.getvalue() == "  z\n"


# Interaction 1
@pytest.mark.parametrize(
    ("message", "color", "expected"),
    [
        ("hi", False, "  hi\n"),
        ("hi", True, "  \x1b[31mhi\x1b[0m\n"),
        ("a\nb", True, "  \x1b[31ma\n  b\x1b[0m\n"),
        ("a\nb", False, "  a\n  b\n"),
    ],
)
def test_secho_styles_and_stripping(runner, message, color, expected):
    @click.command()
    def cli():
        with click.indent(2):
            click.secho(message, fg="red")

    result = runner.invoke(cli, color=color)
    assert result.exit_code == 0
    assert result.output == expected


# Examples (first example), Behaviour 1, Behaviour 6
def test_example_nested_blocks(runner):
    @click.command()
    def cli():
        click.echo("start")
        with click.indent() as level:
            click.echo(f"level {level}")
            with click.indent(3):
                click.echo("a\n\nb")
            click.echo("x", nl=False)
            click.echo("y")
        click.echo("end")

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == "start\n  level 2\n     a\n\n     b\n  xy\nend\n"


# Interaction 3 (visible, hidden, confirm, choices/default preview)
@pytest.mark.parametrize(
    ("call", "input", "expected"),
    [
        (lambda: click.prompt("Name"), "x\n", "  Name: x\n"),
        (
            lambda: click.prompt("Password", hide_input=True),
            "s\n",
            "  Password: \n",
        ),
        (lambda: click.confirm("Proceed?"), "y\n", "  Proceed? [y/N]: y\n"),
        (
            lambda: click.prompt("Pick", type=click.Choice(["a", "b"]), default="a"),
            "\n",
            "  Pick (a, b) [a]: \n",
        ),
        (
            lambda: click.confirm("Proceed?"),
            "maybe\ny\n",
            "  Proceed? [y/N]: maybe\n  Error: invalid input\n  Proceed? [y/N]: y\n",
        ),
    ],
)
def test_prompts_are_prefixed(runner, call, input, expected):
    @click.command()
    def cli():
        with click.indent(2):
            call()

    result = runner.invoke(cli, input=input)
    assert result.exit_code == 0
    assert result.output == expected


# Interaction 3 (confirmation prompt and mismatch error)
@pytest.mark.parametrize(
    ("input", "expected"),
    [
        ("x\nx\n", "  Name: x\n  Repeat for confirmation: x\n"),
        (
            "x\ny\nx\nx\n",
            "  Name: x\n  Repeat for confirmation: y\n"
            "  Error: The two entered values do not match.\n"
            "  Name: x\n  Repeat for confirmation: x\n",
        ),
    ],
)
def test_confirmation_prompt_prefixed(runner, input, expected):
    @click.command()
    def cli():
        with click.indent(2):
            click.prompt("Name", confirmation_prompt=True)

    result = runner.invoke(cli, input=input)
    assert result.exit_code == 0
    assert result.output == expected


# Examples (second example), Interaction 3 (conversion errors via echo)
def test_example_prompt_conversion_error(runner):
    @click.command()
    def cli():
        with click.indent(2):
            click.prompt("Count", type=int)

    result = runner.invoke(cli, input="a\n3\n")
    assert result.exit_code == 0
    assert result.output == (
        "  Count: a\n  Error: 'a' is not a valid integer.\n  Count: 3\n"
    )


# Interaction 3 (no prefix when not at line start; line start after prompt returns)
def test_prompt_not_at_line_start(runner):
    @click.command()
    def cli():
        with click.indent(2):
            click.echo("Q ", nl=False)
            click.prompt("Name")
            click.echo("after")

    result = runner.invoke(cli, input="x\n")
    assert result.exit_code == 0
    assert result.output == "  Q Name: x\n  after\n"


# Interaction 3 (line start after prompt raises)
def test_prompt_raising_resets_line_start(runner):
    @click.command()
    def cli():
        with click.indent(2):
            try:
                click.prompt("Name")
            except click.Abort:
                click.echo("after")

    result = runner.invoke(cli, input="")
    assert result.exit_code == 0
    assert result.output == "  Name:   after\n"


# Interaction 3 (target stream for err=True), Behaviour 5
def test_prompt_err_target_stream(runner):
    @click.command()
    def cli():
        click.echo("a", nl=False)
        with click.indent(2):
            click.prompt("Name", err=True)
            click.echo("b")

    result = runner.invoke(cli, input="x\n")
    assert result.exit_code == 0
    assert result.stderr == "  Name: x\n"
    assert result.stdout == "ab\n"


# Interaction 3 (prefix added before ANSI stripping of prompt text)
@pytest.mark.parametrize(
    ("color", "expected"),
    [(False, "  Name: x\n"), (True, "  \x1b[31mName\x1b[0m: x\n")],
)
def test_prompt_prefix_and_ansi(runner, color, expected):
    @click.command()
    def cli():
        with click.indent(2):
            click.prompt(click.style("Name", fg="red"))

    result = runner.invoke(cli, input="x\n", color=color)
    assert result.exit_code == 0
    assert result.output == expected


# Interaction 4 (width minus indent, read at construction, explicit widths unchanged)
def test_help_formatter_width_under_runner(runner):
    @click.command()
    def cli():
        with click.indent(4):
            f = click.HelpFormatter()
            explicit = click.HelpFormatter(width=50)
            ctx_fmt = click.Context(cli, terminal_width=60).make_formatter()
        click.echo(f.width)
        click.echo(click.HelpFormatter().width)
        click.echo(explicit.width)
        click.echo(ctx_fmt.width)

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == "76\n80\n50\n60\n"


# Interaction 4 (terminal-derived width minus indent)
@pytest.mark.parametrize(
    ("columns", "max_width", "expected"),
    [(100, None, 74), (40, None, 46), (100, 120, 94)],
)
def test_help_formatter_terminal_width_minus_indent(
    monkeypatch, columns, max_width, expected
):
    monkeypatch.setattr(click.formatting, "FORCED_WIDTH", None)
    monkeypatch.setattr(
        shutil, "get_terminal_size", lambda *a, **k: os.terminal_size((columns, 24))
    )
    with click.indent(4):
        assert click.HelpFormatter(max_width=max_width).width == expected
        assert click.HelpFormatter(width=33).width == 33


# Interaction 4 (get_help unprefixed, echoed inside indent(4) at width 76)
def test_get_help_echoed_inside_indent(runner):
    returned = []

    @click.command(help=AB_HELP)
    @click.pass_context
    def cli(ctx):
        with click.indent(4):
            text = ctx.get_help()
            returned.append(text)
            click.echo(text)

    result = runner.invoke(cli)
    assert result.exit_code == 0
    ref = click.Context(cli, info_name="cli", terminal_width=76).get_help()
    assert returned == [ref]
    assert ref.startswith("Usage: cli")
    assert result.output == prefixed(ref, 4) + "\n"
    assert "      " + " ".join(["ab"] * 25) + "\n" in result.output


# Interaction 5 (with_resource returns total, lasts until context closes)
def test_with_resource_returns_total(runner):
    values = []

    @click.group()
    @click.pass_context
    def cli(ctx):
        values.append(ctx.with_resource(click.indent(2)))

    @cli.command()
    def sub():
        values.append(current_total())
        click.echo("x")

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0
    assert values == [2, 2]
    assert result.output == "  x\n"
    assert current_total() == 0


# Examples (third example), Interaction 5
def test_example_group_subcommand_help(runner, greet_group):
    result = runner.invoke(greet_group, ["sub", "--help"])
    assert result.exit_code == 0
    assert result.output == (
        "  Usage: cli sub [OPTIONS]\n"
        "\n"
        "    Greet someone.\n"
        "\n"
        "  Options:\n"
        "    --name TEXT  Who to greet.\n"
        "    --help       Show this message and exit.\n"
    )


# Interaction 5 (subcommand help wrapped at width 78)
def test_group_subcommand_help_width_78(runner):
    @click.group()
    @click.pass_context
    def cli(ctx):
        ctx.with_resource(click.indent(2))

    @cli.command(help=AB_HELP)
    def sub():
        pass

    result = runner.invoke(cli, ["sub", "--help"])
    assert result.exit_code == 0
    parent = click.Context(cli, info_name="cli")
    ref = click.Context(
        sub, info_name="sub", parent=parent, terminal_width=78
    ).get_help()
    assert result.output == prefixed(ref, 2) + "\n"
    assert "    " + " ".join(["ab"] * 25) + "\n" in result.output


# Interaction 5 (usage error shown after contexts closed, unprefixed)
def test_group_subcommand_usage_error_unprefixed(runner, greet_group):
    result = runner.invoke(greet_group, ["sub", "--bad"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli sub [OPTIONS]\n"
        "Try 'cli sub --help' for help.\n"
        "\n"
        "Error: No such option '--bad'.\n"
    )


# Interaction 5 (group's own --help not indented)
def test_group_own_help_not_indented(runner, greet_group):
    result = runner.invoke(greet_group, ["--help"])
    assert result.exit_code == 0
    assert result.output.startswith("Usage: cli [OPTIONS] COMMAND [ARGS]...\n")
    assert "\nCommands:\n  sub  Greet someone.\n" in result.output


# Interaction 6 (invoke runs at total 0, all streams at line start; restores outer)
def test_runner_invoke_resets_and_restores(runner):
    buf = io.StringIO()
    seen = []

    @click.command()
    def cli():
        seen.append(current_total())
        with click.indent(2):
            click.echo("z", file=buf)
        click.echo("out")

    with click.indent(4):
        click.echo("a", file=buf, nl=False)
        result = runner.invoke(cli)
        assert current_total() == 4
        click.echo("b", file=buf)
    assert result.exit_code == 0
    assert result.output == "out\n"
    assert seen == [0]
    assert buf.getvalue() == "    a  z\nb\n"


# Interaction 6 (isolation restores outer total and line-start state after exception)
def test_runner_isolation_restores_after_exception(runner):
    buf = io.StringIO()
    buf2 = io.StringIO()
    inside = []
    with click.indent(4):
        click.echo("a", file=buf, nl=False)
        with pytest.raises(RuntimeError, match="boom"):
            with runner.isolation():
                inside.append(current_total())
                click.echo("mid", file=buf2, nl=False)
                with click.indent(2):
                    click.echo("z", file=buf)
                    raise RuntimeError("boom")
        assert current_total() == 4
        click.echo("b", file=buf)
        click.echo("q", file=buf2)
    assert inside == [0]
    assert buf.getvalue() == "    a  z\nb\n"
    assert buf2.getvalue() == "mid    q\n"


# Interaction 7 (progress bar label unprefixed, line-start state untouched)
@pytest.mark.parametrize(
    ("before_nl", "expected"),
    [(True, "  start\nWorking\n  x\n"), (False, "  startWorking\nx\n")],
)
def test_progressbar_label_not_prefixed(runner, before_nl, expected):
    @click.command()
    def cli():
        with click.indent(2):
            click.echo("start", nl=before_nl)
            with click.progressbar(range(3), label="Working") as bar:
                for _ in bar:
                    pass
            click.echo("x")

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == expected


# Interaction 7 (pager output unprefixed, line-start state untouched)
def test_echo_via_pager_not_prefixed(runner):
    @click.command()
    def cli():
        with click.indent(2):
            click.echo("start")
            click.echo_via_pager("a\nb")
            click.echo("end")

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == "  start\na\nb\n  end\n"


# Existing behaviour guards


def test_guard_echo_nl_false_sequence(runner):
    @click.command()
    def cli():
        click.echo("a", nl=False)
        click.echo("b", nl=False)
        click.echo("c")
        click.echo("x\n\ny")
        click.echo()

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == "abc\nx\n\ny\n\n"


def test_guard_echo_none_and_empty():
    buf = FlushCounter()
    click.echo("", file=buf, nl=False)
    assert buf.getvalue() == ""
    assert buf.flushes == 1
    click.echo(None, file=buf, nl=False)
    assert buf.getvalue() == ""
    click.echo(None, file=buf)
    assert buf.getvalue() == "\n"
    click.echo("", file=buf)
    assert buf.getvalue() == "\n\n"


def test_guard_echo_bytes_binary_writer(runner):
    @click.command()
    def cli():
        click.echo(b"\xff\x00raw")
        click.echo(b"a", nl=False)
        click.echo("b")
        click.echo(bytearray(b"c"))

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.stdout_bytes == b"\xff\x00raw\nab\nc\n"


@pytest.mark.parametrize(
    ("color", "expected"),
    [(False, "hi\na\nb\n"), (True, "\x1b[31mhi\x1b[0m\n\x1b[31ma\nb\x1b[0m\n")],
)
def test_guard_echo_ansi_stripping(runner, color, expected):
    @click.command()
    def cli():
        click.secho("hi", fg="red")
        click.secho("a\nb", fg="red")

    result = runner.invoke(cli, color=color)
    assert result.exit_code == 0
    assert result.output == expected


def test_guard_prompt_transcript_visible(runner):
    @click.command()
    def cli():
        click.prompt("Name")

    result = runner.invoke(cli, input="x\n")
    assert result.exit_code == 0
    assert result.output == "Name: x\n"


def test_guard_prompt_hidden_transcript(runner):
    @click.command()
    def cli():
        click.prompt("Password", hide_input=True)

    result = runner.invoke(cli, input="s\n")
    assert result.exit_code == 0
    assert result.output == "Password: \n"


def test_guard_confirm_invalid_input(runner):
    @click.command()
    def cli():
        click.confirm("Proceed?")

    result = runner.invoke(cli, input="maybe\ny\n")
    assert result.exit_code == 0
    assert result.output == (
        "Proceed? [y/N]: maybe\nError: invalid input\nProceed? [y/N]: y\n"
    )


def test_guard_prompt_confirmation_mismatch(runner):
    @click.command()
    def cli():
        click.prompt("Name", confirmation_prompt=True)

    result = runner.invoke(cli, input="x\ny\nx\nx\n")
    assert result.exit_code == 0
    assert result.output == (
        "Name: x\nRepeat for confirmation: y\n"
        "Error: The two entered values do not match.\n"
        "Name: x\nRepeat for confirmation: x\n"
    )


@pytest.mark.parametrize(
    ("color", "expected"),
    [(False, "Name: x\n"), (True, "\x1b[31mName\x1b[0m: x\n")],
)
def test_guard_prompt_ansi_stripped_when_no_color(runner, color, expected):
    @click.command()
    def cli():
        click.prompt(click.style("Name", fg="red"))

    result = runner.invoke(cli, input="x\n", color=color)
    assert result.exit_code == 0
    assert result.output == expected


def test_guard_prompt_err_goes_to_stderr(runner):
    @click.command()
    def cli():
        click.prompt("Name", err=True)

    result = runner.invoke(cli, input="x\n")
    assert result.exit_code == 0
    assert result.stderr == "Name: x\n"
    assert result.stdout == ""


def test_guard_help_forced_width_80(runner):
    @click.command(help=AB_HELP)
    def cli():
        pass

    with runner.isolation():
        assert click.HelpFormatter().width == 80

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    ref = click.Context(cli, info_name="cli", terminal_width=80).get_help()
    assert result.output == ref + "\n"
    assert "  " + " ".join(["ab"] * 26) + "\n" in result.output


@pytest.mark.parametrize(
    ("columns", "max_width", "expected"),
    [(100, None, 78), (40, None, 50), (60, None, 58), (100, 120, 98)],
)
def test_guard_terminal_width_rule(monkeypatch, columns, max_width, expected):
    monkeypatch.setattr(click.formatting, "FORCED_WIDTH", None)
    monkeypatch.setattr(
        shutil, "get_terminal_size", lambda *a, **k: os.terminal_size((columns, 24))
    )
    assert click.HelpFormatter(max_width=max_width).width == expected


def test_guard_explicit_widths(runner):
    @click.command()
    def cli():
        pass

    assert click.HelpFormatter(width=33).width == 33
    assert click.Context(cli, terminal_width=61).make_formatter().width == 61
    with runner.isolation():
        assert click.HelpFormatter(width=33).width == 33
        assert click.Context(cli, terminal_width=61).make_formatter().width == 61


def test_guard_verbatim_help_and_usage_error(runner):
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--name", help="Who to greet.")
    def sub(name):
        """Greet someone."""

    result = runner.invoke(sub, ["--help"])
    assert result.exit_code == 0
    assert result.output == (
        "Usage: sub [OPTIONS]\n"
        "\n"
        "  Greet someone.\n"
        "\n"
        "Options:\n"
        "  --name TEXT  Who to greet.\n"
        "  --help       Show this message and exit.\n"
    )

    result = runner.invoke(cli, ["sub", "--bad"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli sub [OPTIONS]\n"
        "Try 'cli sub --help' for help.\n"
        "\n"
        "Error: No such option '--bad'.\n"
    )


def test_guard_isolation_restores_after_exception(runner, monkeypatch):
    monkeypatch.delenv("CLICK_GUARD_ENV", raising=False)
    old_width = click.formatting.FORCED_WIDTH
    old_visible = click.termui.visible_prompt_func
    old_hidden = click.termui.hidden_prompt_func
    old_strip = click.utils.should_strip_ansi
    with pytest.raises(RuntimeError, match="boom"):
        with runner.isolation(env={"CLICK_GUARD_ENV": "1"}):
            assert click.formatting.FORCED_WIDTH == 80
            assert os.environ["CLICK_GUARD_ENV"] == "1"
            assert click.termui.visible_prompt_func is not old_visible
            raise RuntimeError("boom")
    assert click.formatting.FORCED_WIDTH == old_width
    assert click.termui.visible_prompt_func is old_visible
    assert click.termui.hidden_prompt_func is old_hidden
    assert click.utils.should_strip_ansi is old_strip
    assert "CLICK_GUARD_ENV" not in os.environ
