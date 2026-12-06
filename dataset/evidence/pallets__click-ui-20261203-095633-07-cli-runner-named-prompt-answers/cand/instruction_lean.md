# Answer CliRunner prompts by name instead of stdin order

Testing interactive commands with `input="a\nb\n..."` is fragile: adding, removing or reordering a prompt silently shifts every later answer onto the wrong question. I'd like `CliRunner.invoke` to accept answers keyed by prompt name. I'd also like the result to report any answers that were never used, so a test can check that every scripted prompt was actually shown.

## Interface

```python
from click.testing import CliRunner, Result

CliRunner().invoke(cli, args=None, input=None, env=None, catch_exceptions=None,
                   color=False, *, answers: Mapping[str, str | Sequence[str]] | None = None,
                   **extra)

Result(runner, stdout_bytes, stderr_bytes, output_bytes, return_value,
       exit_code, exception, exc_info=None, unused_answers=None)
Result.unused_answers: dict[str, list[str]]

# click.prompt / click.confirm (and termui.prompt / termui.confirm) gain a
# keyword-only last parameter: name: str | None = None
```

## Rules

| Situation | Required behaviour |
|---|---|
| `answers` value is `str` | One answer. |
| Value is `list` or `tuple` of `str` | Answers are used in order. |
| Any other value (`5`, `None`, bytes, set, dict, a non-`str` item, a nested list) | `invoke` raises `TypeError` before the command runs. |
| Mapping or lists passed in | Not mutated. |
| `answers=None` or `{}` | Identical to omitting the argument. |
| Option value prompt or boolean-flag prompt (`--force/--no-force`) | Uses the option's `Option.name` as the prompt name (e.g. `"login_name"`, `"full_name"`). |
| Prompt whose name has answers left | Takes the next answer verbatim as one input line and reads no stdin. |
| Name exhausted, name has no entry, or `name=None` | Reads stdin exactly as today. |
| Answers exhausted and stdin empty | Aborts: exit code 1 and `Aborted!` on stderr. |
| Transcript for a visible prompt | Prompt text + answer + `"\n"`, the same as stdin input. ANSI and `color` handling is unchanged. |
| Transcript for a `hide_input` prompt | Prompt text + `"\n"`. The answer never appears in output. |
| Processing of answers | Answers go through the same conversion, `value_proc`, validation, defaults and `abort` handling as stdin input. `confirm` still strips and lowercases, so `"Y"` and `" yes "` are yes. |
| Empty-string answer when a default exists (including from `default_map`) | The default is accepted, and the parameter source is `ParameterSource.PROMPT`. |
| Empty-string answer with no default | The answer is consumed and the prompt is shown again. |
| Conversion or callback failure | Prints `Error: {message}`, then re-prompts with the next answer. For hidden prompts the value is masked as `'***'`. |
| Unrecognised `confirm` or bool-flag answer | Prints `Error: invalid input`, then takes the next answer. |
| `confirmation_prompt` (`Repeat for confirmation` or custom text) | Consumes the next answer for the same name. On mismatch, prints `Error: The two entered values do not match.` and re-prompts. |
| Value given on the command line or via an envvar | No prompt is shown, and the answers stay unused. |
| `prompt_required=False` option used as a bare `--name` | Prompts and consumes `answers["name"]`. |
| Group and subcommand options with the same name | They share one list, consumed in prompt order with the group first. |
| `err=True` prompt | The prompt and the echoed answer go to `Result.stderr`. |
| `Result.unused_answers` | A dict mapping each name to a list of its remaining answers, in order. Fully consumed names and empty lists are absent. It is `{}` without answers. It is populated on success, on error exits and on aborts. |
| `Result(...)` with no `unused_answers` or with `None` | `unused_answers == {}`. |
| `name` used outside an invoke with `answers`, or in a later invoke | Has no effect. |
| Compatibility | `termui.visible_prompt_func` and `termui.hidden_prompt_func` are still called with one argument. Positional `prompt` and `confirm` calls keep their meaning. Output with only `input` is byte-identical. EOF still raises `Abort`, and a hidden prompt still emits its newline first. Extras (`prog_name`, `standalone_mode`, `obj`, `default_map`) are still forwarded. `isolation` still yields 3 `BytesIO` objects and restores the prompt functions. `repr(Result)` and `Option.to_info_dict()` keys are unchanged. |

## Example

```python
@click.command()
@click.option("--name", prompt="Your name")
@click.option("--age", prompt=True, type=int)
def cli(name, age):
    click.echo(f"{name} is {age}")

r = runner.invoke(cli, answers={"age": ["x", "30"]}, input="Ann\n")
assert r.output == ("Your name: Ann\nAge: x\nError: 'x' is not a valid integer.\n"
                    "Age: 30\nAnn is 30\n")
assert r.unused_answers == {}
```
