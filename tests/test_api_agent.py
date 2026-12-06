"""The file-editing agent: the path jail and the tool loop (fake client, no network)."""
from __future__ import annotations

import os
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from task_factory import api_agent, llm
from task_factory.api_agent import Jail, ToolError


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "wt"
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "src" / "pkg" / "core.py").write_text("def f():\n    return 1\n")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("secret")
    (tmp_path / "outside.txt").write_text("do not read")
    return root


@pytest.mark.parametrize("path", ["../outside.txt", "src/../../outside.txt", ".git/config", "/etc/passwd"])
def test_jail_blocks_reads_outside(repo, path):
    with pytest.raises(ToolError):
        Jail(repo).read_file(path)


def test_jail_blocks_absolute_and_escaping_writes(repo, tmp_path):
    j = Jail(repo)
    for path in (str(tmp_path / "evil.py"), "../evil.py", ".git/hooks/pre-commit"):
        with pytest.raises(ToolError):
            j.write_file(path, "x")
    assert not (tmp_path / "evil.py").exists() and not (repo / ".git" / "hooks").exists()


def test_jail_blocks_symlink_escape(repo, tmp_path):
    os.symlink(tmp_path, repo / "link")
    j = Jail(repo)
    with pytest.raises(ToolError):
        j.read_file("link/outside.txt")
    with pytest.raises(ToolError):
        j.write_file("link/new.txt", "x")
    assert "outside" not in j.grep("do not", ".") and "link" not in j.list_dir(".")
    assert "outside" not in j.glob("**/*.txt")
    with pytest.raises(ToolError):
        j.glob("../*.txt")


def test_jail_file_tools_inside(repo):
    j = Jail(repo)
    assert "core.py" in j.glob("src/**/*.py") and "src/" in j.list_dir(".") and ".git" not in j.list_dir(".")
    assert "     1\tdef f():" in j.read_file("src/pkg/core.py")
    assert "src/pkg/core.py:2:" in j.grep(r"return \d", "src")
    j.edit_file("src/pkg/core.py", "return 1", "return 2")
    with pytest.raises(ToolError):
        j.edit_file("src/pkg/core.py", "nope", "x")
    j.write_file("src/pkg/new.py", "X = 1\n")
    assert (repo / "src/pkg/core.py").read_text().endswith("return 2\n") and (repo / "src/pkg/new.py").exists()
    with pytest.raises(ToolError):
        j.call("bash", {"cmd": "ls"})


def _msg(stop, blocks):
    return SimpleNamespace(stop_reason=stop, content=blocks,
                           usage=SimpleNamespace(model_dump=lambda: {"input_tokens": 10, "output_tokens": 5}))


class FakeClient:
    """Scripted Messages API: one tool call per turn, then a final answer."""

    def __init__(self, script):
        self.script, self.requests = list(script), []
        self.messages = self

    @contextmanager
    def stream(self, **kw):
        self.requests.append({**kw, "messages": list(kw["messages"])})
        msg = self.script.pop(0)
        yield SimpleNamespace(get_final_message=lambda: msg)


def test_tool_loop_edits_inside_and_reports_errors(repo, monkeypatch):
    tool = lambda name, args, i: SimpleNamespace(type="tool_use", name=name, input=args, id=f"t{i}")  # noqa: E731
    client = FakeClient([
        _msg("tool_use", [tool("read_file", {"path": "../outside.txt"}, 1)]),
        _msg("tool_use", [tool("edit_file", {"path": "src/pkg/core.py", "old_string": "return 1", "new_string": "return 3"}, 2)]),
        _msg("end_turn", [SimpleNamespace(type="text", text="done")]),
    ])
    monkeypatch.setattr(llm, "api_client", lambda timeout: client)
    out = api_agent.run("do it", repo, model=llm.HAIKU, system=None, effort="low", max_turns=5, timeout=60)
    assert out["result"] == "done" and out["num_turns"] == 3 and out["usage"]["input_tokens"] == 30
    assert (repo / "src/pkg/core.py").read_text().endswith("return 3\n")
    first_result = client.requests[1]["messages"][-1]["content"][0]
    assert first_result["is_error"] and "outside" in first_result["content"]
    assert "temperature" not in client.requests[0] and client.requests[0]["output_config"] == {"effort": "low"}


def test_tool_loop_turn_cap(repo, monkeypatch):
    loop = [_msg("tool_use", [SimpleNamespace(type="tool_use", name="list_dir", input={}, id=f"t{i}")]) for i in range(3)]
    monkeypatch.setattr(llm, "api_client", lambda timeout: FakeClient(loop))
    with pytest.raises(RuntimeError, match="turn cap"):
        api_agent.run("loop", repo, model=llm.HAIKU, system=None, effort="low", max_turns=3, timeout=60)
