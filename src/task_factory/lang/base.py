"""The language interface: everything that depends on the target repo's language and test runner.

Only `python_pytest` is built. Another language would implement this class (test command, log
parser, test-file editing, mutation operators, probe runner) and ship its own grader parser.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path


class Language(ABC):
    """One language + test-runner combination."""

    name: str
    #: Files from templates/tests/ copied into every task package's tests/ folder.
    grader_files: tuple[str, ...]

    # ------------------------------------------------------------ tests and results
    @abstractmethod
    def test_path(self, test_dir: str, slug: str) -> str:
        """Repo-relative path of the hidden feature test file for a candidate."""

    def guard_path(self, test_path: str) -> str:
        """Where the existing-behaviour guard tests of `test_path` live."""
        stem, dot, ext = test_path.rpartition(".")
        return f"{stem}_guards{dot}{ext}"

    @abstractmethod
    def test_command(self, files: list[str]) -> str:
        """Shell command (run in /app inside the env image) that runs `files` and prints results."""

    @abstractmethod
    def parse_output(self, stdout: str, stderr: str) -> dict[str, str]:
        """{test id: PASSED|FAILED|SKIPPED|ERROR} from the runner's output (same ids as the grader)."""

    @abstractmethod
    def probe_command(self, script: str) -> list[str]:
        """argv that runs a probe script (path inside the container)."""

    @abstractmethod
    def constraints(self, repo: Path) -> str:
        """Test-runner configuration of the repo that LLM-written tests must respect."""

    @abstractmethod
    def run_script(self, test_dir: str) -> str:
        """Contents of the task's tests/run_script.sh."""

    # ------------------------------------------------------------ test-file editing
    @abstractmethod
    def split_guards(self, code: str, lib: str) -> tuple[str, str]:
        """(feature tests, guard tests): guards move to their own file."""

    @abstractmethod
    def merge_guards(self, feature: str, guard: str) -> str:
        """Inverse of split_guards: one LLM-facing test file."""

    @abstractmethod
    def drop_tests(self, code: str, names: set[str]) -> str:
        """Remove top-level tests by name."""

    @abstractmethod
    def test_names(self, code: str) -> set[str]:
        """Names of the top-level tests in a file."""

    @abstractmethod
    def add_tests(self, code: str, new_tests: list[str], imports: list[str], header: str) -> str:
        """Append tests under a header comment, adding missing imports after the last import."""

    # ------------------------------------------------------------ mutation
    @abstractmethod
    def is_cosmetic(self, before: str | None, after: str | None) -> bool:
        """True if two versions of a source file differ only in docs / type hints."""

    @abstractmethod
    def mutant_candidates(self, files: dict[str, str], added: dict[str, set[int]]) -> list[dict]:
        """Single-line mutants on the gold's added lines. `files`: path -> source with the gold."""

    @abstractmethod
    def apply_mutant(self, source: str, mutant: dict) -> str | None:
        """The source with `mutant` applied, or None if the result does not parse."""
