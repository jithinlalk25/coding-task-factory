"""One pipeline run: plan -> novelty -> dedupe -> spec -> blind tests -> guards -> gold -> gates ->
trace -> mutation -> package, then (streamed) Harbor confirm + solver + fairness stage.

Planning is sequential (each plan sees its siblings, so a batch does not repeat itself), but each
candidate starts building the moment its own plan is ready (`workers` threads). Harbor/solver
checks run on their own executor, so a generation worker is free as soon as its package exists.
Output: runs/<run_id>/ (see docs/ARCHITECTURE.md, contract 2).
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import sys
import threading
import time
import traceback
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from task_factory import context, difficulty, events, harbor, llm, procs, workspace as ws
from task_factory.gates import dedupe, mutation, novelty, structure
from task_factory.gates.spread import gate_spread, gold_stats
from task_factory.pipeline import build
from task_factory.pipeline.package import instance_id, package
from task_factory.pipeline.plan import idea_files, named_cells, plan_composite, source_pack

ABORT = threading.Event()  # set on RunAbort (broken infra, usage limit): no new plans or checks
_LOCKS: dict[str, int] = {}  # run id -> fd holding runs/<id>/.run.lock for this process
_CERTIFIED: set[str] = set()  # candidates certified right after their checks (the run end skips them)


class RunAlreadyRunning(SystemExit):
    """Another live process owns this run id. A SystemExit: `factory run` exits 1 with this one
    line and no traceback, and nothing touches that process's run.json, events or worktrees."""


@dataclass
class RunOptions:
    """`factory run` settings."""

    run_id: str
    n: int = 1
    seed: int = 1
    cells: str = ""
    k: int = 3  # Haiku trials per task; 0 = Harbor check only
    workers: int = 3
    gen_model: str | None = None  # default: Opus
    fresh: bool = False  # ignore cached model calls (still writes them)
    max_usd: float | None = None  # spending limit: no new call or check once billed spend reaches it


TAG = "d1"  # Harbor job-name tag of the pipeline's checks
SOLVER_SLOTS = 4  # solver jobs at once
MIN_FILES = 3  # source files the plan and the gold must touch
MIN_REWRITE = 0.3  # spread target: removed / added lines in the gold (warn only)


# Cost and time per candidate (one plan call), measured on the 27 Nov development runs (billed
# calls.jsonl rows, without the calls of a planning extra those runs still had). A candidate that
# turns hard also runs the Opus spec-only solve and the fairness stage. hard_usd raised from 13.5 to 15
# on 3 Dec: the dearest dataset task (fairness stage included) cost $14.50.
ESTIMATE = {"usd": (3.0, 6.5), "min": (15, 45), "hard_usd": 15.0, "hard_min": 90, "no_solver_usd": (2.8, 6.0)}


def estimate(o: RunOptions) -> dict:
    """Expected $ and minutes for a run with these options (printed before the first API call)."""
    e = ESTIMATE
    lo, hi = e["no_solver_usd"] if o.k == 0 else e["usd"]
    mlo, mhi = e["min"]
    hard = o.k > 0
    worst = e["hard_usd"] if hard else hi
    return {"per_candidate_usd": [round(lo, 2), round(hi, 2)], "per_candidate_min": [mlo, mhi],
            "hard_candidate_usd": round(worst, 2) if hard else None, "hard_candidate_min": e["hard_min"] if hard else None,
            "run_usd": [round(lo * o.n, 2), round(hi * o.n, 2)], "run_usd_worst": round(worst * o.n, 2)}


def estimate_text(o: RunOptions) -> str:
    est = estimate(o)
    lo, hi = est["per_candidate_usd"]
    mlo, mhi = est["per_candidate_min"]
    text = f"estimate: about ${lo:.1f}-{hi:.1f} and {mlo}-{mhi} min per candidate"
    if est["hard_candidate_usd"]:
        text += (f"; a candidate that turns hard also runs the Opus solve and the fairness stage: up to about "
                 f"${est['hard_candidate_usd']:.1f} and {est['hard_candidate_min']} min")
    text += (f". {o.n} candidate(s): about ${est['run_usd'][0]:.0f}-{est['run_usd'][1]:.0f}, at most about "
             f"${est['run_usd_worst']:.0f} (from the 27 Nov and dataset runs; real costs vary)")
    text += (f". Spending limit: ${o.max_usd:.2f} (--max-usd)" if o.max_usd is not None
             else ". No spending limit: set one with --max-usd")
    if o.workers > 1:
        text += f". On a new or low-tier API key prefer --workers 1 (now {o.workers})"
    return text


# ---------------------------------------------------------------- helpers
@contextmanager
def _stage(name: str) -> Iterator[dict]:
    """stage events around a block. The block may set info['status'] ('failed') and info['detail']."""
    t0 = time.time()
    events.stage(name, "started")
    info: dict = {}
    try:
        yield info
    except Exception as e:
        events.stage(name, "failed", time.time() - t0, f"{type(e).__name__}: {e}"[:300])
        raise
    events.stage(name, info.get("status", "ok"), time.time() - t0, info.get("detail"))


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # it exists, owned by another user
        return True
    return True


def _lock_run(run: Path, run_id: str) -> None:
    """Hold an exclusive lock on runs/<id>/.run.lock for this process (released at exit or by
    _unlock_run). Closes the race where two processes start the same run id at once."""
    import fcntl

    run.mkdir(parents=True, exist_ok=True)
    fd = os.open(run / ".run.lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        pid = events.read_run_json(run).get("pid")
        raise RunAlreadyRunning(f"run {run_id} is already running" + (f" (pid {pid})" if pid else "")
                                + ": stop it first or pick another run id") from None
    _LOCKS[run_id] = fd


def _unlock_run(run_id: str) -> None:
    fd = _LOCKS.pop(run_id, None)
    if fd is not None:
        os.close(fd)  # closing the descriptor releases the flock


def _finish_cand(rec: dict) -> None:
    events.emit("cand_finished", status=rec["status"], reason=rec.get("reason"), task=rec.get("task"),
                slug=rec.get("slug"), title=rec.get("title"))


def mutation_reason(mut: dict) -> str:
    """The mutation gate's verdict in words (the full report is in cand/<slug>/mutation.json)."""
    if mut.get("error"):
        return f"the check could not run: {mut['error']}"
    survived = (mut.get("hunks") or {}).get("survived") or []
    rate = (mut.get("mutants") or {}).get("kill_rate")
    parts = []
    if survived:
        where = ", ".join(f"{x.get('file')}#{x.get('idx')}" for x in survived[:5])
        parts.append(f"{len(survived)} changed block(s) of the reference solution can be reverted without any test "
                     f"failing ({where})")
    if rate is not None:
        parts.append(f"mutant kill rate {rate}")
    return "; ".join(parts) or "the tests do not catch broken versions of the reference solution"


def _reject(rec: dict, reason: str) -> dict:
    rec.update(status="rejected", reason=reason)
    events.say(f"REJECT: {reason}")
    return rec


# ---------------------------------------------------------------- planning
def plan_candidate(i: int, cell: str, ideas: list[dict], prior: list[dict], o: RunOptions,
                   earlier_blocks: Counter | None = None) -> dict:
    """Plan one candidate with the plan, novelty and dedupe gates (the plan gate re-plans once
    on its own; novelty and dedupe share one re-plan). Returns
    {"idea": ...} or {"rejected": reason, "idea": ...}."""
    idea: dict = {}
    banned: list[dict] = []
    earlier = dedupe.prompt_siblings(cell, prior)
    # blocks already taken: this run's ideas (outcome not known yet) + earlier runs' valid tasks
    used_blocks = Counter(x["building_block"] for x in ideas if x.get("building_block")) + (earlier_blocks or Counter())
    for _ in range(2):  # novelty + dedupe gates: one re-plan if the idea already exists
        with _stage("plan") as st:
            idea = plan_composite(cell, ideas + earlier + banned, MIN_FILES, used_blocks=used_blocks)
            st["detail"] = {"slug": idea["slug"], "title": idea["title"], "cell": cell,
                            "building_block": idea.get("building_block")}
        pg = idea["plan_gate"]
        events.gate("grounding", "pass" if pg["ok"] else "fail",
                    f"plan names {len(pg['tries'][-1])} existing source files (need {MIN_FILES}): {pg['tries'][-1]}")
        bg = idea.get("block_gate")
        if bg:
            events.gate("building_block", "pass" if bg["ok"] else "warn",
                        f"{bg['block']}: used by {bg['used_before']} earlier feature(s)"
                        + (f"; re-planned from {bg['tries'][0]}" if len(bg["tries"]) > 1 else ""))
        with _stage("novelty") as st:
            nv = novelty.check(idea)
            idea["novelty"] = nv
            st["detail"] = f"{nv['verdict']}: {nv['disclosure']}"
        events.gate("novelty", "fail" if nv["reject"] else "pass", f"{nv['verdict']}: {nv['disclosure']}")
        if nv["reject"]:
            banned.append({"title": f"ALREADY IN {context.get().pack.display_name.upper()} ({nv['verdict']}), "
                                    f"do not design this or a variant: {idea['title']}", "summary": nv["reason"][:400]})
            continue
        if prior:
            with _stage("dedupe") as st:
                dd = dedupe.check(idea, prior)
                idea["dedupe"] = dd
                st["detail"] = ("duplicate of " + dd["duplicate_of"]) if dd["duplicate"] else "new"
            events.gate("dedupe", "fail" if dd["duplicate"] else "pass", dd["reason"][:300])
            if dd["duplicate"]:
                banned.append({"title": f"BUILT IN AN EARLIER RUN ({dd['duplicate_of']}), do not design this "
                                        f"or a variant: {idea['title']}", "summary": dd["reason"][:400]})
                continue
        break
    if banned:
        idea["replanned"] = [b["title"] for b in banned]
    if (idea.get("novelty") or {}).get("reject"):
        return {"idea": idea, "rejected": f"novelty: the idea already exists upstream ({idea['novelty']['verdict']}), "
                                          f"also after one re-plan: {idea['novelty'].get('disclosure') or ''}".rstrip(": ")}
    if (idea.get("dedupe") or {}).get("duplicate"):
        return {"idea": idea, "rejected": f"dedupe: duplicate of {idea['dedupe']['duplicate_of']} after a re-plan"}
    taken = {x["slug"] for x in ideas}
    if idea["slug"] in taken:  # cycled cells can repeat a slug: keep cand/ dirs apart
        idea["slug"] = next(f"{idea['slug']}-{j}" for j in range(2, 99) if f"{idea['slug']}-{j}" not in taken)
    return {"idea": idea}


# ---------------------------------------------------------------- building
def build_candidate(i: int, cid: str, idea: dict, run: Path, o: RunOptions, base_results: dict,
                    t_plan: float) -> dict:
    """Everything after planning for one candidate (a generation worker thread)."""
    events.CAND.set(cid)
    f = context.get()
    t0 = time.time()
    slug = idea["slug"]
    rec: dict = {"cand": cid, "cell": idea["subsystem"], "slug": slug, "title": idea.get("title"),
                 "status": "rejected", "plan_secs": round(t_plan, 1)}
    if ABORT.is_set() or procs.STOP.is_set():
        rec.update(status="aborted", reason="skipped: run aborted")
        _finish_cand(rec)
        return rec
    try:
        cdir = run / "cand" / slug
        cdir.mkdir(parents=True, exist_ok=True)
        (cdir / "idea.json").write_text(json.dumps(idea, indent=1))
        source = source_pack(idea_files(idea))
        test_path = f.lang.test_path(f.pack.test_dir, slug)

        with _stage("spec") as st:
            spec = build.stage_spec(idea, source)
            (cdir / "instruction.md").write_text(spec)
            st["detail"] = f"{len(spec.split())} words"
        with _stage("tests") as st:
            tests = build.stage_tests(spec, test_path, source, idea.get("breakage_risks"))
            (cdir / Path(test_path).name).write_text(tests)
            st["detail"] = f"{tests.count('def test_')} test functions"
        events.say(f"spec {len(spec.split())} words, tests {tests.count('def test_')} functions")
        with _stage("guards") as st:
            tests, gp = build.guard_precheck(cdir, spec, test_path, tests, source)
            if gp.get("rounds"):
                rec["guard_precheck"] = gp
                (cdir / Path(test_path).name).write_text(tests)
            st["detail"] = f"{len(gp.get('dropped', []))} guard(s) dropped"

        with _stage("gold") as st:
            ev = build.stage_gold(cdir, spec, test_path, tests, base_results, source)
            st["status"] = "ok" if ev["ok"] else "failed"
            st["detail"] = f"{len(ev['attempts'])} attempt(s), F2P {len(ev['f2p'])}"
        tests, spec = ev["tests"], ev["spec"]
        if ev.get("spec_repaired"):
            (cdir / "instruction.md").write_text(spec)
            rec["spec_repaired"] = True
        (cdir / "gold.diff").write_text(ev["gold"])
        (cdir / Path(test_path).name).write_text(tests)
        rec.update(f2p=len(ev["f2p"]), p2p=len(ev["p2p"]), attempts=len(ev["attempts"]),
                   first_pass=len(ev["attempts"]) == 1 and ev["ok"], gold_stats=gold_stats(ev["gold"]))
        build.report_fast_gates(ev)
        if not ev["ok"]:
            return _reject(rec, f"gold/nop/regression: after {len(ev['attempts'])} tr{'y' if len(ev['attempts']) == 1 else 'ies'} "
                                f"the reference solution still fails {len(ev['failing_new'])} new test(s) and breaks "
                                f"{len(ev['regress'])} existing test(s) (feature tests failing on the base: {len(ev['f2p'])}; "
                                f"test collection error: {'yes' if ev['collect_err'] else 'no'}; guard tests that fail on the "
                                f"base: {len(ev.get('guard_f2p', []))})")
        sp = gate_spread(ev["gold"], MIN_FILES, MIN_REWRITE)  # logged, never rejects
        rec["spread"] = sp
        events.gate("spread", "pass" if sp["ok"] else "warn", f"files={sp['files']} rewrite={sp['rewrite']}")

        with _stage("trace") as st:
            lt = build.lean_and_trace(cdir, spec, test_path, tests, ev, source, base_results)
            (cdir / "instruction_lean.md").write_text(lt["lean"])
            (cdir / "trace.json").write_text(json.dumps({k: v for k, v in lt.items() if k not in ("lean", "tests", "ev")}, indent=1))
            st["detail"] = f"rounds {lt['rounds']}"
        tests, ev = lt["tests"], lt["ev"]
        (cdir / Path(test_path).name).write_text(tests)
        rec["trace"] = lt["rounds"]
        still = lt.get("still_untraceable") or []
        events.gate("traceability", "fail" if still or not ev["ok"] else "pass",
                    f"{len(still)} assertion(s) the shipped spec does not state")
        if not ev["ok"] or still:
            return _reject(rec, f"traceability: {len(still)} test assertion(s) still not stated in the shipped spec"
                                + ("" if ev["ok"] else "; the reference solution no longer passes the tests"))
        shipped = lt["lean"]  # one shipped spec version per task: the lean one
        guard_file = f.lang.guard_path(test_path)
        rec.update(f2p=len(ev["f2p"]), p2p=len(ev["p2p"]), guards=sum(1 for x in ev["p2p"] if x.startswith(guard_file + "::")))

        iid = instance_id(o.run_id, i + 1, slug)
        with _stage("package") as st:
            tdir = package(iid, shipped, test_path, tests, ev, run / "tasks")
            problems = structure.check(tdir)
            names = structure.name_integrity(tdir)
            st["status"] = "failed" if problems or names else "ok"
            st["detail"] = iid
        events.gate("structure", "fail" if problems else "pass", "; ".join(problems)[:500] or None)
        events.gate("name_integrity", "fail" if names else "pass", "; ".join(names) or None)
        if problems or names:
            shutil.rmtree(tdir, ignore_errors=True)
            return _reject(rec, "structure: " + "; ".join(problems + names))

        with _stage("mutation") as st:  # unnoticed gold hunks: repair the tests once, else reject
            mut = mutation.check(tdir, seed=o.seed)
            if not mut["ok"] and mut.get("hunks", {}).get("survived"):
                events.say(f"mutation gate: {len(mut['hunks']['survived'])} hunk(s) unnoticed -> test writer / prune")
                mr = build.mutation_repair(cdir, shipped, spec, test_path, tests, ev, source, base_results, mut)
                rec["mutation_repair"] = mr["report"]
                (cdir / "mutation_repair.json").write_text(json.dumps(mr["report"], indent=1))
                if mr["ev"]["ok"]:
                    tests, ev = mr["tests"], mr["ev"]
                    (cdir / Path(test_path).name).write_text(tests)
                    (cdir / "gold.diff").write_text(ev["gold"])
                    package(iid, shipped, test_path, tests, ev, run / "tasks")
                    mut = mutation.check(tdir, seed=o.seed)
                rec.update(f2p=len(ev["f2p"]), p2p=len(ev["p2p"]), gold_stats=gold_stats(ev["gold"]))
            (cdir / "mutation.json").write_text(json.dumps(mut, indent=1))
            rec["mutation"] = {"ok": mut["ok"],
                               "hunks_survived": len(mut["hunks"].get("survived", [])) if "hunks" in mut else None,
                               "kill_rate": (mut.get("mutants") or {}).get("kill_rate"), "error": mut.get("error")}
            st["detail"] = json.dumps(rec["mutation"])
        events.gate("mutation", "pass" if mut["ok"] else "fail",
                    f"hunks survived={rec['mutation']['hunks_survived']} kill_rate={rec['mutation']['kill_rate']}")
        if not mut["ok"]:
            shutil.rmtree(tdir, ignore_errors=True)
            return _reject(rec, "mutation: " + mutation_reason(mut))

        rec.update(status="valid", task=iid, gen_secs=round(time.time() - t0, 1),
                   wall_seconds=round(t_plan + time.time() - t0, 1))
        events.say(f"VALID -> {iid} (F2P {len(ev['f2p'])}, guards {rec['guards']}, gold {rec['gold_stats']})")
    except ws.RunAbort as e:  # the run stops; this candidate is recorded as aborted (not built, not judged)
        rec.update(status="aborted", reason=f"aborted: {e}", abort=str(e))
        events.say(f"ABORT: {e}", "error")
        ABORT.set()
    except Exception as e:  # keep the batch going
        rec.update(status="error", reason=f"error: {type(e).__name__}: {e}"[:500])
        events.say("ERROR: " + rec["reason"], "error")
        (run / "cand" / slug).mkdir(parents=True, exist_ok=True)
        (run / "cand" / slug / "error.txt").write_text(traceback.format_exc())
    finally:
        rec["secs"] = round(time.time() - t0, 1)
        (run / "cand" / slug).mkdir(parents=True, exist_ok=True)
        (run / "cand" / slug / "record.json").write_text(json.dumps(rec, indent=1, default=str))
        _finish_cand(rec)
    return rec


# ---------------------------------------------------------------- checks (Harbor, solver, fairness)
def check_package(cid: str, tdir: Path, run: Path, o: RunOptions, base_results: dict) -> dict:
    """Harbor confirm + k solver trials; on a hard task the Opus spec-only solve and the fairness
    stage. A RunAbort here (usage limit in a fairness referee, broken Docker) stops the run, like
    on the build path."""
    events.CAND.set(cid)
    r: dict = {"task": tdir.name, "error": "the check did not finish"}
    try:
        if ABORT.is_set() or procs.STOP.is_set():
            r = {"task": tdir.name, "error": "run aborted before the check"}
            return r
        r = _check_package(tdir, run, o, base_results)
        return r
    except ws.RunAbort as e:
        events.say(f"ABORT: {e}", "error")
        ABORT.set()
        r = {"task": tdir.name, "error": f"aborted: {e}"[:300]}
        raise
    finally:
        _checks_done(r)
        if not r.get("error") and not ABORT.is_set():
            _certify_now(cid, run, tdir.name)


def _certify_now(cid: str, run: Path, task: str) -> None:
    """Certify this candidate as soon as its checks are over (certify.certify_one). A failure here
    only logs: the run-end certification still covers the task."""
    from task_factory import certify

    t0 = time.time()
    try:
        with llm.LOG_LOCK:  # difficulty_history.jsonl is appended under this lock by other check threads
            c = certify.certify_one(run, task)
    except Exception as e:  # never fail a check over the live label
        events.say(f"certify after checks skipped: {type(e).__name__}: {e}"[:300], "warn")
        return
    _emit_certified(cid, task, c, time.time() - t0)


def _emit_certified(cid: str, task: str, c: dict, secs: float = 0.0) -> None:
    lab = cert_label(c)
    events.stage("certify", "ok", secs, lab["label"], cand=cid)
    events.emit("cand_certified", cid, task=task, **lab)
    _CERTIFIED.add(cid)


def _checks_done(r: dict) -> None:
    """cand_checked: this candidate's checks are over (Harbor, solver, Opus, fairness). `hard` is the
    final version's label: the fresh re-check after a repair that changed the tests, else the first check."""
    fx = r.get("fairness") or {}
    final = fx.get("recheck") or r
    events.emit("cand_checked", task=r.get("task"), hard=final.get("hard"), resolved_at_k=final.get("resolved_at_k"),
                fairness=fx.get("status"), error=r.get("error") or final.get("error"))


def _check_package(tdir: Path, run: Path, o: RunOptions, base_results: dict) -> dict:
    r = difficulty.check_task(tdir, run / "jobs", o.k, TAG)
    difficulty.record(run, r)
    events.say(f"{tdir.name}: oracle={r['oracle']} nop={r['nop']} resolved@k={r.get('resolved_at_k')} "
               f"mean={r.get('mean_reward')} hard={r.get('hard')} {[t['tag'] for t in r.get('trials', [])]}"
               + (f" ERROR {r['error']}" if r.get("error") else ""))
    if r.get("hard"):  # fairness: a stronger model must solve it from the spec
        oc = difficulty.check_task(tdir, run / "jobs", 1, f"{TAG}-opus", model="opus", solver="claude-code")
        difficulty.record(run, oc)
        r["opus_spec_solve"] = {k: oc.get(k) for k in ("resolved_at_k", "mean_reward", "error")}
        events.say(f"{tdir.name}: Opus spec-only solve (claude-code) {r['opus_spec_solve']}")
    if r.get("hard") and not ABORT.is_set():
        r["fairness"] = fairness_stage(run, tdir, o, base_results)
    return r


def fairness_stage(run: Path, tdir: Path, o: RunOptions, base_results: dict) -> dict:
    """Hard task -> audit as packaged (Haiku + Opus diffs as evidence); flagged tests or gold ->
    repaired + re-verified into run/repaired/<task>. Spec + tests unchanged: the solver results
    carry over (Harbor oracle/nop re-checked); otherwise a fresh k=3 (+ Opus + post-audit)."""
    from task_factory import fairness

    with _stage("fairness") as st:
        rr = fairness.repair(run, tdir, TAG, base_results)
        (run / "harden").mkdir(exist_ok=True)
        (run / "harden" / f"repair_{tdir.name}.json").write_text(json.dumps(rr, indent=1))
        st["detail"] = f"{rr['status']} flags={rr.get('flags')}"
    out = {k: rr.get(k) for k in ("status", "flags", "result_stands", "tests_changed", "f2p_before", "f2p_after", "error")}
    events.say(f"{tdir.name}: fairness {out['status']} flags={rr.get('flags')}" + (f" ({rr['error']})" if rr.get("error") else ""))
    if rr["status"] != "repaired":
        events.gate("fairness", "pass" if rr["status"] == "fair" else "fail", rr.get("error") or rr["status"])
        return out
    rdir = run / "repaired" / tdir.name
    if rr["result_stands"]:
        c = difficulty.check_task(rdir, run / "jobs", 0, f"{TAG}-rep")
        difficulty.record(run, c)
        out["harbor_valid"] = c.get("harbor_valid")
        events.gate("fairness", "pass" if c.get("harbor_valid") else "fail", "repaired (gold only); results carried over")
        return out
    c = difficulty.check_task(rdir, run / "jobs", o.k, f"{TAG}-rep")
    difficulty.record(run, c)
    out["recheck"] = {k: c.get(k) for k in ("harbor_valid", "resolved_at_k", "mean_reward", "hard", "error")}
    if c.get("hard"):
        oc = difficulty.check_task(rdir, run / "jobs", 1, f"{TAG}-rep-opus", model="opus", solver="claude-code")
        difficulty.record(run, oc)
        out["recheck"]["opus"] = {k: oc.get(k) for k in ("resolved_at_k", "mean_reward", "error")}
    if c.get("hard"):  # the repaired tests have fresh solver failures: audit them too (strict)
        out["post_audit"] = fairness.post_audit(run, rdir, f"{TAG}-rep")
    flagged = bool((out.get("post_audit") or {}).get("error"))
    events.gate("fairness", "fail" if flagged or not c.get("harbor_valid") else "pass",
                "repaired (tests changed); fresh solver check" + ("; post-audit flagged" if flagged else ""))
    return out


# ---------------------------------------------------------------- driver
def _stop_handler(run: Path, run_id: str) -> None:
    """SIGTERM / SIGINT: kill children and containers, mark the run stopped, exit 143."""

    def handle(signum: int, _frame: object) -> None:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        events.CAND.set(None)
        events.say(f"received signal {signum}: stopping", "warn")
        procs.STOP.set()
        killed = ws.kill_containers() + kill_harbor_containers(run_id)
        procs.stop_all()
        events.emit("run_finished", cand=None, status="stopped",
                    summary={"reason": f"signal {signum}", "containers_killed": killed})
        events.write_run_json(run, status="stopped", finished_at=time.time())
        sys.stdout.flush()
        os._exit(143)

    signal.signal(signal.SIGTERM, handle)
    signal.signal(signal.SIGINT, handle)


def kill_harbor_containers(run_id: str) -> int:
    """Kill Harbor's task containers of this run (names start with the instance-id prefix)."""
    return harbor.kill_containers([f"{context.get().pack.instance_prefix}-{run_id}-".lower()[:32]])


def run_pipeline(o: RunOptions) -> dict:
    """Run the pipeline. Returns the run summary. Candidate failures are recorded, not raised;
    an unexpected crash marks the run `error` (run.json + run_finished) and re-raises.
    A run id that a live process owns raises RunAlreadyRunning and touches nothing."""
    run = context.get().paths.runs / o.run_id
    prev = events.read_run_json(run)
    if prev.get("status") == "running" and prev.get("pid") and prev["pid"] != os.getpid() and _pid_alive(prev["pid"]):
        raise RunAlreadyRunning(f"run {o.run_id} is already running (pid {prev['pid']}): "
                                "stop it first or pick another run id")
    _lock_run(run, o.run_id)
    try:
        return _run(o)
    except Exception as e:
        if events.read_run_json(run).get("status") == "running":
            events.CAND.set(None)
            events.emit("run_finished", status="error", summary={"error": f"{type(e).__name__}: {e}"[:500]})
            events.write_run_json(run, status="error", finished_at=time.time())
        raise
    finally:
        _unlock_run(o.run_id)


def _preflight() -> None:
    """Checks that make every candidate fail if they fail: the API key (gate `backend`), novelty caches,
    Harbor. Raises RunAbort (after emitting the failed gate)."""
    try:
        detail = llm.preflight()
    except ws.RunAbort as e:
        events.gate("backend", "fail", str(e)[:300])
        raise
    events.gate("backend", "pass", detail)
    try:
        ws.require_setup()
    except ws.RunAbort as e:
        events.gate("base_health", "fail", str(e)[:300])
        raise
    try:
        novelty.require()
    except ws.RunAbort as e:
        events.gate("novelty", "fail", str(e)[:300])
        raise
    try:
        harbor.check_version()
    except harbor.HarborError as e:
        events.gate("base_health", "fail", str(e)[:300])
        raise ws.RunAbort(str(e)) from e


def _run(o: RunOptions) -> dict:
    f = context.get()
    run = f.paths.runs / o.run_id
    ABORT.clear()  # a fresh run in this process (tests, in-process callers)
    _CERTIFIED.clear()
    run.mkdir(parents=True, exist_ok=True)
    ws.set_namespace(o.run_id)
    log = events.EventLog(run / "events.jsonl")
    events.use(log)
    llm.configure(run, o.run_id, o.fresh, o.gen_model, max_usd=o.max_usd)
    difficulty.set_solver_slots(SOLVER_SLOTS)
    t_run = time.time()
    cells = named_cells(f.pack.cell_names, o.cells, o.n, o.seed)
    cand_ids = [f"c{i + 1:02d}" for i in range(len(cells))]
    config = asdict(o)
    events.write_run_json(run, run_id=o.run_id, pid=os.getpid(), status="running", config=config, pack=f.pack.name,
                          base_commit=f.pack.base_commit, backend=llm.backend(), started_at=t_run, finished_at=None)
    events.emit("run_started", run_id=o.run_id, config=config, pack=f.pack.name, base_commit=f.pack.base_commit,
                backend=llm.backend(), cells=[{"cand": c, "cell": cell} for c, cell in zip(cand_ids, cells, strict=True)])
    if threading.current_thread() is threading.main_thread():
        _stop_handler(run, o.run_id)
    events.say(f"run {o.run_id}: n={o.n} seed={o.seed} workers={o.workers} k={o.k} model={llm.generation_model()} "
               f"cache={llm.cache_policy()}")
    events.say(estimate_text(o))
    if llm.spent():
        events.say(f"already billed to this run id: ${llm.spent():.2f} (counts toward --max-usd)")

    records: list[dict] = []
    aborted = ""
    checks: list[tuple[dict, Future]] = []
    try:
        _preflight()
    except ws.RunAbort as e:
        return _finish(run, o, records, str(e), t_run)
    try:
        with _stage("base_health") as st:
            ws.ensure_checkout()
            base_results = ws.base_health()
            n_pass = sum(x == "PASSED" for x in base_results.values())
            st["detail"] = f"{n_pass} passed, {len(base_results) - n_pass} other"
        events.gate("base_health", "pass", f"{n_pass} passed (need {f.pack.base_min_passed})")
    except ws.RunAbort as e:
        events.gate("base_health", "fail", str(e)[:300])
        return _finish(run, o, records, str(e), t_run)

    prior = dedupe.registry(exclude_run=o.run_id)
    earlier_blocks = dedupe.block_counts(exclude_run=o.run_id)
    if prior:
        events.say(f"dedupe: {len(prior)} ideas from earlier runs")
    ideas: list[dict] = []
    futs: list[tuple[str, str, dict, Future]] = []
    solver_ex = ThreadPoolExecutor(SOLVER_SLOTS * 2, thread_name_prefix="check")
    with ThreadPoolExecutor(max(1, o.workers), thread_name_prefix="build") as ex:
        def on_built(fut: Future, cid: str) -> None:
            rec = fut.result() if not fut.exception() else None
            if rec and rec["status"] == "valid" and not ABORT.is_set():
                with contextlib.suppress(RuntimeError):  # the check executor was shut down by an abort
                    checks.append((rec, solver_ex.submit(check_package, cid, run / "tasks" / rec["task"], run, o,
                                                         base_results)))

        for i, cell in enumerate(cells):
            if ABORT.is_set():
                break
            cid = cand_ids[i]
            events.CAND.set(cid)
            events.emit("cand_started", index=i + 1, cell=cell)
            t0 = time.time()
            try:
                planned = plan_candidate(i, cell, ideas, prior, o, earlier_blocks)
            except ws.RunAbort as e:  # e.g. llm.UsageLimit: stop planning, keep what is built
                aborted = str(e)
                events.say(f"ABORT: {e}", "error")
                ABORT.set()
                rec = {"cand": cid, "cell": cell, "status": "aborted", "reason": f"aborted: {e}"}
                records.append(rec)
                _finish_cand(rec)
                break
            except Exception as e:
                rec = {"cand": cid, "cell": cell, "status": "error", "reason": f"plan error: {type(e).__name__}: {e}"[:500]}
                records.append(rec)
                events.say(rec["reason"], "error")
                _finish_cand(rec)
                continue
            idea = planned["idea"]
            if planned.get("rejected"):
                rec = {"cand": cid, "cell": cell, "slug": idea.get("slug"), "title": idea.get("title"),
                       "status": "rejected", "reason": planned["rejected"], "plan_secs": round(time.time() - t0, 1)}
                records.append(rec)
                events.say("REJECT: " + rec["reason"])
                _finish_cand(rec)
                continue
            ideas.append(idea)
            events.say(f"{cell}: {idea['slug']}")
            fut = ex.submit(build_candidate, i, cid, idea, run, o, base_results, time.time() - t0)
            fut.add_done_callback(lambda fu, c=cid: on_built(fu, c))
            futs.append((cid, cell, idea, fut))
        events.CAND.set(None)
        for cid, cell, idea, fu in futs:
            try:
                rec = fu.result()
            except Exception as e:  # build_candidate records its own errors: this is a bug, keep the candidate
                rec = {"cand": cid, "cell": cell, "slug": idea.get("slug"), "title": idea.get("title"),
                       "status": "aborted" if isinstance(e, ws.RunAbort) else "error",
                       "reason": f"{type(e).__name__}: {e}"[:500]}
                if isinstance(e, ws.RunAbort):
                    rec["abort"] = str(e)
                    ABORT.set()
                events.CAND.set(cid)
                _finish_cand(rec)
                events.CAND.set(None)
            msg = rec.pop("abort", None)
            if msg:
                aborted = aborted or msg
            records.append(rec)
    if aborted:
        solver_ex.shutdown(cancel_futures=True)
    for rec, cf in checks:  # collect solver checks (they ran while later candidates generated)
        try:
            r = cf.result()
        except ws.RunAbort as e:  # usage limit / broken infra inside a check: stop the remaining checks
            aborted = aborted or str(e)
            solver_ex.shutdown(wait=False, cancel_futures=True)
            r = {"task": rec.get("task"), "error": f"aborted: {e}"[:300]}
        except Exception as e:  # CancelledError after an abort, or a check crash
            r = {"task": rec.get("task"), "error": f"{type(e).__name__}: {e}"[:300]}
        rec["difficulty"] = {k: v for k, v in r.items() if k != "trials"} | {"tags": [t["tag"] for t in r.get("trials", [])]}
        cdir = run / "cand" / rec["slug"]
        if cdir.is_dir():  # record.json was written before the checks: add their result
            (cdir / "record.json").write_text(json.dumps(rec, indent=1, default=str))
    solver_ex.shutdown(wait=True)
    return _finish(run, o, records, aborted, t_run)


def cert_label(c: dict) -> dict:
    """One task's certification in words: certified hard / certified valid (not hard, or difficulty
    not measured) / not certified, with the failed and missing checks."""
    diff = ((c.get("checks") or {}).get("difficulty") or {}).get("status")
    if c.get("certified_hard"):
        label = "certified hard"
    elif c.get("certified_valid"):
        label = "certified valid, not hard" if diff == "not_hard" else "certified valid, difficulty not measured"
    else:
        why = [f"failed {', '.join(c.get('failed') or [])}" if c.get("failed") else "",
               f"missing {', '.join(c.get('missing') or [])}" if c.get("missing") else ""]
        label = "not certified" + (f" ({'; '.join(w for w in why if w)})" if any(why) else "")
    return {"label": label, "certified_valid": bool(c.get("certified_valid")), "certified_hard": bool(c.get("certified_hard")),
            "failed": list(c.get("failed") or []), "missing": list(c.get("missing") or [])}


def _finish(run: Path, o: RunOptions, records: list[dict], aborted: str, t_run: float) -> dict:
    """Certification, pipeline_run.json, run_finished, run.json, export."""
    from task_factory import certify, report

    events.CAND.set(None)
    records.sort(key=lambda r: r.get("cand", ""))
    valid = [r["task"] for r in records if r.get("status") == "valid"]
    with _stage("certify") as st:
        cert = certify.certify_run(run, valid)
        st["detail"] = f"{sum(c['certified_valid'] for c in cert.values())} certified valid"
    cand_of = {r["task"]: r["cand"] for r in records if r.get("status") == "valid" and r.get("task") and r.get("cand")}
    for task, c in cert.items():  # candidates not certified after their checks (no checks, a check error)
        if task in cand_of and cand_of[task] not in _CERTIFIED:
            _emit_certified(cand_of[task], task, c)
    pr = report.write_pipeline_run(run, o, records, aborted, time.time() - t_run)
    summary = {"candidates": len(records), "valid": len(valid),
               "certified_valid": sum(c["certified_valid"] for c in cert.values()),
               "certified_hard": sum(c["certified_hard"] for c in cert.values()),
               "hard_tasks": len(pr["factory"]["hard"]["hard_tasks"]),
               "generation_usd_api_equiv": pr["factory"]["usd_generation_api_equiv"],
               "wall_seconds": round(time.time() - t_run, 1), "aborted": aborted or None}
    status = "aborted" if aborted else "ok"
    if valid:
        try:
            from task_factory.export import export_runs, pack_kw

            export_runs([run], run / "export", **pack_kw())
        except Exception as e:  # the export is a convenience: the run's own files are complete
            events.say(f"export skipped: {type(e).__name__}: {e}", "warn")
    events.say(f"\n{summary['valid']}/{summary['candidates']} valid · certified valid {summary['certified_valid']} · "
               f"gen ${summary['generation_usd_api_equiv']:.2f} · {summary['wall_seconds'] / 60:.1f} min"
               + (f" · ABORTED: {aborted}" if aborted else ""))
    events.emit("run_finished", status=status, summary=summary)
    events.write_run_json(run, status=status, finished_at=time.time(), summary=summary)
    return {"status": status, **summary}
