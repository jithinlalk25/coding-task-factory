# CliRunner.invoke(answers=...): answer prompts by name instead of by stdin line order

## Background

Tests for interactive commands feed prompts through `input="a\nb\n..."`. Each stdin line is consumed in prompt order. Adding, removing or reordering a prompt silently shifts every later answer onto the wrong question. A test also cannot assert that a scripted prompt actually appeared. This feature lets a test answer prompts by name. It also reports answers that were never used, so the test can check that every scripted prompt was shown.

## Public interface

```python
# click.testing
class CliRunner:
    def invoke(
        self,
        cli: Command,
        args: str | Sequence[str] | None = None,
        input: str | bytes | IO[Any] | None = None,
        env: Mapping[str, str | None] | None = None,
        catch_exceptions: bool | None = None,
        color: bool = False,
        *,
        answers: Mapping[str, str | Sequence[str]] | None = None,
        **extra: Any,
    ) -> Result: ...

class Result:
    def __init__(self, runner, stdout_bytes, stderr_bytes, output_bytes,
                 return_value, exit_code, exception, exc_info=None,
                 unused_answers: dict[str, list[str]] | None = None) -> None: ...
    unused_answers: dict[str, list[str]]

# click (also click.termui)
def prompt(text, default=None, hide_input=False, confirmation_prompt=False,
           type=None, value_proc=None, prompt_suffix=": ", show_default=True,
           err=False, show_choices=True, *, name: str | None = None): ...
def confirm(text, default=False, abort=False, prompt_suffix=": ",
            show_default=True, err=False, *, name: str | None = None) -> bool: ...
```

## Behaviour

1. **Format of `answers`.** `answers` maps a prompt name to its answers.
   - A `str` value is one answer.
   - A `list` or `tuple` of `str` is a sequence of answers, used in order.
   - Any other value, or a list/tuple containing a non-`str` item, raises `TypeError` from `invoke` before the command runs.
   - `invoke` does not mutate the mapping or the lists passed in.
   - `answers=None` and `answers={}` behave exactly like omitting it.
2. **Option prompts pass their name.** `click.prompt` and `click.confirm` accept a keyword-only `name`, defaulting to `None`. `Option` prompting passes the option's `Option.name` as `name` in two cases:
   - value prompts, which go through `click.prompt`;
   - boolean-flag prompts, which go through `click.confirm`.
3. **Taking an answer.** While an invocation with `answers` runs, a prompt or confirm whose `name` still has unconsumed answers takes the next answer from that name's list. It does not read stdin.
   - Each answer is used verbatim as the content of one input line.
   - Answers apply only during that `invoke` call.
   - Outside such an invocation, `name` has no effect.
4. **Transcript.** An answered prompt writes exactly what the same text read as a stdin line would write:
   - **visible prompt:** the prompt text, then the answer, then `"\n"`;
   - **hidden prompt (`hide_input=True`):** the prompt text, then `"\n"`. The answer is never written.
   - ANSI stripping of the prompt text follows the existing rules.
5. **Processing of answers.** Answers go through the same conversion, `value_proc`, validation, default handling, confirmation and `abort` logic as stdin input. Whitespace stripping and lowercasing in `confirm` also apply, so `"Y"` and `" yes "` mean yes.
6. **`Result.unused_answers`.** After the invocation, `Result.unused_answers` is a dict containing every name that still has unconsumed answers.
   - Each name maps to a `list` of its remaining answers, in order.
   - Names whose answers were fully consumed, or that were given an empty list, are absent.
   - Without `answers`, the dict is `{}`.
   - It is populated on success, on error exits and on aborts.
7. **`Result` constructor.** `Result(...)` accepts `unused_answers` as an optional final argument. `None` is stored as `{}`.

## Interaction with existing features

1. **Stdin fallback and ordering.** Answers for a name are consumed in list order.
   - A prompt reads the next stdin line exactly as today when any of these holds: its name has no answers left, its name has no entry, or it has `name=None`.
   - Answered prompts consume no stdin. With `answers={'b': 'B'}, input='A\n'`, prompt `a` reads `A` from stdin and prompt `b` gets `B`.
   - When answers are exhausted and stdin is empty, the invocation aborts as today: exit code 1 and `Aborted!` on stderr.
2. **Defaults.** An empty-string answer behaves like an empty input line.
   - If the prompt has a default, including a default from `default_map`, the default is accepted. The parameter source is `ParameterSource.PROMPT`.
   - If the prompt has no default, the empty answer is consumed and discarded. The prompt is shown again and takes the next answer or stdin line.
3. **Validation and errors.** An answer that fails type conversion or the option callback prints the existing `Error: {message}` line. The prompt is then repeated with the next answer.
   - For `hide_input` prompts, the existing masking hides the failing value in that message.
   - For `hide_input` prompts, the answer text never appears in `Result.output`.
   - For `click.confirm` and boolean-flag Option prompts, an unrecognised answer prints `Error: invalid input` and the next answer is taken.
4. **Confirmation prompts.** When `confirmation_prompt` is set, the `Repeat for confirmation` prompt (or the custom confirmation text) belongs to the same name. It consumes the next answer from that name's list.
   - `answers={'password': ['x', 'y']}` prints `Error: The two entered values do not match.`
   - It then prompts again, using any remaining answers or stdin.
5. **Command line, envvar and `default_map` precedence.** An Option whose value came from the command line or an environment variable does not prompt. Its answers stay unconsumed and appear in `Result.unused_answers`.
   - An option with `prompt=...` and `prompt_required=False`, used as a bare flag (`--name` with no value), prompts and consumes `answers[option name]`.
6. **Nested commands.** Answers are keyed by name only and shared across the whole invocation. A group option and a subcommand option with the same parameter name consume successive entries of one list. They are consumed in the order their prompts are shown, group first.
7. **Output stream.** For a prompt with `err=True`, the prompt text and the echoed visible answer go to `Result.stderr`, not `Result.stdout`, exactly as for a stdin-answered `err=True` prompt.

## Examples

```python
import click
from click.testing import CliRunner

runner = CliRunner()

@click.command()
@click.option("--name", prompt="Your name")
@click.option("--age", prompt=True, type=int)
def cli(name, age):
    click.echo(f"{name} is {age}")

r = runner.invoke(cli, answers={"age": ["x", "30"]}, input="Ann\n")
assert r.output == (
    "Your name: Ann\nAge: x\nError: 'x' is not a valid integer.\nAge: 30\nAnn is 30\n"
)
assert r.unused_answers == {}
```

```python
@click.command()
@click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
def login(password):
    click.echo(f"len={len(password)}")

r = runner.invoke(login, answers={"password": ["a", "b", "s3cret", "s3cret"]})
assert r.output == (
    "Password: \nRepeat for confirmation: \n"
    "Error: The two entered values do not match.\n"
    "Password: \nRepeat for confirmation: \nlen=6\n"
)
```

```python
@click.command()
@click.option("--name", prompt=True)
def hello(name):
    click.echo(name)

r = runner.invoke(hello, ["--name", "Bob"], answers={"name": "Alice", "other": ["1", "2"]})
assert r.output == "Bob\n"
assert r.unused_answers == {"name": ["Alice"], "other": ["1", "2"]}
```

```python
@click.command()
def paint():
    color = click.prompt("Color", name="color", err=True)
    if click.confirm("Continue?", name="go"):
        click.echo(color)

r = runner.invoke(paint, answers={"color": "red", "go": ["maybe", "yes"]})
assert r.stderr == "Color: red\n"
assert r.stdout == "Continue? [y/N]: maybe\nError: invalid input\nContinue? [y/N]: yes\nred\n"
```

## Compatibility

1. `termui.visible_prompt_func` and `termui.hidden_prompt_func` are still called with a single positional prompt-text argument. Code that replaces them with `input` or any one-argument function keeps working.
2. Positional calls keep their meaning:
   - `click.prompt(text, default, hide_input, ...)`;
   - `click.confirm(text, default, abort, ...)`.

   `name` is keyword-only and added last.
3. Without `answers`, `CliRunner.invoke` with `input='...'` produces byte-identical output. This includes `Repeat for confirmation` prompts, `Error: invalid input` lines and `Error: The two entered values do not match.` lines.
4. EOF on stdin during a prompt still raises `Abort`, giving exit code 1 and `Aborted!` on stderr. A hidden prompt still emits its newline before aborting.
5. Other keyword extras of `CliRunner.invoke` are still forwarded to `Command.main`. These include `prog_name`, `standalone_mode`, `obj` and `default_map`.
6. `CliRunner.isolation` keeps its signature. It still yields the 3-tuple `(stdout, stderr, output)` and restores `termui.visible_prompt_func` and `termui.hidden_prompt_func` afterwards.
7. `Result` can still be constructed with the existing positional and keyword arguments. `repr(Result)` is unchanged.
8. `Option.to_info_dict()` output is unchanged, with no new keys.
9. Prompts with `err=True` still route the prompt text to stderr by temporarily redirecting stdout to stderr around the prompt function call, as today.
10. Help text, error messages and parameter sources for code that does not pass `answers` are unchanged.
