import os
import pathlib

import pytest

import click
from click.shell_completion import BashComplete
from click.shell_completion import CompletionItem
from click.shell_completion import FishComplete
from click.shell_completion import PowerShellComplete
from click.shell_completion import ZshComplete


def _symlink(target, link):
    try:
        os.symlink(target, link, target_is_directory=os.path.isdir(target))
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not supported on this system")


def _bad_param_message(path_type, value):
    with pytest.raises(click.BadParameter) as exc_info:
        path_type.convert(value, None, None)
    return exc_info.value.message


def _shells(cli):
    return {
        "bash": BashComplete(cli, {}, "cli", "_CLI_COMPLETE"),
        "fish": FishComplete(cli, {}, "cli", "_CLI_COMPLETE"),
        "zsh": ZshComplete(cli, {}, "cli", "_CLI_COMPLETE"),
        "powershell": PowerShellComplete(cli, {}, "cli", "_CLI_COMPLETE"),
    }


# Behaviour 1
@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (["json", ".yml"], (".json", ".yml")),
        ((".yml", "json"), (".yml", ".json")),
        (["json", ".json", "yml", ".yml", "json"], (".json", ".yml")),
        (["tar.gz", ".gz"], (".tar.gz", ".gz")),
        (None, ()),
        ([], ()),
        ((), ()),
    ],
)
def test_suffixes_normalization(given, expected):
    path_type = click.Path(suffixes=given)
    assert path_type.suffixes == expected
    assert isinstance(path_type.suffixes, tuple)


# Behaviour 1
def test_unrestricted_path_accepts_any_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert click.Path().suffixes == ()
    assert click.types.Path(suffixes=["json"]).suffixes == (".json",)
    assert click.Path(suffixes=[]).convert("x.txt", None, None) == "x.txt"
    assert click.Path(suffixes=None).convert("x.txt", None, None) == "x.txt"


# Behaviour 2
@pytest.mark.parametrize("given", [[""], ["json", ""]])
def test_empty_suffix_entry_raises_value_error(given):
    with pytest.raises(ValueError) as exc_info:
        click.Path(suffixes=given)
    assert str(exc_info.value) == "Suffixes must be non-empty strings."


# Behaviour 2
@pytest.mark.parametrize("given", ["json", ".json"])
def test_single_string_suffixes_raises_type_error(given):
    with pytest.raises(TypeError):
        click.Path(suffixes=given)


# Behaviour 2
def test_suffixes_require_file_okay():
    with pytest.raises(ValueError) as exc_info:
        click.Path(file_okay=False, suffixes=["json"])
    assert str(exc_info.value) == "'suffixes' requires 'file_okay=True'."
    assert click.Path(file_okay=False, suffixes=[]).suffixes == ()


# Compatibility 7
def test_suffixes_is_last_positional_parameter():
    path_type = click.Path(
        False, True, True, False, True, False, False, None, False, ["json"]
    )
    assert path_type.suffixes == (".json",)


# Behaviour 3
@pytest.mark.parametrize(
    ("value", "suffixes"),
    [
        ("a/b.tar.gz", [".gz"]),
        ("a/b.tar.gz", [".tar.gz"]),
        ("a/b.tar.gz", ["zip", "tar.gz"]),
        (".json", [".json"]),
        ("config.yml", ["json", "yml"]),
    ],
)
def test_matching_values_are_accepted(tmp_path, monkeypatch, value, suffixes):
    monkeypatch.chdir(tmp_path)
    assert click.Path(suffixes=suffixes).convert(value, None, None) == value


# Behaviour 3, Behaviour 4
@pytest.mark.parametrize(
    ("value", "suffixes", "message"),
    [
        ("x.JSON", [".json"], "File 'x.JSON' must end with one of: .json."),
        (
            "notes.txt",
            ["json", ".yml"],
            "File 'notes.txt' must end with one of: .json, .yml.",
        ),
        (
            "dir.json/file.txt",
            ["json"],
            "File 'dir.json/file.txt' must end with one of: .json.",
        ),
        ("json", ["json"], "File 'json' must end with one of: .json."),
        ("a.tar.gz", [".tar"], "File 'a.tar.gz' must end with one of: .tar."),
        (
            "x.txt",
            ["json", ".json", "yml"],
            "File 'x.txt' must end with one of: .json, .yml.",
        ),
    ],
)
def test_non_matching_values_are_rejected(
    tmp_path, monkeypatch, value, suffixes, message
):
    monkeypatch.chdir(tmp_path)
    assert _bad_param_message(click.Path(suffixes=suffixes), value) == message


# Behaviour 3, Behaviour 4
def test_bytes_values_are_decoded(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path_type = click.Path(suffixes=["json"])
    rv = path_type.convert(b"a.json", None, None)
    assert os.fsdecode(rv) == "a.json"
    assert (
        _bad_param_message(path_type, b"a.txt")
        == "File 'a.txt' must end with one of: .json."
    )


# Behaviour 4
@pytest.mark.parametrize(
    "kwargs", [{}, {"dir_okay": False}, {"exists": True}, {"readable": False}]
)
def test_failure_word_is_always_file(tmp_path, monkeypatch, kwargs):
    monkeypatch.chdir(tmp_path)
    path_type = click.Path(suffixes=["json"], **kwargs)
    assert (
        _bad_param_message(path_type, "x.txt")
        == "File 'x.txt' must end with one of: .json."
    )


# Behaviour 4
def test_failure_word_ignores_custom_type_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    class ConfigPath(click.Path):
        name = "config"

    path_type = ConfigPath(suffixes=["json"])
    path_type.name = "config"
    assert (
        _bad_param_message(path_type, "x.txt")
        == "File 'x.txt' must end with one of: .json."
    )


# Behaviour 5, Interaction 1
def test_suffix_check_runs_before_existence_check(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path_type = click.Path(exists=True, suffixes=["json", ".yml"])
    assert (
        _bad_param_message(path_type, "notes.txt")
        == "File 'notes.txt' must end with one of: .json, .yml."
    )
    path_type = click.Path(exists=False, suffixes=["json"])
    assert (
        _bad_param_message(path_type, "missing.txt")
        == "File 'missing.txt' must end with one of: .json."
    )


# Behaviour 5, Interaction 1
def test_suffix_check_runs_before_permission_checks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "x.txt"
    target.write_text("data")
    os.chmod(target, 0)
    try:
        path_type = click.Path(exists=True, readable=True, suffixes=["json"])
        assert (
            _bad_param_message(path_type, "x.txt")
            == "File 'x.txt' must end with one of: .json."
        )
        path_type = click.Path(
            exists=True, dir_okay=False, writable=True, suffixes=["json"]
        )
        assert (
            _bad_param_message(path_type, "x.txt")
            == "File 'x.txt' must end with one of: .json."
        )
    finally:
        os.chmod(target, 0o644)


# Behaviour 5, Interaction 1
def test_existing_matching_file_passes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.json").write_text("{}")
    path_type = click.Path(exists=True, dir_okay=False, suffixes=["json"])
    assert path_type.convert("a.json", None, None) == "a.json"


# Interaction 2
def test_existing_directory_skips_suffix_check(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "cfg.d").mkdir()
    path_type = click.Path(exists=True, dir_okay=True, suffixes=["json"])
    assert path_type.convert("cfg.d", None, None) == "cfg.d"
    path_type = click.Path(dir_okay=False, suffixes=["json"])
    assert _bad_param_message(path_type, "cfg.d") == "File 'cfg.d' is a directory."


# Interaction 2
def test_symlink_to_directory_skips_suffix_check(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "real.d").mkdir()
    _symlink("real.d", "linkdir")
    path_type = click.Path(exists=True, suffixes=["json"])
    assert path_type.convert("linkdir", None, None) == "linkdir"


# Interaction 3
def test_allow_dash_skips_suffix_check(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path_type = click.Path(allow_dash=True, suffixes=["json"])
    assert path_type.convert("-", None, None) == "-"
    assert path_type.convert(b"-", None, None) == b"-"
    path_type = click.Path(
        exists=True, allow_dash=True, path_type=pathlib.Path, suffixes=["json"]
    )
    rv = path_type.convert("-", None, None)
    assert isinstance(rv, pathlib.Path)
    assert rv == pathlib.Path("-")


# Interaction 3
def test_dash_without_allow_dash_is_checked(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path_type = click.Path(suffixes=["json"])
    assert (
        _bad_param_message(path_type, "-") == "File '-' must end with one of: .json."
    )


# Interaction 4
def test_resolve_path_checks_given_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data.bin").write_text("{}")
    _symlink("data.bin", "link.json")
    expected = os.path.realpath(str(tmp_path / "data.bin"))
    path_type = click.Path(exists=True, resolve_path=True, suffixes=["json"])
    assert path_type.convert("link.json", None, None) == expected
    path_type = click.Path(
        exists=True, resolve_path=True, path_type=pathlib.Path, suffixes=["json"]
    )
    rv = path_type.convert("link.json", None, None)
    assert isinstance(rv, pathlib.Path)
    assert rv == pathlib.Path(expected)


# Interaction 4
def test_resolve_path_rejects_given_name_with_wrong_suffix(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "target.json").write_text("{}")
    _symlink("target.json", "data.bin")
    path_type = click.Path(exists=True, resolve_path=True, suffixes=["json"])
    assert (
        _bad_param_message(path_type, "data.bin")
        == "File 'data.bin' must end with one of: .json."
    )


# Interaction 5
@pytest.mark.parametrize(
    ("args", "env", "default_map", "default"),
    [
        (["--cfg", "x.txt"], None, None, None),
        (["--cfg=x.txt"], None, None, None),
        ([], {"APP_CFG": "x.txt"}, None, None),
        ([], None, {"cfg": "x.txt"}, None),
        ([], None, None, "x.txt"),
    ],
)
def test_value_sources_are_checked(
    runner, tmp_path, monkeypatch, args, env, default_map, default
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("APP_CFG", raising=False)
    option_kwargs = {} if default is None else {"default": default}

    @click.command("cli")
    @click.option(
        "--cfg", type=click.Path(suffixes=["json"]), envvar="APP_CFG", **option_kwargs
    )
    def cli(cfg):
        click.echo(f"cfg={cfg}")

    extra = {} if default_map is None else {"default_map": default_map}
    result = runner.invoke(cli, args, env=env, **extra)
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--cfg': File 'x.txt' must end with one of: .json."
        in result.output
    )
    assert "cfg=" not in result.output


# Interaction 5
def test_valid_command_line_value(runner, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    @click.command("cli")
    @click.option("--cfg", type=click.Path(suffixes=["json"]))
    def cli(cfg):
        click.echo(f"cfg={cfg}")

    result = runner.invoke(cli, ["--cfg", "a.json"])
    assert result.exit_code == 0
    assert result.output == "cfg=a.json\n"


# Interaction 5
def test_multiple_envvar_items_are_each_checked(runner, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    @click.command("cli")
    @click.option(
        "--cfg", type=click.Path(suffixes=["json"]), envvar="APP_CFG", multiple=True
    )
    def cli(cfg):
        click.echo(f"cfg={list(cfg)}")

    result = runner.invoke(
        cli, [], env={"APP_CFG": os.pathsep.join(["a.json", "b.txt"])}
    )
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--cfg': File 'b.txt' must end with one of: .json."
        in result.output
    )

    result = runner.invoke(
        cli, [], env={"APP_CFG": os.pathsep.join(["a.json", "c.json"])}
    )
    assert result.exit_code == 0
    assert result.output == "cfg=['a.json', 'c.json']\n"


# Interaction 6
def test_prompt_reprompts_after_suffix_failure(runner, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    @click.command("cli")
    @click.option("--cfg", type=click.Path(suffixes=["json"]), prompt=True)
    def cli(cfg):
        click.echo(f"cfg={cfg}")

    result = runner.invoke(cli, [], input="x.txt\na.json\n")
    assert result.exit_code == 0
    assert "Error: File 'x.txt' must end with one of: .json.\n" in result.output
    assert result.output.count("Cfg: ") == 2
    assert result.output.endswith("cfg=a.json\n")


# Interaction 7, Interaction 8
def test_help_with_invalid_default_renders(runner, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    @click.command("cli")
    @click.option(
        "--cfg",
        type=click.Path(exists=True, suffixes=["json"]),
        default="x.txt",
        show_default=True,
    )
    def cli(cfg):
        click.echo(f"cfg={cfg}")

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "[default: x.txt; suffixes: .json]" in result.output
    assert "cfg=" not in result.output


# Interaction 8
def test_option_help_extra_contains_suffixes():
    class ConfigPath(click.Path):
        pass

    opt = click.Option(["--cfg"], type=click.Path(suffixes=["json", ".yml"]))
    sub = click.Option(["--sub"], type=ConfigPath(suffixes=["toml"]))
    plain = click.Option(["--plain"], type=click.Path())
    empty = click.Option(["--empty"], type=click.Path(suffixes=[]))
    cmd = click.Command("cli", params=[opt, sub, plain, empty])
    ctx = click.Context(cmd)
    assert opt.get_help_extra(ctx)["suffixes"] == (".json", ".yml")
    assert sub.get_help_extra(ctx)["suffixes"] == (".toml",)
    assert "suffixes" not in plain.get_help_extra(ctx)
    assert "suffixes" not in empty.get_help_extra(ctx)


# Interaction 8
def test_option_help_record_rendering():
    bare = click.Option(["--cfg"], type=click.Path(suffixes=["json"]))
    req = click.Option(
        ["--req"],
        type=click.Path(suffixes=["json", "yml"]),
        required=True,
        help="Req.",
    )
    env = click.Option(
        ["--env"],
        type=click.Path(suffixes=["json"]),
        envvar="CFG",
        show_envvar=True,
    )
    hidden = click.Option(
        ["--hid"], type=click.Path(suffixes=["json"]), hidden=True, help="Hidden."
    )
    cmd = click.Command("cli", params=[bare, req, env, hidden])
    ctx = click.Context(cmd)
    assert bare.get_help_record(ctx) == ("--cfg PATH", "[suffixes: .json]")
    assert req.get_help_record(ctx) == (
        "--req PATH",
        "Req.  [suffixes: .json, .yml; required]",
    )
    assert env.get_help_record(ctx) == (
        "--env PATH",
        "[env var: CFG; suffixes: .json]",
    )
    assert hidden.get_help_record(ctx) is None


# Interaction 9
def test_argument_help_record():
    src = click.Argument(
        ["src"], type=click.Path(suffixes=["json"]), help="Source file."
    )
    bare = click.Argument(["bare"], type=click.Path(suffixes=["json", "yml"]))
    cmd = click.Command("cli", params=[src, bare])
    ctx = click.Context(cmd)
    assert src.get_help_record(ctx) == ("SRC", "Source file.  [suffixes: .json]")
    assert bare.get_help_record(ctx) == ("BARE", "[suffixes: .json, .yml]")


# Interaction 9
def test_positional_section_only_when_an_argument_has_help(runner):
    @click.command("cli")
    @click.argument("src", type=click.Path(suffixes=["json"]))
    def no_help(src):
        pass

    result = runner.invoke(no_help, ["--help"])
    assert result.exit_code == 0
    assert "Positional arguments" not in result.output

    @click.command("cli")
    @click.argument("src", type=click.Path(suffixes=["json"]), help="Source.")
    def with_help(src):
        pass

    result = runner.invoke(with_help, ["--help"])
    assert result.exit_code == 0
    assert "Positional arguments:" in result.output
    assert "[suffixes: .json]" in result.output


# Interaction 10
def test_path_shell_complete_items():
    restricted = click.Option(["--cfg"], type=click.Path(suffixes=["json", ".yml"]))
    plain = click.Option(["--plain"], type=click.Path())
    cmd = click.Command("cli", params=[restricted, plain])
    ctx = click.Context(cmd)

    items = restricted.type.shell_complete(ctx, restricted, "co")
    assert len(items) == 1
    assert isinstance(items[0], CompletionItem)
    assert items[0].value == "co"
    assert items[0].type == "file"
    assert items[0].suffixes == (".json", ".yml")

    items = plain.type.shell_complete(ctx, plain, "co")
    assert len(items) == 1
    assert items[0].value == "co"
    assert items[0].type == "file"
    assert items[0].suffixes is None


# Interaction 10
def test_custom_shell_complete_replaces_type_completion():
    opt = click.Option(
        ["--cfg"],
        type=click.Path(suffixes=["json"]),
        shell_complete=lambda ctx, param, incomplete: ["custom.txt"],
    )
    cmd = click.Command("cli", params=[opt])
    ctx = click.Context(cmd)
    items = opt.shell_complete(ctx, "c")
    assert [item.value for item in items] == ["custom.txt"]
    assert items[0].type == "plain"
    assert items[0].suffixes is None


# Interaction 11
@pytest.mark.parametrize(
    ("shell", "help", "expected"),
    [
        ("bash", None, "file,co,.json .yml"),
        ("bash", "Some help", "file,co,.json .yml"),
        ("fish", None, "file,co,.json .yml"),
        ("fish", "Some help", "file,co,.json .yml\tSome help"),
        ("fish", "a\nb\tc", "file,co,.json .yml\ta\\nb c"),
        ("zsh", None, "file\nco\n.json .yml"),
        ("zsh", "Some help", "file\nco\n.json .yml"),
        ("powershell", None, "file\nco\n.json .yml"),
        ("powershell", "Some help", "file\nco\n.json .yml"),
    ],
)
def test_format_completion_with_suffixes(shell, help, expected):
    cli = click.Command("cli")
    item = CompletionItem("co", type="file", help=help, suffixes=(".json", ".yml"))
    assert _shells(cli)[shell].format_completion(item) == expected


# Interaction 11
def test_zsh_does_not_escape_colons_for_suffix_items():
    cli = click.Command("cli")
    comp = ZshComplete(cli, {}, "cli", "_CLI_COMPLETE")
    item = CompletionItem("c:o", type="file", help="Help", suffixes=(".json",))
    assert comp.format_completion(item) == "file\nc:o\n.json"
    item = CompletionItem("c:o", type="file", suffixes=(".json",))
    assert comp.format_completion(item) == "file\nc:o\n.json"


# Interaction 11
def test_completion_source_scripts_unchanged():
    cli = click.Command("cli")
    shells = _shells(cli)
    zsh = shells["zsh"].source()
    assert "_path_files -f" in zsh
    assert 'for type key descr in ${response}; do' in zsh
    fish = shells["fish"].source()
    assert "__fish_complete_path $metadata[2];" in fish
    assert 'set -l metadata (string split "," $completion);' in fish
    powershell = shells["powershell"].source()
    assert "$descr = $lines[$i + 2]" in powershell


# Interaction 12
def test_info_dict_includes_suffixes_only_when_restricted():
    info = click.Path(exists=True, suffixes=["json", ".yml"]).to_info_dict()
    assert info["suffixes"] == (".json", ".yml")
    assert info["exists"] is True
    assert info["param_type"] == "Path"
    assert "suffixes" not in click.Path(suffixes=[]).to_info_dict()
    assert "suffixes" not in click.Path().to_info_dict()


# Examples (1), Behaviour 1, Behaviour 4, Interaction 1, Interaction 5
def test_example_command_line_failure(runner, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    @click.command()
    @click.option("--cfg", type=click.Path(exists=True, suffixes=["json", ".yml"]))
    def cli(cfg):
        click.echo(cfg)

    assert cli.params[0].type.suffixes == (".json", ".yml")
    result = runner.invoke(cli, ["--cfg", "notes.txt"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "Try 'cli --help' for help.\n"
        "\n"
        "Error: Invalid value for '--cfg': File 'notes.txt' must end with one of:"
        " .json, .yml.\n"
    )


# Examples (2), Interaction 8, Interaction 9
def test_example_help_records():
    @click.command()
    @click.option(
        "--cfg",
        type=click.Path(suffixes=[".json", ".yml"]),
        default="app.json",
        show_default=True,
        envvar="APP_CFG",
        show_envvar=True,
        required=True,
        help="Config file.",
    )
    @click.argument("src", type=click.Path(suffixes=["json"]))
    def cli2(cfg, src):
        pass

    ctx = click.Context(cli2)
    assert cli2.params[0].get_help_record(ctx) == (
        "--cfg PATH",
        "Config file.  [env var: APP_CFG; default: app.json; suffixes: .json, .yml;"
        " required]",
    )
    assert cli2.params[1].get_help_record(ctx) == ("SRC", "[suffixes: .json]")


# Examples (3), Interaction 10, Interaction 11
def test_example_completion_formatting():
    @click.command()
    @click.option("--cfg", type=click.Path(suffixes=[".json", ".yml"]))
    @click.argument("src", type=click.Path(suffixes=["json"]))
    def cli2(cfg, src):
        pass

    ctx = click.Context(cli2)
    (item,) = cli2.params[0].type.shell_complete(ctx, cli2.params[0], "co")
    bash = BashComplete(cli2, {}, "cli2", "_CLI2_COMPLETE")
    zsh = ZshComplete(cli2, {}, "cli2", "_CLI2_COMPLETE")
    assert bash.format_completion(item) == "file,co,.json .yml"
    assert zsh.format_completion(item) == "file\nco\n.json .yml"


# Existing behaviour guards


# Compatibility 1
def test_guard_path_does_not_exist_message(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert (
        _bad_param_message(click.Path(exists=True), "missing.txt")
        == "Path 'missing.txt' does not exist."
    )
    assert (
        _bad_param_message(click.Path(exists=True, dir_okay=False), "missing.txt")
        == "File 'missing.txt' does not exist."
    )
    assert (
        _bad_param_message(click.Path(exists=True, file_okay=False), "missing")
        == "Directory 'missing' does not exist."
    )


# Compatibility 1
def test_guard_path_is_a_file_message(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "f.txt").write_text("x")
    assert (
        _bad_param_message(click.Path(file_okay=False), "f.txt")
        == "Directory 'f.txt' is a file."
    )


# Compatibility 1
def test_guard_path_is_a_directory_message(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "d").mkdir()
    assert (
        _bad_param_message(click.Path(dir_okay=False), "d") == "File 'd' is a directory."
    )
    assert click.Path(exists=True).convert("d", None, None) == "d"


# Compatibility 1
def test_guard_path_not_readable_message(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "secret.txt"
    target.write_text("x")
    os.chmod(target, 0)
    try:
        if os.access(target, os.R_OK):
            pytest.skip("file permissions are not enforced here")
        assert (
            _bad_param_message(click.Path(dir_okay=False), "secret.txt")
            == "File 'secret.txt' is not readable."
        )
    finally:
        os.chmod(target, 0o644)


# Compatibility 1
def test_guard_path_not_writable_message(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "ro.txt"
    target.write_text("x")
    os.chmod(target, 0o444)
    try:
        if os.access(target, os.W_OK):
            pytest.skip("file permissions are not enforced here")
        assert (
            _bad_param_message(click.Path(dir_okay=False, writable=True), "ro.txt")
            == "File 'ro.txt' is not writable."
        )
    finally:
        os.chmod(target, 0o644)


# Compatibility 1
def test_guard_path_not_executable_message(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "plain.txt"
    target.write_text("x")
    os.chmod(target, 0o644)
    if os.access(target, os.X_OK):
        pytest.skip("executable bit is not enforced here")
    assert (
        _bad_param_message(click.Path(dir_okay=False, executable=True), "plain.txt")
        == "File 'plain.txt' is not executable."
    )


# Compatibility 2
def test_guard_path_info_dict():
    assert click.Path().to_info_dict() == {
        "exists": False,
        "file_okay": True,
        "dir_okay": True,
        "writable": False,
        "readable": True,
        "allow_dash": False,
        "param_type": "Path",
        "name": "path",
    }


# Compatibility 3
def test_guard_file_and_path_completion_format():
    file_opt = click.Option(["--file"], type=click.File())
    path_opt = click.Option(["--path"], type=click.Path())
    cmd = click.Command("cli", params=[file_opt, path_opt])
    ctx = click.Context(cmd)
    shells = _shells(cmd)
    for opt in (file_opt, path_opt):
        (item,) = opt.type.shell_complete(ctx, opt, "co")
        assert shells["bash"].format_completion(item) == "file,co"
        assert shells["fish"].format_completion(item) == "file,co"
        assert shells["zsh"].format_completion(item) == "file\nco\n_"
        assert shells["powershell"].format_completion(item) == "file\nco\n_"
    item = CompletionItem("co", type="file", help="Pick one")
    assert shells["fish"].format_completion(item) == "file,co\tPick one"


# Compatibility 4
def test_guard_zsh_colon_escaping():
    comp = ZshComplete(click.Command("cli"), {}, "cli", "_CLI_COMPLETE")
    assert comp.format_completion(CompletionItem("a:b", help="h")) == "plain\na\\:b\nh"
    assert comp.format_completion(CompletionItem("a:b")) == "plain\na:b\n_"


# Compatibility 5
def test_guard_option_help_extra_order():
    ranged = click.Option(
        ["--n"], type=click.IntRange(min=0), default=1, show_default=True
    )
    full = click.Option(
        ["--m"],
        type=click.IntRange(min=0),
        default=1,
        show_default=True,
        envvar="M",
        show_envvar=True,
        required=True,
        help="Number.",
    )
    path_opt = click.Option(
        ["--cfg"],
        type=click.Path(),
        default="a.json",
        show_default=True,
        required=True,
        help="Config.",
    )
    cmd = click.Command("cli", params=[ranged, full, path_opt])
    ctx = click.Context(cmd)
    assert ranged.get_help_record(ctx) == ("--n INTEGER RANGE", "[default: 1; x>=0]")
    assert full.get_help_record(ctx) == (
        "--m INTEGER RANGE",
        "Number.  [env var: M; default: 1; x>=0; required]",
    )
    assert path_opt.get_help_record(ctx) == (
        "--cfg PATH",
        "Config.  [default: a.json; required]",
    )


# Compatibility 5
def test_guard_count_option_hides_range():
    count = click.Option(["-v", "--verbose"], count=True)
    shown = click.Option(["-q"], count=True, show_default=True)
    cmd = click.Command("cli", params=[count, shown])
    ctx = click.Context(cmd)
    assert count.get_help_extra(ctx) == {}
    assert count.get_help_record(ctx) == ("-v, --verbose", "")
    assert shown.get_help_record(ctx) == ("-q", "[default: 0]")


# Compatibility 6
def test_guard_argument_help_record():
    bare = click.Argument(["src"], type=click.Path())
    helped = click.Argument(["dst"], type=click.Path(), help="Destination.")
    text = click.Argument(["name"])
    cmd = click.Command("cli", params=[bare, helped, text])
    ctx = click.Context(cmd)
    assert bare.get_help_record(ctx) == ("SRC", "")
    assert helped.get_help_record(ctx) == ("DST", "Destination.")
    assert text.get_help_record(ctx) == ("NAME", "")


# Compatibility 6
def test_guard_positional_section_omitted(runner):
    @click.command("cli")
    @click.argument("src", type=click.Path())
    @click.argument("name")
    def cli(src, name):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Positional arguments" not in result.output


# Compatibility 7
def test_guard_path_type_conversion_and_dash(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert click.Path(path_type=bytes).convert("a.txt", None, None) == b"a.txt"
    rv = click.Path(path_type=pathlib.Path).convert("a.txt", None, None)
    assert isinstance(rv, pathlib.Path)
    assert rv == pathlib.Path("a.txt")
    assert click.Path(path_type=str).convert(b"a.txt", None, None) == "a.txt"
    assert click.Path(allow_dash=True, exists=True).convert("-", None, None) == "-"
    assert click.Path(allow_dash=True, exists=True).convert(b"-", None, None) == b"-"
    rv = click.Path(allow_dash=True, path_type=pathlib.Path).convert("-", None, None)
    assert rv == pathlib.Path("-")
    assert (
        _bad_param_message(click.Path(exists=True), "-") == "Path '-' does not exist."
    )


# Compatibility 7
def test_guard_path_positional_parameters():
    path_type = click.Path(
        True, True, False, True, False, False, True, pathlib.Path, True
    )
    assert path_type.exists is True
    assert path_type.file_okay is True
    assert path_type.dir_okay is False
    assert path_type.writable is True
    assert path_type.readable is False
    assert path_type.resolve_path is False
    assert path_type.allow_dash is True
    assert path_type.type is pathlib.Path
    assert path_type.executable is True
