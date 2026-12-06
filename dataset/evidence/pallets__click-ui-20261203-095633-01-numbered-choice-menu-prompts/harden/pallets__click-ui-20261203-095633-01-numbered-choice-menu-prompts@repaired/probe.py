import enum
import inspect

import click
from click.testing import CliRunner
from click.shell_completion import ShellComplete


class Color(enum.Enum):
    RED = 'r'
    GREEN = 'g'
    BLUE = 'b'


COLORS = ['red', 'green', 'blue']
LONG = [
    'alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron',
    'short',
    'pi rho sigma tau upsilon phi chi psi omega alpha beta gamma delta epsilon zeta',
]


def run(cmd, args=(), input=None, **kw):
    r = CliRunner().invoke(cmd, list(args), input=input, **kw)
    return (r.exit_code, r.output)


def run_split(cmd, args=(), input=None, **kw):
    r = CliRunner().invoke(cmd, list(args), input=input, **kw)
    try:
        err = r.stderr
    except Exception as e:  # noqa: BLE001
        err = 'EXC ' + type(e).__name__
    return (r.exit_code, r.stdout, err)


def opt_cmd(name='--color', context_settings=None, **kw):
    kw.setdefault('type', click.Choice(COLORS))
    kw.setdefault('prompt', True)
    kw.setdefault('prompt_menu', True)

    @click.command(context_settings=context_settings or {})
    @click.option(name, **kw)
    def cli(**params):
        for k, v in params.items():
            click.echo(f'{k}={v!r}')
        return params

    return cli


def prompt_cmd(text='Color', **kw):
    kw.setdefault('type', click.Choice(COLORS))
    kw.setdefault('menu', True)

    @click.command()
    def cli():
        v = click.prompt(text, **kw)
        click.echo(f'got={v!r}')

    return cli


def fmt(width=40, indent=0, items=()):
    f = click.HelpFormatter(width=width)
    for _ in range(indent):
        f.indent()
    r = f.write_menu(items)
    return (r, f.getvalue())


def resolve(choice, value, **kw):
    try:
        v = choice.resolve_menu_input(value, **kw)
        return ('ok', repr(v), type(v).__name__)
    except click.BadParameter as e:
        return ('bad', e.message)
    except Exception as e:  # noqa: BLE001
        return ('exc', type(e).__name__, str(e))


# write_menu: numbered from 1 with 'n) ' prefix, returns None
def s_wm_basic():
    return fmt(items=['red', 'green', 'blue'])


# write_menu: accepts any iterable (generator)
def s_wm_generator():
    return fmt(items=(x for x in ['a', 'b']))


# write_menu: current indent is prefixed
def s_wm_indent():
    return fmt(indent=2, items=['a', 'b'])


# write_menu: wrapping with subsequent indent = len(prefix)
def s_wm_wrap():
    return fmt(width=30, items=['one two three four five six seven eight nine ten', 'x'])


# write_menu: numbers not padded, two-digit prefix wrap indent, with indent
def s_wm_ten_plus():
    items = [f'item{i}' for i in range(1, 12)]
    items[10] = 'eleven words go here to be wrapped around nicely ok'
    return fmt(width=25, indent=1, items=items)


# write_menu: empty label gives 'n)\n'
def s_wm_empty_label():
    return fmt(items=['a', '', 'c'])


# write_menu: empty label with indent gives I + 'n)\n'
def s_wm_empty_label_indent():
    return fmt(indent=1, items=[''])


# write_menu: empty iterable writes nothing
def s_wm_empty_iterable():
    return [fmt(items=[]), fmt(items=iter(()))]


# write_menu: mixed with other formatter output
def s_wm_mixed_with_dl():
    f = click.HelpFormatter(width=40)
    f.write_text('Pick:')
    f.write_menu(['a'])
    f.write_dl([('x', 'y')])
    return f.getvalue()


# resolve_menu_input: non-str returned unchanged (same object)
def s_rmi_non_str():
    c = click.Choice(COLORS)
    objs = [5, None, 2.0, b'2', Color.RED, ['2'], 1]
    return [c.resolve_menu_input(o) is o for o in objs]


# resolve_menu_input: name always wins over number
def s_rmi_name_wins():
    c = click.Choice(['1', '2', '3'])
    return [resolve(c, v) for v in ['1', '2', '3', '4', '0']]


# resolve_menu_input: name wins with reversed numeric names; numbers otherwise
def s_rmi_name_wins_reversed():
    c = click.Choice(['3', '2', '1', 'x'])
    return [resolve(c, v) for v in ['1', '3', '4', '04', '5']]


# resolve_menu_input: digits in range, leading zeros allowed
def s_rmi_digits_strings():
    c = click.Choice(COLORS)
    return [resolve(c, v) for v in ['1', '2', '3', '02', '0003']]


# resolve_menu_input: returns original int choice objects; names win
def s_rmi_int_choices():
    c = click.Choice([10, 20, 30])
    return [resolve(c, v) for v in ['1', '3', '10', '30', '4']]


# resolve_menu_input: int choice names win over positions
def s_rmi_int_names_win():
    c = click.Choice([3, 2, 1])
    return [resolve(c, v) for v in ['1', '3', '4']]


# resolve_menu_input: enum members returned, names matched by member name
def s_rmi_enum():
    c = click.Choice(Color)
    out = [resolve(c, v) for v in ['1', '2', 'RED', 'red', '4']]
    out.append(c.resolve_menu_input('3') is Color.BLUE)
    return out


# resolve_menu_input: out of range including 0, repr of input in message
def s_rmi_out_of_range():
    c = click.Choice(COLORS)
    return [resolve(c, v) for v in ['0', '4', '7', '00', '007', '99999999999999999999']]


# resolve_menu_input: BadParameter carries param and ctx
def s_rmi_badparam_attached():
    cmd = opt_cmd()
    ctx = click.Context(cmd)
    p = cmd.params[0]
    try:
        p.type.resolve_menu_input('7', p, ctx)
    except click.BadParameter as e:
        return (e.param is p, e.ctx is ctx, e.message, e.format_message())
    return 'no error'


# resolve_menu_input: BadParameter keyword args, and bare call
def s_rmi_badparam_bare():
    out = []
    try:
        click.Choice(COLORS).resolve_menu_input('0')
    except click.BadParameter as e:
        out.append((e.param is None, e.ctx is None, e.message, type(e).__name__))
    cmd = opt_cmd()
    ctx = click.Context(cmd)
    p = cmd.params[0]
    try:
        p.type.resolve_menu_input('9', param=p, ctx=ctx)
    except click.BadParameter as e:
        out.append((e.param is p, e.ctx is ctx, e.message))
    return out


# resolve_menu_input: any other input returned unchanged
def s_rmi_other_inputs():
    c = click.Choice(COLORS)
    vals = ['', ' 2', '2 ', '-1', '+1', '1.0', '1_0', '\u00b2', '\u0662', '\uff12', 'purple', '2a', '0x1', '\u0662\u0660', '\n']
    return [(v, resolve(c, v)) for v in vals]


# resolve_menu_input: name matching uses ctx token_normalize_func
def s_rmi_ctx_token_normalize():
    c = click.Choice(['5', 'a', 'b', 'c', 'd', 'e'])
    ctx = click.Context(click.Command('x'), token_normalize_func=lambda s: s.lstrip('0') or '0')
    return [resolve(c, '05', ctx=ctx), resolve(c, '05'), resolve(c, '005', ctx=ctx), resolve(c, '02', ctx=ctx)]


# resolve_menu_input: case_sensitive=False name matching and count
def s_rmi_case_insensitive():
    c = click.Choice(['Red', 'Green'], case_sensitive=False)
    return [resolve(c, 'RED'), resolve(c, 'green'), resolve(c, '2'), resolve(c, '3')]


# resolve_menu_input: single choice message
def s_rmi_single_choice():
    c = click.Choice(['only'])
    return [resolve(c, '1'), resolve(c, '2')]


# prompt(menu=True): menu then prompt without suffix; name accepted
def s_prompt_name():
    return run(prompt_cmd(), input='green\n')


# prompt(menu=True): number accepted, returns original choice
def s_prompt_number():
    return run(prompt_cmd(), input='3\n')


# prompt(menu=True): menu not repeated after errors
def s_prompt_errors_no_repeat():
    return run(prompt_cmd(), input='7\npurple\n0\n1\n')


# prompt(menu=True): show_choices=True suffix never shown
def s_prompt_show_choices_true():
    return run(prompt_cmd(show_choices=True), input='2\n')


# prompt(menu=True): err=True sends menu to stderr
def s_prompt_err_true():
    return run_split(prompt_cmd(err=True), input='9\n2\n')


# prompt(menu=True): err=False menu on stdout
def s_prompt_err_false_split():
    return run_split(prompt_cmd(), input='9\n2\n')


# confirmation_prompt: menu once, numbers equal
def s_prompt_confirmation_ok():
    return run(prompt_cmd(confirmation_prompt=True), input='2\n2\n')


# confirmation_prompt: raw text compared (2 vs green mismatch)
def s_prompt_confirmation_mismatch():
    return run(prompt_cmd(confirmation_prompt=True), input='2\ngreen\nblue\n3\n')


# confirmation_prompt: invalid first value then confirm
def s_prompt_confirmation_invalid_first():
    return run(prompt_cmd(confirmation_prompt=True), input='7\n2\n2\n')


# hide_input: errors masked
def s_prompt_hide_input():
    return run(prompt_cmd(hide_input=True), input='7\npurple\n2\n')


# menu=True with non-Choice type ignored
def s_prompt_non_choice():
    return run(prompt_cmd(type=int), input='x\n2\n')


# value_proc receives the resolved choice
def s_prompt_value_proc():
    seen = []

    def vp(v):
        seen.append(v)
        return v

    r1 = run(prompt_cmd(value_proc=vp), input='2\n')
    r2 = run(prompt_cmd(type=click.Choice(Color), value_proc=vp), input='3\n')
    return (r1, r2, [repr(x) for x in seen])


# value_proc BadParameter prints Error and re-prompts
def s_prompt_value_proc_error():
    def vp(v):
        if v == 'red':
            raise click.BadParameter('red is banned')
        return v

    return run(prompt_cmd(value_proc=vp), input='1\n2\n')


# default preview shown as number; Enter selects it
def s_prompt_default_number():
    return run(prompt_cmd(default='green'), input='\n')


# default preview; typed number overrides
def s_prompt_default_typed():
    return run(prompt_cmd(default='green'), input='1\n')


# default not matching any choice shown raw; Enter errors and re-prompts
def s_prompt_default_invalid():
    return run(prompt_cmd(default='purple'), input='\n3\n')


# default '2' is not a choice: shown raw, empty never a menu number
def s_prompt_default_number_string():
    return run(prompt_cmd(default='2'), input='\n1\n')


# show_default=False: no preview
def s_prompt_show_default_false():
    return run(prompt_cmd(default='green', show_default=False), input='\n')


# empty line without default is not a menu number
def s_prompt_empty_no_default():
    return run(prompt_cmd(), input='\n\n2\n')


# odd inputs at prompt are not menu numbers
def s_prompt_odd_inputs():
    return run(prompt_cmd(), input=' 2\n-1\n\u0662\n1.0\n2\n')


# leading zeros at prompt
def s_prompt_leading_zero():
    return run(prompt_cmd(), input='002\n')


# numeric names at prompt: name wins
def s_prompt_numeric_names():
    return run(prompt_cmd(type=click.Choice(['3', '2', '1'])), input='4\n1\n')


# enum labels by member name; returns enum member
def s_prompt_enum():
    return run(prompt_cmd(type=click.Choice(Color)), input='2\n')


# enum default preview as number
def s_prompt_enum_default():
    return run(prompt_cmd(type=click.Choice(Color), default=Color.BLUE), input='\n')


# case_sensitive=False labels normalized; original returned
def s_prompt_case_insensitive():
    return run(prompt_cmd(type=click.Choice(['Red', 'GREEN'], case_sensitive=False)), input='2\nred\n')


# enum with case_sensitive=False labels
def s_prompt_enum_case_insensitive():
    return run(prompt_cmd(type=click.Choice(Color, case_sensitive=False)), input='green\n')


# prompt signature: menu is last keyword, default False; termui alias
def s_prompt_signature():
    sig = inspect.signature(click.prompt)
    params = list(sig.parameters)
    p = sig.parameters.get('menu')
    return (params[-1], p.default if p else None, p.kind.name if p else None, click.termui.prompt is click.prompt)


# prompt outside any context
def s_prompt_no_context():
    runner = CliRunner()
    with runner.isolation(input='\n') as outs:
        v = click.prompt('Color', type=click.Choice(COLORS), menu=True, default='blue')
        out = outs[0].getvalue().decode()
    return (v, out)


# menu=False unchanged: suffix and number rejection
def s_prompt_menu_false():
    return run(prompt_cmd(menu=False, default='green'), input='2\nblue\n')


# menu omitted defaults to False
def s_prompt_menu_omitted():
    @click.command()
    def cli():
        click.echo(repr(click.prompt('Color', type=click.Choice(COLORS))))

    return run(cli, input='2\nred\n')


# menu width uses context terminal_width in click.prompt
def s_prompt_width_context():
    @click.command(context_settings={'terminal_width': 30})
    def cli():
        v = click.prompt('Pick', type=click.Choice(LONG), menu=True)
        click.echo(v)

    return run(cli, input='3\n')


# Option: prompt_menu stored, default False
def s_opt_attr():
    cmd = opt_cmd()
    return [click.Option(['--x']).prompt_menu, click.Option(['--x'], prompt_menu=True).prompt_menu, cmd.params[0].prompt_menu, opt_cmd(prompt_menu=False).params[0].prompt_menu]


# to_info_dict unchanged: no prompt_menu key
def s_opt_info_dict():
    a = opt_cmd()
    b = opt_cmd(prompt_menu=False)
    ia = a.to_info_dict(click.Context(a))
    ib = b.to_info_dict(click.Context(b))
    d = a.params[0].to_info_dict()
    return (ia == ib, 'prompt_menu' in d, sorted(d))


# spec example
def s_opt_example():
    return run(opt_cmd(default='green'), input='7\n\n')


# option menu: number picks choice
def s_opt_number():
    return run(opt_cmd(default='green'), input='3\n')


# option enum labels and original member
def s_opt_enum_labels():
    return run(opt_cmd(type=click.Choice(Color)), input='1\n')


# option int choices return int
def s_opt_int_choices():
    return [run(opt_cmd(type=click.Choice([10, 20, 30])), input='2\n'), run(opt_cmd(type=click.Choice([10, 20, 30]), default=20), input='\n')]


# option case_sensitive=False labels and default preview
def s_opt_case_insensitive():
    return run(opt_cmd(type=click.Choice(['Red', 'Green', 'Blue'], case_sensitive=False), default='GREEN'), input='\n')


# token_normalize_func inherited from parent group
def s_opt_token_normalize_inherited():
    @click.group(context_settings={'token_normalize_func': str.upper})
    def g():
        pass

    g.add_command(opt_cmd(default='blue'), 'sub')
    return [run(g, ['sub'], input='2\n'), run(g, ['sub'], input='green\n'), run(g, ['sub'], input='\n')]


# menu width: terminal_width
def s_opt_terminal_width():
    return run(opt_cmd(type=click.Choice(LONG), context_settings={'terminal_width': 30}), input='2\n')


# menu width: inherited terminal_width
def s_opt_terminal_width_inherited():
    @click.group(context_settings={'terminal_width': 35})
    def g():
        pass

    g.add_command(opt_cmd(type=click.Choice(LONG)), 'sub')
    return run(g, ['sub'], input='1\n')


# menu width: inherited max_content_width
def s_opt_max_content_width_inherited():
    @click.group(context_settings={'max_content_width': 60, 'terminal_width': 200})
    def g():
        pass

    g.add_command(opt_cmd(type=click.Choice(LONG)), 'sub')
    return run(g, ['sub'], input='1\n')


# menu width: custom Context.formatter_class
def s_opt_formatter_class():
    class NarrowFormatter(click.HelpFormatter):
        def __init__(self, indent_increment=2, width=None, max_width=None):
            super().__init__(indent_increment=indent_increment, width=24, max_width=24)

    class NarrowContext(click.Context):
        formatter_class = NarrowFormatter

    cmd = opt_cmd(type=click.Choice(LONG))
    cmd.context_class = NarrowContext
    return run(cmd, input='2\n')


# show_default custom string
def s_opt_show_default_custom():
    return run(opt_cmd(default='green', show_default='custom'), input='\n')


# show_default=False
def s_opt_show_default_false():
    return run(opt_cmd(default='green', show_default=False), input='\n')


# default preview with numeric names maps to position
def s_opt_default_numeric_names():
    return run(opt_cmd(type=click.Choice(['3', '2', '1']), default='3'), input='\n')


# callable default preview
def s_opt_default_callable():
    return run(opt_cmd(default=lambda: 'blue'), input='\n')


# default_map entry shown as number
def s_opt_default_map_name():
    return run(opt_cmd(context_settings={'default_map': {'color': 'blue'}}), input='\n')


# default_map numeric entry with prompt: raw preview, Enter errors
def s_opt_default_map_number_prompt():
    return run(opt_cmd(context_settings={'default_map': {'color': '2'}}), input='\n1\n')


# callback, function arg, ctx.params get original; source PROMPT
def s_opt_callback_source():
    seen = []

    def cb(ctx, param, value):
        seen.append((repr(value), ctx.get_parameter_source(param.name).name if ctx.get_parameter_source(param.name) else None))
        return value

    @click.command()
    @click.option('--color', type=click.Choice(Color), prompt=True, prompt_menu=True, callback=cb)
    @click.pass_context
    def cli(ctx, color):
        click.echo(repr(color))
        click.echo(repr(ctx.params))
        click.echo(ctx.get_parameter_source('color').name)

    return (run(cli, input='2\n'), seen)


# callback BadParameter prints Error and re-prompts without menu
def s_opt_callback_badparam():
    def cb(ctx, param, value):
        if value == 'red':
            raise click.BadParameter('no red')
        return value

    return run(opt_cmd(callback=cb), input='1\n2\n')


# prompt_menu ignored with multiple
def s_opt_multiple_ignored():
    return run(opt_cmd(multiple=True), input='2\nred\n')


# prompt_menu ignored with nargs=2
def s_opt_nargs2_ignored():
    return run(opt_cmd(nargs=2), input='1 2\nred blue\n')


# prompt_menu ignored for boolean flag
def s_opt_flag_ignored():
    return run(opt_cmd('--flag', is_flag=True, type=click.BOOL), input='y\n')


# prompt_menu ignored without prompt
def s_opt_no_prompt():
    return [run(opt_cmd(prompt=False, required=True)), run(opt_cmd(prompt=False))]


# prompt_menu ignored for non-Choice type
def s_opt_non_choice():
    return run(opt_cmd(type=int), input='x\n2\n')


# prompt_menu=False unchanged prompt and number rejection
def s_opt_prompt_menu_false():
    return run(opt_cmd(default='green', prompt_menu=False), input='2\n\n')


# prompt_required=False: bare flag prompts with menu; values do not
def s_opt_prompt_required_false():
    cmd = opt_cmd(prompt_required=False, default='green')
    return [run(cmd, ['--color'], input='3\n'), run(cmd, ['--color'], input='\n'), run(cmd, ['--color', 'red']), run(cmd, ['--color=red']), run(cmd, [])]


# numbers from CLI rejected
def s_opt_cli_number():
    cmd = opt_cmd()
    return [run(cmd, ['--color', '2']), run(cmd, ['--color=2']), run(cmd, ['--color', '0'])]


# numbers from envvar rejected
def s_opt_envvar_number():
    return [run(opt_cmd(envvar='COLOR'), env={'COLOR': '2'}), run(opt_cmd(envvar='COLOR', prompt=False), env={'COLOR': '2'})]


# numbers from auto envvar rejected
def s_opt_auto_envvar_number():
    return run(opt_cmd(context_settings={'auto_envvar_prefix': 'APP'}), env={'APP_COLOR': '3'})


# envvar name: no menu, no prompt
def s_opt_envvar_name():
    return run(opt_cmd(envvar='COLOR'), env={'COLOR': 'blue'})


# numbers from default_map without prompt rejected
def s_opt_default_map_number_no_prompt():
    return run(opt_cmd(prompt=False, context_settings={'default_map': {'color': '2'}}))


# numeric default without prompt rejected
def s_opt_default_number_no_prompt():
    return run(opt_cmd(prompt=False, default='2'))


# chain mode: each subcommand menu
def s_opt_chain():
    @click.group(chain=True)
    def g():
        pass

    @g.command()
    @click.option('--a', type=click.Choice(COLORS), prompt=True, prompt_menu=True)
    def one(a):
        click.echo(f'a={a}')

    @g.command()
    @click.option('--b', type=click.Choice(['x', 'y']), prompt=True, prompt_menu=True, default='y')
    def two(b):
        click.echo(f'b={b}')

    return [run(g, ['one', 'two'], input='3\n\n'), run(g, ['one', '--a', '1', 'two'], input='1\n')]


# nested groups with nested default_map
def s_opt_nested_group():
    @click.group(context_settings={'default_map': {'inner': {'sub': {'color': 'red'}}}, 'terminal_width': 40})
    def outer():
        pass

    @outer.group()
    def inner():
        pass

    inner.add_command(opt_cmd(), 'sub')
    return [run(outer, ['inner', 'sub'], input='\n'), run(outer, ['inner', 'sub'], input='3\n')]


# help output unchanged
def s_opt_help_unchanged():
    a = run(opt_cmd(default='green', show_default=True, help='Pick a color.'), ['--help'])
    b = run(opt_cmd(default='green', show_default=True, help='Pick a color.', prompt_menu=False), ['--help'])
    return (a, a == b)


# shell completion offers names only
def s_opt_completion():
    cmd = opt_cmd()
    comp = ShellComplete(cmd, {}, 'cli', '_CLI_COMPLETE')
    a = [c.value for c in comp.get_completions(['--color'], '')]
    b = [c.value for c in comp.get_completions(['--color'], 'g')]
    c2 = [c.value for c in comp.get_completions(['--color'], '2')]
    return (a, b, c2)


# standalone_mode=False: return value is original choice; CLI number raises
def s_opt_standalone_false():
    r = CliRunner().invoke(opt_cmd(type=click.Choice(Color)), [], input='2\n', standalone_mode=False)
    r2 = CliRunner().invoke(opt_cmd(), ['--color', '2'], standalone_mode=False)
    return (r.exit_code, repr(r.return_value), r.output, r2.exit_code, type(r2.exception).__name__, str(r2.exception), r2.output)


# option hide_input masks errors
def s_opt_hide_input():
    return run(opt_cmd(hide_input=True), input='7\nblue\n')


# option confirmation compares raw text
def s_opt_confirmation():
    return run(opt_cmd(confirmation_prompt=True), input='2\ngreen\n2\n2\n')


# option hidden confirmation
def s_opt_confirmation_hidden():
    return run(opt_cmd(confirmation_prompt=True, hide_input=True), input='2\n3\n1\n1\n')


# option prompt streams
def s_opt_split_streams():
    return run_split(opt_cmd(), input='5\n2\n')


# Choice messages and convert unchanged
def s_choice_messages_unchanged():
    cmd = opt_cmd()
    ctx = click.Context(cmd)
    p = cmd.params[0]
    c = p.type
    out = {}
    try:
        out['metavar'] = c.get_metavar(p, ctx)
    except TypeError:
        out['metavar'] = c.get_metavar(p)
    try:
        out['missing'] = c.get_missing_message(p, ctx)
    except TypeError:
        out['missing'] = c.get_missing_message(p)
    try:
        out['invalid'] = c.get_invalid_choice_message('2', ctx)
    except TypeError:
        out['invalid'] = c.get_invalid_choice_message('2')
    try:
        out['convert_number'] = c.convert('2', p, ctx)
    except click.BadParameter as e:
        out['convert_number'] = e.message
    out['convert_name'] = c.convert('red', p, ctx)
    return out


# formatter write_usage and write_dl unchanged
def s_unchanged_formatter():
    f = click.HelpFormatter(width=40)
    f.write_usage('cli', '[OPTIONS] COLOR')
    f.write_dl([('--color', 'pick a color from the list of colors here')])
    return f.getvalue()


# hidden int prompt masking unchanged
def s_unchanged_int_hidden():
    return run(prompt_cmd(type=int, hide_input=True), input='x\n3\n')


# int prompt loop unchanged
def s_unchanged_int_loop():
    return run(prompt_cmd(type=int, menu=False), input='x\n\n4\n')


# confirm loop unchanged
def s_unchanged_confirm():
    @click.command()
    def cli():
        click.echo(repr(click.confirm('Go')))

    return run(cli, input='maybe\ny\n')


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
