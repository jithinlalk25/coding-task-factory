"""Build stages for one candidate: spec -> blind tests -> guard precheck -> gold agent (+ repair) ->
fast gates (gold / nop / regression in Docker) -> lean spec + traceability -> mutation repair.

The generation logic: fixed prompts, fixed stage order, fixed gate rules.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from task_factory import context, events, llm, workspace as ws
from task_factory.gates import mutation
from task_factory.pipeline.plan import constraints
from task_factory.pipeline.prompting import fill

GOLD_TRIES = 3  # first attempt + 2 repairs
MIN_F2P = 5
CODE_SCHEMA = {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}
TRACE_SCHEMA = {
    "type": "object",
    "properties": {"untraceable": {"type": "array", "items": {
        "type": "object",
        "properties": {"test": {"type": "string"}, "assertion": {"type": "string"},
                       "reason": {"type": "string"}, "in_full_spec": {"type": "boolean"}},
        "required": ["test", "assertion", "reason", "in_full_spec"]}}},
    "required": ["untraceable"],
}
REPAIR_SCHEMA = {
    "type": "object",
    "properties": {
        "decisions": {"type": "array", "items": {
            "type": "object",
            "properties": {"test": {"type": "string"},
                           "verdict": {"type": "string", "enum": ["keep", "fix", "drop"]},
                           "reason": {"type": "string"}},
            "required": ["test", "verdict", "reason"]}},
        "code": {"type": "string"},
    },
    "required": ["decisions", "code"],
}
MUT_SCHEMA = {
    "type": "object",
    "properties": {"parts": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "verdict": {"type": "string", "enum": ["covered", "unspecified"]},
                       "reason": {"type": "string"}, "test_code": {"type": "string"}},
        "required": ["id", "verdict", "reason", "test_code"]}},
        "imports": {"type": "array", "items": {"type": "string"}}},
    "required": ["parts", "imports"],
}


# ---------------------------------------------------------------- test files
def guard_path(test_path: str) -> str:
    return context.get().lang.guard_path(test_path)


def split_guards(tests: str) -> tuple[str, str]:
    f = context.get()
    return f.lang.split_guards(tests, f.pack.display_name)


def write_tests(wt: Path, test_path: str, tests: str) -> list[str]:
    """Write the hidden tests into a worktree as feature file + guard file. Returns the paths."""
    feature, guard = split_guards(tests)
    (wt / test_path).write_text(feature)
    paths = [test_path]
    if guard:
        (wt / guard_path(test_path)).write_text(guard)
        paths.append(guard_path(test_path))
    return paths


def new_test_ids(results: dict, test_path: str) -> list[str]:
    return sorted(n for n in results if n.startswith((test_path + "::", guard_path(test_path) + "::")))


def short_name(test_id: str) -> str:
    """`path::Class::test_x[param]` -> `test_x` / the top-level name used for dropping."""
    return test_id.rsplit("::", 1)[-1].split("[", 1)[0]


def failures_text(res: dict, names: list[str], limit: int = 12000) -> str:
    log = res.get("__log__", "")
    if not ws.statuses(res):  # no test ran at all: the error is at the end of the log (stderr)
        return ("No test ran: the change breaks importing the package or loading the test session.\n\n"
                + log[-limit:])
    bad = [n for n in names if res.get(n) != "PASSED"]
    head = "Not passing:\n" + "\n".join(f"- {n}: {res.get(n, 'MISSING')}" for n in bad)
    # pytest --tb=short failure blocks are between the FAILURES banner and the summary
    m = re.search(r"(?s)=+ (FAILURES|ERRORS) =+(.*?)(=+ short test summary)", log)
    body = m.group(2) if m else log
    return (head + "\n\n" + body)[:limit]


# ---------------------------------------------------------------- fast gates (Docker)
def evaluate(wt_name: str, test_path: str, tests: str, gold: str, base_results: dict) -> dict:
    """Gold / nop / regression in Docker. Returns the test lists and the verdict `ok`."""
    wt = ws.worktree(wt_name)
    try:
        paths = write_tests(wt, test_path, tests)
        nop = ws.run_tests(wt)
        base_ok = [n for n, s in base_results.items() if s == "PASSED"]
        nop_ok = sum(nop.get(n) == "PASSED" for n in base_ok)
        if nop_ok < 0.5 * len(base_ok):  # the base is untouched here: this is Docker, not the candidate
            raise ws.RunAbort(f"nop run broken: {nop_ok}/{len(base_ok)} base tests passed")
        ws.apply(wt, gold)
        gold_res = ws.run_tests(wt)
    finally:
        ws.drop_worktree(wt_name)
    if not ws.statuses(gold_res):
        # Nothing ran (e.g. the gold breaks `import click`, which conftest needs). Docker is fine: the
        # nop run just passed. This gold (or mutant) fails; the log goes back to the gold agent.
        return {"new": [], "failing_new": [], "collect_err": True, "f2p": [], "p2p": [], "regress": [],
                "gold_res": gold_res, "guard_f2p": [], "ok": False, "no_results": True}
    new = new_test_ids(gold_res, test_path)
    failing_new = [n for n in new if gold_res[n] != "PASSED"]
    # tests that failed collection under gold do not appear by name: catch a file-level error
    collect_err = any(gold_res.get(p) == "ERROR" for p in paths) or not new
    f2p = [n for n in new if gold_res[n] == "PASSED" and nop.get(n) != "PASSED"]
    # a guard checks EXISTING behaviour: if it fails on base it is a broken guard, not a feature test
    guard_f2p = [n for n in f2p if n.startswith(guard_path(test_path) + "::")]
    p2p_new = [n for n in new if gold_res[n] == "PASSED" and nop.get(n) == "PASSED"]
    regress = [n for n in base_ok if gold_res.get(n) != "PASSED"]
    p2p = sorted(set(base_ok) - set(regress)) + p2p_new
    return {"new": new, "failing_new": failing_new, "collect_err": collect_err, "f2p": f2p,
            "p2p": p2p, "regress": regress, "gold_res": gold_res, "guard_f2p": guard_f2p,
            "ok": not failing_new and not collect_err and not regress and not guard_f2p and len(f2p) >= MIN_F2P}


def report_fast_gates(ev: dict) -> None:
    """gold / nop / regression gate events for one evaluation."""
    if ev.get("no_results"):
        events.gate("gold", "fail", "no test ran with the gold (it breaks importing the package or the test session)")
        return
    events.gate("gold", "pass" if not ev["failing_new"] and not ev["collect_err"] else "fail",
                f"{len(ev['failing_new'])} new test(s) fail with the gold" + (", collection error" if ev["collect_err"] else ""))
    events.gate("nop", "pass" if len(ev["f2p"]) >= MIN_F2P and not ev["guard_f2p"] else "fail",
                f"{len(ev['f2p'])} fail-to-pass (need {MIN_F2P}), {len(ev['guard_f2p'])} guard(s) fail on base")
    events.gate("regression", "pass" if not ev["regress"] else "fail", f"{len(ev['regress'])} existing test(s) broken")


# ---------------------------------------------------------------- LLM stages
def stage_spec(idea: dict, source: str) -> str:
    view = {k: idea[k] for k in ("title", "summary", "interactions", "breakage_risks") if k in idea}
    return llm.ask("spec", fill("spec", idea=json.dumps(view, indent=1), source=source)).text.strip() + "\n"


def stage_tests(spec: str, test_path: str, source: str, guards: list[str] | None = None,
                coverage: str = "- (none: cover the spec's rules)") -> str:
    f = context.get()
    g = "\n".join(f"- {x}" for x in guards) if guards else "- (use the spec's Compatibility section)"
    conftest = f.paths.repo / f.pack.test_dir / "conftest.py"
    r = llm.ask("tests", fill("tests", spec=spec, test_path=test_path,
                              conftest=conftest.read_text() if conftest.exists() else "",
                              constraints=constraints(), source=source, guards=g, coverage=coverage),
                schema=CODE_SCHEMA)
    return r.data["code"].rstrip() + "\n"


def stage_lean(spec: str, test_path: str, tests: str, missing: list[dict] | None = None) -> str:
    miss = ""
    if missing:
        miss = ("5. A previous version of your text left these asserted values out. Include them:\n"
                + "\n".join(f"   - {m['test']}: {m['assertion']} ({m['reason']})" for m in missing) + "\n")
    return llm.ask("spec_lean", fill("spec_lean", spec=spec, test_path=test_path, tests=tests,
                                     missing=miss)).text.strip() + "\n"


def stage_trace(spec: str, full_spec: str, tests: str, source: str) -> list[dict]:
    r = llm.ask("trace", fill("trace", spec=spec, full_spec=full_spec, tests=tests, source=source),
                schema=TRACE_SCHEMA, kind="gen")
    return r.data["untraceable"]


def stage_tests_repair(spec: str, test_path: str, tests: str, issues: list[str], failures: str,
                       source: str, inputs: dict | None = None) -> tuple[str, list[dict]]:
    """Independent referee (not the gold author): fix/drop/keep disputed tests vs the spec.
    `inputs` only changes the cache key (an independent second opinion on the same question)."""
    r = llm.ask("tests_repair", fill("tests_repair", spec=spec, test_path=test_path, tests=tests,
                                     issues="\n".join(f"- {i}" for i in issues) or "(none)",
                                     failures=failures, constraints=constraints(), source=source),
                schema=REPAIR_SCHEMA, inputs=inputs)
    return r.data["code"].rstrip() + "\n", r.data["decisions"]


def stage_spec_repair(spec: str, regress: list[str], issues: list[str], failures: str, source: str) -> str:
    r = llm.ask("spec_repair", fill("spec_repair", spec=spec,
                                    regressions="\n".join(f"- {n}" for n in regress[:40]),
                                    issues="\n".join(f"- {x}" for x in issues) or "(none given)",
                                    failures=failures, source=source))
    return r.text.strip() + "\n"


def lean_and_trace(cdir: Path, spec: str, test_path: str, tests: str, ev: dict, source: str,
                   base_results: dict) -> dict:
    """Lean spec from the long spec + tests, then the traceability gate on both variants.
    Untraceable values the long spec has -> rewrite the lean spec once.
    Untraceable even in the long spec -> independent test referee (fix/drop), re-check gold."""
    out: dict = {"rounds": []}
    lean = stage_lean(spec, test_path, tests)
    un = stage_trace(lean, spec, tests, source)
    out["rounds"].append({"lean_words": len(lean.split()), "untraceable": len(un),
                          "in_full": sum(u["in_full_spec"] for u in un)})
    if any(u["in_full_spec"] for u in un):
        lean = stage_lean(spec, test_path, tests, [u for u in un if u["in_full_spec"]])
        un = stage_trace(lean, spec, tests, source)
        out["rounds"].append({"lean_words": len(lean.split()), "untraceable": len(un),
                              "in_full": sum(u["in_full_spec"] for u in un)})
    if un:
        claims = [f"{u['test']}: asserts {u['assertion']}, which the spec does not state ({u['reason']})" for u in un]
        tests, decisions = stage_tests_repair(lean, test_path, tests, claims, "(no failures: traceability audit)", source)
        out["test_repair"] = decisions
        gold = ev["gold"]
        ev = evaluate(f"eval-{cdir.name}", test_path, tests, gold, base_results)
        ev["gold"] = gold
        un2 = stage_trace(lean, spec, tests, source)
        out["rounds"].append({"lean_words": len(lean.split()), "untraceable": len(un2), "after_test_repair": True})
        out["still_untraceable"] = un2
    out.update(lean=lean, tests=tests, ev=ev)
    return out


def guard_precheck(cdir: Path, spec: str, test_path: str, tests: str, source: str) -> tuple[str, dict]:
    """Guards alone on the unmodified repo (Docker, seconds) BEFORE the gold. Failing guards go to
    the test referee once; any still failing are dropped (guards are optional, features not)."""
    f = context.get()
    rep: dict = {}
    bad: list[str] = []
    gp = guard_path(test_path)
    for rnd in range(2):
        _, guard = split_guards(tests)
        if not guard:
            return tests, rep
        name = f"guard-{cdir.name}"
        wt = ws.worktree(name)
        try:
            (wt / gp).write_text(guard)
            res = ws.run_tests(wt, [gp])
        finally:
            ws.drop_worktree(name)
        ids = [n for n in res if n.startswith(gp + "::")]
        bad = [n for n in ids if res[n] != "PASSED"]
        if res.get(gp) == "ERROR" or not ids:
            bad = bad or [gp + " (collection error)"]
        rep.setdefault("rounds", []).append({"guards": len(ids), "failing_on_base": bad})
        if not bad:
            return tests, rep
        if rnd == 0:
            events.say(f"guard precheck: {len(bad)} guard(s) fail on base -> test referee")
            claims = [f"{n}: this existing-behaviour guard FAILS on unmodified {f.pack.display_name} "
                      f"{f.pack.version}, so it does not describe existing behaviour (fix it to match the "
                      "real source, or drop it)" for n in bad]
            tests, decisions = stage_tests_repair(spec, test_path, tests, claims, failures_text(res, bad), source)
            rep["repair"] = decisions
            (cdir / "tests_after_guard_repair.py").write_text(tests)
    names = {short_name(n) for n in bad if "::" in n}
    rep["dropped"] = sorted(names)
    events.say(f"guard precheck: dropping {len(names)} guard(s) still failing on base")
    return (f.lang.drop_tests(tests, names) if names else tests), rep


def stage_gold(cdir: Path, spec: str, test_path: str, tests: str, base_results: dict,
               source: str, start_diff: str = "") -> dict:
    """Gold agent + repair rounds. Disputed tests go to an independent referee (tests_repair).
    Spec-conflict fast path: if the gold keeps breaking EXISTING tests and says the spec requires
    it, the spec is repaired once (new behaviour made opt-in), the hidden tests are re-refereed
    against the new spec, and the gold is repaired from where it is.
    With `start_diff`, start from that existing gold and only repair it if it fails.
    Returns ev with the final gold, tests and spec."""
    f = context.get()
    test_dir = f.pack.test_dir
    spec_repaired = False
    wt_name = f"gold-{cdir.name}"
    wt = ws.worktree(wt_name)
    prompt = fill("gold", spec=spec, test_path=test_path, tests=tests)
    attempts: list[dict] = []
    ev: dict = {}
    gold = ""
    try:
        if start_diff:
            ws.apply(wt, start_diff)
            ev = evaluate(f"eval-{cdir.name}", test_path, tests, start_diff, base_results)
            if ev["ok"]:
                ev.update(gold=start_diff, attempts=[], tests=tests, spec=spec, spec_repaired=False)
                return ev
            prompt += "\n\n" + fill("gold_repair", failures=failures_text(ev["gold_res"], ev["failing_new"] + ev["regress"]))
        for i in range(GOLD_TRIES):
            r = llm.agent("gold", prompt, wt, max_turns=120)  # composite golds span 3+ files
            gold = ws.src_only(r.diff or "")
            ev = evaluate(f"eval-{cdir.name}", test_path, tests, gold, base_results)
            issues = re.findall(r"(?m)^TEST_ISSUE: (.+)$", r.text)
            att = {"try": i + 1, "f2p": len(ev["f2p"]), "failing_new": len(ev["failing_new"]),
                   "regress": len(ev["regress"]), "collect_err": ev["collect_err"],
                   "test_issues": issues, "cost_usd": r.cost_usd, "cached": r.cached}
            attempts.append(att)
            events.say(f"gold try {i + 1}: f2p={len(ev['f2p'])} failing={len(ev['failing_new'])} "
                       f"regress={len(ev['regress'])} issues={len(issues)} ${r.cost_usd:.2f}"
                       f"{' (cached)' if r.cached else ''}")
            if ev["ok"]:
                break
            events.stage("gold", "retry", detail=f"try {i + 1}: {len(ev['failing_new'])} failing, "
                                                 f"{len(ev['regress'])} regressions")
            existing_issues = [x for x in issues if x.startswith(f"{test_dir}/") and not x.startswith(test_path)]
            if ev["regress"] and existing_issues and not spec_repaired:
                spec_repaired = True
                fails = failures_text(ev["gold_res"], ev["regress"])
                spec = stage_spec_repair(spec, ev["regress"], existing_issues, fails, source)
                (cdir / "instruction_repaired.md").write_text(spec)
                claim = [f"The spec was revised so existing {f.pack.display_name} behaviour stays unchanged (see the "
                         "Compatibility section). Fix or drop every test that asserts behaviour the "
                         "revised spec no longer requires; keep the rest byte for byte."]
                tests, decisions = stage_tests_repair(spec, test_path, tests, claim, "(no failures: spec revision)", source)
                att["spec_repair"] = {"regress": len(ev["regress"]), "test_verdicts": [d["verdict"] for d in decisions]}
                ev = evaluate(f"eval-{cdir.name}", test_path, tests, gold, base_results)
                events.say(f"  spec repaired ({att['spec_repair']['regress']} regressions); tests "
                           f"{att['spec_repair']['test_verdicts']}: f2p={len(ev['f2p'])} "
                           f"failing={len(ev['failing_new'])} regress={len(ev['regress'])}")
                if ev["ok"]:
                    break
            new_issues = [x for x in issues if not x.startswith(f"{test_dir}/test_") or x.startswith(test_path)]
            if new_issues and ev["failing_new"]:
                tests, decisions = stage_tests_repair(spec, test_path, tests, new_issues,
                                                      failures_text(ev["gold_res"], ev["failing_new"]), source)
                att["test_repair"] = decisions
                (cdir / f"tests_after_repair_{i + 1}.py").write_text(tests)
                verdicts = [d["verdict"] for d in decisions]
                ev = evaluate(f"eval-{cdir.name}", test_path, tests, gold, base_results)
                att["after_test_repair"] = {"f2p": len(ev["f2p"]), "failing_new": len(ev["failing_new"]),
                                            "regress": len(ev["regress"])}
                events.say(f"  test repair {verdicts}: f2p={len(ev['f2p'])} "
                           f"failing={len(ev['failing_new'])} regress={len(ev['regress'])}")
                if ev["ok"]:
                    break
            if not gold.strip():
                fails = f"The working tree has no changes under {f.pack.source_dir}/. Implement the feature."
            else:
                fails = failures_text(ev["gold_res"], ev["failing_new"] + ev["regress"])
            new_prompt = fill("gold", spec=spec, test_path=test_path, tests=tests) + "\n\n" + \
                fill("gold_repair", failures=fails)
            if new_prompt == prompt:  # same tests, same failures: another round would replay
                break
            prompt = new_prompt
    finally:
        ws.drop_worktree(wt_name)
    (cdir / "gold_attempts.json").write_text(json.dumps(attempts, indent=1))
    ev.update(gold=gold, attempts=attempts, tests=tests, spec=spec, spec_repaired=spec_repaired)
    return ev


def mutation_repair(cdir: Path, shipped: str, full_spec: str, test_path: str, tests: str, ev: dict,
                    source: str, base_results: dict, mut: dict) -> dict:
    """Mutation gate, repair mode. Gold hunks no graded test notices go to a test writer:
    `covered` (the shipped spec states a behaviour the hunk produces) -> one new test, kept only
    if it passes on the gold and the trace gate finds it traceable; `unspecified` -> the hunk is
    pruned from the gold if the whole suite still passes without it (the reference keeps no
    dead code). Returns tests, ev (with gold) and a report; the caller re-runs the gate after."""
    lang = context.get().lang
    gold = ev["gold"]
    surv = [f"{h['file']}#{h['idx']}" for h in mut["hunks"]["survived"]]
    hunks = {f"{h['file']}#{h['idx']}": h for h in mutation.split_hunks(gold)}
    blocks = "\n\n".join(f"### {sid}\n```diff\n{hunks[sid]['hunk']}```" for sid in surv if sid in hunks)
    r = llm.ask("tests_mutation", fill("tests_mutation", spec=shipped, tests=tests, hunks=blocks),
                schema=MUT_SCHEMA, inputs={"cand": cdir.name})
    parts = {x["id"]: x for x in r.data["parts"] if x["id"] in hunks}
    rep: dict = {"survived": surv, "verdicts": {k: v["verdict"] for k, v in parts.items()}}
    code = tests
    new = [v["test_code"].strip() for v in parts.values() if v["verdict"] == "covered" and v["test_code"].strip()]
    if new:
        before = lang.test_names(tests)
        code = lang.add_tests(tests, new, r.data["imports"], "Mutation coverage")
        added = lang.test_names(code) - before
        ev2 = evaluate(f"mut-{cdir.name}", test_path, code, gold, base_results)
        bad = {short_name(n) for n in ev2["failing_new"]} & added
        un = stage_trace(shipped, full_spec, code, source)
        bad |= {short_name(u["test"]) for u in un} & added
        if bad:
            code = lang.drop_tests(code, bad)
        rep.update(tests_added=sorted(added - bad), tests_dropped=sorted(bad))
    # prune unspecified hunks the whole suite does not need (all at once, else one by one)
    prune = [hunks[sid] for sid, v in parts.items() if v["verdict"] == "unspecified"]
    pruned: list[dict] = []

    def without(g: str, hs: list[dict]) -> str | None:
        name = f"prune-{cdir.name}"
        wt = ws.worktree(name)
        try:
            ws.apply(wt, g)
            for h in hs:
                if not ws.apply_ok(wt, h["header"] + h["hunk"], reverse=True):
                    return None
            return ws.worktree_diff(wt)
        finally:
            ws.drop_worktree(name)

    for group in ([prune] if len(prune) > 1 else []) + [[h] for h in prune]:
        todo = [h for h in group if all(h is not x for x in pruned)]
        if not todo:
            continue
        g2 = without(gold, todo)
        if g2 is None:
            continue
        if evaluate(f"mut-{cdir.name}", test_path, code, g2, base_results)["ok"]:
            gold = g2
            pruned += todo
            if len(group) > 1:
                break
    rep["pruned"] = [f"{h['file']}#{h['idx']}: {h['preview']}" for h in pruned]
    ev_final = evaluate(f"mut-{cdir.name}", test_path, code, gold, base_results)
    ev_final["gold"] = gold
    return {"tests": code, "ev": ev_final, "report": rep}
