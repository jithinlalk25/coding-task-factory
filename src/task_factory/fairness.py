"""Fairness stage for hard tasks: audit, blind probe referee, "as today" probe, fair repair.

1. Audit: hidden tests that the solvers (Haiku + Opus) fail go to the grounded test referee,
   twice (strict: any fix/drop flags the test).
2. Probe: Opus writes a probe script (many spec scenarios, prints outcomes, no asserts); it runs
   in Docker on the gold and on each solver diff. Scenarios where outputs differ go to a BLIND
   referee (spec + base source only; each distinct outcome gets a shuffled letter). A ruling for
   another implementation (or none) = the gold contradicts the spec = a fairness flag.
3. "As today" probe: behaviour the spec keeps unchanged, base vs gold, same blind referee.
4. Repair (flags only): test flags -> the referee's corrected tests + gold repair; gold flags ->
   the gold-fix agent, then re-probe and re-referee (<= 2 rounds). Packaged into run/repaired/.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from task_factory import context, difficulty, events, llm, procs, workspace as ws
from task_factory.gates import mutation, structure
from task_factory.pipeline import build
from task_factory.pipeline.package import package
from task_factory.pipeline.plan import constraints, idea_files, source_pack
from task_factory.pipeline.prompting import fill

AUDIT_PASSES = 2  # strict audit: independent referee calls per audit; any fix/drop counts
REPAIR_ROUNDS = 2
BLIND_SCHEMA = {
    "type": "object",
    "properties": {"verdicts": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "required": {"type": "string"}, "reason": {"type": "string"}},
        "required": ["id", "required", "reason"]}}},
    "required": ["verdicts"],
}


def _flagged(ds: list[dict]) -> int:
    return sum(d["verdict"] in ("fix", "drop") for d in ds)


def idea_for(run: Path, task: str) -> dict:
    """The candidate idea behind a packaged task (cand/<slug>/idea.json; the task name ends with the slug)."""
    for d in sorted((run / "cand").glob("*"), key=lambda p: -len(p.name)):
        if task.endswith("-" + d.name) and (d / "idea.json").exists():
            return json.loads((d / "idea.json").read_text())
    raise FileNotFoundError(f"no cand/<slug>/idea.json in {run} for {task}")


def harden_dir(run: Path, tdir: Path) -> Path:
    """run/harden/<task> for packaged tasks; run/harden/<task>@<dir> for other versions."""
    return run / "harden" / (tdir.name if tdir.parent.name == "tasks" else f"{tdir.name}@{tdir.parent.name}")


def _repaired_dir(hdir: Path) -> Path:
    return hdir.parent / f"{hdir.name.split('@')[0]}@repaired"


def scenario_src(script: str, sid: str) -> str:
    m = re.search(rf"(?ms)^(#[^\n]*\n)*def {re.escape(sid)}\(\):.*?(?=^#|^def |^if __name__)", script)
    return m.group(0).strip() if m else f"(source of {sid} not found)"


def blind_referee(name: str, spec: str, script: str, outs: dict[str, dict], ids: list[str], source: str,
                  ref: str = "gold") -> list[dict]:
    """Referee with no labels: per scenario, each DISTINCT outcome gets a letter in a shuffled
    (deterministic) order. Mapped back afterwards: verdict = `ref` if the required outcome is
    ref's, `other` if someone else's, `none` if nobody shows it, `unspecified` otherwise."""
    blocks, keymap = [], {}
    for sid in ids:
        distinct = sorted({o.get(sid, "(scenario missing)") for o in outs.values()})
        random.Random(hashlib.sha256(f"{name}:{sid}".encode()).hexdigest()).shuffle(distinct)
        keymap[sid] = {chr(65 + i): out for i, out in enumerate(distinct)}
        blocks.append("\n".join([f"### {sid}", "```python", scenario_src(script, sid), "```"]
                                + [f"Outcome {k}: {v}" for k, v in keymap[sid].items()]))
    r = llm.ask("probe_referee", fill("probe_referee", spec=spec, diffs="\n\n".join(blocks), source=source),
                schema=BLIND_SCHEMA, inputs={"task": name, "ref": ref})
    out = []
    for v in r.data["verdicts"]:
        labels = keymap.get(v["id"])
        if not labels:
            continue
        req = v["required"].strip().removeprefix("Outcome ").strip()
        impls = [n for n, o in outs.items() if req in labels and o.get(v["id"], "(scenario missing)") == labels[req]]
        verdict = (ref if ref in impls else "other") if req in labels else \
            ("none" if req.lower() == "none" else "unspecified")
        out.append({"id": v["id"], "verdict": verdict, "required": req, "impls": impls, "reason": v["reason"],
                    "required_output": labels.get(req)})
    return out


def run_probe(name: str, diff: str, script: str) -> dict:
    """{scenario id: printed outcome} of a probe script on base + `diff` (or {'__error__': ...})."""
    wt_name = f"probe-{name}"
    wt = ws.worktree(wt_name)
    try:
        try:
            ws.apply(wt, diff)
        except RuntimeError as e:
            return {"__error__": f"apply failed: {e}"}
        try:
            out, err = ws.run_script(wt, script)
        except subprocess.TimeoutExpired as e:
            return {"__error__": f"probe script timed out after {e.timeout:.0f}s"}
    finally:
        ws.drop_worktree(wt_name)
    res = {}
    for line in out.splitlines():
        try:
            row = json.loads(line)
            res[row["id"]] = row["out"]
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
    if not res:
        res["__error__"] = err[-3000:]
    return res


def today_probe(name: str, spec: str, gold: str, source: str, hdir: Path) -> dict:
    """Base vs gold on behaviour the spec says is unchanged. Flags = scenarios where the blind
    referee requires base's outcome (or one nobody shows): the gold changed protected behaviour."""
    script = llm.ask("probe_today", fill("probe_today", spec=spec, constraints=constraints(), source=source),
                     schema=build.CODE_SCHEMA, inputs={"task": name}).data["code"]
    (hdir / "probe_today.py").write_text(script)
    outs = {"base": run_probe(f"{name}-tbase", "", script), "gold": run_probe(f"{name}-tgold", gold, script)}
    (hdir / "probe_today_outputs.json").write_text(json.dumps(outs, indent=1))
    if "__error__" in outs["base"]:
        return {"error": "today probe failed on base: " + outs["base"]["__error__"][-400:]}
    ids = list(outs["base"])
    differing = [i for i in ids if outs["gold"].get(i) != outs["base"][i]]
    rep: dict = {"scenarios": len(ids), "differing": len(differing), "verdicts": [], "flags": []}
    if differing:
        vs = blind_referee(f"{name}-today", spec, script, outs, differing, source, ref="gold")
        rep["verdicts"] = [{k: v[k] for k in ("id", "verdict", "reason")} for v in vs]
        rep["flags"] = [{"id": v["id"], "reason": v["reason"]} for v in vs if v["verdict"] in ("other", "none")]
    events.say(f"  today probe: {len(ids)} scenarios, {len(differing)} differ, {len(rep['flags'])} flag(s)")
    return rep


def task_parts(tdir: Path) -> dict:
    """spec, test path, the one LLM-facing test file (feature + guards) and gold of a package."""
    lang = context.get().lang
    tp = (tdir / "tests" / "test_patch.diff").read_text()
    test_path = next(p for p in re.findall(r"(?m)^\+\+\+ b/(\S+)", tp) if not p.endswith("_guards.py"))
    name = f"read-{tdir.name[-40:]}"
    wt = ws.worktree(name)
    try:
        ws.apply(wt, tp)
        tests = (wt / test_path).read_text()
        gp = wt / lang.guard_path(test_path)
        if gp.exists():
            tests = lang.merge_guards(tests, gp.read_text())
    finally:
        ws.drop_worktree(name)
    return {"spec": (tdir / "instruction.md").read_text(), "test_path": test_path, "tests": tests,
            "gold": (tdir / "solution" / "patch.diff").read_text()}


def solutions(run: Path, task: str, job_tag: str, version: str = "tasks") -> list[dict]:
    """Solver diffs on this task version: the Haiku job tagged `job_tag` + the Opus spec-only jobs.
    Only the newest history row per (model, tag, dir) counts: a resumed run re-runs a check and
    logs a second row, and its older job must not double the evidence."""
    newest: dict[tuple, dict] = {}
    for r in difficulty.history(run):
        if r.get("task") == task and r.get("dir") == version and r.get("solver_job") and not r.get("carried_from"):
            key = (r.get("model"), r.get("tag"), r.get("dir"))
            if key not in newest or r.get("ts", 0) >= newest[key].get("ts", 0):
                newest[key] = r
    rows = list(newest.values())
    jobs = [(r["solver_job"], r["model"]) for r in rows if r["model"] == "haiku" and r.get("tag") == job_tag]
    jobs += sorted({(r["solver_job"], r["model"]) for r in rows if r["model"] == "opus"})
    out = []
    for job, model in jobs:
        for d in sorted((run / "jobs" / job).glob("*/")):
            f = d / "verifier" / "agent.diff"
            if not f.exists():
                continue
            rew = json.loads((d / "verifier" / "reward.json").read_text())["reward"]
            o = d / "verifier" / "output.json"
            st = {t["name"]: t["status"] for t in json.loads(o.read_text()).get("tests", [])} if o.exists() else {}
            log = d / "verifier" / "stdout.log"
            out.append({"name": f"sol{len(out) + 1}", "trial": d.name, "reward": rew, "model": model,
                        "diff": ws.src_only(f.read_text()), "status": st,
                        "log": log.read_text(errors="ignore") if log.exists() else ""})
    return out


def audit(run: Path, tdir: Path, job_tag: str) -> dict:
    """Fairness checks on the task AS PACKAGED: strict audit, blind probe referee, today probe.
    Never changes the task. Writes tests_audited.py (the referee's fixes) when a test is flagged.
    A crash part-way keeps what was found so far and is recorded as a failed audit (`crashed`):
    a hard task whose fairness checks did not finish must not look checked."""
    rep: dict = {"task": tdir.name}
    try:
        _audit(run, tdir, job_tag, rep)
    except (ws.RunAbort, procs.Stopped):  # the run is stopping: not a verdict on this task
        raise
    except Exception as e:  # noqa: BLE001
        rep["crashed"] = True
        rep["error"] = f"audit: fairness checks did not finish ({type(e).__name__}: {str(e)[:300]})"
        events.say(f"  {rep['error']}", "error")
    return rep


def _audit(run: Path, tdir: Path, job_tag: str, rep: dict) -> dict:
    name = tdir.name
    hdir = harden_dir(run, tdir)
    hdir.mkdir(parents=True, exist_ok=True)
    parts = task_parts(tdir)
    sols = solutions(run, name, job_tag, version=tdir.parent.name)
    rep["solutions"] = [{k: s[k] for k in ("name", "trial", "reward", "model")} for s in sols]
    if not sols:
        rep["error"] = "no solver diffs found"
        return rep
    source = source_pack(idea_files(idea_for(run, name)))

    f2p = json.loads((tdir / "tests" / "fail_to_pass.json").read_text())
    failed = sorted({n for s in sols for n in f2p if s["status"] and s["status"].get(n) != "PASSED"})
    if failed:
        logs = "\n\n".join(build.failures_text({**s["status"], "__log__": s["log"]}, failed, limit=4000)
                           for s in sols if any(s["status"].get(n) != "PASSED" for n in failed))
        claim = []
        for n in failed:
            nf = sum(s["status"].get(n) != "PASSED" for s in sols)
            opus = any(s["model"] == "opus" and s["status"].get(n) != "PASSED" for s in sols)
            claim.append(f"{n}: fails for {nf}/{len(sols)} independent implementations"
                         + (" (ALL of them, including a stronger model that solved everything else: suspect the test)"
                            if nf == len(sols) and len(sols) > 1 else
                            " (including a stronger model)" if opus else "")
                         + "; check it asserts only what the spec states, unambiguously")

        def one_pass(i: int) -> tuple[str, list[dict]]:
            events.CAND.set(cand)
            return build.stage_tests_repair(parts["spec"], parts["test_path"], parts["tests"], claim,
                                            logs[:12000], source, inputs=None if i == 0 else {"audit_pass": i + 1})

        cand = events.CAND.get()
        with ThreadPoolExecutor(AUDIT_PASSES) as ex:
            passes = list(ex.map(one_pass, range(AUDIT_PASSES)))
        new_code, decisions = max(passes, key=lambda p: _flagged(p[1]))  # the pass that flags most (ties: first)
        rep["audit"] = decisions
        rep["audit_passes"] = [[{"test": d.get("test"), "verdict": d["verdict"]} for d in ds] for _, ds in passes]
        events.say(f"  audit {len(failed)} solver-failed test(s), {AUDIT_PASSES} passes: "
                   f"{[[d['verdict'] for d in ds] for _, ds in passes]}")
        if _flagged(decisions):
            rep["audit_flags"] = [d for d in decisions if d["verdict"] in ("fix", "drop")]
            (hdir / "tests_audited.py").write_text(new_code)  # repair() starts from these

    script = llm.ask("probe", fill("probe", spec=parts["spec"], constraints=constraints()),
                     schema=build.CODE_SCHEMA, inputs={"task": name}).data["code"]
    (hdir / "probe.py").write_text(script)
    outs = {"gold": run_probe(f"{name}-gold", parts["gold"], script)}
    for s in sols:
        outs[s["name"]] = run_probe(f"{name}-{s['name']}", s["diff"], script)
    (hdir / "probe_outputs.json").write_text(json.dumps(outs, indent=1))
    if "__error__" in outs["gold"]:
        rep["error"] = "probe failed on gold: " + outs["gold"]["__error__"][-500:]
        return rep
    ids = list(outs["gold"])
    differing = [i for i in ids if any(outs[s["name"]].get(i) != outs["gold"][i] for s in sols)]
    rep["scenarios"], rep["differing"] = len(ids), len(differing)
    events.say(f"  probe: {len(ids)} scenarios, {len(differing)} differ")
    verdicts: list[dict] = []
    if differing:
        verdicts = blind_referee(name, parts["spec"], script, outs, differing, source, ref="gold")
        rep["verdict_counts"] = {k: sum(v["verdict"] == k for v in verdicts) for k in ("gold", "other", "none", "unspecified")}
        events.say(f"  blind referee: {rep['verdict_counts']}")
    rep["verdicts"] = [{k: v[k] for k in ("id", "verdict", "required", "impls", "reason")} for v in verdicts]
    others = [v for v in verdicts if v["verdict"] in ("other", "none")]
    if others:  # the spec sides with a solver (or nobody) against the gold: unfair as packaged
        rep["fairness_flags"] = [{"id": v["id"], "verdict": v["verdict"], "reason": v["reason"],
                                  "required_output": v.get("required_output"),
                                  "gold_output": outs["gold"].get(v["id"])} for v in others]
        rep["error"] = f"unfair: {len(others)} scenario(s) where the spec contradicts the gold"
    rep["today_probe"] = today_probe(name, parts["spec"], parts["gold"], source, hdir)
    if rep.get("audit_flags"):  # the audit error wins: certify reads it as an audit fail
        rep["error"] = f"audit: {len(rep['audit_flags'])} hidden test(s) need fix/drop as packaged"
    return rep


def _issue_text(script: str, flags: list[dict], today_script: str, today_flags: list[dict]) -> str:
    p = context.get().pack
    blocks = []
    for f in flags:
        blocks.append("\n".join([f"### {f['id']}", "```python", scenario_src(script, f["id"]), "```",
                                 f"Your outcome: {f.get('gold_output')}",
                                 f"Required outcome: {f.get('required_output') or 'none of the observed outcomes'}",
                                 f"Why: {f['reason']}"]))
    for f in today_flags:
        blocks.append("\n".join([f"### {f['id']} (behaviour the spec keeps as today)", "```python",
                                 scenario_src(today_script, f["id"]), "```",
                                 f"Required: the outcome {p.display_name} {p.version} gives without the feature. "
                                 f"Why: {f['reason']}"]))
    return "\n\n".join(blocks)


def fix_gold(hdir: Path, name: str, spec: str, test_path: str, tests: str, gold: str, issues: str,
             base_results: dict, source: str) -> dict:
    """Gold-fix agent (from the current gold) for referee scenarios, then the usual gold repair
    loop until the hidden tests pass again. No issues: only the repair loop (after a test fix)."""
    if issues:
        wt_name = f"fix-{name[-40:]}"
        wt = ws.worktree(wt_name)
        try:
            ws.apply(wt, gold)
            prompt = fill("gold", spec=spec, test_path=test_path, tests=tests) + "\n\n" + fill("gold_fix", issues=issues)
            r = llm.agent("gold_fix", prompt, wt, max_turns=120)
            gold = ws.src_only(r.diff or "") or gold
        finally:
            ws.drop_worktree(wt_name)
    return build.stage_gold(hdir, spec, test_path, tests, base_results, source, start_diff=gold)


def reverify(name: str, spec: str, gold: str, sols: list[dict], hdir: Path, source: str) -> dict:
    """Same probe script on the new gold vs the same solver outputs -> blind referee; fresh today probe."""
    script = (hdir / "probe.py").read_text()
    outs = json.loads((hdir / "probe_outputs.json").read_text())
    outs["gold"] = run_probe(f"{name}-rgold", gold, script)
    if "__error__" in outs["gold"]:
        return {"error": "probe failed on the repaired gold: " + outs["gold"]["__error__"][-400:]}
    ids = list(outs["gold"])
    differing = [i for i in ids if any(outs[s["name"]].get(i) != outs["gold"][i] for s in sols if s["name"] in outs)]
    vs = blind_referee(f"{name}-repaired", spec, script, {k: v for k, v in outs.items() if "__error__" not in v},
                       differing, source, ref="gold") if differing else []
    flags = [{"id": v["id"], "verdict": v["verdict"], "reason": v["reason"],
              "required_output": v.get("required_output"), "gold_output": outs["gold"].get(v["id"])}
             for v in vs if v["verdict"] in ("other", "none")]
    rdir = _repaired_dir(hdir)
    rdir.mkdir(parents=True, exist_ok=True)
    today = today_probe(name, spec, gold, source, rdir)
    counts = {k: sum(v["verdict"] == k for v in vs) for k in ("gold", "other", "none", "unspecified")}
    events.say(f"  re-verify: {len(ids)} scenarios, {len(differing)} differ, referee {counts}, "
               f"today flags {len(today.get('flags') or [])}")
    return {"scenarios": len(ids), "differing": len(differing), "verdict_counts": counts,
            "verdicts": [{k: v[k] for k in ("id", "verdict", "required", "impls", "reason")} for v in vs],
            "fairness_flags": flags, "today_probe": today}


def carry_over(run: Path, name: str, reason: str, version: str = "tasks") -> None:
    """Spec + hidden tests byte-identical after a gold-only fix: the graded solver results are the
    same by construction (grading reads only the tests), so copy them to the `repaired` sections."""
    rows = difficulty.history(run)
    for model in ("haiku", "opus"):
        cands = [r for r in rows if r.get("task") == name and r.get("dir") == version and r.get("model") == model
                 and "resolved_at_k" in r]
        if not cands:
            continue
        last = max(cands, key=lambda r: r.get("ts", 0))
        solver = last["section"].split(":")[-1]
        row = {**last, "ts": last.get("ts", 0) + 1e-3, "dir": "repaired",
               "section": difficulty.section("repaired", model, solver),
               "carried_from": last["section"], "carried_reason": reason}
        with llm.LOG_LOCK, open(run / "difficulty_history.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")


def repair(run: Path, tdir: Path, job_tag: str, base_results: dict, max_rounds: int = REPAIR_ROUNDS) -> dict:
    """Audit a hard task as packaged (Haiku + Opus diffs as evidence) and, if anything is flagged,
    repair and re-verify into run/repaired/<task>. Returns status fair | repaired | failed | error
    and `result_stands` (spec + tests byte-identical: the solver results carry over)."""
    name = tdir.name
    hdir = harden_dir(run, tdir)
    rep = audit(run, tdir, job_tag)
    hdir.mkdir(parents=True, exist_ok=True)
    (hdir / "audit_report.json").write_text(json.dumps(rep, indent=1))
    test_flags = rep.get("audit_flags") or []
    gold_flags = rep.get("fairness_flags") or []
    today_flags = (rep.get("today_probe") or {}).get("flags") or []
    out: dict = {"task": name, "flags": {"tests": len(test_flags), "gold": len(gold_flags), "today": len(today_flags)}}
    if rep.get("error") and (rep.get("crashed") or not (test_flags or gold_flags)):
        return {**out, "status": "error", "error": rep["error"]}
    if not (test_flags or gold_flags or today_flags):
        return {**out, "status": "fair"}

    parts = task_parts(tdir)
    source = source_pack(idea_files(idea_for(run, name)))
    sols = solutions(run, name, job_tag, version=tdir.parent.name)
    spec, gold = parts["spec"], parts["gold"]
    tests = (hdir / "tests_audited.py").read_text() if test_flags else parts["tests"]
    script = (hdir / "probe.py").read_text()
    today_script = (hdir / "probe_today.py").read_text() if (hdir / "probe_today.py").exists() else ""
    issues = _issue_text(script, gold_flags, today_script, today_flags)
    out["rounds"] = []
    ev: dict = {}
    v: dict = {}
    for rnd in range(max_rounds):
        ev = fix_gold(hdir, name, spec, parts["test_path"], tests, gold, issues, base_results, source)
        rnd_rep = {"round": rnd + 1, "gold_ok": ev["ok"], "repair_tries": len(ev.get("attempts", [])),
                   "spec_repaired": ev.get("spec_repaired", False)}
        out["rounds"].append(rnd_rep)
        if not ev["ok"]:
            return {**out, "status": "failed", "error": "the gold cannot pass the (audited) hidden tests"}
        gold, tests, spec = ev["gold"], ev["tests"], ev["spec"]
        v = reverify(name, spec, gold, sols, hdir, source)
        rnd_rep.update({k: v.get(k) for k in ("differing", "verdict_counts", "error")})
        if v.get("error"):
            return {**out, "status": "failed", "error": v["error"]}
        left_today = (v["today_probe"] or {}).get("flags") or []
        rnd_rep["left"] = {"gold": len(v["fairness_flags"]), "today": len(left_today)}
        if not v["fairness_flags"] and not left_today and not v["today_probe"].get("error"):
            break
        issues = _issue_text(script, v["fairness_flags"], (_repaired_dir(hdir) / "probe_today.py").read_text(), left_today)
    else:
        return {**out, "status": "failed", "error": f"still flagged after {max_rounds} repair round(s)"}

    old_f2p = json.loads((tdir / "tests" / "fail_to_pass.json").read_text())
    stands = tests == parts["tests"] and spec == parts["spec"] and sorted(ev["f2p"]) == sorted(old_f2p)
    rdir = package(name, spec, parts["test_path"], tests, ev, run / "repaired")
    out.update(status="repaired", result_stands=stands, f2p_before=len(old_f2p), f2p_after=len(ev["f2p"]),
               tests_changed=tests != parts["tests"], spec_changed=spec != parts["spec"],
               structure=structure.check(rdir))
    if tests != parts["tests"]:  # new hidden tests: the shipped spec must still state every asserted value
        out["trace_untraceable"] = build.stage_trace(spec, spec, tests, source)
    mut = mutation.check(rdir, run=run)
    out["mutation"] = {"ok": mut["ok"], "kill_rate": (mut.get("mutants") or {}).get("kill_rate")}
    mpath = run / "mutation_repaired.json"
    with llm.LOG_LOCK:
        allm = json.loads(mpath.read_text()) if mpath.exists() else {}
        allm[name] = mut
        mpath.write_text(json.dumps(allm, indent=1))
    # the certification evidence for the repaired version, shaped like an audit report
    rrep = {"task": name, "version": "repaired", "audit": rep.get("audit", []),
            "audit_applied": [d for d in rep.get("audit", []) if d["verdict"] in ("fix", "drop")],
            **{k: v.get(k) for k in ("scenarios", "differing", "verdict_counts", "verdicts", "today_probe")},
            "fairness_flags": v["fairness_flags"], "repair": out}
    if out.get("trace_untraceable"):
        rrep["error"] = f"audit: {len(out['trace_untraceable'])} repaired test(s) not traceable to the spec"
    rd = _repaired_dir(hdir)
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "audit_report.json").write_text(json.dumps(rrep, indent=1))
    if stands:
        carry_over(run, name, "gold-only fix: instruction.md and hidden tests byte-identical", tdir.parent.name)
    events.say(f"  repaired: result_stands={stands} F2P {len(old_f2p)} -> {len(ev['f2p'])} "
               f"tests_changed={out['tests_changed']} mutation ok={mut['ok']}")
    return out


def post_audit(run: Path, rdir: Path, job_tag: str) -> dict:
    """Strict audit of a repaired task on its OWN fresh solver diffs (after a test-changing repair
    and a fresh k=3). Merged into harden/<task>@repaired/audit_report.json; a flag here fails
    certification (no further repair round)."""
    rep = audit(run, rdir, job_tag)
    path = harden_dir(run, rdir) / "audit_report.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    merged = {**rep, "version": "repaired", "repair": old.get("repair"), "audit_before_repair": old.get("audit"),
              "audit_applied": old.get("audit_applied"), "post_recheck_audit": True}
    if old.get("error", "").startswith("audit:") and not rep.get("error"):
        merged["error"] = old["error"]  # e.g. repaired tests not traceable
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(merged, indent=1))
    flags = {"tests": len(rep.get("audit_flags") or []), "gold": len(rep.get("fairness_flags") or []),
             "today": len((rep.get("today_probe") or {}).get("flags") or [])}
    events.say(f"  post-recheck audit: flags={flags}")
    return {"flags": flags, "error": rep.get("error")}
