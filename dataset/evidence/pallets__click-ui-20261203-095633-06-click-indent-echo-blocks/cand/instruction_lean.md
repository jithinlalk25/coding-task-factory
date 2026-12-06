# Add `click.indent()` to indent everything Click prints inside a block

When my CLI prints nested output, such as steps with sub-steps, every `echo`, prompt and help page has to build its own leading whitespace. Wrapped help text also ignores that whitespace. I'd like one context manager that indents all Click output inside a `with` block, adds up when nested, and handles continuations, blank lines, prompts and help width correctly.

## Interface

```python
import click
from click.utils import indent  # same object as click.indent

def indent(amount: int = 2) -> contextlib.AbstractContextManager[int]: ...
```

## Rules

| Situation | Required behaviour |
|---|---|
| Entering `click.indent(n)` | Adds `n` to a process-wide total (starts at `0`, not tied to any `Context`) and yields the new total as an `int`. `indent(2)` yields `2`; a nested `indent(3)` yields `5`. Default `amount=2`. `indent(0)` changes nothing. |
| Negative amount | The call `click.indent(-1)` itself raises `ValueError("indent amount must be >= 0, got -1")`, using the given value. |
| Exiting a block | Restores the total from entry, including when an exception propagates. The exception is not suppressed. |
| Line-start tracking | Click tracks whether each stream (stdout, stderr, each `file=` object, by identity) is at a line start. A stream not yet written to is at a line start. Tracking is always on. |
| `echo`/`secho` prefix | The text is the message plus `"\n"` if `nl=True`. Split it on `"\n"`. A non-empty piece gets `" " * total` if it is the first piece and the stream is at a line start, or if it follows a `"\n"`. ANSI codes count as content. Empty lines get no prefix. Afterwards, the stream is at a line start exactly when the text ends with `"\n"`. |
| Continuations | `echo("a", nl=False)` outside, then `echo("b")` inside `indent(2)` gives `"ab\n"`. Inside: `"a"`,`nl=False` then `"b"` gives `"  ab\n"`; `echo("x\n\ny")` gives `"  x\n\n  y\n"`; `echo()` gives `"\n"`. |
| Empty output (`echo("", nl=False)`, `echo(None, nl=False)`) | Writes nothing, still flushes, and leaves line-start state unchanged. |
| `bytes`/`bytearray` | Written unprefixed. The stream is at a line start iff the bytes end in `b"\n"`. |
| No standard stream available | Nothing is written and no state changes. |
| Styling | The prefix is added after styling and before colour stripping. `secho("hi", fg="red")` in `indent(2)` gives `"  hi\n"` (`color=False`) or `"  \x1b[31mhi\x1b[0m\n"` (`color=True`). `secho("a\nb", fg="red")` gives `"  \x1b[31ma\n  b\x1b[0m\n"`. `echo("x\n\x1b[0m")` stripped gives `"  x\n  \n"`. |
| `prompt`/`confirm` | If the target stream (as for `echo(err=err)`) is at a line start, the whole prompt text (choices, default, suffix) is prefixed before ANSI stripping. Examples: `"  Name: x\n"`, `"  Password: \n"`, `"  Proceed? [y/N]: "`, `"  Pick (a, b) [a]: "`, `"  Repeat for confirmation: "`. Errors are prefixed too: `"  Error: invalid input"`, `"  Error: The two entered values do not match."`, `"  Error: 'a' is not a valid integer."`. After the prompt returns or raises (e.g. `Abort`), the stream is at a line start. |
| `HelpFormatter(width=None)` | Width is today's width minus the total at construction time. Under `CliRunner` with `indent(4)` this is `76`. Terminal-derived: `max(min(columns, max_width) - 2, 50) - total`. Explicit `width=N` or `Context(terminal_width=N)` is unchanged. |
| `ctx.get_help()` | Returns unprefixed text. Echoing it inside `indent(4)` gives the width-76 help with each non-empty line prefixed by 4 spaces. |
| `ctx.with_resource(click.indent(2))` in a group callback | Returns `2` and lasts until that context closes. `cli sub --help` is wrapped at 78 with 2-space prefixes. `cli sub --bad` (exit code 2) prints unprefixed `Usage:`/`Error:` lines at full width. `cli --help` is not indented. |
| `CliRunner.invoke` / `isolation` | Run at total 0 with every stream at a line start, even inside an outer `indent(4)`. On exit, including by exception, restore the outer total and the outer line-start state, discarding changes made inside. |
| Pager / progress bar | `echo_via_pager` and `progressbar` output (including the non-tty label) is never prefixed and neither reads nor updates line-start state. |
| No indent active | All output, prompts, help (forced width 80 under `CliRunner`), error messages and `isolation` restoration are unchanged. |

## Example

```python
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
```

Output: `"start\n  level 2\n     a\n\n     b\n  xy\nend\n"`
