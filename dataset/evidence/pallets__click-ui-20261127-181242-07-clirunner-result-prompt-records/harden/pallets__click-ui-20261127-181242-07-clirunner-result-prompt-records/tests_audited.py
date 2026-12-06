import inspect
import io

import click
import pytest
from click.core import ParameterSource
from click.testing import CliRunner
from click.testing import Result


class _InterruptingInput(io.RawIOBase):
    """Binary input whose reads are interrupted, like pressing Ctrl+C."""

    def readable(self):
        return True

    def read(self, size=-1):
        if size == 0:
            return b""
        raise KeyboardInterrupt

    def readinto(self, buffer):
        raise KeyboardInterrupt


# Public interface (PromptRecord dataclass defaults and equality)
def test_prompt_record_defaults_and_equality():
    from click.testing import PromptRecord

    a = PromptRecord(kind="prompt", text="X: ")
    assert a.answer is None
    assert a.value is None
    assert a.default is None
    assert a.default_used is False
    assert a.attempts == 0
    assert a.errors == []
    assert a.param is None
    assert a.command_path is None
    assert a.err is False
    assert a.aborted is False
    b = PromptRecord(kind="prompt", text="X: ")
    assert a == b
    assert a.errors is not b.errors
    assert PromptRecord(kind="prompt", text="X: ", attempts=1) != a
    assert PromptRecord(kind="confirm", text="X: ") != a


# Public interface (Result.prompts default and prompts keyword)
def test_result_prompts_default_and_keyword(runner):
    from click.testing import PromptRecord

    r1 = Result(runner, b"", b"", b"", None, 0, None)
    r2 = Result(runner, b"", b"", b"", None, 0, None, None, prompts=None)
    assert r1.prompts == []
    assert r2.prompts == []
    assert r1.prompts is not r2.prompts
    rec = PromptRecord(kind="confirm", text="Ok? [y/N]: ")
    r1.prompts.append(rec)
    assert r2.prompts == []
    assert Result(runner, b"", b"", b"", None, 0, None).prompts == []
    r3 = Result(runner, b"", b"", b"", None, 0, None, None, prompts=[rec])
    assert r3.prompts == [rec]


# Examples (retry, then confirm); Behaviour 2, 3, 4, 5, 6, 8, 9, 12, 13, 14
def test_example_retry_then_confirm(runner):
    from click.testing import PromptRecord

    @click.command()
    @click.option("--count", type=int, prompt=True)
    def cli(count):
        if click.confirm("Continue?"):
            click.echo(f"count={count}")

    r = runner.invoke(cli, input="abc\n3\ny\n")
    assert r.exit_code == 0
    assert r.output == (
        "Count: abc\n"
        "Error: 'abc' is not a valid integer.\n"
        "Count: 3\n"
        "Continue? [y/N]: y\n"
        "count=3\n"
    )
    assert r.prompts == [
        PromptRecord(
            kind="prompt",
            text="Count: ",
            answer="3",
            value=3,
            default=None,
            default_used=False,
            attempts=2,
            errors=["'abc' is not a valid integer."],
            param="count",
            command_path="cli",
            err=False,
            aborted=False,
        ),
        PromptRecord(
            kind="confirm",
            text="Continue? [y/N]: ",
            answer="y",
            value=True,
            default=False,
            default_used=False,
            attempts=1,
            errors=[],
            param=None,
            command_path="cli",
            err=False,
            aborted=False,
        ),
    ]
    lines = r.output.splitlines()
    for rec in r.prompts:
        assert rec.text in r.output
        for entry in rec.errors:
            assert "Error: " + entry in lines


# Examples (hidden input and abort); Behaviour 3, 4, 8, 9, 10; Interaction 9
def test_example_hidden_input_and_abort(runner):
    from click.testing import PromptRecord

    @click.command()
    @click.option("--password", prompt=True, hide_input=True, type=int)
    def cli(password):
        click.echo(password)

    r = runner.invoke(cli, input="secret\n")
    assert r.output == (
        "Password: \n"
        "Error: '***' is not a valid integer.\n"
        "Password: \n"
        "\n"
        "Aborted!\n"
    )
    assert r.exit_code == 1
    assert r.stderr == "Aborted!\n"
    assert r.prompts == [
        PromptRecord(
            kind="prompt",
            text="Password: ",
            answer=None,
            value=None,
            default=None,
            default_used=False,
            attempts=2,
            errors=["'***' is not a valid integer."],
            param="password",
            command_path="cli",
            err=False,
            aborted=True,
        )
    ]
    assert "Error: '***' is not a valid integer." in r.output.splitlines()


# Examples (default_map and a boolean flag); Interaction 2, 4; Behaviour 4, 7
def test_example_default_map_and_bool_flag(runner):
    @click.command()
    @click.option("--name", prompt=True)
    @click.option("--force", is_flag=True, prompt="Force?")
    @click.pass_context
    def cli(ctx, name, force):
        click.echo(f"{name} {force} {ctx.get_parameter_source('name').name}")

    r = runner.invoke(cli, input="\n\n", default_map={"name": "Bob"})
    assert r.exit_code == 0
    assert r.output == "Name [Bob]: \nForce? [y/N]: \nBob False PROMPT\n"
    assert [
        (p.kind, p.text, p.answer, p.value, p.default, p.default_used)
        for p in r.prompts
    ] == [
        ("prompt", "Name [Bob]: ", "", "Bob", "Bob", True),
        ("confirm", "Force? [y/N]: ", "", False, False, True),
    ]
    assert [p.param for p in r.prompts] == ["name", "force"]


# Examples (chain mode); Interaction 7; Behaviour 12, 13
def test_example_chain_mode(runner):
    @click.group(chain=True)
    def cli():
        pass

    @cli.command()
    @click.option("--a", prompt=True)
    def one(a):
        click.prompt("Inside one")

    @cli.command()
    @click.option("--b", prompt=True)
    def two(b):
        pass

    r = runner.invoke(cli, ["one", "two"], input="x\ny\nz\n")
    assert r.exit_code == 0
    assert r.output == "A: x\nB: y\nInside one: z\n"
    assert [(p.text, p.param, p.command_path, p.value) for p in r.prompts] == [
        ("A: ", "a", "cli one", "x"),
        ("B: ", "b", "cli two", "y"),
        ("Inside one: ", None, "cli one", "z"),
    ]


# Behaviour 1 (click.termui.prompt / confirm), Behaviour 2
def test_termui_prompt_and_confirm_recorded(runner):
    @click.command()
    def cli():
        click.termui.prompt("Name")
        click.termui.confirm("Sure?")

    r = runner.invoke(cli, input="Al\ny\n")
    assert r.exit_code == 0
    assert [(p.kind, p.text, p.value) for p in r.prompts] == [
        ("prompt", "Name: ", "Al"),
        ("confirm", "Sure? [y/N]: ", True),
    ]


# Behaviour 1 (nested prompt: outer record first), Behaviour 5, 12
def test_nested_prompt_from_option_callback(runner):
    def cb(ctx, param, value):
        if "-" in value:
            return value
        extra = click.prompt("Inner")
        return f"{value}-{extra}"

    @click.command()
    @click.option("--a", prompt=True, callback=cb)
    def cli(a):
        click.echo(a)

    r = runner.invoke(cli, input="x\ny\n")
    assert r.exit_code == 0
    assert r.output == "A: x\nInner: y\nx-y\n"
    assert [(p.text, p.param, p.command_path, p.value) for p in r.prompts] == [
        ("A: ", "a", "cli", "x-y"),
        ("Inner: ", None, "cli", "y"),
    ]


# Behaviour 1 (parameter callbacks and result callbacks), Behaviour 12, 13
def test_param_callback_and_result_callback_prompts_recorded(runner):
    def cb(ctx, param, value):
        if value is not None:
            click.prompt("Extra")
        return value

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--x", callback=cb)
    def sub(x):
        return x

    @cli.result_callback()
    def done(result):
        click.confirm("Done?")

    r = runner.invoke(cli, ["sub", "--x", "1"], input="e\ny\n")
    assert r.exit_code == 0
    assert [
        (p.kind, p.text, p.param, p.command_path, p.value) for p in r.prompts
    ] == [
        ("prompt", "Extra: ", None, "cli sub", "e"),
        ("confirm", "Done? [y/N]: ", None, "cli", True),
    ]


# Behaviour 1 (records kept on exception / non-zero exit code)
@pytest.mark.parametrize("mode", ["raise", "exit"])
def test_records_kept_when_invocation_fails(runner, mode):
    @click.command()
    @click.pass_context
    def cli(ctx):
        click.prompt("Name")
        if mode == "raise":
            raise RuntimeError("boom")
        ctx.exit(3)

    r = runner.invoke(cli, input="Al\n")
    if mode == "raise":
        assert r.exit_code == 1
        assert isinstance(r.exception, RuntimeError)
    else:
        assert r.exit_code == 3
    assert len(r.prompts) == 1
    rec = r.prompts[0]
    assert rec.text == "Name: "
    assert rec.answer == "Al"
    assert rec.value == "Al"
    assert rec.aborted is False


# Behaviour 5, Behaviour 10 (other exceptions leave aborted=False)
def test_other_exception_from_call_not_aborted(runner):
    def bad(value):
        raise ValueError("nope")

    @click.command()
    def cli():
        click.prompt("Num", value_proc=bad)

    r = runner.invoke(cli, input="abc\n")
    assert r.exit_code == 1
    assert isinstance(r.exception, ValueError)
    assert len(r.prompts) == 1
    rec = r.prompts[0]
    assert rec.kind == "prompt"
    assert rec.text == "Num: "
    assert rec.aborted is False
    assert rec.value is None
    assert rec.answer == "abc"
    assert rec.attempts == 1
    assert rec.errors == []


# Behaviour 3 (choices, default preview, suffix)
@pytest.mark.parametrize(
    ("call", "data", "expected"),
    [
        (
            lambda: click.prompt(
                "Pick", type=click.Choice(["a", "b"]), default="a"
            ),
            "b\n",
            "Pick (a, b) [a]: ",
        ),
        (lambda: click.prompt("Name", prompt_suffix="> "), "x\n", "Name> "),
        (
            lambda: click.prompt("Name", default="Bob", show_default=False),
            "x\n",
            "Name: ",
        ),
        (
            lambda: click.prompt("Name", default="Bob", show_default="dyn"),
            "x\n",
            "Name [(dyn)]: ",
        ),
        (lambda: click.confirm("Go?", default=True), "y\n", "Go? [Y/n]: "),
        (lambda: click.confirm("Go?", default=None), "y\n", "Go? [y/n]: "),
        (lambda: click.confirm("Go?", show_default=False), "y\n", "Go?: "),
    ],
)
def test_text_is_full_prompt_string(runner, call, data, expected):
    @click.command()
    def cli():
        call()

    r = runner.invoke(cli, input=data)
    assert r.exit_code == 0
    assert len(r.prompts) == 1
    assert r.prompts[0].text == expected
    assert r.prompts[0].text in r.output
    assert r.prompts[0].attempts == 1


# Behaviour 3 (ANSI stripped exactly when stripped from output)
@pytest.mark.parametrize(
    ("color", "expected"),
    [(False, "Name: "), (True, "\x1b[31mName\x1b[0m: ")],
)
def test_text_ansi_follows_color(runner, color, expected):
    @click.command()
    def cli():
        click.prompt(click.style("Name", fg="red"))

    r = runner.invoke(cli, input="x\n", color=color)
    assert r.exit_code == 0
    assert r.prompts[0].text == expected
    assert expected in r.output
    if not color:
        assert "\x1b" not in r.output


# Behaviour 3 (text in stderr when err=True), Behaviour 14
def test_err_argument_recorded(runner):
    @click.command()
    def cli():
        click.prompt("Name", err=True)
        click.confirm("Ok?", err=True)
        click.prompt("Plain")

    r = runner.invoke(cli, input="x\ny\nz\n")
    assert r.exit_code == 0
    assert [p.err for p in r.prompts] == [True, True, False]
    assert r.prompts[0].text == "Name: "
    assert r.prompts[1].text == "Ok? [y/N]: "
    assert r.prompts[0].text in r.stderr
    assert r.prompts[1].text in r.stderr
    for p in r.prompts:
        assert p.text in r.output


# Behaviour 4 (confirm answer raw; hidden answer None), Behaviour 3
def test_answer_raw_for_confirm_and_none_for_hidden(runner):
    @click.command()
    def cli():
        click.confirm("Go?")
        click.prompt("Pw", hide_input=True)

    r = runner.invoke(cli, input=" YES \ns3cret\n")
    assert r.exit_code == 0
    confirm_rec, hidden_rec = r.prompts
    assert confirm_rec.answer == " YES "
    assert confirm_rec.value is True
    assert confirm_rec.default_used is False
    assert hidden_rec.text == "Pw: "
    assert hidden_rec.answer is None
    assert hidden_rec.value == "s3cret"
    assert hidden_rec.attempts == 1
    assert hidden_rec.aborted is False


# Behaviour 6
@pytest.mark.parametrize(
    ("call", "data", "expected"),
    [
        (lambda: click.prompt("Name"), "v\n", None),
        (lambda: click.prompt("Name", default="x"), "v\n", "x"),
        (lambda: click.confirm("Go?"), "y\n", False),
        (lambda: click.confirm("Go?", default=True), "y\n", True),
        (lambda: click.confirm("Go?", default=None), "y\n", None),
    ],
)
def test_default_field(runner, call, data, expected):
    @click.command()
    def cli():
        call()

    r = runner.invoke(cli, input=data)
    assert r.exit_code == 0
    (rec,) = r.prompts
    assert type(rec.default) is type(expected)
    assert rec.default == expected


# Behaviour 4, 5, 7 (default_used)
@pytest.mark.parametrize(
    ("call", "data", "answer", "value", "used"),
    [
        (lambda: click.prompt("Name", default="Bob"), "\n", "", "Bob", True),
        (lambda: click.prompt("Name", default="Bob"), "Al\n", "Al", "Al", False),
        (lambda: click.confirm("Go?", default=True), "  \n", "  ", True, True),
        (lambda: click.confirm("Go?", default=True), "n\n", "n", False, False),
    ],
)
def test_default_used(runner, call, data, answer, value, used):
    @click.command()
    def cli():
        call()

    r = runner.invoke(cli, input=data)
    assert r.exit_code == 0
    (rec,) = r.prompts
    assert rec.answer == answer
    assert rec.value == value
    assert rec.default_used is used
    assert rec.attempts == 1


# Behaviour 8 (empty re-reads counted), Behaviour 7
def test_empty_rereads_are_counted(runner):
    @click.command()
    def cli():
        click.prompt("Name")

    r = runner.invoke(cli, input="\n\nBob\n")
    assert r.exit_code == 0
    assert r.output == "Name: \nName: \nName: Bob\n"
    (rec,) = r.prompts
    assert rec.attempts == 3
    assert rec.answer == "Bob"
    assert rec.value == "Bob"
    assert rec.default is None
    assert rec.default_used is False
    assert rec.errors == []


# Behaviour 9 (invalid confirm answer), Behaviour 8
def test_confirm_invalid_input_error(runner):
    @click.command()
    def cli():
        click.confirm("Go?")

    r = runner.invoke(cli, input="maybe\ny\n")
    assert r.exit_code == 0
    assert r.output == "Go? [y/N]: maybe\nError: invalid input\nGo? [y/N]: y\n"
    (rec,) = r.prompts
    assert rec.errors == ["invalid input"]
    assert rec.attempts == 2
    assert rec.answer == "y"
    assert rec.value is True
    assert "Error: invalid input" in r.output.splitlines()


# Behaviour 4, 8, 9 (confirmation mismatch); Interaction 8
@pytest.mark.parametrize(
    ("confirmation", "repeat"),
    [(True, "Repeat for confirmation: "), ("Again", "Again: ")],
)
def test_confirmation_mismatch(runner, confirmation, repeat):
    @click.command()
    def cli():
        click.prompt("V", confirmation_prompt=confirmation)

    r = runner.invoke(cli, input="a\nb\nc\nc\n")
    assert r.exit_code == 0
    assert r.output == (
        f"V: a\n{repeat}b\n"
        "Error: The two entered values do not match.\n"
        f"V: c\n{repeat}c\n"
    )
    (rec,) = r.prompts
    assert rec.text == "V: "
    assert rec.errors == ["The two entered values do not match."]
    assert rec.attempts == 2
    assert rec.answer == "c"
    assert rec.value == "c"
    assert rec.aborted is False
    assert "Error: The two entered values do not match." in r.output.splitlines()


# Interaction 8 (input runs out during confirmation read), Behaviour 8
def test_confirmation_read_end_of_input(runner):
    @click.command()
    @click.option("--pw", prompt=True, confirmation_prompt=True)
    def cli(pw):
        click.echo(pw)

    r = runner.invoke(cli, input="abc\n")
    assert r.exit_code == 1
    assert r.stderr == "Aborted!\n"
    (rec,) = r.prompts
    assert rec.text == "Pw: "
    assert rec.param == "pw"
    assert rec.aborted is True
    assert rec.answer is None
    assert rec.value is None
    assert rec.default_used is False
    assert rec.attempts == 1


# Interaction 9; Behaviour 4, 5, 7, 8, 10 (end of input)
@pytest.mark.parametrize(
    ("call", "kind", "text", "default"),
    [
        (lambda: click.prompt("Name"), "prompt", "Name: ", None),
        (lambda: click.prompt("Name", default="Bob"), "prompt", "Name [Bob]: ", "Bob"),
        (lambda: click.confirm("Go?"), "confirm", "Go? [y/N]: ", False),
    ],
)
def test_end_of_input_record(runner, call, kind, text, default):
    from click.testing import PromptRecord

    @click.command()
    def cli():
        call()

    r = runner.invoke(cli, input="")
    assert r.exit_code == 1
    assert r.stderr == "Aborted!\n"
    assert r.prompts == [
        PromptRecord(
            kind=kind,
            text=text,
            answer=None,
            value=None,
            default=default,
            default_used=False,
            attempts=1,
            errors=[],
            param=None,
            command_path="cli",
            err=False,
            aborted=True,
        )
    ]


# Behaviour 4, 5, 7, 10 (KeyboardInterrupt reported as Abort)
def test_keyboard_interrupt_reported_as_abort(runner):
    @click.command()
    def cli():
        click.prompt("Name")

    r = runner.invoke(cli, input=_InterruptingInput())
    assert r.exit_code == 1
    assert r.stderr == "Aborted!\n"
    (rec,) = r.prompts
    assert rec.text == "Name: "
    assert rec.aborted is True
    assert rec.answer is None
    assert rec.value is None
    assert rec.default_used is False
    assert rec.attempts == 1


# Behaviour 11 (confirm(abort=True) resolving to False), Behaviour 7
@pytest.mark.parametrize(("data", "answer", "used"), [("n\n", "n", False), ("\n", "", True)])
def test_confirm_abort_resolving_false(runner, data, answer, used):
    @click.command()
    def cli():
        click.confirm("Go?", abort=True)
        click.echo("unreachable")

    r = runner.invoke(cli, input=data)
    assert r.exit_code == 1
    assert "unreachable" not in r.output
    assert r.stderr == "Aborted!\n"
    (rec,) = r.prompts
    assert rec.kind == "confirm"
    assert rec.aborted is True
    assert rec.value is False
    assert rec.answer == answer
    assert rec.default is False
    assert rec.default_used is used
    assert rec.attempts == 1


# Behaviour 12 (param is the option's name)
def test_param_is_option_name(runner):
    @click.command()
    @click.option("--user-name", "uname", prompt="User")
    def cli(uname):
        click.prompt("Other")

    r = runner.invoke(cli, input="bo\nx\n")
    assert r.exit_code == 0
    assert [(p.text, p.param) for p in r.prompts] == [
        ("User: ", "uname"),
        ("Other: ", None),
    ]


# Behaviour 13 (command_path None without an active context)
def test_command_path_none_without_active_context(runner):
    class EarlyCommand(click.Command):
        def main(self, *args, **kwargs):
            click.prompt("Early")
            return super().main(*args, **kwargs)

    def callback():
        click.prompt("Late")

    cli = EarlyCommand("cli", callback=callback)
    r = runner.invoke(cli, input="e\nl\n")
    assert r.exit_code == 0
    assert [(p.text, p.command_path, p.value) for p in r.prompts] == [
        ("Early: ", None, "e"),
        ("Late: ", "cli", "l"),
    ]


# Interaction 6; Behaviour 13
def test_group_and_subcommand_command_paths(runner):
    @click.group()
    @click.option("--g", prompt=True)
    def cli(g):
        pass

    @cli.command()
    @click.option("--s", prompt=True)
    def sub(s):
        click.echo(s)

    r = runner.invoke(cli, ["sub"], input="1\n2\n")
    assert r.exit_code == 0
    assert [(p.param, p.command_path, p.value) for p in r.prompts] == [
        ("g", "cli", "1"),
        ("s", "cli sub", "2"),
    ]


# Behaviour 15 (recording only inside invoke, own list per Result)
def test_recording_only_inside_invoke(runner):
    @click.command()
    def cli():
        click.prompt("Name")

    r1 = runner.invoke(cli, input="a\n")
    first = list(r1.prompts)
    assert [p.value for p in first] == ["a"]

    with runner.isolation(input="z\n"):
        assert click.prompt("Outside") == "z"

    r2 = runner.invoke(cli, input="b\n")
    assert r1.prompts == first
    assert len(r1.prompts) == 1
    assert [p.value for p in r2.prompts] == ["b"]
    assert r1.prompts is not r2.prompts


# Interaction 1 (command line, envvar, auto_envvar_prefix produce no record)
@pytest.mark.parametrize(
    ("option_kwargs", "args", "env", "extra", "expected"),
    [
        ({}, ["--name", "cli-value"], None, {}, "cli-value"),
        (
            {"envvar": "PR_TEST_NAME"},
            [],
            {"PR_TEST_NAME": "env-value"},
            {},
            "env-value",
        ),
        (
            {},
            [],
            {"PRAPP_NAME": "auto-value"},
            {"auto_envvar_prefix": "PRAPP"},
            "auto-value",
        ),
    ],
)
def test_no_record_when_value_from_cli_or_env(
    runner, option_kwargs, args, env, extra, expected
):
    @click.command()
    @click.option("--name", prompt=True, **option_kwargs)
    def cli(name):
        click.echo(name)

    r = runner.invoke(cli, args, env=env, **extra)
    assert r.exit_code == 0
    assert r.output == f"{expected}\n"
    assert r.prompts == []


# Interaction 2 (parameter default offered and prompted, source PROMPT)
def test_parameter_default_is_prompted(runner):
    @click.command()
    @click.option("--n", type=int, default=5, prompt=True)
    @click.pass_context
    def cli(ctx, n):
        source = ctx.get_parameter_source("n")
        click.echo(f"{n} {source is ParameterSource.PROMPT}")

    r = runner.invoke(cli, input="\n")
    assert r.exit_code == 0
    assert r.output == "N [5]: \n5 True\n"
    (rec,) = r.prompts
    assert rec.text == "N [5]: "
    assert rec.param == "n"
    assert rec.default == 5
    assert rec.answer == ""
    assert rec.value == 5
    assert rec.default_used is True


# Interaction 3 (prompt_required=False)
@pytest.mark.parametrize(
    ("args", "data", "n_records", "expected"),
    [
        (["--name"], "Al\n", 1, "Al"),
        (["--name=x"], "", 0, "x"),
        (["--name", "x"], "", 0, "x"),
    ],
)
def test_prompt_required_false(runner, args, data, n_records, expected):
    @click.command()
    @click.option("--name", prompt=True, prompt_required=False)
    def cli(name):
        click.echo(name)

    r = runner.invoke(cli, args, input=data)
    assert r.exit_code == 0
    assert r.output.endswith(f"{expected}\n")
    assert len(r.prompts) == n_records
    if n_records:
        assert r.prompts[0].param == "name"
        assert r.prompts[0].text == "Name: "
        assert r.prompts[0].value == "Al"


# Interaction 4 (boolean flag prompt is a confirm)
@pytest.mark.parametrize(
    ("default", "marker", "answer", "value"),
    [
        (True, "[Y/n]", "n", False),
        (False, "[y/N]", "y", True),
        (None, "[y/n]", "y", True),
    ],
)
def test_bool_flag_prompt_record(runner, default, marker, answer, value):
    @click.command()
    @click.option("--force", is_flag=True, default=default, prompt="Force?")
    def cli(force):
        click.echo(repr(force))

    r = runner.invoke(cli, input=f"{answer}\n")
    assert r.exit_code == 0
    (rec,) = r.prompts
    assert rec.kind == "confirm"
    assert rec.text == f"Force? {marker}: "
    assert rec.default is default
    assert isinstance(rec.value, bool)
    assert rec.value is value
    assert rec.param == "force"


# Interaction 5 (eager first, then command-line order, then declaration order)
def test_option_prompt_records_follow_processing_order(runner):
    @click.command()
    @click.option("--a", prompt=True, prompt_required=False)
    @click.option("--b", prompt=True, prompt_required=False)
    @click.option("--c", prompt=True)
    @click.option("--e", prompt=True, is_eager=True)
    def cli(a, b, c, e):
        click.echo(f"{a} {b} {c} {e}")

    r = runner.invoke(cli, ["--b", "--a"], input="1\n2\n3\n4\n")
    assert r.exit_code == 0
    assert [(p.param, p.value) for p in r.prompts] == [
        ("e", "1"),
        ("b", "2"),
        ("a", "3"),
        ("c", "4"),
    ]
    assert r.output.endswith("3 2 4 1\n")


# Existing behaviour guards

def test_guard_prompt_error_output_unchanged(runner):
    @click.command()
    @click.option("--count", type=int, prompt=True)
    def cli(count):
        if click.confirm("Continue?"):
            click.echo(f"count={count}")

    r = runner.invoke(cli, input="abc\n3\nmaybe\ny\n")
    assert r.exit_code == 0
    assert r.output == (
        "Count: abc\n"
        "Error: 'abc' is not a valid integer.\n"
        "Count: 3\n"
        "Continue? [y/N]: maybe\n"
        "Error: invalid input\n"
        "Continue? [y/N]: y\n"
        "count=3\n"
    )


def test_guard_confirmation_mismatch_output_unchanged(runner):
    @click.command()
    @click.option("--pw", prompt=True, confirmation_prompt=True)
    def cli(pw):
        click.echo(pw)

    r = runner.invoke(cli, input="a\nb\nc\nc\n")
    assert r.exit_code == 0
    assert r.output == (
        "Pw: a\n"
        "Repeat for confirmation: b\n"
        "Error: The two entered values do not match.\n"
        "Pw: c\n"
        "Repeat for confirmation: c\n"
        "c\n"
    )


def test_guard_isolation_streams_and_prompt_funcs_restored(runner):
    before_visible = click.termui.visible_prompt_func
    before_hidden = click.termui.hidden_prompt_func
    with runner.isolation(input="x\n") as streams:
        assert isinstance(streams, tuple)
        assert len(streams) == 3
        stdout, stderr, output = streams
        assert click.termui.visible_prompt_func is not before_visible
        assert click.termui.hidden_prompt_func is not before_hidden
        click.echo("out")
        click.echo("err", err=True)
    assert stdout.getvalue() == b"out\n"
    assert stderr.getvalue() == b"err\n"
    assert output.getvalue() == b"out\nerr\n"
    assert click.termui.visible_prompt_func is before_visible
    assert click.termui.hidden_prompt_func is before_hidden


def test_guard_result_positional_construction_and_repr():
    runner = CliRunner()
    ok = Result(runner, b"hi\n", b"", b"hi\n", 42, 0, None, None)
    assert ok.runner is runner
    assert ok.output == "hi\n"
    assert ok.stdout == "hi\n"
    assert ok.stderr == ""
    assert ok.return_value == 42
    assert ok.exit_code == 0
    assert ok.exception is None
    assert ok.exc_info is None
    assert repr(ok) == "<Result okay>"
    err = ValueError("boom")
    bad = Result(runner, b"", b"x\n", b"x\n", None, 1, err)
    assert bad.exception is err
    assert bad.exc_info is None
    assert bad.stderr == "x\n"
    assert repr(bad) == "<Result ValueError('boom')>"


def test_guard_hidden_input_end_of_input(runner):
    @click.command()
    @click.option("--password", prompt=True, hide_input=True)
    def cli(password):
        click.echo(password)

    r = runner.invoke(cli, input="")
    assert r.exit_code == 1
    assert r.output == "Password: \n\nAborted!\n"
    assert r.stderr == "Aborted!\n"


def test_guard_prompt_runs_conversion_and_callback_per_attempt(runner):
    seen = []

    def cb(ctx, param, value):
        seen.append(value)
        if value < 5:
            raise click.BadParameter("too small")
        return value

    @click.command()
    @click.option("--n", type=int, prompt=True, callback=cb)
    @click.pass_context
    def cli(ctx, n):
        click.echo(f"{n} {ctx.get_parameter_source('n').name}")

    r = runner.invoke(cli, input="abc\n3\n7\n")
    assert r.exit_code == 0
    assert r.output == (
        "N: abc\n"
        "Error: 'abc' is not a valid integer.\n"
        "N: 3\n"
        "Error: too small\n"
        "N: 7\n"
        "7 PROMPT\n"
    )
    assert seen[:2] == [3, 7]


def test_guard_envvar_suppresses_prompt(runner):
    @click.command()
    @click.option("--name", prompt=True, envvar="GUARD_PR_NAME")
    @click.pass_context
    def cli(ctx, name):
        source = ctx.get_parameter_source("name")
        click.echo(f"{name} {source.name} {source < ParameterSource.DEFAULT_MAP}")

    r = runner.invoke(
        cli, env={"GUARD_PR_NAME": "Env"}, default_map={"name": "Map"}
    )
    assert r.exit_code == 0
    assert r.output == "Env ENVIRONMENT True\n"


def test_guard_default_map_offered_as_prompt_default(runner):
    @click.command()
    @click.option("--name", prompt=True)
    @click.pass_context
    def cli(ctx, name):
        click.echo(f"{name} {ctx.get_parameter_source('name').name}")

    r = runner.invoke(cli, input="\n", default_map={"name": "Bob"})
    assert r.exit_code == 0
    assert r.output == "Name [Bob]: \nBob PROMPT\n"


def test_guard_prompt_and_confirm_outside_invoke(runner):
    for _ in range(2):
        with runner.isolation(input="Al\ny\n") as (stdout, stderr, output):
            name = click.prompt("Name")
            ok = click.confirm("Ok?")
        assert name == "Al"
        assert ok is True
        assert output.getvalue() == b"Name: Al\nOk? [y/N]: y\n"


def test_guard_hidden_input_error_masked(runner):
    @click.command()
    @click.option("--password", prompt=True, hide_input=True, type=int)
    def cli(password):
        click.echo(f"got {password}")

    r = runner.invoke(cli, input="secret\n42\n")
    assert r.exit_code == 0
    assert r.output == (
        "Password: \n"
        "Error: '***' is not a valid integer.\n"
        "Password: \n"
        "got 42\n"
    )
    assert "secret" not in r.output


def test_guard_info_dict_keys_unchanged():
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
    opt = click.Option(["--name"], prompt=True)
    assert set(opt.to_info_dict()) == option_keys
    cmd = click.Command("cli", params=[opt])
    with click.Context(cmd) as ctx:
        info = ctx.to_info_dict()
    assert set(info) == {
        "command",
        "info_name",
        "allow_extra_args",
        "allow_interspersed_args",
        "ignore_unknown_options",
        "auto_envvar_prefix",
    }
    assert set(info["command"]["params"][0]) == option_keys


def test_guard_signatures_unchanged():
    assert list(inspect.signature(click.prompt).parameters) == [
        "text",
        "default",
        "hide_input",
        "confirmation_prompt",
        "type",
        "value_proc",
        "prompt_suffix",
        "show_default",
        "err",
        "show_choices",
    ]
    assert list(inspect.signature(click.confirm).parameters) == [
        "text",
        "default",
        "abort",
        "prompt_suffix",
        "show_default",
        "err",
    ]
    assert list(inspect.signature(CliRunner.invoke).parameters) == [
        "self",
        "cli",
        "args",
        "input",
        "env",
        "catch_exceptions",
        "color",
        "extra",
    ]
