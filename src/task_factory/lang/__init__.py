"""Language support behind one interface (`Language`). Only Python + pytest is implemented."""
from __future__ import annotations

from task_factory.lang.base import Language


def language_for(name: str) -> Language:
    """The Language implementation named in a repo pack (`repo.language`)."""
    if name == "python_pytest":
        from task_factory.lang.python_pytest import PythonPytest

        return PythonPytest()
    raise ValueError(f"unsupported language {name!r} (only 'python_pytest' is built)")


__all__ = ["Language", "language_for"]
