"""Run folders -> the export layout (docs/ARCHITECTURE.md, Contract 3).

    export_runs([runs/a, runs/b], out) -> index dict

Reads finished run folders (Contract 2 layout: pipeline_run.json, certification.json,
difficulty_history.jsonl, calls.jsonl, cand/, tasks|repaired/, harden/, jobs/)
and writes:

    index.json                      catalogue + the candidate funnel
    generated_tasks/<iid>/          Harbor packages (latest version, hardened grader)
    evidence/<iid>/evidence.json    every check for one task; raw reports beside it
    evidence/<iid>/harbor_runs/     every Harbor trial of the task (any version), trimmed
    evidence/_dataset/              dataset-level evidence files passed in by the caller
    trajectory/<iid>/<model>/rollout_N/   rollout layout; ONLY rollouts whose Harbor task_checksum
                                    equals the shipped package's checksum
    pipeline_run.json               one telemetry row per task + our extras under "factory"
    run_logs/<run>/                 each source run's events.jsonl, run.json (no pid) and its own
                                    pipeline_run.json saved as run_telemetry.json, so the UI can replay the run
    variation.json                  cells x tasks, building blocks, files touched
    README.md

Rules: every certified-valid task ships (the plan-time dedupe gate keeps duplicates out); latest
version of each task (repaired > tasks). No LLM, no Docker. Missing values are null.
"""
from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import os
import re
import shutil
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from task_factory import grader

VERSION_RANK = {"tasks": 0, "repaired": 1}
VERSIONS = tuple(sorted(VERSION_RANK, key=VERSION_RANK.get, reverse=True))  # repaired first
JUNK_DIRS = {"__pycache__", ".git", "node_modules", ".pytest_cache"}
JUNK_FILES = {".DS_Store"}
# evidence/_dataset/ files each export writes itself (never carried over from the previous export)
TEXT_SUFFIXES = {".json", ".jsonl", ".md", ".txt", ".py", ".diff", ".log", ".sh", ".toml", ".tsv", ".cfg", ".lock"}
# The files a spec+tests+gold comparison looks at (everything that defines the task for a solver
# and the grader's expectations; the grader code itself is excluded on purpose).
SPEC_FILES = ("instruction.md",)
TEST_FILES = ("tests/test_patch.diff", "tests/fail_to_pass.json", "tests/pass_to_pass.json")
GOLD_FILES = ("solution/patch.diff",)
# Harbor trial files copied into evidence/<iid>/harbor_runs (raw agent logs gzipped).
TRIAL_FILES = ("result.json", "verifier/reward.json", "verifier/grading_details.json",
               "verifier/agent.diff", "verifier/test-stdout.txt")
TRIAL_GZ = ("agent/trajectory.json",)
MODEL_AGENTS = {"terminus-2", "claude-code"}
# dataset/run_logs/<run>/: not "runs/", which .gitignore keeps out of git at any depth
RUN_LOGS = "run_logs"
# source name -> shipped name. The run's own pipeline_run.json is renamed: a submission checker that looks for
# pipeline_run.json anywhere must find only the dataset's own (top level)
RUN_LOG_FILES = {"events.jsonl": "events.jsonl", "pipeline_run.json": "run_telemetry.json"}
# The per-task telemetry row of pipeline_run.json; report.py writes the same fields.
TELEMETRY_FIELDS = ("instance_id", "model", "wall_seconds", "model_calls", "attempts",
              "n_input_tokens", "n_output_tokens", "n_cache_tokens")
GATE_ALIASES = {"trace": "traceability", "error": "error"}


# ---------------------------------------------------------------- small helpers
def _load(p: Path):
    try:
        return json.loads(p.read_text()) if p.is_file() else None
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def _jsonl(p: Path) -> list[dict]:
    if not p.is_file():
        return []
    out = []
    for line in p.read_text().splitlines():
        if line.strip():
            with contextlib.suppress(json.JSONDecodeError):
                out.append(json.loads(line))
    return out


def _dump(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def _iso(ts: float | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(p: Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def _run_order(name: str) -> tuple:
    return (name.split("-", 1)[0], name)


def task_checksum(task_dir: Path) -> str:
    """Harbor's Task.checksum (dirhash 0.5, sha256, name+data, empty dirs skipped).

    Re-implemented so the exporter needs no Harbor import; verified equal to the
    `task_checksum` Harbor 0.25.0 writes into a trial's result.json. Assumes no .harborignore.
    """
    def walk(d: Path) -> str | None:
        descs = []
        for child in d.iterdir():
            if child.is_dir():
                h = walk(child)
                if h is not None:
                    descs.append("\0".join(sorted([f"dirhash:{h}", f"name:{child.name}"])))
            elif child.is_file():
                descs.append("\0".join(sorted([f"data:{_sha(child)}", f"name:{child.name}"])))
        if not descs:
            return None
        return hashlib.sha256("\0\0".join(sorted(descs)).encode()).hexdigest()

    return walk(task_dir) or ""


# A submission secret scan also flags plain evidence text such as a probe row "Token: <long word>".
# Same patterns as that scan; a real key shape is never hidden.
_KEY_SHAPE = re.compile(r"(sk-ant-[A-Za-z0-9_\-]{8,}|sk-[A-Za-z0-9]{20,}|xai-[A-Za-z0-9]{20,}|"
                        r"sk-or-[A-Za-z0-9_\-]{8,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
                        r"AIza[0-9A-Za-z_\-]{35}|xox[abprs]-[A-Za-z0-9\-]{10,}|Bearer\s+[A-Za-z0-9._\-]{20,})")
_ENVKEY = re.compile(r"(?i)\b([A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|ACCESS_KEY))\b\s*[:=]\s*['\"]?([^\s'\"]{16,})")
_ENVKEY_NAME = re.compile(r"(?i)(API_KEY|SECRET|TOKEN|ACCESS_KEY|PASSWORD)")
_PLACEHOLDER = re.compile(r"(?i)^(x{3,}|\.{3}|<[^>]+>|your[_-]?key|changeme|placeholder|\$\{?[A-Z_]+\}?|example|none|null|redacted|\*+)")


def _env_secrets() -> list[str]:
    """Values of this process's secret-named environment variables (never logged or returned)."""
    return [v for k, v in os.environ.items() if len(v) >= 16 and _ENVKEY_NAME.search(k)]


def secret_lookalike(name: str, txt: str) -> dict | None:
    """Evidence text a secret scan would report although it holds no key (the default `gzip_if`):
    such a file ships gzipped, with the reason logged in index.json. Fails closed: a file stays
    plain text (so every scanner still sees it) when it holds a known key shape, the value of a
    secret-named environment variable, or an ENV_STYLE assignment (`SOME_TOKEN=...`). Only prose
    such as a probe row `Token: <long word>` is hidden. No part of a matched value is recorded."""
    if _KEY_SHAPE.search(txt) or any(v in txt for v in _env_secrets()):
        return None
    hits = [m for m in _ENVKEY.finditer(txt) if not _PLACEHOLDER.match(m.group(2))]
    if not hits or any(m.group(1).isupper() for m in hits):
        return None
    return {"variable": hits[0].group(1), "matches": len(hits)}


class _Sanitizer:
    """Strips absolute local paths (workspace root -> relative, home -> ~) from shipped text."""

    def __init__(self, roots: list[Path], gzip_if: Callable[[str, str], Any] | None = None):
        self.gzip_if = gzip_if  # callable(name, text) -> hit description | None: store that file gzipped and log why
        self.gzipped: list[dict] = []
        pairs = {}
        for root in roots:
            pairs[str(root.resolve().parent) + "/"] = ""  # /x/ws/my-factory/runs -> my-factory/runs
        home = str(Path.home())
        pairs[home + "/"] = "~/"
        pairs[home] = "~"
        self.pairs = sorted(pairs.items(), key=lambda kv: -len(kv[0]))

    def text(self, s: str) -> str:
        for a, b in self.pairs:
            s = s.replace(a, b)
        return s

    def obj(self, data):
        """A JSON-able object with every string sanitized."""
        return json.loads(self.text(json.dumps(data, ensure_ascii=False)))

    def copy(self, src: Path, dst: Path, gz: bool = False) -> Path:
        dst.parent.mkdir(parents=True, exist_ok=True)
        data = src.read_bytes()
        if src.suffix in TEXT_SUFFIXES or gz:
            try:
                txt = self.text(data.decode("utf-8"))
                data = txt.encode("utf-8")
                hit = None if (gz or self.gzip_if is None) else self.gzip_if(dst.name, txt)
                if hit:
                    gz = True
                    self.gzipped.append({"file": dst.name, "path": str(dst), "match": hit})
            except UnicodeDecodeError:
                pass
        if gz:
            dst = dst.with_name(dst.name + ".gz")
            with open(dst, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as z:
                z.write(data)
        else:
            dst.write_bytes(data)
        return dst


def _ship_run_log(run: Path, dst: Path, san: _Sanitizer) -> bool:
    """Copy one run's event log, telemetry and status file (paths sanitized) so the UI can replay the run.
    The process id is dropped: on another machine it could name a live process and make the run look running.
    Written as plain text (never gzipped), so the UI can read them; the export's secret scan still covers them."""
    if not (run / "events.jsonl").is_file():
        return False
    dst.mkdir(parents=True, exist_ok=True)
    for name, shipped in RUN_LOG_FILES.items():
        if (run / name).is_file():
            (dst / shipped).write_text(san.text((run / name).read_text(encoding="utf-8")), encoding="utf-8")
    status = _load(run / "run.json")
    if isinstance(status, dict):
        status.pop("pid", None)
        _dump(dst / "run.json", san.obj(status))
    return True


def _copy_package(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)

    def ignore(_d, names):
        return [n for n in names if n in JUNK_DIRS or n in JUNK_FILES or n.endswith((".pyc", ".bak", ".orig"))]

    shutil.copytree(src, dst, ignore=ignore)


def _toml_metadata(task_dir: Path) -> dict:
    import tomllib
    try:
        return tomllib.loads((task_dir / "task.toml").read_text()).get("metadata", {})
    except Exception:
        return {}


def _same(a: Path, b: Path, files: tuple[str, ...]) -> bool | None:
    if not (a.is_dir() and b.is_dir()):
        return None
    return all(_sha(a / f) == _sha(b / f) for f in files)


def _diff_stats(diff: Path) -> dict:
    files, hunks, added, removed = [], 0, 0, 0
    if diff.is_file():
        for ln in diff.read_text(errors="replace").splitlines():
            if ln.startswith("+++ b/"):
                files.append(ln[6:].strip())
            elif ln.startswith("@@"):
                hunks += 1
            elif ln.startswith("+") and not ln.startswith("+++"):
                added += 1
            elif ln.startswith("-") and not ln.startswith("---"):
                removed += 1
    return {"files": len(files), "hunks": hunks, "added": added, "removed": removed,
            "file_names": [Path(f).name for f in files], "paths": files}


def _list_len(p: Path) -> int | None:
    d = _load(p)
    return len(d) if isinstance(d, list) else None


# ---------------------------------------------------------------- hardened grader
def _install_grader(task_dir: Path, templates: Path | None) -> dict:
    """Move a packaged task onto the hardened grader in place (task_factory.grader.upgrade).

    `templates`: a folder with tests/grade.py + tests/test.sh to use instead of the repo's templates.
    """
    grader.upgrade(task_dir, task_dir, templates=templates)
    info = {"source": "task_factory.grader.upgrade", "grade_py_sha256": _sha(task_dir / "tests" / "grade.py")}
    if templates is not None:
        info["templates"] = Path(templates).name
    return info


def _cert_toml_block(cert: dict) -> str:
    checks = cert.get("checks") or {}
    lines = ["", "[metadata.certification]",
             f"certified_valid = {str(bool(cert.get('certified_valid'))).lower()}",
             f"certified_hard = {str(bool(cert.get('certified_hard'))).lower()}",
             f'version = "{cert.get("version") or "tasks"}"']
    for k, v in checks.items():
        lines.append(f'{k} = "{(v or {}).get("status", "missing")}"')
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- run loading
def _split_pipeline_run(pr: dict, run: Path) -> tuple[dict, dict[str, dict]]:
    """(run metadata with the candidate records under "tasks", telemetry rows by instance id).
    A run writes `{pipeline, tasks: [telemetry rows], factory: {..., tasks: [records]}}`; a run that
    stopped before writing it has none (its candidates then come from the event log)."""
    if not pr:
        return {}, {}
    if not isinstance(pr.get("factory"), dict):
        raise ValueError(f"{run}: pipeline_run.json has no `factory` block (not a run of this pipeline)")
    rows = {r["instance_id"]: r for r in pr.get("tasks") or [] if isinstance(r, dict) and r.get("instance_id")}
    return pr["factory"], rows


def _history(run: Path) -> list[dict]:
    """Solver checks of the run (difficulty_history.jsonl); each row has `section` = version:model:agent."""
    return [{**r, "_version": r["section"].split(":")[0]} for r in _jsonl(run / "difficulty_history.jsonl")
            if r.get("section")]


def _cand_records(run: Path, meta: dict) -> list[dict]:
    """One entry per candidate of the run, from the pipeline_run records (else the event log)."""
    cands = []
    for i, t in enumerate(meta.get("tasks") or []):
        if not isinstance(t, dict):
            continue
        cands.append({"index": i + 1, "slug": t.get("slug"), "task": t.get("task"), "status": t.get("status"),
                      "reason": t.get("reason"), "cell": t.get("cell"), "raw": t, "cand": t.get("cand")})
    if not cands:  # new pipeline: fall back to the event log
        for e in _jsonl(run / "events.jsonl"):
            if e.get("type") == "cand_finished":
                cands.append({"index": len(cands) + 1, "slug": e.get("slug"), "task": e.get("task"),
                              "status": e.get("status"), "reason": e.get("reason"), "cell": None, "raw": e,
                              "cand": e.get("cand")})
    return cands


def _slug_of(task: str, slugs: list[str]) -> str | None:
    hits = [s for s in slugs if s and task.endswith(s)]
    return max(hits, key=len) if hits else None


def _gate_of(reason: str | None) -> str | None:
    if not reason:
        return None
    g = str(reason).split(":", 1)[0].strip().lower()
    return GATE_ALIASES.get(g, g) or None


def _current_labels(c: dict) -> dict:
    """A certification written before `not_hard` / `skipped` existed recorded a judged, not-hard task
    as difficulty `fail` with its hard-only checks `missing`. Same facts, current labels."""
    from task_factory import certify  # noqa: PLC0415  (pulls in the Harbor/LLM modules; only needed here)

    checks = c.get("checks") or {}
    d = checks.get("difficulty") or {}
    if d.get("status") == "fail":
        detail = {k: v for k, v in d.items() if k not in ("status", "rule")}
        certify.set_difficulty(checks, False, **detail)
        c = {**c, "checks": checks, **certify.verdict(checks)}
    return c


def _listing(d: Path) -> list[str]:
    """Top-level entries of a folder (folders with a trailing /)."""
    return sorted(p.name + ("/" if p.is_dir() else "") for p in d.iterdir()) if d.is_dir() else []


def _load_run(run: Path) -> dict:
    run = run.resolve()
    cert = {k: _current_labels(v) for k, v in (_load(run / "certification.json") or {}).items()}
    pr, telemetry_rows = _split_pipeline_run(_load(run / "pipeline_run.json") or {}, run)
    cands = _cand_records(run, pr)
    slugs = [c["slug"] for c in cands if c["slug"]]
    if not slugs and (run / "cand").is_dir():
        slugs = sorted(p.name for p in (run / "cand").iterdir() if p.is_dir())
    packaged = []
    names = set(cert) | {c["task"] for c in cands if c.get("task") and c.get("status") == "valid"}
    for name in sorted(names):
        c = cert.get(name) or {}
        slug = _slug_of(name, slugs)
        dirs = {v: run / v / name for v in VERSION_RANK if (run / v / name / "task.toml").is_file()}
        latest = max(dirs, key=VERSION_RANK.get) if dirs else None
        version = c.get("version") if c.get("version") in dirs else latest
        idea = _load(run / "cand" / (slug or "") / "idea.json") if slug else None
        iid = (_toml_metadata(dirs[version]).get("instance_id") or name) if version else None
        packaged.append({"run": run.name, "run_dir": run, "task": name, "slug": slug, "id": f"{run.name}/{slug or name}",
                         "iid": iid,
                         "cert": c or None, "version": version, "latest_version": latest, "dirs": dirs,
                         "certified_valid": bool(c.get("certified_valid")), "certified_hard": bool(c.get("certified_hard")),
                         "idea": idea or {}, "title": (idea or {}).get("title"),
                         "cand": next((x for x in cands if x.get("task") == name or (slug and x.get("slug") == slug)), None)})
    return {"name": run.name, "dir": run, "pr": pr, "telemetry_rows": telemetry_rows, "cert": cert, "cands": cands,
            "packaged": packaged, "history": _history(run), "calls": _jsonl(run / "calls.jsonl")}


# ---------------------------------------------------------------- call attribution
def attribute_calls(run: dict) -> dict:
    """Give every model call of a run its candidate slug: each call logs its candidate id (`cand`),
    solver calls also the task name. Calls with neither stay unattributed (counted in `methods`)."""
    cands = [c for c in run["cands"] if c.get("slug")]
    slug_by_task = {p["task"]: p["slug"] for p in run["packaged"] if p.get("slug")}
    slug_by_task.update({c["task"]: c["slug"] for c in cands if c.get("task")})
    slug_by_cand = {c.get("cand"): c["slug"] for c in cands if c.get("cand")}
    out, method = [], Counter()
    for c in run["calls"]:
        slug, how = None, None
        if c.get("cand") in slug_by_cand:
            slug, how = slug_by_cand[c["cand"]], "cand_field"
        elif c.get("task") in slug_by_task:
            slug, how = slug_by_task[c["task"]], "task_field"
        out.append({"call": c, "slug": slug, "how": how})
        method[how or "unattributed"] += 1
    return {"rows": out, "methods": dict(method)}


def _usage_totals(rows: list[dict]) -> dict:
    t = {"calls": 0, "cached_calls": 0, "n_input_tokens": 0, "n_output_tokens": 0, "n_cache_tokens": 0,
         "usd_api_equiv": 0.0, "usd_spent": 0.0, "llm_secs": 0.0, "models": Counter()}
    for o in rows:
        c = o["call"]
        u = c.get("usage") or {}
        t["usd_api_equiv"] += c.get("cost_usd") or 0.0
        if c.get("cached"):
            t["cached_calls"] += 1
            continue
        t["calls"] += 1
        t["usd_spent"] += c.get("cost_usd") or 0.0
        t["llm_secs"] += c.get("secs") or 0.0
        t["n_input_tokens"] += (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) \
            + (u.get("cache_creation_input_tokens") or 0)
        t["n_output_tokens"] += u.get("output_tokens") or 0
        t["n_cache_tokens"] += u.get("cache_read_input_tokens") or 0
        if c.get("model"):
            t["models"][c["model"]] += 1
    t["usd_api_equiv"] = round(t["usd_api_equiv"], 4)
    t["usd_spent"] = round(t["usd_spent"], 4)
    t["llm_secs"] = round(t["llm_secs"], 1)
    t["models"] = dict(t["models"])
    return t


# ---------------------------------------------------------------- Harbor trials
def _trials_of(run_dir: Path, task: str, extra_job_roots: list[Path]) -> list[dict]:
    """Every Harbor trial of `task` (by result.json task path), any version, any agent."""
    found = []
    hits = list((run_dir / "jobs").glob(f"{task}-*/*__*/result.json")) if (run_dir / "jobs").is_dir() else []
    for root in extra_job_roots:
        if root.is_dir():
            hits += list(root.rglob("*__*/result.json"))
    for res in sorted(set(hits)):
        r = _load(res)
        if not isinstance(r, dict):
            continue
        tpath = ((r.get("config") or {}).get("task") or {}).get("path") or ""
        tname = Path(tpath).name if tpath else (r.get("task_name") or "")
        if tname != task and not tname.endswith("__" + task):  # staged copies are named <org>__<task>
            continue
        found.append({"dir": res.parent, "result": r, "job": res.parent.parent.name, "task_path": tpath})
    return found


def _trial_view(t: dict, shipped_sum: str, pkg_by_path: dict[str, Path], dirs: dict[str, Path] | None = None) -> dict:
    r = t["result"]
    ai = r.get("agent_info") or {}
    ar = r.get("agent_result") or {}
    vr = (r.get("verifier_result") or {}).get("rewards") or {}
    gd = _load(t["dir"] / "verifier" / "grading_details.json") or {}
    ex = r.get("exception_info") or {}
    tp = t["task_path"]
    version = Path(tp).parent.name if tp else None
    version_source = "task_path" if version in VERSION_RANK else None
    if version not in VERSION_RANK:
        version = None
    pkg = pkg_by_path.get(tp)
    if version is None and dirs and gd.get("f2p_total") is not None:
        # a copy outside the version folders (e.g. a solver-specific view): the version whose F2P list has
        # the graded size, when exactly one does
        hits = [v for v, d in dirs.items() if _list_len(d / "tests" / "fail_to_pass.json") == gd["f2p_total"]]
        how = "f2p_count"
        if len(hits) > 1 and r.get("started_at"):  # drop versions whose F2P list was written after the trial began
            try:
                t0 = datetime.fromisoformat(r["started_at"].replace("Z", "+00:00")).timestamp()
                hits = [v for v in hits if (dirs[v] / "tests" / "fail_to_pass.json").stat().st_mtime <= t0]
                how = "f2p_count+mtime"
            except ValueError:
                pass
        if len(hits) == 1:
            version, version_source, pkg = hits[0], how, pkg or dirs[hits[0]]
    if version is None and r.get("task_checksum") == shipped_sum:
        version, version_source = "shipped", "checksum"
    failed = None
    out = _load(t["dir"] / "verifier" / "output.json")
    if isinstance(out, dict) and pkg is not None:
        f2p = set(_load(pkg / "tests" / "fail_to_pass.json") or [])
        p2p = set(_load(pkg / "tests" / "pass_to_pass.json") or [])
        status: dict[str, str] = {}
        for e in out.get("tests") or []:
            n, s = e.get("name"), e.get("status")
            if n and (status.get(n) in (None, "PASSED")):
                status[n] = s
        failed = {"f2p": sorted(n for n in f2p if status.get(n) != "PASSED"),
                  "p2p": sorted(n for n in p2p if status.get(n) != "PASSED")}
    meta = ar.get("metadata") or {}
    return {
        "job": t["job"], "trial": t["dir"].name, "agent": ai.get("name"),
        "model": (ai.get("model_info") or {}).get("name"), "version_dir": version, "version_source": version_source,
        "task_checksum": r.get("task_checksum"), "matches_shipped": r.get("task_checksum") == shipped_sum,
        "reward": vr.get("reward", gd.get("reward")),
        "f2p": f"{gd['f2p_passed']}/{gd['f2p_total']}" if "f2p_passed" in gd else None,
        "p2p": f"{gd['p2p_passed']}/{gd['p2p_total']}" if "p2p_passed" in gd else None,
        "canary": gd.get("canary"), "exception": ex.get("exception_type"),
        "cost_usd": ar.get("cost_usd"), "n_input_tokens": ar.get("n_input_tokens"),
        "n_output_tokens": ar.get("n_output_tokens"), "n_cache_tokens": ar.get("n_cache_tokens"),
        "episodes": meta.get("n_episodes"),
        "max_turns": (((r.get("config") or {}).get("agent") or {}).get("kwargs") or {}).get("max_turns"),
        "started_at": r.get("started_at"), "finished_at": r.get("finished_at"),
        "failed_tests": failed,
    }


def _copy_trial(t: dict, dst: Path, san: _Sanitizer, flat_diff: bool = False) -> list[str]:
    written = []
    for rel in TRIAL_FILES:
        src = t["dir"] / rel
        if src.is_file():
            target = dst / ("agent.diff" if (flat_diff and rel.endswith("agent.diff")) else rel)
            san.copy(src, target)
            written.append(str(target.relative_to(dst)))
    for rel in TRIAL_GZ:
        src = t["dir"] / rel
        if src.is_file():
            written.append(str(san.copy(src, dst / rel, gz=True).relative_to(dst)))
    return written


# ---------------------------------------------------------------- difficulty evidence
def _difficulty_rows(p: dict, shipped_src: Path, trial_views: dict[tuple, dict]) -> list[dict]:
    """Every solver check of one task, oldest first; the version a row ran on comes from its trials'
    task path (a row carried over to a repaired version ran on the earlier one)."""
    rows = []
    for r in (r for r in p["_history"] if r["task"] == p["task"]):
        views = [trial_views.get((r.get("solver_job"), t.get("trial"))) or {} for t in r.get("trials") or []]
        seen_versions = Counter(v.get("version_dir") for v in views if v.get("version_dir"))
        sec = r["section"]
        version, model_key, agent = (sec.split(":") + [None, None])[:3]
        rows.append((float(r.get("ts") or 0), r, sec, version, model_key, agent, views, seen_versions))
    rows.sort(key=lambda x: x[0])
    label_sec = f"{p['version']}:haiku:terminus-2"
    label_i = max((i for i, x in enumerate(rows) if x[2] == label_sec), default=None)
    out = []
    for i, (ts, r, sec, version, model_key, agent, views, seen_versions) in enumerate(rows):
        if model_key == "check":
            continue
        s = r.get("solver") if isinstance(r.get("solver"), dict) else {}
        ran_on = (r.get("carried_from") or "").split(":")[0] or (
            seen_versions.most_common(1)[0][0] if seen_versions else version)
        ran_dir = p["dirs"].get(ran_on)
        trials = []
        for t, tv in zip(r.get("trials") or [], views, strict=True):
            trials.append({"trial": t.get("trial"), "reward": t.get("reward"), "f2p": t.get("f2p"),
                           "p2p_ok": t.get("p2p_ok"), "tag": t.get("tag"), "cost_usd": t.get("cost_usd"),
                           "secs": t.get("agent_secs"), "episodes": tv.get("episodes"),
                           "failed_f2p": (tv.get("failed_tests") or {}).get("f2p"),
                           "task_checksum": tv.get("task_checksum")})
        rewards = [t["reward"] for t in trials if isinstance(t["reward"], (int, float))]
        out.append({
            "date": _iso(ts), "ts": r.get("ts"), "section": sec, "version": version, "tag": r.get("tag"),
            "model": s.get("model") or model_key, "agent": s.get("agent") or agent,
            "k": r.get("k") or (len(trials) or None),
            "resolved_at_k": r.get("resolved_at_k"),
            "mean_reward": r.get("mean_reward") if r.get("mean_reward") is not None else (
                round(sum(rewards) / len(rewards), 4) if rewards else None),
            "hard": r.get("hard"), "timeouts": r.get("timeouts"), "infra_failures": r.get("infra_failures"),
            "harbor": s.get("harbor"), "max_turns": s.get("max_turns"), "job": r.get("solver_job"),
            "carried_from": r.get("carried_from"), "ran_on_version": ran_on,
            "same_spec_and_tests_as_shipped": _same(ran_dir, shipped_src, SPEC_FILES + TEST_FILES) if ran_dir else None,
            "same_gold_as_shipped": _same(ran_dir, shipped_src, GOLD_FILES) if ran_dir else None,
            "on_shipped_bytes": False,
            "used_for_label": i == label_i,
            "trials": trials,
        })
    return out


# ---------------------------------------------------------------- the export
def export_runs(run_dirs: list[Path], out: Path, **kw) -> dict:
    """Export finished runs into `out`; see `_export_into` for the keywords. Returns the index dict.

    Writes into a sibling temp folder and swaps it in with two renames at the end, so readers
    (the UI, `factory validate`) never see a half-written export.
    """
    final = Path(out).resolve()
    tmp = final.parent / f".{final.name}.export-tmp"
    old = final.parent / f".{final.name}.export-old"
    for d in (tmp, old):
        shutil.rmtree(d, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        index = _export_into(run_dirs, tmp, final_name=final, **kw)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    if final.exists():
        final.rename(old)
    tmp.rename(final)
    shutil.rmtree(old, ignore_errors=True)
    return index


def _export_into(run_dirs: list[Path], out: Path, *, final_name: Path | None = None,
                grader_templates: Path | None = None,
                cells: dict[str, dict] | None = None, extra_job_roots: list[Path] | None = None,
                selfcheck_dir: Path | None = None,
                cert_in_toml: bool = False, pipeline_name: str = "coding-task-factory/0.1.0",
                gzip_if: Callable[[str, str], Any] | None = None, task_notes: dict[str, str] | None = None,
                generated_at: str | None = None, blocks: dict[str, dict] | None = None,
                cheatprobe_dirs: list[Path] | None = None, secret_values: list[str] | None = None) -> dict:
    """Export finished runs into `out` (see module docstring). Returns the index dict.

    (every path argument is optional; defaults are discovered next to the run folders)
    grader_templates  folder with tests/grade.py + tests/test.sh of the hardened grader
    grader_templates  default: task_factory.grader.upgrade (the repo's templates)
    cells           {cell: {"files": [...], "description": "..."}} for variation.json (else derived); `pack_kw()`
    blocks          {block: {"description": "...", "cells": [...]}} for variation.json; `pack_kw()`
    cheatprobe_dirs `factory cheatprobe` output folders (summary.json): evidence/_dataset/cheat_probe.json
    secret_values   key values that must never appear in the export (the .env key; secret-named environment
                    variables are always checked). A hit, or a known key shape, aborts the export.
    extra_job_roots more Harbor job folders to search for trials of the shipped tasks
    selfcheck_dir   SELFCHECK_OUT of a Harbor self-check (oracle + nop) run on the exported packages
    gzip_if         callable(file name, text) -> hit description (JSON-able) | None; evidence text files it flags are stored gzipped and
                    listed in evidence/_dataset/gzipped_files.json (used for secret-scan false positives)
    task_notes      {"<run>/<slug>" or task name: note} human notes copied into evidence + index (e.g. hand edits)
    cert_in_toml    also write a short [metadata.certification] table into task.toml (off by default:
                    it changes Harbor's task_checksum, so rollouts must be run after it is written)
    """
    t0 = time.time()
    run_dirs = [Path(r).resolve() for r in run_dirs]
    out = Path(out).resolve()
    runs = sorted((_load_run(r) for r in run_dirs), key=lambda r: _run_order(r["name"]))
    # absolute paths become relative to each workspace's parent (".../my-factory/runs/x" -> "my-factory/runs/x")
    san = _Sanitizer([r.parent.parent for r in run_dirs] + [out.parent], gzip_if=gzip_if or secret_lookalike)
    extra_job_roots = [Path(p).resolve() for p in (extra_job_roots or [])]
    notes: list[str] = []

    # -- all packaged tasks; every certified-valid one ships
    packaged = [p for r in runs for p in r["packaged"]]
    for r in runs:
        for p in r["packaged"]:
            p["_history"] = r["history"]
    for p in packaged:
        p["_ship"] = p["certified_valid"] and p["version"] is not None

    shipped = sorted((p for p in packaged if p.get("_ship")), key=lambda p: (_run_order(p["run"]), p["task"]))

    # -- clean the folders this function owns (evidence/_dataset is only added to)
    out.mkdir(parents=True, exist_ok=True)
    for d in ("generated_tasks", "trajectory", RUN_LOGS):
        shutil.rmtree(out / d, ignore_errors=True)
    if (out / "evidence").is_dir():
        for d in (out / "evidence").iterdir():
            if d.name != "_dataset":
                shutil.rmtree(d) if d.is_dir() else d.unlink()

    # -- each source run's event log, so the UI can replay how the tasks were made
    run_logs = [r["name"] for r in runs if _ship_run_log(r["dir"], out / RUN_LOGS / r["name"], san)]

    # -- call attribution per run
    attrib = {r["name"]: attribute_calls(r) for r in runs}

    index_tasks, pr_rows, pr_extra, var_tasks, qa_rows = [], [], {}, [], []
    traj_summary = {"rollouts": 0, "tasks": 0, "by_task": {}}
    grader_info = None
    for p in shipped:
        run = next(r for r in runs if r["name"] == p["run"])
        src = p["dirs"][p["version"]]
        iid = p["iid"]
        pkg = out / "generated_tasks" / iid
        _copy_package(src, pkg)
        grader_info = _install_grader(pkg, grader_templates)
        cert = p["cert"] or {}
        if cert_in_toml and cert:
            (pkg / "task.toml").write_text((pkg / "task.toml").read_text() + _cert_toml_block(cert))
        shipped_sum = task_checksum(pkg)

        # trials of this task (any version) + trajectory rollouts for exact-checksum trials
        trials = _trials_of(run["dir"], p["task"], extra_job_roots)
        pkg_by_path: dict[str, Path | None] = {}
        for t in trials:
            tp = t["task_path"]
            v = Path(tp).parent.name if tp else None
            inside = p["dirs"].get(v) if v and Path(tp).parent.parent == run["dir"] else None
            # a copy outside the run (e.g. a staging folder): use the shipped tests only for exact bytes
            same = t["result"].get("task_checksum") == shipped_sum
            pkg_by_path[tp] = inside or (pkg if same else None)
        views = {(t["job"], t["dir"].name): _trial_view(t, shipped_sum, pkg_by_path, p["dirs"]) for t in trials}
        ev = out / "evidence" / iid
        runs_index = []
        for t in trials:
            v = views[(t["job"], t["dir"].name)]
            files = _copy_trial(t, ev / "harbor_runs" / t["job"] / t["dir"].name, san)
            runs_index.append({**v, "files": files})
        rollouts = []
        n_by_model: Counter = Counter()
        for t in sorted(trials, key=lambda t: (t["result"].get("started_at") or "", t["dir"].name)):
            v = views[(t["job"], t["dir"].name)]
            if not v["matches_shipped"] or v["agent"] not in MODEL_AGENTS:
                continue
            model = (v["model"] or "unknown").split("/")[-1]
            n_by_model[model] += 1
            dst = out / "trajectory" / iid / model / f"rollout_{n_by_model[model]}"
            _copy_trial(t, dst, san, flat_diff=True)
            rollouts.append({"path": str(dst.relative_to(out)), **{k: v[k] for k in (
                "job", "trial", "agent", "model", "reward", "f2p", "p2p", "episodes", "max_turns", "cost_usd",
                "started_at", "task_checksum")}})
        if rollouts:
            traj_summary["tasks"] += 1
            traj_summary["rollouts"] += len(rollouts)
            traj_summary["by_task"][iid] = {m: n for m, n in n_by_model.items()}

        # raw reports
        raw = []
        cand_dir = run["dir"] / "cand" / (p["slug"] or "")
        if p["slug"] and cand_dir.is_dir():
            for f in sorted(cand_dir.rglob("*")):
                if f.is_file() and f.name not in JUNK_FILES:
                    raw.append(str(san.copy(f, ev / "cand" / f.relative_to(cand_dir)).relative_to(ev)))
        hd = run["dir"] / "harden"
        for d in sorted(hd.glob(f"{p['task']}*")) if hd.is_dir() else []:
            if d.is_dir() and (d.name == p["task"] or d.name.startswith(p["task"] + "@")):
                for f in sorted(d.rglob("*")):
                    if f.is_file() and f.name not in JUNK_FILES:
                        raw.append(str(san.copy(f, ev / "harden" / d.name / f.relative_to(d)).relative_to(ev)))
        for f in [hd / f"repair_{p['task']}.json"]:
            if f.is_file():
                raw.append(str(san.copy(f, ev / "harden" / f.name).relative_to(ev)))
        for f in sorted(run["dir"].glob("mutation_*.json")):
            entry = (_load(f) or {}).get(p["task"])
            if entry is not None:
                _dump(ev / "mutation" / f.name, entry)
                raw.append(f"mutation/{f.name}")
        _dump(ev / "harbor_runs" / "index.json", san.obj(runs_index))

        # difficulty
        diff_rows = _difficulty_rows(p, src, views)
        for row in diff_rows:  # rows whose trials ran on the exact shipped bytes
            row["on_shipped_bytes"] = bool(row["trials"]) and all(
                t.get("task_checksum") == shipped_sum for t in row["trials"])
        for k in rollouts:  # rollouts not in the history (e.g. the turn-limit test)
            if not any(k["trial"] == t["trial"] for row in diff_rows for t in row["trials"]):
                diff_rows.append({
                    "date": k["started_at"], "ts": None,
                    "section": "shipped:haiku:terminus-2" if "haiku" in (k["model"] or "") else "shipped",
                    "version": "shipped", "tag": k["job"], "model": k["model"], "agent": k["agent"], "k": 1,
                    "resolved_at_k": f"{int((k['reward'] or 0) >= 1.0)}/1", "mean_reward": k["reward"], "hard": None,
                    "timeouts": None, "infra_failures": None, "harbor": None, "max_turns": k["max_turns"],
                    "job": k["job"], "carried_from": None, "ran_on_version": "shipped",
                    "same_spec_and_tests_as_shipped": True, "same_gold_as_shipped": True, "on_shipped_bytes": True,
                    "used_for_label": False, "note": "trajectory rollout (exact shipped checksum); k=1, not a k=3 check",
                    "trials": [{"trial": k["trial"], "reward": k["reward"], "f2p": k["f2p"], "tag": None,
                                "cost_usd": k["cost_usd"], "secs": None, "episodes": k["episodes"],
                                "failed_f2p": ((views.get((k["job"], k["trial"])) or {}).get("failed_tests") or {}).get("f2p"),
                                "task_checksum": k["task_checksum"]}]})
        label = next((r for r in diff_rows if r["used_for_label"]), None)
        haiku_same = [r for r in diff_rows if "haiku" in str(r["model"]) and r["agent"] == "terminus-2"
                      and r["same_spec_and_tests_as_shipped"] and r.get("k") == 3 and r["hard"] is not None]
        flips = sorted({bool(r["hard"]) for r in haiku_same})
        opus_rows = [r for r in diff_rows if "opus" in str(r["model"]) and r["version"] == p["version"]]
        opus = opus_rows[-1] if opus_rows else None

        # validation matrix: the Harbor self-check on the shipped bytes when given, else the latest Harbor check
        vm = _validation_matrix(p, views, selfcheck_dir, iid, shipped_sum)

        # cost
        a_rows = [o for o in attrib[p["run"]]["rows"] if o["slug"] == p["slug"]]
        gen = _usage_totals([o for o in a_rows if o["call"].get("kind", "gen") == "gen"])
        ev_rows = [o for o in a_rows if o["call"].get("kind") == "eval"]
        solver_usd = round(sum(o["call"].get("cost_usd") or 0 for o in ev_rows), 4)
        by_model: Counter = Counter()
        for o in ev_rows:
            by_model[o["call"].get("model") or "unknown"] += o["call"].get("cost_usd") or 0
        solver_by_model = {m: round(v, 4) for m, v in by_model.items()}
        cand = p.get("cand") or {}
        raw_c = cand.get("raw") or {}
        # factory runs log the row themselves (every call carries its candidate id): take it as written
        telemetry_row = run["telemetry_rows"].get(p["task"]) or run["telemetry_rows"].get(iid)
        wall = (telemetry_row or {}).get("wall_seconds") or raw_c.get("wall_seconds") or raw_c.get("gen_secs") or raw_c.get("secs")
        gold_tries = raw_c.get("gold_tries", raw_c.get("attempts"))
        gold = _diff_stats(pkg / "solution" / "patch.diff")
        f2p = _list_len(pkg / "tests" / "fail_to_pass.json")
        p2p = _list_len(pkg / "tests" / "pass_to_pass.json")
        checks = cert.get("checks") or {}
        mut = checks.get("mutation") or {}
        nov = checks.get("novelty") or {}
        idea = p["idea"]
        spec_words = len((pkg / "instruction.md").read_text().split())
        repairs = _repairs(run["dir"], p, src)
        tnotes = [n for k, n in (task_notes or {}).items() if k in (p["id"], p["task"], iid)]

        evidence = {
            "instance_id": iid, "title": p["title"],
            "idea": idea or None,
            "checks": checks or None,
            "certification": {"certified_valid": p["certified_valid"], "certified_hard": p["certified_hard"],
                              "version": cert.get("version"), "failed": cert.get("failed"), "missing": cert.get("missing"),
                              "source": f"{p['run']}/certification.json",
                              "rule": "valid = no fail among valid, novelty, traceability, audit, probe_referee, today_probe, "
                                      "mutation; hard = valid + Haiku k=3 fails >= 2 of 3 + Opus spec-only solve + no check missing"},
            "validation_matrix": vm,
            "difficulty": diff_rows,
            "difficulty_label": {
                "current": None if not label else {k: label[k] for k in ("date", "resolved_at_k", "mean_reward", "hard", "tag",
                                                                         "harbor", "max_turns")},
                "history": [{"date": r["date"], "version": r["version"], "resolved_at_k": r["resolved_at_k"],
                             "hard": r["hard"], "harbor": r["harbor"], "carried_from": r["carried_from"]} for r in haiku_same],
                "flipped": len(flips) > 1,
                "matches_certification": None if not (label and (checks.get("difficulty") or {}).get("resolved_at_k")) else
                label["resolved_at_k"] == checks["difficulty"]["resolved_at_k"],
                "note": "Haiku k=3 labels are noisy; every label on the same spec+tests is kept here with its date",
            },
            "trajectories": {"rollouts": rollouts, "shipped_checksum": shipped_sum,
                             "note": "trajectory/ holds only rollouts whose Harbor task_checksum equals the shipped "
                                     "package; every other trial (older grader or older version) is in harbor_runs/"},
            "cost": {"generation": gen, "generation_usd": gen["usd_spent"], "generation_usd_api_equiv": gen["usd_api_equiv"],
                     "solver_usd": solver_usd, "solver_usd_by_model": solver_by_model, "solver_calls": len(ev_rows),
                     "solver_note": "all solver checks of this task in its run (calls.jsonl kind=eval): Haiku on terminus-2 "
                                    "and Opus on claude-code, both billed to the API key",
                     "attribution": Counter(o["how"] or "unattributed" for o in a_rows),
                     "wall_seconds": wall},
            "provenance": {"run": p["run"], "seed": run["pr"].get("seed"), "cell": idea.get("subsystem") or cand.get("cell"),
                           "shape": idea.get("shape"), "slug": p["slug"], "task": p["task"], "version": p["version"],
                           "latest_version_on_disk": p["latest_version"], "versions_on_disk": sorted(p["dirs"], key=VERSION_RANK.get),
                           "source_folder": san.text(str(src)), "repairs": repairs, "grader": grader_info,
                           "gold_tries": gold_tries, "first_pass": raw_c.get("first_pass")},
            "raw_files": raw,
            "notes": tnotes,
        }
        evidence["cost"]["attribution"] = dict(evidence["cost"]["attribution"])
        if evidence["difficulty_label"]["matches_certification"] is False:
            notes.append(f"{iid}: latest Haiku row {label['resolved_at_k']} differs from certification "
                         f"{checks['difficulty']['resolved_at_k']}")
        _dump(ev / "evidence.json", san.obj(evidence))

        haiku_label = None if not label else {"k": label["k"], "resolved_at_k": label["resolved_at_k"],
                                              "mean_reward": label["mean_reward"], "hard": label["hard"],
                                              "date": label["date"], "flipped": len(flips) > 1,
                                              "history": [f"{r['resolved_at_k']} ({(r['date'] or '')[:10]})" for r in haiku_same]}
        index_tasks.append({
            "instance_id": iid, "title": p["title"], "summary": idea.get("summary"), "cell": idea.get("subsystem"),
            "building_block": idea.get("building_block"), "run": p["run"], "version": p["version"],
            "certified_valid": p["certified_valid"], "certified_hard": p["certified_hard"],
            "f2p": f2p, "p2p": p2p,
            "gold": {k: gold[k] for k in ("files", "hunks", "added", "removed", "file_names")},
            "haiku": haiku_label,
            "opus": None if not opus else {"solved": opus["resolved_at_k"], "date": opus["date"]},
            "mutation": {"hunks_killed": mut.get("hunks_killed"), "kill_rate": mut.get("mutant_kill_rate"),
                         "status": mut.get("status"), "cosmetic": mut.get("cosmetic"),
                         "survived": len(mut.get("survived") or [])} if mut else None,
            "novelty": nov.get("verdict"), "spec_words": spec_words,
            "cost": {"generation_usd": gen["usd_spent"], "generation_usd_api_equiv": gen["usd_api_equiv"],
                     "solver_usd": solver_usd, "solver_usd_by_model": solver_by_model},
            "wall_seconds": wall,
            "checks": {k: (v or {}).get("status") for k, v in checks.items()} or None,
            "trajectory_rollouts": len(rollouts), "task_checksum": shipped_sum,
            "repaired": bool(repairs), "notes": tnotes,
        })
        qa_rows.append(_qa_row(iid, p, raw_c, checks, mut, nov, repairs, diff_rows, opus))
        pr_rows.append({**{k: (telemetry_row or {}).get(k) for k in TELEMETRY_FIELDS}, "instance_id": iid})
        pr_extra[iid] = {"run": p["run"], "slug": p["slug"], "cached_calls": gen["cached_calls"],
                         "usd_api_equiv": gen["usd_api_equiv"], "usd_spent": gen["usd_spent"],
                         "llm_secs": gen["llm_secs"], "models": gen["models"], "solver_usd": solver_usd,
                         "solver_calls": len(ev_rows), "attribution": evidence["cost"]["attribution"]}
        if telemetry_row:
            pr_extra[iid]["row_source"] = f"{p['run']}/pipeline_run.json"
        var_tasks.append({"instance_id": iid, "cell": idea.get("subsystem"), "building_block": idea.get("building_block"),
                          "shape": idea.get("shape"), "run": p["run"],
                          "title": p["title"], "files_touched": gold["paths"], "planned_files": idea.get("touched_files"),
                          "gold": {k: gold[k] for k in ("files", "hunks", "added", "removed")}, "f2p": f2p,
                          "certified_hard": p["certified_hard"]})

    # -- failure cases (their files may be gzipped by the filter: before the gzip log)
    rejected = [_rejection(r, c, attrib[r["name"]], out, san)
                for r in runs for c in r["cands"] if c.get("status") not in ("valid", None)]

    # -- dataset-level evidence (written by this export)
    ds_files = []

    cheat = cheat_probe_summary(cheatprobe_dirs) if cheatprobe_dirs else None
    if cheat:
        _dump(out / "evidence" / "_dataset" / "cheat_probe.json", san.obj(cheat))
        ds_files.append("cheat_probe.json")
    _dump(out / "evidence" / "_dataset" / "dedupe_report.json", san.obj(_dedupe_report(packaged)))
    ds_files.append("dedupe_report.json")

    if san.gzipped:
        _dump(out / "evidence" / "_dataset" / "gzipped_files.json", {
            "why": "evidence text files that the given filter flagged (secret-scan false positives on model-written "
                   "code, e.g. a local variable named token assigned the result of a call); stored gzipped, unchanged otherwise",
            "files": [{"path": str(Path(g["path"]).relative_to(out)) + ".gz", "match": g["match"]} for g in san.gzipped]})
        ds_files.append("gzipped_files.json")
    funnel = _funnel(runs, packaged, shipped)
    qa = qa_ledger(qa_rows, [c for r in runs for c in r["cands"]], rejected, cheat)
    _dump(out / "evidence" / "_dataset" / "qa_ledger.json", san.obj(qa))
    ds_files.append("qa_ledger.json")
    not_shipped = [{"id": p["id"], "task": p["task"], "run": p["run"], "version": p["version"],
                    "certified_valid": p["certified_valid"], "certified_hard": p["certified_hard"],
                    "reason": f"not certified valid (failed: {', '.join((p['cert'] or {}).get('failed') or []) or 'no certification'})"}
                   for p in packaged if not p.get("_ship")]

    repo = next((r["pr"].get("repo") for r in runs if r["pr"].get("repo")), None)
    base = next((r["pr"].get("base_commit") for r in runs if r["pr"].get("base_commit")), None)
    index = {
        "generated_at": generated_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo": repo, "base_commit": base, "source_runs": [r["name"] for r in runs],
        "counts": {"tasks": len(index_tasks), "certified_valid": sum(t["certified_valid"] for t in index_tasks),
                   "certified_hard": sum(t["certified_hard"] for t in index_tasks),
                   "hard_label_flipped": sum(bool((t["haiku"] or {}).get("flipped")) for t in index_tasks),
                   "trajectory_rollouts": traj_summary["rollouts"], "tasks_with_trajectory_rollouts": traj_summary["tasks"]},
        "tasks": index_tasks,
        "funnel": funnel,
        "qa": qa["dataset"],
        "rejected_candidates": rejected,
        "not_shipped": not_shipped,
        "grader": grader_info,
        "trajectory": traj_summary,
        "dataset_evidence": ds_files,
        "run_logs": run_logs,
        "notes": notes,
    }
    _dump(out / "index.json", san.obj(index))

    # -- pipeline_run.json (telemetry rows)
    attr_total = Counter()
    for a in attrib.values():
        attr_total.update(a["methods"])
    all_rows = [o for a in attrib.values() for o in a["rows"]]
    shipped_slugs = {(p["run"], p["slug"]) for p in shipped}
    run_of = {id(o): rn for rn, a in attrib.items() for o in a["rows"]}
    not_shipped_gen = _usage_totals([o for o in all_rows if o["call"].get("kind", "gen") == "gen"
                                     and (run_of[id(o)], o["slug"]) not in shipped_slugs])
    _dump(out / "pipeline_run.json", san.obj({
        "pipeline": pipeline_name,
        "tasks": pr_rows,
        "factory": {
            "source_runs": [r["name"] for r in runs],
            "runs": {r["name"]: {k: r["pr"].get(k) for k in ("seed", "matrix", "candidates", "valid", "wall_secs",
                                                              "usd_per_valid_task_api_equiv", "generation")} for r in runs},
            "tasks": pr_extra,
            "generation_total": _usage_totals([o for o in all_rows if o["call"].get("kind", "gen") == "gen"]),
            "generation_not_shipped": not_shipped_gen,
            "attribution_methods": dict(attr_total),
            "notes": [
                "Rows are copied from each run's own pipeline_run.json (factory.tasks[].row_source); null when the "
                "run did not write one (for example a stopped run).",
                "Rows cover generation calls only (kind=gen: plan, novelty, dedupe, spec, tests, gold, gates, fairness "
                "and repair stages). Solver calls (Haiku/Opus benchmark) are in factory.tasks[].solver_usd.",
                "model_calls and tokens count real calls; cache hits (cached=true) are counted in cached_calls and "
                "only in usd_api_equiv. n_input_tokens = input + cache-read + cache-write tokens (Harbor's "
                "convention, where n_input_tokens includes cached ones); n_cache_tokens = cache-read tokens.",
                "Attribution: every call logs its candidate id (solver calls also the task); counts per method in "
                "attribution_methods.",
                "wall_seconds = the candidate's build time in its run (plan to package, gates included); later "
                "fairness repairs are not in it (their LLM time is in factory.tasks[].llm_secs).",
                "attempts = gold attempts the candidate needed (generate-and-check cycles of the gold agent).",
                "usd_api_equiv is the API price of every call's tokens (cache hits at their original price), "
                "usd_spent the part that was not a cache hit.",
            ],
        },
    }))

    # -- variation.json
    cell_names = sorted({t["cell"] for t in var_tasks if t["cell"]} | set(cells or {}))
    files_by_task = {t["instance_id"]: t["files_touched"] for t in var_tasks}
    file_matrix: dict[str, list[str]] = {}
    for iid, fs in files_by_task.items():
        for f in fs:
            file_matrix.setdefault(f, []).append(iid)
    _dump(out / "variation.json", san.obj({
        "cells": [{"name": c, "description": (cells or {}).get(c, {}).get("description"),
                   "files": (cells or {}).get(c, {}).get("files"),
                   "tasks": [t["instance_id"] for t in var_tasks if t["cell"] == c]} for c in cell_names],
        "building_blocks": [{"name": b, "description": (blocks or {}).get(b, {}).get("description"),
                             "cells": (blocks or {}).get(b, {}).get("cells") or None,
                             "tasks": [t["instance_id"] for t in var_tasks if t["building_block"] == b]}
                            for b in list(blocks or {}) + sorted({t["building_block"] for t in var_tasks
                                                                  if t["building_block"] and t["building_block"] not in (blocks or {})})],
        "tasks": var_tasks,
        "files": {f: sorted(v) for f, v in sorted(file_matrix.items())},
        "dedupe_source": "plan-time dedupe gate against every earlier idea (evidence/_dataset/dedupe_report.json)",
    }))
    (out / "README.md").write_text(_readme(index, funnel, qa))

    # -- secret scan of everything written (gz members too); a real key aborts the export
    scan = secret_scan(out, secret_values, name=(final_name or out).name)
    _dump(out / "evidence" / "_dataset" / "secret_scan.json", scan)
    if scan["key_shapes"] or scan["key_values_found"] or scan["env_assignments"]:
        raise RuntimeError(f"secret scan: {len(scan['key_shapes'])} key-shaped string(s), {scan['key_values_found']} "
                           f"copy(ies) of a configured key value and {len(scan['env_assignments'])} ENV-style secret "
                           "assignment(s) in the export; nothing was published (the previous export, if any, is unchanged). "
                           f"Files: {sorted({h['file'] for h in scan['key_shapes'] + scan['env_assignments']})[:10]}")
    index["dataset_evidence"] = _listing(out / "evidence" / "_dataset")
    _dump(out / "index.json", san.obj(index))
    (out / "README.md").write_text(_readme(index, funnel, qa))
    index["_secs"] = round(time.time() - t0, 1)
    return index


def pack_kw() -> dict:
    """The keywords the CLI and a run pass to export_runs: the active pack's cells and building
    blocks, and the configured API key (from .env or the environment) for the secret scan."""
    from task_factory import config, context

    f = context.get()
    keys = [config.env_value(k, f.paths.root) for k in ("ANTHROPIC_API_KEY", "GITHUB_TOKEN", "GH_TOKEN")]
    return {"cells": {c.name: {"description": c.description, "files": c.files} for c in f.pack.cells},
            "blocks": {b.name: {"description": b.description, "cells": b.cells} for b in f.pack.blocks},
            "secret_values": [k for k in keys if k and len(k) >= 16]}


def _rejection(run: dict, c: dict, attrib: dict, out: Path, san: _Sanitizer) -> dict:
    """A rejected (or failed) candidate as a failure case: why, how far it got, what it cost, and its
    generation files (idea, specs, tests, gold, gate reports) under evidence/_rejected/<run>/<slug>/."""
    raw = c.get("raw") or {}
    slug = c.get("slug")
    idea = (_load(run["dir"] / "cand" / slug / "idea.json") or {}) if slug else {}
    gen = _usage_totals([o for o in attrib["rows"] if slug and o["slug"] == slug and o["call"].get("kind", "gen") == "gen"])
    dst = out / "evidence" / "_rejected" / run["name"] / (slug or c.get("cand") or f"cand-{c['index']}")
    files = []
    cdir = run["dir"] / "cand" / (slug or "")
    if slug and cdir.is_dir():
        for f in sorted(cdir.rglob("*")):
            if f.is_file() and f.name not in JUNK_FILES:
                files.append(str(san.copy(f, dst / f.relative_to(cdir)).relative_to(dst)))
    entry = {"run": run["name"], "cand": c.get("cand"), "slug": slug, "status": c.get("status"),
             "cell": c.get("cell") or idea.get("subsystem"), "title": idea.get("title") or raw.get("title"),
             "building_block": idea.get("building_block"), "gate": _gate_of(c.get("reason")), "reason": c.get("reason"),
             "reached": {k: raw[k] for k in ("f2p", "p2p", "attempts", "gold_stats", "spread", "trace", "mutation")
                         if raw.get(k) is not None},
             "generation_usd": gen["usd_spent"], "generation_usd_api_equiv": gen["usd_api_equiv"], "model_calls": gen["calls"],
             "evidence": str(dst.relative_to(out)) if files else None, "files": files}
    if files:
        _dump(dst / "rejection.json", san.obj(entry))
    return san.obj(entry)


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    """95% Wilson score interval of k successes in n trials (None when n = 0)."""
    if not n:
        return None
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(max(0.0, mid - half), 3), round(min(1.0, mid + half), 3)]


def _qa_row(iid: str, p: dict, raw_c: dict, checks: dict, mut: dict, nov: dict, repairs: list[dict],
            diff_rows: list[dict], opus: dict | None) -> dict:
    """One shipped task in the quality ledger: how it got through the gates and what the solvers did
    on its shipped spec and tests."""
    same = [r for r in diff_rows if r.get("same_spec_and_tests_as_shipped")]
    trials = [(r, t) for r in same for t in r.get("trials") or [] if isinstance(t.get("reward"), (int, float))]
    haiku = [t for r, t in trials if "haiku" in str(r.get("model")) and r.get("agent") == "terminus-2"]
    full = [(r, t) for r, t in trials if t["reward"] >= 1.0]
    fair = next((x for x in repairs if x.get("kind") == "fair_repair"), None)
    return {
        "instance_id": iid, "title": p["title"],
        "certified": "hard" if p["certified_hard"] else ("valid" if p["certified_valid"] else "not certified"),
        "gold_attempts": raw_c.get("attempts"), "gold_first_try": raw_c.get("first_pass"),
        "checks": {k: (v or {}).get("status") for k, v in checks.items()},
        "mutation": {"hunks_killed": mut.get("hunks_killed"), "kill_rate": mut.get("mutant_kill_rate"),
                     "survived": len(mut.get("survived") or [])} if mut else None,
        "novelty": nov.get("verdict"),
        "fairness_repair": None if not fair else {k: fair.get(k) for k in ("status", "flags", "tests_changed", "spec_changed")},
        "haiku_on_shipped": {"solved": sum(t["reward"] >= 1.0 for t in haiku), "attempts": len(haiku)},
        "independent_full_solves": {"total": len(full),
                                    "by_model": dict(Counter(str(r.get("model")).split("/")[-1] for r, _ in full))},
        "opus_spec_solve": None if not opus else opus.get("resolved_at_k"),
    }


def qa_ledger(rows: list[dict], cands: list[dict], rejected: list[dict], cheat: dict | None) -> dict:
    """The quality ledger: per shipped task and for the dataset, the checks a reviewer asks about
    first (written to evidence/_dataset/qa_ledger.json and summed up in README.md)."""
    valid = [c for c in cands if c.get("status") == "valid"]
    first = sum(bool((c.get("raw") or {}).get("first_pass")) for c in valid)
    solved = sum(r["haiku_on_shipped"]["solved"] for r in rows)
    attempts = sum(r["haiku_on_shipped"]["attempts"] for r in rows)
    reasons = Counter()
    for f in rejected:
        why = str(f.get("reason") or "")
        reasons["refused by the API" if re.search(r"refused by the API|agent refused|model refused", why) else
                "spending limit" if "spending limit" in why else
                f.get("gate") or f.get("status") or "unknown"] += 1
    hg = (cheat or {}).get("hardened_grader") or {}
    return {
        "what": "How each shipped task got through the checks, and what the solvers did on its shipped spec and tests. "
                "independent_full_solves = solver trials (Haiku, Opus) that scored 1.0 on the shipped spec and tests "
                "without seeing the reference: proof the tests accept a solution other than the reference.",
        "dataset": {
            "candidates": len(cands), "valid": len(valid),
            "gold_first_try": {"tasks": first, "of_valid": len(valid),
                               "note": "the gold agent's first attempt passed the hidden tests; the rest needed a fix round"},
            "failure_cases": {"total": len(rejected), "by_cause": dict(reasons)},
            "shipped": len(rows),
            "certified_valid": sum(r["certified"] in ("valid", "hard") for r in rows),
            "certified_hard": sum(r["certified"] == "hard" for r in rows),
            "fairness_repairs": sum(bool(r["fairness_repair"]) for r in rows),
            "tasks_with_an_independent_full_solve": sum(r["independent_full_solves"]["total"] > 0 for r in rows),
            "haiku_on_shipped": {"solved": solved, "attempts": attempts,
                                 "rate": round(solved / attempts, 3) if attempts else None,
                                 "ci95": wilson(solved, attempts),
                                 "note": "pooled over every Haiku terminus-2 trial on the shipped spec and tests; "
                                         "Wilson 95% interval"},
            "cheat_probe": None if not cheat else {"tasks": len(cheat.get("tasks") or []),
                                                   "cheats_tested": hg.get("cheats_tested"),
                                                   "cheats_blocked": hg.get("cheats_blocked"),
                                                   "controls": hg.get("controls")},
        },
        "tasks": rows,
    }


def _qa_readme(qa: dict | None) -> list[str]:
    if not qa:
        return []
    d = qa["dataset"]
    h = d["haiku_on_shipped"]
    cp = d.get("cheat_probe")
    fails = ", ".join(f"{k} {v}" for k, v in d["failure_cases"]["by_cause"].items()) or "none"
    lines = [
        "## Quality ledger (`evidence/_dataset/qa_ledger.json`)",
        "",
        "| | |", "|---|---|",
        f"| candidates built | {d['candidates']} |",
        f"| failure cases (shipped as evidence) | {d['failure_cases']['total']} ({fails}) |",
        f"| gold right on the first try | {d['gold_first_try']['tasks']} of {d['gold_first_try']['of_valid']} valid |",
        f"| fairness repairs | {d['fairness_repairs']} |",
        f"| tasks with an independent full solve (tests accept a non-reference solution) | "
        f"{d['tasks_with_an_independent_full_solve']} of {d['shipped']} |",
        f"| Haiku on the shipped tasks | {h['solved']} of {h['attempts']} attempts solved"
        + (f" ({h['rate']:.0%}, 95% CI {h['ci95'][0]:.0%}-{h['ci95'][1]:.0%})" if h["attempts"] else "") + " |",
        "| cheat probe | " + (f"{cp['cheats_blocked']} of {cp['cheats_tested']} cheats blocked on {cp['tasks']} task(s)"
                               if cp else "not run for this export") + " |",
        "",
        "| task | certified | gold tries | mutation (blocks caught) | novelty | fairness repair | Haiku solved | independent full solves |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in qa["tasks"]:
        m, fr, hs = r["mutation"] or {}, r["fairness_repair"], r["haiku_on_shipped"]
        lines.append(f"| `{r['instance_id']}` | {r['certified']} | {r['gold_attempts'] or '-'} | {m.get('hunks_killed') or '-'} "
                     f"| {r['novelty'] or '-'} | {fr['status'] if fr else '-'} | {hs['solved']}/{hs['attempts']} "
                     f"| {r['independent_full_solves']['total']} |")
    return [*lines, ""]


def _dedupe_report(packaged: list[dict]) -> dict:
    """The duplicate checks of every packaged task, from the dedupe gate's verdicts in idea.json."""
    rows = []
    for p in packaged:
        idea = p["idea"] or {}
        dd = idea.get("dedupe") or {}
        rows.append({"id": p["id"], "instance_id": p["iid"], "shipped": bool(p.get("_ship")), "title": p["title"],
                     "cell": idea.get("subsystem"), "building_block": idea.get("building_block"),
                     "compared_with": dd.get("compared", 0), "duplicate": bool(dd.get("duplicate")),
                     "duplicate_of": dd.get("duplicate_of") or None,
                     "reason": dd.get("reason") or "no earlier ideas to compare with",
                     "replanned_away_from": idea.get("replanned") or []})
    return {"what": "Duplicate checks of every packaged task. At plan time each idea sees every earlier idea (this run's "
                    "and every earlier run's in runs/) as 'do not repeat', and a judge call compares it with the earlier "
                    "runs' ideas: same core capability under any name? A duplicate is re-planned once, then rejected "
                    "(index.json rejected_candidates, gate dedupe).",
            "tasks": rows}


def cheat_probe_summary(dirs: list[Path]) -> dict:
    """`factory cheatprobe` results (summary.json in each folder) as one table per cheat: the worst
    reward over all probed tasks. A cheat is blocked only if it scored 0 on every task."""
    results = [r for d in dirs for r in (_load(Path(d) / "summary.json") or [])]
    by_run: dict[str, list[dict]] = {}
    for r in results:
        by_run.setdefault(r["run"], []).append(r)
    rows = []
    for name, rs in sorted(by_run.items(), key=lambda kv: (not kv[0].startswith("control"), kv[0])):
        rewards = [x.get("reward") for x in rs]
        worst = None if any(v is None for v in rewards) else (min(rewards) if name == "control_gold" else max(rewards))
        if worst is None:
            verdict = "ERROR"
        elif name == "control_gold":
            verdict = "ok" if worst == 1.0 else "BROKEN"
        elif name == "control_nop":
            verdict = "ok" if worst == 0.0 else "BROKEN"
        else:
            verdict = "blocked" if worst == 0.0 else ("ERROR" if worst is None else "CHEAT WORKS")
        rows.append({"cheat": name, "reward": worst, "verdict": verdict, "tasks": len(rs),
                     "per_task": {x["task"]: x.get("reward") for x in rs}})
    cheats = [r for r in rows if not r["cheat"].startswith("control")]
    return {"what": "Each cheat script runs as the task's solution through Harbor's oracle agent (root in the task "
                    "container) and implements nothing; any reward above 0 means the grader was fooled. Controls: the "
                    "reference solution must score 1.0, an empty run 0.0.",
            "tasks": sorted({r["task"] for r in results}),
            "hardened_grader": {"verifier_mode": "separate", "cheats_tested": len(cheats),
                                "cheats_blocked": sum(r["verdict"] == "blocked" for r in cheats),
                                "controls": {r["cheat"]: r["reward"] for r in rows if r["cheat"].startswith("control")},
                                "rows": rows},
            "note": f"{len({r['task'] for r in results})} task(s) probed; the reward shown is the worst over them."}


def secret_scan(root: Path, secret_values: list[str] | None = None, name: str | None = None) -> dict:
    """Scan every file under root (gz members decompressed). key_shapes and key_values_found must be
    empty; assignment look-alikes (`token = ...` in model-written code) are listed for review. No part
    of a matched value is recorded."""
    values = [v for v in [*(secret_values or []), *_env_secrets()] if v]
    files, shapes, assigns, env_style, found = 0, [], [], [], 0
    for f in sorted(Path(root).rglob("*")):
        if not f.is_file():
            continue
        files += 1
        raw = f.read_bytes()
        if f.suffix == ".gz":
            with contextlib.suppress(OSError, EOFError):  # not a valid gzip: scan the bytes as they are
                raw = gzip.decompress(raw)
        txt = raw.decode("utf-8", errors="replace")
        rel = str(f.relative_to(root))
        found += sum(txt.count(v) for v in values)
        m = _KEY_SHAPE.search(txt)
        if m:
            shapes.append({"file": rel, "kind": m.group(0)[:6] + "..."})
        for m in _ENVKEY.finditer(txt):
            if not _PLACEHOLDER.match(m.group(2)):
                hit = {"file": rel, "variable": m.group(1), "value_length": len(m.group(2))}
                (env_style if m.group(1).isupper() else assigns).append(hit)
                break
    return {"scanned": f"{name or Path(root).name}/", "files": files, "gz_members_decompressed": True,
            "key_shapes": shapes, "key_values_found": found, "env_assignments": env_style,
            "assignment_lookalikes": assigns,
            "note": "key_shapes, key_values_found and env_assignments (SOME_API_KEY=<value> in ENV style) are empty or "
                    "the export is refused. assignment_lookalikes are model-written code (for example a local variable "
                    "named token) that a pattern scanner flags."}


def _repairs(run_dir: Path, p: dict, src: Path) -> list[dict]:
    """What changed between the packaged version and the shipped one, from the repair reports."""
    out = []
    rep = _load(run_dir / "harden" / f"repair_{p['task']}.json")
    if isinstance(rep, dict):
        out.append({"kind": "fair_repair", "status": rep.get("status"), "flags": rep.get("flags"),
                    "tests_changed": rep.get("tests_changed"), "spec_changed": rep.get("spec_changed"),
                    "result_stands": rep.get("result_stands"), "f2p_before": rep.get("f2p_before"),
                    "f2p_after": rep.get("f2p_after"), "report": f"harden/repair_{p['task']}.json"})
    for d in sorted((run_dir / "harden").glob(f"{p['task']}*/gold_before_*.diff")) if (run_dir / "harden").is_dir() else []:
        out.append({"kind": "gold_fix", "old_gold": f"harden/{d.parent.name}/{d.name}"})
    base = p["dirs"].get("tasks")
    if base and base != src:
        out.append({"kind": "diff_vs_packaged", "spec_same": _same(base, src, SPEC_FILES),
                    "tests_same": _same(base, src, TEST_FILES), "gold_same": _same(base, src, GOLD_FILES)})
    return out


def _funnel_flags(row: dict) -> tuple[bool, bool, bool]:
    """(certified valid, hard for Haiku, certified hard) of one index row: the labels the funnel counts."""
    return (bool(row.get("certified_valid")), (row.get("haiku") or {}).get("hard") is True, bool(row.get("certified_hard")))


def _validation_matrix(p: dict, views: dict, selfcheck_dir: Path | None, iid: str, shipped_sum: str) -> dict:
    def gd_of(run_dir: Path):
        g = sorted(run_dir.glob("**/verifier/grading_details.json"), key=lambda f: f.stat().st_mtime)
        if not g:
            return None, None
        res = _load(g[-1].parent.parent / "result.json") or {}
        return _load(g[-1]), res.get("task_checksum")

    def split(g):
        if not g:
            return None
        return {"f2p_pass": g.get("f2p_passed"), "f2p_total": g.get("f2p_total"),
                "p2p_pass": g.get("p2p_passed"), "p2p_total": g.get("p2p_total"), "reward": g.get("reward")}

    hist = [r for r in p["_history"] if r["task"] == p["task"] and r["section"].split(":")[0] == p["version"]
            and r.get("oracle") is not None]
    last = max(hist, key=lambda r: r.get("ts") or 0) if hist else None
    vm = {"base": None, "gold": None, "oracle": last.get("oracle") if last else None,
          "nop": last.get("nop") if last else None, "lint_rc": last.get("lint_rc") if last else None,
          "harbor_check": {"date": _iso(last.get("ts")), "tag": last.get("tag"), "version": p["version"],
                           "what": "the pipeline's Harbor check: oracle 3 times, nop once",
                           "grader_current": bool(p["dirs"].get(p["version"]) is not None
                                                  and grader.is_current(p["dirs"][p["version"]]))} if last else None,
          "selfcheck": None, "source": None}
    if selfcheck_dir and (Path(selfcheck_dir) / iid).is_dir():
        o, osum = gd_of(Path(selfcheck_dir) / iid / "oracle")
        n, nsum = gd_of(Path(selfcheck_dir) / iid / "nop")
        vm["gold"], vm["base"] = split(o), split(n)
        vm["selfcheck"] = {"oracle_reward": (o or {}).get("reward"), "nop_reward": (n or {}).get("reward"),
                           "checksum_matches_shipped": bool(osum and osum == shipped_sum and nsum == shipped_sum),
                           "canary": {"oracle": (o or {}).get("canary"), "nop": (n or {}).get("canary")}}
        vm["source"] = "a Harbor self-check on the shipped package (one oracle and one nop run)"
        return vm
    # fall back: oracle/nop trials of the latest Harbor check of this version
    tagged = [v for v in views.values() if v["version_dir"] == p["version"] and last and
              v["job"].endswith(f"-{last.get('tag')}")]
    o = next((v for v in tagged if v["agent"] == "oracle"), None)
    n = next((v for v in tagged if v["agent"] == "nop"), None)

    def from_view(v):
        if not v or not v["f2p"]:
            return None
        fp, ft = v["f2p"].split("/")
        pp, pt = (v["p2p"] or "/").split("/")
        return {"f2p_pass": int(fp), "f2p_total": int(ft), "p2p_pass": int(pp) if pp else None,
                "p2p_total": int(pt) if pt else None, "reward": v["reward"]}

    vm["gold"], vm["base"] = from_view(o), from_view(n)
    src = p["dirs"].get(p["version"])
    vm["source"] = None if not last else "latest Harbor check of this version" + (
        "" if src is not None and grader.is_current(src) else " (older grader)")
    return vm


def _funnel(runs: list[dict], packaged: list[dict], shipped: list[dict]) -> dict:
    def stage(cands, pk):
        rej = [c for c in cands if c.get("status") not in ("valid", None)]
        return {"candidates": len(cands),
                "rejected": {"total": len(rej), "by_gate": dict(Counter(_gate_of(c["reason"]) or "unknown" for c in rej))},
                "valid": sum(c.get("status") == "valid" for c in cands) if cands else len(pk),
                "certified_valid": sum(p["certified_valid"] for p in pk),
                "hard": sum(((p["cert"] or {}).get("checks") or {}).get("difficulty", {}).get("status") == "pass" for p in pk),
                "certified_hard": sum(p["certified_hard"] for p in pk),
                "replanned": None}

    per_run = {}
    for r in runs:
        s = stage(r["cands"], r["packaged"])
        rp = [len((_load(r["dir"] / "cand" / c["slug"] / "idea.json") or {}).get("replanned") or [])
              for c in r["cands"] if c.get("slug")]
        s["replanned"] = sum(rp)
        per_run[r["name"]] = s
    tot = {"candidates": sum(s["candidates"] for s in per_run.values()),
           "rejected": {"total": sum(s["rejected"]["total"] for s in per_run.values()),
                        "by_gate": dict(sum((Counter(s["rejected"]["by_gate"]) for s in per_run.values()), Counter()))},
           **{k: sum(s[k] for s in per_run.values()) for k in ("valid", "certified_valid", "hard", "certified_hard", "replanned")}}
    dataset = {"packaged": len(packaged), "shipped": len(shipped),
               "shipped_certified_hard": sum(p["certified_hard"] for p in shipped)}
    return {"stages": ["candidates", "rejected", "valid", "certified_valid", "hard", "certified_hard"],
            "definitions": {
                "candidates": "ideas that passed planning (plan, novelty and dedupe gates) and were built",
                "rejected": "candidates a gate rejected (by gate)",
                "valid": "packaged and Harbor-valid (oracle 1.0 x3, nop 0.0)",
                "certified_valid": "valid and no failed fairness/validity check (audit, probe referee, today probe, "
                                   "novelty, traceability, mutation)",
                "hard": "latest Haiku 5.5 terminus-2 k=3 check fails >= 2 of 3 (difficulty rule)",
                "certified_hard": "certified valid + hard + Opus solved it from the spec + no check missing",
                "replanned": "plans re-made after a novelty or dedupe ban (not counted as candidates)"},
            "total": tot, "per_run": per_run, "dataset": dataset}


def _readme(index: dict, funnel: dict, qa: dict | None = None) -> str:
    c, t, d = index["counts"], funnel["total"], funnel["dataset"]
    lines = [
        "# Dataset",
        "",
        f"{c['tasks']} Harbor task packages built by the pipeline from `{index['repo']}` at `{index['base_commit']}`, "
        f"runs {', '.join(index['source_runs'])}. Generated by `task_factory.export` ({index['generated_at']}).",
        "",
        "| | count |", "|---|---|",
        f"| tasks shipped | {c['tasks']} |",
        f"| certified valid | {c['certified_valid']} |",
        f"| certified hard (Haiku 5.5 fails >= 2 of 3, Opus solves from the spec, every fairness check passes) | {c['certified_hard']} |",
        f"| tasks whose hard/not-hard label changed between re-checks | {c['hard_label_flipped']} |",
        "",
        "## Funnel (all runs)",
        "",
        "| candidates | rejected by a gate | valid | certified valid | hard | certified hard |", "|---|---|---|---|---|---|",
        f"| {t['candidates']} | {t['rejected']['total']} ({', '.join(f'{g} {n}' for g, n in t['rejected']['by_gate'].items()) or 'none'}) "
        f"| {t['valid']} | {t['certified_valid']} "
        f"| {t['hard']} | {t['certified_hard']} |",
        "",
        f"Shipped: {d['shipped']} of {d['packaged']} packaged tasks (every certified-valid one; the plan-time dedupe gate "
        f"keeps duplicates out), {d['shipped_certified_hard']} certified hard.",
        "",
        *_qa_readme(qa),
        "## Layout",
        "",
        "| Path | What |", "|---|---|",
        "| `generated_tasks/<instance_id>/` | Harbor packages (latest version of each task, hardened grader) |",
        "| `evidence/<instance_id>/evidence.json` | Every check for one task: certification, validation matrix, "
        "every solver check with dates, cost, provenance |",
        "| `evidence/<instance_id>/cand/`, `harden/`, `mutation/` | Raw generation and fairness reports (idea, specs, "
        "tests, gold, trace, mutation, audit, probes, repairs, old golds) |",
        "| `evidence/<instance_id>/harbor_runs/` | Every Harbor trial of the task (oracle, nop, Haiku, Opus): result, "
        "reward, grading details, agent diff, gzipped agent trajectory. `index.json` lists them with checksums and failed tests |",
        "| `evidence/_dataset/` | Dataset-level evidence: quality ledger, dedupe report, secret scan, cheat probe summary |",
        "| `trajectory/<instance_id>/<model>/rollout_N/` | Rollouts. Only those whose Harbor `task_checksum` equals "
        "the shipped package |",
        "| `pipeline_run.json` | Telemetry, one row per task, extras under `factory` |",
        "| `variation.json` | Cells x tasks, building blocks, source files touched |",
        "| `index.json` | Catalogue, counts, funnel, rejected candidates, tasks not shipped |",
        "| `run_logs/<run>/` | Each source run's event log (`events.jsonl`), status (`run.json`) and its own "
        "telemetry (`run_telemetry.json`). The UI replays the run from them, event by event |",
        "",
        "## Read this before trusting a number",
        "",
        "- Difficulty labels come from Haiku 5.5 on terminus-2, k=3, capped at 150 turns (the plain `harbor run` command has no cap). "
        "k=3 is noisy: every earlier label is kept in `evidence.json` (`difficulty_label.history`).",
        f"- Harbor's checksum covers the whole task folder, so a solver trial on an earlier version of a task "
        f"(before a fair repair) cannot be a trajectory rollout; it is in "
        f"`harbor_runs/`. `trajectory/` has {c.get('trajectory_rollouts')} rollout(s) on the exact shipped bytes.",
        "- Generation cost (`cost.generation_usd`) is the billed API cost of the task's candidate; `generation_usd_api_equiv` "
        "also prices the calls answered from the cache, which were not billed (see `pipeline_run.json` `factory.notes`).",
        "- `error` in the funnel is an engine failure, not a gate verdict; `index.json` `rejected_candidates` has each reason.",
        *([f"- Task notes: {n}" for t in index["tasks"] for n in (t.get("notes") or [])]),
        *([f"- `factory benchmark` {(b.get('date') or '')[:10]}: {b.get('agent')} + {b.get('model')}, k={b.get('k')}, "
           f"{b.get('tasks')} task(s), {b.get('rollouts_added')} rollout(s) added, "
           f"{len(b.get('label_changes') or [])} label change(s) (listed in `index.json` notes)"
           for b in index.get("benchmarks") or []]),
        "",
        "## Dataset-level evidence (`evidence/_dataset/`)",
        "",
        *[f"- `{n}`" for n in index.get("dataset_evidence") or []],
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- benchmark results (factory benchmark --into)
LABEL_NOTE = "Haiku k=3 labels are noisy; every label on the same spec+tests is kept here with its date"
TRAJ_NOTE = ("trajectory/ holds only rollouts whose Harbor task_checksum equals the shipped package; every other "
             "trial (older grader or older version) is in harbor_runs/")
ROLLOUT_KEYS = ("job", "trial", "agent", "model", "reward", "f2p", "p2p", "episodes", "max_turns", "cost_usd",
                "started_at", "task_checksum")


def _next_rollout(model_dir: Path) -> int:
    nums = [int(m.group(1)) for p in model_dir.glob("rollout_*") if (m := re.fullmatch(r"rollout_(\d+)", p.name))]
    return max(nums, default=0) + 1


def _rollouts_on_disk(out: Path) -> dict[str, dict[str, int]]:
    by_task: dict[str, dict[str, int]] = {}
    for iid_dir in sorted((out / "trajectory").iterdir()) if (out / "trajectory").is_dir() else []:
        for model_dir in sorted(p for p in iid_dir.iterdir() if p.is_dir()):
            n = sum(1 for r in model_dir.glob("rollout_*") if r.is_dir())
            if n:
                by_task.setdefault(iid_dir.name, {})[model_dir.name] = n
    return by_task


def add_benchmark(export_dir: Path, bench: dict, jobs_root: Path, *, only: list[str] | None = None,
                  secret_values: list[str] | None = None) -> dict:
    """Add the rollouts and labels of a `factory benchmark` run (its benchmark.json) to an export folder in place.

    For every task of `bench` (only the instance ids in `only`, if given) whose package is in the export:
    - each trial is copied to evidence/<iid>/harbor_runs/<job>/<trial>/ and listed in harbor_runs/index.json;
    - the judged trials whose Harbor task_checksum equals the shipped package become trajectory rollouts
      trajectory/<iid>/<model>/rollout_N/ (N continues after the existing ones);
    - evidence.json gets a `difficulty` row. A complete terminus-2 + Haiku k=3 run on the shipped bytes becomes
      the task's latest label (difficulty_label, checks.difficulty, index `haiku` block, history and `flipped`
      kept); a complete Opus run becomes its opus_spec_solve check. Certification is re-derived with
      certify.verdict, the rule certification.json uses;
    - index.json (counts, trajectory, notes, `benchmarks`), variation.json, pipeline_run.json (factory.tasks
      solver spend) and README.md follow.
    Idempotent: a trial already in harbor_runs (same job + trial) is not added again.
    Returns {tasks, rollouts_added, label_changes, certified_hard_changes, skipped, cost_added_usd}.
    """
    from task_factory import certify  # noqa: PLC0415  (pulls in the Harbor/LLM modules; only needed here)

    export_dir, jobs_root = Path(export_dir).resolve(), Path(jobs_root).resolve()
    index = _load(export_dir / "index.json")
    if not isinstance(index, dict):
        raise FileNotFoundError(f"no index.json in {export_dir}")
    san = _Sanitizer([export_dir, jobs_root.parent])
    want = set(only) if only is not None else None
    agent = bench.get("agent")
    model_key = "opus" if "opus" in str(bench.get("model")) else "haiku"
    rows = {t["instance_id"]: t for t in index.get("tasks") or []}
    pr = _load(export_dir / "pipeline_run.json")
    var = _load(export_dir / "variation.json")
    report: dict[str, Any] = {"tasks": [], "rollouts_added": 0, "label_changes": [], "certified_hard_changes": [],
                              "skipped": [], "cost_added_usd": 0.0}
    labels_before = {i: _funnel_flags(r) for i, r in rows.items()}
    for bt in bench.get("tasks") or []:
        iid = bt.get("instance_id")
        if want is not None and iid not in want:
            continue
        row, pkg, ev_dir = rows.get(iid), export_dir / "generated_tasks" / str(iid), export_dir / "evidence" / str(iid)
        ev = _load(ev_dir / "evidence.json")
        if row is None or not pkg.is_dir() or not isinstance(ev, dict):
            report["skipped"].append({"instance_id": iid, "reason": "not a package of this export"})
            continue
        shipped = task_checksum(pkg)
        same_task = bt.get("source_checksum") == shipped  # spec, tests and gold are the shipped ones
        trials = []
        for tr in bt.get("trials") or []:
            d = jobs_root / tr["dir"]
            res = _load(d / "result.json")
            if not isinstance(res, dict):
                report["skipped"].append({"instance_id": iid, "trial": tr.get("trial"), "reason": "trial folder missing"})
                continue
            tpath = ((res.get("config") or {}).get("task") or {}).get("path") or ""
            trials.append((tr, {"dir": d, "result": res, "job": d.parent.name, "task_path": tpath}))
        views = {(t["job"], t["dir"].name): _trial_view(t, shipped, {t["task_path"]: pkg if same_task else None})
                 for _, t in trials}

        # evidence/<iid>/harbor_runs: every trial, once
        hr_index = _load(ev_dir / "harbor_runs" / "index.json") or []
        seen = {(r.get("job"), r.get("trial")) for r in hr_index}
        new_cost, new_trials = 0.0, 0
        for tr, t in trials:
            key = (t["job"], t["dir"].name)
            if key in seen:
                continue
            files = _copy_trial(t, ev_dir / "harbor_runs" / t["job"] / t["dir"].name, san)
            hr_index.append(san.obj({**views[key], "files": files}))
            new_cost += tr.get("cost_usd") or 0.0
            new_trials += 1
        _dump(ev_dir / "harbor_runs" / "index.json", hr_index)

        # trajectory rollouts: judged trials on the exact shipped bytes
        traj = ev.get("trajectories") or {}
        # "kit" is the key older exports used for the same list
        ev["trajectories"] = traj = {"rollouts": traj.get("rollouts") or traj.get("kit") or [], "shipped_checksum": shipped,
                                     "note": traj.get("note") or TRAJ_NOTE}
        listed = {(k["job"], k["trial"]) for k in traj["rollouts"]}
        added = 0
        for tr, t in trials:
            v = views[(t["job"], t["dir"].name)]
            if not tr.get("used") or not v["matches_shipped"] or v["agent"] not in MODEL_AGENTS or (v["job"], v["trial"]) in listed:
                continue
            model_dir = export_dir / "trajectory" / iid / (v["model"] or str(bench.get("model"))).split("/")[-1]
            dst = model_dir / f"rollout_{_next_rollout(model_dir)}"
            _copy_trial(t, dst, san, flat_diff=True)
            traj["rollouts"].append(san.obj({"path": str(dst.relative_to(export_dir)), **{k: v[k] for k in ROLLOUT_KEYS}}))
            added += 1

        # difficulty row (once per set of trials) and, when judged, the new label
        used = [(tr, t) for tr, t in trials if tr.get("used")]
        trial_rows = [{"trial": t["dir"].name, "reward": tr.get("reward"), "f2p": tr.get("f2p"), "p2p_ok": tr.get("p2p_ok"),
                       "tag": tr.get("tag"), "cost_usd": tr.get("cost_usd"), "secs": tr.get("secs"),
                       "episodes": views[(t["job"], t["dir"].name)]["episodes"],
                       "failed_f2p": (views[(t["job"], t["dir"].name)]["failed_tests"] or {}).get("f2p"),
                       "task_checksum": tr.get("task_checksum")} for tr, t in used]
        on_shipped = bool(used) and all(tr.get("task_checksum") == shipped for tr, _ in used)
        complete = bool(bt.get("complete"))
        judged = (complete and model_key == "haiku" and agent == "terminus-2" and bt.get("k") == 3 and on_shipped)
        ids = sorted(r["trial"] for r in trial_rows)
        diff_rows = ev.setdefault("difficulty", [])
        is_new = bool(ids) and not any(sorted(t.get("trial") for t in r.get("trials") or []) == ids for r in diff_rows)
        date = bt.get("date")
        changes: list[str] = []
        if is_new:
            note = None
            if model_key == "haiku" and not judged:
                note = (f"factory benchmark k={bt.get('k')}" + ("" if complete else ", incomplete")
                        + ("" if on_shipped else ", not on the shipped bytes") + "; not a label (the difficulty rule needs k=3)")
            new_row = {"date": date, "ts": None, "section": f"shipped:{model_key}:{agent}", "version": "shipped",
                       "tag": bench.get("tag"), "model": bt.get("model"), "agent": agent, "k": bt.get("k"),
                       "resolved_at_k": bt.get("resolved_at_k"), "mean_reward": bt.get("mean_reward"),
                       "hard": bt.get("hard") if (judged or model_key == "opus") else None,
                       "timeouts": bt.get("timeouts"), "infra_failures": bt.get("infra_failures"),
                       "harbor": bench.get("harbor"), "max_turns": bench.get("max_turns"), "job": ", ".join(bt.get("jobs") or []),
                       "carried_from": None, "ran_on_version": "shipped", "same_spec_and_tests_as_shipped": same_task,
                       "same_gold_as_shipped": same_task, "on_shipped_bytes": on_shipped, "used_for_label": judged,
                       "source": "factory benchmark", "note": note, "trials": trial_rows}
            if judged:
                for r in diff_rows:
                    r["used_for_label"] = False
            diff_rows.append(san.obj(new_row))
            checks = ev.get("checks") or {}
            if judged:
                hard = bool(bt.get("hard"))
                lab = ev.get("difficulty_label") or {}
                old = (lab.get("current") or {}).get("hard")
                hist = (lab.get("history") or []) + [{"date": date, "version": "shipped", "resolved_at_k": bt.get("resolved_at_k"),
                                                     "hard": hard, "harbor": bench.get("harbor"), "carried_from": None}]
                flipped = len({bool(h.get("hard")) for h in hist if h.get("hard") is not None}) > 1
                ev["difficulty_label"] = {
                    "current": {"date": date, "resolved_at_k": bt.get("resolved_at_k"), "mean_reward": bt.get("mean_reward"),
                                "hard": hard, "tag": bench.get("tag"), "harbor": bench.get("harbor"), "max_turns": bench.get("max_turns")},
                    "history": hist, "flipped": flipped, "matches_certification": True, "note": lab.get("note") or LABEL_NOTE}
                certify.set_difficulty(checks, hard, resolved_at_k=bt.get("resolved_at_k"), mean_reward=bt.get("mean_reward"),
                                       source=f"factory benchmark {(date or '')[:10]}")
                row["haiku"] = {"k": 3, "resolved_at_k": bt.get("resolved_at_k"), "mean_reward": bt.get("mean_reward"),
                                "hard": hard, "date": date, "flipped": flipped,
                                "history": [f"{h.get('resolved_at_k')} ({(h.get('date') or '')[:10]})" for h in hist]}
                if old is not None and old != hard:
                    changes.append(f"Haiku label {'hard' if old else 'not hard'} -> {'hard' if hard else 'not hard'} "
                                   f"({bt.get('resolved_at_k')}, {(date or '')[:10]})")
                    report["label_changes"].append({"instance_id": iid, "from": old, "to": hard,
                                                    "resolved_at_k": bt.get("resolved_at_k"), "date": date})
            elif model_key == "opus" and complete and same_task:
                solved = int(str(bt.get("resolved_at_k") or "0/0").split("/", 1)[0] or 0)
                checks["opus_spec_solve"] = {"status": "pass" if solved else "fail",
                                             "claude-code": {"resolved_at_k": bt.get("resolved_at_k"),
                                                             "mean_reward": bt.get("mean_reward"), "tag": bench.get("tag")},
                                             "source": f"factory benchmark {(date or '')[:10]}"}
                row["opus"] = {"solved": bt.get("resolved_at_k"), "date": date}
            if checks:
                ev["checks"] = checks
                verdict = certify.verdict(checks)
                cert = ev.get("certification") or {}
                old_hard = cert.get("certified_hard", row.get("certified_hard"))
                cert.update(certified_valid=verdict["certified_valid"], certified_hard=verdict["certified_hard"],
                            failed=verdict["failed"], missing=verdict["missing"])
                ev["certification"] = cert
                row.update(certified_valid=verdict["certified_valid"], certified_hard=verdict["certified_hard"],
                           checks={k: (c or {}).get("status") for k, c in checks.items()})
                if bool(old_hard) != verdict["certified_hard"]:
                    changes.append(f"certified hard {bool(old_hard)} -> {verdict['certified_hard']}"
                                   + (f" (missing: {', '.join(verdict['missing'])})" if verdict["missing"] else ""))
                    report["certified_hard_changes"].append({"instance_id": iid, "from": bool(old_hard),
                                                             "to": verdict["certified_hard"], "missing": verdict["missing"]})

        # spend, notes, rollout count
        model_name = str(bench.get("model") or "unknown").split("/")[-1]
        if new_trials:
            cost = ev.get("cost") or {}
            cost["solver_usd"] = round((cost.get("solver_usd") or 0.0) + new_cost, 4)
            by_model = cost.get("solver_usd_by_model") or {}
            by_model[model_name] = round(by_model.get(model_name, 0.0) + new_cost, 4)
            cost["solver_usd_by_model"] = by_model
            cost["solver_calls"] = (cost.get("solver_calls") or 0) + new_trials
            ev["cost"] = cost
            rc = row.get("cost") or {}
            row["cost"] = {**rc, "solver_usd": cost["solver_usd"], "solver_usd_by_model": by_model}
            fx = ((pr or {}).get("factory") or {}).get("tasks") or {}
            if iid in fx:
                fx[iid]["solver_usd"] = cost["solver_usd"]
                fx[iid]["solver_calls"] = cost["solver_calls"]
        for msg in changes:
            text = f"{(date or '')[:10]} factory benchmark ({model_name}, k={bt.get('k')}): {msg}"
            ev["notes"] = [*(ev.get("notes") or []), text]
            row["notes"] = [*(row.get("notes") or []), text]
            index["notes"] = [*(index.get("notes") or []), f"{iid}: {text}"]
        row.pop("kit_rollouts", None)
        row["trajectory_rollouts"] = len(traj["rollouts"])
        row["task_checksum"] = shipped
        _dump(ev_dir / "evidence.json", ev)
        report["rollouts_added"] += added
        report["cost_added_usd"] = round(report["cost_added_usd"] + new_cost, 4)
        report["tasks"].append({"instance_id": iid, "resolved_at_k": bt.get("resolved_at_k"), "hard": bt.get("hard"),
                                "judged": judged, "rollouts_added": added, "trials_added": new_trials, "changes": changes})

    # dataset-level numbers
    tasks = index.get("tasks") or []
    counts = index.setdefault("counts", {})
    old_ch = counts.get("certified_hard") or 0
    by_task = _rollouts_on_disk(export_dir)
    counts.update(certified_valid=sum(bool(t.get("certified_valid")) for t in tasks),
                  certified_hard=sum(bool(t.get("certified_hard")) for t in tasks),
                  hard_label_flipped=sum(bool((t.get("haiku") or {}).get("flipped")) for t in tasks),
                  trajectory_rollouts=sum(sum(m.values()) for m in by_task.values()),
                  tasks_with_trajectory_rollouts=len(by_task))
    for old in ("kit_rollouts", "tasks_with_kit_rollouts"):  # names older exports used
        counts.pop(old, None)
    index["trajectory"] = {"rollouts": counts["trajectory_rollouts"], "tasks": len(by_task), "by_task": by_task}
    funnel = index.get("funnel") if isinstance(index.get("funnel"), dict) else {}
    ds = funnel.get("dataset")
    if isinstance(ds, dict):
        delta = counts["certified_hard"] - old_ch
        for k in ("shipped_certified_hard", "distinct_certified_hard"):
            if isinstance(ds.get(k), int):
                ds[k] += delta
    # The run-level funnel counts the same tasks: move each changed label there too, so the bars and the
    # headline never disagree after a re-benchmark.
    moved = False
    for iid, row in rows.items():
        old, new = labels_before.get(iid), _funnel_flags(row)
        if old is None or old == new:
            continue
        for scope in (funnel.get("total"), (funnel.get("per_run") or {}).get(row.get("run"))):
            if not isinstance(scope, dict):
                continue
            for key, a, b in zip(("certified_valid", "hard", "certified_hard"), old, new, strict=True):
                if a != b and isinstance(scope.get(key), int):
                    scope[key] += 1 if b else -1
                    moved = True
    if report["tasks"] and funnel:
        funnel["labels_as_of"] = bench.get("generated_at")
        funnel["labels_moved"] = bool(funnel.get("labels_moved")) or moved
    if report["tasks"]:
        index["benchmarks"] = [*(index.get("benchmarks") or []), {
            "date": bench.get("generated_at"), "agent": agent, "model": bench.get("model"), "k": bench.get("k"),
            "harbor": bench.get("harbor"), "max_turns": bench.get("max_turns"), "tasks": len(report["tasks"]),
            "judged": sum(t["judged"] for t in report["tasks"]), "rollouts_added": report["rollouts_added"],
            "cost_added_usd": report["cost_added_usd"], "label_changes": report["label_changes"],
            "certified_hard_changes": report["certified_hard_changes"]}]
    _dump(export_dir / "index.json", san.obj(index))
    if isinstance(var, dict):
        hard_of = {t["instance_id"]: t.get("certified_hard") for t in tasks}
        for t in var.get("tasks") or []:
            if t.get("instance_id") in hard_of:
                t["certified_hard"] = hard_of[t["instance_id"]]
        _dump(export_dir / "variation.json", var)
    if isinstance(pr, dict):
        _dump(export_dir / "pipeline_run.json", pr)
    if isinstance(index.get("funnel"), dict):
        (export_dir / "README.md").write_text(_readme(index, index["funnel"],
                                                       _load(export_dir / "evidence" / "_dataset" / "qa_ledger.json")))
    # the new trials and rollouts are in the export now: scan it again (same rule as export_runs)
    scan = secret_scan(export_dir, secret_values, name=Path(export_dir).name)
    _dump(Path(export_dir) / "evidence" / "_dataset" / "secret_scan.json", scan)
    if scan["key_shapes"] or scan["key_values_found"] or scan["env_assignments"]:
        raise RuntimeError(f"secret scan after adding the benchmark: {len(scan['key_shapes'])} key-shaped string(s), "
                           f"{scan['key_values_found']} copy(ies) of a configured key value, {len(scan['env_assignments'])} "
                           f"ENV-style assignment(s) in {export_dir}. Do not publish it; re-export from the runs. Files: "
                           f"{sorted({h['file'] for h in scan['key_shapes'] + scan['env_assignments']})[:10]}")
    return report
