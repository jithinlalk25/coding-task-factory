import warnings
import click
from click.testing import CliRunner
from click.shell_completion import ShellComplete, CompletionItem
from click.formatting import join_command_names

warnings.simplefilter('ignore')


def _run(cli, args, **kw):
    r = CliRunner().invoke(cli, args, **kw)
    return (r.exit_code, r.output)


def _comp(cli, args, incomplete):
    sc = ShellComplete(cli, {}, 'cli', '_CLI_COMPLETE')
    return [(c.value, getattr(c, 'alias_of', '<missing>'), c.help) for c in sc.get_completions(list(args), incomplete)]


def _resolve(cli, args, **ctxkw):
    try:
        with click.Context(cli, info_name='cli', **ctxkw) as ctx:
            name, cmd, rest = cli.resolve_command(ctx, list(args))
            return (name, None if cmd is None else cmd.name, rest)
    except click.UsageError as e:
        return ('ERR', type(e).__name__, e.format_message())


def _make(normalize=None):
    rec = []
    settings = {}
    if normalize is not None:
        settings['token_normalize_func'] = normalize

    @click.group(context_settings=settings)
    @click.pass_context
    def cli(ctx):
        click.echo(f'group sub={ctx.invoked_subcommand} as={ctx.invoked_as}')

    @cli.command('list')
    def list_cmd():
        """List items."""
        click.echo('listing')

    def _sc(ctx, param, incomplete):
        rec.append((ctx.info_name, ctx.invoked_as, ctx.command.name, incomplete))
        return [CompletionItem('L1')]

    @cli.command(aliases=['rm', 'del'])
    @click.option('--force', is_flag=True)
    @click.option('--label', default='none', shell_complete=_sc)
    @click.argument('name', required=False)
    @click.pass_context
    def remove(ctx, force, label, name):
        """Remove an item."""
        click.echo(f"remove info={ctx.info_name} as={ctx.invoked_as} path={ctx.command_path} force={force} label={label} name={name} src={ctx.get_parameter_source('label').name} fsrc={ctx.get_parameter_source('force').name} pre={ctx.auto_envvar_prefix}")
        return f'ret:{ctx.invoked_as}'

    cli.rec = rec
    return cli


def _make_plain():
    @click.group()
    @click.pass_context
    def cli(ctx):
        click.echo(f'group sub={ctx.invoked_subcommand}')

    @cli.command('list')
    def list_cmd():
        """List items."""

    @cli.command()
    @click.option('--force', is_flag=True)
    @click.option('--label', default='none')
    @click.argument('name', required=False)
    def remove(force, label, name):
        """Remove an item."""

    return cli


def _make_chain():
    @click.group(chain=True)
    @click.pass_context
    def cli(ctx):
        click.echo(f'group sub={ctx.invoked_subcommand} as={ctx.invoked_as}')

    @cli.result_callback()
    def done(results):
        click.echo(f'results={results!r}')

    @cli.command(aliases=['f1', 'fst'])
    @click.pass_context
    def first(ctx):
        """First step."""
        return f'first:{ctx.info_name}:{ctx.invoked_as}'

    @cli.command(aliases=['s2'])
    @click.pass_context
    def second(ctx):
        """Second step."""
        return f'second:{ctx.info_name}:{ctx.invoked_as}'

    return cli


def _make_nested():
    @click.group()
    def cli():
        pass

    @cli.group(aliases=['sg'])
    @click.pass_context
    def subgroup(ctx):
        """Sub group."""
        click.echo(f'subgroup info={ctx.info_name} as={ctx.invoked_as} sub={ctx.invoked_subcommand}')

    @subgroup.command(aliases=['lf'])
    @click.option('--n', type=int, required=True)
    @click.pass_context
    def leaf(ctx, n):
        """Leaf cmd."""
        click.echo(f'leaf path={ctx.command_path} as={ctx.invoked_as} n={n}')

    @subgroup.command()
    def other():
        """Other leaf."""

    return cli


def _make_hidden():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['vis'])
    def visible():
        """Visible."""
        click.echo('visible')

    @cli.command(aliases=['sec', 'vs'], hidden=True)
    @click.pass_context
    def secret(ctx):
        """Secret."""
        click.echo(f'secret info={ctx.info_name} as={ctx.invoked_as}')

    return cli


class _Lazy(click.Group):
    def list_commands(self, ctx):
        return ['alpha', 'ghost', 'beta']

    def get_command(self, ctx, name):
        if name == 'alpha':
            return click.Command('alpha-internal', aliases=['a'], help='Alpha cmd.', callback=lambda: click.echo('alpha ran ' + str(click.get_current_context().info_name) + ' ' + str(click.get_current_context().invoked_as)))
        if name == 'beta':
            return click.Command('beta', aliases=['a', 'b'], help='Beta cmd.', callback=lambda: click.echo('beta ran ' + str(click.get_current_context().invoked_as)))
        return None


# Rule: aliases value normalization (None, [], (), omitted, list order)
def s_aliases_values():
    return {
        'none': click.Command('a', aliases=None).aliases,
        'empty_list': click.Command('a', aliases=[]).aliases,
        'empty_tuple': click.Command('a', aliases=()).aliases,
        'omitted': click.Command('a').aliases,
        'list': click.Command('a', aliases=['z', 'b', 'm']).aliases,
        'type': type(click.Command('a', aliases=['z']).aliases).__name__,
        'omitted_type': type(click.Command('a').aliases).__name__,
    }


# Rule: aliases forwarded by Group, CommandCollection, decorators, Group.command/.group
def s_aliases_forwarding():
    @click.command(aliases=['c1'])
    def c():
        pass

    @click.group(aliases=['g1', 'g2'])
    def g():
        pass

    @g.command(aliases=['x'])
    def sub():
        pass

    @g.group(aliases=['y'])
    def subg():
        pass

    return {
        'command_deco': c.aliases,
        'group_deco': g.aliases,
        'group_command': sub.aliases,
        'group_group': subg.aliases,
        'Group': click.Group('gg', aliases=['q']).aliases,
        'CC': click.CommandCollection('cc', aliases=['k']).aliases,
        'CC_default': click.CommandCollection('cc').aliases,
    }


# Rule: registered names ignore aliases (commands, get_command, list_commands)
def s_registered_names():
    cli = _make()
    with click.Context(cli) as ctx:
        return {
            'commands': sorted(cli.commands),
            'list': cli.list_commands(ctx),
            'get_rm': cli.get_command(ctx, 'rm'),
            'get_del': cli.get_command(ctx, 'del'),
            'get_remove': cli.get_command(ctx, 'remove').name,
        }


# Rule: resolve_command exact name unchanged
def s_resolve_exact():
    return _resolve(_make(), ['remove', 'x', '--force'])


# Rule: alias match result (registered_name, cmd, args[1:])
def s_resolve_alias():
    return [_resolve(_make(), ['rm', 'x', '--force']), _resolve(_make(), ['del'])]


# Rule: alias match name comes from list_commands, not Command.name
def s_resolve_alias_registered_name():
    cli = click.Group('cli')
    cmd = click.Command('remove', aliases=['rm'], callback=lambda: click.echo('info=' + click.get_current_context().info_name + ' as=' + str(click.get_current_context().invoked_as)))
    cli.add_command(cmd, name='delete-it')
    return [_resolve(cli, ['rm', 'q']), _run(cli, ['rm']), _run(cli, ['--help'])]


# Rule: registered name always beats equal alias
def s_registered_beats_alias():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['rm'])
    def remove():
        """Remove."""
        click.echo('remove')

    @cli.command('rm')
    def rm_cmd():
        """Real rm."""
        click.echo('real rm')

    return [_resolve(cli, ['rm']), _run(cli, ['rm']), _run(cli, ['--help'])]


# Rule: normalized name beats alias
def s_normalized_beats_alias():
    @click.group(context_settings={'token_normalize_func': str.lower})
    def cli():
        pass

    @cli.command()
    def remove():
        click.echo('remove ran')

    @cli.command(aliases=['REMOVE'])
    def other():
        click.echo('other ran')

    return [_resolve(cli, ['REMOVE'], token_normalize_func=str.lower), _run(cli, ['REMOVE'])]


# Rule: exact/normalized results unchanged with normalize
def s_resolve_normalized_name():
    return _resolve(_make(str.lower), ['LIST', 'a'], token_normalize_func=str.lower)


# Rule: alias comparison exact without normalize (RM != rm)
def s_alias_case_sensitive():
    cli = _make()
    return [_resolve(cli, ['RM']), _run(cli, ['RM'])]


# Rule: alias comparison normalized with token_normalize_func
def s_alias_normalized_token():
    cli = _make(str.lower)
    return [_resolve(cli, ['RM', 'n'], token_normalize_func=str.lower), _run(cli, ['RM', 'n']), _run(cli, ['Del'])]


# Rule: normalize(alias) == normalize(token) (alias declared uppercase)
def s_alias_normalized_declared_upper():
    @click.group(context_settings={'token_normalize_func': str.lower})
    def cli():
        pass

    @cli.command(aliases=['ZAP'])
    @click.pass_context
    def remove(ctx):
        click.echo(f'info={ctx.info_name} as={ctx.invoked_as}')

    return [_run(cli, ['zap']), _run(cli, ['Zap']), _run(cli, ['ZAP'])]


# Rule: hidden commands included in alias lookup
def s_hidden_alias_resolves():
    cli = _make_hidden()
    return [_resolve(cli, ['sec']), _run(cli, ['sec']), _run(cli, ['vs'])]


# Rule: first match in list_commands order wins
def s_alias_first_match():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['x'])
    def beta():
        click.echo('beta')

    @cli.command(aliases=['x'])
    def alpha():
        click.echo('alpha')

    return [_resolve(cli, ['x']), _run(cli, ['x'])]


# Rule: resilient parsing with unknown name
def s_resilient_unknown():
    return [_resolve(_make(), ['zzz', 'a', 'b'], resilient_parsing=True), _resolve(_make(), ['zzz'], resilient_parsing=True)]


# Rule: resilient parsing with alias still resolves
def s_resilient_alias():
    return _resolve(_make(), ['rm', 'a'], resilient_parsing=True)


# Rule: lazy groups, get_command None skipped, list order
def s_lazy_resolve():
    cli = _Lazy('lazy')
    return [_resolve(cli, ['a', 'z']), _resolve(cli, ['b']), _resolve(cli, ['ghost'])]


# Rule: lazy group dispatch canonical info_name
def s_lazy_invoke():
    cli = _Lazy('lazy')
    return [_run(cli, ['a']), _run(cli, ['b']), _run(cli, ['--help'])]


# Rule: lazy group completion
def s_lazy_completion():
    cli = _Lazy('lazy')
    return [_comp(cli, [], ''), _comp(cli, [], 'a')]


# Rule: CommandCollection alias lookup and order unchanged
def s_cc_alias():
    g1 = click.Group('g1')
    g1.add_command(click.Command('x', aliases=['y', 'w'], callback=lambda: click.echo('x from g1 as=' + str(click.get_current_context().invoked_as))))
    g2 = click.Group('g2')
    g2.add_command(click.Command('y', callback=lambda: click.echo('y from g2')))
    g2.add_command(click.Command('z', aliases=['zz'], callback=lambda: click.echo('z from g2 info=' + click.get_current_context().info_name)))
    cc = click.CommandCollection('cc', sources=[g1, g2])
    return [_run(cc, ['y']), _run(cc, ['w']), _run(cc, ['zz']), _resolve(cc, ['zz', 'q'])]


# Rule: CommandCollection self beats sources
def s_cc_self_first():
    g1 = click.Group('g1')
    g1.add_command(click.Command('x', aliases=['k'], callback=lambda: click.echo('source x')))
    cc = click.CommandCollection('cc', sources=[g1])
    cc.add_command(click.Command('x', callback=lambda: click.echo('self x')))
    cc.add_command(click.Command('k', callback=lambda: click.echo('self k')))
    return [_run(cc, ['x']), _run(cc, ['k'])]


# Rule: CommandCollection nested-chain RuntimeError unchanged (also via alias)
def s_cc_nested_chain():
    g = click.Group('g')
    sub = click.Group('sub', aliases=['s'])
    g.add_command(sub)
    cc = click.CommandCollection('cc', sources=[g], chain=True)
    out = []
    for args in (['sub'], ['s']):
        try:
            cc.main(args, prog_name='cc', standalone_mode=False)
            out.append('noerr')
        except BaseException as e:
            out.append((type(e).__name__, str(e)))
    return out


# Rule: dispatch via alias - info_name canonical, invoked_as raw, invoked_subcommand canonical
def s_dispatch_alias():
    cli = _make()
    return [_run(cli, ['rm', 'x']), _run(cli, ['del'])]


# Rule: dispatch via canonical name - invoked_as is raw token
def s_dispatch_canonical():
    return _run(_make(), ['remove', 'x', '--force'])


# Rule: dispatch with normalize - invoked_as raw (Del)
def s_dispatch_normalized_raw():
    cli = _make(str.lower)
    return [_run(cli, ['Del']), _run(cli, ['REMOVE'])]


# Rule: standalone_mode=False returns value through alias
def s_standalone_false():
    cli = _make()
    out = []
    for a in (['rm'], ['remove']):
        try:
            out.append(cli.main(a, prog_name='cli', standalone_mode=False))
        except BaseException as e:
            out.append(('EXC', type(e).__name__, str(e)))
    return out


# Rule: invoked_as None for root context
def s_root_invoked_as():
    cli = _make()
    ctx = cli.make_context('cli', ['rm'])
    return [ctx.invoked_as, ctx.info_name, ctx.invoked_subcommand]


# Rule: Context invoked_as kwarg
def s_context_kwarg():
    cmd = click.Command('c')
    a = click.Context(cmd, invoked_as='xx')
    b = click.Context(cmd)
    return [a.invoked_as, b.invoked_as, a.info_name]


# Rule: invoked_as None for ctx.invoke and ctx.forward
def s_invoke_forward():
    seen = []

    @click.group()
    def cli():
        pass

    @cli.command(aliases=['tg'])
    @click.option('--v', default=1)
    @click.pass_context
    def target(ctx, v):
        seen.append(('target', ctx.info_name, ctx.invoked_as, v))

    @cli.command('run', aliases=['go'])
    @click.option('--v', default=5)
    @click.pass_context
    def run(ctx, v):
        seen.append(('self', ctx.info_name, ctx.invoked_as))
        ctx.invoke(target, v=2)
        ctx.forward(target)

    r = _run(cli, ['go', '--v', '7'])
    return [r, seen]


# Rule: contexts built by Group.to_info_dict have invoked_as None
def s_to_info_dict_contexts():
    seen = []

    class Rec(click.Command):
        def to_info_dict(self, ctx):
            seen.append((ctx.info_name, ctx.invoked_as))
            return super().to_info_dict(ctx)

    cli = click.Group('cli')
    cli.add_command(Rec('remove', aliases=['rm']))
    with click.Context(cli, info_name='cli') as ctx:
        cli.to_info_dict(ctx)
    return seen


# Rule: usage errors canonical, identical to canonical spelling
def s_usage_error_alias():
    cli = _make()
    a = _run(cli, ['rm', '--bad'])
    b = _run(cli, ['remove', '--bad'])
    return [a, b, a == b]


# Rule: missing argument error canonical
def s_missing_arg_alias():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['mv'])
    @click.option('--tag', multiple=True)
    @click.argument('pair', nargs=2)
    def move(tag, pair):
        click.echo(f'{tag} {pair}')

    a = _run(cli, ['mv', 'a'])
    b = _run(cli, ['move', 'a'])
    return [a, a == b]


# Rule: multiple/nargs via alias
def s_multiple_nargs():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['mv'])
    @click.option('--tag', multiple=True)
    @click.argument('pair', nargs=2)
    def move(tag, pair):
        click.echo(f'{tag} {pair}')

    return _run(cli, ['mv', 'a', 'b', '--tag', 'x', '--tag', 'y'])


# Rule: help via alias shows canonical usage
def s_help_via_alias():
    cli = _make()
    a = _run(cli, ['rm', '--help'])
    b = _run(cli, ['remove', '--help'])
    return [a, a == b]


# Rule: nested paths canonical in errors
def s_nested_error():
    cli = _make_nested()
    a = _run(cli, ['sg', 'lf'])
    b = _run(cli, ['subgroup', 'leaf'])
    c = _run(cli, ['sg', 'lf', '--n', 'x'])
    return [a, a == b, c]


# Rule: nested dispatch invoked_as per level
def s_nested_invoke():
    cli = _make_nested()
    return [_run(cli, ['sg', 'lf', '--n', '3']), _run(cli, ['subgroup', 'lf', '--n', '4'])]


# Rule: nested group help via alias
def s_nested_help():
    cli = _make_nested()
    return [_run(cli, ['sg', '--help']), _run(cli, ['--help'])]


# Rule: nested unknown subcommand under alias group
def s_nested_unknown():
    return _run(_make_nested(), ['sg', 'nope'])


# Rule: nested completion through alias group
def s_nested_completion():
    cli = _make_nested()
    return [_comp(cli, ['sg'], ''), _comp(cli, ['sg', 'lf'], '--')]


# Rule: default_map keyed by canonical name
def s_default_map_canonical():
    cli = _make()
    return [_run(cli, ['rm'], default_map={'remove': {'label': 'dm', 'force': True}}), _run(cli, ['remove'], default_map={'remove': {'label': 'dm'}})]


# Rule: default_map alias key ignored
def s_default_map_alias_ignored():
    cli = _make()
    return _run(cli, ['rm'], default_map={'rm': {'label': 'bad'}, 'del': {'force': True}})


# Rule: envvars keyed by canonical name, parameter source ENVIRONMENT
def s_envvar_canonical():
    cli = _make()
    return [_run(cli, ['rm'], auto_envvar_prefix='CLI', env={'CLI_REMOVE_LABEL': 'envval', 'CLI_REMOVE_FORCE': '1'}), _run(cli, ['del'], auto_envvar_prefix='CLI', env={'CLI_REMOVE_LABEL': 'envval'})]


# Rule: alias envvar names ignored
def s_envvar_alias_ignored():
    cli = _make()
    return _run(cli, ['rm'], auto_envvar_prefix='CLI', env={'CLI_RM_LABEL': 'bad', 'CLI_DEL_FORCE': '1'})


# Rule: prompts via input through alias
def s_prompt_alias():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['ask'])
    @click.option('--who', prompt=True)
    @click.pass_context
    def question(ctx, who):
        click.echo(f'hi {who} {ctx.info_name} {ctx.invoked_as}')

    return _run(cli, ['ask'], input='Bob\n')


# Rule: context_settings forwarding unchanged through alias
def s_context_settings_alias():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['cs'], context_settings={'help_option_names': ['-h']})
    def configured():
        """Configured cmd."""

    return [_run(cli, ['cs', '-h']), _run(cli, ['cs', '--help'])]


# Rule: help listing example
def s_help_example():
    return _run(_make(), ['--help'])


# Rule: groups without aliases render byte-identically
def s_help_no_aliases():
    return _run(_make_plain(), ['--help'])


# Rule: hidden commands and their aliases not shown in help
def s_help_hidden():
    return _run(_make_hidden(), ['--help'])


# Rule: short-help limit = width - 6 - max(len(first column))
def s_help_width_limit():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['rm', 'del', 'erase'], help='Remove an item from the store permanently and also clean up every reference to it.')
    def remove():
        pass

    @cli.command(help='Add an item to the store with a fairly long description going on and on.')
    def add():
        pass

    return [_run(cli, ['--help'], terminal_width=60), _run(cli, ['--help'], terminal_width=80)]


# Rule: first column longer than default col_max
def s_help_long_first_column():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['a-very-long-alias-name', 'another-long-alias'])
    def remove():
        """Remove an item."""

    @cli.command()
    def add():
        """Add an item."""

    return _run(cli, ['--help'])


# Rule: registered name beats alias also in help display, deprecated short help
def s_help_deprecated_alias():
    @click.group()
    def cli():
        pass

    @cli.command('old-remove', aliases=['orm'], deprecated=True)
    def old_remove():
        """Old remove."""

    return _run(cli, ['--help'])


# Rule: join_command_names
def s_join_command_names():
    return [
        join_command_names('remove', ()),
        join_command_names('remove', []),
        join_command_names('remove', ('rm',)),
        join_command_names('remove', ('rm', 'del')),
        join_command_names('remove', ['rm', 'del', 'x']),
    ]


# Rule: unknown command identical to alias-free CLI
def s_unknown_identical():
    a = _run(_make(), ['zzz'])
    b = _run(_make_plain(), ['zzz'])
    return [a, a == b]


# Rule: unknown command raises NoSuchCommand (standalone_mode=False)
def s_unknown_exception():
    cli = _make()
    try:
        cli.main(['zzz'], prog_name='cli', standalone_mode=False)
        return 'noerr'
    except BaseException as e:
        nsc = getattr(click.exceptions, 'NoSuchCommand', None)
        return [type(e).__name__, isinstance(e, click.UsageError), nsc is not None and isinstance(e, nsc), e.exit_code, e.format_message()]


# Rule: suggestions never come from aliases
def s_suggest_not_alias():
    out = []
    for tok in ('rmm', 'dell', 'r'):
        a = _run(_make(), [tok])
        b = _run(_make_plain(), [tok])
        out.append((a, a == b))
    return out


# Rule: suggestions from registered names still work
def s_suggest_registered():
    return _run(_make(), ['remov'])


# Rule: unknown option-like token still re-parses group args
def s_option_like_unknown():
    a = _run(_make(), ['--', '--xyz'])
    b = _run(_make_plain(), ['--', '--xyz'])
    return [a, a == b]


# Rule: cli foo --help still works (unknown)
def s_unknown_with_help():
    a = _run(_make(), ['foo', '--help'])
    b = _run(_make_plain(), ['foo', '--help'])
    return [a, a == b]


# Rule: completion of names with empty prefix
def s_complete_empty():
    return _comp(_make(), [], '')


# Rule: completion alias offered even if canonical doesn't match
def s_complete_d():
    return _comp(_make(), [], 'd')


# Rule: completion canonical then aliases
def s_complete_r():
    return [_comp(_make(), [], 'r'), _comp(_make(), [], 're'), _comp(_make(), [], 'rm'), _comp(_make(), [], 'x')]


# Rule: hidden commands excluded from completion (aliases too)
def s_complete_hidden():
    cli = _make_hidden()
    return [_comp(cli, [], ''), _comp(cli, [], 's'), _comp(cli, [], 'v')]


# Rule: CompletionItem.alias_of default None
def s_completion_item_default():
    return getattr(CompletionItem('x'), 'alias_of', '<missing>')


# Rule: completion through alias completes canonical options
def s_complete_through_alias():
    cli = _make()
    return [_comp(cli, ['rm'], '--'), _comp(cli, ['remove'], '--')]


# Rule: completion context has canonical info_name and raw invoked_as
def s_complete_context():
    cli = _make()
    r1 = _comp(cli, ['rm', '--label'], '')
    r2 = _comp(cli, ['remove', '--label'], 'L')
    return [r1, r2, cli.rec]


# Rule: completion through alias with normalize
def s_complete_context_normalized():
    cli = _make(str.lower)
    r = _comp(cli, ['RM', '--label'], '')
    return [r, cli.rec]


# Rule: chain dispatch order, invoked_subcommand '*', canonical info_name
def s_chain_dispatch():
    cli = _make_chain()
    return [_run(cli, ['s2', 'first', 'f1', 'fst']), _run(cli, ['second', 's2'])]


# Rule: chain unknown command
def s_chain_unknown():
    return _run(_make_chain(), ['f1', 'nope'])


# Rule: chain usage error canonical
def s_chain_usage_error():
    return _run(_make_chain(), ['f1', '--bad'])


# Rule: chain sibling completion skips given alias only
def s_chain_complete_after_alias():
    cli = _make_chain()
    return [_comp(cli, ['f1'], ''), _comp(cli, ['s2'], 's')]


# Rule: chain sibling completion skips given canonical only
def s_chain_complete_after_canonical():
    cli = _make_chain()
    return [_comp(cli, ['first'], ''), _comp(cli, ['first', 'fst'], 'f')]


# Rule: chain top-level completion
def s_chain_complete_top():
    return _comp(_make_chain(), [], '')


# Rule: to_info_dict aliases key only when present, commands keyed canonical
def s_to_info_dict():
    cli = _make()
    with click.Context(cli, info_name='cli') as ctx:
        info = cli.to_info_dict(ctx)
    cmds = info['commands']
    return {
        'keys': sorted(cmds),
        'remove_aliases': cmds['remove'].get('aliases', '<absent>'),
        'remove_type': type(cmds['remove'].get('aliases')).__name__,
        'list_has': 'aliases' in cmds['list'],
        'root_has': 'aliases' in info,
    }


# Rule: to_info_dict on group with aliases and empty aliases
def s_to_info_dict_group():
    g = click.Group('g', aliases=('x', 'y'))
    h = click.Command('h', aliases=[])
    with click.Context(g) as ctx:
        gi = g.to_info_dict(ctx)
    with click.Context(h) as ctx2:
        hi = h.to_info_dict(ctx2)
    return [gi.get('aliases', '<absent>'), type(gi.get('aliases')).__name__, 'aliases' in hi]


# Rule: Context.to_info_dict gains no key
def s_context_to_info_dict_keys():
    cli = _make()
    root = click.Context(cli, info_name='cli')
    sub = click.Context(cli.commands['remove'], parent=root, info_name='remove', invoked_as='rm')
    plain = click.Context(click.Command('p'), info_name='p')
    return [sorted(sub.to_info_dict()), sorted(plain.to_info_dict()), sorted(root.to_info_dict())]


# Rule: deprecated command via alias names Command.name
def s_deprecated_alias():
    @click.group()
    def cli():
        pass

    @cli.command('old-remove', aliases=['orm'], deprecated=True)
    @click.pass_context
    def old_remove(ctx):
        click.echo(f'ran {ctx.info_name} {ctx.invoked_as}')

    return [_run(cli, ['orm']), _run(cli, ['old-remove'])]


# Rule: deprecated warning uses Command.name even when registered differently
def s_deprecated_registered_name():
    cli = click.Group('cli')
    cmd = click.Command('old-remove', aliases=['o'], deprecated=True, callback=lambda: click.echo('info=' + click.get_current_context().info_name + ' as=' + str(click.get_current_context().invoked_as)))
    cli.add_command(cmd, name='registered')
    return _run(cli, ['o'])


# Rule: help short help column for alias items in completion equals command help
def s_complete_help_text():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['b'], short_help='Short B.')
    def bravo():
        """Long bravo help text."""

    return _comp(cli, [], '')


# Rule: alias equal to another command's alias, help shows both rows
def s_help_shared_alias():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=['x'])
    def beta():
        """Beta."""

    @cli.command(aliases=['x', 'y'])
    def alpha():
        """Alpha."""

    return [_run(cli, ['--help']), _comp(cli, [], 'x')]


# Rule: group callback invoked_subcommand canonical with registered name differing
def s_invoked_subcommand_registered():
    @click.group()
    @click.pass_context
    def cli(ctx):
        click.echo(f'sub={ctx.invoked_subcommand}')

    cli.add_command(click.Command('internal', aliases=['al'], callback=lambda: click.echo('path=' + click.get_current_context().command_path)), name='public')
    return [_run(cli, ['al']), _run(cli, ['al', '--nope'])]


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
