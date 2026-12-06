# Add `click.indent()` for block-scoped output indentation

## Background

CLI tools often print nested, structured output, such as a step with sub-steps or a group whose subcommands report details. Today every `click.echo` call, prompt and help page has to build its own leading whitespace, and wrapped help text ignores that whitespace. This feature adds one context manager that indents everything Click prints inside a block. Nested blocks add up. Line continuations, blank lines, prompts and help-page width are all handled correctly.

## Public interface

```python
def indent(amount: int = 2) -> contextlib.AbstractContextManager[int]: ...
```

`indent` is importable as `click.indent` and as `click.utils.indent`.

## Behaviour

1. `click.indent(amount)` returns a context manager.
   - Entering it adds `amount` to the current total indent, which starts at `0`.
   - The `with` statement yields the new total as an `int`.
   - `with click.indent(2) as a:` yields `2`. A nested `with click.indent(3) as b:` yields `5`.
   - The default is `amount=2`.
   - `amount=0` is allowed and changes nothing.
2. A negative `amount` raises `ValueError` from the call `click.indent(amount)` itself, before any `with` statement is entered. The message is exactly `indent amount must be >= 0, got -1` (with the given value in place of `-1`).
3. Exiting a block sets the total back to the value it had when that block was entered. This also happens when an exception propagates out of the block. The exception is not suppressed.
4. The total indent is process-wide state. It is not tied to a `Context`.
5. **Line-start tracking.** Click records, for every stream that `click.echo` writes to, whether output on that stream is currently at the start of a line.
   - Each stream object is tracked separately, by object identity. This covers stdout, stderr (`err=True`) and each explicit `file=` object.
   - A stream that has not been written to yet counts as being at a line start.
   - Tracking is always on, including at indent 0.
6. **Prefixing in `echo` and `secho`.**
   - The full text is the message plus the trailing `"\n"` when `nl=True`.
   - Within that text, a *line* is any run of characters ended by `"\n"` or by the end of the text. Only `"\n"` separates lines.
   - A line *starts a new output line* in two cases: it is the first line and the stream is at a line start, or it follows a `"\n"` in the text.
   - Each line that starts a new output line and contains at least one character is prefixed with `" " * total`. ANSI escape codes count as characters.
   - Empty lines get no prefix, so no trailing whitespace is written.
   - After a non-empty string is written, the stream is at a line start exactly when the written text ends with `"\n"`.
7. Output that is empty after the newline is added (`echo("", nl=False)`, `echo(None, nl=False)`) writes nothing, only flushes the stream, and leaves the line-start state unchanged.
8. `bytes` and `bytearray` messages are written unchanged, with no prefix. Afterwards the stream is at a line start exactly when the written bytes end in `b"\n"`.
9. If no standard stream is available (the existing early return in `echo`), nothing is written and no state changes.

## Interaction with existing features

1. **Styling and ANSI stripping.** The prefix is inserted into the message as given, after `secho` applies styles and before colour stripping.
   - `with click.indent(2): click.secho("hi", fg="red")` produces `Result.output` equal to `"  hi\n"` when invoked with `color=False`.
   - With `invoke(..., color=True)` it produces `"  \x1b[31mhi\x1b[0m\n"`.
   - A multi-line `secho("a\nb", fg="red")` produces `"  \x1b[31ma\n  b\x1b[0m\n"`.
2. **Continuations with `nl=False`.**
   - `echo("a", nl=False)` outside a block, followed by `echo("b")` inside `indent(2)`, writes `"ab\n"`.
   - Inside `indent(2)`, `echo("a", nl=False); echo("b")` writes `"  ab\n"`.
   - Inside `indent(2)`, `echo("x\n\ny")` writes `"  x\n\n  y\n"` and `echo()` writes `"\n"`.
3. **`click.prompt` and `click.confirm`.**
   - The target stream is the stream that `echo(err=err)` would write to.
   - If that stream is at a line start, the whole prompt text is prefixed with the current indent. The prompt text includes the choices, the default preview and the suffix.
   - The prefix is added before the existing ANSI stripping of prompt text.
   - After each prompt call returns or raises, the target stream counts as being at a line start.
   - Conversion errors and mismatch errors go through `echo`, so they are prefixed as well.
   - Under `CliRunner`, `with click.indent(2): click.prompt("Name")` with input `"x\n"` outputs `"  Name: x\n"`.
   - The confirmation prompt appears as `"  Repeat for confirmation: "`.
   - `confirm("Proceed")` appears as `"  Proceed? [y/N]: "` when the text is `"Proceed?"`.
   - Hidden prompts under `CliRunner` write `"  Password: \n"`.
4. **`HelpFormatter` width.**
   - A `HelpFormatter` constructed with `width=None` while an indent is active gets the width it would get today minus the current total indent. The indent is read when the formatter is constructed. No other adjustment is made.
   - Under `CliRunner`, where the forced width is 80, indent 4 gives width `76`.
   - An explicit `HelpFormatter(width=N)` or `Context(terminal_width=N)` is used unchanged.
   - `ctx.get_help()` returns unprefixed text. Echoing it inside `indent(4)` yields the help rendered at width 76, with each non-empty line prefixed by 4 spaces.
5. **Group callbacks, `Context.with_resource`, `--help` and usage errors.**
   - `ctx.with_resource(click.indent(2))` returns `2`. The indent lasts until that context closes.
   - If a group callback does this, `cli sub --help` prints the subcommand's help wrapped at width 78, with every non-empty line prefixed by 2 spaces.
   - A usage error in the subcommand (`cli sub --bad`) is shown after the contexts have closed. The `Usage:` and `Error:` lines therefore have no prefix and use the full width.
   - The group's own `cli --help` is processed before its callback runs and is not indented.
6. **`CliRunner`.** `CliRunner.invoke` and `CliRunner.isolation` run with total indent 0 and every stream at a line start, even when called inside an outer `click.indent(4)` block. On exit, including exit by exception, they restore the outer total and the outer line-start state.
7. **Pager and progress bar.** Output from `echo_via_pager` and `progressbar` gets no prefix. This includes the label that a progress bar prints once to a non-terminal. That output neither reads nor updates the line-start state.

## Examples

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

`CliRunner().invoke(cli).output` is `"start\n  level 2\n     a\n\n     b\n  xy\nend\n"`.

```python
@click.command()
def cli():
    with click.indent(2):
        click.prompt("Count", type=int)
```

With `input="a\n3\n"`, the output is `"  Count: a\n  Error: 'a' is not a valid integer.\n  Count: 3\n"`.

```python
@click.group()
@click.pass_context
def cli(ctx):
    ctx.with_resource(click.indent(2))

@cli.command()
@click.option("--name", help="Who to greet.")
def sub(name):
    """Greet someone."""
```

`CliRunner().invoke(cli, ["sub", "--help"]).output` is:

```
  Usage: cli sub [OPTIONS]

    Greet someone.

  Options:
    --name TEXT  Who to greet.
    --help       Show this message and exit.
```

## Compatibility

1. With no active indent, `echo` output is byte-for-byte identical to today. This covers sequences of `nl=False` calls, `echo(None)`, `echo("")` (which only flushes and writes nothing), bytes written through the binary writer, and ANSI stripping under `CliRunner` with `color=False`.
2. Prompt transcripts under `CliRunner` are unchanged when no indent is active. This covers `"Name: x\n"`, hidden prompts writing the prompt plus `"\n"`, `"Error: invalid input"` and `"Error: The two entered values do not match."`.
3. Help pages under `CliRunner` are still wrapped at the forced width of 80. Terminal-derived widths still follow `max(min(columns, max_width) - 2, 50)`. Existing help and usage output is unchanged.
4. `HelpFormatter(width=N)` and `Context(terminal_width=N)` keep their exact width.
5. Prompt text is still stripped of ANSI codes when the stream does not support colour, and `err=True` prompts still go to stderr.
6. `CliRunner.isolation` still restores the forced width, the prompt functions, the ANSI-stripping hook and `os.environ` after an exception.
7. No existing signature, error message, help text or `to_info_dict()` output changes.
