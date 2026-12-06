import click
import pytest
from click.shell_completion import ShellComplete


def make_example_cli():
    @click.group()
    def cli():
        pass

    @cli.command("list")
    def list_cmd():
        """List items."""

    @cli.command(aliases=["rm", "del"])
    @click.option("--force", is_flag=True, help="Do not prompt.")
    @click.pass_context
    def remove(ctx, force):
        """Remove an item."""
        click.echo(
            f"{ctx.info_name} {ctx.invoked_as} {ctx.parent.invoked_subcommand} {force}"
        )

    return cli


def make_plain_cli():
    @click.group()
    def cli():
        pass

    @cli.command("list")
    def list_cmd():
        """List items."""

    @cli.command()
    @click.option("--force", is_flag=True, help="Do not prompt.")
    @click.pass_context
    def remove(ctx, force):
        """Remove an item."""
        click.echo(f"{ctx.info_name} {ctx.parent.invoked_subcommand} {force}")

    return cli


def completion_pairs(cli, args, incomplete):
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return [
        (item.value, item.alias_of)
        for item in comp.get_completions(list(args), incomplete)
    ]


def completion_values(cli, args, incomplete):
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return [item.value for item in comp.get_completions(list(args), incomplete)]


def long_help_text():
    return (
        "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo"
        " lima mike november oscar"
    )


# Behaviour 1
@pytest.mark.parametrize("value", [None, [], ()])
def test_empty_aliases_become_empty_tuple(value):
    cmd = click.Command("x", aliases=value)
    assert cmd.aliases == ()
    assert isinstance(cmd.aliases, tuple)


# Behaviour 1
def test_aliases_default_to_empty_tuple():
    assert click.Command("x").aliases == ()
    assert click.Group("g").aliases == ()
    assert click.CommandCollection("c").aliases == ()


# Behaviour 1
def test_aliases_converted_to_tuple_in_declared_order():
    cmd = click.Command("remove", aliases=["rm", "del", "erase"])
    assert cmd.aliases == ("rm", "del", "erase")
    assert isinstance(cmd.aliases, tuple)


# Behaviour 1, Public interface (keyword forwarding)
def test_aliases_accepted_by_constructors_and_decorators():
    assert click.Group("g", aliases=["gg"]).aliases == ("gg",)
    assert click.CommandCollection("c", aliases=("cc", "c2")).aliases == (
        "cc",
        "c2",
    )

    @click.command(aliases=["c"])
    def plain():
        pass

    @click.group(aliases=["g1", "g2"])
    def grp():
        pass

    @grp.command(aliases=("s",))
    def sub():
        pass

    @grp.group(aliases=["sg"])
    def subgroup():
        pass

    assert plain.aliases == ("c",)
    assert grp.aliases == ("g1", "g2")
    assert sub.aliases == ("s",)
    assert subgroup.aliases == ("sg",)
    for cmd in (plain, grp, sub, subgroup):
        assert isinstance(cmd.aliases, tuple)


# Public interface (Context.invoked_as), Interaction 9
def test_context_invoked_as_default_and_explicit():
    cmd = click.Command("x")
    assert click.Context(cmd).invoked_as is None
    assert click.Context(cmd, info_name="x", invoked_as="y").invoked_as == "y"


# Behaviour 2
def test_aliases_are_not_registered_names():
    cli = make_example_cli()
    ctx = click.Context(cli, info_name="cli")
    assert sorted(cli.commands) == ["list", "remove"]
    assert cli.list_commands(ctx) == ["list", "remove"]
    assert cli.get_command(ctx, "rm") is None
    assert cli.get_command(ctx, "del") is None
    assert cli.get_command(ctx, "remove") is cli.commands["remove"]


# Behaviour 3, Behaviour 4
def test_resolve_command_alias_returns_canonical_name():
    cli = make_example_cli()
    remove = cli.commands["remove"]
    ctx = click.Context(cli, info_name="cli")
    assert cli.resolve_command(ctx, ["rm", "--force", "x"]) == (
        "remove",
        remove,
        ["--force", "x"],
    )
    assert cli.resolve_command(ctx, ["del"]) == ("remove", remove, [])
    assert cli.resolve_command(ctx, ["remove", "a"]) == ("remove", remove, ["a"])


# Behaviour 3, Behaviour 4, Compatibility 2
def test_resolve_command_resilient_parsing_with_aliases():
    cli = make_example_cli()
    remove = cli.commands["remove"]
    ctx = click.Context(cli, info_name="cli", resilient_parsing=True)
    assert cli.resolve_command(ctx, ["rm", "a"]) == ("remove", remove, ["a"])
    assert cli.resolve_command(ctx, ["nope", "a"]) == (None, None, ["a"])


# Behaviour 3 (normalized alias matching), Behaviour 4
@pytest.mark.parametrize(
    ("aliases", "token"), [(["rm"], "RM"), (["RM"], "rm"), (["Rm"], "rM")]
)
def test_resolve_command_alias_with_token_normalize_func(aliases, token):
    cli = click.Group("cli")
    cmd = click.Command("remove", aliases=aliases)
    cli.add_command(cmd)
    ctx = click.Context(cli, info_name="cli", token_normalize_func=str.lower)
    assert cli.resolve_command(ctx, [token, "x"]) == ("remove", cmd, ["x"])


# Behaviour 4 (exact and normalized return values unchanged)
def test_resolve_command_exact_and_normalized_return_values_unchanged():
    cli = click.Group("cli")
    cmd = click.Command("remove", aliases=["rm"])
    cli.add_command(cmd)
    ctx = click.Context(cli, info_name="cli", token_normalize_func=str.lower)
    assert cli.resolve_command(ctx, ["remove"]) == ("remove", cmd, [])
    assert cli.resolve_command(ctx, ["REMOVE", "a"]) == ("remove", cmd, ["a"])


# Behaviour 3 (raw comparison without token_normalize_func), Behaviour 3.4
def test_alias_match_is_exact_without_token_normalize_func():
    cli = make_example_cli()
    ctx = click.Context(cli, info_name="cli")
    with pytest.raises(click.exceptions.NoSuchCommand):
        cli.resolve_command(ctx, ["RM"])


# Behaviour 3 (first match in list_commands order wins)
def test_alias_lookup_first_match_in_list_commands_order(runner):
    class ReversedGroup(click.Group):
        def list_commands(self, ctx):
            return sorted(self.commands, reverse=True)

    def build(cls):
        cli = cls("cli")
        cli.add_command(
            click.Command("a", aliases=["x"], callback=lambda: click.echo("a"))
        )
        cli.add_command(
            click.Command("b", aliases=["x"], callback=lambda: click.echo("b"))
        )
        return cli

    assert runner.invoke(build(click.Group), ["x"]).output == "a\n"
    assert runner.invoke(build(ReversedGroup), ["x"]).output == "b\n"


# Behaviour 3 (iterate list_commands, call get_command, skip None)
def test_alias_lookup_uses_list_commands_and_get_command(runner):
    class LazyGroup(click.Group):
        def list_commands(self, ctx):
            return ["ghost", "remove"]

        def get_command(self, ctx, name):
            if name == "remove":
                return click.Command(
                    "remove",
                    aliases=["rm"],
                    callback=lambda: click.echo("lazy remove"),
                )
            return None

    cli = LazyGroup("cli")
    result = runner.invoke(cli, ["rm"])
    assert result.exit_code == 0
    assert result.output == "lazy remove\n"


# Behaviour 3 (via list_commands/get_command), Compatibility 7
def test_command_collection_resolves_aliases(runner):
    src = click.Group("src")

    @src.command(aliases=["rm"])
    @click.pass_context
    def remove(ctx):
        click.echo(f"{ctx.info_name} {ctx.invoked_as}")

    cc = click.CommandCollection("cli", sources=[src])
    cc.add_command(
        click.Command("show", aliases=["sh"], callback=lambda: click.echo("show"))
    )
    assert runner.invoke(cc, ["rm"]).output == "remove rm\n"
    assert runner.invoke(cc, ["sh"]).output == "show\n"


# Behaviour 4 (canonical name from list_commands, not Command.name), Behaviour 5, Behaviour 6
def test_canonical_name_is_registered_name_not_command_name(runner):
    cli = click.Group("cli")

    def cb():
        ctx = click.get_current_context()
        click.echo(f"{ctx.info_name} {ctx.invoked_as} {ctx.parent.invoked_subcommand}")

    cmd = click.Command("internal", aliases=["rm"], callback=cb)
    cli.add_command(cmd, "remove")
    ctx = click.Context(cli, info_name="cli")
    assert cli.resolve_command(ctx, ["rm"]) == ("remove", cmd, [])
    result = runner.invoke(cli, ["rm"])
    assert result.exit_code == 0
    assert result.output == "remove rm remove\n"


# Behaviour 5, Behaviour 6, Behaviour 3
@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("remove", "remove remove remove False\n"),
        ("rm", "remove rm remove False\n"),
        ("RM", "remove RM remove False\n"),
        ("REMOVE", "remove REMOVE remove False\n"),
        ("Del", "remove Del remove False\n"),
    ],
)
def test_dispatch_info_name_and_raw_invoked_as(runner, token, expected):
    cli = make_example_cli()
    cli.context_settings["token_normalize_func"] = str.lower
    result = runner.invoke(cli, [token])
    assert result.exit_code == 0
    assert result.output == expected


# Behaviour 6, Interaction 9 (root context)
def test_group_callback_sees_canonical_invoked_subcommand(runner):
    @click.group()
    @click.pass_context
    def cli(ctx):
        click.echo(f"group {ctx.invoked_subcommand} {ctx.invoked_as}")

    @cli.command(aliases=["rm"])
    def remove():
        click.echo("removed")

    result = runner.invoke(cli, ["rm"])
    assert result.exit_code == 0
    assert result.output == "group remove None\nremoved\n"


# Interaction 1
def test_registered_name_wins_over_alias_of_other_command(runner):
    @click.group(context_settings={"token_normalize_func": str.lower})
    def cli():
        pass

    @cli.command(aliases=["rm"])
    @click.pass_context
    def remove(ctx):
        click.echo(f"remove {ctx.info_name} {ctx.invoked_as}")

    @cli.command("rm")
    @click.pass_context
    def rm_cmd(ctx):
        click.echo(f"rm {ctx.info_name} {ctx.invoked_as}")

    assert runner.invoke(cli, ["rm"]).output == "rm rm rm\n"
    assert runner.invoke(cli, ["RM"]).output == "rm rm RM\n"


# Examples (dispatch), Interaction 3
def test_example_dispatch_outputs(runner):
    cli = make_example_cli()
    assert runner.invoke(cli, ["rm"]).output == "remove rm remove False\n"
    assert runner.invoke(cli, ["del", "--force"]).output == "remove del remove True\n"
    result = runner.invoke(cli, ["rm"], default_map={"remove": {"force": True}})
    assert result.output == "remove rm remove True\n"
    result = runner.invoke(
        cli, ["rm"], auto_envvar_prefix="CLI", env={"CLI_REMOVE_FORCE": "1"}
    )
    assert result.output == "remove rm remove True\n"


# Interaction 3 (alias spelling never used for envvar or default_map keys)
def test_envvar_and_default_map_never_keyed_by_alias(runner):
    cli = make_example_cli()
    result = runner.invoke(
        cli, ["rm"], auto_envvar_prefix="CLI", env={"CLI_RM_FORCE": "1"}
    )
    assert result.exit_code == 0
    assert result.output == "remove rm remove False\n"
    result = runner.invoke(cli, ["rm"], default_map={"rm": {"force": True}})
    assert result.exit_code == 0
    assert result.output == "remove rm remove False\n"


# Interaction 3 (get_parameter_source, envvar prefix)
@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ({"default_map": {"remove": {"force": True}}}, "DEFAULT_MAP"),
        (
            {"auto_envvar_prefix": "CLI", "env": {"CLI_REMOVE_FORCE": "1"}},
            "ENVIRONMENT",
        ),
    ],
)
def test_parameter_source_same_for_alias_and_canonical(runner, extra, expected):
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["rm"])
    @click.option("--force", is_flag=True)
    @click.pass_context
    def remove(ctx, force):
        source = ctx.get_parameter_source("force")
        click.echo(f"{source.name} {force} {ctx.auto_envvar_prefix}")

    via_alias = runner.invoke(cli, ["rm"], **extra)
    via_name = runner.invoke(cli, ["remove"], **extra)
    assert via_alias.exit_code == 0
    assert via_alias.output == via_name.output
    assert via_alias.output.split()[0] == expected
    assert via_alias.output.split()[1] == "True"
    if "auto_envvar_prefix" in extra:
        assert via_alias.output.split()[2] == "CLI_REMOVE"


# Examples (help listing), Interaction 6
def test_example_group_help(runner):
    result = runner.invoke(make_example_cli(), ["--help"])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert "Usage: cli [OPTIONS] COMMAND [ARGS]..." in lines
    assert "  --help  Show this message and exit." in lines
    assert "Commands:" in lines
    assert "  list              List items." in lines
    assert "  remove (rm, del)  Remove an item." in lines


# Examples (subcommand help), Interaction 2
def test_example_alias_help_uses_canonical_usage(runner):
    result = runner.invoke(make_example_cli(), ["rm", "--help"])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert lines[0] == "Usage: cli remove [OPTIONS]"
    assert "  Remove an item." in lines
    assert "  --force  Do not prompt." in lines
    assert "  --help   Show this message and exit." in lines


# Examples (bad option), Interaction 2, Compatibility 1
def test_example_alias_bad_option_error(runner):
    result = runner.invoke(make_example_cli(), ["rm", "--zzz"])
    assert result.exit_code == 2
    lines = result.output.splitlines()
    assert lines[0] == "Usage: cli remove [OPTIONS]"
    assert lines[1] == "Try 'cli remove --help' for help."
    canonical = runner.invoke(make_example_cli(), ["remove", "--zzz"])
    assert canonical.exit_code == 2
    assert result.output == canonical.output
    assert any(
        line.startswith("Error:") and "--zzz" in line for line in lines
    )


# Interaction 2, Behaviour 5 (nested group dispatched by alias)
def test_nested_group_alias_uses_canonical_path(runner):
    @click.group()
    def cli():
        pass

    @cli.group(aliases=["sg"])
    def subgroup():
        pass

    @subgroup.command(aliases=["l"])
    @click.pass_context
    def leaf(ctx):
        click.echo(f"{ctx.command_path} {ctx.invoked_as} {ctx.parent.invoked_as}")

    result = runner.invoke(cli, ["sg", "l"])
    assert result.exit_code == 0
    assert result.output == "cli subgroup leaf l sg\n"
    result = runner.invoke(cli, ["sg", "l", "--help"])
    assert result.exit_code == 0
    assert "Usage: cli subgroup leaf [OPTIONS]" in result.output


# Interaction 4, Behaviour 5
def test_chain_mode_aliases(runner):
    @click.group(chain=True)
    @click.pass_context
    def cli(ctx):
        click.echo(f"group {ctx.invoked_subcommand}")

    @cli.command(aliases=["x"])
    @click.pass_context
    def a(ctx):
        return f"{ctx.info_name}/{ctx.invoked_as}"

    @cli.command(aliases=["y", "yy"])
    @click.pass_context
    def b(ctx):
        return f"{ctx.info_name}/{ctx.invoked_as}"

    @cli.result_callback()
    def done(results):
        click.echo(repr(results))

    result = runner.invoke(cli, ["x", "yy", "a", "y"])
    assert result.exit_code == 0
    assert result.output == "group *\n['a/x', 'b/yy', 'a/a', 'b/y']\n"


# Interaction 5
def test_hidden_command_aliases_not_listed_but_dispatch(runner):
    cli = make_example_cli()

    @cli.command(hidden=True, aliases=["zap"])
    def secret():
        click.echo("secret ran")

    help_out = runner.invoke(cli, ["--help"]).output
    assert "secret" not in help_out
    assert "zap" not in help_out
    assert "  remove (rm, del)  Remove an item." in help_out.splitlines()
    assert completion_pairs(cli, [], "") == [
        ("list", None),
        ("remove", None),
        ("rm", "remove"),
        ("del", "remove"),
    ]
    assert completion_pairs(cli, [], "z") == []
    assert completion_pairs(cli, [], "s") == []
    result = runner.invoke(cli, ["zap"])
    assert result.exit_code == 0
    assert result.output == "secret ran\n"


# Interaction 6 (short-help limit over rendered first columns)
def test_help_short_help_limit_accounts_for_rendered_aliases(runner):
    text = long_help_text()

    @click.group(context_settings={"terminal_width": 80})
    def cli():
        pass

    @cli.command(aliases=["aaaaaaaaaa", "bbbbbbbbbb"], help=text)
    def go():
        pass

    @cli.command(help=text)
    def x():
        pass

    first = "go (aaaaaaaaaa, bbbbbbbbbb)"
    short = go.get_short_help_str(80 - 6 - len(first))
    assert short != go.get_short_help_str(80 - 6 - len("go"))
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert f"  {first}  {short}" in lines
    assert f"  x{' ' * 28}{short}" in lines


# Interaction 7
@pytest.mark.parametrize("token", ["dell", "rmm", "remov", "nope"])
def test_no_such_command_output_unchanged_and_aliases_never_suggested(runner, token):
    aliased = runner.invoke(make_example_cli(), [token])
    plain = runner.invoke(make_plain_cli(), [token])
    assert plain.exit_code == 2
    assert aliased.exit_code == 2
    assert aliased.output == plain.output


# Interaction 7, Behaviour 3.4
def test_unknown_token_raises_no_such_command():
    cli = make_example_cli()
    with pytest.raises(click.exceptions.NoSuchCommand):
        cli.main(["dell"], prog_name="cli", standalone_mode=False)


# Examples (completion), Interaction 8
def test_example_completion():
    cli = make_example_cli()
    assert completion_pairs(cli, [], "") == [
        ("list", None),
        ("remove", None),
        ("rm", "remove"),
        ("del", "remove"),
    ]
    assert completion_pairs(cli, [], "d") == [("del", "remove")]
    assert completion_pairs(cli, [], "r") == [("remove", None), ("rm", "remove")]


# Interaction 8 (help text of canonical and alias items)
def test_completion_items_help():
    cli = make_example_cli()
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    items = comp.get_completions([], "")
    assert [(i.value, i.help, i.alias_of) for i in items] == [
        ("list", "List items.", None),
        ("remove", "Remove an item.", None),
        ("rm", "Remove an item.", "remove"),
        ("del", "Remove an item.", "remove"),
    ]


# Interaction 8 (per-command order: canonical then aliases)
def test_completion_order_per_command():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["zz"])
    def alpha():
        pass

    @cli.command(aliases=["az"])
    def beta():
        pass

    assert completion_pairs(cli, [], "") == [
        ("alpha", None),
        ("zz", "alpha"),
        ("beta", None),
        ("az", "beta"),
    ]
    assert completion_pairs(cli, [], "a") == [("alpha", None), ("az", "beta")]


# Interaction 8 (context resolution through alias)
def test_completion_resolves_alias_to_canonical_command():
    cli = make_example_cli()
    assert completion_values(cli, ["rm"], "--") == ["--force", "--help"]
    assert completion_values(cli, ["del"], "--f") == ["--force"]


# Interaction 8 (completion context info_name and invoked_as)
def test_completion_context_has_canonical_info_name_and_raw_invoked_as():
    @click.group(context_settings={"token_normalize_func": str.lower})
    def cli():
        pass

    @cli.command(aliases=["rm"])
    @click.argument(
        "item",
        shell_complete=lambda ctx, param, incomplete: [
            f"{ctx.info_name}|{ctx.invoked_as}"
        ],
    )
    def remove(item):
        pass

    assert completion_values(cli, ["rm"], "") == ["remove|rm"]
    assert completion_values(cli, ["RM"], "") == ["remove|RM"]
    assert completion_values(cli, ["remove"], "") == ["remove|remove"]


# Interaction 8 (chained sibling completion), Interaction 4
def test_chain_sibling_completion_with_aliases():
    @click.group(chain=True)
    def cli():
        pass

    @cli.command(aliases=["aa"])
    def a():
        pass

    @cli.command(aliases=["bb"])
    def b():
        pass

    assert completion_pairs(cli, [], "") == [
        ("a", None),
        ("aa", "a"),
        ("b", None),
        ("bb", "b"),
    ]
    assert completion_pairs(cli, ["aa"], "") == [
        ("a", None),
        ("b", None),
        ("bb", "b"),
    ]
    assert completion_pairs(cli, ["a"], "") == [
        ("aa", "a"),
        ("b", None),
        ("bb", "b"),
    ]
    assert completion_pairs(cli, ["a"], "b") == [("b", None), ("bb", "b")]


# Interaction 9 (root context, ctx.invoke, ctx.forward)
def test_invoked_as_none_for_root_invoke_and_forward(runner):
    @click.command()
    @click.pass_context
    def other(ctx):
        click.echo(f"other {ctx.info_name} {ctx.invoked_as}")

    @click.group()
    def cli():
        pass

    @cli.command(aliases=["rm"])
    @click.pass_context
    def remove(ctx):
        ctx.invoke(other)
        ctx.forward(other)

    result = runner.invoke(cli, ["rm"])
    assert result.exit_code == 0
    assert result.output == "other other None\nother other None\n"

    def solo_cb():
        click.echo(str(click.get_current_context().invoked_as))

    solo = click.Command("solo", callback=solo_cb)
    result = runner.invoke(solo, [])
    assert result.output == "None\n"


# Interaction 9 (Group.to_info_dict sub-contexts), Interaction 10
def test_invoked_as_none_for_info_dict_sub_contexts():
    seen = []

    class Recording(click.Command):
        def to_info_dict(self, ctx):
            seen.append((ctx.info_name, ctx.invoked_as))
            return super().to_info_dict(ctx)

    cli = click.Group("cli")
    cli.add_command(Recording("remove", aliases=["rm"]))
    with click.Context(cli, info_name="cli") as ctx:
        info = cli.to_info_dict(ctx)
    assert seen == [("remove", None)]
    assert list(info["commands"]) == ["remove"]


# Behaviour 8, Interaction 10
def test_to_info_dict_aliases_key():
    cli = make_example_cli()
    with click.Context(cli, info_name="cli") as ctx:
        info = cli.to_info_dict(ctx)
    assert "aliases" not in info
    assert list(info["commands"]) == ["list", "remove"]
    assert info["commands"]["remove"]["aliases"] == ["rm", "del"]
    assert isinstance(info["commands"]["remove"]["aliases"], list)
    assert "aliases" not in info["commands"]["list"]

    cmd = click.Command("x", aliases=())
    with click.Context(cmd) as ctx:
        assert "aliases" not in cmd.to_info_dict(ctx)

    cmd = click.Command("y", aliases=("z",))
    with click.Context(cmd) as ctx:
        assert cmd.to_info_dict(ctx)["aliases"] == ["z"]


# Interaction 10 (Context.to_info_dict gains no key)
def test_context_to_info_dict_gains_no_key():
    cli = make_example_cli()
    with click.Context(cli, info_name="cli", invoked_as="x") as ctx:
        info = ctx.to_info_dict()
    assert set(info) == {
        "command",
        "info_name",
        "allow_extra_args",
        "allow_interspersed_args",
        "ignore_unknown_options",
        "auto_envvar_prefix",
    }


# Interaction 11
def test_deprecated_command_via_alias_names_command_name(runner):
    cli = click.Group("cli")
    cmd = click.Command(
        "old-remove",
        aliases=["rm"],
        deprecated=True,
        callback=lambda: click.echo("ran"),
    )
    cli.add_command(cmd, "remove")
    result = runner.invoke(cli, ["rm"])
    assert result.exit_code == 0
    assert "DeprecationWarning: The command 'old-remove' is deprecated." in result.output
    assert "ran" in result.output.splitlines()


# Behaviour 7
@pytest.mark.parametrize(
    ("name", "aliases", "expected"),
    [
        ("remove", [], "remove"),
        ("remove", (), "remove"),
        ("remove", ["rm", "del"], "remove (rm, del)"),
        ("list", ("ls",), "list (ls)"),
    ],
)
def test_join_command_names(name, aliases, expected):
    from click.formatting import join_command_names

    assert join_command_names(name, aliases) == expected


# Existing behaviour guards


# Compatibility 2
def test_guard_resolve_command_resilient_unknown_name():
    cli = make_plain_cli()
    ctx = click.Context(cli, info_name="cli", resilient_parsing=True)
    assert cli.resolve_command(ctx, ["nope", "a", "b"]) == (None, None, ["a", "b"])
    assert cli.resolve_command(ctx, ["--nope", "a"]) == (None, None, ["a"])


# Compatibility 2
def test_guard_option_like_token_reparses_group_args(runner):
    @click.group()
    @click.argument("name")
    def cli(name):
        pass

    @cli.command()
    def sub():
        pass

    result = runner.invoke(cli, ["foo", "--help"])
    assert result.exit_code == 0
    assert "Usage: cli [OPTIONS] NAME COMMAND [ARGS]..." in result.output
    result = runner.invoke(cli, ["foo", "bar"])
    assert result.exit_code == 2


# Compatibility 3
def test_guard_no_such_command_suggests_registered_names(runner):
    cli = make_plain_cli()
    result = runner.invoke(cli, ["remov"])
    assert result.exit_code == 2
    assert "remove" in result.output
    ctx = click.Context(cli, info_name="cli")
    with pytest.raises(click.exceptions.NoSuchCommand):
        cli.resolve_command(ctx, ["remov"])


# Compatibility 1, Compatibility 4
def test_guard_help_page_without_aliases_unchanged(runner):
    result = runner.invoke(make_plain_cli(), ["--help"])
    assert result.exit_code == 0
    assert result.output == (
        "Usage: cli [OPTIONS] COMMAND [ARGS]...\n"
        "\n"
        "Options:\n"
        "  --help  Show this message and exit.\n"
        "\n"
        "Commands:\n"
        "  list    List items.\n"
        "  remove  Remove an item.\n"
    )


# Compatibility 4
def test_guard_short_help_limit_without_aliases(runner):
    text = long_help_text()
    name = "a-fairly-long-command-name"

    @click.group(context_settings={"terminal_width": 80})
    def cli():
        pass

    @cli.command(name, help=text)
    def long_cmd():
        pass

    @cli.command(help=text)
    def x():
        pass

    short = long_cmd.get_short_help_str(80 - 6 - len(name))
    assert short != long_cmd.get_short_help_str(80 - 6 - 1)
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert f"  {name}  {short}" in lines
    assert f"  x{' ' * 27}{short}" in lines


# Compatibility 5
def test_guard_info_dict_without_aliases_has_no_new_keys():
    cli = make_plain_cli()
    with click.Context(cli, info_name="cli") as ctx:
        info = cli.to_info_dict(ctx)
        ctx_info = ctx.to_info_dict()
    base = {"name", "params", "help", "epilog", "short_help", "hidden", "deprecated"}
    assert set(info) == base | {"commands", "chain"}
    assert list(info["commands"]) == ["list", "remove"]
    assert set(info["commands"]["remove"]) == base
    assert set(info["commands"]["list"]) == base
    assert set(ctx_info) == {
        "command",
        "info_name",
        "allow_extra_args",
        "allow_interspersed_args",
        "ignore_unknown_options",
        "auto_envvar_prefix",
    }
    assert ctx_info["info_name"] == "cli"


# Compatibility 6
def test_guard_context_settings_forwarded(runner):
    @click.group(context_settings={"help_option_names": ["-h", "--help"]})
    def cli():
        pass

    @cli.command(context_settings={"show_default": True})
    @click.option("--name", default="x")
    def sub(name):
        click.echo(name)

    result = runner.invoke(cli, ["-h"])
    assert result.exit_code == 0
    assert "-h, --help  Show this message and exit." in result.output
    result = runner.invoke(cli, ["sub", "-h"])
    assert result.exit_code == 0
    assert "  --name TEXT  [default: x]" in result.output.splitlines()
    result = runner.invoke(cli, ["sub"])
    assert result.output == "x\n"


# Compatibility 6
def test_guard_default_map_and_envvar_prefix_from_info_name(runner):
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--name", default="d")
    @click.pass_context
    def sub(ctx, name):
        click.echo(f"{name} {ctx.auto_envvar_prefix}")

    assert runner.invoke(cli, ["sub"]).output == "d None\n"
    result = runner.invoke(cli, ["sub"], default_map={"sub": {"name": "dm"}})
    assert result.output == "dm None\n"
    result = runner.invoke(
        cli, ["sub"], auto_envvar_prefix="CLI", env={"CLI_SUB_NAME": "env"}
    )
    assert result.output == "env CLI_SUB\n"


# Compatibility 7
def test_guard_command_collection_lookup_order(runner):
    s1 = click.Group("s1")
    s1.add_command(click.Command("a", callback=lambda: click.echo("s1 a")))
    s1.add_command(click.Command("b", callback=lambda: click.echo("s1 b")))
    s2 = click.Group("s2")
    s2.add_command(click.Command("b", callback=lambda: click.echo("s2 b")))
    s2.add_command(click.Command("c", callback=lambda: click.echo("s2 c")))
    cc = click.CommandCollection("cli", sources=[s1, s2])
    cc.add_command(click.Command("a", callback=lambda: click.echo("own a")))
    ctx = click.Context(cc, info_name="cli")
    assert cc.list_commands(ctx) == ["a", "b", "c"]
    assert runner.invoke(cc, ["a"]).output == "own a\n"
    assert runner.invoke(cc, ["b"]).output == "s1 b\n"
    assert runner.invoke(cc, ["c"]).output == "s2 c\n"


# Compatibility 7
def test_guard_command_collection_nested_chain_error():
    src = click.Group("src")
    src.add_command(click.Group("inner"))
    cc = click.CommandCollection("cli", sources=[src], chain=True)
    ctx = click.Context(cc, info_name="cli")
    with pytest.raises(RuntimeError, match="Found the group 'inner'"):
        cc.get_command(ctx, "inner")


# Compatibility 8
def test_guard_hidden_commands_stay_out_of_help_and_completion(runner):
    cli = make_plain_cli()

    @cli.command(hidden=True)
    def secret():
        click.echo("secret ran")

    out = runner.invoke(cli, ["--help"]).output
    assert "secret" not in out
    assert completion_values(cli, [], "") == ["list", "remove"]
    assert completion_values(cli, [], "s") == []
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    assert [(i.value, i.help) for i in comp.get_completions([], "")] == [
        ("list", "List items."),
        ("remove", "Remove an item."),
    ]
    assert runner.invoke(cli, ["secret"]).output == "secret ran\n"


# Compatibility 8
def test_guard_token_normalize_func_lookup_of_registered_names(runner):
    cli = make_plain_cli()
    cli.context_settings["token_normalize_func"] = str.lower
    result = runner.invoke(cli, ["REMOVE"])
    assert result.exit_code == 0
    assert result.output == "remove remove False\n"


# Compatibility 9
def test_guard_chain_sibling_completion_skips_given_names():
    @click.group(chain=True)
    def cli():
        pass

    for name in ("a", "b", "c"):
        cli.add_command(click.Command(name))

    assert completion_values(cli, [], "") == ["a", "b", "c"]
    assert completion_values(cli, ["a"], "") == ["b", "c"]
    assert completion_values(cli, ["a", "b"], "") == ["c"]


# Compatibility 1
def test_guard_plain_dispatch_and_usage_errors(runner):
    cli = make_plain_cli()
    ctx = click.Context(cli, info_name="cli")
    remove = cli.commands["remove"]
    assert cli.resolve_command(ctx, ["remove", "x"]) == ("remove", remove, ["x"])
    assert runner.invoke(cli, ["remove", "--force"]).output == "remove remove True\n"
    result = runner.invoke(cli, ["remove", "--zzz"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli remove [OPTIONS]\n"
        "Try 'cli remove --help' for help.\n"
        "\n"
        "Error: No such option '--zzz'.\n"
    )


# Mutation coverage

# Interaction 8 (completion through alias: canonical info_name and raw invoked_as), Interaction 4 (chain mode)
def test_chain_completion_context_has_raw_invoked_as():
    @click.group(chain=True)
    def cli():
        pass

    @cli.command(aliases=["x"])
    @click.argument(
        "item",
        shell_complete=lambda ctx, param, incomplete: [
            f"{ctx.info_name}|{ctx.invoked_as}"
        ],
    )
    def a(item):
        pass

    assert completion_values(cli, ["x"], "") == ["a|x"]
    assert completion_values(cli, ["a"], "") == ["a|a"]
