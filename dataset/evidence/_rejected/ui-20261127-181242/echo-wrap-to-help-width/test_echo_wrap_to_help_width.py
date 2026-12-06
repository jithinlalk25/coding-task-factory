import inspect
import io

import pytest

import click
from click import formatting
from click.testing import CliRunner

WORDS = [f"word{i:02d}" for i in range(40)]
WORDS_TEXT = " ".join(WORDS)
EXAMPLE_TEXT = "alpha beta gamma delta epsilon"
EXAMPLE_WRAPPED_12 = "alpha beta\ngamma delta\nepsilon\n"
FOX_TEXT = "The quick brown fox jumps over the lazy dog."
FOX_WRAPPED_20 = "The quick brown fox\njumps over the lazy\ndog.\n"


def words_per_line(n):
    lines = [" ".join(WORDS[i : i + n]) for i in range(0, len(WORDS), n)]
    return "\n".join(lines) + "\n"


def set_columns(monkeypatch, columns):
    monkeypatch.setenv("COLUMNS", str(columns))
    monkeypatch.setenv("LINES", "25")


class FlushRecordingIO(io.StringIO):
    def __init__(self):
        super().__init__()
        self.flush_count = 0

    def flush(self):
        self.flush_count += 1
        super().flush()


# Behaviour 1
def test_get_text_width_returns_explicit_width_unchanged(monkeypatch):
    from click.formatting import get_text_width

    monkeypatch.setattr(formatting, "FORCED_WIDTH", 42)
    set_columns(monkeypatch, 200)
    assert get_text_width(33) == 33
    assert get_text_width(33, 10) == 33
    assert get_text_width(width=7, max_width=100) == 7


# Behaviour 1
def test_get_text_width_reads_forced_width_at_call_time(monkeypatch):
    from click.formatting import get_text_width

    set_columns(monkeypatch, 120)
    monkeypatch.setattr(formatting, "FORCED_WIDTH", None)
    assert get_text_width() == 78
    monkeypatch.setattr(formatting, "FORCED_WIDTH", 42)
    assert get_text_width() == 42
    assert get_text_width(None, 100) == 42
    monkeypatch.setattr(formatting, "FORCED_WIDTH", 17)
    assert get_text_width() == 17


# Behaviour 1
@pytest.mark.parametrize(
    ("columns", "max_width", "expected"),
    [
        (120, None, 78),
        (60, None, 58),
        (52, None, 50),
        (30, None, 50),
        (200, 150, 148),
        (120, 100, 98),
        (70, 100, 68),
        (40, 30, 50),
    ],
)
def test_get_text_width_from_terminal_size(monkeypatch, columns, max_width, expected):
    from click.formatting import get_text_width

    monkeypatch.setattr(formatting, "FORCED_WIDTH", None)
    set_columns(monkeypatch, columns)
    result = get_text_width(None, max_width)
    assert result == expected
    assert type(result) is int
    if max_width is None:
        assert get_text_width() == expected


# Behaviour 1
def test_get_text_width_columns_looked_up_at_call_time(monkeypatch):
    from click.formatting import get_text_width

    monkeypatch.setattr(formatting, "FORCED_WIDTH", None)
    set_columns(monkeypatch, 120)
    assert get_text_width() == 78
    set_columns(monkeypatch, 60)
    assert get_text_width() == 58


# Behaviour 2
@pytest.mark.parametrize(
    ("forced", "columns", "width", "max_width", "expected"),
    [
        (None, 120, None, None, 78),
        (None, 120, None, 100, 98),
        (None, 30, None, None, 50),
        (42, 200, None, None, 42),
        (42, 200, None, 100, 42),
        (42, 200, 33, None, 33),
        (None, 200, 33, 150, 33),
    ],
)
def test_help_formatter_width_matches_get_text_width(
    monkeypatch, forced, columns, width, max_width, expected
):
    from click.formatting import get_text_width

    monkeypatch.setattr(formatting, "FORCED_WIDTH", forced)
    set_columns(monkeypatch, columns)
    formatter = formatting.HelpFormatter(width=width, max_width=max_width)
    assert formatter.width == expected
    assert get_text_width(width, max_width) == expected


# Behaviour 3
@pytest.mark.parametrize("wrap", [0, -1, -42])
@pytest.mark.parametrize("message", [None, "some text", b"some bytes", bytearray(b"x")])
def test_echo_rejects_non_positive_int_wrap(wrap, message):
    buf = FlushRecordingIO()
    with pytest.raises(ValueError) as exc_info:
        click.echo(message, file=buf, wrap=wrap)
    assert str(exc_info.value) == (
        f"wrap must be True, False, or a positive integer, got {wrap!r}."
    )
    assert buf.getvalue() == ""
    assert buf.flush_count == 0


# Behaviour 3
def test_echo_wrap_zero_exact_message():
    buf = FlushRecordingIO()
    with pytest.raises(ValueError) as exc_info:
        click.echo("hello", file=buf, wrap=0)
    assert str(exc_info.value) == (
        "wrap must be True, False, or a positive integer, got 0."
    )
    assert buf.getvalue() == ""


# Behaviour 3
@pytest.mark.parametrize(
    ("wrap", "type_name"),
    [("yes", "str"), (1.5, "float"), (None, "NoneType"), ([20], "list")],
)
@pytest.mark.parametrize("message", [None, "some text", b"some bytes"])
def test_echo_rejects_wrap_of_wrong_type(wrap, type_name, message):
    buf = FlushRecordingIO()
    with pytest.raises(TypeError) as exc_info:
        click.echo(message, file=buf, wrap=wrap)
    assert str(exc_info.value) == f"wrap must be a bool or an int, got {type_name}."
    assert buf.getvalue() == ""
    assert buf.flush_count == 0


# Behaviour 3
def test_echo_invalid_wrap_inside_command_writes_nothing(runner):
    @click.command()
    def bad_value():
        click.echo("hello", wrap=0)

    @click.command()
    def bad_type():
        click.echo(None, err=True, wrap="x")

    result = runner.invoke(bad_value)
    assert isinstance(result.exception, ValueError)
    assert str(result.exception) == (
        "wrap must be True, False, or a positive integer, got 0."
    )
    assert result.output == ""

    result = runner.invoke(bad_type)
    assert isinstance(result.exception, TypeError)
    assert str(result.exception) == "wrap must be a bool or an int, got str."
    assert result.output == ""


# Behaviour 3, Behaviour 4, Behaviour 5
def test_bool_wrap_values_are_valid(monkeypatch):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", 12)
    buf = io.StringIO()
    click.echo(EXAMPLE_TEXT, file=buf, wrap=False)
    assert buf.getvalue() == EXAMPLE_TEXT + "\n"
    buf = io.StringIO()
    click.echo(EXAMPLE_TEXT, file=buf, wrap=True)
    assert buf.getvalue() == EXAMPLE_WRAPPED_12


# Behaviour 4
def test_wrap_false_writes_text_unchanged(runner):
    message = "keep\tthese\ttabs\nand   spacing\n" + "long " * 30

    @click.command()
    def cli():
        click.echo(message, wrap=False)
        click.echo(message)

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == (message + "\n") * 2


# Behaviour 5, Interaction 4, Example "Runner-controlled width"
def test_example_runner_controlled_width():
    @click.command()
    def cli():
        click.echo("alpha beta gamma delta epsilon", wrap=True)

    result = CliRunner(terminal_width=12).invoke(cli)
    assert result.exit_code == 0
    assert result.output == "alpha beta\ngamma delta\nepsilon\n"


# Behaviour 5, Interaction 3
def test_wrap_true_context_terminal_width_beats_runner_width():
    @click.command(context_settings={"terminal_width": 20})
    def cli():
        click.echo(WORDS_TEXT, wrap=True)

    result = CliRunner(terminal_width=60).invoke(cli)
    assert result.exit_code == 0
    assert result.output == words_per_line(3)


# Behaviour 5
def test_wrap_true_uses_current_context_like_make_formatter(monkeypatch):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", 70)
    ctx = click.Context(click.Command("tool"), terminal_width=20)
    buf = io.StringIO()
    with ctx:
        click.echo(WORDS_TEXT, file=buf, wrap=True)
        assert ctx.make_formatter().width == 20
    assert buf.getvalue() == words_per_line(3)


# Behaviour 5, Interaction 3
def test_wrap_true_context_max_content_width(monkeypatch):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", None)
    set_columns(monkeypatch, 200)
    ctx = click.Context(click.Command("tool"), max_content_width=60)
    buf = io.StringIO()
    with ctx:
        click.echo(WORDS_TEXT, file=buf, wrap=True)
    assert buf.getvalue() == words_per_line(8)

    monkeypatch.setattr(formatting, "FORCED_WIDTH", 20)
    buf = io.StringIO()
    with ctx:
        click.echo(WORDS_TEXT, file=buf, wrap=True)
    assert buf.getvalue() == words_per_line(3)


# Behaviour 5
@pytest.mark.parametrize(
    ("forced", "columns", "n"),
    [(20, 200, 3), (42, 200, 6), (None, 30, 7), (None, 120, 11), (None, 60, 8)],
)
def test_wrap_true_without_context_uses_default_text_width(
    monkeypatch, forced, columns, n
):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", forced)
    set_columns(monkeypatch, columns)
    assert click.get_current_context(silent=True) is None
    buf = io.StringIO()
    click.echo(WORDS_TEXT, file=buf, wrap=True)
    assert buf.getvalue() == words_per_line(n)


# Interaction 3, Interaction 4
@pytest.mark.parametrize(
    ("columns", "settings", "n"),
    [
        (200, {}, 11),
        (200, {"max_content_width": 60}, 8),
        (30, {}, 7),
        (60, {}, 8),
    ],
)
def test_wrap_true_falls_back_to_terminal_size(monkeypatch, columns, settings, n):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", None)
    set_columns(monkeypatch, columns)

    @click.command(context_settings=settings)
    def cli():
        click.echo(WORDS_TEXT, wrap=True)

    result = CliRunner(terminal_width=None).invoke(cli)
    assert result.exit_code == 0
    assert result.output == words_per_line(n)


# Interaction 3, Interaction 4
def test_wrap_true_forced_width_beats_terminal_size(monkeypatch):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", 20)
    set_columns(monkeypatch, 200)

    @click.command(context_settings={"max_content_width": 60})
    def cli():
        click.echo(WORDS_TEXT, wrap=True)

    result = CliRunner(terminal_width=None).invoke(cli)
    assert result.exit_code == 0
    assert result.output == words_per_line(3)
    assert formatting.FORCED_WIDTH == 20


# Behaviour 6, Interaction 3
def test_explicit_wrap_ignores_context_and_runner_width():
    @click.command(context_settings={"terminal_width": 30})
    def cli():
        click.echo(FOX_TEXT, wrap=20)

    result = CliRunner(terminal_width=40).invoke(cli)
    assert result.exit_code == 0
    assert result.output == FOX_WRAPPED_20


# Behaviour 6, Example "Fixed width"
def test_explicit_wrap_ignores_forced_width_and_terminal(monkeypatch):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", 100)
    set_columns(monkeypatch, 200)
    buf = io.StringIO()
    click.echo("The quick brown fox jumps over the lazy dog.", file=buf, wrap=20)
    assert buf.getvalue() == "The quick brown fox\njumps over the lazy\ndog.\n"
    buf = io.StringIO()
    click.echo("ab cd ef gh", file=buf, wrap=5)
    assert buf.getvalue() == "ab cd\nef gh\n"


# Behaviour 7, Example "Paragraphs and a \b block"
def test_example_paragraphs_and_no_rewrap_block():
    buf = io.StringIO()
    click.echo(
        "First paragraph that\nspans lines.\n\n\b\nkeep   this\n  as is", file=buf, wrap=30
    )
    assert buf.getvalue() == "First paragraph that spans\nlines.\n\nkeep   this\n  as is\n"


# Behaviour 7
@pytest.mark.parametrize(
    ("message", "width", "expected"),
    [
        ("alpha\nbeta\ngamma", 40, "alpha beta gamma\n"),
        ("one two three four\n\nfive six", 9, "one two\nthree\nfour\n\nfive six\n"),
        ("  indented words wrap here", 14, "  indented\n  words wrap\n  here\n"),
        ("\b\nkeep   this\n  as is", 5, "keep   this\n  as is\n"),
    ],
)
def test_wrap_is_paragraph_aware(message, width, expected):
    buf = io.StringIO()
    click.echo(message, file=buf, wrap=width)
    assert buf.getvalue() == expected
    assert buf.getvalue() == (
        formatting.wrap_text(message, width, preserve_paragraphs=True) + "\n"
    )


# Behaviour 7
def test_wrap_expands_tabs():
    buf = io.StringIO()
    click.echo("a\tb", file=buf, wrap=40)
    assert "\t" not in buf.getvalue()
    assert buf.getvalue() == (
        formatting.wrap_text("a\tb", 40, preserve_paragraphs=True) + "\n"
    )


# Behaviour 7
def test_wrap_converts_objects_and_honours_nl():
    class Message:
        def __str__(self):
            return EXAMPLE_TEXT

    buf = io.StringIO()
    click.echo(Message(), file=buf, wrap=12)
    assert buf.getvalue() == EXAMPLE_WRAPPED_12

    buf = io.StringIO()
    click.echo(EXAMPLE_TEXT, file=buf, nl=False, wrap=12)
    assert buf.getvalue() == "alpha beta\ngamma delta\nepsilon"


# Behaviour 8
@pytest.mark.parametrize("message", [None, ""])
@pytest.mark.parametrize("wrap", [True, 10])
def test_wrap_empty_messages(message, wrap):
    buf = FlushRecordingIO()
    click.echo(message, file=buf, wrap=wrap)
    assert buf.getvalue() == "\n"

    buf = FlushRecordingIO()
    click.echo(message, file=buf, nl=False, wrap=wrap)
    assert buf.getvalue() == ""
    assert buf.flush_count >= 1


# Behaviour 9
def test_wrap_never_applies_to_bytes():
    @click.command()
    def cli():
        click.echo(b"alpha beta gamma delta epsilon", wrap=5)
        click.echo(bytearray(b"one two three four"), wrap=True)
        click.echo(b"\tno\ttabs\texpanded", nl=False, wrap=3)

    result = CliRunner(terminal_width=10).invoke(cli)
    assert result.exit_code == 0
    assert result.stdout_bytes == (
        b"alpha beta gamma delta epsilon\none two three four\n\tno\ttabs\texpanded"
    )


# Behaviour 10
def test_wrap_measures_visible_width():
    buf = io.StringIO()
    click.echo(click.style(EXAMPLE_TEXT, fg="red"), file=buf, wrap=12, color=True)
    assert "\x1b[31m" in buf.getvalue()
    assert click.unstyle(buf.getvalue()) == EXAMPLE_WRAPPED_12


# Interaction 1, Behaviour 10
def test_color_does_not_change_line_breaks():
    @click.command()
    def cli():
        click.echo("error: " + click.style("disk", fg="red") + " almost full", wrap=12)

    runner = CliRunner()
    plain = runner.invoke(cli, color=False)
    colored = runner.invoke(cli, color=True)
    assert plain.exit_code == 0
    assert colored.exit_code == 0
    assert plain.output == "error: disk\nalmost full\n"
    assert "\x1b[31m" in colored.output
    assert click.unstyle(colored.output) == plain.output


# Interaction 1, Interaction 2, Example "Colour-independent breaks"
def test_example_colour_independent_breaks():
    @click.command()
    def warn():
        click.secho("error: disk almost full", fg="red", wrap=12)

    runner = CliRunner()
    plain = runner.invoke(warn, color=False)
    colored = runner.invoke(warn, color=True)
    assert plain.exit_code == 0
    assert colored.exit_code == 0
    assert plain.output == "error: disk\nalmost full\n"
    assert "\x1b[31m" in colored.output
    assert click.unstyle(colored.output) == plain.output


# Interaction 2
def test_secho_wrap_true_styles_then_wraps():
    @click.command()
    def cli():
        click.secho(EXAMPLE_TEXT, bold=True, wrap=True)

    runner = CliRunner(terminal_width=12)
    plain = runner.invoke(cli, color=False)
    colored = runner.invoke(cli, color=True)
    assert plain.exit_code == 0
    assert plain.output == EXAMPLE_WRAPPED_12
    assert colored.exit_code == 0
    assert "\x1b[1m" in colored.output
    assert click.unstyle(colored.output) == EXAMPLE_WRAPPED_12


# Interaction 2, Behaviour 9
def test_secho_bytes_unstyled_and_unwrapped():
    @click.command()
    def cli():
        click.secho(b"alpha beta gamma delta epsilon", fg="red", wrap=5)
        click.secho(bytearray(b"one two three"), bold=True, wrap=True)

    result = CliRunner(terminal_width=10).invoke(cli, color=True)
    assert result.exit_code == 0
    assert result.stdout_bytes == b"alpha beta gamma delta epsilon\none two three\n"


# Interaction 2, Behaviour 3
def test_secho_validates_wrap():
    buf = FlushRecordingIO()
    with pytest.raises(ValueError) as exc_info:
        click.secho(b"bytes", file=buf, wrap=0)
    assert str(exc_info.value) == (
        "wrap must be True, False, or a positive integer, got 0."
    )
    with pytest.raises(TypeError) as exc_info:
        click.secho(b"bytes", file=buf, wrap="no")
    assert str(exc_info.value) == "wrap must be a bool or an int, got str."
    with pytest.raises(ValueError) as exc_info:
        click.secho("text", file=buf, fg="red", wrap=-1)
    assert str(exc_info.value) == (
        "wrap must be True, False, or a positive integer, got -1."
    )
    assert buf.getvalue() == ""
    assert buf.flush_count == 0


# Interaction 4
def test_runner_stores_terminal_width():
    assert CliRunner().terminal_width == 80
    assert CliRunner(terminal_width=33).terminal_width == 33
    assert CliRunner(terminal_width=1).terminal_width == 1
    assert CliRunner(terminal_width=None).terminal_width is None


# Interaction 4
def test_runner_isolation_sets_and_restores_forced_width(monkeypatch):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", 55)
    with CliRunner(terminal_width=33).isolation():
        assert formatting.FORCED_WIDTH == 33
    assert formatting.FORCED_WIDTH == 55
    with CliRunner().isolation():
        assert formatting.FORCED_WIDTH == 80
    assert formatting.FORCED_WIDTH == 55
    with CliRunner(terminal_width=None).isolation():
        assert formatting.FORCED_WIDTH == 55
    assert formatting.FORCED_WIDTH == 55


# Interaction 4
def test_runner_restores_forced_width_when_command_raises(monkeypatch):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", None)

    @click.command()
    def cli():
        assert formatting.FORCED_WIDTH == 33
        raise RuntimeError("boom")

    runner = CliRunner(terminal_width=33)
    result = runner.invoke(cli)
    assert isinstance(result.exception, RuntimeError)
    assert formatting.FORCED_WIDTH is None

    with pytest.raises(RuntimeError):
        runner.invoke(cli, catch_exceptions=False)
    assert formatting.FORCED_WIDTH is None

    with pytest.raises(RuntimeError):
        with runner.isolation():
            raise RuntimeError("boom")
    assert formatting.FORCED_WIDTH is None


# Interaction 4, Interaction 6
def test_help_follows_runner_terminal_width():
    @click.command(help="alpha beta gamma delta epsilon zeta eta theta")
    def cli():
        pass

    narrow = CliRunner(terminal_width=30).invoke(cli, ["--help"])
    assert narrow.exit_code == 0
    assert "  alpha beta gamma delta\n  epsilon zeta eta theta\n" in narrow.output
    assert all(len(line) <= 30 for line in narrow.output.splitlines())

    wide = CliRunner().invoke(cli, ["--help"])
    assert wide.exit_code == 0
    assert "  alpha beta gamma delta epsilon zeta eta theta\n" in wide.output


# Interaction 4
def test_default_runner_wrap_true_uses_width_80(runner):
    fits = "x" * 39 + " " + "y" * 40
    too_long = "x" * 39 + " " + "y" * 41

    @click.command()
    def cli():
        click.echo(fits, wrap=True)
        click.echo(too_long, wrap=True)

    assert runner.terminal_width == 80
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == fits + "\n" + "x" * 39 + "\n" + "y" * 41 + "\n"


# Interaction 5
@pytest.mark.parametrize("value", [0, -1, True, False, 1.5, "80"])
def test_runner_rejects_invalid_terminal_width(value):
    with pytest.raises(ValueError) as exc_info:
        CliRunner(terminal_width=value)
    assert str(exc_info.value) == (
        f"terminal_width={value!r} is not valid. Use a positive integer or None."
    )


# Interaction 5
def test_runner_capture_validated_before_terminal_width():
    with pytest.raises(ValueError) as exc_info:
        CliRunner(capture="bogus", terminal_width=0)
    assert str(exc_info.value) == (
        "capture='bogus' is not valid. Choose from 'sys' or 'fd'."
    )


# Interaction 6
def test_usage_errors_and_prompts_are_not_wrapped():
    message = "this message is definitely longer than twenty columns"

    @click.command()
    def fails():
        raise click.UsageError(message)

    @click.command()
    def asks():
        value = click.prompt("Please enter the name of the target environment")
        click.echo(value)

    runner = CliRunner(terminal_width=20)
    result = runner.invoke(fails)
    assert result.exit_code == 2
    assert f"Error: {message}\n" in result.output

    result = runner.invoke(asks, input="prod\n")
    assert result.exit_code == 0
    assert result.output == (
        "Please enter the name of the target environment: prod\nprod\n"
    )


# Compatibility 9, Public interface
def test_new_parameters_appended_after_existing_ones():
    from click.formatting import get_text_width

    echo_sig = inspect.signature(click.echo)
    assert list(echo_sig.parameters) == ["message", "file", "nl", "err", "color", "wrap"]
    assert echo_sig.parameters["wrap"].default is False
    assert list(inspect.signature(click.utils.echo).parameters) == list(
        echo_sig.parameters
    )

    secho_sig = inspect.signature(click.secho)
    assert list(secho_sig.parameters) == [
        "message",
        "file",
        "nl",
        "err",
        "color",
        "wrap",
        "styles",
    ]
    assert secho_sig.parameters["wrap"].default is False
    assert list(inspect.signature(click.termui.secho).parameters) == list(
        secho_sig.parameters
    )

    runner_sig = inspect.signature(CliRunner.__init__)
    assert list(runner_sig.parameters) == [
        "self",
        "charset",
        "env",
        "echo_stdin",
        "catch_exceptions",
        "capture",
        "terminal_width",
    ]
    assert runner_sig.parameters["terminal_width"].default == 80

    gtw_sig = inspect.signature(get_text_width)
    assert list(gtw_sig.parameters) == ["width", "max_width"]
    assert gtw_sig.parameters["width"].default is None
    assert gtw_sig.parameters["max_width"].default is None

    buf = io.StringIO()
    click.echo(EXAMPLE_TEXT, buf, True, False, None, 12)
    assert buf.getvalue() == EXAMPLE_WRAPPED_12


# Existing behaviour guards


def test_guard_echo_writes_text_unchanged(runner):
    message = "first line\n\tindented\twith tabs\n" + "long " * 40 + "\n\nlast"

    @click.command()
    def cli():
        click.echo(message)
        click.echo(message, nl=False)

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == message + "\n" + message

    buf = io.StringIO()
    click.echo(message, file=buf)
    assert buf.getvalue() == message + "\n"

    buf = io.StringIO()
    click.echo(42, file=buf)
    assert buf.getvalue() == "42\n"


def test_guard_echo_none_and_empty(runner):
    @click.command()
    def cli():
        click.echo(None)
        click.echo("", nl=False)
        click.echo()

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == "\n\n"

    buf = FlushRecordingIO()
    click.echo("", file=buf, nl=False)
    assert buf.getvalue() == ""
    assert buf.flush_count >= 1


def test_guard_bytes_go_to_binary_writer_unchanged(runner):
    @click.command()
    def cli():
        click.echo(b"\xffraw\tbytes  here")
        click.echo(bytearray(b"array\n\tdata"), nl=False)

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.stdout_bytes == b"\xffraw\tbytes  here\narray\n\tdata"


def test_guard_secho_does_not_style_bytes(runner):
    @click.command()
    def cli():
        click.secho(b"plain bytes", fg="red", bold=True)

    result = runner.invoke(cli, color=True)
    assert result.exit_code == 0
    assert result.stdout_bytes == b"plain bytes\n"


@pytest.mark.parametrize(
    ("forced", "columns", "width", "max_width", "expected"),
    [
        (None, 120, None, None, 78),
        (None, 60, None, None, 58),
        (None, 30, None, None, 50),
        (None, 120, None, 100, 98),
        (42, 200, None, None, 42),
        (42, 200, None, 100, 42),
        (42, 200, 33, None, 33),
        (None, 200, 33, 150, 33),
    ],
)
def test_guard_help_formatter_width(
    monkeypatch, forced, columns, width, max_width, expected
):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", forced)
    set_columns(monkeypatch, columns)
    assert formatting.HelpFormatter(width=width, max_width=max_width).width == expected
    if width is None and max_width is None:
        assert formatting.HelpFormatter().width == expected


def test_guard_default_runner_help_width_is_80(runner):
    fits = "x" * 39 + " " + "y" * 38
    too_long = "x" * 39 + " " + "y" * 39

    @click.command(help=fits)
    def first():
        pass

    @click.command(help=too_long)
    def second():
        pass

    result = runner.invoke(first, ["--help"])
    assert result.exit_code == 0
    assert "  " + fits + "\n" in result.output

    result = runner.invoke(second, ["--help"])
    assert result.exit_code == 0
    assert "  " + "x" * 39 + "\n  " + "y" * 39 + "\n" in result.output


def test_guard_forced_width_restored_after_isolation(monkeypatch):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", 55)
    runner = CliRunner()
    with runner.isolation():
        assert formatting.FORCED_WIDTH == 80
    assert formatting.FORCED_WIDTH == 55

    with pytest.raises(RuntimeError):
        with runner.isolation():
            raise RuntimeError("boom")
    assert formatting.FORCED_WIDTH == 55


def test_guard_forced_width_restored_when_command_raises(monkeypatch):
    monkeypatch.setattr(formatting, "FORCED_WIDTH", None)

    @click.command()
    def cli():
        raise RuntimeError("boom")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert isinstance(result.exception, RuntimeError)
    assert formatting.FORCED_WIDTH is None

    with pytest.raises(RuntimeError):
        runner.invoke(cli, catch_exceptions=False)
    assert formatting.FORCED_WIDTH is None


def test_guard_runner_color_strips_or_keeps_ansi(runner):
    @click.command()
    def cli():
        click.secho("warn", fg="red")
        click.echo(click.style("bold", bold=True))

    plain = runner.invoke(cli, color=False)
    assert plain.exit_code == 0
    assert plain.output == "warn\nbold\n"

    colored = runner.invoke(cli, color=True)
    assert colored.exit_code == 0
    assert colored.output == "\x1b[31mwarn\x1b[0m\n\x1b[1mbold\x1b[0m\n"


def test_guard_secho_unknown_style_raises_type_error():
    buf = io.StringIO()
    with pytest.raises(TypeError):
        click.secho("x", file=buf, not_a_style=True)
    assert buf.getvalue() == ""


def test_guard_secho_accepts_file_nl_err_color():
    buf = io.StringIO()
    click.secho("hi", file=buf, nl=False, err=True, color=True, fg="green")
    assert buf.getvalue() == "\x1b[32mhi\x1b[0m"

    buf = io.StringIO()
    click.secho("hi", file=buf, color=False, fg="green")
    assert buf.getvalue() == "hi\n"


# Mutation coverage

