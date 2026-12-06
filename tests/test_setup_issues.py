"""`factory setup`'s issue-title fetch without network: resume after a rate limit, back-off on a
short wait, token from the environment, and no partial cache that looks complete."""
from __future__ import annotations

import io
import json
import urllib.error
from email.message import Message
from urllib.parse import parse_qs, urlparse

import pytest

from task_factory import context, setup


def _items(page: int, n: int) -> list[dict]:
    base = (page - 1) * 100
    return [{"number": base + i + 1, "title": f"issue {base + i + 1}", "state": "open", "labels": [{"name": "bug"}],
             **({"pull_request": {"merged_at": "2024-01-01"}} if i % 2 else {})} for i in range(n)]


class FakeGitHub:
    """Pages 1..3 (100, 100, 40 items). `limit_at`: page number answered once with a 403 rate limit."""

    def __init__(self, limit_at: int | None = None, reset_in: float = 3600, sizes=(100, 100, 40)):
        self.sizes, self.limit_at, self.reset_in = sizes, limit_at, reset_in
        self.pages: list[int] = []
        self.auth: list[str | None] = []

    def __call__(self, req, timeout=60):
        q = parse_qs(urlparse(req.full_url).query)
        page = int(q["page"][0])
        assert q["state"] == ["all"] and q["direction"] == ["asc"]
        self.auth.append(req.get_header("Authorization"))
        if page == self.limit_at:
            self.limit_at = None
            h = Message()
            h["X-RateLimit-Remaining"] = "0"
            h["X-RateLimit-Reset"] = str(int(1000 + self.reset_in))
            raise urllib.error.HTTPError(req.full_url, 403, "rate limit exceeded", h, io.BytesIO(b"API rate limit exceeded"))
        self.pages.append(page)
        n = self.sizes[page - 1] if page <= len(self.sizes) else 0
        return io.BytesIO(json.dumps(_items(page, n)).encode())


def test_fetch_all_pages(tmp_path):
    gh = FakeGitHub()
    dest = tmp_path / "issues.jsonl"
    assert setup.fetch_issue_titles("o/r", dest, "tok", opener=gh, sleep=lambda s: None, now=lambda: 1000) == 240
    rows = [json.loads(line) for line in dest.read_text().splitlines()]
    assert rows[0] == {"labels": ["bug"], "merged": False, "n": 1, "pr": False, "s": "open", "t": "issue 1"}
    assert rows[1]["pr"] and rows[1]["merged"] and gh.pages == [1, 2, 3]
    assert gh.auth == ["Bearer tok"] * 3 and not (tmp_path / "issues.jsonl.partial").exists()


def test_rate_limit_fails_clearly_then_resumes(tmp_path):
    dest = tmp_path / "issues.jsonl"
    gh = FakeGitHub(limit_at=3, reset_in=3600)
    with pytest.raises(setup.SetupError) as ei:
        setup.fetch_issue_titles("o/r", dest, None, opener=gh, sleep=lambda s: None, now=lambda: 1000)
    msg = str(ei.value)
    assert "GITHUB_TOKEN" in msg and "GH_TOKEN" in msg and "resumes from page 3" in msg
    assert not dest.exists()  # nothing that looks like a complete cache
    assert sorted(p.name for p in (tmp_path / "issues.jsonl.partial").iterdir()) == ["page-0001.json", "page-0002.json"]
    gh2 = FakeGitHub()
    assert setup.fetch_issue_titles("o/r", dest, None, opener=gh2, sleep=lambda s: None, now=lambda: 1000) == 240
    assert gh2.pages == [3]  # pages 1-2 came from the partial folder
    assert len(dest.read_text().splitlines()) == 240


def test_short_rate_limit_wait_backs_off_and_continues(tmp_path):
    slept: list[float] = []
    gh = FakeGitHub(limit_at=2, reset_in=10)
    n = setup.fetch_issue_titles("o/r", tmp_path / "i.jsonl", None, opener=gh, sleep=slept.append, now=lambda: 1000)
    assert n == 240 and slept and 0 < slept[0] <= setup.RATE_WAIT_MAX and gh.pages == [1, 2, 3]


def test_exactly_full_last_page_ends_on_an_empty_page(tmp_path):
    gh = FakeGitHub(sizes=(100, 100))
    assert setup.fetch_issue_titles("o/r", tmp_path / "i.jsonl", None, opener=gh, sleep=lambda s: None) == 200
    assert gh.pages == [1, 2, 3]


class LinkedGitHub:
    """Like GitHub on a large repo: page 1 by number, later pages only through the Link cursor."""

    def __init__(self, sizes=(100, 100, 40)):
        self.sizes, self.urls = sizes, []

    def __call__(self, req, timeout=60):
        q = parse_qs(urlparse(req.full_url).query)
        page = int(q["page"][0])
        self.urls.append(req.full_url)
        if page > 1 and q.get("after") != [f"cur{page}"]:
            raise urllib.error.HTTPError(req.full_url, 422, "Unprocessable Entity", Message(), io.BytesIO(b"use cursors"))
        resp = io.BytesIO(json.dumps(_items(page, self.sizes[page - 1])).encode())
        resp.headers = Message()
        if page < len(self.sizes):
            resp.headers["Link"] = f'<https://api.github.com/x?page={page + 1}&after=cur{page + 1}>; rel="next"'
        return resp


def test_pages_follow_the_link_header_and_resume_from_it(tmp_path):
    dest = tmp_path / "issues.jsonl"
    gh = LinkedGitHub()
    assert setup.fetch_issue_titles("o/r", dest, None, opener=gh, sleep=lambda s: None) == 240
    assert len(gh.urls) == 3 and "after=cur3" in gh.urls[2]
    gh2 = LinkedGitHub(sizes=(100, 100))  # a full last page with no next link ends the fetch
    assert setup.fetch_issue_titles("o/r", tmp_path / "j.jsonl", None, opener=gh2, sleep=lambda s: None) == 200
    assert len(gh2.urls) == 2
    part = tmp_path / "k.jsonl.partial"  # resume: page 1 saved with its next link
    part.mkdir()
    (part / "page-0001.json").write_text(json.dumps(
        {"items": _items(1, 100), "next": "https://api.github.com/x?page=2&after=cur2"}))
    gh3 = LinkedGitHub()
    assert setup.fetch_issue_titles("o/r", tmp_path / "k.jsonl", None, opener=gh3, sleep=lambda s: None) == 240
    assert len(gh3.urls) == 2 and "after=cur2" in gh3.urls[0]


def test_github_token_from_the_environment(tmp_path, monkeypatch, factory):
    context.use(factory.pack, root=tmp_path)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    assert setup.github_token(tmp_path) is None
    monkeypatch.setenv("GH_TOKEN", "gh-tok")
    assert setup.github_token(tmp_path) == "gh-tok"
    monkeypatch.setenv("GITHUB_TOKEN", "first")
    assert setup.github_token(tmp_path) == "first"
