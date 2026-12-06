import copy
import inspect

import pytest

import click
from click.testing import CliRunner

PREC_ENV = "CLICK_TEST_INHERIT_PREC_X"


def make_chain(
    root_map=None, *, root_flag=None, mid_flag=None, leaf_flag=None, leaf_map=None
):
    """Build root -> mid -> leaf contexts without running a command."""
    root = click.Context(
        click.Command("root"),
        info_name="root",
        default_map=root_map,
        inherit_default_map=root_flag,
    )
    mid = click.Context(
        click.Command("mid"),
        parent=root,
        info_name="mid",
        inherit_default_map=mid_flag,
    )
    leaf = click.Context(
        click.Command("leaf"),
        parent=mid,
        info_name="leaf",
        default_map=leaf_map,
        inherit_default_map=leaf_flag,
    )
    return root, mid, leaf


# Behaviour 1
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, False),
        (True, True),
        (False, False),
        (1, True),
        (0, False),
        ("yes", True),
        ("", False),
    ],
)
def test_context_constructor_flag_is_bool(value, expected):
    ctx = click.Context(click.Command("c"), inherit_default_map=value)
    assert ctx.inherit_default_map is expected


# Behaviour 1
@pytest.mark.parametrize(
    ("parent_flag", "child_value", "expected"),
    [
        (True, None, True),
        (False, None, False),
        (True, False, False),
        (False, 1, True),
        (True, 0, False),
    ],
)
def test_context_flag_copies_parent_when_none(parent_flag, child_value, expected):
    parent = click.Context(click.Command("p"), inherit_default_map=parent_flag)
    child = click.Context(
        click.Command("c"),
        parent=parent,
        info_name="c",
        inherit_default_map=child_value,
    )
    assert child.inherit_default_map is expected


# Behaviour 1
def test_flag_from_context_settings_and_make_context_extra():
    cmd = click.Command("c", context_settings={"inherit_default_map": 1})
    assert cmd.make_context("c", []).inherit_default_map is True
    assert cmd.make_context("c", [], inherit_default_map=False).inherit_default_map is False
    plain = click.Command("p")
    assert plain.make_context("p", []).inherit_default_map is False
    assert plain.make_context("p", [], inherit_default_map=True).inherit_default_map is True


# Behaviour 1
def test_flag_from_main_extra(monkeypatch):
    monkeypatch.delenv("_CLI_COMPLETE", raising=False)

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--x", default="dx")
    def sub(x):
        return x

    rv = cli.main(
        ["sub"],
        prog_name="cli",
        standalone_mode=False,
        default_map={"x": "root"},
        inherit_default_map=True,
    )
    assert rv == "root"
    rv = cli.main(
        ["sub"], prog_name="cli", standalone_mode=False, default_map={"x": "root"}
    )
    assert rv == "dx"


# Behaviour 2
def test_only_lookup_context_flag_counts():
    root, mid, leaf = make_chain({"x": "r"}, root_flag=False, leaf_flag=True)
    assert root.inherit_default_map is False
    assert mid.inherit_default_map is False
    assert leaf.lookup_default("x") == "r"
    assert leaf.get_default_map_origin("x") is root

    root, mid, leaf = make_chain({"x": "r"}, root_flag=True, leaf_flag=False)
    assert mid.inherit_default_map is True
    assert mid.lookup_default("x") == "r"
    assert leaf.lookup_default("x") is None
    assert leaf.get_default_map_origin("x") is None


# Behaviour 3, Behaviour 4
def test_own_map_wins_over_ancestors():
    root, mid, leaf = make_chain(
        {"x": "r", "mid": {"x": "m"}}, leaf_flag=True, leaf_map={"x": "own"}
    )
    assert leaf.lookup_default("x") == "own"
    assert leaf.get_default_map_origin("x") is leaf


# Behaviour 3, Behaviour 4
def test_nearest_ancestor_wins():
    root, mid, leaf = make_chain({"x": "r", "mid": {"x": "m"}}, leaf_flag=True)
    assert leaf.default_map is None
    assert leaf.lookup_default("x") == "m"
    assert leaf.get_default_map_origin("x") is mid


# Behaviour 3, Behaviour 4
def test_ancestor_with_none_map_is_skipped():
    root, mid, leaf = make_chain({"x": "r"}, leaf_flag=True)
    assert mid.default_map is None
    assert leaf.lookup_default("x") == "r"
    assert leaf.get_default_map_origin("x") is root


# Behaviour 3, Behaviour 4, Interaction 1
def test_ancestor_mapping_values_are_skipped():
    root, mid, leaf = make_chain({"x": "r", "mid": {"x": {"k": 1}}}, leaf_flag=True)
    assert leaf.lookup_default("x") == "r"
    assert leaf.get_default_map_origin("x") is root

    root, mid, leaf = make_chain({"mid": {}}, leaf_flag=True)
    assert leaf.lookup_default("mid") is None
    assert leaf.get_default_map_origin("mid") is None


# Behaviour 3, Behaviour 4
def test_not_found_returns_none():
    root, mid, leaf = make_chain({"x": "r"}, leaf_flag=True)
    assert leaf.lookup_default("nope") is None
    assert leaf.lookup_default("nope", call=False) is None
    assert leaf.get_default_map_origin("nope") is None


# Behaviour 3
def test_inherited_callable_called_or_returned():
    def factory():
        return "made"

    root, mid, leaf = make_chain({"x": factory}, leaf_flag=True)
    assert leaf.lookup_default("x") == "made"
    assert leaf.lookup_default("x", call=False) is factory


# Behaviour 3, Behaviour 4, Behaviour 5
def test_inherited_none_counts_as_present_in_lookup():
    root, mid, leaf = make_chain({"x": None}, leaf_flag=True)
    assert leaf.lookup_default("x") is None
    assert leaf.get_default_map_origin("x") is root


# Behaviour 4
def test_origin_with_flag_false_is_self_or_none():
    root, mid, leaf = make_chain(
        {"x": "r", "y": "ry"}, leaf_flag=False, leaf_map={"x": "own"}
    )
    assert leaf.get_default_map_origin("x") is leaf
    assert leaf.get_default_map_origin("y") is None
    assert leaf.lookup_default("y") is None


# Interaction 1, Behaviour 3
@pytest.mark.parametrize("value", [None, 0, False, "", {"k": 1}])
def test_own_present_value_wins_even_if_falsy_or_mapping(value):
    root, mid, leaf = make_chain(
        {"x": "r", "mid": {"x": "m"}}, leaf_flag=True, leaf_map={"x": value}
    )
    result = leaf.lookup_default("x")
    assert result == value
    assert type(result) is type(value)
    assert leaf.get_default_map_origin("x") is leaf


# Example 1, Behaviour 4, Behaviour 5
@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({"inherit_default_map": True}, "verbose=True name=Ada\nDEFAULT_MAP\nTrue\n"),
        ({}, "verbose=False name=Ada\nDEFAULT\nFalse\n"),
    ],
)
def test_example_1(runner, settings, expected):
    @click.group(context_settings=settings)
    @click.option("--verbose", is_flag=True)
    def cli(verbose):
        pass

    @cli.command()
    @click.option("--verbose", is_flag=True)
    @click.option("--name", default="world")
    @click.pass_context
    def greet(ctx, verbose, name):
        click.echo(f"verbose={verbose} name={name}")
        click.echo(ctx.get_parameter_source("verbose").name)
        click.echo(ctx.get_default_map_origin("verbose") is ctx.parent)

    r = runner.invoke(
        cli, ["greet"], default_map={"verbose": True, "greet": {"name": "Ada"}}
    )
    assert r.exit_code == 0, r.output
    assert r.output == expected


# Behaviour 5
@pytest.mark.parametrize(
    ("value", "expected"),
    [("v", "x='v'\nDEFAULT_MAP\n"), (None, "x=None\nDEFAULT_MAP\n")],
)
def test_inherited_value_for_option(runner, value, expected):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.command()
    @click.option("--x", default="dx")
    @click.pass_context
    def sub(ctx, x):
        click.echo(f"x={x!r}")
        click.echo(ctx.get_parameter_source("x").name)

    r = runner.invoke(cli, ["sub"], default_map={"x": value})
    assert r.exit_code == 0, r.output
    assert r.output == expected


# Behaviour 5
@pytest.mark.parametrize(
    ("value", "expected"),
    [("v", "target='v'\nDEFAULT_MAP\n"), (None, "target=None\nDEFAULT_MAP\n")],
)
def test_inherited_value_for_argument(runner, value, expected):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.command()
    @click.argument("target", default="d")
    @click.pass_context
    def sub(ctx, target):
        click.echo(f"target={target!r}")
        click.echo(ctx.get_parameter_source("target").name)

    r = runner.invoke(cli, ["sub"], default_map={"target": value})
    assert r.exit_code == 0, r.output
    assert r.output == expected


# Interaction 1
def test_parent_section_not_used_as_option_value(runner):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.command()
    @click.option("--sub", default="ds")
    @click.option("--x", default="dx")
    def sub(sub, x):
        click.echo(f"sub={sub} x={x}")

    r = runner.invoke(cli, ["sub"], default_map={"sub": {"x": "own"}})
    assert r.exit_code == 0, r.output
    assert r.output == "sub=ds x=own\n"


# Interaction 2
@pytest.mark.parametrize(
    ("args", "env_value", "default_map", "expected"),
    [
        (["mid", "leaf"], None, {}, "param"),
        (["mid", "leaf"], None, {"x": "root"}, "root"),
        (["mid", "leaf"], None, {"x": "root", "mid": {"x": "mid"}}, "mid"),
        (
            ["mid", "leaf"],
            None,
            {"x": "root", "mid": {"x": "mid", "leaf": {"x": "own"}}},
            "own",
        ),
        (
            ["mid", "leaf"],
            "env",
            {"x": "root", "mid": {"x": "mid", "leaf": {"x": "own"}}},
            "env",
        ),
        (
            ["mid", "leaf", "--x", "cli"],
            "env",
            {"x": "root", "mid": {"x": "mid", "leaf": {"x": "own"}}},
            "cli",
        ),
    ],
)
def test_precedence(runner, args, env_value, default_map, expected):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.group()
    def mid():
        pass

    @mid.command()
    @click.option("--x", default="param", envvar=PREC_ENV)
    def leaf(x):
        click.echo(f"x={x}")

    r = runner.invoke(cli, args, env={PREC_ENV: env_value}, default_map=default_map)
    assert r.exit_code == 0, r.output
    assert r.output == f"x={expected}\n"


# Interaction 2
def test_precedence_auto_envvar_beats_inherited(runner):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.command()
    @click.option("--x", default="dx")
    def leaf(x):
        click.echo(f"x={x}")

    r = runner.invoke(
        cli,
        ["leaf"],
        auto_envvar_prefix="PFXINH",
        env={"PFXINH_LEAF_X": "auto"},
        default_map={"x": "root"},
    )
    assert r.exit_code == 0, r.output
    assert r.output == "x=auto\n"


# Interaction 2
def test_flag_false_never_consults_ancestors(runner):
    @click.group()
    def cli():
        pass

    @cli.group()
    def mid():
        pass

    @mid.command()
    @click.option("--x", default="param")
    def leaf(x):
        click.echo(f"x={x}")

    r = runner.invoke(
        cli, ["mid", "leaf"], default_map={"x": "root", "mid": {"x": "mid"}}
    )
    assert r.exit_code == 0, r.output
    assert r.output == "x=param\n"


# Example 2, Interaction 3
def test_example_2_help_shows_inherited_default(runner):
    @click.group(context_settings={"inherit_default_map": True, "show_default": True})
    def cli():
        pass

    @cli.command()
    @click.option("--port", type=int, default=80, help="Port.")
    def serve(port):
        click.echo(port)

    r = runner.invoke(cli, ["serve", "--help"], default_map={"port": 8080})
    assert r.exit_code == 0, r.output
    assert "Usage: cli serve [OPTIONS]" in r.output
    assert "  --port INTEGER  Port.  [default: 8080]" in r.output
    assert "  --help          Show this message and exit." in r.output


# Interaction 3
def test_inherited_function_is_dynamic_in_help_and_called_when_parsing(runner):
    calls = []

    def dyn():
        calls.append(1)
        return 9090

    @click.group(context_settings={"inherit_default_map": True, "show_default": True})
    def cli():
        pass

    @cli.command()
    @click.option("--port", type=int, default=80, help="Port.")
    @click.option("--seed", type=int, default=1, help="Seed.")
    def serve(port, seed):
        click.echo(f"{port} {seed}")

    r = runner.invoke(
        cli, ["serve", "--help"], default_map={"port": dyn, "seed": lambda: 7}
    )
    assert r.exit_code == 0, r.output
    assert "  --port INTEGER  Port.  [default: (dynamic)]" in r.output
    assert "  --seed INTEGER  Seed.  [default: (dynamic)]" in r.output
    assert calls == []

    r = runner.invoke(cli, ["serve"], default_map={"port": dyn, "seed": lambda: 7})
    assert r.exit_code == 0, r.output
    assert r.output == "9090 7\n"
    assert calls


# Interaction 4
def test_prompt_offers_inherited_default(runner):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.command()
    @click.option("--name", prompt=True)
    @click.pass_context
    def sub(ctx, name):
        click.echo(f"name={name}")
        click.echo(ctx.get_parameter_source("name").name)

    r = runner.invoke(cli, ["sub"], input="\n", default_map={"name": "Ada"})
    assert r.exit_code == 0, r.output
    assert "Name [Ada]: " in r.output
    assert r.output.endswith("name=Ada\nPROMPT\n")


# Interaction 5, Interaction 9
def test_chain_mode_inherits_from_chain_group_and_ancestors(runner):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.group(chain=True)
    def ch():
        pass

    @ch.command()
    @click.option("--x", default="dx")
    @click.option("--y", default="dy")
    def a(x, y):
        click.echo(f"a: x={x} y={y}")

    @ch.command()
    @click.option("--x", default="dx")
    @click.option("--y", default="dy")
    def b(x, y):
        click.echo(f"b: x={x} y={y}")

    @ch.command(context_settings={"inherit_default_map": False})
    @click.option("--x", default="dx")
    @click.option("--y", default="dy")
    def c(x, y):
        click.echo(f"c: x={x} y={y}")

    r = runner.invoke(
        cli,
        ["ch", "a", "b", "c"],
        default_map={"y": "top", "ch": {"x": "ch", "a": {"x": "own"}}},
    )
    assert r.exit_code == 0, r.output
    assert r.output == "a: x=own y=top\nb: x=ch y=top\nc: x=dx y=dy\n"


# Interaction 6
@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({"inherit_default_map": True}, "x=root y=callerval z=dz w=None\n"),
        ({}, "x=dx y=dy z=dz w='dw'\n"),
    ],
)
def test_context_invoke_other_command_inherits(runner, settings, expected):
    @click.command(context_settings={"inherit_default_map": False})
    @click.option("--x", default="dx")
    @click.option("--y", default="dy")
    @click.option("--z", default="dz")
    @click.option("--w", default="dw")
    def target(x, y, z, w):
        click.echo(f"x={x} y={y} z={z} w={w!r}")

    @click.group(context_settings=settings)
    def cli():
        pass

    @cli.command()
    @click.pass_context
    def caller(ctx):
        ctx.invoke(target)

    r = runner.invoke(
        cli,
        ["caller"],
        default_map={"x": "root", "w": None, "caller": {"y": "callerval"}},
    )
    assert r.exit_code == 0, r.output
    assert r.output == expected


# Interaction 6
def test_context_forward_fills_missing_from_inherited(runner):
    @click.command()
    @click.option("--x", default="dx")
    @click.option("--y", default="dy")
    def target(x, y):
        click.echo(f"x={x} y={y}")

    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.command()
    @click.option("--y", default="cy")
    @click.pass_context
    def caller(ctx, y):
        ctx.forward(target)

    r = runner.invoke(cli, ["caller", "--y", "cmd"], default_map={"x": "root"})
    assert r.exit_code == 0, r.output
    assert r.output == "x=root y=cmd\n"


# Interaction 7
def test_deprecated_option_inherited_no_warning(runner):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.command()
    @click.option("--old", deprecated=True, default="do")
    def sub(old):
        click.echo(f"old={old}")

    r = runner.invoke(cli, ["sub"], default_map={"old": "v"})
    assert r.exit_code == 0, r.output
    assert r.output == "old=v\n"
    assert "DeprecationWarning" not in r.output


# Interaction 8
def test_inherited_string_split_for_nargs(runner):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.command()
    @click.option("--pair", nargs=2)
    def sub(pair):
        click.echo(repr(pair))

    r = runner.invoke(cli, ["sub"], default_map={"pair": "a b"})
    assert r.exit_code == 0, r.output
    assert r.output == "('a', 'b')\n"


# Interaction 9
@pytest.mark.parametrize(
    ("args", "default_map", "expected"),
    [
        (
            ["mid", "leaf1"],
            {"x": "root", "y": "ry", "mid": {"x": "mid"}},
            "mid: y=dy flag=False\nleaf1: x=dx flag=False\n",
        ),
        (
            ["mid", "leaf2"],
            {"x": "root", "y": "ry", "mid": {"x": "mid"}},
            "mid: y=dy flag=False\nleaf2: x=mid flag=True\n",
        ),
        (
            ["mid", "leaf2"],
            {"x": "root", "y": "ry", "mid": {"z": "unused"}},
            "mid: y=dy flag=False\nleaf2: x=root flag=True\n",
        ),
    ],
)
def test_setting_inheritance_across_levels(runner, args, default_map, expected):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.group(context_settings={"inherit_default_map": False})
    @click.option("--y", default="dy")
    @click.pass_context
    def mid(ctx, y):
        click.echo(f"mid: y={y} flag={ctx.inherit_default_map}")

    @mid.command()
    @click.option("--x", default="dx")
    @click.pass_context
    def leaf1(ctx, x):
        click.echo(f"leaf1: x={x} flag={ctx.inherit_default_map}")

    @mid.command(context_settings={"inherit_default_map": True})
    @click.option("--x", default="dx")
    @click.pass_context
    def leaf2(ctx, x):
        click.echo(f"leaf2: x={x} flag={ctx.inherit_default_map}")

    r = runner.invoke(cli, args, default_map=default_map)
    assert r.exit_code == 0, r.output
    assert r.output == expected


# Interaction 10, Behaviour 7
def test_runner_settings_override_root_but_not_subcommand():
    @click.group(context_settings={"inherit_default_map": False})
    def cli():
        pass

    @cli.command()
    @click.option("--x", default="dx")
    def on(x):
        click.echo(f"on x={x}")

    @cli.command(context_settings={"inherit_default_map": False})
    @click.option("--x", default="dx")
    def off(x):
        click.echo(f"off x={x}")

    runner = CliRunner(
        context_settings={"inherit_default_map": True, "default_map": {"x": "root"}}
    )
    r = runner.invoke(cli, ["on"])
    assert r.exit_code == 0, r.output
    assert r.output == "on x=root\n"
    r = runner.invoke(cli, ["off"])
    assert r.exit_code == 0, r.output
    assert r.output == "off x=dx\n"


# Example 3, Behaviour 6, Behaviour 7
def test_example_3():
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.pass_default_map_key("region")
    def show(region):
        click.echo(f"region={region}")

    runner = CliRunner(
        context_settings={"inherit_default_map": True, "default_map": {"region": "eu"}}
    )
    r = runner.invoke(cli, ["show"])
    assert r.exit_code == 0, r.output
    assert r.output == "region=eu\n"
    r = runner.invoke(cli, ["show"], inherit_default_map=False)
    assert r.exit_code == 0, r.output
    assert r.output == "region=None\n"


# Behaviour 6
def test_pass_default_map_key_importable_and_keeps_metadata():
    from click.decorators import pass_default_map_key

    assert click.pass_default_map_key is pass_default_map_key

    def handler(region):
        """Show the region."""
        return region

    wrapped = pass_default_map_key("region")(handler)
    assert wrapped.__name__ == "handler"
    assert wrapped.__doc__ == "Show the region."


# Behaviour 6
def test_pass_default_map_key_passes_value_first_then_other_args():
    root, mid, leaf = make_chain({"k": "v"}, leaf_flag=True)

    @click.pass_default_map_key("k")
    def f(value, extra, kw=None):
        return (value, extra, kw)

    with leaf:
        assert f("e", kw=1) == ("v", "e", 1)


# Behaviour 6
@pytest.mark.parametrize(
    ("default_map", "expected"),
    [
        ({"region": lambda: "computed"}, "region=computed name=bob\n"),
        ({"show": {"region": "own"}, "region": "root"}, "region=own name=bob\n"),
        ({}, "region=None name=bob\n"),
    ],
)
def test_pass_default_map_key_in_command(runner, default_map, expected):
    @click.group(context_settings={"inherit_default_map": True})
    def cli():
        pass

    @cli.command()
    @click.option("--name", default="n")
    @click.pass_default_map_key("region")
    def show(region, name):
        click.echo(f"region={region} name={name}")

    r = runner.invoke(cli, ["show", "--name", "bob"], default_map=default_map)
    assert r.exit_code == 0, r.output
    assert r.output == expected


# Behaviour 7
def test_runner_context_settings_default_and_copy():
    assert CliRunner().context_settings == {}
    assert isinstance(CliRunner().context_settings, dict)
    settings = {"inherit_default_map": True}
    runner = CliRunner(context_settings=settings)
    assert runner.context_settings == {"inherit_default_map": True}
    assert isinstance(runner.context_settings, dict)
    assert runner.context_settings is not settings


# Behaviour 7
def test_runner_settings_merge_per_call_wins_without_deep_merge():
    @click.command()
    @click.option("--a", default="da")
    @click.option("--b", default="db")
    def cli(a, b):
        click.echo(f"a={a} b={b}")

    settings = {"default_map": {"a": "ra", "b": "rb"}}
    runner = CliRunner(context_settings=settings)
    snapshot = copy.deepcopy(runner.context_settings)

    r = runner.invoke(cli)
    assert r.exit_code == 0, r.output
    assert r.output == "a=ra b=rb\n"
    r = runner.invoke(cli, default_map={"a": "x"})
    assert r.exit_code == 0, r.output
    assert r.output == "a=x b=db\n"
    r = runner.invoke(cli, ["--b", "cmd"])
    assert r.exit_code == 0, r.output
    assert r.output == "a=ra b=cmd\n"

    assert runner.context_settings == snapshot
    assert settings == {"default_map": {"a": "ra", "b": "rb"}}


# Existing behaviour guards


def test_guard_subcommand_without_setting_uses_parameter_default(runner):
    @click.group()
    @click.option("--x", default="gx")
    def cli(x):
        pass

    @cli.command()
    @click.option("--x", default="dx")
    @click.pass_context
    def sub(ctx, x):
        source = ctx.get_parameter_source("x").name
        click.echo(f"x={x} map={ctx.default_map!r} src={source}")

    r = runner.invoke(cli, ["sub"], default_map={"x": "root"})
    assert r.exit_code == 0, r.output
    assert r.output == "x=dx map=None src=DEFAULT\n"


def test_guard_lookup_default_own_map():
    def factory():
        return "made"

    ctx = click.Context(
        click.Command("c"), default_map={"f": factory, "m": {"k": 1}, "n": None}
    )
    assert ctx.lookup_default("missing") is None
    assert ctx.lookup_default("missing", call=False) is None
    assert ctx.lookup_default("f", call=False) is factory
    assert ctx.lookup_default("f") == "made"
    assert ctx.lookup_default("m") == {"k": 1}
    assert ctx.lookup_default("n") is None

    parent = click.Context(click.Command("p"), default_map={"x": "r"})
    child = click.Context(click.Command("c"), parent=parent, info_name="c")
    assert child.default_map is None
    assert child.lookup_default("x") is None


def test_guard_own_none_counts_as_present(runner):
    @click.command()
    @click.option("--x", default="dx")
    @click.pass_context
    def cli(ctx, x):
        click.echo(f"x={x!r} src={ctx.get_parameter_source('x').name}")

    r = runner.invoke(cli, [], default_map={"x": None})
    assert r.exit_code == 0, r.output
    assert r.output == "x=None src=DEFAULT_MAP\n"


def test_guard_to_info_dict_keys_unchanged():
    cmd = click.Command("c", params=[click.Option(["--x"])])
    with click.Context(cmd) as ctx:
        info = ctx.to_info_dict()
    assert set(info) == {
        "command",
        "info_name",
        "allow_extra_args",
        "allow_interspersed_args",
        "ignore_unknown_options",
        "auto_envvar_prefix",
    }
    assert "inherit_default_map" not in info


def test_guard_context_positional_parameter_order():
    expected = [
        "self",
        "command",
        "parent",
        "info_name",
        "obj",
        "auto_envvar_prefix",
        "default_map",
        "terminal_width",
        "max_content_width",
        "resilient_parsing",
        "allow_extra_args",
        "allow_interspersed_args",
        "ignore_unknown_options",
        "help_option_names",
        "token_normalize_func",
        "color",
        "show_default",
    ]
    names = list(inspect.signature(click.Context.__init__).parameters)
    assert names[: len(expected)] == expected

    cmd = click.Command("c")
    ctx = click.Context(cmd, None, "info", "obj", "pfx", {"a": 1}, 70, 90)
    assert ctx.info_name == "info"
    assert ctx.obj == "obj"
    assert ctx.auto_envvar_prefix == "PFX"
    assert ctx.default_map == {"a": 1}
    assert ctx.terminal_width == 70
    assert ctx.max_content_width == 90


def test_guard_cli_runner_init_parameters():
    expected = ["self", "charset", "env", "echo_stdin", "catch_exceptions", "capture"]
    names = list(inspect.signature(CliRunner.__init__).parameters)
    assert names[: len(expected)] == expected


def test_guard_invoke_prog_name(runner):
    @click.command("mycmd")
    @click.pass_context
    def named(ctx):
        click.echo(ctx.info_name)

    assert runner.invoke(named).output == "mycmd\n"
    assert runner.invoke(named, prog_name="other").output == "other\n"

    nameless = click.Command(
        None, callback=lambda: click.echo(click.get_current_context().info_name)
    )
    assert runner.invoke(nameless).output == "root\n"


def test_guard_runner_passes_same_extras(runner):
    class StrictContext(click.Context):
        def __init__(
            self, command, parent=None, info_name=None, obj=None, default_map=None
        ):
            super().__init__(
                command,
                parent=parent,
                info_name=info_name,
                obj=obj,
                default_map=default_map,
            )

    class StrictCommand(click.Command):
        context_class = StrictContext

    @click.command(cls=StrictCommand)
    @click.option("--a", default="da")
    @click.pass_context
    def cli(ctx, a):
        click.echo(f"a={a} obj={ctx.obj}")

    r = runner.invoke(cli, [], default_map={"a": "ra"}, obj="o")
    assert r.exit_code == 0, r.output
    assert r.output == "a=ra obj=o\n"
    r = runner.invoke(cli, [])
    assert r.exit_code == 0, r.output
    assert r.output == "a=da obj=None\n"


def test_guard_deprecated_option_from_default_map_no_warning(runner):
    @click.command()
    @click.option("--old", deprecated=True, default="do")
    def cli(old):
        click.echo(f"old={old}")

    r = runner.invoke(cli, [], default_map={"old": "v"})
    assert r.exit_code == 0, r.output
    assert r.output == "old=v\n"
    assert "DeprecationWarning" not in r.output


def test_guard_nargs_string_split(runner):
    @click.command()
    @click.option("--pair", nargs=2)
    def cli(pair):
        click.echo(repr(pair))

    r = runner.invoke(cli, [], default_map={"pair": "a b"})
    assert r.exit_code == 0, r.output
    assert r.output == "('a', 'b')\n"


def test_guard_help_page_unchanged_with_dynamic(runner):
    @click.command("tool")
    @click.option("--port", type=int, default=80, show_default=True, help="Port.")
    @click.option(
        "--seed", type=int, default=lambda: 1, show_default=True, help="Seed."
    )
    def tool(port, seed):
        pass

    r = runner.invoke(tool, ["--help"])
    assert r.exit_code == 0, r.output
    assert r.output == (
        "Usage: tool [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --port INTEGER  Port.  [default: 80]\n"
        "  --seed INTEGER  Seed.  [default: (dynamic)]\n"
        "  --help          Show this message and exit.\n"
    )


def test_guard_help_subcommand_ignores_parent_map(runner):
    @click.group(context_settings={"show_default": True})
    def cli():
        pass

    @cli.command()
    @click.option("--port", type=int, default=80, help="Port.")
    def serve(port):
        click.echo(port)

    r = runner.invoke(cli, ["serve", "--help"], default_map={"port": 8080})
    assert r.exit_code == 0, r.output
    assert "  --port INTEGER  Port.  [default: 80]" in r.output
