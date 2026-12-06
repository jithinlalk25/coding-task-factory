"""Prompt templates: `prompts/<name>.md` with {{placeholders}} filled from the repo pack + call."""
from __future__ import annotations

import re

from task_factory import context
from task_factory.config import PROMPTS_DIR

_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def fill(name: str, **kw: object) -> str:
    """Render one prompt. Pack variables (lib, version, src, prompt_vars...) are always available;
    call arguments win. Single pass: placeholders inside inserted values (source code, specs)
    are never expanded."""
    text = (PROMPTS_DIR / f"{name}.md").read_text()
    values = {**context.get().pack.template_vars(), **kw}
    missing = set(_PLACEHOLDER.findall(text)) - set(values)
    if missing:
        raise KeyError(f"unfilled placeholders in prompt {name}: {sorted(missing)}")
    return _PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), text)
