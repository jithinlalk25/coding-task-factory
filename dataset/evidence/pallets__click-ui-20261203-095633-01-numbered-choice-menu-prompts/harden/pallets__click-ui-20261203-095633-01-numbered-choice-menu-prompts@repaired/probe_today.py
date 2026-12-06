import enum

import click
from click.testing import CliRunner


COLORS = ["red", "green", "blue"]


class Color(enum.Enum):
    RED = "r"
    GREEN = "g"
    BLUE = "b"


def _color_cmd(context_settings=None, **kw):
    opts = dict(type=click.Choice(COLORS))
    opts.update(kw)

    @click.command(context_settings=context_settings or {})
    @click.option("--color", **opts)
    @click.pass_context
    def cli(ctx, color):
        src = ctx.get_parameter_source("color")
        click.echo(f"color={color!r} src={src.name if src else None}")

    return cli


def _run(cmd, args=(), input=None, env=None):
    r = CliRunner().invoke(cmd, list(args), input=input, env=env)
    return (r.exit_code, r.output)


# Unchanged: prompts without a menu, e.g. 'Color (red, green, blue) [green]: '
def s_choice_prompt_default_enter():
    return _run(_color_cmd(prompt=True, default="green"), input="\n")


# Unchanged: number rejection at non-menu prompts
def s_choice_prompt_number_rejected():
    return _run(_color_cmd(prompt=True, default="green"), input="2\nred\n")


# Unchanged: number rejection at non-menu prompts (out of range number)
def s_choice_prompt_zero_rejected():
    return _run(_color_cmd(prompt=True), input="0\n7\nblue\n")


# Unchanged: prompts without a menu, show_choices=False
def s_choice_prompt_show_choices_false():
    return _run(_color_cmd(prompt=True, show_choices=False, default="red"), input="\n")


# Unchanged: prompts without a menu, show_default=False
def s_choice_prompt_show_default_false():
    return _run(_color_cmd(prompt=True, show_default=False, default="red"), input="\n")


# Unchanged: prompts without a menu, show_default custom string
def s_choice_prompt_show_default_str():
    return _run(_color_cmd(prompt=True, show_default="custom", default="red"), input="\n")


# Unchanged: prompts without a menu, invalid default reprompts
def s_choice_prompt_invalid_default():
    return _run(_color_cmd(prompt=True, default="purple"), input="\nblue\n")


# Unchanged: numbers from CLI fail with exit code 2 and no menu
def s_cli_number_rejected():
    return _run(_color_cmd(), args=["--color", "2"])


# Unchanged: numbers from CLI fail even when the option prompts
def s_cli_number_rejected_prompt_option():
    return _run(_color_cmd(prompt=True), args=["--color=2"])


# Unchanged: numbers from envvar fail
def s_envvar_number_rejected():
    return _run(_color_cmd(envvar="COLOR"), env={"COLOR": "2"})


# Unchanged: numbers from default_map fail (no prompt)
def s_default_map_number_rejected():
    return _run(_color_cmd(context_settings={"default_map": {"color": "2"}}))


# Unchanged: names on CLI accepted
def s_cli_name_accepted():
    return _run(_color_cmd(prompt=True), args=["--color", "blue"])


# Unchanged: default_map name used as prompt default
def s_default_map_prompt_default():
    return _run(_color_cmd(prompt=True, context_settings={"default_map": {"color": "blue"}}), input="\n")


# Unchanged: to_info_dict output (no prompt_menu key)
def s_option_to_info_dict():
    cmd = _color_cmd(prompt=True, default="green")
    return cmd.params[0].to_info_dict()


# Unchanged: to_info_dict output for whole context
def s_context_to_info_dict():
    cmd = _color_cmd(prompt="Pick", default="green")
    with click.Context(cmd, info_name="cli") as ctx:
        return ctx.to_info_dict()


# Unchanged: get_metavar for options
def s_get_metavar_option():
    cmd = _color_cmd()
    ctx = click.Context(cmd)
    p = cmd.params[0]
    return p.type.get_metavar(param=p, ctx=ctx)


# Unchanged: get_metavar for required argument
def s_get_metavar_argument():
    arg = click.Argument(["color"], type=click.Choice(COLORS))
    cmd = click.Command("c", params=[arg])
    return arg.type.get_metavar(param=arg, ctx=click.Context(cmd))


# Unchanged: get_metavar with show_choices=False
def s_get_metavar_no_choices():
    cmd = _color_cmd(show_choices=False)
    p = cmd.params[0]
    return p.type.get_metavar(param=p, ctx=click.Context(cmd))


# Unchanged: get_missing_message
def s_get_missing_message():
    cmd = _color_cmd()
    p = cmd.params[0]
    return p.type.get_missing_message(param=p, ctx=click.Context(cmd))


# Unchanged: get_invalid_choice_message
def s_get_invalid_choice_message():
    return click.Choice(COLORS).get_invalid_choice_message("2", None)


# Unchanged: get_invalid_choice_message single choice
def s_get_invalid_choice_message_single():
    return click.Choice(["only"]).get_invalid_choice_message("1", None)


# Unchanged: Choice.convert rejects number strings
def s_choice_convert_number():
    try:
        return click.Choice(COLORS).convert("1", None, None)
    except click.BadParameter as e:
        return ("BadParameter", e.format_message())


# Unchanged: Choice.convert of enum by name
def s_choice_convert_enum():
    return repr(click.Choice(Color).convert("GREEN", None, None))


# Unchanged: help pages
def s_help_page():
    return _run(_color_cmd(prompt=True, default="green", show_default=True, help="Pick a color."), args=["--help"])


# Unchanged: help pages with max_content_width
def s_help_page_narrow():
    cmd = _color_cmd(prompt=True, help="A rather long help text that will be wrapped at the narrow width set here.", context_settings={"max_content_width": 50, "terminal_width": 50})
    return _run(cmd, args=["--help"])


# Unchanged: write_dl
def s_write_dl():
    f = click.HelpFormatter(width=40)
    f.write_dl([("--color", "The color to use for painting things nicely."), ("-x", ""), ("--a-very-long-option-name-here-ok", "desc")])
    return f.getvalue()


# Unchanged: write_usage
def s_write_usage():
    f = click.HelpFormatter(width=40)
    f.write_usage("prog", "[OPTIONS] COLOR [MORE]... [EVEN MORE ARGS HERE]...")
    f.write_usage("prog")
    return f.getvalue()


# Unchanged: write_text and section with indentation
def s_write_section():
    f = click.HelpFormatter(width=40)
    with f.section("Things"):
        f.write_text("1) red 2) green 3) blue are just words here.")
    return f.getvalue()


# Unchanged: int prompt loops
def s_int_prompt_loop():
    @click.command()
    def cli():
        v = click.prompt("Number", type=int)
        click.echo(f"n={v!r}")
    return _run(cli, input="x\n3\n")


# Unchanged: int prompt with default
def s_int_prompt_default():
    @click.command()
    def cli():
        v = click.prompt("Number", type=int, default=4)
        click.echo(f"n={v!r}")
    return _run(cli, input="\n")


# Unchanged: confirm prompt loops
def s_confirm_loop():
    @click.command()
    def cli():
        click.echo(f"ok={click.confirm('Go?')}")
    return _run(cli, input="maybe\ny\n")


# Unchanged: boolean flag prompt is a confirm
def s_bool_flag_prompt():
    @click.command()
    @click.option("--yes", is_flag=True, prompt=True)
    def cli(yes):
        click.echo(f"yes={yes}")
    return _run(cli, input="y\n")


# Unchanged: hidden prompt masking for int
def s_hidden_int_masking():
    @click.command()
    def cli():
        v = click.prompt("Pin", type=int, hide_input=True)
        click.echo(f"pin={v}")
    return _run(cli, input="abc\n5\n")


# Unchanged: hidden Choice prompt without menu masks errors
def s_hidden_choice_masking():
    return _run(_color_cmd(prompt=True, hide_input=True), input="2\nred\n")


# Unchanged: click.prompt with Choice (no menu)
def s_click_prompt_choice():
    @click.command()
    def cli():
        v = click.prompt("Color", type=click.Choice(COLORS), default="blue")
        click.echo(f"v={v}")
    return _run(cli, input="1\ngreen\n")


# Unchanged: click.prompt with Choice and err=True
def s_click_prompt_choice_err():
    @click.command()
    def cli():
        v = click.prompt("Color", type=click.Choice(COLORS), err=True)
        click.echo(f"v={v}")
    return _run(cli, input="3\nred\n")


# Unchanged: confirmation prompt without menu
def s_confirmation_match():
    return _run(_color_cmd(prompt=True, confirmation_prompt=True), input="red\nred\n")


# Unchanged: confirmation prompt mismatch without menu
def s_confirmation_mismatch():
    return _run(_color_cmd(prompt=True, confirmation_prompt=True), input="red\nblue\ngreen\ngreen\n")


# Unchanged: case-insensitive choice prompt without menu
def s_case_insensitive_prompt():
    return _run(_color_cmd(type=click.Choice(COLORS, case_sensitive=False), prompt=True), input="RED\n")


# Unchanged: enum choice prompt without menu
def s_enum_prompt():
    return _run(_color_cmd(type=click.Choice(Color), prompt=True), input="1\nBLUE\n")


# Unchanged: inherited token_normalize_func at non-menu prompt
def s_group_normalize_prompt():
    @click.group(context_settings={"token_normalize_func": str.lower})
    def grp():
        pass

    @grp.command()
    @click.option("--color", type=click.Choice(COLORS), prompt=True)
    def sub(color):
        click.echo(f"color={color}")
    return _run(grp, args=["sub"], input="GREEN\n")


# Unchanged: numeric-named choices at non-menu prompt
def s_numeric_choices_prompt():
    return _run(_color_cmd(type=click.Choice(["1", "2", "3"]), prompt=True), input="4\n2\n")


# Unchanged: callback BadParameter at prompt re-prompts
def s_callback_error_prompt():
    def cb(ctx, param, value):
        if value == "blue":
            raise click.BadParameter("no blue")
        return value
    return _run(_color_cmd(prompt=True, callback=cb), input="blue\nred\n")


# Unchanged: prompt_required=False bare flag prompts without menu
def s_prompt_required_false_bare():
    return _run(_color_cmd(prompt=True, prompt_required=False), args=["--color"], input="red\n")


# Unchanged: prompt_required=False with value given
def s_prompt_required_false_value():
    return _run(_color_cmd(prompt=True, prompt_required=False), args=["--color", "blue"])


# Unchanged: EOF at choice prompt aborts
def s_prompt_eof_abort():
    return _run(_color_cmd(prompt=True), input="")


# Unchanged: multiple choice option rejects numbers
def s_multiple_choice_number():
    return _run(_color_cmd(multiple=True), args=["--color", "red", "--color", "2"])


# Unchanged: shell completion of choices
def s_shell_complete_choice():
    cmd = _color_cmd()
    ctx = click.Context(cmd)
    p = cmd.params[0]
    return [c.value for c in p.shell_complete(ctx, "")] + [c.value for c in p.shell_complete(ctx, "g")]


# Unchanged: missing required choice option message
def s_missing_required_choice():
    return _run(_color_cmd(required=True))


if __name__ == "__main__":
    import json, sys
    for _name, _fn in list(globals().items()):
        if _name.startswith("s_") and callable(_fn):
            try:
                _out = repr(_fn())
            except BaseException as _e:  # noqa: BLE001
                _out = f"EXC {type(_e).__name__}: {_e}"
            print(json.dumps({"id": _name, "out": _out[:2000]}))
            sys.stdout.flush()
