"""The file-editing agent: a small Messages API tool loop.

Tools: list_dir, glob, grep, read_file, write_file, edit_file. All paths are jailed inside the
worktree (no absolute paths outside it, no `..` escapes, no symlink escapes, no .git in any
letter case). There is no shell. The loop stops when the model ends its turn; hitting the turn
cap or the wall-clock timeout is an error.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import time
from pathlib import Path

from task_factory import llm
from task_factory.pipeline.prompting import fill

MAX_READ_LINES = 2000
MAX_MATCHES = 200
CUT_OFF = ("Not run: your reply hit the output limit before this tool call was complete. Use edit_file "
           "for smaller, targeted changes instead of rewriting large files with write_file.")


def system_prompt() -> str:
    """The agent's system prompt. Repo-agnostic:
    every repo name comes from the pack. The task prompt (gold.md, gold_repair.md, gold_fix.md)
    follows as the first user message."""
    return fill("api_agent_system")


TOOLS = [
    {"name": "list_dir", "description": "List the entries of a directory (directories end with /).",
     "input_schema": {"type": "object", "required": [], "properties": {
         "path": {"type": "string", "description": "Directory, relative to the repository root. Default '.'"}}}},
    {"name": "glob", "description": "Find files by glob pattern relative to the repository root, e.g. 'src/**/*.py'.",
     "input_schema": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]}},
    {"name": "grep", "description": "Search file contents with a Python regular expression. Returns 'path:line: text' lines.",
     "input_schema": {"type": "object", "properties": {
         "pattern": {"type": "string"},
         "path": {"type": "string", "description": "File or directory to search (default '.')"},
         "glob": {"type": "string", "description": "Only files matching this glob, e.g. '*.py'"}},
         "required": ["pattern"]}},
    {"name": "read_file",
     "description": ("Read a text file. Lines are prefixed with their 1-based number and a tab "
                     "(not part of the file)."),
     "input_schema": {"type": "object", "properties": {
         "path": {"type": "string"},
         "start_line": {"type": "integer", "description": "First line to show (default 1)"},
         "max_lines": {"type": "integer", "description": f"Lines to show (default and max {MAX_READ_LINES})"}},
         "required": ["path"]}},
    {"name": "write_file", "description": "Create or overwrite a file with the given content.",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                      "required": ["path", "content"]}},
    {"name": "edit_file",
     "description": "Replace an exact string in a file. old_string must match exactly once unless replace_all is true.",
     "input_schema": {"type": "object", "properties": {
         "path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"},
         "replace_all": {"type": "boolean"}},
         "required": ["path", "old_string", "new_string"]}},
]


TOOL_NAMES = ",".join(t["name"] for t in TOOLS)  # part of the agent cache key


class ToolError(Exception):
    """A tool call the model can recover from (reported back as an error tool_result)."""


class Jail:
    """File operations confined to one directory tree."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.git = self.root / ".git"

    def _is_git(self, target: Path) -> bool:
        """target is .git or inside it: any letter case (case-insensitive filesystems), or any
        path that is the same file as root/.git (a dir, or a worktree's .git file)."""
        rel = target.relative_to(self.root)
        if any(part.lower() == ".git" for part in rel.parts):
            return True
        if not os.path.lexists(self.git):
            return False
        p = target
        while p != self.root:
            try:
                if p.exists() and os.path.samefile(p, self.git):
                    return True
            except OSError:
                return True  # cannot tell: refuse
            p = p.parent
        return False

    def resolve(self, rel: str | None) -> Path:
        """The real path of `rel` if it stays inside the root and outside .git, else ToolError."""
        rel = (rel or ".").strip() or "."
        p = Path(rel)
        target = (p if p.is_absolute() else self.root / p).resolve()
        if target != self.root and self.root not in target.parents:
            raise ToolError(f"path outside the repository: {rel}")
        if self._is_git(target):
            raise ToolError("the .git directory is off limits")
        return target

    def rel(self, p: Path) -> str:
        return p.relative_to(self.root).as_posix() or "."

    def _visible(self, p: Path) -> bool:
        try:
            self.resolve(str(p))
        except ToolError:
            return False
        return True

    # ---------------------------------------------------------- tools
    def list_dir(self, path: str = ".") -> str:
        d = self.resolve(path)
        if not d.is_dir():
            raise ToolError(f"not a directory: {path}")
        names = sorted(f"{c.name}/" if c.is_dir() else c.name for c in d.iterdir()
                       if c.name != ".git" and self._visible(c))
        return "\n".join(names) or "(empty)"

    def glob(self, pattern: str) -> str:
        if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
            raise ToolError("glob patterns must be relative and stay inside the repository")
        hits = sorted(self.rel(p.resolve()) for p in self.root.glob(pattern) if p.is_file() and self._visible(p))
        return "\n".join(hits[:MAX_MATCHES]) or "(no match)"

    def grep(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        try:
            rx = re.compile(pattern)
        except re.error as e:
            raise ToolError(f"bad regex: {e}") from None
        base = self.resolve(path)
        files = [base] if base.is_file() else sorted(base.rglob(glob or "*"))
        out: list[str] = []
        for f in files:
            if not f.is_file() or not self._visible(f):
                continue
            try:
                text = f.read_text()
            except (UnicodeDecodeError, OSError):
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    out.append(f"{self.rel(f.resolve())}:{i}: {line[:300]}")
                    if len(out) >= MAX_MATCHES:
                        return "\n".join(out) + f"\n(stopped at {MAX_MATCHES} matches)"
        return "\n".join(out) or "(no match)"

    def read_file(self, path: str, start_line: int = 1, max_lines: int = MAX_READ_LINES) -> str:
        f = self.resolve(path)
        if not f.is_file():
            raise ToolError(f"no such file: {path}")
        try:
            lines = f.read_text().splitlines()
        except UnicodeDecodeError:
            raise ToolError(f"not a text file: {path}") from None
        start = max(1, int(start_line))
        count = max(1, min(int(max_lines), MAX_READ_LINES))
        shown = lines[start - 1:start - 1 + count]
        body = "\n".join(f"{n:6d}\t{line}" for n, line in enumerate(shown, start))
        more = len(lines) - (start - 1 + len(shown))
        return body + (f"\n... ({more} more lines; use start_line)" if more > 0 else "")

    def write_file(self, path: str, content: str) -> str:
        f = self.resolve(path)
        if f.is_dir():
            raise ToolError(f"is a directory: {path}")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content)
        return f"wrote {self.rel(f)} ({len(content.splitlines())} lines)"

    def edit_file(self, path: str, old_string: str, new_string: str, replace_all: bool = False) -> str:
        f = self.resolve(path)
        if not f.is_file():
            raise ToolError(f"no such file: {path}")
        try:
            text = f.read_text()
        except UnicodeDecodeError:
            raise ToolError(f"not a text file: {path}") from None
        n = text.count(old_string) if old_string else 0
        if n == 0:
            raise ToolError("old_string not found (it must match the file exactly, without line-number prefixes)")
        if n > 1 and not replace_all:
            raise ToolError(f"old_string matches {n} times: add context or set replace_all")
        f.write_text(text.replace(old_string, new_string) if replace_all else text.replace(old_string, new_string, 1))
        return f"edited {self.rel(f)} ({n if replace_all else 1} replacement(s))"

    def call(self, name: str, args: dict) -> str:
        """Dispatch one tool call. Unknown tools, bad arguments and file-system errors raise
        ToolError: the model gets them back as an error result, the attempt goes on."""
        fn = {"list_dir": self.list_dir, "glob": self.glob, "grep": self.grep, "read_file": self.read_file,
              "write_file": self.write_file, "edit_file": self.edit_file}.get(name)
        if fn is None:
            raise ToolError(f"unknown tool {name}")
        try:
            return fn(**args)
        except (TypeError, ValueError) as e:  # wrong/missing args, non-int numbers, NUL in a path, bad text
            raise ToolError(f"bad arguments for {name}: {type(e).__name__}: {e}") from None
        except OSError as e:  # NotADirectoryError, IsADirectoryError, FileExistsError, PermissionError, ...
            raise ToolError(f"{name} failed: {type(e).__name__}: {e.strerror or e}") from None


def _add_usage(total: dict, usage: dict) -> None:
    for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        total[k] = total.get(k, 0) + int(usage.get(k) or 0)


def run(prompt: str, worktree: Path, *, model: str, system: str | None, effort: str,
        max_turns: int, timeout: float) -> dict:
    """Run the tool loop until the model ends its turn. Returns {result, usage, total_cost_usd,
    num_turns}. `timeout` is a wall-clock limit for the
    whole loop, enforced inside each streamed turn too (llm.ApiTimeout)."""
    jail = Jail(worktree)
    client = llm.api_client(timeout=min(timeout, 900))
    system_text = system_prompt() + ("\n\n" + system if system else "")
    messages: list[dict] = [{"role": "user", "content": prompt}]
    usage: dict = {}
    deadline = time.time() + timeout
    try:
        return _loop(client, jail, model, system_text, messages, usage, effort, max_turns, timeout, deadline)
    except Exception as e:  # billed turns of a failed loop: llm.agent logs their cost
        if usage and getattr(e, "usage", None) is None:
            with contextlib.suppress(AttributeError):
                e.usage, e.turns = dict(usage), sum(1 for m in messages if m["role"] == "assistant")
        raise


def _loop(client, jail: Jail, model: str, system_text: str, messages: list[dict], usage: dict, effort: str,
          max_turns: int, timeout: float, deadline: float) -> dict:
    for turn in range(1, max_turns + 1):
        if time.time() > deadline:
            raise llm.ApiTimeout(f"agent exceeded {timeout}s")
        llm.check_budget(f"agent turn {turn}", pending=llm.estimate_cost(model, usage))
        try:
            msg = llm.stream_message(client, deadline=deadline, model=model, max_tokens=llm.max_output(model),
                                     system=system_text, messages=messages, tools=TOOLS,
                                     output_config={"effort": effort}, cache_control={"type": "ephemeral"})
        except llm.ApiTimeout:
            raise llm.ApiTimeout(f"agent exceeded {timeout}s (turn {turn})") from None
        _add_usage(usage, msg.usage.model_dump())
        messages.append({"role": "assistant", "content": msg.content})
        if msg.stop_reason == "refusal":
            raise llm.Refused(getattr(msg, "stop_details", None))
        if msg.stop_reason == "max_tokens":
            # Every tool_use needs a tool_result in the next message: the cut-off calls are answered
            # as errors (their input may be incomplete, so they never run).
            cut = [b for b in msg.content if b.type == "tool_use"]
            content: list[dict] = [{"type": "tool_result", "tool_use_id": b.id, "content": CUT_OFF, "is_error": True}
                                   for b in cut]
            content.append({"type": "text", "text": "Your reply was cut off at the output limit"
                            + (" and its tool call(s) were not run" if cut else "")
                            + ". Continue from where you were; prefer small edit_file changes."})
            messages.append({"role": "user", "content": content})
            continue
        calls = [b for b in msg.content if b.type == "tool_use"]
        if not calls:
            text = "".join(b.text for b in msg.content if b.type == "text")
            return {"result": text, "usage": usage, "num_turns": turn,
                    "total_cost_usd": llm.estimate_cost(model, usage)}
        results = []
        for b in calls:
            try:
                out, err = jail.call(b.name, b.input if isinstance(b.input, dict) else {}), False
            except ToolError as e:
                out, err = f"Error: {e}", True
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": out, "is_error": err})
        messages.append({"role": "user", "content": results})
    raise RuntimeError(f"agent hit the turn cap ({max_turns} turns): " + json.dumps(usage))
