"""`factory --help` and every subcommand's --help parse without touching Docker or models."""
from __future__ import annotations

import pytest

from task_factory import cli


@pytest.mark.parametrize("argv", [["--help"]] + [[c, "--help"] for c in cli.COMMANDS])
def test_help(argv, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(argv)
    assert e.value.code == 0
    assert "usage: factory" in capsys.readouterr().out


def test_run_options_and_defaults():
    a = cli.build_parser().parse_args(["run", "--run-id", "x"])
    o = cli._run_options(a, "x")
    assert (o.n, o.seed, o.k, o.workers, o.fresh, o.max_usd) == (1, 1, 3, 3, False, None)
    assert cli._run_options(cli.build_parser().parse_args(["run", "--no-solver"]), "y").k == 0
    for gone in (["--draft-pick"], ["--spread-gate", "off"], ["--no-fair-repair"], ["--salt", "s"], ["--tag", "t"]):
        with pytest.raises(SystemExit):
            cli.build_parser().parse_args(["run", *gone])
    assert "demo" not in cli.COMMANDS


def test_pack_command_prints_cells(capsys):
    assert cli.main(["pack"]) == 0
    assert "value_help_completion" in capsys.readouterr().out
