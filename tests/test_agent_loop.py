"""API agent: cut-off turns with tool calls, the per-turn output cap, tool errors returned to the
model instead of crashing the attempt, the case-insensitive .git jail, and the system prompt."""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from task_factory import api_agent, context, llm
from task_factory.api_agent import Jail, ToolError


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "wt"
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "src" / "pkg" / "core.py").write_text("def f():\n    return 1\n")
    (root / "src" / "pkg" / "blob.bin").write_bytes(b"\xff\xfe\x00\x81binary")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("secret")
    return root


def _msg(stop, blocks):
    return SimpleNamespace(stop_reason=stop, content=blocks,
                           usage=SimpleNamespace(model_dump=lambda: {"input_tokens": 10, "output_tokens": 5}))


def _tool(name, args, i):
    return SimpleNamespace(type="tool_use", name=name, input=args, id=f"t{i}")


class FakeClient:
    def __init__(self, script):
        self.script, self.requests = list(script), []
        self.messages = self

    @contextmanager
    def stream(self, **kw):
        self.requests.append({**kw, "messages": list(kw["messages"])})
        msg = self.script.pop(0)
        yield SimpleNamespace(get_final_message=lambda: msg, close=lambda: None)


def test_cut_off_tool_calls_get_error_results_and_never_run(repo, monkeypatch):
    """max_tokens in the middle of a write_file: the next request must answer that tool_use with a
    tool_result (else HTTP 400), and the partial write must not happen."""
    client = FakeClient([
        _msg("max_tokens", [SimpleNamespace(type="text", text="rewriting"),
                            _tool("write_file", {"path": "src/pkg/core.py", "content": "def f(:\n"}, 1)]),
        _msg("max_tokens", [SimpleNamespace(type="text", text="still thinking about it")]),
        _msg("end_turn", [SimpleNamespace(type="text", text="done\nTEST_ISSUE: t::x: contradicts the spec")]),
    ])
    monkeypatch.setattr(llm, "api_client", lambda timeout: client)
    out = api_agent.run("do it", repo, model=llm.OPUS, system=None, effort="high", max_turns=5, timeout=60)
    assert out["num_turns"] == 3 and "TEST_ISSUE: t::x" in out["result"]
    assert (repo / "src/pkg/core.py").read_text() == "def f():\n    return 1\n"  # the cut-off write never ran
    reply = client.requests[1]["messages"][-1]
    assert reply["role"] == "user"
    results = [b for b in reply["content"] if b["type"] == "tool_result"]
    assert [r["tool_use_id"] for r in results] == ["t1"] and results[0]["is_error"]
    assert "edit_file" in results[0]["content"]
    assert reply["content"][-1]["type"] == "text" and reply["content"][0]["type"] == "tool_result"
    plain = client.requests[2]["messages"][-1]["content"]  # a cut-off reply without tool calls
    assert [b["type"] for b in plain] == ["text"]
    assert all(r["max_tokens"] == llm.max_output(llm.OPUS) >= 128000 for r in client.requests)


def test_system_prompt_is_repo_agnostic_and_complete(repo, monkeypatch):
    pack = context.get().pack
    text = api_agent.system_prompt()
    for must in (pack.display_name, pack.version, f"{pack.source_dir}/", "TEST_ISSUE: <test name>: <why>",
                 "edit_file", "write_file", "read_file", "grep", "glob", "list_dir", ".git"):
        assert must in text, must
    from task_factory.config import PROMPTS_DIR
    raw = (PROMPTS_DIR / "api_agent_system.md").read_text()
    assert pack.display_name not in raw and "{{lib}}" in raw and "{{src}}" in raw
    client = FakeClient([_msg("end_turn", [SimpleNamespace(type="text", text="ok")])])
    monkeypatch.setattr(llm, "api_client", lambda timeout: client)
    api_agent.run("x", repo, model=llm.HAIKU, system="EXTRA", effort="low", max_turns=2, timeout=60)
    assert client.requests[0]["system"] == text + "\n\nEXTRA"


def test_agent_wall_clock_timeout(repo, monkeypatch):
    closed = threading.Event()

    class Slow:
        def __init__(self):
            self.messages = self

        @contextmanager
        def stream(self, **kw):
            def wait():
                closed.wait(5)
                raise OSError("stream closed")
            yield SimpleNamespace(get_final_message=wait, close=closed.set)

    monkeypatch.setattr(llm, "api_client", lambda timeout: Slow())
    with pytest.raises(TimeoutError, match="agent exceeded"):
        api_agent.run("x", repo, model=llm.HAIKU, system=None, effort="low", max_turns=2, timeout=0.3)


@pytest.mark.parametrize("name, args, needle", [
    ("read_file", {"path": "src/pkg/core.py", "start_line": "abc"}, "bad arguments"),
    ("read_file", {"path": "src/pkg/co\x00re.py"}, "bad arguments"),
    ("read_file", {"path": "src/pkg/core.py", "max_lines": None}, "bad arguments"),
    ("edit_file", {"path": "src/pkg/blob.bin", "old_string": "a", "new_string": "b"}, "not a text file"),
    ("write_file", {"path": "src/pkg/core.py/inner.py", "content": "x"}, "failed"),  # parent is a file
    ("write_file", {"path": "src/pkg", "content": "x"}, "directory"),
    ("list_dir", {"path": "src/pkg/core.py"}, "not a directory"),
    ("grep", {"pattern": "("}, "bad regex"),
    ("write_file", {"path": "src/x.py"}, "bad arguments"),
])
def test_tool_errors_go_back_to_the_model(repo, name, args, needle):
    with pytest.raises(ToolError, match=needle):
        Jail(repo).call(name, args)


def test_tool_error_inside_the_loop_does_not_crash_the_attempt(repo, monkeypatch):
    client = FakeClient([
        _msg("tool_use", [_tool("read_file", {"path": "src/pkg/core.py", "start_line": "x"}, 1),
                          _tool("edit_file", {"path": "src/pkg/blob.bin", "old_string": "a", "new_string": "b"}, 2)]),
        _msg("end_turn", [SimpleNamespace(type="text", text="done")]),
    ])
    monkeypatch.setattr(llm, "api_client", lambda timeout: client)
    out = api_agent.run("x", repo, model=llm.HAIKU, system=None, effort="low", max_turns=3, timeout=60)
    results = client.requests[1]["messages"][-1]["content"]
    assert out["result"] == "done" and [r["is_error"] for r in results] == [True, True]


@pytest.mark.parametrize("path", [".GIT/config", ".Git/hooks/pre-commit", "src/../.gIt/config", "src/.git/x"])
def test_git_dir_blocked_in_any_case(repo, path):
    j = Jail(repo)
    with pytest.raises(ToolError, match=".git"):
        j.write_file(path, "x")
    with pytest.raises(ToolError):
        j.read_file(path)
    assert not (repo / ".git" / "hooks").exists()


def test_git_reached_through_another_name_is_blocked(repo):
    os.symlink(repo / ".git", repo / "meta")
    j = Jail(repo)
    with pytest.raises(ToolError, match=".git"):
        j.read_file("meta/config")
    assert "meta" not in j.list_dir(".")


def test_worktree_git_file_is_blocked(tmp_path):
    """In a git worktree .git is a file ('gitdir: ...'): it is off limits too, in any case."""
    root = tmp_path / "wt"
    root.mkdir()
    (root / ".git").write_text("gitdir: /somewhere\n")
    j = Jail(root)
    for p in (".git", ".GIT"):
        with pytest.raises(ToolError):
            j.write_file(p, "gitdir: /evil\n")
    assert (root / ".git").read_text() == "gitdir: /somewhere\n"


def test_case_insensitive_alias_is_the_same_file(repo):
    """On a case-insensitive filesystem (macOS default) .GIT IS .git: refused by name and by identity."""
    j = Jail(repo)
    if not (repo / ".GIT").exists():
        pytest.skip("case-sensitive filesystem")
    assert j._is_git((repo / ".GIT" / "config").resolve())
