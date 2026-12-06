"""Paths, settings, `.env` loading and the repo-pack loader.

Local state lives under the current working directory (the repo root):
  .factory/   repo checkout, worktrees, LLM cache, novelty caches
  runs/<id>/  one folder per pipeline run
Everything repo-specific comes from `packs/<name>/pack.toml` (RepoPack).
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROMPTS_DIR = PACKAGE_DIR / "prompts"
TEMPLATES_DIR = PACKAGE_DIR / "templates"
CHEATS_DIR = PACKAGE_DIR / "cheats"

OPUS = "claude-opus-5-5"
HAIKU = "claude-haiku-5-5"
MODEL_ALIASES = {"opus": OPUS, "haiku": HAIKU}


def model_id(name: str) -> str:
    """A model id from an alias (`opus`, `haiku`) or a full id; "" stays ""."""
    return MODEL_ALIASES.get(name.strip().lower(), name.strip())


@dataclass(frozen=True)
class Paths:
    """Every local-state location, relative to one root (default: the current directory)."""

    root: Path

    @property
    def factory(self) -> Path:
        return self.root / ".factory"

    @property
    def repo(self) -> Path:
        """The target repository checked out at the pack's base commit."""
        return self.factory / "repo"

    @property
    def repo_main(self) -> Path:
        """Shallow clone of the upstream default branch (novelty evidence)."""
        return self.factory / "repo-main"

    @property
    def worktrees(self) -> Path:
        return self.factory / "wt"

    @property
    def llm_cache(self) -> Path:
        return self.factory / "cache" / "llm"

    @property
    def novelty_cache(self) -> Path:
        return self.factory / "cache" / "novelty"

    @property
    def runs(self) -> Path:
        return self.root / "runs"

    @property
    def packs(self) -> Path:
        return self.root / "packs"


def paths(root: Path | None = None) -> Paths:
    return Paths((root or Path.cwd()).resolve())


# ---------------------------------------------------------------- .env and secrets
def read_dotenv(path: Path) -> dict[str, str]:
    """KEY=VALUE lines of a .env file (comments and blank lines skipped, quotes stripped)."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip().removeprefix("export ").strip()] = value.strip().strip("'\"")
    return out


def env_value(name: str, root: Path | None = None) -> str | None:
    """A setting from `<root>/.env` (wins over the shell, so the factory never silently runs on
    whatever account the parent shell exported), else the process environment."""
    value = read_dotenv(paths(root).root / ".env").get(name)
    return value or os.environ.get(name) or None


def resolve_backend(root: Path | None = None) -> str:
    """"api" when ANTHROPIC_API_KEY is set (.env or the environment), else "none"."""
    return "api" if env_value("ANTHROPIC_API_KEY", root) else "none"


# ---------------------------------------------------------------- repo pack
@dataclass(frozen=True)
class Cell:
    """One area of the repository a feature is planned in (a variation axis)."""

    name: str
    description: str
    files: list[str]


@dataclass(frozen=True)
class Block:
    """The main mechanism a feature is built around (a variation axis next to the cell). `cells`
    limits a block to the areas where it is the natural mechanism; empty = every cell."""

    name: str
    description: str
    cells: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RepoPack:
    """Everything specific to one target repository."""

    name: str
    dir: Path
    display_name: str
    version: str
    next_version: str
    slug: str
    url: str
    base_commit: str
    license: str
    source_dir: str
    test_dir: str
    language: str
    instance_prefix: str
    image: str
    solver_image: str
    base_min_passed: int
    main_url: str
    issues_cache: str
    changes_file: str
    changes_heading: str
    novelty_paths: list[str]
    docs_globs: list[str]
    stopwords: list[str]
    frozen_message_regex: str
    frozen_notes: list[str]
    constraints_note: str
    hazard_categories: list[str]
    cells: list[Cell]
    prompt_vars: dict[str, str] = field(default_factory=dict)
    blocks: list[Block] = field(default_factory=list)

    @property
    def environment_dir(self) -> Path:
        """Dockerfile + lock file, copied verbatim into every task package."""
        return self.dir / "environment"

    @property
    def cell_names(self) -> list[str]:
        return [c.name for c in self.cells]

    def cell(self, name: str) -> Cell:
        for c in self.cells:
            if c.name == name:
                return c
        raise KeyError(f"unknown cell {name!r}; known: {self.cell_names}")

    def blocks_for(self, cell: str) -> list[Block]:
        """Building blocks a feature in `cell` may be built around (all, when the pack has none)."""
        return [b for b in self.blocks if not b.cells or cell in b.cells]

    def template_vars(self) -> dict[str, str]:
        """Variables every prompt can use: repo naming plus the pack's prompt fragments."""
        return {"lib": self.display_name, "version": self.version, "next_version": self.next_version,
                "src": self.source_dir, "repo_slug": self.slug, **self.prompt_vars}

    def to_dict(self) -> dict:
        """JSON-friendly view (used by `factory pack --json` and run.json)."""
        return {"name": self.name, "display_name": self.display_name, "version": self.version,
                "slug": self.slug, "url": self.url, "base_commit": self.base_commit,
                "license": self.license, "source_dir": self.source_dir, "test_dir": self.test_dir,
                "language": self.language, "instance_prefix": self.instance_prefix,
                "image": self.image, "solver_image": self.solver_image,
                "base_min_passed": self.base_min_passed,
                "cells": [{"name": c.name, "description": c.description, "files": c.files}
                          for c in self.cells],
                "blocks": [{"name": b.name, "description": b.description, "cells": b.cells} for b in self.blocks]}


REQUIRED_PACK_KEYS = {
    "repo": ("display_name", "version", "next_version", "slug", "url", "base_commit", "license",
             "source_dir", "test_dir", "language", "instance_prefix"),
    "environment": ("image", "solver_image", "base_min_passed"),
    "novelty": ("main_url", "issues_cache", "changes_file", "changes_heading", "paths", "docs_globs"),
    "frozen": ("message_regex", "notes"),
    "plan": ("hazard_categories", "constraints_note"),
}


def default_pack(root: Path | None = None) -> str:
    """FACTORY_PACK if set, else the only pack under packs/."""
    chosen = env_value("FACTORY_PACK", root)
    if chosen:
        return chosen
    found = sorted(p.parent.name for p in paths(root).packs.glob("*/pack.toml"))
    if len(found) != 1:
        raise ValueError(f"choose a repo pack with --pack or FACTORY_PACK (found: {found or 'none'})")
    return found[0]


def load_pack(name_or_path: str | None = None, root: Path | None = None) -> RepoPack:
    """Load `packs/<name>/pack.toml` (or a path to a pack folder / pack.toml); default: default_pack()."""
    name_or_path = name_or_path or default_pack(root)
    p = Path(name_or_path)
    if p.suffix == ".toml":
        pack_dir = p.resolve().parent
    elif p.is_dir():
        pack_dir = p.resolve()
    else:
        pack_dir = paths(root).packs / name_or_path
    toml_path = pack_dir / "pack.toml"
    if not toml_path.is_file():
        raise FileNotFoundError(f"repo pack not found: {toml_path}")
    data = tomllib.loads(toml_path.read_text())
    missing = [f"{sec}.{k}" for sec, keys in REQUIRED_PACK_KEYS.items() for k in keys
               if k not in data.get(sec, {})]
    if missing or not data.get("cells"):
        raise ValueError(f"{toml_path}: missing keys {missing or ['cells']}")
    if not (pack_dir / "environment" / "Dockerfile").is_file():
        raise ValueError(f"{pack_dir}: environment/Dockerfile is required")
    repo, env, nov = data["repo"], data["environment"], data["novelty"]
    cells = [Cell(c["name"], c["description"], list(c["files"])) for c in data["cells"]]
    if len({c.name for c in cells}) != len(cells):
        raise ValueError(f"{toml_path}: duplicate cell names")
    blocks = [Block(b["name"], b["description"], list(b.get("cells", []))) for b in data.get("blocks", [])]
    unknown = sorted({c for b in blocks for c in b.cells} - {c.name for c in cells})
    if len({b.name for b in blocks}) != len(blocks) or unknown:
        raise ValueError(f"{toml_path}: duplicate block names or unknown cells in blocks: {unknown}")
    return RepoPack(
        name=data.get("name", pack_dir.name), dir=pack_dir,
        display_name=repo["display_name"], version=repo["version"], next_version=repo["next_version"],
        slug=repo["slug"], url=repo["url"], base_commit=repo["base_commit"], license=repo["license"],
        source_dir=repo["source_dir"].strip("/"), test_dir=repo["test_dir"].strip("/"),
        language=repo["language"], instance_prefix=repo["instance_prefix"],
        image=env["image"], solver_image=env["solver_image"], base_min_passed=int(env["base_min_passed"]),
        main_url=nov["main_url"], issues_cache=nov["issues_cache"], changes_file=nov["changes_file"],
        changes_heading=nov["changes_heading"], novelty_paths=list(nov["paths"]),
        docs_globs=list(nov["docs_globs"]), stopwords=list(nov.get("stopwords", [])),
        frozen_message_regex=data["frozen"]["message_regex"], frozen_notes=list(data["frozen"]["notes"]),
        constraints_note=data["plan"]["constraints_note"],
        hazard_categories=list(data["plan"]["hazard_categories"]),
        cells=cells, prompt_vars={k: str(v) for k, v in data.get("prompt_vars", {}).items()},
        blocks=blocks,
    )
