# Numbered selection menus for `Choice` prompts

## Background

A `Choice` prompt today shows its choices inline (`Color (red, green, blue): `), and the user must type a choice name exactly. Long or many choices make this hard to read and tedious to type. This feature adds an opt-in numbered menu. The choices are listed one per line, and the user can type either a choice name or its number.

Numbers are a shortcut for interactive prompts only. They never become valid values on the command line, in environment variables or in `default_map`.

## Public interface

```python
# click.prompt / click.termui.prompt: new last keyword parameter
def prompt(text, default=None, hide_input=False, confirmation_prompt=False,
           type=None, value_proc=None, prompt_suffix=": ", show_default=True,
           err=False, show_choices=True, menu: bool = False): ...

# click.Option / click.core.Option: new keyword parameter, stored as attribute
class Option(Parameter):
    def __init__(self, param_decls=None, ..., prompt_menu: bool = False, **attrs): ...
    prompt_menu: bool

# click.HelpFormatter / click.formatting.HelpFormatter
class HelpFormatter:
    def write_menu(self, items: cabc.Iterable[str]) -> None: ...

# click.Choice / click.types.Choice
class Choice(ParamType):
    def resolve_menu_input(self, value: t.Any, param: Parameter | None = None,
                           ctx: Context | None = None) -> t.Any: ...
```

`@click.option(..., prompt_menu=True)` passes the flag through to `Option`.

## Behaviour

1. **`HelpFormatter.write_menu(items)`** writes one entry per item, numbered from 1, into the buffer and returns `None`.
   - Entry `n` uses the prefix `f"{n}) "`. Numbers are not padded.
   - The entry text is exactly `click.formatting.wrap_text(label, self.width, initial_indent=I + prefix, subsequent_indent=I + " " * len(prefix))`, followed by `"\n"`. Here `I` is `self.current_indent` spaces.
   - An empty label produces the line `I + f"{n})"` followed by `"\n"`.
   - An empty iterable writes nothing.
2. **`Choice.resolve_menu_input(value, param=None, ctx=None)`** resolves one line of raw prompt input. The rules are applied in this order:
   - If `value` is not a `str`, it is returned unchanged.
   - If `self.normalize_choice(value, ctx)` equals the normalized label of any choice, `value` is returned unchanged. A name always wins over a number, so for `Choice(["1", "2", "3"])` the input `"2"` means the choice `"2"`.
   - If `value` is non-empty and consists only of ASCII digits `0`–`9`, it is read as a decimal integer `n`. Leading zeros are allowed, and no whitespace is stripped.
     - If `1 <= n <= len(self.choices)`, the method returns the original choice object `self.choices[n - 1]`.
     - Otherwise it raises `click.BadParameter` with `param` and `ctx` attached and this message: `"{value!r} is not a valid menu number. Choose a number from 1 to {count}."`. Here `count` is `len(self.choices)`.
   - Any other input is returned unchanged.
3. **`click.prompt(..., menu=True)`** behaves as follows when the resolved `type` is a `Choice` instance. For any other type, `menu` is ignored.
   - **Context.** "The context" means `click.get_current_context(silent=True)`, which may be `None`.
   - **Menu labels.** The labels are `type.normalize_choice(choice, ctx)` for each entry of `type.choices`, in order.
   - **Rendering.** The menu is rendered with `write_menu` on a formatter from `ctx.make_formatter()`, or `HelpFormatter()` when there is no context.
   - **Where the menu is written.** The formatter's content is echoed with `nl=False` to stdout, or to stderr if `err=True`. It is written exactly once, before the first prompt line. It is not repeated after an error or for the confirmation prompt.
   - **Prompt line.** The prompt line never includes the `" (a, b, c)"` choices suffix, regardless of `show_choices`.
   - **Default preview.** When `show_default` is `True` and `default` is not `None`, the default is converted with `type.convert(default, None, ctx)`.
     - If the conversion succeeds, the preview is `" [N]"`. `N` is the 1-based position of the resulting choice in `type.choices`, where position means the first entry whose normalized label equals the normalized result.
     - If the conversion raises, the preview is `f" [{default}]"`.
     - When `show_default` is a string, the preview is `" [(<string>)]"`, as today.
   - **Typed input.** Each non-empty line is passed through `type.resolve_menu_input(line, None, ctx)` and then converted.
     - Conversion uses `value_proc` if one was given. Otherwise it uses `type.convert(result, None, ctx)`.
     - A `UsageError` prints `Error: {message}` and re-prompts, as today.
   - **Empty input with a default.** On an empty line with a default, the default is converted directly. It is never treated as a menu number.
   - **Return value.** The return value is the original choice object.
   - **Confirmation prompt.** `confirmation_prompt` compares the raw typed text, as today.
4. **`Option(prompt_menu=True)`** makes the option's prompt call `click.prompt` with `menu=True`. It does this only when all of the following hold:
   - `prompt` is set;
   - the type is a `Choice`;
   - `nargs == 1`;
   - `multiple` is false;
   - the option is not a boolean flag.

   In every other case the flag is silently ignored and no error is raised.
   - Typed names are converted through the parameter's normal processing with the option's context.
   - The callback receives the original choice, `ctx.params[name]` holds it, and `ctx.get_parameter_source(name)` is `ParameterSource.PROMPT`.

## Interaction with existing features

1. **`show_choices`.** With a menu, the choices suffix is omitted even when `show_choices=True`. Without a menu, the suffix is unchanged.
2. **`token_normalize_func` and `case_sensitive=False`.** Menu labels are the normalized choices for the current context, so they appear casefolded or normalized. Enum choices use the member name before normalization. A `token_normalize_func` set in a parent group's `context_settings` is inherited and applies to a subcommand's menu.
3. **`default` and `default_map`.**
   - A default that converts to a choice is shown as its number, for example `Color [2]: `. Pressing Enter selects that choice.
   - A `default_map` entry for the parameter is shown and selected the same way.
   - A default that matches no choice is shown as `str(default)`. Pressing Enter submits it to normal conversion, which produces the usual `Error: ... is not one of ...` message and a re-prompt.
4. **`prompt_required=False`.** A bare `--color` shows the menu and prompts. `--color red` and `--color=red` do not prompt and print no menu.
5. **Non-interactive sources.** A number from the command line (`--color 2`), an envvar, or a `default_map` value used without a prompt is never resolved as a menu index. It fails with `Invalid value for '--color': '2' is not one of 'red', 'green', 'blue'.` and exit code 2.
6. **`terminal_width` and `max_content_width`.**
   - The menu width is `ctx.make_formatter().width`, the same width the help page uses.
   - Values set on a parent group apply to subcommand menu prompts.
   - A custom `Context.formatter_class` is used.
7. **Callbacks and `ParameterSource`.** These work as described in Behaviour rule 4.
8. **`hide_input`.** It works together with a menu. Error messages are masked exactly as for any hidden prompt.

## Examples

```python
import click
from click.testing import CliRunner

@click.command()
@click.option("--color", type=click.Choice(["red", "green", "blue"]),
              prompt=True, prompt_menu=True, default="green")
def cli(color):
    click.echo(f"color={color}")

r = CliRunner().invoke(cli, input="7\n\n")
```
`r.output` is:
```
1) red
2) green
3) blue
Color [2]: 7
Error: '7' is not a valid menu number. Choose a number from 1 to 3.
Color [2]: 
color=green
```

`CliRunner().invoke(cli, input="1\n").output` ends with `Color [2]: 1\ncolor=red\n`.

`CliRunner().invoke(cli, ["--color", "2"])` has exit code 2, and the last line of its output is `Error: Invalid value for '--color': '2' is not one of 'red', 'green', 'blue'.`

```python
f = click.HelpFormatter(width=20)
f.write_menu(["short", "a much longer label here"])
f.getvalue() == "1) short\n2) a much longer\n   label here\n"
```

## Compatibility

1. A `Choice` prompt without a menu is unchanged. It still shows the choices suffix and the raw default, for example `Color (red, green, blue) [green]: `.
2. `Choice.convert` keeps rejecting numeric indices from the command line, envvars and `default_map` with the existing `'2' is not one of ...` message and exit code 2.
3. `Option.to_info_dict()` and `Context.to_info_dict()` output is unchanged. No `prompt_menu` key is added.
4. The following are unchanged:
   - `Choice.get_metavar`;
   - `Choice.get_missing_message` (`Choose from:\n\t...`);
   - `Choice.get_invalid_choice_message`;
   - help pages of existing commands.
5. `HelpFormatter.write_dl` and `write_usage` output stays byte-identical.
6. Prompts for non-`Choice` types and boolean-flag `confirm` prompts behave exactly as before, including the `Error: {message}` re-prompt loop.
7. `hide_input` prompts keep their current error output: `Error: ` followed by the message with the entered value masked as `'***'`. For an integer prompt given `abc`, the output is `Error: '***' is not a valid integer.`.
8. `click.prompt` called without `menu`, and `Option` created without `prompt_menu`, behave exactly as before.
