# Let `click.echo` wrap prose at the help-page width

My commands print long explanations and warnings, and these either overflow the terminal or need hand-placed newlines. Click already wraps help pages nicely. I'd like `echo`/`secho` to offer the same paragraph-aware wrapping at the same width, and `CliRunner` to control that width in tests.

## Interface

```python
click.echo(message=None, file=None, nl=True, err=False, color=None, wrap=False)   # also click.utils.echo
click.secho(message=None, file=None, nl=True, err=False, color=None, wrap=False, **styles)  # also click.termui.secho

from click.formatting import get_text_width
get_text_width(width=None, max_width=None) -> int

CliRunner(charset="utf-8", env=None, echo_stdin=False, catch_exceptions=True,
          capture="sys", terminal_width=80)   # stored as runner.terminal_width
```

## Rules

| Situation | Required behaviour |
|---|---|
| `get_text_width(width, ...)` with `width` not `None` | Returns `width` unchanged. |
| `width` is `None` and `formatting.FORCED_WIDTH` is set | Returns `FORCED_WIDTH`, read at call time. |
| Otherwise | Returns the `int` `max(min(columns, max_width or 80) - 2, 50)`. `columns` comes from `shutil.get_terminal_size()` at call time. |
| `HelpFormatter(width, max_width).width` | Equals `get_text_width(width, max_width)`. This matches today's results. |
| `wrap` is an int `< 1` (not a bool) | Raise `ValueError("wrap must be True, False, or a positive integer, got {wrap!r}.")`, e.g. `...got 0.` |
| `wrap` is not a bool or int (str, float, `None`, list…) | Raise `TypeError("wrap must be a bool or an int, got {type(wrap).__name__}.")`, e.g. `...got str.` |
| Invalid `wrap`, any message (including `None` and bytes) | Raise before anything is written or flushed. This applies to `secho` too. |
| `wrap=False` (default) | Output is byte-for-byte as today: no reflow and no tab expansion. |
| `wrap=True` with a current context | Width is `get_text_width(ctx.terminal_width, ctx.max_content_width)`, the same width as `ctx.make_formatter()`. |
| `wrap=True` with no context | Width is `get_text_width()`. |
| `wrap=N` | Wrap at exactly `N` columns. Ignore context, `FORCED_WIDTH` and terminal size, and apply no minimum. |
| Wrapping a text message | `None` becomes `""` and non-str objects become `str(message)`. Write `formatting.wrap_text(text, width, preserve_paragraphs=True)`, then `"\n"` if `nl`. This keeps paragraphs and indentation, expands tabs, and outputs `\b` blocks verbatim. |
| Empty message (`None` or `""`) with wrapping | Writes `"\n"`. With `nl=False` it writes nothing but still flushes. |
| `bytes`/`bytearray` | Never wrapped. `secho` doesn't style them either. |
| ANSI codes | Don't count toward width. Wrapping happens before colour stripping, so `color=False` output equals `click.unstyle()` of the `color=True` output. |
| `secho` with styles | Style first, then wrap. `wrap` is never passed to `style`. |
| `CliRunner(terminal_width=W)` | During `isolation()`, set `formatting.FORCED_WIDTH = W`. Both `--help` and `wrap=True` use it. |
| `terminal_width=None` | Leave `FORCED_WIDTH` untouched. |
| Leaving isolation | Always restore the previous `FORCED_WIDTH`, even when the command raises (with or without `catch_exceptions`). |
| Default runner | Width 80, so existing help output is unchanged. |
| Invalid `terminal_width` (`0`, negatives, `True`/`False`, `1.5`, `"80"`) | Raise `ValueError("terminal_width={value!r} is not valid. Use a positive integer or None.")`. The existing `capture` check (`capture='bogus' is not valid. Choose from 'sys' or 'fd'.`) runs first. |
| Usage errors and prompts | Not wrapped. |
| Existing `secho` behaviour | Still raises `TypeError` for unknown style keywords and still accepts `file`/`nl`/`err`/`color`. |
| Positional arguments | `echo(msg, file, nl, err, color, wrap)` works positionally. |

## Example

```python
click.echo("The quick brown fox jumps over the lazy dog.", wrap=20)
# "The quick brown fox\njumps over the lazy\ndog.\n"

click.echo("First paragraph that\nspans lines.\n\n\b\nkeep   this\n  as is", wrap=30)
# "First paragraph that spans\nlines.\n\nkeep   this\n  as is\n"

# CliRunner(terminal_width=12) running echo("alpha beta gamma delta epsilon", wrap=True)
# "alpha beta\ngamma delta\nepsilon\n"
```
