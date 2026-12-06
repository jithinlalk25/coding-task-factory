# Numbered menu for `Choice` prompts

Typing long `Choice` names exactly at a prompt is tedious, and the inline `Color (red, green, blue): ` list is hard to read when there are many choices. I'd like an opt-in numbered menu that lists one choice per line and accepts either a choice name or its number. Numbers should only work as an interactive shortcut. They must never be accepted on the command line, from envvars, or from `default_map`.

## Interface

```python
import click

click.prompt(text, ..., show_choices=True, menu: bool = False)  # new last keyword (also click.termui.prompt)
click.Option(..., prompt_menu: bool = False)  # stored as .prompt_menu; @click.option passes it through
click.HelpFormatter.write_menu(items: Iterable[str]) -> None
click.Choice.resolve_menu_input(value, param=None, ctx=None)
```

## Rules

| Situation | Required behaviour |
|---|---|
| `write_menu(items)` | Accepts any iterable and returns `None`. Entries are numbered from 1 with the prefix `"n) "`, and numbers are not padded. Each entry is `wrap_text(label, self.width, initial_indent=I + prefix, subsequent_indent=I + " " * len(prefix)) + "\n"`, where `I` is the current indent. An empty label gives `I + "n)\n"`. An empty iterable writes nothing. |
| `resolve_menu_input`, non-`str` value | The value is returned unchanged (same object). |
| `resolve_menu_input`, input matches a choice name | The input is returned unchanged. Matching compares normalized forms using `ctx`'s normalization. A name always wins over a number, so for `Choice(["1","2","3"])` the input `"2"` returns `"2"`. |
| `resolve_menu_input`, non-empty ASCII digits only | Leading zeros are allowed and nothing is stripped. If the number is in range, return the original choice object (enum member, int, …). If it is out of range, including `0`, raise `BadParameter` with `param` and `ctx` attached and the message `"'7' is not a valid menu number. Choose a number from 1 to 3."`, using the repr of the input and the choice count. |
| `resolve_menu_input`, any other input | Returned unchanged. This includes `""`, `" 2"`, `"-1"`, `"+1"`, `"1.0"`, `"1_0"`, `"²"` and Arabic-Indic digits. |
| `prompt(menu=True)` with a `Choice` | The menu is written once, before the first prompt line. It is not repeated after errors or for the confirmation prompt. The menu goes to stderr when `err=True`. The ` (a, b, c)` suffix is never shown, even with `show_choices=True`. |
| Menu labels | Labels are the choices normalized for the current context. `token_normalize_func` (including one inherited from a parent group) and `case_sensitive=False` therefore apply. Enum choices are labelled by member name, for example `1) RED`. |
| Menu width | The width matches the help page for the current context. This honours inherited `terminal_width`/`max_content_width` and a custom `Context.formatter_class`. |
| Default preview | A default (or `default_map` entry) that converts to a choice is shown as its number, e.g. `Color [2]: `, and Enter selects it. A default that matches no choice is shown raw (`Color [purple]: `), and Enter gives `Error: 'purple' is not one of 'red', 'green', 'blue'.` followed by a re-prompt. An empty line is never treated as a menu number. `show_default=False` shows no preview. `show_default="custom"` shows `Color [(custom)]: `. |
| Errors and conversion | Any usage error, including a callback's `BadParameter`, prints `Error: <message>` and re-prompts. If `value_proc` is given, it receives the resolved choice. The returned value is the original choice object. |
| `confirmation_prompt` | Compares the raw typed text: `2` vs `green` gives `Error: The two entered values do not match.` |
| `hide_input` | Errors are masked, e.g. `Error: '***' is not a valid menu number. Choose a number from 1 to 3.` |
| `menu=True` with a non-`Choice` type | Ignored. |
| `Option(prompt_menu=True)` | Uses the menu only when `prompt` is set, the type is `Choice`, `nargs == 1`, the option is not `multiple`, and it is not a boolean flag. Otherwise the flag is silently ignored. The callback, the function argument and `ctx.params` all receive the original choice. The parameter source is `ParameterSource.PROMPT`. |
| `prompt_required=False` | A bare `--color` shows the menu and prompts. `--color red` and `--color=red` print no menu. |
| Numbers from CLI, envvar or `default_map` (no prompt) | Fail with exit code 2. The last line of output is `Error: Invalid value for '--color': '2' is not one of 'red', 'green', 'blue'.`, and no menu is printed. |
| Unchanged behaviour | The following must stay exactly as they are today: <br>• Prompts without a menu, e.g. `Color (red, green, blue) [green]: `. <br>• Number rejection at non-menu prompts. <br>• `to_info_dict()` output (no `prompt_menu` key). <br>• `get_metavar`, `get_missing_message` and `get_invalid_choice_message`. <br>• Help pages, `write_dl` and `write_usage`. <br>• Int and confirm prompt loops. <br>• Hidden prompt masking: `Error: '***' is not a valid integer.` |

## Example

```python
@click.command()
@click.option("--color", type=click.Choice(["red", "green", "blue"]),
              prompt=True, prompt_menu=True, default="green")
def cli(color):
    click.echo(f"color={color}")
# input "7\n\n"
```
```
1) red
2) green
3) blue
Color [2]: 7
Error: '7' is not a valid menu number. Choose a number from 1 to 3.
Color [2]: 
color=green
```
