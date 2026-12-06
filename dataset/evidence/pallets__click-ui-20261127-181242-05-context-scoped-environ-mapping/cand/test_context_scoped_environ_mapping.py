import os
import types

import pytest

import click
from click.testing import CliRunner

ENVIRONMENT = click.ParameterSource.ENVIRONMENT
DEFAULT = click.ParameterSource.DEFAULT


def run(cmd, args=(), **extra):
    return cmd.main(list(args), prog_name="cmd", standalone_mode=False, **extra)


def make_name_cmd(**option_kwargs):
    option_kwargs.setdefault("envvar", "APP_NAME")
    option_kwargs.setdefault("default", "world")

    @click.command()
    @click.option("--name", **option_kwargs)
    @click.pass_context
    def cmd(ctx, name):
        return name, ctx.get_parameter_source("name")

    return cmd


def make_environ_reporter(keys, seen):
    @click.command()
    def cmd():
        environ = click.get_current_environ()
        seen["environ"] = environ
        for key in keys:
            click.echo(f"{key}={environ.get(key)} os={os.environ.get(key)}")

    return cmd


COMPLETE_ENV = {
    "_ROOT_COMPLETE": "bash_complete",
    "COMP_WORDS": "root ",
    "COMP_CWORD": "1",
}


def make_completion_cmd():
    def complete_item(ctx, param, incomplete):
        return [ctx.params.get("name") or "none"]

    @click.command()
    @click.option("--name", envvar="APP_NAME")
    @click.argument("item", shell_complete=complete_item)
    def cmd(name, item):
        click.echo("ran")

    return cmd


# Public interface, Behaviour 1
def test_context_environ_stored_as_is():
    cmd = click.Command("c")
    m = {"A": "1"}
    ctx = click.Context(cmd, environ=m)
    assert ctx.environ is m


# Behaviour 1, Public interface (main extra)
def test_environ_mapping_not_copied_any_mapping(monkeypatch):
    monkeypatch.setenv("APP_NAME", "from-os")
    proxy = types.MappingProxyType({"APP_NAME": "Ada"})

    @click.command()
    @click.option("--name", envvar="APP_NAME")
    @click.pass_context
    def cmd(ctx, name):
        return ctx.environ, name

    environ, name = run(cmd, environ=proxy)
    assert environ is proxy
    assert name == "Ada"


# Behaviour 1
def test_later_changes_to_mapping_are_visible(monkeypatch):
    monkeypatch.delenv("LATE_VAR", raising=False)
    m = {}

    @click.group()
    def cli():
        m["LATE_VAR"] = "late"

    @cli.command()
    @click.option("--val", envvar="LATE_VAR", default="d")
    def sub(val):
        return val

    assert run(cli, ["sub"], environ=m) == "late"


# Behaviour 2
def test_environ_inheritance_rules():
    cmd = click.Command("c")
    m = {"A": "1"}
    m2 = {"B": "2"}
    parent = click.Context(cmd, environ=m)
    assert click.Context(cmd, parent=parent).environ is m
    assert click.Context(cmd, parent=parent, environ=m2).environ is m2
    assert click.Context(cmd).environ is None
    root_none = click.Context(cmd)
    assert click.Context(cmd, parent=root_none).environ is None
    empty = {}
    assert click.Context(cmd, environ=empty).environ is empty


# Behaviour 2, Behaviour 3
def test_empty_mapping_finds_nothing(monkeypatch):
    monkeypatch.setenv("APP_NAME", "from-os")
    assert run(make_name_cmd(), environ={}) == ("world", DEFAULT)


# Behaviour 3
def test_explicit_option_envvar_reads_only_environ(monkeypatch):
    monkeypatch.setenv("APP_NAME", "from-os")
    cmd = make_name_cmd()
    assert run(cmd, environ={"APP_NAME": "Ada"}) == ("Ada", ENVIRONMENT)
    assert run(cmd, environ={"OTHER": "x"}) == ("world", DEFAULT)


# Behaviour 3
def test_argument_envvar_reads_only_environ(monkeypatch):
    monkeypatch.setenv("SRC_VAR", "from-os")

    @click.command()
    @click.argument("src", envvar="SRC_VAR", default="dflt")
    def cmd(src):
        return src

    assert run(cmd, environ={"SRC_VAR": "from-env"}) == "from-env"
    assert run(cmd, environ={}) == "dflt"


# Behaviour 3
def test_auto_envvar_prefix_reads_only_environ(monkeypatch):
    monkeypatch.setenv("TOOL_LEVEL", "9")

    @click.command()
    @click.option("--level", type=int, default=1)
    def cmd(level):
        return level

    assert run(cmd, auto_envvar_prefix="TOOL", environ={"TOOL_LEVEL": "5"}) == 5
    assert run(cmd, auto_envvar_prefix="TOOL", environ={}) == 1


# Behaviour 4
def test_no_environ_reads_os_environ(monkeypatch):
    monkeypatch.setenv("APP_NAME", "from-os")

    @click.command()
    @click.option("--name", envvar="APP_NAME")
    @click.pass_context
    def cmd(ctx, name):
        return ctx.environ, name

    assert run(cmd) == (None, "from-os")


# Behaviour 5
@pytest.mark.parametrize("environ", [{}, {"APP_NAME": ""}])
def test_missing_and_empty_values_are_unset(monkeypatch, environ):
    monkeypatch.setenv("APP_NAME", "from-os")
    assert run(make_name_cmd(), environ=environ) == ("world", DEFAULT)


# Behaviour 6, Public interface, Examples (example 4)
def test_get_current_environ_without_context():
    from click.globals import get_current_environ

    assert click.get_current_environ() is os.environ
    assert get_current_environ() is os.environ


# Behaviour 6
def test_get_current_environ_with_active_context():
    from click.globals import get_current_environ

    cmd = click.Command("c")
    m = {"A": "1"}
    with click.Context(cmd, environ=m):
        assert click.get_current_environ() is m
        assert get_current_environ() is m
    with click.Context(cmd):
        assert click.get_current_environ() is os.environ
        assert get_current_environ() is os.environ
    assert click.get_current_environ() is os.environ


# Behaviour 7
@pytest.mark.parametrize("value", ["x", "OS", "fd"])
def test_invalid_env_mode(value):
    with pytest.raises(ValueError) as excinfo:
        CliRunner(env_mode=value)
    assert str(excinfo.value) == (
        f"env_mode={value!r} is not valid. Choose from 'os' or 'context'."
    )


# Behaviour 7, Public interface
def test_env_mode_attribute():
    assert CliRunner().env_mode == "os"
    assert CliRunner(env_mode="os").env_mode == "os"
    assert CliRunner(env_mode="context").env_mode == "context"


# Behaviour 8
def test_os_mode_patches_os_environ_and_forwards_environ_extra(monkeypatch):
    monkeypatch.delenv("APP_NAME", raising=False)

    @click.command()
    @click.option("--name", envvar="APP_NAME")
    def cmd(name):
        click.echo(name)
        click.echo(os.environ.get("APP_NAME"))

    runner = CliRunner(env={"APP_NAME": "from-runner"})
    result = runner.invoke(cmd, [], environ={"APP_NAME": "from-extra"})
    assert result.exit_code == 0
    assert result.output == "from-extra\nfrom-runner\n"
    plain = runner.invoke(cmd, [])
    assert plain.exit_code == 0
    assert plain.output == "from-runner\nfrom-runner\n"
    assert "APP_NAME" not in os.environ


# Behaviour 9
def test_context_mode_builds_environ_from_os_environ(monkeypatch):
    monkeypatch.setenv("CM_BASE", "base")
    monkeypatch.setenv("CM_RUNNER_DEL", "base")
    monkeypatch.setenv("CM_INVOKE_DEL", "base")
    for key in ("CM_RUNNER", "CM_BOTH", "CM_ABSENT"):
        monkeypatch.delenv(key, raising=False)
    before = dict(os.environ)
    keys = [
        "CM_BASE",
        "CM_RUNNER",
        "CM_BOTH",
        "CM_RUNNER_DEL",
        "CM_INVOKE_DEL",
        "CM_ABSENT",
    ]
    seen = {}
    cmd = make_environ_reporter(keys, seen)
    runner_env = {
        "CM_RUNNER": "runner",
        "CM_BOTH": "runner",
        "CM_RUNNER_DEL": None,
        "CM_INVOKE_DEL": "runner",
    }
    runner_env_copy = dict(runner_env)
    invoke_env = {"CM_BOTH": "invoke", "CM_INVOKE_DEL": None, "CM_ABSENT": None}
    invoke_env_copy = dict(invoke_env)
    runner = CliRunner(env_mode="context", env=runner_env)
    result = runner.invoke(cmd, [], env=invoke_env)
    assert result.exit_code == 0
    assert result.output == (
        "CM_BASE=base os=base\n"
        "CM_RUNNER=runner os=None\n"
        "CM_BOTH=invoke os=None\n"
        "CM_RUNNER_DEL=None os=base\n"
        "CM_INVOKE_DEL=None os=base\n"
        "CM_ABSENT=None os=None\n"
    )
    assert isinstance(seen["environ"], dict)
    assert seen["environ"] is not os.environ
    assert dict(os.environ) == before
    assert runner_env == runner_env_copy
    assert invoke_env == invoke_env_copy


# Behaviour 9
def test_context_mode_starts_from_environ_keyword(monkeypatch):
    monkeypatch.setenv("CK_OS_ONLY", "os")
    base = {"CK_BASE": "base", "CK_OVER": "base", "CK_DEL": "base"}
    snapshot = dict(base)
    seen = {}
    keys = ["CK_BASE", "CK_OVER", "CK_DEL", "CK_OS_ONLY"]
    cmd = make_environ_reporter(keys, seen)
    runner = CliRunner(env_mode="context", env={"CK_OVER": "runner"})
    result = runner.invoke(cmd, [], env={"CK_DEL": None}, environ=base)
    assert result.exit_code == 0
    assert result.output == (
        "CK_BASE=base os=None\n"
        "CK_OVER=runner os=None\n"
        "CK_DEL=None os=None\n"
        "CK_OS_ONLY=None os=os\n"
    )
    assert base == snapshot
    assert isinstance(seen["environ"], dict)
    assert seen["environ"] is not base


# Behaviour 9
def test_context_mode_environ_none_starts_from_os_environ(monkeypatch):
    monkeypatch.setenv("CN_OS", "os")
    monkeypatch.delenv("CN_NOPE", raising=False)
    seen = {}
    cmd = make_environ_reporter(["CN_OS"], seen)
    runner = CliRunner(env_mode="context")
    result = runner.invoke(cmd, [], environ=None, env={"CN_NOPE": None})
    assert result.exit_code == 0
    assert result.output == "CN_OS=os os=os\n"
    assert "CN_NOPE" not in os.environ


# Behaviour 10
def test_context_mode_isolation_does_not_touch_os_environ(monkeypatch):
    monkeypatch.delenv("ISO_NEW", raising=False)
    monkeypatch.delenv("ISO_RUNNER", raising=False)
    monkeypatch.setenv("ISO_DEL", "keep")
    before = dict(os.environ)
    runner = CliRunner(env_mode="context", env={"ISO_RUNNER": "r"})
    observed = {}
    with runner.isolation(
        input="typed\n", env={"ISO_NEW": "1", "ISO_DEL": None}
    ) as (out, err, mixed):
        observed["new"] = os.environ.get("ISO_NEW")
        observed["runner"] = os.environ.get("ISO_RUNNER")
        observed["del"] = os.environ.get("ISO_DEL")
        value = click.prompt("Name")
        click.echo("hello")
        click.echo("oops", err=True)
    assert observed == {"new": None, "runner": None, "del": "keep"}
    assert value == "typed"
    assert out.getvalue().decode().replace("\r\n", "\n") == "Name: typed\nhello\n"
    assert err.getvalue().decode().replace("\r\n", "\n") == "oops\n"
    assert dict(os.environ) == before


# Interaction 1
@pytest.mark.parametrize(
    ("environ", "expected"),
    [
        ({"LEVEL_X": "explicit", "TOOL_LEVEL": "auto"}, "explicit"),
        ({"TOOL_LEVEL": "auto"}, "auto"),
        ({"LEVEL_X": "", "TOOL_LEVEL": "auto"}, "auto"),
        ({}, "dflt"),
    ],
)
def test_explicit_envvar_checked_before_auto_name(monkeypatch, environ, expected):
    monkeypatch.setenv("LEVEL_X", "os")
    monkeypatch.setenv("TOOL_LEVEL", "os")

    @click.command()
    @click.option("--level", envvar="LEVEL_X", default="dflt")
    def cmd(level):
        return level

    assert run(cmd, auto_envvar_prefix="TOOL", environ=environ) == expected


# Interaction 1
@pytest.mark.parametrize(
    ("environ", "expected"),
    [
        ({"SEQ_A": "", "SEQ_B": "two", "SEQ_C": "three"}, "two"),
        ({"SEQ_B": "two", "SEQ_C": "three"}, "two"),
        ({"SEQ_A": "one", "SEQ_B": "two"}, "one"),
        ({"SEQ_C": "three"}, "three"),
    ],
)
def test_sequence_envvar_first_non_empty(monkeypatch, environ, expected):
    monkeypatch.setenv("SEQ_A", "os")

    @click.command()
    @click.option("--val", envvar=["SEQ_A", "SEQ_B", "SEQ_C"])
    def cmd(val):
        return val

    assert run(cmd, environ=environ) == expected


# Interaction 1
def test_allow_from_autoenv_false_disables_auto_name():
    @click.command()
    @click.option("--level", default="dflt", allow_from_autoenv=False)
    def cmd(level):
        return level

    assert run(cmd, auto_envvar_prefix="TOOL", environ={"TOOL_LEVEL": "5"}) == "dflt"


# Interaction 2
@pytest.mark.parametrize(
    ("args", "environ", "default_map", "expected"),
    [
        (["--level", "cli"], {"PREC_LEVEL": "env"}, {"level": "dm"}, ("cli", "COMMANDLINE")),
        ([], {"PREC_LEVEL": "env"}, {"level": "dm"}, ("env", "ENVIRONMENT")),
        ([], {}, {"level": "dm"}, ("dm", "DEFAULT_MAP")),
        ([], {"PREC_LEVEL": ""}, {"level": "dm"}, ("dm", "DEFAULT_MAP")),
        ([], {"PREC_LEVEL": ""}, None, ("dflt", "DEFAULT")),
    ],
)
def test_value_precedence(monkeypatch, args, environ, default_map, expected):
    monkeypatch.setenv("PREC_LEVEL", "from-os")

    @click.command()
    @click.option("--level", envvar="PREC_LEVEL", default="dflt")
    @click.pass_context
    def cmd(ctx, level):
        return level, ctx.get_parameter_source("level").name

    assert run(cmd, args, environ=environ, default_map=default_map) == expected


# Interaction 3
def test_prompt_and_environ(runner, monkeypatch):
    monkeypatch.setenv("APP_NAME", "from-os")

    @click.command()
    @click.option("--name", envvar="APP_NAME", prompt=True)
    @click.pass_context
    def cmd(ctx, name):
        click.echo(f"name={name} ({ctx.get_parameter_source('name').name})")

    result = runner.invoke(cmd, [], input="typed\n", environ={"APP_NAME": "Ada"})
    assert result.exit_code == 0
    assert result.output == "name=Ada (ENVIRONMENT)\n"

    result = runner.invoke(cmd, [], input="typed\n", environ={})
    assert result.exit_code == 0
    assert result.output == "Name: typed\nname=typed (PROMPT)\n"


# Interaction 4
@pytest.mark.parametrize(
    ("deprecated", "message"),
    [
        (True, "DeprecationWarning: The option 'name' is deprecated.\n"),
        (
            "Use --other instead.",
            "DeprecationWarning: The option 'name' is deprecated."
            " Use --other instead.\n",
        ),
    ],
)
def test_deprecated_option_from_environ(runner, monkeypatch, deprecated, message):
    monkeypatch.setenv("APP_NAME", "from-os")

    @click.command()
    @click.option("--name", envvar="APP_NAME", deprecated=deprecated)
    def cmd(name):
        click.echo(name)

    result = runner.invoke(cmd, [], environ={"APP_NAME": "Ada"})
    assert result.exit_code == 0
    assert result.stderr == message
    assert result.stdout == "Ada\n"

    result = runner.invoke(cmd, [], environ={})
    assert result.exit_code == 0
    assert result.stderr == ""


# Interaction 5
@pytest.mark.parametrize(
    ("value", "expected"),
    [("fast", "fast"), ("true", "fast"), ("garbage", "slow"), ("", "slow")],
)
def test_non_bool_flag_from_environ(monkeypatch, value, expected):
    monkeypatch.setenv("FLAG_MODE", "fast")

    @click.command()
    @click.option("--mode", flag_value="fast", default="slow", envvar="FLAG_MODE")
    def cmd(mode):
        return mode

    assert run(cmd, environ={"FLAG_MODE": value}) == expected


# Interaction 5
def test_multiple_and_nargs_split_from_environ(monkeypatch):
    monkeypatch.setenv("SPLIT_TAGS", "os")

    @click.command()
    @click.option("--tag", multiple=True, envvar="SPLIT_TAGS")
    @click.option("--point", nargs=2, type=int, envvar="SPLIT_POINT")
    @click.option("--pair", nargs=2, type=int, multiple=True, envvar="SPLIT_PAIRS")
    @click.option("--path", "paths", multiple=True, type=click.Path(), envvar="SPLIT_PATHS")
    def cmd(tag, point, pair, paths):
        return tag, point, pair, paths

    environ = {
        "SPLIT_TAGS": "a b  c",
        "SPLIT_POINT": "1 2",
        "SPLIT_PAIRS": "1 2 3 4",
        "SPLIT_PATHS": f"x{os.pathsep}y",
    }
    assert run(cmd, environ=environ) == (
        ("a", "b", "c"),
        (1, 2),
        ((1, 2), (3, 4)),
        ("x", "y"),
    )


# Interaction 5
def test_conversion_error_non_standalone(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)

    @click.command()
    @click.option("--port", type=int, envvar="PORT")
    def serve(port):
        pass

    with pytest.raises(click.BadParameter) as excinfo:
        run(serve, environ={"PORT": "abc"})
    assert "'abc' is not a valid integer." in excinfo.value.format_message()


# Interaction 6
def test_inheritance_non_chained_and_nested(monkeypatch):
    monkeypatch.setenv("INH_VAL", "from-os")
    m = {"INH_VAL": "from-env"}

    @click.group()
    def root():
        pass

    @root.command()
    @click.option("--val", envvar="INH_VAL")
    @click.pass_context
    def direct(ctx, val):
        return val, ctx.environ is m, click.get_current_environ() is m

    @root.group()
    def mid():
        pass

    @mid.command()
    @click.option("--val", envvar="INH_VAL")
    @click.pass_context
    def leaf(ctx, val):
        return val, ctx.environ is m, click.get_current_environ() is m

    assert run(root, ["direct"], environ=m) == ("from-env", True, True)
    assert run(root, ["mid", "leaf"], environ=m) == ("from-env", True, True)


# Interaction 6
def test_inheritance_chain_mode(runner, monkeypatch):
    monkeypatch.setenv("CHAIN_A", "os-a")
    monkeypatch.setenv("CHAIN_B", "os-b")

    @click.group(chain=True)
    def cli():
        pass

    @cli.command("a")
    @click.option("--x", envvar="CHAIN_A")
    def a(x):
        click.echo(f"a={x}")

    @cli.command("b")
    @click.option("--x", envvar="CHAIN_B")
    def b(x):
        click.echo(f"b={x}")

    result = runner.invoke(cli, ["a", "b"], environ={"CHAIN_A": "1", "CHAIN_B": "2"})
    assert result.exit_code == 0
    assert result.output == "a=1\nb=2\n"


# Interaction 6
def test_context_invoke_inherits_and_uses_defaults_only(monkeypatch):
    monkeypatch.setenv("INV_OTHER", "from-os")
    seen = {}

    @click.command(context_settings={"environ": {"INV_OTHER": "settings"}})
    @click.option("--opt", envvar="INV_OTHER", default="d")
    @click.pass_context
    def other(ctx, opt):
        seen["environ"] = ctx.environ
        seen["current"] = click.get_current_environ()
        seen["opt"] = opt

    @click.command()
    @click.pass_context
    def main_cmd(ctx):
        ctx.invoke(other)

    m = {"INV_OTHER": "env"}
    run(main_cmd, environ=m)
    assert seen["environ"] is m
    assert seen["current"] is m
    assert seen["opt"] == "d"


# Interaction 7, Public interface (context_settings)
def test_subcommand_context_settings_replace_parent_mapping(runner, monkeypatch):
    monkeypatch.setenv("CS2_V", "from-os")
    monkeypatch.setenv("CS2_ONLY_PARENT", "from-os")
    m1 = {"CS2_V": "parent", "CS2_ONLY_PARENT": "p"}
    m2 = {"CS2_V": "child"}

    @click.group(context_settings={"environ": m1})
    @click.option("--v", envvar="CS2_V")
    def cli(v):
        click.echo(f"cli={v}")

    @cli.group(context_settings={"environ": m2})
    @click.option("--v", envvar="CS2_V")
    @click.option("--p", envvar="CS2_ONLY_PARENT", default="none")
    def sub(v, p):
        click.echo(f"sub={v} p={p}")

    @sub.command()
    @click.option("--v", envvar="CS2_V")
    @click.pass_context
    def leaf(ctx, v):
        click.echo(f"leaf={v} same={ctx.environ is m2}")

    result = runner.invoke(cli, ["sub", "leaf"])
    assert result.exit_code == 0
    assert result.output == "cli=parent\nsub=child p=none\nleaf=child same=True\n"


# Interaction 7, Public interface (make_context extra, main extra)
def test_main_and_make_context_beat_root_context_settings(monkeypatch):
    monkeypatch.setenv("CS_V", "from-os")
    settings_env = {"CS_V": "settings"}

    @click.command(context_settings={"environ": settings_env})
    @click.option("--v", envvar="CS_V", default="d")
    def cmd(v):
        return v

    assert run(cmd) == "settings"
    assert run(cmd, environ={"CS_V": "main"}) == "main"
    extra = {"CS_V": "extra"}
    ctx = cmd.make_context("cmd", [], environ=extra)
    assert ctx.environ is extra
    assert ctx.params["v"] == "extra"
    ctx2 = cmd.make_context("cmd", [])
    assert ctx2.environ is settings_env
    assert ctx2.params["v"] == "settings"


# Interaction 8
def test_completion_params_read_from_environ_extra():
    cmd = make_completion_cmd()
    runner = CliRunner(env={**COMPLETE_ENV, "APP_NAME": "fromos"})
    result = runner.invoke(cmd, [], prog_name="root", environ={"APP_NAME": "fromenv"})
    assert result.exit_code == 0
    assert result.output == "plain,fromenv\n"


# Interaction 8, Behaviour 9
def test_context_mode_completion_instruction_from_os_environ(monkeypatch):
    for key, value in COMPLETE_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("APP_NAME", "fromos")
    cmd = make_completion_cmd()
    runner = CliRunner(env_mode="context")
    result = runner.invoke(cmd, [], prog_name="root", env={"APP_NAME": "fromenv"})
    assert result.exit_code == 0
    assert result.output == "plain,fromenv\n"


# Interaction 8
def test_context_mode_runner_env_does_not_trigger_completion(monkeypatch):
    for key in COMPLETE_ENV:
        monkeypatch.delenv(key, raising=False)
    cmd = make_completion_cmd()
    runner = CliRunner(env_mode="context", env=dict(COMPLETE_ENV))
    result = runner.invoke(cmd, ["x"], prog_name="root")
    assert result.exit_code == 0
    assert result.output == "ran\n"
    result = CliRunner().invoke(cmd, ["x"], prog_name="root", environ=dict(COMPLETE_ENV))
    assert result.exit_code == 0
    assert result.output == "ran\n"


# Interaction 9
def test_help_identical_with_environ(runner, monkeypatch):
    monkeypatch.delenv("APP_NAME", raising=False)

    @click.command()
    @click.option("--name", envvar="APP_NAME", show_envvar=True, help="Name.")
    def cmd(name):
        pass

    plain = runner.invoke(cmd, ["--help"])
    with_env = runner.invoke(cmd, ["--help"], environ={"APP_NAME": "Ada"})
    ctx_mode = CliRunner(env_mode="context", env={"APP_NAME": "Ada"}).invoke(
        cmd, ["--help"]
    )
    assert plain.exit_code == with_env.exit_code == ctx_mode.exit_code == 0
    assert plain.output == with_env.output == ctx_mode.output
    assert "[env var: APP_NAME]" in with_env.output


# Interaction 9
def test_error_hint_and_usage_identical_with_environ(runner, monkeypatch):
    monkeypatch.delenv("PORT", raising=False)

    @click.command()
    @click.option("--port", type=int, envvar="PORT", show_envvar=True)
    def serve(port):
        pass

    plain = runner.invoke(serve, ["--port", "abc"])
    with_env = runner.invoke(serve, ["--port", "abc"], environ={"PORT": "1"})
    assert plain.exit_code == with_env.exit_code == 2
    assert plain.output == with_env.output
    assert "(env var: 'PORT')" in with_env.output
    assert with_env.output.startswith("Usage: serve [OPTIONS]\n")


# Interaction 9
def test_to_info_dict_unchanged_with_environ():
    cmd = make_name_cmd(show_envvar=True)
    grp = click.Group("grp", commands=[cmd])
    for command in (cmd, grp):
        with click.Context(command) as ctx:
            plain = ctx.to_info_dict()
        with click.Context(command, environ={"APP_NAME": "Ada"}) as ctx:
            info = ctx.to_info_dict()
            command_info = command.to_info_dict(ctx)
        assert info == plain
        assert "environ" not in info
        assert "environ" not in command_info
        for param in command_info["params"]:
            assert "environ" not in param
    for param in cmd.params:
        assert "environ" not in param.to_info_dict()


# Examples (example 1)
def test_example_hello(monkeypatch, capsys):
    monkeypatch.setenv("APP_NAME", "from-os")

    @click.command()
    @click.option("--name", envvar="APP_NAME", default="world")
    @click.pass_context
    def hello(ctx, name):
        click.echo(f"Hello {name}! ({ctx.get_parameter_source('name').name})")

    hello.main([], prog_name="hello", environ={"APP_NAME": "Ada"}, standalone_mode=False)
    hello.main([], prog_name="hello", environ={}, standalone_mode=False)
    assert capsys.readouterr().out == "Hello Ada! (ENVIRONMENT)\nHello world! (DEFAULT)\n"


# Examples (example 2), Behaviour 6, Behaviour 9
def test_example_context_mode_auto_prefix(monkeypatch):
    monkeypatch.delenv("TOOL_RUN_LEVEL", raising=False)

    @click.group(context_settings={"auto_envvar_prefix": "TOOL"})
    def cli():
        pass

    @cli.command("run")
    @click.option("--level", type=int, default=1)
    def run_cmd(level):
        click.echo(f"level={level}")
        click.echo(click.get_current_environ().get("TOOL_RUN_LEVEL"))
        click.echo(repr(os.environ.get("TOOL_RUN_LEVEL")))

    result = CliRunner(env_mode="context").invoke(
        cli, ["run"], env={"TOOL_RUN_LEVEL": "5"}
    )
    assert result.exit_code == 0
    assert result.output == "level=5\n5\nNone\n"


# Examples (example 3), Behaviour 8, Interaction 5
def test_example_conversion_error(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)

    @click.command()
    @click.option("--port", type=int, envvar="PORT")
    def serve(port):
        pass

    result = CliRunner().invoke(serve, [], environ={"PORT": "abc"})
    assert result.exit_code == 2
    assert result.output == (
        "Usage: serve [OPTIONS]\n"
        "Try 'serve --help' for help.\n\n"
        "Error: Invalid value for '--port': 'abc' is not a valid integer.\n"
    )


# Existing behaviour guards


def test_guard_os_environ_read_live_at_lookup_time(runner, monkeypatch):
    monkeypatch.delenv("GUARD_LIVE", raising=False)

    def set_late(ctx, param, value):
        monkeypatch.setenv("GUARD_LIVE", "late")
        return value

    @click.command()
    @click.option(
        "--first", is_flag=True, is_eager=True, expose_value=False, callback=set_late
    )
    @click.option("--live", envvar="GUARD_LIVE", default="d")
    def cmd(live):
        click.echo(live)

    result = runner.invoke(cmd, [])
    assert result.exit_code == 0
    assert result.output == "late\n"


def test_guard_monkeypatch_setenv_and_runner_env(monkeypatch):
    monkeypatch.setenv("GUARD_NAME", "patched")

    @click.command()
    @click.option("--name", envvar="GUARD_NAME", default="d")
    def cmd(name):
        click.echo(name)

    assert CliRunner().invoke(cmd, []).output == "patched\n"
    assert CliRunner(env={"GUARD_NAME": "runner"}).invoke(cmd, []).output == "runner\n"
    assert CliRunner().invoke(cmd, [], env={"GUARD_NAME": None}).output == "d\n"
    assert os.environ["GUARD_NAME"] == "patched"


def test_guard_empty_value_unset_and_sequence_first_nonempty(monkeypatch):
    monkeypatch.setenv("GUARD_A", "")
    monkeypatch.setenv("GUARD_B", "second")
    monkeypatch.setenv("GUARD_C", "third")

    @click.command()
    @click.option("--single", envvar="GUARD_A", default="d")
    @click.option("--seq", envvar=["GUARD_A", "GUARD_B", "GUARD_C"])
    @click.pass_context
    def cmd(ctx, single, seq):
        return single, ctx.get_parameter_source("single").name, seq

    assert run(cmd) == ("d", "DEFAULT", "second")


def test_guard_explicit_envvar_beats_auto_prefix(monkeypatch):
    monkeypatch.setenv("GUARD_EXPLICIT", "explicit")
    monkeypatch.setenv("GTOOL_LEVEL", "auto")

    @click.command()
    @click.option("--level", envvar="GUARD_EXPLICIT")
    def cmd(level):
        return level

    assert run(cmd, auto_envvar_prefix="GTOOL") == "explicit"
    monkeypatch.delenv("GUARD_EXPLICIT")
    assert run(cmd, auto_envvar_prefix="GTOOL") == "auto"


def test_guard_cli_runner_patches_and_restores_os_environ(monkeypatch):
    monkeypatch.setenv("GUARD_DEL", "orig")
    monkeypatch.delenv("GUARD_NEW", raising=False)

    @click.command()
    def cmd():
        click.echo(f"{os.environ.get('GUARD_NEW')} {os.environ.get('GUARD_DEL')}")
        raise RuntimeError("boom")

    runner = CliRunner(env={"GUARD_NEW": "new", "GUARD_DEL": None})
    result = runner.invoke(cmd, [])
    assert result.output == "new None\n"
    assert isinstance(result.exception, RuntimeError)
    assert os.environ["GUARD_DEL"] == "orig"
    assert "GUARD_NEW" not in os.environ


def test_guard_info_dict_keys_unchanged():
    cmd = click.Command(
        "c", params=[click.Option(["--name"], envvar="APP_NAME", show_envvar=True)]
    )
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
    assert set(info["command"]) == {
        "name",
        "params",
        "help",
        "epilog",
        "short_help",
        "hidden",
        "deprecated",
    }
    assert set(cmd.params[0].to_info_dict()) == {
        "name",
        "param_type_name",
        "opts",
        "secondary_opts",
        "type",
        "required",
        "nargs",
        "multiple",
        "default",
        "envvar",
        "help",
        "prompt",
        "is_flag",
        "flag_value",
        "count",
        "hidden",
    }
    for param in info["command"]["params"]:
        assert "environ" not in param


def test_guard_help_env_var_line(runner):
    @click.command()
    @click.option("--name", envvar="APP_NAME", show_envvar=True, help="Name.")
    def cmd(name):
        pass

    result = runner.invoke(cmd, ["--help"])
    assert result.exit_code == 0
    assert "  --name TEXT  Name.  [env var: APP_NAME]\n" in result.output


def test_guard_error_hint_with_env_var(runner, monkeypatch):
    monkeypatch.delenv("PORT", raising=False)

    @click.command()
    @click.option("--port", type=int, envvar="PORT", show_envvar=True)
    def serve(port):
        pass

    result = runner.invoke(serve, ["--port", "abc"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: serve [OPTIONS]\n"
        "Try 'serve --help' for help.\n\n"
        "Error: Invalid value for '--port' (env var: 'PORT'):"
        " 'abc' is not a valid integer.\n"
    )


def test_guard_shell_completion_via_runner_env():
    @click.group()
    def cli():
        pass

    @cli.command()
    def alpha():
        pass

    @cli.command()
    def beta():
        pass

    runner = CliRunner(
        env={
            "_ROOT_COMPLETE": "bash_complete",
            "COMP_WORDS": "root ",
            "COMP_CWORD": "1",
        }
    )
    result = runner.invoke(cli, [], prog_name="root")
    assert result.exit_code == 0
    assert result.output == "plain,alpha\nplain,beta\n"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("fast", "fast"), ("true", "fast"), ("garbage", "slow")],
)
def test_guard_non_bool_flag_envvar(monkeypatch, value, expected):
    monkeypatch.setenv("GUARD_MODE", value)

    @click.command()
    @click.option("--mode", flag_value="fast", default="slow", envvar="GUARD_MODE")
    def cmd(mode):
        return mode

    assert run(cmd) == expected


def test_guard_multiple_and_nargs_envvar_splitting(monkeypatch):
    monkeypatch.setenv("GUARD_TAGS", "a b  c")
    monkeypatch.setenv("GUARD_POINT", "1 2")
    monkeypatch.setenv("GUARD_PAIRS", "1 2 3 4")
    monkeypatch.setenv("GUARD_PATHS", f"x{os.pathsep}y")

    @click.command()
    @click.option("--tag", multiple=True, envvar="GUARD_TAGS")
    @click.option("--point", nargs=2, type=int, envvar="GUARD_POINT")
    @click.option("--pair", nargs=2, type=int, multiple=True, envvar="GUARD_PAIRS")
    @click.option("--path", "paths", multiple=True, type=click.Path(), envvar="GUARD_PATHS")
    def cmd(tag, point, pair, paths):
        return tag, point, pair, paths

    assert run(cmd) == (
        ("a", "b", "c"),
        (1, 2),
        ((1, 2), (3, 4)),
        ("x", "y"),
    )


def test_guard_context_init_positional_and_inheritance():
    grp = click.Group("root")
    sub = click.Command("sub")
    obj = object()
    parent = click.Context(grp, None, "root", obj, "app", {"sub": {"x": 1}})
    assert parent.info_name == "root"
    assert parent.obj is obj
    assert parent.auto_envvar_prefix == "APP"
    assert parent.default_map == {"sub": {"x": 1}}
    child = click.Context(sub, parent=parent, info_name="sub")
    assert child.obj is obj
    assert child.default_map == {"x": 1}
    assert child.auto_envvar_prefix == "APP_SUB"
    last = click.Context(
        sub, None, None, None, None, None, None, None, False, None, None, None,
        None, None, None, True,
    )
    assert last.show_default is True


def test_guard_cli_runner_init_positional_defaults():
    default = CliRunner()
    assert default.charset == "utf-8"
    assert default.env == {}
    assert default.echo_stdin is False
    assert default.catch_exceptions is True
    assert default.capture == "sys"
    positional = CliRunner("latin-1", {"A": "1"}, True, False, "sys")
    assert positional.charset == "latin-1"
    assert positional.env == {"A": "1"}
    assert positional.echo_stdin is True
    assert positional.catch_exceptions is False
    assert positional.capture == "sys"
