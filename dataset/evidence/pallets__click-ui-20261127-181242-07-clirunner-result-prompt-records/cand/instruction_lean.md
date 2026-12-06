# Record prompts and confirmations on `CliRunner` results

Testing interactive commands currently means parsing `result.output`, where prompt text, echoed input, errors and normal output are mixed together. I'd like `CliRunner.invoke` to record every `click.prompt` and `click.confirm` call (including `click.termui.*`) as structured records on the result. That would let tests assert which prompts appeared, which defaults were offered, how many retries happened, and which option triggered each prompt.

## Interface

```python
from click.testing import PromptRecord, Result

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

## Rules

| Situation | Required behaviour |
|---|---|
| `Result(..., prompts=None)` or omitted | `prompts` is a fresh empty list for each instance |
| Any prompt/confirm call during `invoke` (callbacks, param/result callbacks, option prompting) | One record, in the order the prompts were first shown. A nested prompt (e.g. from an option callback) comes after the outer record. Records are kept even on exception or non-zero exit |
| `text` | Full first-attempt string, e.g. `"Pick (a, b) [a]: "`, `"Name> "`, `"Name [(dyn)]: "`, `"Go? [Y/n]: "`, `"Go?: "`. No input echo. ANSI is stripped only when `color=False`. The text appears in `output` (and in `stderr` if `err=True`) |
| `answer` | Raw last line read for the main prompt; confirm answers are not stripped (`" YES "`). `""` if the line was empty. `None` if `hide_input=True` or the read failed |
| `value` | Returned value; for option prompts this is after the callback (e.g. `"x-y"`). `None` if the call raised |
| `default` | The `default` argument: `None` for a prompt without one, `False` for a bare confirm |
| `default_used` | `True` only if the last answer was empty (whitespace-only for confirm) and the default was used |
| `attempts` | Number of times the main prompt was shown and read, including empty re-reads and an end-of-input read. Confirmation reads are excluded |
| `errors` | Echoed messages without the `"Error: "` prefix, e.g. `"'abc' is not a valid integer."`, `"invalid input"`, `"The two entered values do not match."`, masked `"'***' is not a valid integer."` |
| End of input / `KeyboardInterrupt` / `Abort` | `aborted=True`, `answer=None`, `value=None`, `default_used=False`. Still `exit_code == 1` with stderr `"Aborted!\n"`. Also applies when input runs out during the confirmation read |
| Other exception (e.g. `value_proc` raises `ValueError`) | Record kept with `aborted=False` and `value=None` |
| `confirm(abort=True)` resolves to False | `aborted=True`, `value=False`, `answer` as read |
| `param` | The option's `name` (e.g. `"uname"` for `--user-name uname`) for Click's own option prompt. `None` otherwise, including prompts made inside that option's callback |
| `command_path` | Current context's `command_path` (`"cli"`, `"cli sub"`). `None` if no context is active |
| `err` | The call's `err` argument |
| Outside `invoke` (e.g. `runner.isolation()`) | Nothing recorded. Each `Result` has its own list |
| Option value from command line, `envvar` or `auto_envvar_prefix` | No record |
| Value would come from `default_map` or the parameter default | Prompted; `default` is that value; source is `ParameterSource.PROMPT` |
| `prompt_required=False` | `--name` alone gives one record; `--name=x` and `--name x` give none |
| Boolean flag with `prompt` | `kind="confirm"`, `bool` value, `default` is `True`/`False`/`None` for `[Y/n]`/`[y/N]`/`[y/n]` |
| Order of option prompts | Eager options first, then command-line order, then declaration order |
| `Group(chain=True)` | All subcommand option prompts come first, in subcommand order, before prompts made inside callbacks |
| Unchanged | Output bytes, including `Repeat for confirmation` and masked errors. `isolation()` yields a 3-tuple and restores `click.termui.visible_prompt_func`/`hidden_prompt_func`. Positional `Result` construction and `repr` (`<Result okay>`). Conversion and callback still run on each attempt. `to_info_dict()` keys and the signatures of `prompt`, `confirm` and `invoke` stay the same |

## Example

`@click.option("--count", type=int, prompt=True)` followed by `click.confirm("Continue?")`, invoked with `input="abc\n3\ny\n"`, produces two records:

```
prompt 'Count: ' answer='3' value=3 default=None attempts=2 errors=["'abc' is not a valid integer."] param='count' command_path='cli'
confirm 'Continue? [y/N]: ' answer='y' value=True default=False attempts=1 errors=[] param=None
```
