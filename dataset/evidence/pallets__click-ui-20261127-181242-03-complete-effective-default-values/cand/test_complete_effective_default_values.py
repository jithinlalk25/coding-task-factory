import enum
import io

import pytest

import click
from click.core import ParameterSource
from click.shell_completion import CompletionItem
from click.shell_completion import ShellComplete


class Color(enum.Enum):
    RED = 1
    GREEN = 2
    BLUE = 3


ENV_NAMES = (
    "CLI_PORT",
    "CLI_SUB_PORT",
    "CDT_PORT",
    "CDT_FIRST",
    "CDT_SECOND",
    "CDT_FLAG",
)


def complete(cli, args, incomplete, **ctx_args):
    comp = ShellComplete(cli, ctx_args, "cli", "_CLI_COMPLETE")
    return [
        (i.value, i.help, i.source and i.source.name)
        for i in comp.get_completions(args, incomplete)
    ]


def get_items(cli, args, incomplete, **ctx_args):
    comp = ShellComplete(cli, ctx_args, "cli", "_CLI_COMPLETE")
    return comp.get_completions(args, incomplete)


def value_types(items):
    return [(i.value, i.type) for i in items]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


# Behaviour 1
@pytest.mark.parametrize(
    ("param_type", "value", "expect"),
    [
        (click.INT, None, None),
        (click.INT, 80, "80"),
        (click.FLOAT, 1.5, "1.5"),
        (click.STRING, "abc", "abc"),
        (click.STRING, "", ""),
        (click.IntRange(0, 10), 5, "5"),
        (click.Path(), "a/b", "a/b"),
    ],
)
def test_base_format_value(param_type, value, expect):
    assert param_type.format_value(value, None, None) == expect


# Behaviour 1
def test_base_format_value_custom_type():
    class Upper(click.ParamType):
        name = "upper"

        def convert(self, value, param, ctx):
            return str(value).upper()

    upper = Upper()
    assert upper.format_value(None, None, None) is None
    assert upper.format_value(12, None, None) == "12"
    assert upper.format_value("abc", None, None) == "abc"


# Behaviour 2
def test_choice_format_value():
    choice = click.Choice(["red", "green", "blue"])
    assert choice.format_value(None, None, None) is None
    assert choice.format_value("green", None, None) == "green"
    assert click.Choice(Color).format_value(Color.RED, None, None) == "RED"
    insensitive = click.Choice(["Foo", "Bar"], case_sensitive=False)
    assert insensitive.format_value("Foo", None, None) == "foo"


# Behaviour 2
def test_choice_format_value_uses_context_normalization():
    ctx = click.Context(click.Command("x"), token_normalize_func=lambda s: s.upper())
    assert click.Choice(["a", "b"]).format_value("a", None, ctx) == "A"


# Behaviour 3
@pytest.mark.parametrize(
    ("value", "expect"),
    [
        (True, "true"),
        (False, "false"),
        ("yes", "true"),
        ("0", "false"),
        (" On ", "true"),
        ("FALSE", "false"),
        ("maybe", None),
        (None, None),
        (1, None),
        (0, None),
        (1.0, None),
    ],
)
def test_bool_format_value(value, expect):
    assert click.BOOL.format_value(value, None, None) == expect
    assert type(click.BOOL)().format_value(value, None, None) == expect


# Behaviour 4
def test_file_format_value_always_none():
    f = click.File()
    assert f.format_value(None, None, None) is None
    assert f.format_value("data.txt", None, None) is None
    assert f.format_value("-", None, None) is None
    assert click.File("w").format_value(io.StringIO(), None, None) is None


# Example 1, Behaviour 5, Behaviour 8, Interaction 3
def test_example_1_default_and_choice():
    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080)
    @click.option(
        "--color", type=click.Choice(["red", "green", "blue"]), default="green"
    )
    def cli(port, color):
        pass

    assert complete(cli, ["--port"], "") == [("8080", "default", "DEFAULT")]
    assert complete(cli, ["--color"], "") == [
        ("green", "default", "DEFAULT"),
        ("red", None, None),
        ("blue", None, None),
    ]
    assert complete(cli, ["--color"], "b") == [("blue", None, None)]


# Example 2, Interaction 1, Interaction 6
def test_example_2_env_and_default_map_on_subcommand(monkeypatch):
    @click.group()
    def cli():
        pass

    @cli.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080)
    def sub(port):
        pass

    dm = {"sub": {"port": 9}}
    assert complete(
        cli, ["sub", "--port"], "", auto_envvar_prefix="CLI", default_map=dm
    ) == [("9", "configured default", "DEFAULT_MAP")]
    monkeypatch.setenv("CLI_SUB_PORT", "9000")
    assert complete(
        cli, ["sub", "--port"], "", auto_envvar_prefix="CLI", default_map=dm
    ) == [("9000", "from env var CLI_SUB_PORT", "ENVIRONMENT")]


# Example 3, Behaviour 8, Behaviour 9, Interaction 4
def test_example_3_custom_completion_with_and_without_setting():
    def names(ctx, param, incomplete):
        return ["alice", "bob"]

    @click.command(complete_defaults=True)
    @click.option("--user", default="bob", shell_complete=names)
    def cli(user):
        pass

    assert complete(cli, ["--user"], "") == [
        ("bob", "default", "DEFAULT"),
        ("alice", None, None),
    ]
    cli.complete_defaults = False
    assert complete(cli, ["--user"], "") == [
        ("alice", None, None),
        ("bob", None, None),
    ]


# Behaviour 7
def test_default_item_attributes():
    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080)
    def cli(port):
        pass

    items = get_items(cli, ["--port"], "")
    assert len(items) == 1
    item = items[0]
    assert isinstance(item, CompletionItem)
    assert item.value == "8080"
    assert item.type == "plain"
    assert item.help == "default"
    assert item.source is ParameterSource.DEFAULT
    assert click.ParameterSource is ParameterSource


# Behaviour 5
@pytest.mark.parametrize(
    ("incomplete", "expect"),
    [
        ("", [("8080", "default", "DEFAULT")]),
        ("8", [("8080", "default", "DEFAULT")]),
        ("80", [("8080", "default", "DEFAULT")]),
        ("8080", [("8080", "default", "DEFAULT")]),
        ("9", []),
        ("80800", []),
    ],
)
def test_default_item_prefix_match(incomplete, expect):
    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080)
    def cli(port):
        pass

    assert complete(cli, ["--port"], incomplete) == expect


# Behaviour 5
def test_default_item_prefix_check_is_case_sensitive():
    @click.command(complete_defaults=True)
    @click.option("--user", default="Bob")
    def cli(user):
        pass

    assert complete(cli, ["--user"], "B") == [("Bob", "default", "DEFAULT")]
    assert complete(cli, ["--user"], "b") == []


# Behaviour 5
def test_default_item_for_argument_value():
    @click.command(complete_defaults=True)
    @click.argument("name", default="world")
    def cli(name):
        pass

    assert complete(cli, [], "") == [("world", "default", "DEFAULT")]
    assert complete(cli, [], "w") == [("world", "default", "DEFAULT")]
    assert complete(cli, [], "x") == []


# Behaviour 5, Behaviour 8, Interaction 3
def test_default_item_for_choice_argument():
    @click.command(complete_defaults=True)
    @click.argument("level", type=click.Choice(["a", "b", "c"]), default="b")
    def cli(level):
        pass

    assert complete(cli, [], "") == [
        ("b", "default", "DEFAULT"),
        ("a", None, None),
        ("c", None, None),
    ]


# Behaviour 6
def test_value_used_is_converted_value(monkeypatch):
    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080, envvar="CDT_PORT")
    @click.option("--count", type=int, default=lambda: 42)
    def cli(port, count):
        pass

    assert complete(cli, ["--count"], "") == [("42", "default", "DEFAULT")]
    assert complete(cli, ["--port"], "", default_map={"port": "0042"}) == [
        ("42", "configured default", "DEFAULT_MAP")
    ]
    monkeypatch.setenv("CDT_PORT", "0080")
    assert complete(cli, ["--port"], "") == [
        ("80", "from env var CDT_PORT", "ENVIRONMENT")
    ]


# Behaviour 3, Behaviour 6
def test_bool_option_default_rendering(monkeypatch):
    @click.command(complete_defaults=True)
    @click.option("--enabled", type=bool, default=True, envvar="CDT_FLAG")
    def cli(enabled):
        pass

    assert complete(cli, ["--enabled"], "") == [("true", "default", "DEFAULT")]
    monkeypatch.setenv("CDT_FLAG", "off")
    assert complete(cli, ["--enabled"], "") == [
        ("false", "from env var CDT_FLAG", "ENVIRONMENT")
    ]


# Behaviour 7
@pytest.mark.parametrize(
    ("envvar", "env", "prefix", "expect"),
    [
        ("CDT_PORT", {"CDT_PORT": "5"}, None, ("5", "from env var CDT_PORT")),
        (
            ["CDT_FIRST", "CDT_SECOND"],
            {"CDT_FIRST": "5", "CDT_SECOND": "7"},
            None,
            ("5", "from env var CDT_FIRST"),
        ),
        (
            ["CDT_FIRST", "CDT_SECOND"],
            {"CDT_FIRST": "", "CDT_SECOND": "7"},
            None,
            ("7", "from env var CDT_SECOND"),
        ),
        (
            ["CDT_FIRST", "CDT_SECOND"],
            {"CDT_SECOND": "7"},
            None,
            ("7", "from env var CDT_SECOND"),
        ),
        (None, {"CLI_PORT": "6"}, "CLI", ("6", "from env var CLI_PORT")),
        (
            "CDT_PORT",
            {"CDT_PORT": "", "CLI_PORT": "6"},
            "CLI",
            ("6", "from env var CLI_PORT"),
        ),
        (
            ["CDT_FIRST", "CDT_SECOND"],
            {"CLI_PORT": "6"},
            "CLI",
            ("6", "from env var CLI_PORT"),
        ),
    ],
)
def test_env_var_label(monkeypatch, envvar, env, prefix, expect):
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080, envvar=envvar)
    def cli(port):
        pass

    ctx_args = {} if prefix is None else {"auto_envvar_prefix": prefix}
    assert complete(cli, ["--port"], "", **ctx_args) == [
        (expect[0], expect[1], "ENVIRONMENT")
    ]


# Behaviour 8, Interaction 4
def test_dedup_only_removes_plain_items_with_same_value():
    def items(ctx, param, incomplete):
        return [
            CompletionItem("alice", help="A"),
            CompletionItem("bob", help="B"),
            CompletionItem("bob", type="file"),
            CompletionItem("carol"),
        ]

    @click.command(complete_defaults=True)
    @click.option("--user", default="bob", shell_complete=items)
    def cli(user):
        pass

    result = get_items(cli, ["--user"], "")
    assert [(i.value, i.type, i.help) for i in result] == [
        ("bob", "plain", "default"),
        ("alice", "plain", "A"),
        ("bob", "file", None),
        ("carol", "plain", None),
    ]


# Behaviour 8
def test_path_markers_are_kept_after_default_item(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    @click.command(complete_defaults=True)
    @click.option("--out", type=click.Path(), default="out.txt")
    @click.option("--where", type=click.Path(file_okay=False), default="build")
    def cli(out, where):
        pass

    assert value_types(get_items(cli, ["--out"], "")) == [
        ("out.txt", "plain"),
        ("", "file"),
    ]
    assert value_types(get_items(cli, ["--where"], "")) == [
        ("build", "plain"),
        ("", "dir"),
    ]


# Behaviour 9, Compatibility 1
def test_setting_off_returns_todays_results():
    @click.command()
    @click.option("--port", type=int, default=8080)
    @click.option(
        "--color", type=click.Choice(["red", "green", "blue"]), default="green"
    )
    def cli(port, color):
        pass

    assert cli.complete_defaults is False
    assert complete(cli, ["--port"], "") == []
    assert complete(cli, ["--color"], "") == [
        ("red", None, None),
        ("green", None, None),
        ("blue", None, None),
    ]


# Behaviour 10
def test_hidden_option_gets_default_item():
    @click.command(complete_defaults=True)
    @click.option("--secret", default="s3", hidden=True)
    def cli(secret):
        pass

    assert complete(cli, ["--secret"], "") == [("s3", "default", "DEFAULT")]


# Behaviour 11
@pytest.mark.parametrize(
    ("shell", "env", "expect"),
    [
        ("bash", {"COMP_WORDS": "cli --port ", "COMP_CWORD": "2"}, "plain,8080\n"),
        (
            "zsh",
            {"COMP_WORDS": "cli --port ", "COMP_CWORD": "2"},
            "plain\n8080\ndefault\n",
        ),
        (
            "fish",
            {"COMP_WORDS": "cli --port", "COMP_CWORD": ""},
            "plain,8080\tdefault\n",
        ),
    ],
)
def test_shell_output_of_default_item(runner, shell, env, expect):
    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080)
    def cli(port):
        pass

    result = runner.invoke(
        cli, env={"_CLI_COMPLETE": f"{shell}_complete", **env}, prog_name="cli"
    )
    assert result.exit_code == 0
    assert result.output == expect


# Interaction 1
def test_precedence_env_then_default_map_then_default(monkeypatch):
    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080, envvar="CDT_PORT")
    def cli(port):
        pass

    assert complete(cli, ["--port"], "") == [("8080", "default", "DEFAULT")]
    assert complete(cli, ["--port"], "", default_map={"port": 9}) == [
        ("9", "configured default", "DEFAULT_MAP")
    ]
    monkeypatch.setenv("CDT_PORT", "5")
    items = get_items(cli, ["--port"], "", default_map={"port": 9})
    assert len(items) == 1
    assert items[0].value == "5"
    assert items[0].help == "from env var CDT_PORT"
    assert items[0].source is ParameterSource.ENVIRONMENT


# Interaction 2
def test_value_from_command_line_adds_nothing():
    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080)
    @click.option(
        "--color", type=click.Choice(["red", "green", "blue"]), default="green"
    )
    def cli(port, color):
        pass

    assert complete(cli, ["--port", "1", "--port"], "") == []
    assert complete(cli, ["--color", "red", "--color"], "") == [
        ("red", None, None),
        ("green", None, None),
        ("blue", None, None),
    ]


# Interaction 2
def test_prompt_option_does_not_prompt_during_completion():
    @click.command(complete_defaults=True)
    @click.option("--name", prompt=True, default="bob")
    def cli(name):
        pass

    assert complete(cli, ["--name"], "") == [("bob", "default", "DEFAULT")]


# Interaction 3
def test_choice_enum_and_case_insensitive_defaults():
    @click.command(complete_defaults=True)
    @click.option("--color", type=click.Choice(Color), default=Color.RED)
    @click.option(
        "--mode",
        type=click.Choice(["Foo", "Bar"], case_sensitive=False),
        default="Foo",
    )
    @click.option("--last", type=click.Choice(["a", "b", "c"]), default="c")
    def cli(color, mode, last):
        pass

    assert complete(cli, ["--color"], "") == [
        ("RED", "default", "DEFAULT"),
        ("GREEN", None, None),
        ("BLUE", None, None),
    ]
    assert complete(cli, ["--mode"], "") == [
        ("foo", "default", "DEFAULT"),
        ("bar", None, None),
    ]
    assert complete(cli, ["--mode"], "F") == [("foo", None, None)]
    assert complete(cli, ["--last"], "") == [
        ("c", "default", "DEFAULT"),
        ("a", None, None),
        ("b", None, None),
    ]


# Interaction 5
@pytest.mark.parametrize(
    ("incomplete", "expect"),
    [
        ("--port=", [("8080", "default", "DEFAULT")]),
        ("--port=80", [("8080", "default", "DEFAULT")]),
        ("--port=9", []),
    ],
)
def test_equals_forms(incomplete, expect):
    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080)
    def cli(port):
        pass

    assert complete(cli, [], incomplete) == expect
    value = incomplete.partition("=")[2]
    assert complete(cli, ["--port"], value) == expect


# Interaction 6
def test_group_setting_is_not_inherited():
    @click.group(complete_defaults=True)
    @click.option("--level", type=int, default=3)
    def cli(level):
        pass

    @cli.command()
    @click.option("--port", type=int, default=8080)
    def sub(port):
        pass

    assert complete(cli, ["--level"], "") == [("3", "default", "DEFAULT")]
    assert complete(cli, ["sub", "--port"], "") == []


# Interaction 6
def test_subcommand_setting_applies_under_plain_group():
    @click.group()
    @click.option("--level", type=int, default=3)
    def cli(level):
        pass

    @cli.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080)
    def sub(port):
        pass

    assert complete(cli, ["--level"], "") == []
    assert complete(cli, ["sub", "--port"], "") == [
        ("8080", "default", "DEFAULT")
    ]


# Interaction 6
def test_nested_group_created_with_group_group():
    @click.group()
    def cli():
        pass

    @cli.group(complete_defaults=True)
    @click.option("--level", type=int, default=3)
    def sub(level):
        pass

    @sub.command()
    def leaf():
        pass

    assert sub.complete_defaults is True
    assert complete(cli, ["sub", "--level"], "") == [("3", "default", "DEFAULT")]


# Interaction 6
def test_chain_mode_uses_chained_subcommand_setting():
    @click.group(chain=True, complete_defaults=True)
    def cli():
        pass

    @cli.command("a", complete_defaults=True)
    @click.option("--x", type=int, default=1)
    def a(x):
        pass

    @cli.command("b")
    @click.option("--y", type=int, default=2)
    def b(y):
        pass

    assert complete(cli, ["a", "b", "--y"], "") == []
    assert complete(cli, ["b", "a", "--x"], "") == [("1", "default", "DEFAULT")]


# Interaction 7
def test_skipped_parameters_return_todays_results():
    def custom(ctx, param, incomplete):
        return ["a", "b"]

    @click.command(complete_defaults=True)
    @click.option("--tag", multiple=True, default=["a"], shell_complete=custom)
    @click.option("--pt", type=int, nargs=2, default=(1, 2), shell_complete=custom)
    @click.option("--extra", expose_value=False, default="a", shell_complete=custom)
    @click.option("--name", shell_complete=custom)
    def cli(tag, pt, name):
        pass

    expect = [("a", None, None), ("b", None, None)]
    assert complete(cli, ["--tag"], "") == expect
    assert complete(cli, ["--pt"], "") == expect
    assert complete(cli, ["--extra"], "") == expect
    assert complete(cli, ["--name"], "") == expect


# Interaction 7, Compatibility 5
def test_failed_conversion_gives_no_item_and_no_error(monkeypatch):
    @click.command(complete_defaults=True)
    @click.option("--port", type=int, default=8080, envvar="CDT_PORT")
    @click.option(
        "--color",
        type=click.Choice(["red", "green", "blue"]),
        default="green",
        envvar="CDT_FLAG",
    )
    def cli(port, color):
        pass

    assert complete(cli, ["--port"], "", default_map={"port": "abc"}) == []
    monkeypatch.setenv("CDT_PORT", "abc")
    monkeypatch.setenv("CDT_FLAG", "purple")
    assert complete(cli, ["--port"], "") == []
    assert complete(cli, ["--color"], "") == [
        ("red", None, None),
        ("green", None, None),
        ("blue", None, None),
    ]


# Interaction 7, Behaviour 4
def test_file_type_gives_no_default_item(tmp_path):
    target = tmp_path / "out.txt"

    @click.command(complete_defaults=True)
    @click.option("--out", type=click.File("w"), default=str(target))
    def cli(out):
        pass

    assert value_types(get_items(cli, ["--out"], "")) == [("", "file")]


# Interaction 8, Compatibility 4
def test_option_name_completion_unchanged():
    def build(cd):
        @click.command("cli", complete_defaults=cd)
        @click.option("--port", type=int, default=8080)
        @click.option("--secret", default="s", hidden=True)
        @click.option("--tag", multiple=True, default=["a"])
        def cli(port, secret, tag):
            pass

        return cli

    on, off = build(True), build(False)
    assert [v for v, _, _ in complete(on, [], "--")] == ["--port", "--tag", "--help"]
    assert [v for v, _, _ in complete(on, ["--port", "1"], "--")] == [
        "--tag",
        "--help",
    ]
    for args in ([], ["--port", "1"], ["--tag", "x"]):
        assert complete(on, args, "--") == complete(off, args, "--")


# Interaction 8
def test_subcommand_name_completion_unchanged():
    def build(cd):
        @click.group("cli", complete_defaults=cd)
        @click.option("--level", type=int, default=1)
        def cli(level):
            pass

        @cli.command("alpha", help="Alpha.")
        def alpha():
            pass

        @cli.command("beta")
        def beta():
            pass

        return cli

    on, off = build(True), build(False)
    assert [v for v, _, _ in complete(on, [], "")] == ["alpha", "beta"]
    assert complete(on, [], "") == complete(off, [], "")
    assert complete(on, [], "a") == complete(off, [], "a")


# Interaction 8, Compatibility 7
def test_help_output_unchanged(runner):
    def build(cd):
        @click.command("cli", complete_defaults=cd)
        @click.option("--port", type=int, default=8080, show_default=True)
        @click.option(
            "--mode",
            type=click.Choice(["Foo", "Bar"], case_sensitive=False),
            default="Foo",
            show_default=True,
        )
        @click.option("--enabled", type=bool, default=True, show_default=True)
        def cli(port, mode, enabled):
            pass

        return cli

    on = runner.invoke(build(True), ["--help"])
    off = runner.invoke(build(False), ["--help"])
    assert on.exit_code == 0
    assert "Usage: cli [OPTIONS]" in on.output
    assert "[default: 8080]" in on.output
    assert "[default: Foo]" in on.output
    assert "[default: True]" in on.output
    assert on.output == off.output


# Interaction 8, Compatibility 2
def test_info_dict_unchanged():
    def build(cd):
        @click.group("cli", complete_defaults=cd)
        @click.option("--port", type=int, default=8080)
        def cli(port):
            pass

        @cli.command("sub", complete_defaults=cd)
        @click.option("--color", type=click.Choice(["red", "green"]), default="red")
        def sub(color):
            pass

        return cli

    on, off = build(True), build(False)
    on_ctx = click.Context(on, info_name="cli")
    off_ctx = click.Context(off, info_name="cli")
    on_info = on_ctx.to_info_dict()
    assert on_info == off_ctx.to_info_dict()
    assert "complete_defaults" not in on_info
    assert "complete_defaults" not in on_info["command"]
    assert "complete_defaults" not in on_info["command"]["commands"]["sub"]
    assert on.to_info_dict(on_ctx) == off.to_info_dict(off_ctx)


# Interaction 8, Compatibility 3
def test_direct_param_shell_complete_unchanged():
    @click.command(complete_defaults=True)
    @click.option(
        "--color", type=click.Choice(["red", "green", "blue"]), default="green"
    )
    def cli(color):
        pass

    param = next(p for p in cli.params if p.name == "color")
    with cli.make_context("cli", [], resilient_parsing=True) as ctx:
        assert [i.value for i in param.shell_complete(ctx, "")] == [
            "red",
            "green",
            "blue",
        ]
        assert [i.value for i in param.shell_complete(ctx, "g")] == ["green"]
        assert all(i.source is None for i in param.shell_complete(ctx, ""))


# Public interface, Compatibility 8
def test_complete_defaults_keyword_accepted_everywhere():
    assert click.Command("c").complete_defaults is False
    assert click.Command("c", complete_defaults=True).complete_defaults is True
    assert click.Group("g", complete_defaults=True).complete_defaults is True
    assert click.Group("g").complete_defaults is False
    assert (
        click.CommandCollection("cc", complete_defaults=True).complete_defaults
        is True
    )

    @click.command(complete_defaults=True)
    def a():
        pass

    @click.command()
    def b():
        pass

    @click.group(complete_defaults=True)
    def g():
        pass

    @g.command(complete_defaults=True)
    def c():
        pass

    @g.group(complete_defaults=True)
    def d():
        pass

    assert a.complete_defaults is True
    assert b.complete_defaults is False
    assert g.complete_defaults is True
    assert c.complete_defaults is True
    assert d.complete_defaults is True

    cmd = click.Command(
        "n", None, None, None, "h", "e", "s", "[OPTS]", False, True, True, "old"
    )
    assert cmd.help == "h"
    assert cmd.deprecated == "old"
    assert cmd.complete_defaults is False


# Existing behaviour guards


def test_guard_value_completion_lists_unchanged(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def names(ctx, param, incomplete):
        return ["alice", "bob"]

    @click.command()
    @click.option("--port", type=int, default=8080)
    @click.option(
        "--color", type=click.Choice(["red", "green", "blue"]), default="green"
    )
    @click.option("--shade", type=click.Choice(Color), default=Color.RED)
    @click.option("--user", default="bob", shell_complete=names)
    @click.option("--out", type=click.Path(), default="out.txt")
    def cli(port, color, shade, user, out):
        pass

    assert complete(cli, ["--port"], "") == []
    assert complete(cli, ["--color"], "") == [
        ("red", None, None),
        ("green", None, None),
        ("blue", None, None),
    ]
    assert complete(cli, ["--color"], "b") == [("blue", None, None)]
    assert complete(cli, ["--shade"], "") == [
        ("RED", None, None),
        ("GREEN", None, None),
        ("BLUE", None, None),
    ]
    assert complete(cli, ["--user"], "") == [
        ("alice", None, None),
        ("bob", None, None),
    ]
    assert value_types(get_items(cli, ["--out"], "")) == [("", "file")]


def test_guard_subcommand_completion_unchanged():
    @click.group()
    @click.option("--port", type=int, default=8080)
    def cli(port):
        pass

    @cli.command("sub")
    @click.option("--color", type=click.Choice(["red", "green"]), default="green")
    def sub(color):
        pass

    assert complete(cli, [], "") == [("sub", "", None)]
    assert complete(cli, ["sub", "--color"], "") == [
        ("red", None, None),
        ("green", None, None),
    ]


def test_guard_info_dict_keys():
    @click.group("cli")
    @click.option("--port", type=int, default=8080)
    def cli(port):
        pass

    @cli.command("sub")
    def sub():
        pass

    command_keys = {
        "name",
        "params",
        "help",
        "epilog",
        "short_help",
        "hidden",
        "deprecated",
    }
    ctx = click.Context(cli, info_name="cli")
    info = ctx.to_info_dict()
    assert set(info) == {
        "command",
        "info_name",
        "allow_extra_args",
        "allow_interspersed_args",
        "ignore_unknown_options",
        "auto_envvar_prefix",
    }
    assert set(info["command"]) == command_keys | {"commands", "chain"}
    assert set(info["command"]["commands"]["sub"]) == command_keys
    assert set(sub.to_info_dict(ctx)) == command_keys


def test_guard_choice_shell_complete_direct():
    ctx = click.Context(click.Command("cli"))
    param = click.Option(
        ["--color"], type=click.Choice(["red", "green", "blue"]), default="green"
    )
    choice = param.type
    assert [i.value for i in choice.shell_complete(ctx, param, "")] == [
        "red",
        "green",
        "blue",
    ]
    assert [i.value for i in choice.shell_complete(ctx, param, "g")] == ["green"]
    enum_choice = click.Choice(Color)
    assert [i.value for i in enum_choice.shell_complete(ctx, param, "")] == [
        "RED",
        "GREEN",
        "BLUE",
    ]
    insensitive = click.Choice(["Foo", "Bar"], case_sensitive=False)
    assert [i.value for i in insensitive.shell_complete(ctx, param, "")] == [
        "foo",
        "bar",
    ]
    assert [i.value for i in insensitive.shell_complete(ctx, param, "F")] == ["foo"]


def test_guard_option_name_completion_skips_commandline_and_hidden():
    @click.command()
    @click.option("--a")
    @click.option("--b", hidden=True)
    @click.option("--m", multiple=True)
    def cli(a, b, m):
        pass

    assert [v for v, _, _ in complete(cli, [], "--")] == ["--a", "--m", "--help"]
    assert [v for v, _, _ in complete(cli, ["--a", "x", "--m", "y"], "--")] == [
        "--m",
        "--help",
    ]


def test_guard_resilient_parsing_invalid_values(monkeypatch):
    @click.command()
    @click.option("--port", type=int, default=8080, envvar="CDT_PORT")
    @click.option(
        "--color",
        type=click.Choice(["red", "green", "blue"]),
        default="green",
        envvar="CDT_FLAG",
    )
    def cli(port, color):
        pass

    monkeypatch.delenv("CDT_PORT", raising=False)
    monkeypatch.delenv("CDT_FLAG", raising=False)
    assert complete(cli, ["--port"], "", default_map={"port": "abc"}) == []
    monkeypatch.setenv("CDT_PORT", "abc")
    monkeypatch.setenv("CDT_FLAG", "purple")
    assert complete(cli, ["--port"], "") == []
    assert complete(cli, ["--color"], "") == [
        ("red", None, None),
        ("green", None, None),
        ("blue", None, None),
    ]


def test_guard_completion_item_unknown_attribute_is_none():
    item = CompletionItem("x")
    assert item.value == "x"
    assert item.type == "plain"
    assert item.help is None
    assert item.source is None
    assert item.anything_else is None
    assert CompletionItem("x", source="y").source == "y"

    @click.command()
    @click.option("--color", type=click.Choice(["red", "green"]), default="green")
    def cli(color):
        pass

    items = get_items(cli, ["--color"], "")
    assert [i.value for i in items] == ["red", "green"]
    assert all(i.source is None for i in items)


def test_guard_help_default_strings(runner):
    @click.command()
    @click.option("--port", type=int, default=8080, show_default=True)
    @click.option(
        "--color", type=click.Choice(Color), default=Color.RED, show_default=True
    )
    @click.option(
        "--mode",
        type=click.Choice(["Foo", "Bar"], case_sensitive=False),
        default="Foo",
        show_default=True,
    )
    @click.option("--enabled", type=bool, default=True, show_default=True)
    @click.option("--flag/--no-flag", default=True, show_default=True)
    @click.option("--out", type=click.File("w"), default="-", show_default=True)
    def cli(port, color, mode, enabled, flag, out):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "[default: 8080]" in result.output
    assert "[default: RED]" in result.output
    assert "[default: Foo]" in result.output
    assert "[default: True]" in result.output
    assert "[default: flag]" in result.output
    assert "[default: -]" in result.output


@pytest.mark.parametrize(
    ("shell", "env", "expect"),
    [
        (
            "bash",
            {"COMP_WORDS": "cli --color ", "COMP_CWORD": "2"},
            "plain,red\nplain,green\nplain,blue\n",
        ),
        (
            "zsh",
            {"COMP_WORDS": "cli --color ", "COMP_CWORD": "2"},
            "plain\nred\n_\nplain\ngreen\n_\nplain\nblue\n_\n",
        ),
        (
            "fish",
            {"COMP_WORDS": "cli --color", "COMP_CWORD": ""},
            "plain,red\nplain,green\nplain,blue\n",
        ),
    ],
)
def test_guard_shell_output_unchanged(runner, shell, env, expect):
    @click.command()
    @click.option(
        "--color", type=click.Choice(["red", "green", "blue"]), default="green"
    )
    def cli(color):
        pass

    result = runner.invoke(
        cli, env={"_CLI_COMPLETE": f"{shell}_complete", **env}, prog_name="cli"
    )
    assert result.exit_code == 0
    assert result.output == expect


def test_guard_command_positional_arguments():
    cmd = click.Command(
        "n",
        {"max_content_width": 60},
        None,
        None,
        "h",
        "e",
        "s",
        "[OPTS]",
        False,
        True,
        True,
        "old",
    )
    assert cmd.context_settings == {"max_content_width": 60}
    assert cmd.help == "h"
    assert cmd.epilog == "e"
    assert cmd.short_help == "s"
    assert cmd.options_metavar == "[OPTS]"
    assert cmd.add_help_option is False
    assert cmd.no_args_is_help is True
    assert cmd.hidden is True
    assert cmd.deprecated == "old"
    grp = click.Group("g", None, True)
    assert grp.invoke_without_command is True
    assert grp.no_args_is_help is False
