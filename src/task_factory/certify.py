"""Certification block per task: every validity / fairness / difficulty check, from evidence files
already on disk (no LLM, no Docker). Each check: pass | warn | fail | missing, plus two labels that
are not verdicts: difficulty `not_hard` (judged, Haiku solved it) and `skipped` (a hard-only check on
a task that is not hard, which is by design and not a gap).

certified_valid = the Harbor check (valid) passed + no check failed among novelty, traceability, audit,
                  probe, today, mutation
certified_hard  = certified_valid + hard by the difficulty rule (k=3, fails >= 2 of 3) + Opus solved it from the spec
                  (+ no check missing)
"""
from __future__ import annotations

import json
from pathlib import Path

from task_factory import difficulty

FAIR_KEYS = ("valid", "novelty", "traceability", "audit", "probe_referee", "today_probe", "mutation")
HARD_ONLY = ("audit", "probe_referee", "today_probe", "opus_spec_solve")  # run only on tasks that are hard
SKIP_REASON = "runs only on tasks that are hard by the difficulty rule"


def set_difficulty(checks: dict, hard: bool | None, **detail) -> None:
    """Set the difficulty check (hard: True -> pass, False -> not_hard, None -> missing: never judged)
    and keep the hard-only checks consistent: without evidence they are `skipped` on a task that is
    not hard and `missing` on one that is (or is not judged yet)."""
    detail = {k: v for k, v in detail.items() if v is not None}
    status = "missing" if hard is None else ("pass" if hard else "not_hard")
    checks["difficulty"] = {"status": status, **detail, "rule": "k=3, fails >= 2 of 3"} if detail or hard is not None \
        else {"status": "missing"}
    for k in HARD_ONLY:
        if (checks.get(k) or {}).get("status") in (None, "missing", "skipped"):
            checks[k] = {"status": "skipped", "reason": SKIP_REASON} if hard is False else {"status": "missing"}


def _load(p: Path) -> dict | None:
    return json.loads(p.read_text()) if p.exists() else None


def _cand_dir(run: Path, task: str) -> Path:
    for d in sorted((run / "cand").glob("*"), key=lambda p: -len(p.name)):
        if task.endswith("-" + d.name):
            return d
    return run / "cand" / "_missing_"


def certify_task(run: Path, name: str, hard_entry: dict, sections: dict) -> dict:
    version = hard_entry.get("final", "tasks")
    cand = _cand_dir(run, name)
    c: dict = {}

    # valid: the latest Harbor check (lint, oracle x3, nop) of the final version
    rows = [sections.get(f"{version}:haiku:terminus-2", {}).get(name), sections.get(f"{version}:check:harbor", {}).get(name)]
    rows = [r for r in rows if r]
    last = max(rows, key=lambda r: r.get("ts", 0)) if rows else None
    c["valid"] = {"status": "missing"} if not last else {
        "status": "pass" if last.get("harbor_valid") else "fail",
        "lint_rc": last.get("lint_rc"), "oracle": last.get("oracle"), "nop": last.get("nop"), "tag": last.get("tag")}

    idea = _load(cand / "idea.json") or {}
    nv = idea.get("novelty")
    c["novelty"] = {"status": "missing"} if not nv else {
        "status": "fail" if nv.get("reject") else "pass", "verdict": nv["verdict"], "disclosure": nv.get("disclosure")}

    tr = _load(cand / "trace.json")
    if tr is None:
        c["traceability"] = {"status": "missing"}
    else:
        still = tr.get("still_untraceable")
        last_un = (tr.get("rounds") or [{}])[-1].get("untraceable")
        ok = (not still) and (still is not None or last_un == 0)
        c["traceability"] = {"status": "pass" if ok else "fail", "rounds": tr.get("rounds")}
        rr = (_load(run / "harden" / f"{name}@repaired" / "audit_report.json") or {}).get("repair") or {}
        if version == "repaired" and "trace_untraceable" in rr:  # repaired tests were traced again
            c["traceability"] = {"status": "fail" if rr["trace_untraceable"] else "pass",
                                 "untraceable": len(rr["trace_untraceable"]), "note": "re-traced after repair"}

    mut = (_load(run / f"mutation_{version}.json") or {}).get(name) or _load(cand / "mutation.json")
    if not mut or "hunks" not in mut:
        c["mutation"] = {"status": "missing"}
    else:
        h = mut["hunks"]
        c["mutation"] = {"status": "pass" if mut["ok"] else "warn", "hunks_killed": f"{h['killed']}/{h['total']}",
                         "cosmetic": h["cosmetic"], "survived": [f"{s['file']}#{s['idx']}: {s['preview']}" for s in h["survived"]],
                         "mutant_kill_rate": mut["mutants"]["kill_rate"],
                         "solver_mutants_killed": (mut.get("solver_mutants") or {}).get("killed")}

    hname = f"{name}@{version}" if version == "repaired" else name
    hr = _load(run / "harden" / hname / "audit_report.json")
    if hr is None:
        c["audit"] = c["probe_referee"] = {"status": "missing"}
    else:
        decisions = [d["verdict"] for d in hr.get("audit", [])]
        c["audit"] = {"status": "fail" if hr.get("error", "").startswith(("gold cannot", "audit:")) else "pass",
                      "decisions": {k: decisions.count(k) for k in set(decisions)}}
        c["probe_referee"] = {"status": "fail" if hr.get("fairness_flags") else "pass",
                              "scenarios": hr.get("scenarios"), "differing": hr.get("differing"),
                              "verdicts": hr.get("verdict_counts"), "referee": "blind"}
    today = (hr or {}).get("today_probe")
    c["today_probe"] = {"status": "missing"} if not today else (
        {"status": "fail", "error": today["error"]} if today.get("error") else
        {"status": "fail" if today["flags"] else "pass", "scenarios": today["scenarios"],
         "differing": today["differing"], "flags": today["flags"]})

    opus = hard_entry.get("opus")
    c["opus_spec_solve"] = {"status": "missing"} if not opus else {
        "status": "pass" if hard_entry.get("opus_solved") else "fail", **opus}
    fin = hard_entry.get(version, {})
    if not fin.get("resolved_at_k"):
        hard = None  # never judged
    elif hard_entry.get("hard"):
        hard = True
    else:  # "not hard" only from a complete check: infra failures leave it undecided
        hard = None if fin.get("infra_failures") else False
    set_difficulty(c, hard, resolved_at_k=fin.get("resolved_at_k"), mean_reward=fin.get("mean_reward"),
                   note=f"inconclusive: {fin['infra_failures']} infrastructure failure(s)"
                   if hard is None and fin.get("infra_failures") else None)

    return {"version": version, "checks": c, **verdict(c)}


def verdict(checks: dict) -> dict:
    """The certification rule on one checks block: {failed, missing, certified_valid, certified_hard}.
    Shared with export.add_benchmark, which re-applies it after a new difficulty label."""
    def status(k: str) -> str | None:
        return (checks.get(k) or {}).get("status")

    fair_fail = [k for k in FAIR_KEYS if status(k) == "fail"]
    missing = [k for k, v in checks.items() if (v or {}).get("status") == "missing"]
    # valid must be proven, not just not failed: a task whose Harbor check never ran (run aborted,
    # --no-harbor-check) is not certified
    ok = not fair_fail and status("valid") == "pass"
    return {"failed": fair_fail, "missing": missing, "certified_valid": ok,
            "certified_hard": ok and not missing and status("difficulty") == "pass"
            and status("opus_spec_solve") == "pass"}


def certify_one(run: Path, name: str) -> dict:
    """One task's block, exactly as certify_run would give it: used right after a candidate's checks
    end, so its row in the live view is certified without waiting for the rest of the run. Nothing
    of this task changes after its checks, so the run-end certify_run gives the same block."""
    sections: dict = {}
    for r in difficulty.history(run):
        if r.get("section") and r.get("task") == name:
            sections.setdefault(r["section"], {})[name] = r
    entry = difficulty.hard_summary(sections)["tasks"].get(name) or {
        "final": "repaired" if (run / "repaired" / name).exists() else "tasks", "hard": False}
    return certify_task(run, name, entry, sections)


def certify_run(run: Path, task_names: list[str] | None = None) -> dict:
    """certification.json for a run: one block per judged task (+ any `task_names` never judged,
    e.g. a --no-solver run, whose difficulty and hard-only checks come out `missing`)."""
    sections: dict = {}
    for r in difficulty.history(run):
        if r.get("section"):
            sections.setdefault(r["section"], {})[r["task"]] = r
    hard = difficulty.hard_summary(sections)["tasks"]
    for name in task_names or []:
        hard.setdefault(name, {"final": "repaired" if (run / "repaired" / name).exists() else "tasks", "hard": False})
    out = {name: certify_task(run, name, e, sections) for name, e in sorted(hard.items())}
    (run / "certification.json").write_text(json.dumps(out, indent=1))
    return out
