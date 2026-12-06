# Record prompts and confirmations in `CliRunner` results

## Background

Tests for interactive commands can only check `result.output`, which mixes prompt text, echoed input, validation errors and normal output in one string. It is hard to check which prompts were shown, what defaults were offered, how many retries happened, or which option triggered a prompt. This feature makes `CliRunner.invoke` record every `click.prompt` and `click.confirm` call made during an invocation. The records are exposed as structured `PromptRecord` objects on `Result.prompts`.

## Public interface

`PromptRecord` is importable from `click.testing`:

```python
@dataclasses.dataclass
class PromptRecord:
    kind: str                       # "prompt" or "confirm"
    text: str
    answer: str | None = None
    value: t.Any = None
    default: t.Any = None
    default_used: bool = False
    attempts: int = 0
    errors: list[str] = dataclasses.field(default_factory=list)
    param: str | None = None
    command_path: str | None = None
    err: bool = False
    aborted: bool = False

class Result:
    prompts: list[PromptRecord]

    def __init__(self, runner, stdout_bytes, stderr_bytes, output_bytes,
                 return_value, exit_code, exception, exc_info=None,
                 *, prompts: list[PromptRecord] | None = None) -> None: ...
```

`PromptRecord` is a regular dataclass, so instances compare equal field by field. When `Result` is given `prompts=None` (the default), `Result.prompts` is a new empty list.

## Behaviour

1. `CliRunner.invoke` creates one `PromptRecord` for each call to `click.prompt` and `click.confirm` made during the invocation. The same applies to `click.termui.prompt` and `click.termui.confirm`. Calls in command callbacks, parameter callbacks, result callbacks and Click's own option prompting are all recorded.
   - Records are stored in `Result.prompts` in the order the prompts were first shown.
   - If a prompt is issued while another prompt is still running (for example from a parameter callback that runs during the conversion of an option prompt), the outer prompt's record comes first.
   - `Result.prompts` is filled even when the invocation ends with an exception or a non-zero exit code.
2. `kind` is `"prompt"` for `prompt` and `"confirm"` for `confirm`.
3. `text` is the full prompt string written for the first attempt. It includes choices, the default preview and the suffix, for example `"Name [Bob]: "` or `"Continue? [y/N]: "`.
   - It does not include the input echo or the newline written after hidden prompts.
   - ANSI codes are stripped exactly when they are stripped from the output. With `invoke(color=False)`, styling is removed. With `color=True`, it is kept.
   - `text` is always a substring of `result.output`, and of `result.stderr` when `err=True`.
4. `answer` is the raw line read for the last read of the main prompt, without its line ending.
   - For confirm, it is not lowercased or stripped.
   - It is `""` when the user entered nothing.
   - It is `None` when `hide_input=True`.
   - It is `None` when the prompt ended because reading failed (end of input or interrupt).
5. `value` is the value returned by the call. It is `None` when the call raised, except in the case covered by rule 11.
6. `default` is the `default` argument the prompt or confirm call received. This is `None` for `prompt` when no default was given, and `False` for a bare `confirm(...)`.
7. `default_used` is `True` when the last answer read for the main prompt was empty (for confirm: empty after stripping) and `default` was substituted. Otherwise it is `False`. It is always `False` when reading failed.
8. `attempts` is the number of times the main prompt text was shown and a read was attempted.
   - It includes empty re-reads when there is no default.
   - It includes a read that hits end of input.
   - Reads of the confirmation prompt (`Repeat for confirmation` or a custom string) are not counted.
9. `errors` lists, in order, every error message echoed between attempts, without the `"Error: "` prefix. For every entry, `"Error: " + entry` appears as a line in the captured output.
   - A rejected conversion appends the conversion error's message, for example `"'abc' is not a valid integer."`.
   - An invalid confirm answer appends `"invalid input"`.
   - A confirmation mismatch appends `"The two entered values do not match."`.
   - With `hide_input=True`, entries are the masked messages that were echoed, for example `"'***' is not a valid integer."`.
10. `aborted` is `True` when the call ended by raising `click.Abort`. End of input and `KeyboardInterrupt` are reported as `Abort`. Any other exception leaves `aborted=False`, but the record is still included.
11. A call to `confirm(abort=True)` that resolves to `False` produces `aborted=True`, `value=False` and the answer that was read.
12. `param` is the option's `name` for the prompt Click issues for an `Option(prompt=...)`. It is `None` for every other call, including prompts made from inside that option's callback.
13. `command_path` is `Context.command_path` of the context that is current when the prompt is shown. It is `None` when no context is active.
14. `err` is the `err` argument of the call.
15. Recording happens only inside `CliRunner.invoke`. Each `Result` has its own list. After `invoke` returns, nothing is recorded and no state accumulates.

## Interaction with existing features

1. An `Option(prompt=...)` whose value comes from the command line or from an environment variable produces no record. This covers both an explicit `envvar` and `auto_envvar_prefix`.
2. When the option's value would come from `default_map` or from the parameter default, the option is prompted and one record is produced. Its `default` equals the `default_map` value or the parameter default. `ctx.get_parameter_source(name)` is `ParameterSource.PROMPT`.
3. With `prompt_required=False`:
   - `--name` given without a value produces one record with `param="name"`.
   - `--name=x` and `--name x` produce no record.
4. A boolean flag option with `prompt` produces a record with `kind="confirm"` and a `bool` value. Its `default` is `True`, `False` or `None`, matching the shown `[Y/n]`, `[y/N]` or `[y/n]`.
5. Records for option prompts follow parameter processing order:
   - eager options come first;
   - then options in command-line order;
   - then the remaining options in declaration order.
   For example, `cli --b --a`, where both options use `prompt_required=False`, records `b` before `a`.
6. In groups, a prompt for a group option has `command_path` `"cli"`, and a prompt for a subcommand option has `"cli sub"`.
7. With `Group(chain=True)`, every subcommand context is parsed before any subcommand is invoked. Option prompts for all chained subcommands therefore appear in subcommand order, before any record from a direct `click.prompt` call inside a subcommand callback.
8. With `confirmation_prompt`, a mismatch adds an error entry and the main prompt is shown again. If input runs out during the confirmation read, `aborted=True` and `answer=None`.
9. On end of input:
   - the interrupted prompt's record is still included with `aborted=True`, `value=None` and `answer=None`;
   - the result still has `exit_code == 1` and `"Aborted!\n"` on stderr.

## Examples

**Retry, then confirm.**

```python
@click.command()
@click.option("--count", type=int, prompt=True)
def cli(count):
    if click.confirm("Continue?"):
        click.echo(f"count={count}")

r = CliRunner().invoke(cli, input="abc\n3\ny\n")
print(r.output, end="")
for p in r.prompts:
    print(p.kind, repr(p.text), repr(p.answer), p.value, p.default,
          p.default_used, p.attempts, p.errors, p.param, p.command_path)
```

Output:

```
Count: abc
Error: 'abc' is not a valid integer.
Count: 3
Continue? [y/N]: y
count=3
prompt 'Count: ' '3' 3 None False 2 ["'abc' is not a valid integer."] count cli
confirm 'Continue? [y/N]: ' 'y' True False False 1 [] None cli
```

**Hidden input and abort.** Given `@click.option("--password", prompt=True, hide_input=True, type=int)`, invoking with `input="secret\n"` behaves as follows.

`r.output` is:

```
Password: 
Error: '***' is not a valid integer.
Password: 

Aborted!
```

The run has `r.exit_code == 1`, and `r.prompts` is:

```python
[PromptRecord(kind="prompt", text="Password: ", answer=None, value=None,
              default=None, default_used=False, attempts=2,
              errors=["'***' is not a valid integer."], param="password",
              command_path="cli", err=False, aborted=True)]
```

**`default_map` and a boolean flag.**

```python
@click.command()
@click.option("--name", prompt=True)
@click.option("--force", is_flag=True, prompt="Force?")
@click.pass_context
def cli(ctx, name, force):
    click.echo(f"{name} {force} {ctx.get_parameter_source('name').name}")

r = CliRunner().invoke(cli, input="\n\n", default_map={"name": "Bob"})
print(r.output, end="")
print([(p.kind, p.text, p.answer, p.value, p.default, p.default_used) for p in r.prompts])
```

Output:

```
Name [Bob]: 
Force? [y/N]: 
Bob False PROMPT
[('prompt', 'Name [Bob]: ', '', 'Bob', 'Bob', True), ('confirm', 'Force? [y/N]: ', '', False, False, True)]
```

**Chain mode.**

```python
@click.group(chain=True)
def cli(): pass

@cli.command()
@click.option("--a", prompt=True)
def one(a):
    click.prompt("Inside one")

@cli.command()
@click.option("--b", prompt=True)
def two(b): pass

r = CliRunner().invoke(cli, ["one", "two"], input="x\ny\nz\n")
print([(p.text, p.param, p.command_path, p.value) for p in r.prompts])
```

Output:

```
[('A: ', 'a', 'cli one', 'x'), ('B: ', 'b', 'cli two', 'y'), ('Inside one: ', None, 'cli one', 'z')]
```

## Compatibility

1. Prompt output in `result.output` stays byte-identical. This covers:
   - prompt text and echoed input;
   - `Error: {message}`, `Error: invalid input` and `Error: The two entered values do not match.`;
   - `Repeat for confirmation`.
2. `CliRunner.isolation()` still yields the 3-tuple `(stdout, stderr, output)`. On exit it restores `click.termui.visible_prompt_func` and `click.termui.hidden_prompt_func`.
3. Positional construction of `Result(runner, stdout_bytes, stderr_bytes, output_bytes, return_value, exit_code, exception, exc_info)` and `Result.__repr__` are unchanged.
4. End-of-input handling for hidden input is unchanged. For `hide_input`, the extra newline is echoed, then `Aborted!` is written to stderr with exit code 1.
5. Option prompting still runs type conversion and the parameter callback once per attempt, and still sets `ParameterSource.PROMPT`.
6. A value from an environment variable still suppresses the prompt. A `default_map` value is still offered as the prompt default.
7. `click.prompt` and `click.confirm` called outside `CliRunner.invoke` behave exactly as before, with no global state accumulation.
8. Echoed error text for `hide_input` prompts is still masked as before.
9. `Option.to_info_dict()` and `Context.to_info_dict()` are unchanged, with no new keys. The signatures of `click.prompt`, `click.confirm` and `CliRunner.invoke` are also unchanged.
