import copy
import inspect
import io

import pytest

import click
from click import termui
from click.core import ParameterSource
from click.testing import CliRunner
from click.testing import Result


PROMPT_POSITIONAL = [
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
CONFIRM_POSITIONAL = [
    "text",
    "default",
    "abort",
    "prompt_suffix",
    "show_default",
    "err",
]


# Examples (example 1), Interaction 3, Behaviour 6
def test_example_typed_prompt_retry_with_answers(runner):
    @click.command()
    @click.option("--name", prompt="Your name")
    @click.option("--age", prompt=True, type=int)
    def cli(name, age):
        click.echo(f"{name} is {age}")

    r = runner.invoke(cli, answers={"age": ["x", "30"]}, input="Ann\n")
    assert r.exit_code == 0
    assert r.output == (
        "Your name: Ann\nAge: x\nError: 'x' is not a valid integer.\nAge: 30\nAnn is 30\n"
    )
    assert r.unused_answers == {}


# Examples (example 2), Behaviour 4, Interaction 4
def test_example_hidden_confirmation_with_answers(runner):
    @click.command()
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def login(password):
        click.echo(f"len={len(password)}")

    r = runner.invoke(login, answers={"password": ["a", "b", "s3cret", "s3cret"]})
    assert r.exit_code == 0
    assert r.output == (
        "Password: \nRepeat for confirmation: \n"
        "Error: The two entered values do not match.\n"
        "Password: \nRepeat for confirmation: \nlen=6\n"
    )
    assert "s3cret" not in r.output
    assert r.unused_answers == {}


# Examples (example 3), Interaction 5, Behaviour 6
def test_example_commandline_value_leaves_answers_unused(runner):
    @click.command()
    @click.option("--name", prompt=True)
    def hello(name):
        click.echo(name)

    r = runner.invoke(
        hello, ["--name", "Bob"], answers={"name": "Alice", "other": ["1", "2"]}
    )
    assert r.exit_code == 0
    assert r.output == "Bob\n"
    assert r.unused_answers == {"name": ["Alice"], "other": ["1", "2"]}


# Examples (example 4), Interaction 3, Interaction 7
def test_example_err_prompt_and_confirm_invalid(runner):
    @click.command()
    def paint():
        color = click.prompt("Color", name="color", err=True)
        if click.confirm("Continue?", name="go"):
            click.echo(color)

    r = runner.invoke(paint, answers={"color": "red", "go": ["maybe", "yes"]})
    assert r.exit_code == 0
    assert r.stderr == "Color: red\n"
    assert r.stdout == (
        "Continue? [y/N]: maybe\nError: invalid input\nContinue? [y/N]: yes\nred\n"
    )
    assert r.unused_answers == {}


# Behaviour 1 (str is one answer, list/tuple is a sequence)
@pytest.mark.parametrize("value", ["hi", ["hi"], ("hi",)])
def test_single_answer_forms(runner, value):
    @click.command()
    def cli():
        click.echo(click.prompt("Word", name="word"))

    r = runner.invoke(cli, answers={"word": value})
    assert r.exit_code == 0
    assert r.output == "Word: hi\nhi\n"
    assert r.unused_answers == {}


# Behaviour 1 (sequence used in order), Interaction 1 (list order)
@pytest.mark.parametrize("seq_type", [list, tuple])
def test_sequence_answers_used_in_order(runner, seq_type):
    @click.command()
    def cli():
        a = click.prompt("First", name="w")
        b = click.prompt("Second", name="w")
        click.echo(f"{a},{b}")

    r = runner.invoke(cli, answers={"w": seq_type(["one", "two"])})
    assert r.exit_code == 0
    assert r.output == "First: one\nSecond: two\none,two\n"
    assert r.unused_answers == {}


# Behaviour 1 (invalid values raise TypeError before the command runs)
@pytest.mark.parametrize(
    "value",
    [5, None, b"x", {"a"}, {"a": "b"}, ["a", 1], ("a", None), [["a"]]],
)
def test_invalid_answer_values_raise_type_error(runner, value):
    ran = []

    @click.command()
    def cli():
        ran.append(True)

    with pytest.raises(TypeError):
        runner.invoke(cli, answers={"x": value})
    assert ran == []


# Behaviour 1 (mapping and lists are not mutated), Behaviour 6
def test_answers_not_mutated(runner):
    @click.command()
    def cli():
        click.echo(click.prompt("A", name="a"))

    list_a = ["1", "2"]
    answers = {"a": list_a, "b": "x"}
    snapshot = copy.deepcopy(answers)
    r = runner.invoke(cli, answers=answers)
    assert r.exit_code == 0
    assert r.output == "A: 1\n1\n"
    assert answers == snapshot
    assert answers["a"] is list_a
    assert list_a == ["1", "2"]
    assert r.unused_answers == {"a": ["2"], "b": ["x"]}


# Behaviour 1 (answers=None and answers={} behave like omitting), Behaviour 6
@pytest.mark.parametrize("answers", [None, {}])
def test_none_or_empty_answers_like_omitted(runner, answers):
    @click.command()
    @click.option("--name", prompt=True)
    def cli(name):
        ok = click.confirm("Go?", name="go")
        click.echo(f"{name} {ok}")

    base = runner.invoke(cli, input="Bob\nmaybe\ny\n")
    r = runner.invoke(cli, input="Bob\nmaybe\ny\n", answers=answers)
    assert r.exit_code == base.exit_code == 0
    assert r.output == base.output
    assert r.stdout == base.stdout
    assert r.stderr == base.stderr
    assert r.unused_answers == {}


# Behaviour 2 (name is keyword-only, defaults to None, added last); Compatibility 2
@pytest.mark.parametrize(
    "func, positional",
    [
        (click.prompt, PROMPT_POSITIONAL),
        (click.confirm, CONFIRM_POSITIONAL),
        (termui.prompt, PROMPT_POSITIONAL),
        (termui.confirm, CONFIRM_POSITIONAL),
    ],
)
def test_name_is_keyword_only_and_last(func, positional):
    params = list(inspect.signature(func).parameters.values())
    assert [p.name for p in params] == [*positional, "name"]
    assert params[-1].kind is inspect.Parameter.KEYWORD_ONLY
    assert params[-1].default is None


# Behaviour 2 (Option value prompts pass Option.name)
def test_option_value_prompt_uses_option_name(runner):
    @click.command()
    @click.option("--user", "login_name", prompt="User")
    @click.option("--full-name", prompt="Full name")
    def cli(login_name, full_name):
        click.echo(f"{login_name}|{full_name}")

    r = runner.invoke(cli, answers={"login_name": "root", "full_name": "Ann Lee"})
    assert r.exit_code == 0
    assert r.output == "User: root\nFull name: Ann Lee\nroot|Ann Lee\n"
    assert r.unused_answers == {}


# Behaviour 2 (boolean-flag prompts go through confirm with Option.name)
@pytest.mark.parametrize("answer, expected", [("y", "True"), ("n", "False")])
def test_bool_flag_prompt_uses_option_name(runner, answer, expected):
    @click.command()
    @click.option("--force/--no-force", prompt="Force?")
    def cli(force):
        click.echo(repr(force))

    r = runner.invoke(cli, answers={"force": answer})
    assert r.exit_code == 0
    assert r.output == f"Force? [y/N]: {answer}\n{expected}\n"
    assert r.unused_answers == {}


# Behaviour 3 (answers used verbatim as an input line)
def test_answer_used_verbatim(runner):
    @click.command()
    def cli():
        click.echo(repr(click.prompt("Text", name="t")))

    r = runner.invoke(cli, answers={"t": "  spaced  "})
    assert r.exit_code == 0
    assert r.output == "Text:   spaced  \n'  spaced  '\n"


# Behaviour 3 (answers apply only during that invoke call)
def test_answers_apply_only_during_invoke(runner):
    @click.command()
    def cli():
        click.echo(click.prompt("A", name="a"))

    r1 = runner.invoke(cli, answers={"a": ["1", "2"]})
    assert r1.output == "A: 1\n1\n"
    assert r1.unused_answers == {"a": ["2"]}

    r2 = runner.invoke(cli, input="X\n")
    assert r2.exit_code == 0
    assert r2.output == "A: X\nX\n"
    assert r2.unused_answers == {}


# Behaviour 3 (outside an invocation with answers, name has no effect)
def test_name_without_answers_reads_stdin(runner):
    with runner.isolation(input="Z\ny\n"):
        value = click.prompt("A", name="a")
        ok = click.confirm("Go?", name="go")
    assert value == "Z"
    assert ok is True


# Behaviour 4 (ANSI stripping of prompt text follows existing rules)
@pytest.mark.parametrize("color", [False, True])
def test_ansi_prompt_text_matches_stdin(runner, color):
    @click.command()
    def cli():
        click.echo(click.prompt(click.style("Name", fg="red"), name="name"))

    base = runner.invoke(cli, input="bob\n", color=color)
    r = runner.invoke(cli, answers={"name": "bob"}, color=color)
    assert r.exit_code == 0
    assert r.output == base.output
    if color:
        assert "\x1b[31mName\x1b[0m: bob\n" in r.output
    else:
        assert r.output == "Name: bob\nbob\n"


# Behaviour 5 (value_proc applies to answers)
def test_value_proc_applies_to_answer(runner):
    @click.command()
    def cli():
        click.echo(click.prompt("Word", name="w", value_proc=lambda s: s.upper()))

    r = runner.invoke(cli, answers={"w": "abc"})
    assert r.exit_code == 0
    assert r.output == "Word: abc\nABC\n"


# Behaviour 5 (confirm strips whitespace and lowercases)
@pytest.mark.parametrize("answer", ["Y", " yes ", "YES"])
def test_confirm_answer_normalised(runner, answer):
    @click.command()
    def cli():
        click.echo(repr(click.confirm("Go?", name="go")))

    r = runner.invoke(cli, answers={"go": answer})
    assert r.exit_code == 0
    assert r.output == f"Go? [y/N]: {answer}\nTrue\n"


# Behaviour 5 (confirm default handling with empty answer)
def test_confirm_empty_answer_uses_default(runner):
    @click.command()
    def cli():
        click.echo(repr(click.confirm("Go?", default=True, name="go")))

    r = runner.invoke(cli, answers={"go": ""})
    assert r.exit_code == 0
    assert r.output == "Go? [Y/n]: \nTrue\n"
    assert r.unused_answers == {}


# Behaviour 5 (abort logic), Behaviour 6 (populated on aborts)
def test_confirm_abort_with_answer(runner):
    @click.command()
    def cli():
        click.confirm("Sure?", abort=True, name="sure")
        click.echo("continued")

    r = runner.invoke(cli, answers={"sure": "n", "later": ["x"]})
    assert r.exit_code == 1
    assert r.stdout == "Sure? [y/N]: n\n"
    assert "Aborted!" in r.stderr
    assert "continued" not in r.output
    assert r.unused_answers == {"later": ["x"]}


# Behaviour 6 (populated on error exits)
def test_unused_answers_on_error_exit(runner):
    @click.command()
    def cli():
        click.prompt("A", name="a")
        raise click.ClickException("boom")

    r = runner.invoke(cli, answers={"a": ["1", "2"]})
    assert r.exit_code == 1
    assert "Error: boom" in r.stderr
    assert r.unused_answers == {"a": ["2"]}


# Behaviour 6 (lists, order, consumed and empty names absent, {} without answers)
def test_unused_answers_shape(runner):
    @click.command()
    def cli():
        click.echo(click.prompt("A", name="a"))
        click.echo(click.prompt("E", name="e"))

    r = runner.invoke(
        cli,
        answers={"a": "1", "e": [], "t": ("x", "y", "z")},
        input="S\n",
    )
    assert r.exit_code == 0
    assert r.output == "A: 1\n1\nE: S\nS\n"
    assert r.unused_answers == {"t": ["x", "y", "z"]}
    assert isinstance(r.unused_answers, dict)
    assert isinstance(r.unused_answers["t"], list)

    r2 = runner.invoke(cli, input="p\nq\n")
    assert r2.unused_answers == {}


# Behaviour 7 (Result accepts unused_answers as optional final argument)
def test_result_constructor_unused_answers(runner):
    r1 = Result(runner, b"", b"", b"", None, 0, None)
    assert r1.unused_answers == {}
    r2 = Result(runner, b"", b"", b"", None, 0, None, None, None)
    assert r2.unused_answers == {}
    r3 = Result(runner, b"", b"", b"", None, 0, None, None, {"a": ["x"]})
    assert r3.unused_answers == {"a": ["x"]}
    r4 = Result(
        runner=runner,
        stdout_bytes=b"",
        stderr_bytes=b"",
        output_bytes=b"",
        return_value=None,
        exit_code=0,
        exception=None,
        unused_answers={"b": ["y", "z"]},
    )
    assert r4.unused_answers == {"b": ["y", "z"]}


# Interaction 1 (answered prompts consume no stdin)
def test_answered_prompts_consume_no_stdin(runner):
    @click.command()
    @click.option("--a", prompt="A")
    @click.option("--b", prompt="B")
    def cli(a, b):
        click.echo(f"{a}{b}")

    r = runner.invoke(cli, answers={"b": "B"}, input="A\n")
    assert r.exit_code == 0
    assert r.output == "A: A\nB: B\nAB\n"
    assert r.unused_answers == {}


# Interaction 1 (fallback to stdin: exhausted, no entry, name=None)
def test_stdin_fallback(runner):
    @click.command()
    def cli():
        x = click.prompt("X", name="x")
        y = click.prompt("Y", name="nope")
        z = click.prompt("Z")
        w = click.prompt("W", name="x")
        click.echo(x + y + z + w)

    r = runner.invoke(cli, answers={"x": "1"}, input="2\n3\n4\n")
    assert r.exit_code == 0
    assert r.output == "X: 1\nY: 2\nZ: 3\nW: 4\n1234\n"
    assert r.unused_answers == {}


# Interaction 1 (exhausted answers and empty stdin abort)
def test_exhausted_answers_and_empty_stdin_abort(runner):
    @click.command()
    def cli():
        click.prompt("A", name="a")
        click.prompt("A", name="a")
        click.echo("done")

    r = runner.invoke(cli, answers={"a": "1"})
    assert r.exit_code == 1
    assert "Aborted!" in r.stderr
    assert "done" not in r.output
    assert r.output.startswith("A: 1\n")
    assert r.unused_answers == {}


# Interaction 2 (empty answer accepts default incl. default_map; source PROMPT)
@pytest.mark.parametrize(
    "opt_kwargs, invoke_kwargs, expected",
    [
        ({"default": "dflt"}, {}, "dflt"),
        ({}, {"default_map": {"n": "fromdm"}}, "fromdm"),
    ],
)
def test_empty_answer_accepts_default(runner, opt_kwargs, invoke_kwargs, expected):
    @click.command()
    @click.option("--n", prompt=True, **opt_kwargs)
    @click.pass_context
    def cli(ctx, n):
        source = ctx.get_parameter_source("n")
        assert source is ParameterSource.PROMPT
        click.echo(f"{n} {source.name}")

    r = runner.invoke(cli, answers={"n": ""}, **invoke_kwargs)
    assert r.exit_code == 0, r.output
    assert r.output == f"N [{expected}]: \n{expected} PROMPT\n"
    assert r.unused_answers == {}


# Interaction 2 (empty answer without default is discarded and prompt repeats)
def test_empty_answer_without_default_reprompts(runner):
    @click.command()
    @click.option("--n", prompt=True)
    def cli(n):
        click.echo(n)

    r = runner.invoke(cli, answers={"n": ["", "x"]})
    assert r.exit_code == 0
    assert r.output == "N: \nN: x\nx\n"
    assert r.unused_answers == {}

    r2 = runner.invoke(cli, answers={"n": ""}, input="y\n")
    assert r2.exit_code == 0
    assert r2.output == "N: \nN: y\ny\n"
    assert r2.unused_answers == {}


# Interaction 3 (option callback failure prints Error and takes next answer)
def test_callback_failure_retries_with_next_answer(runner):
    def check(ctx, param, value):
        if value != "ok":
            raise click.BadParameter("must be ok")
        return value

    @click.command()
    @click.option("--word", prompt=True, callback=check)
    def cli(word):
        click.echo(word)

    r = runner.invoke(cli, answers={"word": ["bad", "ok"]})
    assert r.exit_code == 0
    assert r.output == "Word: bad\nError: must be ok\nWord: ok\nok\n"


# Interaction 3 (hide_input masking of failing values; answer never in output)
def test_hidden_conversion_error_is_masked(runner):
    @click.command()
    @click.option("--pin", prompt=True, hide_input=True, type=int)
    def cli(pin):
        click.echo(pin * 2)

    r = runner.invoke(cli, answers={"pin": ["abc", "5"]})
    assert r.exit_code == 0
    assert r.output == "Pin: \nError: '***' is not a valid integer.\nPin: \n10\n"
    assert "abc" not in r.output


# Interaction 3 (hide_input masking for callback errors)
def test_hidden_callback_error_is_masked(runner):
    def check(ctx, param, value):
        if value != "fine":
            raise click.BadParameter(f"{value} is wrong")
        return value

    @click.command()
    @click.option("--secret", prompt=True, hide_input=True, callback=check)
    def cli(secret):
        click.echo(f"len={len(secret)}")

    r = runner.invoke(cli, answers={"secret": ["topsecret", "fine"]})
    assert r.exit_code == 0
    assert r.output == "Secret: \nError: '***' is wrong\nSecret: \nlen=4\n"
    assert "topsecret" not in r.output
    assert "fine" not in r.output


# Interaction 3 (boolean-flag Option prompt with unrecognised answer)
def test_bool_flag_invalid_answer(runner):
    @click.command()
    @click.option("--force/--no-force", prompt="Force?")
    def cli(force):
        click.echo(repr(force))

    r = runner.invoke(cli, answers={"force": ["maybe", "n"]})
    assert r.exit_code == 0
    assert r.output == (
        "Force? [y/N]: maybe\nError: invalid input\nForce? [y/N]: n\nFalse\n"
    )


# Interaction 4 (mismatch then remaining prompts fall back to stdin)
def test_confirmation_mismatch_then_stdin(runner):
    @click.command()
    @click.option("--password", prompt=True, confirmation_prompt=True)
    def cli(password):
        click.echo(password)

    r = runner.invoke(cli, answers={"password": ["x", "y"]}, input="z\nz\n")
    assert r.exit_code == 0
    assert r.output == (
        "Password: x\nRepeat for confirmation: y\n"
        "Error: The two entered values do not match.\n"
        "Password: z\nRepeat for confirmation: z\nz\n"
    )
    assert r.unused_answers == {}


# Interaction 4 (custom confirmation text consumes from the same name)
def test_custom_confirmation_text(runner):
    @click.command()
    @click.option("--code", prompt=True, confirmation_prompt="Again")
    def cli(code):
        click.echo(code)

    r = runner.invoke(cli, answers={"code": ["1", "1", "extra"]})
    assert r.exit_code == 0
    assert r.output == "Code: 1\nAgain: 1\n1\n"
    assert r.unused_answers == {"code": ["extra"]}


# Interaction 5 (envvar value does not prompt; answers stay unused)
def test_envvar_value_leaves_answers_unused(runner):
    @click.command()
    @click.option("--name", prompt=True, envvar="HELLO_NAME_TEST")
    def cli(name):
        click.echo(name)

    r = runner.invoke(cli, answers={"name": "Alice"}, env={"HELLO_NAME_TEST": "Env"})
    assert r.exit_code == 0
    assert r.output == "Env\n"
    assert r.unused_answers == {"name": ["Alice"]}


# Interaction 5 (prompt_required=False used as bare flag prompts)
def test_prompt_required_false_bare_flag(runner):
    @click.command()
    @click.option("--name", prompt=True, prompt_required=False)
    def cli(name):
        click.echo(repr(name))

    r = runner.invoke(cli, ["--name"], answers={"name": "Zed"})
    assert r.exit_code == 0
    assert r.output == "Name: Zed\n'Zed'\n"
    assert r.unused_answers == {}

    r2 = runner.invoke(cli, [], answers={"name": "Zed"})
    assert r2.exit_code == 0
    assert r2.output == "None\n"
    assert r2.unused_answers == {"name": ["Zed"]}


# Interaction 6 (nested commands share one list, group first)
def test_nested_commands_share_answers(runner):
    @click.group()
    @click.option("--name", prompt="Name")
    def grp(name):
        click.echo(f"group {name}")

    @grp.command()
    @click.option("--name", prompt="Name")
    def sub(name):
        click.echo(f"sub {name}")

    r = runner.invoke(grp, ["sub"], answers={"name": ["g", "s"]})
    assert r.exit_code == 0
    assert r.output == "Name: g\ngroup g\nName: s\nsub s\n"
    assert r.unused_answers == {}


# Interaction 7 (err=True prompt and echoed answer go to stderr like stdin)
def test_err_prompt_matches_stdin(runner):
    @click.command()
    def cli():
        click.echo(click.prompt("Color", name="color", err=True))

    base = runner.invoke(cli, input="red\n")
    r = runner.invoke(cli, answers={"color": "red"})
    assert r.exit_code == 0
    assert r.stderr == base.stderr == "Color: red\n"
    assert r.stdout == base.stdout == "red\n"


# Existing behaviour guards


def test_guard_visible_prompt_func_single_arg(monkeypatch):
    calls = []

    def fake(text):
        calls.append(text)
        return "hello"

    monkeypatch.setattr(termui, "visible_prompt_func", fake)
    assert click.prompt("X") == "hello"
    assert calls == ["X: "]

    def fake_yes(text):
        return "y"

    monkeypatch.setattr(termui, "visible_prompt_func", fake_yes)
    assert click.confirm("Go?") is True


def test_guard_hidden_prompt_func_single_arg(monkeypatch):
    calls = []

    def fake(text):
        calls.append(text)
        return "pw"

    monkeypatch.setattr(termui, "hidden_prompt_func", fake)
    assert click.prompt("P", hide_input=True) == "pw"
    assert calls == ["P: "]


def test_guard_prompt_positional_args(runner):
    @click.command()
    def cli():
        v = click.prompt("Value", "dflt")
        p = click.prompt("Pw", None, True)
        click.echo(f"{v} {p}")

    r = runner.invoke(cli, input="\nabc\n")
    assert r.exit_code == 0
    assert r.output == "Value [dflt]: \nPw: \ndflt abc\n"


def test_guard_confirm_positional_args(runner):
    @click.command()
    def cli():
        click.confirm("Go", True, True)
        click.echo("after")

    r = runner.invoke(cli, input="n\n")
    assert r.exit_code == 1
    assert r.stdout == "Go [Y/n]: n\n"
    assert r.stderr == "Aborted!\n"

    r2 = runner.invoke(cli, input="\n")
    assert r2.exit_code == 0
    assert r2.output == "Go [Y/n]: \nafter\n"


def test_guard_stdin_confirmation_mismatch_output(runner):
    @click.command()
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def login(password):
        click.echo(f"len={len(password)}")

    r = runner.invoke(login, input="a\nb\nc\nc\n")
    assert r.exit_code == 0
    assert r.output == (
        "Password: \nRepeat for confirmation: \n"
        "Error: The two entered values do not match.\n"
        "Password: \nRepeat for confirmation: \nlen=1\n"
    )


def test_guard_stdin_invalid_confirm_and_int_output(runner):
    @click.command()
    @click.option("--name", prompt="Your name")
    @click.option("--age", prompt=True, type=int)
    def cli(name, age):
        if click.confirm("Continue?"):
            click.echo(f"{name} is {age}")

    r = runner.invoke(cli, input="Ann\nx\n30\nmaybe\ny\n")
    assert r.exit_code == 0
    assert r.output == (
        "Your name: Ann\nAge: x\nError: 'x' is not a valid integer.\nAge: 30\n"
        "Continue? [y/N]: maybe\nError: invalid input\nContinue? [y/N]: y\n"
        "Ann is 30\n"
    )


def test_guard_eof_visible_prompt_aborts(runner):
    @click.command()
    @click.option("--name", prompt=True)
    def cli(name):
        click.echo(name)

    r = runner.invoke(cli)
    assert r.exit_code == 1
    assert r.stdout == "Name: "
    assert r.stderr == "Aborted!\n"

    r2 = runner.invoke(cli, standalone_mode=False)
    assert r2.exit_code == 1
    assert isinstance(r2.exception, click.Abort)


def test_guard_eof_hidden_prompt_newline(runner):
    @click.command()
    @click.option("--password", prompt=True, hide_input=True)
    def cli(password):
        click.echo(password)

    r = runner.invoke(cli)
    assert r.exit_code == 1
    assert r.stdout == "Password: \n\n"
    assert r.stderr == "Aborted!\n"


def test_guard_invoke_extras_forwarded(runner):
    @click.command()
    @click.option("--name")
    @click.pass_context
    def cli(ctx, name):
        click.echo(f"{ctx.obj} {name} {ctx.info_name}")
        return 42

    r = runner.invoke(
        cli,
        obj="O",
        default_map={"name": "dm"},
        prog_name="prog",
        standalone_mode=False,
    )
    assert r.exit_code == 0
    assert r.return_value == 42
    assert r.output == "O dm prog\n"

    r2 = runner.invoke(cli, ["--bad"], prog_name="myprog")
    assert r2.exit_code == 2
    assert "Usage: myprog [OPTIONS]" in r2.output


def test_guard_isolation_tuple_and_restore(runner):
    before_visible = termui.visible_prompt_func
    before_hidden = termui.hidden_prompt_func
    with runner.isolation(input="x\n", env=None, color=False) as streams:
        assert isinstance(streams, tuple)
        assert len(streams) == 3
        for stream in streams:
            assert isinstance(stream, io.BytesIO)
        assert click.prompt("Q") == "x"
    assert termui.visible_prompt_func is before_visible
    assert termui.hidden_prompt_func is before_hidden


def test_guard_result_constructor_and_repr(runner):
    r = Result(runner, b"out", b"err", b"outerr", None, 0, None)
    assert r.stdout == "out"
    assert r.stderr == "err"
    assert r.output == "outerr"
    assert r.exc_info is None
    assert repr(r) == "<Result okay>"

    exc = ValueError("x")
    r2 = Result(
        runner=runner,
        stdout_bytes=b"",
        stderr_bytes=b"",
        output_bytes=b"",
        return_value=7,
        exit_code=1,
        exception=exc,
        exc_info=None,
    )
    assert r2.return_value == 7
    assert r2.exit_code == 1
    assert repr(r2) == "<Result ValueError('x')>"


def test_guard_option_info_dict_keys():
    opt = click.Option(["--name"], prompt=True)
    info = opt.to_info_dict()
    assert set(info) == {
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
    assert info["prompt"] == "Name"


def test_guard_err_prompt_routes_to_stderr(runner):
    @click.command()
    def cli():
        v = click.prompt("Color", err=True)
        ok = click.confirm("Sure?", err=True)
        click.echo(f"{v} {ok}")

    r = runner.invoke(cli, input="red\nmaybe\ny\n")
    assert r.exit_code == 0
    assert r.stderr == (
        "Color: red\nSure? [y/N]: maybe\nError: invalid input\nSure? [y/N]: y\n"
    )
    assert r.stdout == "red True\n"


def test_guard_default_runner_construction():
    runner = CliRunner()

    @click.command()
    def cli():
        click.echo("hi")

    r = runner.invoke(cli)
    assert r.exit_code == 0
    assert r.output == "hi\n"
    assert repr(r) == "<Result okay>"
