# `click.echo(wrap=...)`: paragraph-aware wrapping at the help-page width

## Background

Commands often print long, prose-like messages such as explanations, warnings and summaries. Today these appear exactly as written: they either overflow the terminal or depend on hand-inserted newlines. Click already wraps help pages with paragraph-aware rules and a well-defined width. This feature exposes the same wrapping to `click.echo` and `click.secho`, so prose output matches help pages. It also lets `CliRunner` control the width used for both.

## Public interface

```python
# click.echo / click.utils.echo
def echo(
    message: object = None,
    file: IO[Any] | None = None,
    nl: bool = True,
    err: bool = False,
    color: bool | None = None,
    wrap: bool | int = False,
) -> None: ...

# click.secho / click.termui.secho
def secho(
    message: Any | None = None,
    file: IO[AnyStr] | None = None,
    nl: bool = True,
    err: bool = False,
    color: bool | None = None,
    wrap: bool | int = False,
    **styles: Any,
) -> None: ...

# click.formatting.get_text_width
def get_text_width(width: int | None = None, max_width: int | None = None) -> int: ...

# click.testing.CliRunner
class CliRunner:
    terminal_width: int | None
    def __init__(
        self,
        charset: str = "utf-8",
        env: Mapping[str, str | None] | None = None,
        echo_stdin: bool = False,
        catch_exceptions: bool = True,
        capture: CaptureMode = "sys",
        terminal_width: int | None = 80,
    ) -> None: ...
```

`get_text_width` is importable from `click.formatting`.

## Behaviour

1. **`get_text_width(width=None, max_width=None)`** returns an `int` as follows:
   - If `width` is not `None`, it returns `width` unchanged.
   - Otherwise, if `click.formatting.FORCED_WIDTH` is not `None`, it returns `FORCED_WIDTH`. The value is read at call time.
   - Otherwise it returns `max(min(columns, mw) - 2, 50)`.
     - `columns` is `shutil.get_terminal_size().columns`, looked up at call time.
     - `mw` is `max_width`, or `80` when `max_width` is `None`.
2. **`HelpFormatter(width=..., max_width=...)`** sets `self.width` to `get_text_width(width, max_width)`. This gives exactly the same results as before.
3. **Validating `wrap`.** `echo` validates `wrap` first, before resolving the output stream and before writing or flushing anything. Validation happens whatever the message is, including `None` and bytes.
   - A `bool` is always valid.
   - An `int` that is not a `bool` is valid if it is `>= 1`. Otherwise echo raises `ValueError` with the message `f"wrap must be True, False, or a positive integer, got {wrap!r}."`. For example, `wrap=0` gives `wrap must be True, False, or a positive integer, got 0.`
   - Any other type raises `TypeError` with the message `f"wrap must be a bool or an int, got {type(wrap).__name__}."`.
4. **`wrap=False`** is the default and disables wrapping entirely. Echo behaves exactly as today.
5. **`wrap=True`** means "automatic width". It never means width 1. The width is:
   - `get_text_width(ctx.terminal_width, ctx.max_content_width)` when a current context exists, as returned by `click.get_current_context(silent=True)`. This is the same width `ctx.make_formatter()` uses for the help page.
   - `get_text_width()` when there is no current context.
6. **`wrap=N`**, a positive int, wraps at exactly `N` visible columns. This ignores the context, `FORCED_WIDTH` and the terminal size. No minimum clamp is applied.
7. **What gets wrapped.** When wrapping is enabled and the message is not `bytes`/`bytearray`:
   - The message is converted to text: `None` becomes `""`, a `str` is used as-is, and any other object becomes `str(message)`.
   - The text is replaced by `click.formatting.wrap_text(text, width, preserve_paragraphs=True)`.
   - Then `"\n"` is appended if `nl=True`.
   - The written text is therefore exactly that `wrap_text` result plus the optional newline. This means:
     - Single newlines inside a paragraph are re-flowed.
     - Blank lines separate paragraphs.
     - A paragraph's leading indentation is kept.
     - Tabs are expanded.
     - A paragraph whose first line is `"\b"` is emitted verbatim, without the marker line.
8. **Empty messages.** `echo(None, wrap=True)` and `echo("", wrap=True)` write exactly `"\n"`. With `nl=False`, an empty result writes nothing and only flushes the stream.
9. **Bytes.** `bytes` and `bytearray` messages are never wrapped. They are written unchanged to the binary writer, as today.
10. **Visible width.** Width is measured in visible characters. ANSI escape sequences do not count toward the width.

## Interaction with existing features

1. **ANSI colour handling.** Wrapping is applied to the full string, including style codes, before echo decides whether to strip ANSI codes. As a result:
   - `CliRunner.invoke(..., color=True)` and `color=False` produce the same line breaks.
   - The uncoloured output equals `click.unstyle()` of the coloured output.
2. **`secho`.**
   - `wrap` is forwarded to `echo` and is never passed to `style`.
   - Styles are applied first, then wrapping, so a styled message wraps by visible width.
   - `bytes`/`bytearray` messages are passed to `echo` unstyled and unwrapped. `wrap` is still validated for them.
3. **Help width precedence**, for `wrap=True`, from highest to lowest:
   1. `ctx.terminal_width`, when not `None`.
   2. `formatting.FORCED_WIDTH`.
   3. The real terminal size, via `max(min(columns, ctx.max_content_width or 80) - 2, 50)`. Here a `None` `max_content_width` counts as 80.

   An explicit integer `wrap=N` overrides all of these.
4. **`CliRunner.terminal_width`.**
   - The constructor stores the value in `self.terminal_width`.
   - While `isolation()` is active, a non-`None` value is assigned to `formatting.FORCED_WIDTH`. Both `--help` output and `echo(wrap=True)` then wrap at that width.
   - The default `80` keeps today's behaviour.
   - `None` leaves `FORCED_WIDTH` untouched, so the pre-existing `FORCED_WIDTH` or the real or monkeypatched terminal size applies.
   - In all cases the previous `FORCED_WIDTH` is restored when isolation exits, including when the command raises.
5. **`CliRunner` validation.** A `terminal_width` that is not `None` and not a positive `int` raises `ValueError` in the constructor. This includes `0`, negative numbers, `bool`s, floats and strings. The message is `f"terminal_width={terminal_width!r} is not valid. Use a positive integer or None."`. The existing `capture` validation runs before this check.
6. **Click's own messages.** Usage errors, prompts and help pages are not changed by this feature. The one exception is that help pages follow `CliRunner.terminal_width`.

## Examples

Fixed width:

```python
import click
click.echo("The quick brown fox jumps over the lazy dog.", wrap=20)
```
Output:
```
The quick brown fox
jumps over the lazy
dog.
```

Paragraphs and a `\b` block:

```python
click.echo("First paragraph that\nspans lines.\n\n\b\nkeep   this\n  as is", wrap=30)
```
Output (exact string `"First paragraph that spans\nlines.\n\nkeep   this\n  as is\n"`):
```
First paragraph that spans
lines.

keep   this
  as is
```

Runner-controlled width:

```python
from click.testing import CliRunner

@click.command()
def cli():
    click.echo("alpha beta gamma delta epsilon", wrap=True)

result = CliRunner(terminal_width=12).invoke(cli)
assert result.output == "alpha beta\ngamma delta\nepsilon\n"
```

Colour-independent breaks:

```python
@click.command()
def warn():
    click.secho("error: disk almost full", fg="red", wrap=12)

runner = CliRunner()
plain = runner.invoke(warn, color=False)
colored = runner.invoke(warn, color=True)
assert plain.output == "error: disk\nalmost full\n"
assert "\x1b[31m" in colored.output
assert click.unstyle(colored.output) == plain.output
```

## Compatibility

1. `click.echo` without `wrap`, or with `wrap=False`, writes messages byte-for-byte as today. Embedded newlines, tabs and long lines are unchanged, and no tab expansion happens.
2. `echo(None)` prints only `"\n"`. `echo("", nl=False)` only flushes and writes nothing.
3. `bytes` and `bytearray` messages go to the binary writer unchanged. `secho` does not style bytes.
4. `HelpFormatter()` with no arguments yields `FORCED_WIDTH` when it is set, and otherwise `max(min(columns, 80) - 2, 50)`. An explicit `width`/`max_width` behaves as today.
5. With a default `CliRunner()`, help output stays wrapped at width 80, so existing verbatim help-page tests keep passing.
6. `formatting.FORCED_WIDTH` is restored to its previous value after `CliRunner.isolation` exits, including when the command raises.
7. With `CliRunner`, `color=False` still strips ANSI codes from `echo`/`secho` output, and `color=True` keeps them.
8. `secho` raises for an unknown style keyword, as today (`TypeError` from `style`). It still accepts `file`, `nl`, `err` and `color`.
9. All existing positional parameter orders are unchanged. The new parameters are appended after the existing ones, and all other signatures, help text, error messages and `to_info_dict()` contents are unchanged.
