import click
from click.testing import CliRunner
from click.shell_completion import ShellComplete


def _names(ctx, param, incomplete):
    return [n for n in ['alice', 'status', 'bob'] if n.startswith(incomplete)]


def build(default=True, name=None, chain=False, hidden=False, deprecated=False,
          doc='Run the thing.', short_help=None, group_kw=None, add_default=True):
    @click.group(chain=chain, **(group_kw or {}))
    @click.option('--verbose', '-v', is_flag=True)
    @click.option('--level', type=int, default=0)
    @click.pass_context
    def cli(ctx, verbose, level):
        click.echo(f'cli verbose={verbose} level={level} sub={ctx.invoked_subcommand}')

    @click.command('run', hidden=hidden, deprecated=deprecated, help=doc, short_help=short_help)
    @click.option('--fast', '-f', is_flag=True)
    @click.option('--count', type=int, default=0)
    @click.option('--tag', multiple=True)
    @click.argument('name', required=False, shell_complete=_names)
    @click.pass_context
    def run(ctx, fast, count, tag, name):
        click.echo(f'run info={ctx.info_name} fast={fast} count={count} tag={list(tag)} name={name}')
        return f'run:{name}'

    @click.command('status', help='Show status.')
    def status():
        click.echo('status')
        return 'status-rv'

    if add_default:
        if default:
            cli.add_command(run, name=name, default=True)
        else:
            cli.add_command(run, name=name)
    cli.add_command(status)
    return cli


def build_nested():
    @click.group()
    def outer():
        click.echo(f'outer sub={click.get_current_context().invoked_subcommand}')

    @outer.group(default=True, help='Inner group.')
    @click.pass_context
    def inner(ctx):
        click.echo(f'inner sub={ctx.invoked_subcommand}')

    @inner.command(default=True, help='Leaf cmd.')
    @click.option('--deep', is_flag=True)
    @click.argument('x', required=False)
    def leaf(deep, x):
        click.echo(f'leaf x={x} deep={deep}')

    @outer.command(help='Other cmd.')
    def other():
        click.echo('other')

    return outer


def build_cc(default='run'):
    s1 = click.Group('s1')
    s2 = click.Group('s2')

    @s1.command(help='Status.')
    def status():
        click.echo('status')

    @s2.command(help='Run it.')
    @click.argument('name', required=False)
    def run(name):
        click.echo(f'run name={name}')

    return click.CommandCollection('cc', sources=[s1, s2], default_command=default)


def inv(cli, args, prog='cli', **kw):
    r = CliRunner().invoke(cli, args, prog_name=prog, **kw)
    return (r.exit_code, r.output)


def inv_sa(cli, args, **kw):
    r = CliRunner().invoke(cli, args, prog_name='cli', standalone_mode=False, **kw)
    exc = type(r.exception).__name__ if r.exception is not None else None
    return (r.exit_code, r.output, r.return_value, exc)


def comp(cli, args, inc):
    sc = ShellComplete(cli, {}, 'cli', '_CLI_COMPLETE')
    return [(i.value, i.type, i.help) for i in sc.get_completions(args, inc)]


def make_rc(seen):
    def rc(rv, **kw):
        seen.append(rv)
        return ('rc', rv)
    return rc


def _resolve(cli, args, **ctxkw):
    ctx = click.Context(cli, info_name='cli', **ctxkw)
    try:
        n, c, a = cli.resolve_command(ctx, list(args))
        return [n, c.name if c is not None else None, a]
    except click.ClickException as e:
        return ['ERR', type(e).__name__, e.format_message()]


# Setting the default: constructor stores name unvalidated
def s_ctor_unvalidated():
    g = click.Group('g', default_command='later')
    return [g.default_command, g.list_commands(click.Context(g))]


# Setting the default: command can be added later
def s_ctor_add_later():
    g = click.Group('g', default_command='later')

    @click.command('later')
    @click.argument('x', required=False)
    def later(x):
        click.echo(f'later x={x}')

    g.add_command(later)
    return inv(g, ['hello'])


# Setting the default: click.group(default_command=...)
def s_decorator_default_command():
    @click.group(default_command='run')
    def cli():
        pass
    return [cli.default_command, type(cli).__name__]


# No default set: attribute is None
def s_default_none():
    return [click.Group().default_command, build(default=False).default_command]


# default=True sets registered name (cmd.name)
def s_add_default_true_name():
    g = click.Group('g')
    g.add_command(click.Command('run'), default=True)
    return [g.default_command, sorted(g.commands)]


# default=True with explicit name uses registered name
def s_add_default_custom_name():
    g = click.Group('g')
    g.add_command(click.Command('run'), name='go', default=True)
    return [g.default_command, sorted(g.commands)]


# default=True replaces previous default
def s_add_default_replaces():
    g = click.Group('g')
    g.add_command(click.Command('a'), default=True)
    g.add_command(click.Command('b'), default=True)
    return g.default_command


# default=False leaves default unchanged
def s_add_default_false_keeps():
    g = click.Group('g', default_command='x')
    g.add_command(click.Command('a'), default=False)
    g.add_command(click.Command('b'))
    return g.default_command


# Group.command(default=True) with and without explicit name
def s_command_decorator_default():
    g = click.Group('g')
    out = []

    @g.command(default=True)
    def hello():
        pass
    out.append(g.default_command)

    @g.command('hi', default=True)
    def other():
        pass
    out.append(g.default_command)
    out.append(sorted(g.commands))
    return out


# default is never passed to cls (command)
def s_default_not_passed_to_cls():
    seen = []

    class Rec(click.Command):
        def __init__(self, *a, **kw):
            seen.append('default' in kw)
            super().__init__(*a, **kw)

    g = click.Group('g')

    @g.command(cls=Rec, default=True)
    def a():
        pass

    @g.command(cls=Rec, default=False)
    def b():
        pass
    return [g.default_command, seen]


# Group.group(default=True), default not passed to cls
def s_group_decorator_default():
    seen = []

    class RecG(click.Group):
        def __init__(self, *a, **kw):
            seen.append(('default' in kw, kw.get('default_command')))
            super().__init__(*a, **kw)

    g = click.Group('g')

    @g.group(cls=RecG, default=True)
    def sub():
        pass

    @g.group('other', cls=RecG, default=False)
    def other():
        pass
    return [g.default_command, seen, sub.default_command]


# CommandCollection default_command attribute
def s_cc_attr():
    cc = click.CommandCollection(sources=[], default_command='x')
    cc2 = click.CommandCollection(sources=[])
    before = cc2.default_command
    nb = cc2.no_args_is_help
    cc2.default_command = 'y'
    return [cc.default_command, before, nb, cc2.default_command, cc2.no_args_is_help]


# No default: positional constructor parameters unchanged
def s_positional_ctor():
    g = click.Group('g', None, True, None, 'SUB', True)
    return [g.name, g.invoke_without_command, g.no_args_is_help, g.subcommand_metavar, g.chain, g.default_command]


# no_args_is_help evaluated on each read
def s_no_args_is_help_reads():
    out = []
    g = click.Group('g')
    out.append(g.no_args_is_help)
    g.default_command = 'x'
    out.append(g.no_args_is_help)
    g.default_command = None
    out.append(g.no_args_is_help)
    out.append(click.Group('g', invoke_without_command=True).no_args_is_help)
    out.append(click.Group('g', invoke_without_command=True, default_command='x').no_args_is_help)
    out.append(click.Group('g', no_args_is_help=True, default_command='x').no_args_is_help)
    out.append(click.Group('g', no_args_is_help=False).no_args_is_help)
    out.append(click.Group('g', no_args_is_help=None, default_command='x').no_args_is_help)
    out.append(click.Group('g', default_command='nope').no_args_is_help)
    return out


# no_args_is_help explicit True still shows help with default
def s_no_args_is_help_true_shows_help():
    return inv(build(group_kw={'no_args_is_help': True}), [])


# no_args_is_help explicit False with default: default runs
def s_no_args_is_help_false_runs():
    return inv(build(group_kw={'no_args_is_help': False}), [])


# First token unmatched -> default gets all tokens
def s_dispatch_positional():
    return inv(build(), ['alice'])


# Unknown option -> default
def s_dispatch_option():
    return inv(build(), ['--fast'])


# Group options consumed, rest to default
def s_dispatch_group_then_default():
    return inv(build(), ['--verbose', '--level', '2', '--fast', 'bob'])


# Unknown options passed in original order, group options consumed
def s_dispatch_interleaved():
    return inv(build(), ['--tag=x', '--verbose', '--tag=y', '--level', '3', 'bob'])


# Unknown option before group option
def s_dispatch_unknown_then_group():
    return inv(build(), ['--fast', '-v', '--count=4'])


# Unknown option with separate value
def s_dispatch_unknown_with_value():
    return inv(build(), ['--count', '3', 'alice'])


# Short unknown option
def s_dispatch_short_unknown():
    return inv(build(), ['-f', '-v'])


# Exact name wins over default
def s_dispatch_exact():
    return inv(build(), ['status'])


# Registered name of default typed explicitly
def s_dispatch_by_name():
    return inv(build(), ['run', 'x'])


# Close-but-unknown token goes to default (no suggestion error)
def s_dispatch_near_miss():
    return inv(build(), ['stat'])


# Empty args: default runs with no args
def s_dispatch_empty():
    return inv(build(), [])


# Empty args regardless of invoke_without_command
def s_dispatch_empty_iwc():
    return inv(build(group_kw={'invoke_without_command': True}), [])


# Only group options: default runs
def s_dispatch_only_group_opts():
    return inv(build(), ['--verbose'])


# token_normalize_func before default
def s_token_normalize():
    cli = build(group_kw={'context_settings': {'token_normalize_func': str.lower}})
    return [inv(cli, ['STATUS']), inv(cli, ['RUN', 'x']), inv(cli, ['ALICE'])]


# result callback gets default return value; main returns it
def s_result_callback_default():
    seen = []
    cli = build(group_kw={'result_callback': make_rc(seen)})
    r = inv_sa(cli, ['alice'])
    return [r, seen]


# result callback with empty args
def s_result_callback_empty():
    seen = []
    cli = build(group_kw={'result_callback': make_rc(seen)})
    return [inv_sa(cli, []), seen]


# Unknown to both: default NoSuchOption after group callback (spec example)
def s_unknown_both():
    return inv(build(), ['--bogus'])


# Unknown option after positional goes to default
def s_unknown_after_value():
    return inv(build(), ['alice', '--bogus'])


# Group option after positional belongs to default (all remaining tokens)
def s_group_opt_after_value():
    return inv(build(), ['alice', '--verbose'])


# --help after positional -> default help
def s_help_after_value():
    return inv(build(), ['alice', '--help'])


# --help after unknown option is group option -> group help
def s_help_after_unknown():
    return inv(build(), ['--fast', '--help'])


# standalone_mode=False error: exception type and its context
def s_sa_error_ctx():
    r = CliRunner().invoke(build(), ['--bogus'], prog_name='cli', standalone_mode=False)
    e = r.exception
    return [r.output, type(e).__name__, e.ctx.info_name if getattr(e, 'ctx', None) else None,
            e.ctx.command_path if getattr(e, 'ctx', None) else None]


# standalone_mode=False return value
def s_sa_return():
    return [inv_sa(build(), ['alice']), inv_sa(build(), [])]


# No default: unknown option raises at group
def s_no_default_unknown_option():
    return inv(build(default=False), ['--bogus'])


# No default: No such command suggestion
def s_no_default_suggestion():
    return inv(build(default=False), ['stat'])


# No default: empty args shows help
def s_no_default_empty():
    return inv(build(default=False), [])


# No default, invoke_without_command: group only
def s_no_default_iwc():
    return inv(build(default=False, group_kw={'invoke_without_command': True}), [])


# Unresolvable default: like no default except no_args_is_help
def s_unresolvable():
    cli = build(add_default=False, group_kw={'default_command': 'nope'})
    return [inv(cli, []), inv(cli, ['alice']), inv(cli, ['--bogus']), inv(cli, ['--help'])]


# Default attribute assigned after construction, and cleared
def s_assign_after():
    cli = build(default=False)
    cli.default_command = 'run'
    a = inv(cli, ['alice'])
    cli.default_command = None
    b = inv(cli, ['alice'])
    return [a, b]


# resolve_command returns registered name and unchanged args
def s_resolve_basic():
    cli = build()
    return [_resolve(cli, ['alice', '--fast']), _resolve(cli, ['--fast', 'x']), _resolve(cli, ['status', 'x'])]


# resolve_command with custom registered name
def s_resolve_custom_name():
    return _resolve(build(name='go'), ['alice', 'b'])


# resolve_command in resilient parsing
def s_resolve_resilient():
    cli = build()
    return [_resolve(cli, ['--zzz', 'q'], resilient_parsing=True), _resolve(build(default=False), ['alice'], resilient_parsing=True)]


# resolve_command chain mode and no default raise
def s_resolve_raises():
    return [_resolve(build(chain=True), ['alice']), _resolve(build(default=False), ['alice']),
            _resolve(build(add_default=False, group_kw={'default_command': 'nope'}), ['alice'])]


# Chain: no tokens -> default runs, '*' and one-element list
def s_chain_empty():
    seen = []
    cli = build(chain=True, group_kw={'result_callback': make_rc(seen)})
    return [inv_sa(cli, []), seen]


# Chain: only group options -> default runs
def s_chain_group_opts_only():
    return inv(build(chain=True), ['--verbose'])


# Chain: unknown token -> NoSuchCommand, usage with or line
def s_chain_unknown_token():
    return inv(build(chain=True), ['alice'])


# Chain: unknown option -> NoSuchOption at group
def s_chain_unknown_option():
    return inv(build(chain=True), ['--verbose', '--fast'])


# Chain: explicit commands, default not added
def s_chain_explicit():
    seen = []
    cli = build(chain=True, group_kw={'result_callback': make_rc(seen)})
    return [inv_sa(cli, ['status', 'run', 'x']), seen]


# Chain: --help usage
def s_chain_help():
    return inv(build(chain=True), ['--help'])


# Help rows and or-line
def s_help_main():
    return inv(build(), ['--help'])


# No default: single usage line
def s_help_no_default():
    return inv(build(default=False), ['--help'])


# Help row with custom registered name
def s_help_custom_name():
    return inv(build(name='go'), ['--help'])


# Help row after (DEPRECATED)
def s_help_deprecated():
    return inv(build(deprecated=True), ['--help'])


# Help row with no short help
def s_help_no_short_help():
    return inv(build(doc=None), ['--help'])


# Help row with explicit short_help
def s_help_explicit_short():
    return inv(build(short_help='Quick.'), ['--help'])


# Help row with long help text
def s_help_long_doc():
    return inv(build(doc='Run the thing with a very long description that will definitely be truncated by click here.'), ['--help'])


# Hidden default: no row, no or-line, dispatch works
def s_hidden_default():
    cli = build(hidden=True)
    return [inv(cli, ['--help']), inv(cli, ['alice']), inv(cli, [])]


# Default's own help unchanged
def s_help_default_own():
    return [inv(build(), ['run', '--help']), inv(build(name='go'), ['go', '--help'])]


# Usage or-line for a group default
def s_help_default_is_group():
    @click.group()
    def cli():
        pass

    @cli.group(default=True, help='Sub group.')
    def sub():
        pass

    @sub.command()
    def leaf():
        pass
    return inv(cli, ['--help'])


# get_usage includes or-line
def s_get_usage():
    out = []
    for cli in (build(), build(default=False), build(name='go'), build(hidden=True)):
        ctx = click.Context(cli, info_name='cli')
        out.append(cli.get_usage(ctx))
    return out


# Group usage error includes or-line
def s_usage_error_group():
    return inv(build(), ['--level', 'x'])


# write_usage_alternative identical to write_usage with prefix
def s_wua_equiv():
    out = []
    cases = [('cli', '[OPTIONS] [NAME]'), ('cli', ''), ('a very long program name sub', ' '.join('[ARG%d]' % i for i in range(30)))]
    for prog, args in cases:
        f1 = click.HelpFormatter(width=60)
        f1.write_usage_alternative(prog, args)
        f2 = click.HelpFormatter(width=60)
        f2.write_usage(prog, args, prefix='   or: ')
        out.append([f1.getvalue() == f2.getvalue(), f1.getvalue()])
    return out


# write_usage_alternative default args and indentation
def s_wua_default_and_indent():
    f1 = click.HelpFormatter(width=50)
    f1.write_usage_alternative('tool')
    f2 = click.HelpFormatter(width=50)
    f2.indent()
    f2.write_usage_alternative('tool', '[X]')
    f3 = click.HelpFormatter(width=50)
    f3.indent()
    f3.write_usage('tool', '[X]', prefix='   or: ')
    return [f1.getvalue(), f2.getvalue(), f2.getvalue() == f3.getvalue()]


# Completion: group items then default items, dup dropped, suffix
def s_comp_top_empty():
    return comp(build(), [], '')


# Completion: options merged
def s_comp_top_dash():
    return comp(build(), [], '-')


# Completion: prefix filtering and dedupe
def s_comp_top_prefixes():
    return [comp(build(), [], 'a'), comp(build(), [], 's'), comp(build(), [], 'r')]


# Completion: no default unchanged
def s_comp_no_default():
    return [comp(build(default=False), [], ''), comp(build(default=False), [], '-')]


# Completion: empty help -> (default)
def s_comp_no_help():
    return comp(build(doc=None), [], '')


# Completion: hidden default no merge
def s_comp_hidden():
    return [comp(build(hidden=True), [], ''), comp(build(hidden=True), [], '-')]


# Completion: cli --fast <TAB> completes inside default
def s_comp_after_unknown_opt():
    return [comp(build(), ['--fast'], ''), comp(build(), ['--fast'], '-')]


# Completion: cli value <TAB> completes inside default
def s_comp_after_value():
    return [comp(build(), ['alice'], '-'), comp(build(), ['alice'], '')]


# Completion: after group option still at group level with merge
def s_comp_after_group_opt():
    return comp(build(), ['--verbose'], '')


# Completion: explicit subcommand unaffected
def s_comp_explicit_sub():
    return [comp(build(), ['status'], '-'), comp(build(), ['run'], '')]


# Completion: custom registered name
def s_comp_custom_name():
    return comp(build(name='go'), [], '')


# Completion: unresolvable default no merge
def s_comp_unresolvable():
    return comp(build(add_default=False, group_kw={'default_command': 'nope'}), [], '')


# Registered name: info_name and invoked_subcommand
def s_name_info():
    return [inv(build(name='go'), ['alice']), inv(build(name='go'), ['run'])]


# Registered name drives default_map lookup
def s_name_default_map():
    cli = build(name='go')
    return [inv(cli, [], default_map={'go': {'fast': True, 'count': 5}}),
            inv(cli, ['x'], default_map={'run': {'fast': True}})]


# default_map with default name
def s_default_map_plain():
    return inv(build(), ['--tag=a'], default_map={'run': {'count': 7}, 'verbose': True})


# Registered name drives auto envvars
def s_name_envvar():
    return inv(build(name='go'), [], prog='tool', auto_envvar_prefix='TOOL',
               env={'TOOL_GO_FAST': '1', 'TOOL_RUN_COUNT': '9', 'TOOL_VERBOSE': '1'})


# Registered name in error usage
def s_name_error_usage():
    return inv(build(name='go'), ['--bogus'], prog='tool')


# Explicit envvar on default option
def s_envvar_explicit():
    @click.group()
    def cli():
        click.echo('cli')

    @cli.command(default=True)
    @click.option('--color', envvar='MY_COLOR', default='none')
    def paint(color):
        click.echo(f'paint {color}')
    return [inv(cli, [], env={'MY_COLOR': 'red'}), inv(cli, ['--color', 'blue'], env={'MY_COLOR': 'red'})]


# Prompts via input in default
def s_prompt_default():
    @click.group()
    def cli():
        click.echo('cli')

    @cli.command(default=True)
    @click.option('--who', prompt=True)
    def greet(who):
        click.echo(f'hi {who}')
    return [inv(cli, [], input='bob\n'), inv(cli, ['--who', 'amy'])]


# multiple / nargs in default
def s_nargs_multiple():
    @click.group()
    @click.option('-q', is_flag=True)
    def cli(q):
        click.echo(f'cli q={q}')

    @cli.command(default=True)
    @click.option('--pt', nargs=2, type=int)
    @click.option('--m', multiple=True)
    @click.argument('rest', nargs=-1)
    def main(pt, m, rest):
        click.echo(f'main pt={pt} m={list(m)} rest={list(rest)}')
    return [inv(cli, ['--pt', '1', '2', 'x', 'y']), inv(cli, ['--m=a', '-q', '--m=b']),
            inv(cli, ['a', 'main', 'b']), inv(cli, ['main', 'z'])]


# Nested default groups: empty args descend
def s_nested_empty():
    return inv(build_nested(), [])


# Nested: value and options descend
def s_nested_value():
    return [inv(build_nested(), ['val']), inv(build_nested(), ['--deep', 'v']), inv(build_nested(), ['other'])]


# Nested: unknown option raised by leaf
def s_nested_unknown():
    return inv(build_nested(), ['--zzz'])


# Nested: help output
def s_nested_help():
    return [inv(build_nested(), ['--help']), inv(build_nested(), ['inner', '--help'])]


# Nested: completion
def s_nested_comp():
    return comp(build_nested(), [], '')


# Default is a group without its own default: help on empty args
def s_default_group_without_default():
    @click.group()
    def cli():
        click.echo('cli')

    @cli.group(default=True)
    def sub():
        click.echo('sub')

    @sub.command()
    def leaf():
        click.echo('leaf')
    return [inv(cli, []), inv(cli, ['leaf'])]


# CommandCollection: default through sources
def s_cc_dispatch():
    cc = build_cc()
    return [inv(cc, ['alice']), inv(cc, []), inv(cc, ['status'])]


# CommandCollection: help shows default
def s_cc_help():
    return inv(build_cc(), ['--help'])


# CommandCollection: unresolvable default
def s_cc_unresolvable():
    cc = build_cc('zzz')
    return [inv(cc, ['alice']), inv(cc, [])]


# to_info_dict: no new keys
def s_info_dict():
    a = build()
    b = build(default=False)
    da = a.to_info_dict(click.Context(a, info_name='cli'))
    db = b.to_info_dict(click.Context(b, info_name='cli'))
    return [sorted(da), sorted(da['commands']['run']), da == db]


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
