import dataclasses
import inspect
import os
import tempfile

import click
from click.testing import CliRunner, Result

try:
    from click.testing import PromptRecord
except Exception:  # noqa: BLE001
    PromptRecord = None

FIELDS = ('kind', 'text', 'answer', 'value', 'default', 'default_used', 'attempts', 'errors', 'param', 'command_path', 'err', 'aborted')


def recs(result):
    out = []
    for p in getattr(result, 'prompts', None) or []:
        d = {}
        for f in FIELDS:
            v = getattr(p, f, '<missing>')
            if f == 'errors' and isinstance(v, list):
                v = list(v)
            d[f] = v
        out.append(d)
    return out


def run(cli, args=(), input=None, env=None, runner_kw=None, **kw):
    runner = CliRunner(**(runner_kw or {}))
    r = runner.invoke(cli, list(args), input=input, env=env, **kw)
    try:
        err = r.stderr
    except Exception as e:  # noqa: BLE001
        err = '<' + type(e).__name__ + '>'
    exc = type(r.exception).__name__ if r.exception is not None else None
    return (r.exit_code, r.output, err, exc, recs(r))


# Interface: PromptRecord fields and defaults
def s_promptrecord_fields():
    names = [f.name for f in dataclasses.fields(PromptRecord)]
    a = PromptRecord('prompt', 'x')
    b = PromptRecord('confirm', 'y')
    a.errors.append('e')
    return (names, [getattr(b, n) for n in names], a.errors is b.errors)


# Result(prompts=None/omitted) -> fresh empty list per instance; positional construction; repr
def s_result_default_prompts():
    runner = CliRunner()
    a = Result(runner, b'', b'', b'', None, 0, None)
    b = Result(runner, b'', b'', b'', None, 0, None, None)
    c = Result(runner, b'', b'', b'', None, 0, None, prompts=None)
    return (a.prompts, b.prompts, c.prompts, a.prompts is b.prompts, a.prompts is c.prompts, repr(a))


# Result(prompts=list) keeps given list
def s_result_prompts_kw():
    runner = CliRunner()
    rec = PromptRecord('prompt', 'Q: ', answer='a', value='a')
    r = Result(runner, b'', b'', b'', None, 0, None, prompts=[rec])
    return (len(r.prompts), r.prompts[0].text, r.prompts[0].value, repr(r))


# Example from spec
def s_example():
    @click.command()
    @click.option('--count', type=int, prompt=True)
    def cli(count):
        click.confirm('Continue?')
    return run(cli, input='abc\n3\ny\n')


# text: choice with default
def s_text_choice():
    @click.command()
    def cli():
        click.prompt('Pick', type=click.Choice(['a', 'b']), default='a')
    return run(cli, input='b\n')


# text: custom suffix
def s_text_suffix():
    @click.command()
    def cli():
        click.echo(click.prompt('Name', prompt_suffix='> '))
    return run(cli, input='bob\n')


# text: show_default string
def s_text_show_default_str():
    @click.command()
    def cli():
        click.echo(click.prompt('Name', default='x', show_default='dyn'))
    return run(cli, input='\n')


# text: option with callable default and show_default string; default is resolved value
def s_option_callable_default():
    @click.command()
    @click.option('--name', prompt=True, default=lambda: 'computed', show_default='dyn')
    def cli(name):
        click.echo(name)
    return run(cli, input='\n')


# text: confirm default True / None / show_default False
def s_text_confirm_variants():
    @click.command()
    def cli():
        click.confirm('Go?', default=True)
        click.confirm('Go?', default=None)
        click.confirm('Go?', show_default=False)
    return run(cli, input='y\nn\ny\n')


# text: int default
def s_text_int_default():
    @click.command()
    def cli():
        click.echo(repr(click.prompt('N', default=5, type=int)))
    return run(cli, input='\n')


# text: show_choices False
def s_text_no_choices():
    @click.command()
    def cli():
        click.prompt('Pick', type=click.Choice(['a', 'b']), show_choices=False)
    return run(cli, input='a\n')


# text: no input echo even with echo_stdin
def s_text_echo_stdin():
    @click.command()
    def cli():
        click.prompt('Name')
    return run(cli, input='bob\n', runner_kw={'echo_stdin': True})


# text: ANSI stripped when color=False
def s_ansi_color_false():
    @click.command()
    def cli():
        click.prompt(click.style('Name', fg='red'))
    return run(cli, input='x\n', color=False)


# text: ANSI kept when color=True
def s_ansi_color_true():
    @click.command()
    def cli():
        click.prompt(click.style('Name', fg='red'))
    return run(cli, input='x\n', color=True)


# err=True: text in stderr, err recorded
def s_err_prompt():
    @click.command()
    def cli():
        click.prompt('Name', err=True)
        click.confirm('Ok?', err=True)
    return run(cli, input='x\ny\n')


# err default False recorded
def s_err_false():
    @click.command()
    def cli():
        click.prompt('Name', err=False)
    return run(cli, input='x\n')


# answer: hide_input -> None
def s_hidden_answer():
    @click.command()
    def cli():
        click.echo(click.prompt('Pw', hide_input=True))
    return run(cli, input='secret\n')


# answer/default: hidden with default
def s_hidden_default():
    @click.command()
    def cli():
        click.echo(click.prompt('Pw', hide_input=True, default='pw'))
    return run(cli, input='\n')


# errors: masked error for hidden input
def s_hidden_masked_error():
    @click.command()
    def cli():
        click.echo(click.prompt('N', type=int, hide_input=True))
    return run(cli, input='abc\n3\n')


# errors: confirmation mismatch; attempts excludes confirmation reads
def s_confirmation_mismatch():
    @click.command()
    def cli():
        click.echo(click.prompt('Pw', hide_input=True, confirmation_prompt=True))
    return run(cli, input='a\nb\nc\nc\n')


# Unchanged output: visible confirmation prompt
def s_confirmation_visible():
    @click.command()
    def cli():
        click.echo(click.prompt('V', confirmation_prompt=True))
    return run(cli, input='a\na\n')


# custom confirmation prompt string
def s_confirmation_custom():
    @click.command()
    def cli():
        click.echo(click.prompt('V', confirmation_prompt='Again'))
    return run(cli, input='a\nb\nz\nz\n')


# EOF during confirmation read -> aborted
def s_confirmation_eof():
    @click.command()
    def cli():
        click.prompt('V', confirmation_prompt=True)
    return run(cli, input='a\n')


# attempts: empty re-reads counted
def s_empty_rereads():
    @click.command()
    def cli():
        click.echo(click.prompt('Name'))
    return run(cli, input='\n\nx\n')


# default_used True when empty
def s_default_used():
    @click.command()
    def cli():
        click.echo(click.prompt('Name', default='d'))
    return run(cli, input='\n')


# default_used False when typed same as default
def s_default_typed():
    @click.command()
    def cli():
        click.echo(click.prompt('Name', default='d'))
    return run(cli, input='d\n')


# default_used: last answer decides after an error
def s_default_after_error():
    @click.command()
    def cli():
        click.echo(click.prompt('N', default=4, type=int))
    return run(cli, input='zz\n\n')


# confirm: whitespace-only uses default, answer raw
def s_confirm_whitespace():
    @click.command()
    def cli():
        click.echo(click.confirm('Go?', default=True))
    return run(cli, input='  \n')


# confirm: answer not stripped
def s_confirm_yes_spaces():
    @click.command()
    def cli():
        click.echo(click.confirm('Go?'))
    return run(cli, input=' YES \n')


# confirm: invalid input error
def s_confirm_invalid():
    @click.command()
    def cli():
        click.echo(click.confirm('Go?'))
    return run(cli, input='maybe\ny\n')


# confirm: default None with empty answer -> error, retry
def s_confirm_none_empty():
    @click.command()
    def cli():
        click.echo(click.confirm('Go?', default=None))
    return run(cli, input='\nn\n')


# confirm: bare confirm default False used
def s_confirm_bare_default():
    @click.command()
    def cli():
        click.echo(click.confirm('Go?'))
    return run(cli, input='\n')


# confirm abort=True resolves False
def s_confirm_abort():
    @click.command()
    def cli():
        click.confirm('Go?', abort=True)
        click.echo('after')
    return run(cli, input='n\n')


# confirm abort=True resolves True
def s_confirm_abort_true():
    @click.command()
    def cli():
        click.confirm('Go?', abort=True)
        click.echo('after')
    return run(cli, input='y\n')


# confirm EOF
def s_confirm_eof():
    @click.command()
    def cli():
        click.confirm('Go?', default=True)
    return run(cli, input='')


# EOF on first prompt read
def s_prompt_eof():
    @click.command()
    def cli():
        click.prompt('Name', default='d')
    return run(cli, input='')


# EOF after an error: attempts include EOF read
def s_prompt_eof_after_error():
    @click.command()
    def cli():
        click.prompt('N', type=int)
    return run(cli, input='abc\n')


# EOF after empty re-read
def s_prompt_eof_after_empty():
    @click.command()
    def cli():
        click.prompt('N')
    return run(cli, input='\n')


# value_proc raising Abort -> aborted
def s_value_proc_abort():
    def vp(v):
        raise click.Abort()
    @click.command()
    def cli():
        click.prompt('V', value_proc=vp)
    return run(cli, input='x\n')


# value_proc raising KeyboardInterrupt -> aborted
def s_value_proc_kbi():
    def vp(v):
        raise KeyboardInterrupt()
    @click.command()
    def cli():
        click.prompt('V', value_proc=vp)
    return run(cli, input='x\n')


# value_proc raising ValueError -> kept, aborted False
def s_value_proc_valueerror():
    def vp(v):
        raise ValueError('nope')
    @click.command()
    def cli():
        click.prompt('V', value_proc=vp)
    return run(cli, input='x\n')


# value_proc custom success
def s_value_proc_ok():
    @click.command()
    def cli():
        click.echo(click.prompt('V', value_proc=lambda s: s.upper() * 2))
    return run(cli, input='ab\n')


# param: option name differs from flag
def s_param_name():
    @click.command()
    @click.option('--user-name', 'uname', prompt=True)
    def cli(uname):
        click.echo(uname)
    return run(cli, input='bob\n')


# param: default option name
def s_param_default_name():
    @click.command()
    @click.option('--user-name', prompt='Who')
    def cli(user_name):
        click.echo(user_name)
    return run(cli, input='bob\n')


# nested prompt inside option callback: order, param None inner, value after callback
def s_option_callback_nested():
    def cb(ctx, param, value):
        extra = click.prompt('Extra')
        return value + '-' + extra
    @click.command()
    @click.option('--name', prompt=True, callback=cb)
    def cli(name):
        click.echo(name)
    return run(cli, input='x\ny\n')


# callback runs on each attempt (BadParameter re-prompts)
def s_callback_each_attempt():
    calls = []
    def cb(ctx, param, value):
        calls.append(value)
        if value == 'bad':
            raise click.BadParameter('bad value')
        return value
    @click.command()
    @click.option('--name', prompt=True, callback=cb)
    def cli(name):
        click.echo(name)
    res = run(cli, input='bad\ngood\n')
    return (res, calls)


# conversion runs on each attempt
def s_conversion_each_attempt():
    calls = []
    class T(click.ParamType):
        name = 't'
        def convert(self, value, param, ctx):
            calls.append(value)
            if value != 'ok':
                self.fail('not ok: ' + str(value), param, ctx)
            return value
    @click.command()
    @click.option('--v', type=T(), prompt=True)
    def cli(v):
        click.echo(v)
    res = run(cli, input='a\nok\n')
    return (res, calls)


# Other exception from option callback during prompt
def s_callback_runtime_error():
    def cb(ctx, param, value):
        raise RuntimeError('boom')
    @click.command()
    @click.option('--name', prompt=True, callback=cb)
    def cli(name):
        pass
    return run(cli, input='x\n')


# argument callback prompting -> param None
def s_argument_callback_prompt():
    def cb(ctx, param, value):
        return value + click.prompt('More')
    @click.command()
    @click.argument('x', callback=cb)
    def cli(x):
        click.echo(x)
    return run(cli, ['a'], input='b\n')


# command_path nested group
def s_command_path_nested():
    @click.group()
    def cli():
        click.prompt('G')
    @cli.group()
    def a():
        pass
    @a.command()
    @click.option('--n', prompt=True)
    def b(n):
        click.prompt('Inner')
    return run(cli, ['a', 'b'], input='1\n2\n3\n')


# command_path None if no context active
def s_command_path_none():
    class C(click.Command):
        def main(self, *a, **k):
            click.prompt('Pre')
            return super().main(*a, **k)
    def cb():
        click.prompt('In')
    cli = C('cli', callback=cb)
    return run(cli, input='a\nb\n')


# result_callback prompt command_path
def s_result_callback_prompt():
    @click.group()
    def cli():
        pass
    @cli.result_callback()
    def done(rv):
        click.prompt('Final')
    @cli.command()
    def sub():
        click.prompt('Sub')
    return run(cli, ['sub'], input='a\nb\n')


# records kept on non-zero exit
def s_nonzero_exit():
    @click.command()
    @click.pass_context
    def cli(ctx):
        click.prompt('A')
        ctx.exit(3)
    return run(cli, input='a\n')


# records kept on exception
def s_exception_after_prompt():
    @click.command()
    def cli():
        click.confirm('A?')
        raise RuntimeError('x')
    return run(cli, input='y\n')


# click.termui.* direct calls recorded
def s_termui_direct():
    @click.command()
    def cli():
        click.termui.prompt('P')
        click.termui.confirm('C?')
    return run(cli, input='p\ny\n')


# outside invoke: nothing recorded; isolation 3-tuple
def s_outside_invoke():
    runner = CliRunner()
    with runner.isolation(input='x\n') as t:
        n = len(t)
        v = click.prompt('Q')
    @click.command()
    def cli():
        click.echo('hi')
    r = runner.invoke(cli, [])
    return (n, v, recs(r), r.output)


# isolation restores prompt funcs
def s_isolation_restores():
    before_v = click.termui.visible_prompt_func
    before_h = click.termui.hidden_prompt_func
    runner = CliRunner()
    with runner.isolation(input='x\n'):
        inside = click.termui.visible_prompt_func is before_v
    @click.command()
    def cli():
        click.prompt('Q')
    runner.invoke(cli, [], input='y\n')
    return (inside, click.termui.visible_prompt_func is before_v, click.termui.hidden_prompt_func is before_h)


# each Result has own list
def s_separate_results():
    @click.command()
    def cli():
        click.prompt('Q')
    runner = CliRunner()
    r1 = runner.invoke(cli, [], input='a\n')
    r2 = runner.invoke(cli, [], input='b\n')
    r3 = runner.invoke(cli, [], input='c\n')
    return (r1.prompts is r2.prompts, [len(r.prompts) for r in (r1, r2, r3)], [r.prompts[0].value for r in (r1, r2, r3)])


# value from command line -> no record
def s_cmdline_no_record():
    @click.command()
    @click.option('--name', prompt=True)
    def cli(name):
        click.echo(name)
    return run(cli, ['--name', 'z'])


# envvar -> no record
def s_envvar_no_record():
    @click.command()
    @click.option('--name', prompt=True, envvar='PROBE_NAME_X')
    def cli(name):
        click.echo(name)
    return run(cli, env={'PROBE_NAME_X': 'z'})


# auto_envvar_prefix -> no record
def s_auto_envvar_no_record():
    @click.command()
    @click.option('--name', prompt=True)
    def cli(name):
        click.echo(name)
    return run(cli, env={'PRB_NAME': 'z'}, auto_envvar_prefix='PRB')


# flag via envvar with prompt -> no record
def s_flag_envvar_no_record():
    @click.command()
    @click.option('--force/--no-force', prompt=True, envvar='PROBE_FORCE_X')
    def cli(force):
        click.echo(repr(force))
    return run(cli, env={'PROBE_FORCE_X': '1'})


# default_map -> prompted, default from map, source PROMPT
def s_default_map():
    @click.command()
    @click.option('--name', prompt=True, default='pd')
    @click.pass_context
    def cli(ctx, name):
        click.echo(name + ' ' + ctx.get_parameter_source('name').name)
    return run(cli, input='\n', default_map={'name': 'dm'})


# param default -> prompted, source PROMPT
def s_param_default_prompted():
    @click.command()
    @click.option('--name', prompt=True, default='pd')
    @click.pass_context
    def cli(ctx, name):
        click.echo(name + ' ' + ctx.get_parameter_source('name').name)
    return run(cli, input='typed\n')


# prompt_required=False: --name alone
def s_prompt_not_required_alone():
    @click.command()
    @click.option('--name', prompt=True, prompt_required=False, default='d')
    def cli(name):
        click.echo(repr(name))
    return run(cli, ['--name'], input='v\n')


# prompt_required=False: --name=x
def s_prompt_not_required_eq():
    @click.command()
    @click.option('--name', prompt=True, prompt_required=False)
    def cli(name):
        click.echo(repr(name))
    return run(cli, ['--name=x'], input='v\n')


# prompt_required=False: --name x
def s_prompt_not_required_sep():
    @click.command()
    @click.option('--name', prompt=True, prompt_required=False)
    def cli(name):
        click.echo(repr(name))
    return run(cli, ['--name', 'x'], input='v\n')


# prompt_required=False: absent -> no prompt
def s_prompt_not_required_absent():
    @click.command()
    @click.option('--name', prompt=True, prompt_required=False)
    def cli(name):
        click.echo(repr(name))
    return run(cli, [], input='v\n')


# boolean flag prompt default False
def s_bool_flag_false():
    @click.command()
    @click.option('--force/--no-force', prompt=True, default=False)
    def cli(force):
        click.echo(repr(force))
    return run(cli, input='y\n')


# boolean flag prompt default True, empty answer
def s_bool_flag_true():
    @click.command()
    @click.option('--force/--no-force', prompt=True, default=True)
    def cli(force):
        click.echo(repr(force))
    return run(cli, input='\n')


# boolean flag prompt default None
def s_bool_flag_none():
    @click.command()
    @click.option('--force/--no-force', prompt=True, default=None)
    def cli(force):
        click.echo(repr(force))
    return run(cli, input='n\n')


# single is_flag with prompt
def s_single_flag_prompt():
    @click.command()
    @click.option('--yes', is_flag=True, prompt='Sure')
    def cli(yes):
        click.echo(repr(yes))
    return run(cli, input='yes\n')


# order: eager first, then command-line order, then declaration order
def s_order_eager_cmdline_decl():
    @click.command()
    @click.option('--x', prompt=True, prompt_required=False)
    @click.option('--w', prompt=True)
    @click.option('--y', prompt=True, prompt_required=False)
    @click.option('--z', prompt=True, prompt_required=False)
    @click.option('--e', prompt=True, is_eager=True)
    def cli(x, w, y, z, e):
        click.echo(repr((x, w, y, z, e)))
    res = run(cli, ['--z', '--y'], input='1\n2\n3\n4\n')
    return (res[0], res[1], [(p['param'], p['value']) for p in res[4]])


# order: declaration order
def s_order_declaration():
    @click.command()
    @click.option('--b', prompt=True)
    @click.option('--a', prompt=True)
    @click.option('--c', prompt=True)
    def cli(b, a, c):
        pass
    res = run(cli, input='1\n2\n3\n')
    return [(p['param'], p['text'], p['value']) for p in res[4]]


# chain mode: option prompts first in subcommand order
def s_chain_order():
    @click.group(chain=True)
    def cli():
        pass
    @cli.command()
    @click.option('--a', prompt=True)
    def one(a):
        click.prompt('in one')
    @cli.command()
    @click.option('--b', prompt=True)
    def two(b):
        click.prompt('in two')
    return run(cli, ['one', 'two'], input='1\n2\n3\n4\n')


# chain mode repeated subcommand
def s_chain_repeat():
    @click.group(chain=True)
    def cli():
        click.confirm('Start?')
    @cli.command()
    @click.option('--a', prompt=True)
    def one(a):
        click.echo('one ' + a)
    res = run(cli, ['one', 'one'], input='y\nA\nB\n')
    return (res[0], res[1], [(p['kind'], p['text'], p['value'], p['param'], p['command_path']) for p in res[4]])


# nargs=2 option prompt
def s_nargs_prompt():
    @click.command()
    @click.option('--p', nargs=2, type=int, prompt=True)
    def cli(p):
        click.echo(repr(p))
    return run(cli, input='1 2\n')


# multiple option prompt
def s_multiple_prompt():
    @click.command()
    @click.option('--m', multiple=True, prompt=True)
    def cli(m):
        click.echo(repr(m))
    return run(cli, input='a\n')


# help output: no prompts
def s_help_no_prompts():
    @click.command()
    @click.option('--name', prompt=True, help='The name.')
    def cli(name):
        pass
    return run(cli, ['--help'])


# shell completion: no prompts
def s_completion_no_prompts():
    @click.command()
    @click.option('--name', prompt=True)
    @click.option('--other')
    def cli(name, other):
        pass
    env = {'_CLI_COMPLETE': 'bash_complete', 'COMP_WORDS': 'cli --', 'COMP_CWORD': '1'}
    return run(cli, prog_name='cli', env=env)


# standalone_mode=False success
def s_standalone_false_ok():
    @click.command()
    @click.option('--n', type=int, prompt=True)
    def cli(n):
        return n * 2
    runner = CliRunner()
    r = runner.invoke(cli, [], input='x\n4\n', standalone_mode=False)
    return (r.exit_code, r.return_value, r.output, recs(r))


# standalone_mode=False abort on EOF
def s_standalone_false_eof():
    @click.command()
    @click.option('--n', type=int, prompt=True)
    def cli(n):
        return n
    runner = CliRunner()
    r = runner.invoke(cli, [], input='', standalone_mode=False)
    return (r.exit_code, type(r.exception).__name__ if r.exception else None, r.output, recs(r))


# to_info_dict keys unchanged
def s_to_info_dict_keys():
    @click.command()
    @click.option('--name', prompt=True)
    @click.option('--f/--no-f', prompt=True)
    def cli(name, f):
        pass
    ctx = click.Context(cli)
    info = cli.to_info_dict(ctx)
    return (sorted(info.keys()), [sorted(p.keys()) for p in info['params']])


# signatures unchanged
def s_signatures():
    return (str(inspect.signature(click.prompt)), str(inspect.signature(click.confirm)), str(inspect.signature(CliRunner.invoke)), click.termui.prompt is click.prompt, click.termui.confirm is click.confirm)


# Result repr after invoke
def s_result_repr():
    @click.command()
    def cli():
        click.prompt('Q')
    runner = CliRunner()
    r1 = runner.invoke(cli, [], input='a\n')
    r2 = runner.invoke(cli, [], input='')
    return (repr(r1), repr(r2))


# Result stderr contains Aborted on EOF
def s_abort_stderr():
    @click.command()
    def cli():
        click.prompt('Q', err=True)
    runner = CliRunner()
    r = runner.invoke(cli, [], input='')
    return (r.exit_code, r.stdout, r.stderr, r.output, recs(r))


# multiple prompts with mixed kinds and record count
def s_many_prompts():
    @click.command()
    def cli():
        for i in range(3):
            click.prompt('P%d' % i, default=i)
            click.confirm('C%d' % i, default=bool(i % 2))
    res = run(cli, input='\nx\n7\n\n\ny\n')
    return (res[0], [(p['kind'], p['text'], p['answer'], p['value'], p['default'], p['default_used'], p['attempts'], p['errors']) for p in res[4]])


# choice invalid answer error
def s_choice_invalid():
    @click.command()
    def cli():
        click.prompt('Pick', type=click.Choice(['a', 'b']))
    return run(cli, input='c\na\n')


# prompt in group callback with subcommand option prompt
def s_group_then_sub():
    @click.group()
    @click.option('--g', prompt=True)
    def cli(g):
        click.prompt('In group')
    @cli.command()
    @click.option('--s', prompt=True)
    def sub(s):
        pass
    res = run(cli, ['sub'], input='1\n2\n3\n')
    return (res[0], [(p['text'], p['param'], p['command_path']) for p in res[4]])


# hidden option prompt with confirmation and type int
def s_hidden_option_confirm():
    @click.command()
    @click.option('--pin', type=int, prompt=True, hide_input=True, confirmation_prompt=True)
    def cli(pin):
        click.echo(repr(pin))
    return run(cli, input='x\n12\n13\n12\n12\n')


# tempfile-based: File type option prompt
def s_file_option_prompt():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'f.txt')
        with open(path, 'w') as fh:
            fh.write('data')
        @click.command()
        @click.option('--src', type=click.Path(exists=True), prompt=True)
        def cli(src):
            click.echo(os.path.basename(src))
        res = run(cli, input=os.path.join(d, 'missing') + '\n' + path + '\n')
        return (res[0], res[1].replace(d, '<D>'), [(p['attempts'], len(p['errors']), p['param'], os.path.basename(p['value'] or '')) for p in res[4]])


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
