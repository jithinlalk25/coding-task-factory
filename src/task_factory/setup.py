"""`factory setup` (prepare local state) and `factory doctor` (is everything ready?)."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from task_factory import config, context, harbor, llm, workspace as ws
from task_factory.config import TEMPLATES_DIR
from task_factory.gates import novelty


def _say(msg: str) -> None:
    print(msg, flush=True)


PER_PAGE = 100
RATE_WAIT_MAX = 90  # secs: a longer rate-limit wait fails with the remedy instead of hanging setup
TRIES = 5


class SetupError(RuntimeError):
    """`factory setup` cannot finish; the message names the remedy."""


def github_token(root: Path | None = None) -> str | None:
    """GITHUB_TOKEN or GH_TOKEN (.env, else the environment): 5,000 API requests/hour instead of 60."""
    return config.env_value("GITHUB_TOKEN", root) or config.env_value("GH_TOKEN", root)


def _rate_wait(e: urllib.error.HTTPError, now: float) -> float | None:
    """Seconds to wait if `e` is a GitHub rate-limit answer (primary or secondary), else None."""
    h = e.headers
    body = ""
    with contextlib.suppress(Exception):  # the body is only a hint
        body = e.read().decode(errors="ignore")
    limited = e.code == 429 or (e.code == 403 and (h.get("X-RateLimit-Remaining") == "0"
                                                   or "rate limit" in body.lower()))
    if not limited:
        return None
    if h.get("Retry-After", "").isdigit():
        return float(h["Retry-After"])
    if h.get("X-RateLimit-Reset", "").isdigit():
        return max(0.0, float(h["X-RateLimit-Reset"]) - now) + 1
    return 60.0


def _next_link(resp) -> str | None | bool:
    """The rel="next" URL of a response's Link header; None when the header has no next page;
    False when the response carries no headers at all (then the caller counts pages itself)."""
    h = getattr(resp, "headers", None)
    if h is None:
        return False
    m = re.search(r'<([^>]+)>;\s*rel="next"', h.get("Link") or "")
    return m.group(1) if m else None


def _get_page(url: str, headers: dict, *, opener, sleep, now, done: int, slug: str, part: Path) -> tuple[list, str | None | bool]:
    """One page of the issues API -> (items, next link), with back-off on rate limits and transient errors."""
    for attempt in range(TRIES):
        try:
            with opener(urllib.request.Request(url, headers=headers), timeout=60) as resp:
                return json.loads(resp.read().decode()), _next_link(resp)
        except urllib.error.HTTPError as e:
            wait = _rate_wait(e, now())
            if wait is None and e.code < 500:
                raise SetupError(f"GitHub API answered {e.code} for {url}: {e.reason}") from e
            wait = 2.0 ** attempt if wait is None else wait
            if wait > RATE_WAIT_MAX or attempt == TRIES - 1:
                reset = time.strftime("%H:%M", time.localtime(now() + wait))
                raise SetupError(
                    f"GitHub API rate limit reached after {done} page(s) of {slug} issue titles "
                    f"(saved in {part}; `factory setup` resumes from page {done + 1}). Set GITHUB_TOKEN or "
                    f"GH_TOKEN (5,000 requests/hour instead of 60), or re-run `factory setup` after {reset}"
                ) from e
            sleep(wait)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt == TRIES - 1:
                raise SetupError(f"cannot reach the GitHub API ({e}); re-run `factory setup` "
                                 f"(it resumes from page {done + 1})") from e
            sleep(2.0 ** attempt)
    raise SetupError(f"GitHub API: no answer for {url}")  # pragma: no cover  (loop always returns/raises)


def fetch_issue_titles(slug: str, dest: Path, token: str | None = None, *, opener=None, sleep=time.sleep,
                       now=time.time) -> int:
    """All issue + PR titles of a GitHub repo (public REST API, oldest first, 100 per page) as JSON
    lines {n, t, s, pr, merged, labels}. Unauthenticated works (~40 requests for 4k issues) but
    shares 60 requests/hour per IP: pass a token when one is set. Pages are followed through the
    response's Link header (GitHub refuses plain page numbers on large lists).

    Resumable: each page is saved under `<dest>.partial/` as it arrives, and a re-run continues
    after the last saved page. `dest` is written (atomically) only once every page is in, so a
    partial cache never looks complete."""
    opener = opener or urllib.request.urlopen
    part = dest.with_name(dest.name + ".partial")
    part.mkdir(parents=True, exist_ok=True)
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "task-factory-setup"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    def numbered(n: int) -> str:
        return (f"https://api.github.com/repos/{slug}/issues?state=all&sort=created&direction=asc"
                f"&per_page={PER_PAGE}&page={n}")

    def following(items: list, link: str | None | bool, n: int) -> str | None:
        """The URL after page n: its Link header, else (no headers seen) the next page number."""
        if link is False:
            return numbered(n + 1) if len(items) >= PER_PAGE else None
        return link or None

    pages: list[list] = []
    url: str | None = numbered(1)
    while (part / f"page-{len(pages) + 1:04d}.json").exists():  # resume: contiguous saved pages
        saved = json.loads((part / f"page-{len(pages) + 1:04d}.json").read_text())
        pages.append(saved["items"])
        url = following(saved["items"], saved["next"], len(pages))
    while url:
        n = len(pages) + 1
        items, link = _get_page(url, headers, opener=opener, sleep=sleep, now=now, done=n - 1, slug=slug, part=part)
        tmp = part / f"page-{n:04d}.json.tmp"
        tmp.write_text(json.dumps({"items": items, "next": link}))
        os.replace(tmp, part / f"page-{n:04d}.json")
        pages.append(items)
        url = following(items, link, n)
    rows: dict[int, dict] = {}
    for it in (x for page in pages for x in page):  # dedupe: an item can shift pages between runs
        pr = it.get("pull_request")
        rows[it["number"]] = {"labels": [lb["name"] for lb in it.get("labels", [])],
                              "merged": bool(pr and pr.get("merged_at")), "n": it["number"],
                              "pr": pr is not None, "s": it["state"], "t": it["title"]}
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text("".join(json.dumps(rows[k], sort_keys=True) + "\n" for k in sorted(rows)))
    os.replace(tmp, dest)
    shutil.rmtree(part, ignore_errors=True)
    return len(rows)


def setup(rebuild: bool = False, refresh_issues: bool = False) -> dict:
    """Clone the repo at the base commit, build the env image, run the base suite, prepare the
    novelty caches (upstream main clone + issue titles). Idempotent."""
    f = context.get()
    out: dict = {"pack": f.pack.name}
    _say(f"harbor {harbor.check_version()} OK")
    _say(f"repo: {f.pack.url} @ {f.pack.base_commit[:12]} -> {f.paths.repo}")
    ws.ensure_checkout()
    logs = f.paths.factory / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    if rebuild or not ws.image_exists(f.pack.image):
        _say(f"building {f.pack.image} (log: {logs / 'env-image.log'})")
        ws.build_image(f.pack.image, f.pack.environment_dir, log=logs / "env-image.log")
    _say(f"image {f.pack.image} OK")
    if rebuild or not ws.image_exists(f.pack.solver_image):
        _say(f"building {f.pack.solver_image} (Opus spec-only solve; log: {logs / 'solver-image.log'})")
        try:
            ws.build_image(f.pack.solver_image, TEMPLATES_DIR / "solver", {"BASE_IMAGE": f.pack.image},
                           log=logs / "solver-image.log")
        except RuntimeError as e:  # only needed on hard tasks; the pipeline builds it lazily too
            _say(f"warning: {e}")
    t0 = time.time()
    res = ws.base_health()
    out["base_passed"] = sum(v == "PASSED" for v in res.values())
    _say(f"base suite: {out['base_passed']} passed ({time.time() - t0:.0f} s)")
    main = f.paths.repo_main
    if not (main / ".git").exists():
        _say(f"cloning upstream main for the novelty gate -> {main}")
        p = subprocess.run(["git", "clone", "-q", "--depth", "1", f.pack.main_url, str(main)],
                           capture_output=True, text=True, timeout=900)
        if p.returncode:
            raise RuntimeError(f"git clone {f.pack.main_url} failed: {p.stderr.strip()}")
    out["main_commit"] = ws.git("rev-parse", "--short", "HEAD", cwd=main).strip()
    issues = novelty.issues_path()
    if refresh_issues or not issues.exists():
        # the pack ships a snapshot of the titles, so setup does not depend on the GitHub API
        src = f.pack.dir / "novelty" / f.pack.issues_cache
        if src.exists() and not refresh_issues:
            issues.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, issues)
            _say(f"issue/PR titles: copied the snapshot {src}")
        else:
            _say(f"fetching issue/PR titles of {f.pack.slug} for the novelty gate")
            fetch_issue_titles(f.pack.slug, issues, github_token(f.paths.root))
    out["issue_titles"] = sum(1 for _ in issues.open())
    _say(f"novelty caches: main @ {out['main_commit']}, {out['issue_titles']} issue/PR titles")
    return out


def doctor() -> dict:
    """Readiness checks. ok = no check failed (warn-only checks don't block)."""
    f = context.get()
    root = f.paths.root
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str, warn_only: bool = False) -> None:
        checks.append({"name": name, "status": "pass" if ok else ("warn" if warn_only else "fail"), "detail": detail})

    d = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True) \
        if shutil.which("docker") else None
    add("docker", bool(d and d.returncode == 0), f"server {d.stdout.strip()}" if d and d.returncode == 0
        else "Docker not running or not installed")
    try:
        add("harbor", True, f"harbor {harbor.check_version()} ({harbor.harbor_bin()})")
    except (harbor.HarborError, OSError) as e:
        add("harbor", False, str(e))
    backend = config.resolve_backend(root)
    keys = {"ANTHROPIC_API_KEY": "set" if backend == "api" else "not set"}
    try:  # free call to the models endpoint: is the key accepted and the generation model available?
        add("keys", True, llm.preflight())
    except ws.RunAbort as e:
        add("keys", False, str(e))
    repo_ok = (f.paths.repo / ".git").exists() and \
        ws.git("rev-parse", "HEAD", cwd=f.paths.repo, check=False).strip() == f.pack.base_commit
    add("repo", repo_ok, f"{f.paths.repo} @ {f.pack.base_commit[:12]}" if repo_ok else "run `factory setup`")
    img = d is not None and d.returncode == 0 and ws.image_exists(f.pack.image)
    add("env_image", img, f.pack.image if img else f"{f.pack.image} missing: run `factory setup`")
    if img:  # test runs bind-mount worktrees: the daemon must see this folder at the same path
        seen = ws.daemon_sees(ws.scratch_dir(), f.pack.image)
        add("mounts", seen, f"Docker can mount {root}" if seen else
            f"Docker cannot mount {root}: in a container, mount the repo at the same path (-v \"$PWD:$PWD\" -w \"$PWD\")")
    solver_img = d is not None and d.returncode == 0 and ws.image_exists(f.pack.solver_image)
    add("solver_image", solver_img, f.pack.solver_image + (" built" if solver_img else
        " not built yet: the first Opus spec-only solve builds it"), warn_only=True)
    add("novelty_main", (f.paths.repo_main / ".git").exists(), str(f.paths.repo_main), warn_only=False)
    add("novelty_issues", novelty.issues_path().exists(), str(novelty.issues_path()), warn_only=False)
    return {"ok": all(c["status"] != "fail" for c in checks), "backend": backend, "pack": f.pack.name,
            "checks": checks, "models": {"generation": config.OPUS, "solver": config.HAIKU}, "keys": keys}
