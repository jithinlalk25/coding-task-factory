"""The `factory` command: setup · doctor · run · validate · benchmark · export · report · ui · cheatprobe · pack."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from task_factory import context

DEFAULTS = {"n": 1, "seed": 1, "k": 3, "workers": 3}


def _new_run_id() -> str:
    return time.strftime("r-%Y%m%d-%H%M%S")


def _add_run_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--run-id", default=None, help="run folder name under runs/ (default: r-<timestamp>); "
                                                  "an existing id resumes from the LLM cache")
    p.add_argument("--n", type=int, default=DEFAULTS["n"], help="candidates to plan (default 1)")
    p.add_argument("--seed", type=int, default=DEFAULTS["seed"], help="cell order seed")
    p.add_argument("--cells", default="", help="comma list of cells (default: all, seeded order, cycled)")
    p.add_argument("--k", type=int, default=DEFAULTS["k"], help="Haiku trials per task (the difficulty rule uses 3)")
    p.add_argument("--no-solver", action="store_true", help="no Haiku trials (same as --k 0); Harbor still checks each package")
    p.add_argument("--workers", type=int, default=DEFAULTS["workers"], help="candidates built in parallel")
    p.add_argument("--gen-model", default=None, metavar="MODEL",
                   help="generation model: opus (default), haiku (a cheap wiring test, not for real tasks) or a model id")
    p.add_argument("--max-usd", type=float, default=None, metavar="USD",
                   help="spending limit for this run id: no new API call, agent turn or solver check starts once billed "
                        "spend reaches it (the run then stops; valid tasks are kept). Default: no limit")
    p.add_argument("--fresh", action="store_true", help="ignore cached LLM results (still writes them)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="factory", description="Coding Task Factory: a repo -> validated Harbor task packages.")
    ap.add_argument("--pack", default=None, help="repo pack name under packs/ or a path (default: FACTORY_PACK or the only pack)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("doctor", help="check Docker, Harbor, keys, repo checkout, env image")
    p.add_argument("--json", action="store_true", help="machine-readable output")

    p = sub.add_parser("setup", help="clone the repo, build the env image, run the base suite, novelty caches")
    p.add_argument("--rebuild", action="store_true", help="rebuild the Docker images")
    p.add_argument("--refresh-issues", action="store_true",
                   help="fetch the issue/PR titles from GitHub again instead of using the pack's snapshot")

    p = sub.add_parser("run", help="one pipeline run into runs/<run_id>/")
    _add_run_args(p)

    p = sub.add_parser("validate", help="structure check + Harbor oracle (1.0) + nop (0.0) on task folders")
    p.add_argument("paths", nargs="+", type=Path, help="task folders (or folders of task folders)")
    p.add_argument("--no-harbor", action="store_true", help="structure check only")
    p.add_argument("--out", type=Path, default=None, help="output folder (default .factory/validate/<timestamp>)")

    p = sub.add_parser("benchmark", help="the standard Harbor solver setup (terminus-2 + Haiku 5.5, k=3) on packaged task folders")
    p.add_argument("paths", nargs="+", type=Path, help="task folders (or folders of task folders)")
    p.add_argument("--k", type=int, default=None,
                   help="trials per task (default: 3 for haiku, the difficulty rule; 1 for opus, like the pipeline)")
    p.add_argument("--model", choices=["haiku", "opus"], default="haiku",
                   help="haiku = terminus-2 + Haiku 5.5 on ANTHROPIC_API_KEY; opus = the spec-only claude-code solve")
    p.add_argument("--out", type=Path, default=None,
                   help="benchmark folder, reused to resume (default .factory/bench/<model>-k<k>)")
    p.add_argument("--into", type=Path, default=None,
                   help="export folder (e.g. dataset) to add the trajectory rollouts, labels and certification to")

    p = sub.add_parser("export", help="run folders -> the export layout")
    p.add_argument("run_dirs", nargs="+", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cheatprobe", type=Path, action="append", default=[], metavar="DIR",
                   help="a `factory cheatprobe` output folder (repeatable): evidence/_dataset/cheat_probe.json")
    p.add_argument("--selfcheck", type=Path, default=None, metavar="DIR",
                   help="Harbor oracle and nop runs on the exported packages, as DIR/<instance_id>/{oracle,nop} "
                        "(the -o folders of `harbor run -p <task> -a oracle|nop -k 1 -o ...`): evidence.json "
                        "validation_matrix.selfcheck")

    p = sub.add_parser("report", help="print the scorecard of a run")
    p.add_argument("run_id")
    p.add_argument("--json", action="store_true", help="print pipeline_run.json instead")

    p = sub.add_parser("ui", help="start the web UI")
    p.add_argument("--port", type=int, default=8321)
    p.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    p.add_argument("--host", default="127.0.0.1", help="bind address (0.0.0.0 inside the factory container)")

    p = sub.add_parser("cheatprobe", help="run the 9 grader cheats (+ gold/nop controls) on task folders")
    p.add_argument("tasks", nargs="+", type=Path)
    p.add_argument("--tag", default=None, help="output folder name under .factory/cheatprobe/")
    p.add_argument("--workers", type=int, default=3)

    p = sub.add_parser("pack", help="print the loaded repo pack")
    p.add_argument("--json", action="store_true")
    return ap


def _run_options(a: argparse.Namespace, run_id: str):
    from task_factory.pipeline.run import RunOptions

    return RunOptions(run_id=run_id, n=a.n, seed=a.seed, cells=a.cells, k=0 if a.no_solver else a.k, workers=a.workers,
                      gen_model=a.gen_model, fresh=a.fresh, max_usd=a.max_usd)


def cmd_doctor(a: argparse.Namespace) -> int:
    from task_factory.setup import doctor

    rep = doctor()
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        for c in rep["checks"]:
            print(f"{c['status']:5} {c['name']:15} {c['detail']}")
        print(f"models: {rep['models']} · {'READY' if rep['ok'] else 'NOT READY'}")
    return 0 if rep["ok"] else 1


def cmd_setup(a: argparse.Namespace) -> int:
    import shutil
    import subprocess

    from task_factory.harbor import HarborError
    from task_factory.setup import SetupError, setup
    from task_factory.workspace import RunAbort

    if not shutil.which("docker") or subprocess.run(["docker", "info"], capture_output=True).returncode:
        print("setup failed: Docker is not installed or not running. Start Docker, then run `factory setup` again.",
              file=sys.stderr)
        return 1
    try:
        out = setup(rebuild=a.rebuild, refresh_issues=a.refresh_issues)
    except (SetupError, HarborError, RunAbort, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f"setup failed: {e}", file=sys.stderr)
        return 1
    print(json.dumps(out))
    return 0


def cmd_run(a: argparse.Namespace) -> int:
    from task_factory.pipeline.run import run_pipeline

    res = run_pipeline(_run_options(a, a.run_id or _new_run_id()))
    return 2 if res["status"] == "aborted" else 0


def cmd_validate(a: argparse.Namespace) -> int:
    from task_factory.validate import validate

    missing = [str(p) for p in a.paths if not p.is_dir()]
    if missing:
        print(f"validate: no such folder: {', '.join(missing)}", file=sys.stderr)
        return 1
    out = a.out or context.get().paths.factory / "validate" / time.strftime("%Y%m%d-%H%M%S")
    rep = validate(a.paths, out, use_harbor=not a.no_harbor)
    for r in rep["tasks"]:
        print(f"{'VALID' if r['valid'] else 'INVALID':8} {r['task']}  structure={r['structure'] or 'ok'}"
              + (f" lint={r.get('lint_rc')} oracle={r.get('oracle')} nop={r.get('nop')}" if "oracle" in r else ""))
    print(f"{rep['valid']}/{rep['total']} valid -> {out / 'validate.json'}")
    return 0 if rep["valid"] == rep["total"] and rep["total"] else 1


def cmd_benchmark(a: argparse.Namespace) -> int:
    import os
    import signal

    from task_factory import benchmark, export, harbor, procs

    k = a.k if a.k is not None else benchmark.DEFAULT_K[a.model]
    out = a.out or context.get().paths.factory / "bench" / f"{a.model}-k{k}"
    if a.into is not None and not (a.into / "index.json").is_file():
        print(f"--into {a.into}: no index.json (not an export folder)", file=sys.stderr)
        return 1
    try:
        tasks = benchmark.find_tasks(a.paths)
    except benchmark.BenchmarkError as e:
        print(f"benchmark: {e}", file=sys.stderr)
        return 1

    def stop(signum: int, _frame: object) -> None:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        procs.STOP.set()
        killed = harbor.kill_containers(sorted({t.name.lower()[:32] for t in tasks}))
        procs.stop_all()
        print(f"\nstopped (signal {signum}, {killed} container(s) killed); run the same command again to resume", flush=True)
        os._exit(143)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        data = benchmark.run_benchmark(tasks, out, k=k, model=a.model)
    except (benchmark.BenchmarkError, harbor.HarborError, RuntimeError) as e:
        print(f"benchmark: {e}", file=sys.stderr)
        return 1
    c = data["counts"]
    print(f"{c['complete']}/{c['tasks']} task(s) complete, {c['hard']} hard by the difficulty rule · "
          f"spent this run ${data['spent_last_invocation_usd']:.2f}, total ${data['total_cost_usd']:.2f} -> {out / 'benchmark.json'}")
    if a.into is not None:
        names = {t.name for t in tasks}
        iids = [t["instance_id"] for t in data["tasks"] if t["task"] in names]
        try:
            rep = export.add_benchmark(a.into, data, out / "jobs", only=iids,
                                       secret_values=export.pack_kw()["secret_values"])
        except RuntimeError as e:
            print(f"--into {a.into}: {e}", file=sys.stderr)
            return 1
        print(f"--into {a.into}: {rep['rollouts_added']} rollout(s) added to trajectory/, "
              f"{sum(t['judged'] for t in rep['tasks'])} label(s) updated, ${rep['cost_added_usd']:.2f} solver spend added")
        for ch in rep["label_changes"]:
            print(f"  LABEL CHANGED {ch['instance_id']}: hard {ch['from']} -> {ch['to']} ({ch['resolved_at_k']})")
        for ch in rep["certified_hard_changes"]:
            print(f"  CERTIFIED HARD CHANGED {ch['instance_id']}: {ch['from']} -> {ch['to']}"
                  + (f" (missing: {', '.join(ch['missing'])})" if ch["missing"] else ""))
        for sk in rep["skipped"]:
            print(f"  skipped {sk.get('instance_id')}: {sk['reason']}")
    return 0 if c["complete"] == c["tasks"] else 1


def cmd_export(a: argparse.Namespace) -> int:
    try:
        from task_factory.export import export_runs
    except ImportError as e:
        print(f"export is not available in this checkout (task_factory.export: {e})", file=sys.stderr)
        return 1
    from task_factory.export import pack_kw

    missing = [str(d) for d in a.cheatprobe if not (d / "summary.json").is_file()]
    if missing:
        print(f"no summary.json in --cheatprobe folder(s): {', '.join(missing)}", file=sys.stderr)
        return 1
    if a.selfcheck is not None and not any(a.selfcheck.glob("*/oracle")):
        print(f"no <instance_id>/oracle folder in --selfcheck {a.selfcheck}", file=sys.stderr)
        return 1
    try:
        index = export_runs(list(a.run_dirs), a.out, cheatprobe_dirs=a.cheatprobe or None,
                            selfcheck_dir=a.selfcheck, **pack_kw())
    except (RuntimeError, ValueError) as e:
        print(f"export failed: {e}", file=sys.stderr)
        return 1
    print(json.dumps(index, indent=1, default=str))
    if a.selfcheck is not None:
        rows = [t["instance_id"] for t in index.get("tasks") or []]
        missing = [i for i in rows if not (a.selfcheck / i / "oracle").is_dir() or not (a.selfcheck / i / "nop").is_dir()]
        if missing:
            print(f"--selfcheck has no oracle and nop runs for {len(missing)} of {len(rows)} task(s): {', '.join(missing)}",
                  file=sys.stderr)
    return 0


def cmd_report(a: argparse.Namespace) -> int:
    from task_factory.report import scorecard

    run = context.get().paths.runs / a.run_id
    if not run.exists():
        print(f"no run folder {run}", file=sys.stderr)
        return 1
    if a.json:
        print((run / "pipeline_run.json").read_text() if (run / "pipeline_run.json").exists() else "{}")
    else:
        print(scorecard(run))
    return 0


def cmd_ui(a: argparse.Namespace) -> int:
    try:
        from task_factory.server.app import serve
    except ImportError as e:
        print(f"the web UI is not available in this checkout (task_factory.server.app: {e})", file=sys.stderr)
        return 1
    serve(a.port, open_browser=not a.no_browser, host=a.host)
    return 0


def cmd_cheatprobe(a: argparse.Namespace) -> int:
    from task_factory.cheatprobe import probe

    out = context.get().paths.factory / "cheatprobe" / (a.tag or time.strftime("%Y%m%d-%H%M%S"))
    results = probe([t.resolve() for t in a.tasks], out, a.workers)
    print("\n| task | run | reward | verdict |\n|---|---|---|---|")
    for r in results:
        print(f"| {r['task']} | {r['run']} | {r['reward']} | {r['verdict']} |")
    print(f"-> {out / 'summary.json'}")
    return 0 if all(r["verdict"] in ("ok", "blocked") for r in results) else 1


def cmd_pack(a: argparse.Namespace) -> int:
    d = context.get().pack.to_dict()
    if a.json:
        print(json.dumps(d, indent=1))
    else:
        print(f"{d['name']}: {d['slug']} @ {d['base_commit'][:12]} ({d['language']}), image {d['image']}")
        for c in d["cells"]:
            print(f"  {c['name']:28} {', '.join(c['files'])}")
    return 0


COMMANDS = {"doctor": cmd_doctor, "setup": cmd_setup, "run": cmd_run, "validate": cmd_validate,
            "benchmark": cmd_benchmark, "export": cmd_export, "report": cmd_report, "ui": cmd_ui,
            "cheatprobe": cmd_cheatprobe, "pack": cmd_pack}


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    context.use(a.pack)
    return COMMANDS[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
