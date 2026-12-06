"""The active factory: which repo pack, which local-state root, which language support.

Set once per process by the CLI (`use(...)`); modules read it with `get()`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from task_factory import config
from task_factory.lang import Language, language_for


@dataclass(frozen=True)
class Factory:
    pack: config.RepoPack
    paths: config.Paths
    lang: Language

    @property
    def src(self) -> Path:
        """The pack's source package inside the base checkout (e.g. <repo>/src/<pkg>)."""
        return self.paths.repo / self.pack.source_dir


_active: Factory | None = None


def use(pack: str | config.RepoPack | None = None, root: Path | None = None) -> Factory:
    """Make `pack` (a name, a path or a loaded RepoPack) the active one for this process."""
    global _active
    p = config.paths(root)
    rp = pack if isinstance(pack, config.RepoPack) else config.load_pack(pack, p.root)
    _active = Factory(pack=rp, paths=p, lang=language_for(rp.language))
    return _active


def get() -> Factory:
    if _active is None:
        return use()
    return _active
