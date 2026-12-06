import { useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { KV, Markdown, RawJson, Stat, Tabs } from "../components/Content";
import { DiffView } from "../components/DiffView";
import { Async, Empty, isMissing, NoDataset } from "../components/States";
import { Pill, StatusBadge } from "../components/Status";
import { ValidatePanel } from "../components/ValidatePanel";
import { api, genCost, type Check, type Evidence, type HarborRun, type TaskDetail, type Trajectory, type Trial } from "../lib/api";
import { capitalize, duration, fraction, humanize, isRecord, mutationPieces, num, numOr, pct, plain, shortCommit, shortTask, str, trialResult, usd, versionWord, when } from "../lib/format";
import { CERTIFIED_HARD_LINE, CERTIFIED_VALID_LINE, CHECKS, TERMS } from "../lib/glossary";
import { ErrorState } from "../components/States";
import { useApi, useTitle } from "../lib/useApi";

export function TaskPage() {
  const { source = "dataset", taskId = "" } = useParams();
  useTitle(shortTask(taskId));
  const state = useApi(() => api.task(source, taskId), [source, taskId]);
  // The server answers "no index.json" when the source itself has no export (for the dataset: no dataset yet).
  const noSource = isMissing(state.error) && state.error?.message === "no index.json";
  const back = source === "dataset" ? "/tasks" : `/tasks?source=${encodeURIComponent(source)}`;
  return (
    <Async
      state={state}
      empty={noSource && source === "dataset" ? <NoDataset /> : (
        <Empty level={1} title={noSource ? `Run ${source} has no export yet` : "Task not found"} action={<Link className="btn" to={back}>Back to tasks</Link>}>
          <p className="mono">{taskId}</p>
        </Empty>
      )}
    >
      {(t) => <TaskBody t={t} />}
    </Async>
  );
}

function TaskBody({ t }: { t: TaskDetail }) {
  const r = t.row;
  const ev = t.evidence;
  const solved = fraction(r.haiku?.resolved_at_k);
  const k = r.haiku?.k ?? solved?.[1] ?? 3;
  // The open tab lives in the URL (?tab=), so a reload or a shared link opens the same tab.
  const [params, setParams] = useSearchParams();
  return (
    <div className="stack" style={{ gap: 20 }}>
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div style={{ minWidth: 0 }}>
          <div className="crumbs">
            <Link to={t.source === "dataset" ? "/tasks" : `/tasks?source=${t.source}`}>Tasks</Link> / <span className="mono">{shortTask(r.instance_id)}</span>
          </div>
          <h1>{plain(r.title) || r.instance_id}</h1>
          <p className="mono small muted" style={{ margin: "4px 0 8px", overflowWrap: "anywhere" }}>{r.instance_id}</p>
          <div className="row">
            {r.certified_hard && <StatusBadge status="pass">Certified hard</StatusBadge>}
            {r.certified_valid ? <StatusBadge status="pass">Certified valid</StatusBadge> : r.certified_valid === false ? <StatusBadge status="fail">Not certified valid</StatusBadge> : null}
            {r.cell && <Pill>cell: <span className="mono">{r.cell}</span></Pill>}
            {r.run && <Pill>run: {r.run}</Pill>}
            {r.version && <Pill>{versionWord(r.version)} version</Pill>}
            {r.novelty && <Pill title={NOVELTY_WORD[r.novelty] ?? undefined}>novelty: {r.novelty}{NOVELTY_WORD[r.novelty] ? ` (${NOVELTY_WORD[r.novelty]})` : ""}</Pill>}
          </div>
          {r.summary && <Summary text={r.summary} />}
        </div>
      </div>
      <NotCertifiedHard t={t} />

      <div className="stats">
        <Stat label="Feature tests (F2P)" value={num(r.f2p)} note="fail on base, pass with reference" />
        <Stat label="Regression tests (P2P)" value={num(r.p2p)} note="pass on both" />
        <Stat label="Reference diff" value={<>{num(r.gold?.files)}<small>files</small></>} note={`+${num(r.gold?.added)} −${num(r.gold?.removed)} in ${num(r.gold?.hunks)} hunks`} />
        <Stat label={`Haiku, latest ${k} tries`} value={solved ? `${solved[0]}/${solved[1]}` : "–"} unit="solved" note={r.haiku ? `mean reward ${num(r.haiku.mean_reward, 3)}${r.haiku.hard ? " · hard" : ""}` : "not run"} />
        <Stat label="Generation cost" value={usd(genCost(r))} note={`billed, repairs included${totalNote(genCost(r), solverTotal(ev) ?? r.cost?.solver_usd)} · first build ${duration(r.wall_seconds)}`} />
        <Stat label="Solver cost" value={usd(solverTotal(ev) ?? r.cost?.solver_usd)} note={solverNote(ev) ?? solverSplit(r.cost?.solver_usd_by_model)} />
      </div>

      <nav className="jump small" aria-label="On this page">
        <span className="muted">On this page:</span>
        {[["t-validation", "Validation"], ["t-package", "Spec, solution and tests"], ["h-cert", "Certification"], ["h-solvers", "Solver results"]].map(([id, label]) => (
          <a key={id} href={`#${id}`} onClick={(e) => {
            e.preventDefault();
            document.getElementById(id!)?.scrollIntoView({ behavior: "smooth", block: "start" });
          }}>{label}</a>
        ))}
      </nav>

      <div className="grid cols-2" style={{ alignItems: "start" }} id="t-validation">
        <Matrix ev={ev} row={r} />
        {t.package_present ? <ValidatePanel source={t.source} instanceId={r.instance_id} /> : (
          <div className="card card-pad"><p className="muted">The package folder is missing, so it can't be validated here.</p></div>
        )}
      </div>

      <section className="card" aria-label="Task package" id="t-package">
        <Tabs
          label="Task package"
          initial={params.get("tab")}
          onChange={(id) => setParams((p) => {
            const next = new URLSearchParams(p);
            next.set("tab", id);
            return next;
          }, { replace: true })}
          tabs={[
            { id: "spec", label: "Spec (instruction.md)", render: () => (t.instruction ? <Markdown text={t.instruction} shift={1} /> : <p className="muted">No instruction.md.</p>) },
            { id: "gold", label: "Reference solution", render: () => <DiffView diff={t.gold_diff} emptyText="No solution/patch.diff." /> },
            { id: "tests", label: "Hidden tests", render: () => <HiddenTests t={t} /> },
            { id: "toml", label: "task.toml", render: () => (t.task_toml ? <pre className="block">{t.task_toml}</pre> : <p className="muted">No task.toml.</p>) },
            { id: "prov", label: "Provenance", render: () => <Provenance ev={ev} t={t} /> },
            { id: "files", label: `Evidence files (${t.evidence_files.length})`, render: () => <EvidenceFiles t={t} /> },
          ]}
        />
      </section>

      {ev?.notes && ev.notes.length > 0 && (
        <div className="callout"><ul style={{ margin: 0, paddingLeft: 18 }}>{ev.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></div>
      )}
      <Certification ev={ev} hard={r.haiku?.hard === true} k={k} />
      <Solvers ev={ev} t={t} />
    </div>
  );
}

/** " · $11.19 with solver": the task's whole billed cost, as the Tasks list and the README give it. */
function totalNote(gen: number | null, solver: number | null | undefined): string {
  return gen != null && solver != null ? ` · ${usd(gen + solver)} with solver` : "";
}

/** The task summary under the title, cut to three lines until opened (the full spec is in the Spec tab). */
function Summary({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <Markdown text={text} className={`prose lede${open ? "" : " clamp-3"}`} shift={2} />
      <button type="button" className="btn-text small" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Show less" : "Show the whole summary"}</button>
    </div>
  );
}

/** What the novelty verdicts mean, for the pill on the task header. */
const NOVELTY_WORD: Record<string, string> = {
  novel: "not found upstream",
  requested: "asked for upstream in an issue or PR, never built",
};

/** Every solver attempt listed on this page (each check once; rows carried over to a repaired version skipped). */
function solverTrials(ev: Evidence | null) {
  return (ev?.difficulty ?? []).filter((d) => !d.carried_from).flatMap((d) => (d.trials ?? []).map((tr) => ({ model: d.model ?? "?", cost: tr.cost_usd })));
}
function solverTotal(ev: Evidence | null): number | null {
  const rows = solverTrials(ev).filter((x) => x.cost != null);
  return rows.length ? rows.reduce((a, x) => a + (x.cost ?? 0), 0) : null;
}
function solverNote(ev: Evidence | null): string | null {
  const rows = solverTrials(ev);
  if (!rows.length) return null;
  const by = new Map<string, number>();
  for (const x of rows) by.set(x.model, (by.get(x.model) ?? 0) + (x.cost ?? 0));
  const split = [...by.entries()].map(([m, v]) => `${m.replace(/^(anthropic\/)?claude-/, "")} ${usd(v)}`).join(" · ");
  return `${rows.length} attempts, all listed below · ${split}`;
}

/** A task Haiku finds hard that is not certified hard: say which checks failed or are missing, and why. */
function NotCertifiedHard({ t }: { t: TaskDetail }) {
  const r = t.row;
  if (!r.haiku?.hard || r.certified_hard) return null;
  const cert = t.evidence?.certification;
  const statuses = r.checks ?? {};
  const failed = cert?.failed ?? Object.entries(statuses).filter(([, v]) => v === "fail").map(([k]) => k);
  const missing = (cert?.missing ?? Object.entries(statuses).filter(([, v]) => v === "missing").map(([k]) => k)).filter((k) => k !== "difficulty");
  const label = (k: string) => CHECKS.find((c) => c.key === k)?.label ?? humanize(k);
  return (
    <div className="callout warn">
      <p>
        <strong>Hard for Haiku, but not certified hard.</strong>{" "}
        {failed.length > 0 && <>Failed: {failed.map(label).join(", ")}. </>}
        {missing.length > 0 && <>Not run: {missing.map(label).join(", ")}. </>}
        {missing.some((k) => ["audit", "probe_referee", "today_probe"].includes(k)) &&
          "The fairness checks run on tasks that were hard when built; this one became hard in a later Haiku check, so they never ran."}
      </p>
    </div>
  );
}

function solverSplit(by: Record<string, number> | null | undefined): string {
  if (!by || !Object.keys(by).length) return "all solver checks of this task";
  return Object.entries(by).map(([m, v]) => `${m.replace(/^claude-/, "")} ${usd(v)}`).join(" · ");
}

/** The self-check's canary: a test that must fail in both runs, so a grader that ignores failures is caught. */
function canaryText(canary: Record<string, unknown>): string {
  const vals = Object.values(canary).map((v) => String(v).toLowerCase());
  return vals.length && vals.every((v) => v === "failed")
    ? ", and the canary test failed in both runs, as it must"
    : `, canary test: ${Object.entries(canary).map(([k, v]) => `${k} ${String(v).toLowerCase()}`).join(", ")} (it must fail in both)`;
}

function Matrix({ ev, row }: { ev: Evidence | null; row: TaskDetail["row"] }) {
  const m = ev?.validation_matrix;
  const cell = (pass: number | null | undefined, total: number | null | undefined, want: "all" | "none") => {
    if (pass == null || total == null) return <span className="muted">–</span>;
    const ok = want === "all" ? pass === total : pass === 0;
    return (
      <span>
        <span className="big">{num(pass)}/{num(total)}</span> <StatusBadge status={ok ? "pass" : "fail"}>{want === "all" ? (ok ? "all pass" : "not all pass") : ok ? "all fail" : "some pass"}</StatusBadge>
      </span>
    );
  };
  const scores = (v: number[] | null | undefined, want: number) =>
    v && v.length ? (
      <span><span className="big mono">{v.map((x) => x.toFixed(1)).join(" · ")}</span> <StatusBadge status={v.every((x) => x === want) ? "pass" : "fail"}>{v.every((x) => x === want) ? `all ${want.toFixed(1)}` : "mismatch"}</StatusBadge></span>
    ) : <span className="muted">–</span>;
  return (
    <section className="card" aria-labelledby="h-matrix">
      <div className="card-head">
        <div>
          <h2 id="h-matrix">Validation matrix</h2>
          <p>Feature tests must fail on the base repo and pass with the reference; regression tests must pass on both.</p>
        </div>
      </div>
      <div className="card-body stack" style={{ gap: 14 }}>
        {m ? (
          <div className="table-wrap">
            <table className="matrix">
              <thead>
                <tr><th scope="col"><span className="visually-hidden">Code</span></th><th scope="col">Feature tests (F2P)</th><th scope="col">Regression tests (P2P)</th></tr>
              </thead>
              <tbody>
                <tr><th scope="row">Base repo</th><td>{cell(m.base?.f2p_pass, m.base?.f2p_total, "none")}</td><td>{cell(m.base?.p2p_pass, m.base?.p2p_total, "all")}</td></tr>
                <tr><th scope="row">With reference</th><td>{cell(m.gold?.f2p_pass, m.gold?.f2p_total, "all")}</td><td>{cell(m.gold?.p2p_pass, m.gold?.p2p_total, "all")}</td></tr>
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted">No validation matrix in evidence.json.</p>
        )}
        <KV rows={[
          ["Harbor lint exit code", m?.lint_rc ?? "–"],
          ["Harbor oracle (reference solution)", scores(m?.oracle, 1)],
          ["Harbor nop (empty solution)", scores(m?.nop, 0)],
          ["Mutation: changed pieces caught", mutationLine(row.mutation)],
          ["Mutation: seeded bugs caught", pct(row.mutation?.kill_rate)],
        ]} />
        {m?.selfcheck && (
          <p className="row small">
            <StatusBadge status={m.selfcheck.oracle_reward === 1 && m.selfcheck.nop_reward === 0 ? "pass" : "fail"}>Harbor self-check</StatusBadge>
            <span>
              a separate Harbor run on the shipped bytes: oracle {num(numOr(m.selfcheck.oracle_reward), 1)}, nop {num(numOr(m.selfcheck.nop_reward), 1)}
              {m.selfcheck.checksum_matches_shipped === true ? ", checksum matches the shipped package" : ""}
              {isRecord(m.selfcheck.canary) ? canaryText(m.selfcheck.canary) : ""}
            </span>
          </p>
        )}
        {(m?.source || m?.harbor_check) && (
          <ul className="small muted" style={{ margin: 0, paddingLeft: 18 }}>
            {(m?.selfcheck || m?.source) && (
              <li>
                Feature and regression counts{m?.selfcheck ? " and the self-check line" : ""}:{" "}
                {m?.selfcheck ? "a separate Harbor self-check on the shipped package (one oracle and one nop run)" : "the latest Harbor check of this version"}.
              </li>
            )}
            {m?.harbor_check && (
              <li>
                Oracle and nop scores: {m.harbor_check.what ?? "the pipeline's Harbor check"}
                {m.harbor_check.date ? `, ${when(m.harbor_check.date)}` : ""}
                {m.harbor_check.version ? `, on the ${versionWord(m.harbor_check.version)} version` : ""}
                {m.harbor_check.grader_current === false ? ", with the earlier grader" : ""}.
              </li>
            )}
          </ul>
        )}
      </div>
    </section>
  );
}

/** "13 of 13 (+7 cosmetic: docstrings or type hints, not tested)". */
function mutationLine(m: TaskDetail["row"]["mutation"]): string {
  const p = mutationPieces(m);
  if (!p) return m?.hunks_killed ?? "–";
  return `${p.caught} of ${p.of}${p.cosmetic ? ` (+${p.cosmetic} cosmetic: docstrings or type hints, not tested)` : ""}`;
}

/** The checks that run only on tasks Haiku found hard when built. */
const FAIRNESS_CHECKS = new Set(["audit", "probe_referee", "today_probe", "opus_spec_solve"]);

function checkEvidence(key: string, c: Check, hard: boolean, k: number, ev: Evidence | null): ReactNode {
  const n = (k: string) => numOr(c[k]);
  const s = (k: string) => str(c[k]);
  const parts: ReactNode[] = [];
  switch (key) {
    case "valid": {
      const o = Array.isArray(c.oracle) ? (c.oracle as number[]).map((x) => x.toFixed(1)).join(" · ") : null;
      const nop = Array.isArray(c.nop) ? (c.nop as number[]).map((x) => x.toFixed(1)).join(" · ") : null;
      parts.push(`lint exit ${n("lint_rc") ?? "–"} · oracle ${o ?? "–"} · nop ${nop ?? "–"}`);
      break;
    }
    case "novelty":
      if (s("verdict")) parts.push(<strong key="v">{s("verdict")}. </strong>);
      if (s("disclosure")) parts.push(s("disclosure"));
      break;
    case "traceability": {
      // Older evidence has the count only in the last tracing round.
      const rounds = Array.isArray(c.rounds) ? (c.rounds as unknown[]) : [];
      const last = rounds.length ? rounds[rounds.length - 1] : null;
      const untraceable = n("untraceable") ?? (isRecord(last) ? numOr(last.untraceable) : null);
      if (untraceable !== null) parts.push(`${untraceable} untraceable assertion${untraceable === 1 ? "" : "s"}`);
      if (rounds.length) parts.push(` · ${rounds.length} round${rounds.length === 1 ? "" : "s"} of tracing`);
      if (s("note")) parts.push(`. ${capitalize(s("note")!)}`);
      break;
    }
    case "mutation": {
      const survived = Array.isArray(c.survived) ? (c.survived as unknown[]).length : 0;
      const p = mutationPieces({ hunks_killed: s("hunks_killed"), cosmetic: n("cosmetic"), survived });
      parts.push(`${p ? `${p.caught} of ${p.of} behavioural pieces caught${p.cosmetic ? ` (+${p.cosmetic} cosmetic)` : ""}` : s("hunks_killed") ?? "–"} · seeded bugs caught ${pct(n("mutant_kill_rate"))}`);
      if (survived) parts.push(` · ${survived} piece${survived === 1 ? "" : "s"} not caught after the repair, so a warning`);
      break;
    }
    case "audit":
      if (isRecord(c.decisions)) parts.push(`Referee decisions on failed tests: ${Object.entries(c.decisions).map(([k, v]) => `${k} ${v}`).join(", ")}`);
      break;
    case "probe_referee":
      parts.push(`${n("scenarios") ?? "–"} scenarios, ${n("differing") ?? "–"} differ`);
      if (isRecord(c.verdicts)) parts.push(` · verdicts: ${Object.entries(c.verdicts).map(([k, v]) => `${k} ${v}`).join(", ")}`);
      if (s("referee")) parts.push(` (${s("referee")} referee)`);
      break;
    case "today_probe":
      parts.push(`${n("scenarios") ?? "–"} scenarios on unchanged behaviour, ${n("differing") ?? "–"} differ`);
      // always say how many differences were flagged: "1 differ" next to a pass reads as a contradiction otherwise
      if (Array.isArray(c.flags)) parts.push(` · ${c.flags.length} flagged as a problem`);
      break;
    case "difficulty":
      parts.push(`Haiku solved ${s("resolved_at_k") ?? "–"}, mean reward ${num(n("mean_reward"), 3)}`);
      parts.push(<span key="r" className="muted"> · rule: {k} tries, hard if at least 2 fail</span>);
      break;
    case "opus_spec_solve":
      for (const [agent, v] of Object.entries(c)) {
        if (isRecord(v) && v.resolved_at_k) parts.push(`${agent}: ${str(v.resolved_at_k)} solved, mean ${num(numOr(v.mean_reward), 2)} `);
      }
      break;
    default:
      for (const [k, v] of Object.entries(c)) if (k !== "status" && (typeof v === "string" || typeof v === "number")) parts.push(`${k}: ${v} `);
  }
  if (c.status === "skipped") {
    // The task was hard on an earlier version (so Opus ran) and a fairness repair made it solvable: say what happened.
    const opus = key === "opus_spec_solve" ? (ev?.difficulty ?? []).filter((d) => /opus/i.test(d.model ?? "") && !d.carried_from) : [];
    if (opus.length) {
      const haiku = (ev?.difficulty ?? []).filter((d) => /haiku/i.test(d.model ?? "") && !d.carried_from);
      const now = haiku[haiku.length - 1];
      return (
        <span>
          {opus.map((d, i) => {
            const tr = d.trials?.[0];
            return (
              <span key={i}>
                Ran on the {versionWord(d.version ?? null)} version while it was hard: {d.resolved_at_k ?? "–"} solved
                {tr?.f2p != null ? ` (${tr.f2p} feature tests)` : ""}.{" "}
              </span>
            );
          })}
          <span className="muted">Not needed for certification: after the repair Haiku solves {now?.resolved_at_k ?? "it"}, so the task is not hard.</span>
        </span>
      );
    }
    return <span className="muted">Skipped by design: it runs only on tasks that are hard by the difficulty rule, and Haiku solved this one.</span>;
  }
  if (c.status === "missing" && !parts.length) {
    if (!FAIRNESS_CHECKS.has(key)) return <span className="muted">Not recorded in this task's evidence.</span>;
    return (
      <span className="muted">
        {hard
          ? "Not run yet: this task became hard in a later Haiku check, after its build. The fairness checks run on tasks that are hard when built."
          : "Not run: the fairness checks and the Opus solve run only on tasks Haiku found hard when they were built."}
      </span>
    );
  }
  return parts.length ? <>{parts}</> : <span className="muted">No details.</span>;
}

/** Hard for Haiku and the Opus solve describe the task, they don't test it: a neutral word, not pass or fail. */
const DESCRIBE: Record<string, { pass: string; fail: string }> = {
  difficulty: { pass: "Hard", fail: "Not hard" },
  opus_spec_solve: { pass: "Solved", fail: "Not solved" },
};
/** Older certifications wrote `fail` for a task Haiku solved; newer ones write `not_hard`. */
const AS_FAIL = new Set(["fail", "not_hard"]);

function CheckBadge({ check, status }: { check: string; status: string }) {
  const words = DESCRIBE[check];
  if (words && (status === "pass" || AS_FAIL.has(status))) {
    return <Pill tone={status === "pass" ? "info" : "outline"}>{status === "pass" ? words.pass : words.fail}</Pill>;
  }
  return <StatusBadge status={status} />;
}

function Certification({ ev, hard, k }: { ev: Evidence | null; hard: boolean; k: number }) {
  const checks = ev?.checks ?? null;
  const extra = checks ? Object.keys(checks).filter((k) => !CHECKS.some((c) => c.key === k)) : [];
  return (
    <section className="card" aria-labelledby="h-cert">
      <div className="card-head">
        <div>
          <h2 id="h-cert">Certification</h2>
          <p><strong>Certified valid</strong>: {CERTIFIED_VALID_LINE} <strong>Certified hard</strong>: {CERTIFIED_HARD_LINE}</p>
        </div>
      </div>
      <div className="card-body">
        {!checks ? (
          <p className="muted">No certification block in evidence.json.</p>
        ) : (
          <div className="checks">
            {[...CHECKS, ...extra.map((k) => ({ key: k, label: humanize(k), line: "" }))].map((c) => {
              const v = checks[c.key];
              return (
                <div className="check-row" key={c.key}>
                  <div className="name">{c.label}<span className="why">{c.line}</span></div>
                  <div><CheckBadge check={c.key} status={v?.status ?? "missing"} /></div>
                  <div className="ev small">{v ? checkEvidence(c.key, v, hard, k, ev) : <span className="muted">Not recorded.</span>}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}

function TrajectoryRow({ tr, t, attempt }: { tr: Trajectory; t: TaskDetail; attempt: string | null }) {
  const [open, setOpen] = useState(false);
  const diff = useApi(() => (open && tr.has_diff ? api.trajectoryDiff(t.source, t.row.instance_id, tr.model, tr.rollout) : Promise.resolve(null)), [open]);
  const g = tr.grading ?? {};
  const passed = numOr(g.f2p_passed);
  const total = numOr(g.f2p_total);
  const f2p = passed !== null ? `${passed}/${total ?? "?"}` : "–";
  return (
    <>
      <tr>
        <td className="mono small">{tr.model.replace(/^anthropic\//, "")}</td>
        <td>{attempt ?? tr.rollout.replace("rollout_", "#")}<span className="sub">{tr.rollout}/</span></td>
        <td className="num">{num(tr.reward, 4)}</td>
        <td className="num">{f2p}</td>
        <td>
          {tr.reward === 1 ? <StatusBadge status="pass">Solved</StatusBadge> : (
            <StatusBadge status="fail">{tr.result?.exception ?? (passed !== null && total !== null ? `${passed} of ${total} feature tests` : "Not solved")}</StatusBadge>
          )}
        </td>
        <td className="num">{usd(tr.result?.cost_usd ?? null, 3)}</td>
        <td className="num">{duration(tr.result?.agent_secs ?? null)}</td>
        <td>
          {tr.has_diff ? (
            <button type="button" className="btn btn-sm" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
              {open ? "Hide diff" : "Agent diff"}
            </button>
          ) : <span className="muted small">no diff</span>}
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={8} style={{ background: "var(--surface-2)" }}>
            {diff.error ? <ErrorState error={diff.error} retry={diff.reload} /> : diff.loading ? <span className="muted">Loading diff…</span> : <DiffView diff={diff.data ?? null} emptyText="The agent changed nothing." />}
          </td>
        </tr>
      )}
    </>
  );
}

function TrialRow({ tr, n, run, t, agent }: { tr: Trial; n: number; run: HarborRun | undefined; t: TaskDetail; agent: string | null }) {
  const [open, setOpen] = useState(false);
  const diff = useApi(
    () => (open && run?.has_diff && run.job && run.trial ? api.harborDiff(t.source, t.row.instance_id, run.job, run.trial) : Promise.resolve(null)),
    [open],
  );
  const failed = tr.failed_f2p ?? run?.failed_f2p ?? [];
  const turns = tr.episodes ?? run?.episodes ?? null;
  const canOpen = failed.length > 0 || !!run?.has_diff;
  return (
    <>
      <tr>
        <td>#{n}</td>
        <td className="num">{num(tr.reward, 4)}</td>
        <td className="num">{tr.f2p ?? "–"}</td>
        <td>{tr.reward === 1 ? <StatusBadge status="pass">Solved</StatusBadge> : <StatusBadge status="fail">{trialResult(tr.tag)}</StatusBadge>}</td>
        <td className="num">
          {turns != null ? num(turns)
            : <span className="muted" title={agent === "claude-code" ? "claude-code does not report its turns" : undefined}>{agent === "claude-code" ? "n/a" : "–"}</span>}
        </td>
        <td className="num">{usd(tr.cost_usd, 3)}</td>
        <td className="num">{duration(tr.secs)}</td>
        <td>
          {canOpen ? (
            <button type="button" className="btn btn-sm" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
              {open ? "Hide" : failed.length ? (run?.has_diff ? "Diff and failures" : "Failed tests") : "Diff"}
            </button>
          ) : <span className="muted small">–</span>}
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={8} style={{ background: "var(--surface-2)" }}>
            {failed.length > 0 && (
              <>
                <h4 style={{ margin: "4px 0 6px" }}>Feature tests this attempt failed ({failed.length})</h4>
                <ul className="idlist" style={{ marginBottom: 10 }}>{failed.map((x) => <li key={x}>{x}</li>)}</ul>
              </>
            )}
            {run?.has_diff && (diff.error ? <ErrorState error={diff.error} retry={diff.reload} /> : diff.loading ? <span className="muted">Loading diff…</span> : <DiffView diff={diff.data ?? null} emptyText="The agent changed nothing." />)}
          </td>
        </tr>
      )}
    </>
  );
}

function Solvers({ ev, t }: { ev: Evidence | null; t: TaskDetail }) {
  const checks = ev?.difficulty ?? [];
  const runs = new Map(t.harbor_runs.filter((r) => r.trial).map((r) => [r.trial!, r]));
  const label = ev?.difficulty_label;
  // Rollout folders are numbered on their own; name the attempt each one is, as the tables above number them,
  // and list them in that order.
  const attemptOf = new Map<string, { label: string; order: number }>();
  checks.forEach((d, i) => {
    (d.trials ?? []).forEach((tr, j) => {
      if (tr.trial) attemptOf.set(tr.trial, { label: `Attempt #${j + 1}${d.version ? `, ${versionWord(d.version)} version` : ""}`, order: i * 100 + j });
    });
  });
  const attempt = (tr: Trajectory) => (tr.result?.trial_name ? attemptOf.get(tr.result.trial_name) : undefined);
  const rollouts = [...t.trajectories].sort((a, b) => (attempt(a)?.order ?? 1e9) - (attempt(b)?.order ?? 1e9));
  // Every Haiku check in order (each version), not only the ones on the current spec and tests.
  const haikuChecks = checks.filter((d) => /haiku/i.test(d.model ?? "") && !d.carried_from);
  return (
    <section className="card" aria-labelledby="h-solvers">
      <div className="card-head">
        <div>
          <h2 id="h-solvers">Solver results</h2>
          <p>{TERMS.haiku} Every check ever run on this task is listed, with the one that sets the label marked.</p>
        </div>
      </div>
      <div className="card-body stack">
        {haikuChecks.length > 0 && (
          <div className={`callout${label?.flipped ? " warn" : ""}`}>
            <p>
              <strong>{label?.flipped ? "This label flipped between checks on the same spec and tests." : "Haiku checks."}</strong>{" "}
              {haikuChecks.map((d, i) => (
                <span key={i}>{i > 0 && " → "}{d.resolved_at_k ?? "–"} on the {versionWord(d.version ?? null)} version{d.date ? ` (${d.date.slice(0, 10)})` : ""}</span>
              ))}
              {haikuChecks.some((d) => d.version === "repaired") && haikuChecks.some((d) => d.version !== "repaired") ? `. ${repairChange(ev)}` : ""}
            </p>
            {/* the engine's standing note on noisy labels: only worth showing when the label did change */}
            {label?.note && (label.flipped || (label.history?.length ?? 0) > 1) && <p className="small muted">{label.note}</p>}
          </div>
        )}
        {checks.length === 0 && <p className="muted">No solver checks recorded.</p>}
        {checks.map((d, i) => (
          <div key={i}>
            <div className="row" style={{ marginBottom: 6 }}>
              <h3 className="mono">{(d.model ?? "model").replace(/^anthropic\//, "")}</h3>
              <span className="muted small">
                {d.agent ?? ""} · {d.k ?? "–"} tr{d.k === 1 ? "y" : "ies"}{d.version ? ` · on the ${versionWord(d.version)} version` : ""}{d.date ? ` · ${d.date.slice(0, 10)}` : ""}
                {d.harbor ? ` · Harbor ${d.harbor}` : ""}{d.max_turns ? ` · ${d.max_turns}-turn cap` : ""}
              </span>
              <StatusBadge status={(fraction(d.resolved_at_k)?.[0] ?? 0) > 0 ? "pass" : "fail"}>{d.resolved_at_k ?? "–"} solved</StatusBadge>
              <span className="small muted">mean reward {num(d.mean_reward, 3)}</span>
              {d.used_for_label && <Pill tone="info">used for the label</Pill>}
              {d.carried_from && <Pill>carried from {d.carried_from}</Pill>}
            </div>
            {d.note && <p className="small muted">{d.note}</p>}
            {d.trials && d.trials.length > 0 && (
              <div className="table-wrap">
                <table className="data">
                  <caption className="visually-hidden">{(d.model ?? "Solver").replace(/^anthropic\//, "")} attempts{d.date ? ` on ${d.date.slice(0, 10)}` : ""}</caption>
                  <thead>
                    <tr>
                      <th scope="col">Attempt</th><th scope="col" className="num">Reward</th><th scope="col" className="num">F2P passed</th>
                      <th scope="col">Result</th><th scope="col" className="num">Turns</th><th scope="col" className="num">Cost</th>
                      <th scope="col" className="num">Agent time</th><th scope="col">Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.trials.map((tr, j) => (
                      <TrialRow key={j} tr={tr} n={j + 1} run={tr.trial ? runs.get(tr.trial) : undefined} t={t} agent={d.agent ?? null} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ))}
        {t.trajectories.length > 0 && (
          <details>
            <summary style={{ cursor: "pointer" }}>
              <strong>Rollouts on the shipped bytes</strong> <span className="small muted">(<code>trajectory/</code>: the attempts above that ran on the shipped version, with their full agent logs)</span>
            </summary>
            <div className="table-wrap" style={{ marginTop: 8 }}>
              <table className="data">
                <caption className="visually-hidden">Rollouts on the exact shipped package</caption>
                <thead>
                  <tr>
                    <th scope="col">Model</th><th scope="col">Attempt (folder)</th><th scope="col" className="num">Reward</th><th scope="col" className="num">F2P</th>
                    <th scope="col">Result</th><th scope="col" className="num">Cost</th><th scope="col" className="num">Agent time</th><th scope="col">Diff</th>
                  </tr>
                </thead>
                <tbody>
                  {rollouts.map((tr) => (
                    <TrajectoryRow key={`${tr.model}-${tr.rollout}`} tr={tr} t={t} attempt={attempt(tr)?.label ?? null} />
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
      </div>
    </section>
  );
}

/** "The fairness repair changed the tests and the reference solution in between; the spec is unchanged." */
function repairChange(ev: Evidence | null): string {
  const reps = Array.isArray(ev?.provenance?.repairs) ? (ev!.provenance!.repairs as unknown[]).filter(isRecord) : [];
  const fair = reps.find((x) => x.kind === "fair_repair");
  const diff = reps.find((x) => x.kind === "diff_vs_packaged");
  const changed = (same: unknown, flag: unknown) => same === false || flag === true;
  const tests = changed(diff?.tests_same, fair?.tests_changed);
  const spec = changed(diff?.spec_same, fair?.spec_changed);
  const gold = diff?.gold_same === false;
  if (!fair && !diff) return "The fairness repair changed the package in between.";
  const parts = [tests && "the tests", gold && "the reference solution", spec && "the spec"].filter(Boolean) as string[];
  const kept = [!tests && "tests", !gold && diff && "reference solution", !spec && "spec"].filter(Boolean) as string[];
  return `The fairness repair changed ${parts.length ? parts.join(" and ") : "nothing the solver is graded on"} in between${kept.length ? `; the ${kept.join(" and ")} ${kept.length === 1 ? "is" : "are"} unchanged` : ""}.`;
}

function HiddenTests({ t }: { t: TaskDetail }) {
  const [showP2P, setShowP2P] = useState(false);
  const p2p = useApi(() => (showP2P ? api.p2p(t.source, t.row.instance_id) : Promise.resolve(null)), [showP2P]);
  return (
    <div className="stack">
      <div className="grid cols-2" style={{ alignItems: "start" }}>
        <div>
          <h3 style={{ marginBottom: 6 }}>Feature tests (fail to pass) · {t.f2p?.length ?? 0}</h3>
          {t.f2p?.length ? <ul className="idlist">{t.f2p.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="muted">None listed.</p>}
        </div>
        <div>
          <h3 style={{ marginBottom: 6 }}>Guard tests this task adds (pass to pass) · {t.p2p_added?.length ?? 0}</h3>
          {t.p2p_added?.length ? <ul className="idlist">{t.p2p_added.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="muted">None.</p>}
          <p className="small muted" style={{ marginTop: 6 }}>
            Plus the repo's own suite: {num(t.p2p_total)} regression tests in all.{" "}
            <button type="button" className="btn btn-sm" onClick={() => setShowP2P((v) => !v)} aria-expanded={showP2P}>
              {showP2P ? "Hide full list" : "Show full list"}
            </button>
          </p>
          {showP2P && (p2p.error ? <ErrorState error={p2p.error} retry={p2p.reload} /> : p2p.data ? <ul className="idlist">{p2p.data.map((x) => <li key={x}>{x}</li>)}</ul> : <span className="muted">Loading…</span>)}
        </div>
      </div>
      <div>
        <h3 style={{ marginBottom: 6 }}>tests/test_patch.diff</h3>
        <DiffView diff={t.test_patch} emptyText="No test patch." />
      </div>
    </div>
  );
}

function Provenance({ ev, t }: { ev: Evidence | null; t: TaskDetail }) {
  const p = ev?.provenance ?? {};
  const idea = ev?.idea ?? null;
  const interactions = idea && Array.isArray(idea.interactions) ? (idea.interactions as unknown[]).filter((x): x is string => typeof x === "string") : [];
  const repairs = Array.isArray(p.repairs) ? (p.repairs as unknown[]).map(repairText) : [];
  return (
    <div className="grid cols-2" style={{ alignItems: "start" }}>
      <div className="stack">
        <KV rows={[
          ["Run", str(p.run) ?? t.row.run ?? "–"],
          ["Seed", str(p.seed) ?? "–"],
          ["Cell", str(p.cell) ?? t.row.cell ?? "–"],
          ["Version shipped", versionWord(str(p.version) ?? t.row.version)],
          ["Repairs and fairness", repairs.length ? <ul style={{ margin: 0, paddingLeft: 16 }}>{repairs.map((x, i) => <li key={i}>{x}</li>)}</ul> : "none"],
          ["Gold tries", str(p.gold_tries) ?? "–"],
          ["Built in (not shipped)", <span className="mono small" title="The run folder the task was built in; runs/ is not part of the repo">{str(p.source) ?? str(p.source_folder) ?? "–"}</span>],
          ["Base commit", <span className="mono" title={str(p.base_commit) ?? t.base_commit ?? undefined}>{shortCommit(str(p.base_commit) ?? t.base_commit)}</span>],
          ["Spec length", `${num(t.row.spec_words)} words`],
          ["First build time", duration(t.row.wall_seconds)],
        ]} />
        {ev?.cost && <RawJson value={ev.cost} summary="Cost breakdown (JSON)" />}
      </div>
      <div>
        {interactions.length > 0 && (
          <>
            <h3 style={{ marginBottom: 6 }}>Interaction rules from the plan</h3>
            <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
              {interactions.map((x, i) => <li key={i} style={{ marginBottom: 6 }}>{x}</li>)}
            </ul>
          </>
        )}
        {!interactions.length && <p className="muted">No plan details in evidence.json.</p>}
      </div>
    </div>
  );
}

function repairText(x: unknown): string {
  if (typeof x === "string") return x;
  if (!isRecord(x)) return String(x);
  if (x.kind === "fair_repair") {
    if (x.status === "fair") return "Fairness review: nothing to fix";
    const f = isRecord(x.flags) ? x.flags : {};
    const n = (k: string) => numOr(f[k]) ?? 0;
    const flagged = [`${n("tests")} test${n("tests") === 1 ? "" : "s"}`, `${n("gold")} in the reference solution`, `${n("today")} in unchanged behaviour`];
    const bits = [`referees flagged ${flagged.join(", ")}`];
    bits.push(`${x.tests_changed === true ? "tests changed" : "tests unchanged"}, ${x.spec_changed === true ? "spec changed" : "spec unchanged"}`);
    if (numOr(x.f2p_before) !== null && numOr(x.f2p_after) !== null) bits.push(`feature tests ${x.f2p_before} → ${x.f2p_after}`);
    return `Fairness ${str(x.status) === "repaired" ? "repair" : `review (${str(x.status) ?? "?"})`}: ${bits.join("; ")}`;
  }
  if (x.kind === "diff_vs_packaged") {
    const word = (same: unknown, what: string) => (same === false ? `${what} changed` : same === true ? `${what} unchanged` : null);
    const bits = [word(x.tests_same, "tests"), word(x.gold_same, "reference solution"), word(x.spec_same, "spec")].filter(Boolean);
    return `Compared with the first package: ${bits.join(", ") || "no file comparison"}`;
  }
  if (x.kind === "gold_fix") return "The reference solution was fixed (the old one is kept under harden/)";
  const kind = humanize(str(x.kind) ?? "repair");
  const bits: string[] = [];
  if (str(x.status)) bits.push(str(x.status)!);
  if (isRecord(x.flags)) bits.push(`flags: ${Object.entries(x.flags).map(([k, v]) => `${k} ${v}`).join(", ")}`);
  if (x.tests_changed === true) bits.push("tests changed");
  if (x.spec_changed === true) bits.push("spec changed");
  if (numOr(x.f2p_before) !== null && numOr(x.f2p_after) !== null) bits.push(`F2P ${x.f2p_before} → ${x.f2p_after}`);
  if (str(x.note)) bits.push(str(x.note)!);
  return `${kind}${bits.length ? `: ${bits.join("; ")}` : ""}`;
}

function EvidenceFiles({ t }: { t: TaskDetail }) {
  const [name, setName] = useState<string>();
  const file = useApi(() => (name ? api.evidenceFile(t.source, t.row.instance_id, name) : Promise.resolve(null)), [name]);
  return (
    <div className="stack">
      <div className="row">
        <RawJson value={t.evidence} summary="evidence.json (all evidence in one file)" />
      </div>
      {t.evidence_files.length ? (
        <div className="row">
          <label htmlFor="evfile">Raw report</label>
          <select id="evfile" value={name ?? ""} onChange={(e) => setName(e.target.value || undefined)}>
            <option value="">Choose a file…</option>
            {t.evidence_files.map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
        </div>
      ) : <p className="muted">No raw reports beside evidence.json.</p>}
      {name && (file.loading ? <span className="muted">Loading…</span> : file.error ? <p className="callout fail">{file.error.message}</p> : <pre className="block">{prettify(file.data ?? "")}</pre>)}
    </div>
  );
}

function prettify(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}
