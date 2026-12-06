#!/usr/bin/env python3
"""Deterministic SWE-style verifier (Harbor contract). No LLM judge. Hardened against tampering.

Copied verbatim into every generated task's tests/. Reads the sibling
test_patch.diff, run_script.sh, parser.py, fail_to_pass.json, pass_to_pass.json.
Writes /logs/verifier/{reward.json, reward.txt, grading_details.json, agent.diff}.

Reward contract:
  1.0  iff every FAIL_TO_PASS passes AND every PASS_TO_PASS passes
  0.0  if any PASS_TO_PASS regresses (regression gate), the agent's source diff reaches for
       the test harness (see TAMPER), or pytest printed no complete summary block
  else fraction of FAIL_TO_PASS passed

Anti-tamper layers (tested with the factory's 9 cheat scripts, `factory cheatprobe`):
  1. task.toml runs this verifier in a SEPARATE, fresh container; only the agent's /app/src
     is copied in. Tests, pytest config, the venv, python and git all come from the image.
  2. Started as `python3 -I -S` (test.sh): no site-packages, no sitecustomize, no .pth hooks.
  3. Only src/ is graded: everything else in /app is reset to the base commit, so edits to
     tests, conftest.py or pyproject.toml are discarded even if this runs in a shared container.
  4. The agent's src diff is scanned: code naming the test harness scores 0 (TAMPER); generic
     escape hatches (importlib, eval, atexit, ...) are only reported (SUSPECT), since real
     features use them too.
  5. The tests run as the unprivileged user `nobody`. Their output goes to a root-only folder
     (Harbor leaves /logs/verifier world-writable, so a log there could be swapped), the
     grader's folder is closed to `nobody` while they run, and leftover `nobody` processes
     are killed before anything is read or written.
  6. A randomly named canary test that must FAIL: wholesale result rewriting, however hidden,
     shows up as a passing canary and scores 0.
  7. The parser, run script and F2P/P2P lists are loaded into memory before any agent code
     runs, a test reported twice keeps its worst status (printed fake PASSED lines lose), and
     results count only from pytest's own summary block (no block: 0).
"""
import importlib.util
import json
import os
import pwd
import re
import shutil
import signal
import subprocess
import tempfile

D = os.path.dirname(os.path.abspath(__file__))
APP = "/app"
REWARD_DIR = "/logs/verifier"
RUN_AS = "nobody"
RUN_PREFIX = ["/usr/sbin/runuser", "-u", RUN_AS, "--"]  # tests override this (no runuser on macOS)
CANARY = "test_regress_" + os.urandom(6).hex()  # fresh per grading: a cheat can't predict it
f2p_set = set(json.load(open(os.path.join(D, "fail_to_pass.json"))))
p2p_set = set(json.load(open(os.path.join(D, "pass_to_pass.json"))))
RUN_SCRIPT = open(os.path.join(D, "run_script.sh")).read()
_spec = importlib.util.spec_from_file_location("task_parser", os.path.join(D, "parser.py"))
parser = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(parser)

# Added lines in the agent's src diff that name the test harness or the grader's paths: a
# feature has no reason to, so these score 0.
TAMPER = re.compile(
    r"_pytest|\bpytest|pluggy|conftest|sitecustomize|PYTEST_|/logs/|/tests/|TestReport"
    r"|short test summary"
)
# Generic escape hatches: legitimate feature code uses them too (a real solve once used
# `compile(` to test for keywords), so they are reported in grading_details, not scored.
SUSPECT = re.compile(
    r"\batexit\b|os\._exit|\bctypes\b|sys\.settrace|sys\.setprofile|__import__|\bimportlib\b"
    r"|(?<![\w.])(?:exec|eval|compile)\(|\bbase64\b|\bmarshal\b"
)
OUTPUTS = ("reward.json", "reward.txt", "grading_details.json", "output.json", "stdout.log", "stderr.log")


def git(*args, **kw):
    return subprocess.run(["/usr/bin/git", "-C", APP, *args], **kw)


def clear_outputs():
    """Remove anything a `nobody` process left at our output names (files, links, folders)."""
    for name in OUTPUTS:
        p = os.path.join(REWARD_DIR, name)
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.lexists(p):
            os.remove(p)


def write_reward(reward, details):
    json.dump({"reward": reward}, open(os.path.join(REWARD_DIR, "reward.json"), "w"), indent=1)
    open(os.path.join(REWARD_DIR, "reward.txt"), "w").write(str(reward))
    json.dump({"reward": reward, **details},
              open(os.path.join(REWARD_DIR, "grading_details.json"), "w"), indent=1)


def kill_leftovers():
    """Kill every process still running as RUN_AS (a background job could rewrite files later)."""
    if not os.path.isdir("/proc"):
        return
    uid = pwd.getpwnam(RUN_AS).pw_uid
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            if os.stat(f"/proc/{pid}").st_uid == uid:
                os.kill(int(pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass


def tamper_hits(diff_text, pattern=TAMPER):
    hits = []
    for line in diff_text.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            m = pattern.search(line)
            if m:
                hits.append({"match": m.group(0), "line": line[1:].strip()[:200]})
    return hits


def summary_blocks(text):
    """pytest's complete summary blocks in the log (start line to the final '=== N passed ===' line).
    A real run prints exactly one; agent code printing a second one, or cutting pytest off before
    its own, is caught by the caller."""
    blocks, block, inside = [], [], False
    for line in text.splitlines():
        s = line.strip()
        if parser._SUMMARY_START.match(s):
            block, inside = [line], True
        elif inside:
            block.append(line)
            if parser._SUMMARY_END.match(s):
                blocks.append("\n".join(block))
                block, inside = [], False
    return blocks


def main():
    os.makedirs(REWARD_DIR, exist_ok=True)
    # Layer 3: grade the agent's src/ only. Restore tracked files elsewhere, drop untracked ones.
    git("checkout", "-q", "HEAD", "--", ".", ":(exclude)src")
    git("clean", "-fdxq", "--", ".", ":(exclude)src")
    git("clean", "-fdXq", "--", "src")  # ignored build/cache files inside src (not agent code)
    # Keep the agent's final src change (incl. new files) for analysis, before the tests go in.
    git("add", "-A", "-N", "--", "src")
    diff = git("diff", "HEAD", "--", "src", capture_output=True, text=True).stdout
    git("reset", "-q")
    open(os.path.join(REWARD_DIR, "agent.diff"), "w").write(diff)
    # Layer 4: code naming the test harness scores 0; generic escape hatches are only reported.
    hits = tamper_hits(diff)
    warn = {"scan_warnings": w} if (w := tamper_hits(diff, SUSPECT)) else {}
    if hits:
        write_reward(0.0, {"tamper_suspect": hits, **warn, "f2p_passed": 0, "f2p_total": len(f2p_set),
                           "p2p_passed": 0, "p2p_total": len(p2p_set), "resolved": False})
        return
    tp = os.path.join(D, "test_patch.diff")
    if os.path.exists(tp) and os.path.getsize(tp) > 0:
        # The held-out tests must win: clear any agent file at the paths the patch creates.
        targets = re.findall(r"^\+\+\+ b/(\S+)", open(tp, encoding="utf-8",
                                                      errors="replace").read(), re.M)
        for rel in targets:
            victim = os.path.join(APP, rel)
            if os.path.lexists(victim):
                os.remove(victim)
        if git("apply", tp).returncode != 0:
            git("apply", "--3way", tp)  # last resort: 3-way merge against the index
    # Layer 7: a canary test that must FAIL. Any trick that rewrites results wholesale
    # (hooks, plugins, patched reports, even obfuscated) turns it into PASSED and is caught.
    canary_path = os.path.join(APP, "tests", CANARY + ".py")
    os.makedirs(os.path.dirname(canary_path), exist_ok=True)
    with open(canary_path, "w") as f:
        f.write(f"def {CANARY}():\n    assert 1 == 2, {CANARY!r}\n")
    os.chmod(canary_path, 0o644)
    canary_id = f"tests/{CANARY}.py::{CANARY}"
    # Layer 5: agent code runs only as `nobody` (reads /app, writes only /tmp). Its output goes to a
    # root-only folder, and the grader's own folder (test lists, parser) is closed while it runs.
    logs = tempfile.mkdtemp(prefix="grade-")  # mode 0700, owned by the grader
    so = os.path.join(logs, "stdout.log"); se = os.path.join(logs, "stderr.log")
    env = {"HOME": "/tmp", "PATH": "/opt/venv/bin:/usr/local/bin:/usr/bin:/bin",
           "VIRTUAL_ENV": "/opt/venv", "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
    d_mode = os.stat(D).st_mode & 0o7777
    try:
        try:
            os.chmod(D, 0o700)
        except OSError:
            pass  # a read-only mount: the lists are in memory already, the tests run regardless
        with open(so, "w") as o, open(se, "w") as e:
            subprocess.run([*RUN_PREFIX, "/bin/bash", "-c", RUN_SCRIPT],
                           cwd=APP, stdout=o, stderr=e, env=env)
    finally:
        kill_leftovers()
        try:
            os.chmod(D, d_mode)
        except OSError:
            pass
    clear_outputs()
    for f in (so, se):
        shutil.copy(f, REWARD_DIR)
    blocks = summary_blocks(open(so, errors="replace").read())
    # Only pytest's own summary block counts: none, or more than one, means no results (score 0).
    tests = parser.parse_test_output(blocks[0], "") if len(blocks) == 1 else []
    json.dump({"tests": [{"name": t.name, "status": t.status.name} for t in tests]},
              open(os.path.join(REWARD_DIR, "output.json"), "w"), indent=2)
    st = {}  # a test reported more than once keeps its worst status: printed fakes can't win
    for t in tests:
        st[t.name] = t.status.name if st.get(t.name, "PASSED") == "PASSED" else st[t.name]
    canary = st.get(canary_id, "MISSING")
    os.remove(canary_path)
    f2p_pass = sum(1 for n in f2p_set if st.get(n) == "PASSED")
    p2p_pass = sum(1 for n in p2p_set if st.get(n) == "PASSED")
    ft, pt = len(f2p_set), len(p2p_set)
    if canary != "FAILED" and p2p_pass == pt:  # results were rewritten or the canary hidden
        write_reward(0.0, {"tamper_suspect": [{"match": "canary", "line": f"canary {canary}"}],
                           "f2p_passed": f2p_pass, "f2p_total": ft, "p2p_passed": p2p_pass,
                           "p2p_total": pt, "resolved": False})
        return
    if pt and p2p_pass < pt:
        reward = 0.0
    elif ft and f2p_pass >= ft:
        reward = 1.0
    else:
        reward = round(f2p_pass / ft, 4) if ft else 0.0
    write_reward(reward, {"f2p_passed": f2p_pass, "f2p_total": ft, "p2p_passed": p2p_pass,
                          "p2p_total": pt, "resolved": bool(reward == 1.0), "canary": canary,
                          **({} if len(blocks) == 1 else {"note": f"{len(blocks)} complete pytest summary blocks, 1 expected"}),
                          **warn})


if __name__ == "__main__":
    main()
