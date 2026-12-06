"""Repo-pack loader, prompt templates, and the rule that no module hard-codes the target repo."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from task_factory import config
from task_factory.config import PACKAGE_DIR, PROMPTS_DIR

ROOT = Path(__file__).resolve().parent.parent
# Per-call placeholders the code fills (everything else must come from the pack).
CALL_VARS = {"cell", "cell_desc", "files", "min_files", "siblings", "feedback", "hazard_focus", "frozen", "source",
             "idea", "spec", "test_path", "tests", "conftest", "constraints", "guards", "coverage", "missing",
             "full_spec", "issues", "failures", "regressions", "hunks", "diffs", "rulings", "changes", "grep",
             "docs", "prior", "block_rule"}


def test_click_pack_loads(factory):
    p = factory.pack
    assert p.slug == "pallets/click" and p.base_commit == "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
    assert len(p.cells) == 7 and all(len(c.files) >= 3 for c in p.cells)
    assert p.source_dir == "src/click" and p.base_min_passed == 2400 and p.language == "python_pytest"
    assert len(p.hazard_categories) == 5 and p.prompt_vars["system_role"].startswith("You are a senior maintainer")
    d = p.to_dict()
    assert {c["name"] for c in d["cells"]} == set(p.cell_names)
    assert len(p.blocks) == 8 and {b["name"] for b in d["blocks"]} == {b.name for b in p.blocks}


def test_context_setting_block_only_in_the_inheritance_cell(factory):
    p = factory.pack
    for cell in p.cell_names:
        names = [b.name for b in p.blocks_for(cell)]
        assert ("context_setting" in names) == (cell == "context_config_inheritance"), cell
        assert "parameter_option" in names


def test_pack_rejects_blocks_naming_unknown_cells(tmp_path, factory):
    toml = (factory.pack.dir / "pack.toml").read_text() + '\n[[blocks]]\nname = "x"\ndescription = "d"\ncells = ["nope"]\n'
    (tmp_path / "environment").mkdir()
    (tmp_path / "environment" / "Dockerfile").write_text("FROM scratch\n")
    (tmp_path / "pack.toml").write_text(toml)
    with pytest.raises(ValueError, match="unknown cells in blocks"):
        config.load_pack(str(tmp_path))


def test_pack_missing_keys_are_reported(tmp_path):
    (tmp_path / "environment").mkdir()
    (tmp_path / "environment" / "Dockerfile").write_text("FROM scratch\n")
    (tmp_path / "pack.toml").write_text('[repo]\ndisplay_name = "X"\n')
    with pytest.raises(ValueError, match="missing keys"):
        config.load_pack(str(tmp_path))


def test_every_prompt_placeholder_is_filled(factory):
    pack_vars = set(factory.pack.template_vars())
    for p in sorted(PROMPTS_DIR.glob("*.md")):
        names = set(re.findall(r"\{\{(\w+)\}\}", p.read_text()))
        assert names <= pack_vars | CALL_VARS, (p.name, names - pack_vars - CALL_VARS)


def test_no_module_hard_codes_the_target_repo():
    """'click' may appear only in comments (grade.py's TAMPER note) — never in code or prompts."""
    hits = []
    for f in sorted(PACKAGE_DIR.rglob("*")):
        if not f.is_file() or "server" in f.relative_to(PACKAGE_DIR).parts or f.suffix not in (".py", ".md", ".sh", ""):
            continue
        for i, line in enumerate(f.read_text(errors="ignore").splitlines(), 1):
            if re.search(r"(?i)click", line) and not line.lstrip().startswith("#"):
                hits.append(f"{f.relative_to(PACKAGE_DIR)}:{i}: {line.strip()[:80]}")
    assert hits == []


def test_pyproject_pins_harbor_025():
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    assert "harbor==0.25.*" in deps
