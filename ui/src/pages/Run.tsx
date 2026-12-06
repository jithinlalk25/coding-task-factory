import { Fragment, useEffect, useRef, useState, type MouseEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { ConfirmButton } from "../components/Confirm";
import { Seg, Stat } from "../components/Content";
import { Funnel } from "../components/Funnel";
import { Icon, type IconName } from "../components/Icon";
import { Empty, ErrorState, isMissing, Loading } from "../components/States";
import { StatusBadge } from "../components/Status";
import { api, genPerValid, type RunDetail } from "../lib/api";
import { capitalize, duration, humanize, num, plain, readable, reasonText, str, tokens, trialResult, usd, versionWord, when } from "../lib/format";
import { BASE_HEALTH, GATES, PHASES, RECHECK, STAGES, STATUS_WORD, type Term } from "../lib/glossary";
import { runSecs, stageSecs, type Lane, type RunState, type StageState, type StageStatus, type TrialResult } from "../lib/runState";
import { useApi, useTitle } from "../lib/useApi";
import { useRunEvents } from "../lib/useRunEvents";

const STEP_ICON: Record<string, IconName> = {
  ok: "check", failed: "x", retry: "retry", started: "spinner", skipped: "dash", pending: "dot",
};

const STAGE_TERM: Record<string, Term> = Object.fromEntries([...STAGES, RECHECK].map((t) => [t.label, t]));

/** Stages after planning: a planned candidate with none of these started is waiting for a build worker. */
const BUILD_STAGES = STAGES.slice(STAGES.findIndex((s) => s.label === "spec")).map((s) => s.label);

/** Seconds since the epoch, ticking once a second while `on`. */
function useNow(on: boolean): number {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!on) return;
    const id = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(id);
  }, [on]);
  return now;
}

function LogTail({ lines }: { lines: RunState["logs"] }) {
  const ref = useRef<HTMLOListElement>(null);
  // Open at the newest line and follow new ones, unless the reader scrolled up to read.
  const follow = useRef(true);
  useEffect(() => {
    const el = ref.current;
    if (el && follow.current) el.scrollTop = el.scrollHeight;
  }, [lines]);
  const onScroll = () => {
    const el = ref.current;
    if (el) follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  };
  return (
    <ol className="logtail" aria-label="Run log" ref={ref} tabIndex={0} onScroll={onScroll}>
      {lines.map((l) => (
        <li key={l.seq} className={`lvl-${l.level}`}>
          <span className="muted">{new Date(l.ts * 1000).toLocaleTimeString("en-GB")}</span> {l.level !== "info" ? `[${l.level}] ` : ""}{readable(l.msg)}
        </li>
      ))}
    </ol>
  );
}

/** "2434 passed, 1 other" → "2,434 repo tests pass (1 skipped or other)". */
function baseHealthText(detail: string | null): string | null {
  if (!detail) return null;
  const m = /(\d+) passed(?:, (\d+) other)?/.exec(detail);
  if (!m) return detail;
  return `${num(Number(m[1]))} repo tests pass${m[2] ? ` (${m[2]} skipped or other)` : ""}`;
}

/** A stage note in plain words. The engine writes them for its log; on the candidate's row the task id is known,
 *  so it is dropped, and a few notes are reworded so they say what they measure. */
function stageNote(stage: string, detail: string | null): string {
  if (!detail) return "";
  // "07-slug [repaired]: …" or "07-slug: …" → "repaired version: …" or "…"
  let text = readable(detail).replace(/^\d{2,3}-[a-z0-9-]+(?: \[(\w+)\])?: /, (_m, v?: string) => (v ? `${versionWord(v)} version: ` : ""));
  if (stage === "spec") text = text.replace(/^(\d+) words$/, "first draft $1 words (the shipped spec is the trimmed one from Trace)");
  if (stage === "trace") {
    // one "lean words …" per round: the last round is the spec that ships
    const all = [...text.matchAll(/lean words (\d+), untraceable (\d+)/g)];
    const m = all[all.length - 1];
    const rounds = all.length;
    if (m) text = `${rounds} round${rounds === 1 ? "" : "s"}: shipped spec trimmed to ${m[1]} words, ${m[2]} untraceable assertion${m[2] === "1" ? "" : "s"}`;
  }
  if (stage === "mutation") {
    text = text.replace(/^changed pieces not caught (\d+)/, (_m, n: string) =>
      n === "0" ? "every behavioural piece caught" : `${n} behavioural piece${n === "1" ? "" : "s"} not caught`);
  }
  // later stages (mutation, fairness) can add or drop a test, so the shipped count may differ
  if (stage === "gold") text = text.replace(/, F2P (\d+)$/, ", $1 feature tests at this step");
  if (stage === "solver" || stage === "opus_solve") text = text.replace(/· hard yes/, "· hard").replace(/· hard no/, "· not hard").replace(/\bmean\b/, "mean reward");
  if (stage === "fairness") {
    // "repaired · flags tests 1, gold 0, today 0": what the referees flagged, in words ("today" = the "as today" probe)
    text = text.replace(/^(\w+) · flags (.*)$/, (_m, outcome: string, rest: string) => {
      const n = (k: string) => Number(new RegExp(`\\b${k} (\\d+)`).exec(rest)?.[1] ?? 0);
      const t = n("tests"), g = n("gold"), d = n("today");
      return `${outcome} · flagged: ${t} test${t === 1 ? "" : "s"}, ${g} in the gold, ${d} in unchanged behaviour`;
    });
  }
  return text;
}

/** A gate that only logs a target (spread warns on nearly every candidate): shown as a quiet note, not a warning. */
const NOTE_ONLY = new Set(["spread"]);

/** Gates whose "warn" is expected on most candidates: say so next to the detail. */
const WARN_NOTE: Record<string, string> = {
  spread: "logged targets, not failures: at least 3 files and at least 0.3 removed lines per added line; golds mostly add new code",
  building_block: "a warning only: the block repeats an earlier task's after one re-plan",
};

/** Harbor, Haiku and Opus run again when fairness repairs a task. */
const AGAIN_ON_REPAIR = ["harbor", "solver", "opus_solve"];

/** Fairness repaired the task, so Harbor and the solvers run again: one Recheck step after Fairness. */
function hasRecheck(l: Lane): boolean {
  return /^repaired\b/.test(l.stages.fairness?.detail ?? "") || AGAIN_ON_REPAIR.some((n) => l.stages[n]?.original);
}

/** A stage as its own step shows it: Harbor, Haiku and Opus on the original version (their re-runs are Recheck). */
function stageView(l: Lane, label: string): StageState | undefined {
  const st = l.stages[label];
  return st?.original && AGAIN_ON_REPAIR.includes(label) ? st.original : st;
}

/** The re-runs on the repaired version, with the time each took. */
function rechecks(l: Lane): { label: string; st: StageState; secs: number }[] {
  return AGAIN_ON_REPAIR.flatMap((label) => {
    const st = l.stages[label];
    return st?.original ? [{ label, st, secs: Math.max(0, (stageSecs(st) ?? 0) - (stageSecs(st.original) ?? 0)) }] : [];
  });
}

function recheckStatus(l: Lane): StageStatus {
  const r = rechecks(l);
  if (r.some((x) => x.st.status === "failed")) return "failed";
  if (r.some((x) => x.st.status === "started" || x.st.status === "retry") || l.phase === "checking") return r.length || l.phase === "checking" ? "started" : "pending";
  return r.length ? "ok" : "skipped";
}

function recheckSecs(l: Lane): number | null {
  const r = rechecks(l);
  return r.length ? r.reduce((a, x) => a + x.secs, 0) : null;
}

/** What the recheck is running now: "Haiku · 6:42". */
function recheckRunning(l: Lane, nowTs: number | null): string {
  const cur = rechecks(l).find((x) => x.st.status === "started" || x.st.status === "retry");
  if (!cur) return "";
  return [STAGE_TERM[cur.label]!.short, nowTs !== null ? clock(nowTs - cur.st.startTs) : ""].filter(Boolean).join(" · ");
}

/** The recheck's result in the opened row: Harbor on the repaired version, then the solves on it ("Haiku solved 1/3"). */
function recheckNote(l: Lane): string {
  const last = (model: "haiku" | "opus") => {
    const v = solvesByVersion(l, model);
    return v.length > 1 ? v[v.length - 1] : null;
  };
  const parts: string[] = [];
  const harbor = l.stages.harbor;
  if (harbor?.original) parts.push(`Harbor: ${stageNote("harbor", harbor.detail).replace(/^repaired version: /, "")}`);
  const h = last("haiku"), o = last("opus");
  if (h) parts.push(`Haiku solved ${h}`);
  if (o && l.stages.opus_solve?.original) parts.push(`Opus solved ${o}`);
  return parts.join("; ");
}

/** Planned (plan, novelty and dedupe done) but no build stage started yet: waiting for a free build worker. */
function isQueued(l: Lane): boolean {
  if (l.status !== "running" || l.phase !== "building") return false;
  if (l.stages.plan?.status !== "ok" || l.stages.novelty?.status !== "ok") return false;
  if (l.stages.dedupe && l.stages.dedupe.status !== "ok") return false;
  return !BUILD_STAGES.some((n) => l.stages[n]);
}

/** The row's result: the build outcome, then (valid tasks) the checks, then the certification. */
function laneResult(l: Lane, workers: number | null) {
  if (isQueued(l)) {
    return <StatusBadge status="queued" title={`Planned; waiting for a free build worker${workers ? ` (${workers} build in parallel)` : ""}.`}>Queued</StatusBadge>;
  }
  if (l.status === "running") return <StatusBadge status="running" />;
  if (l.status !== "valid") {
    const gate = l.status === "rejected" && l.reason ? (l.reason.split(":")[0] ?? "").trim() : "";
    return (
      <StatusBadge status={l.status} title={l.reason ? `${reasonText(l.reason)}${gate ? ` (${humanize(gate)})` : ""}` : undefined} />
    );
  }
  if (l.cert) {
    // Hard or not is on the Haiku step of the row, so the badge says only how far the certification got.
    const word = l.cert.certifiedHard ? "Certified hard" : l.cert.certifiedValid ? "Certified valid" : "Valid · not certified";
    return <StatusBadge status={l.cert.certifiedHard ? "hard" : l.cert.certifiedValid ? "valid" : "warn"} title={l.cert.label}>{word}</StatusBadge>;
  }
  if (l.phase === "checking") {
    return (
      <StatusBadge status="running" title="Every build gate passed. The Harbor check (gold 1.0, empty solution 0), Haiku and, if hard, Opus and the fairness checks are still running; it is certified when they end.">
        Built · in checks
      </StatusBadge>
    );
  }
  if (l.checked && !l.checked.error && l.checked.hard !== null) {
    return <StatusBadge status="valid" title="Certified when its checks end.">{l.checked.hard ? "Valid · hard" : "Valid · not hard"}</StatusBadge>;
  }
  return <StatusBadge status="valid" />;
}

/** Why a candidate has no solver attempts. */
function noTrialsText(l: Lane, solverOn: boolean): string {
  if (l.status === "rejected") return "None: the candidate was rejected before the solver.";
  if (l.status === "error") return "None: an engine error stopped the candidate before the solver.";
  if (l.status === "aborted") return "None: the run stopped before the solver.";
  if (!solverOn) return "None: this run had the solver turned off.";
  return "None yet.";
}

/** "anthropic/claude-haiku-5-5" → "Haiku"; the full id stays on hover. */
function modelName(model: string | null): string {
  const m = model ?? "";
  if (m.includes("haiku")) return "Haiku";
  if (m.includes("opus")) return "Opus";
  return m.replace(/^anthropic\//, "").replace(/^claude-/, "") || "–";
}

/** An attempt's result in a few words. Some feature tests passing is "Not solved": the F2P column has the count. */
function attemptWord(t: TrialResult): string {
  if (t.reward === 1) return "Solved";
  return !t.tag || /^f2p_partial:/.test(t.tag) ? "Not solved" : trialResult(t.tag);
}

/** Solver attempts, one table per package version (original, then repaired), numbered per model in each. */
function TrialTables({ trials }: { trials: TrialResult[] }) {
  const groups = new Map<string, TrialResult[]>();
  for (const t of trials) groups.set(t.version ?? "", [...(groups.get(t.version ?? "") ?? []), t]);
  return (
    <div className="stack" style={{ gap: 10 }}>
      {[...groups.entries()].map(([version, list]) => {
        const seen = new Map<string, number>();
        return (
          <div key={version}>
            {groups.size > 1 || version ? <h4 className="small" style={{ margin: "0 0 4px" }}>On the {versionWord(version || null)} version</h4> : null}
            <table className="data compact">
              <caption className="visually-hidden">Solver attempts on the {versionWord(version || null)} version</caption>
              <thead>
                <tr>
                  <th scope="col">Model</th>
                  <th scope="col">#</th>
                  <th scope="col" className="num">Reward</th>
                  <th scope="col" className="num">F2P</th>
                  <th scope="col">Result</th>
                  <th scope="col" className="num">Cost</th>
                  <th scope="col" className="num">Time</th>
                </tr>
              </thead>
              <tbody>
                {list.map((t, i) => {
                  const model = modelName(t.model);
                  const n = (seen.get(model) ?? 0) + 1;
                  seen.set(model, n);
                  return (
                    <tr key={i}>
                      <td title={(t.model ?? "").replace(/^anthropic\//, "")}>{model}</td>
                      <td>{n}</td>
                      <td className="num">{num(t.reward, 3)}</td>
                      <td className="num">{t.f2p ?? "–"}</td>
                      <td><StatusBadge status={t.reward === 1 ? "pass" : "fail"} title={t.reward === 1 ? undefined : trialResult(t.tag)}>{attemptWord(t)}</StatusBadge></td>
                      <td className="num">{usd(t.cost_usd, 3)}</td>
                      <td className="num">{duration(t.secs)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        );
      })}
    </div>
  );
}

/** "56 min" or "1 h 41 min": a row's time, to the minute. */
function roughDuration(secs: number | null): string {
  if (secs === null) return "–";
  const s = Math.max(0, Math.round(secs));
  if (s < 60) return `${s} s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
}

/** "3:12": a running step's clock. */
function clock(secs: number): string {
  const s = Math.max(0, Math.floor(secs));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${r}` : `${m}:${r}`;
}

/** One model's solves on each package version, in order: ["0/3", "2/3"] = 0 of 3 on the original, 2 of 3 repaired. */
function solvesByVersion(l: Lane, model: "haiku" | "opus"): string[] {
  const versions = [...new Set(l.trials.map((t) => t.version ?? ""))];
  return versions.flatMap((v) => {
    const ts = l.trials.filter((t) => (t.version ?? "") === v && (t.model ?? "").includes(model));
    return ts.length ? [`${ts.filter((t) => t.reward === 1).length}/${ts.length}`] : [];
  });
}

/** Where the lane's clock stops: the clock while it builds or checks; its end event (checks over, or rejected);
 *  for a lane the run cut off, the last thing it did. */
function laneEnd(l: Lane, nowTs: number | null): number | null {
  if (l.phase !== "done") return nowTs;
  if (l.endTs !== null && (l.checked || l.status !== "valid")) return l.endTs;
  return Math.max(l.endTs ?? 0, ...Object.values(l.stages).map((st) => st.ts)) || null;
}

/** A stage's state on the row. With no event it is "skipped" once the lane is done or a later stage has
 *  started (the dedupe judge also once novelty is done, when there are no earlier runs to compare with);
 *  else it is still waiting. */
function stepStatus(l: Lane, label: string, dedupeOn: boolean): StageStatus {
  if (label === RECHECK.label) return recheckStatus(l);
  const st = stageView(l, label);
  if (st) return st.status;
  const i = STAGES.findIndex((t) => t.label === label);
  const lastSeen = STAGES.reduce((acc, t, j) => (l.stages[t.label] ? j : acc), -1);
  const done = l.phase === "done";
  const novDone = ["ok", "failed"].includes(l.stages.novelty?.status ?? "");
  const passed = label === "certify"
    ? done && l.status !== "running"
    : done || i < lastSeen || (label === "dedupe" && !dedupeOn && novDone);
  return passed ? "skipped" : "pending";
}

/** What a running step is doing: its try, its clock. */
function runningNote(l: Lane, label: string, nowTs: number | null): string {
  if (label === RECHECK.label) return recheckRunning(l, nowTs);
  const st = l.stages[label];
  if (!st) return "";
  return [st.retries ? `try ${st.retries + 1}` : "", nowTs !== null ? clock(nowTs - st.startTs) : ""].filter(Boolean).join(" · ");
}

/** A step's line in the opened row: what it did, in plain words. */
function stepDetail(l: Lane, label: string, status: StageStatus, dedupeOn: boolean, nowTs: number | null): string {
  if (label === RECHECK.label) {
    if (status === "started" || status === "retry") return `running on the repaired version${recheckRunning(l, nowTs) ? `: ${recheckRunning(l, nowTs)}` : ""}`;
    const note = recheckNote(l);
    return note ? `repaired version: ${note}` : "";
  }
  const st = stageView(l, label);
  if (!st) {
    if (status !== "skipped") return "";
    if (label === "dedupe" && !dedupeOn) return "skipped: no earlier run to compare with";
    if (l.status === "rejected") return "not run: the candidate was rejected";
    if (l.status === "error") return "not run: an engine error stopped the candidate";
    if (l.status === "aborted") return "not run: the run stopped";
    if ((label === "opus_solve" || label === "fairness") && l.stages.solver?.status === "ok") return "skipped: only for tasks Haiku finds hard";
    return "";
  }
  if (status === "started" || status === "retry") return `running${runningNote(l, label, nowTs) ? `: ${runningNote(l, label, nowTs)}` : ""}`;
  if (label === "plan") return l.block ? `building block: ${l.block}` : "";
  if (label === "package") return "task folder written; files, AI tells and secrets checked";
  const note = stageNote(label, st.detail);
  return label === "harbor" && st.runs > 1 ? `${note} · ${st.runs} runs` : note;
}

/** The plan's title "API: what it does" as its two parts: the plain words are the row's title, the API shows in the
 *  opened row. A title without ": " is all plain words. */
function titleParts(title: string | null): { plain: string; api: string | null } {
  const t = plain(title);
  const i = t.indexOf(": ");
  if (i < 0) return { plain: t, api: null };
  const rest = t.slice(i + 2);
  return { plain: rest.charAt(0).toUpperCase() + rest.slice(1), api: t.slice(0, i) };
}

/** The row's number: 1 for c01 (the order the run planned them in). */
function laneNumber(id: string, index: number): number {
  const n = Number.parseInt(id.replace(/^\D+/, ""), 10);
  return Number.isFinite(n) ? n : index + 1;
}

/** The steps of a phase as the opened row lists them (Recheck after Fairness when there was a repair). */
function phaseSteps(l: Lane, stages: string[]): string[] {
  return hasRecheck(l) && stages.includes("fairness") ? stages.flatMap((x) => (x === "certify" ? [RECHECK.label, x] : [x])) : stages;
}

type PhaseState = "ok" | "started" | "retry" | "failed" | "pending" | "skipped";

/** One phase bar on the row, from its steps: failed if one failed; running (or retrying) while one runs or the phase
 *  is part done; done when every step is done or skipped; skipped when the candidate ended before it. */
function phaseState(l: Lane, stages: string[], dedupeOn: boolean): PhaseState {
  const st = phaseSteps(l, stages).map((label) => stepStatus(l, label, dedupeOn));
  if (st.includes("failed")) return "failed";
  if (st.includes("retry")) return "retry";
  if (st.includes("started")) return "started";
  const ok = st.filter((x) => x === "ok").length;
  if (ok && st.every((x) => x === "ok" || x === "skipped")) return "ok";
  if (l.phase === "done") return ok ? "ok" : "skipped";
  return ok ? "started" : "pending";
}

const PHASE_WORD: Record<PhaseState, string> = { ok: "done", started: "running", retry: "trying again", failed: "failed", pending: "waiting", skipped: "not reached" };

/** One line under the bars: what the candidate is doing now, or how it ended. `runOver`: the run has finished. */
function nowLine(l: Lane, dedupeOn: boolean, nowTs: number | null, runOver: boolean): string {
  if (l.cert) return hasRecheck(l) ? "repaired, then rechecked" : "done";
  if (l.status === "rejected") {
    const gate = l.reason ? (l.reason.split(":")[0] ?? "").trim() : "";
    return gate ? `${humanize(gate).toLowerCase()} gate failed` : "rejected";
  }
  if (l.status === "error") {
    const failed = PHASES.flatMap((p) => phaseSteps(l, p.stages)).find((label) => stepStatus(l, label, dedupeOn) === "failed");
    return failed ? `engine error in ${STAGE_TERM[failed]!.short}` : "engine error";
  }
  if (l.status === "aborted") return "the run stopped";
  if (isQueued(l)) return "waiting for a build worker";
  const steps = PHASES.flatMap((p) => phaseSteps(l, p.stages));
  const running = steps.filter((label) => ["started", "retry"].includes(stepStatus(l, label, dedupeOn)));
  const cur = running[running.length - 1];
  if (cur) {
    const note = runningNote(l, cur, nowTs);
    if (cur === RECHECK.label && !note) {
      // every re-run ended: the fairness stage audits the repaired version once more (no stage event of its own)
      return rechecks(l).every((x) => x.st.status === "ok") ? "Recheck · final fairness audit" : "Recheck";
    }
    return `${cur === RECHECK.label ? "Recheck" : STAGE_TERM[cur]!.short}${note ? ` · ${note}` : ""}`;
  }
  if (l.phase === "done" && l.status === "valid") return runOver ? "done, not certified" : "waiting for certification";
  const last = steps.filter((label) => stepStatus(l, label, dedupeOn) === "ok").pop();
  return last ? `${STAGE_TERM[last]!.short} done` : "starting";
}

/** The row's Haiku column: solves per version ("0/3 → 1/3"), "running" while the first attempts run. */
function haikuText(l: Lane): string {
  const v = solvesByVersion(l, "haiku");
  if (v.length) return v.join(" → ");
  return ["started", "retry"].includes(l.stages.solver?.status ?? "") ? "running" : "–";
}

function LaneDetail({ l, run, solverOn, dedupeOn, nowTs }: { l: Lane; run: RunDetail | undefined; solverOn: boolean; dedupeOn: boolean; nowTs: number | null }) {
  const [allGates, setAllGates] = useState(false);
  const task = l.task;
  const exportRow = task
    ? run?.tasks.find((t) => typeof t.instance_id === "string" && (t.instance_id === task || t.instance_id.endsWith(`-${task}`)))
    : undefined;
  const maxSecs = Math.max(1, recheckSecs(l) ?? 0, ...STAGES.map((t) => stageSecs(stageView(l, t.label)) ?? 0));
  const notPassed = l.gates.filter((g) => g.status !== "pass");
  const noted = notPassed.filter((g) => g.status === "warn" && NOTE_ONLY.has(g.gate)).length;
  const gates = allGates ? l.gates : notPassed;
  const solverUsd = l.trials.reduce((a, t) => a + (t.cost_usd ?? 0), 0);
  const tp = titleParts(l.title);
  return (
    <>
      {(tp.plain || tp.api) && (
        <div className="lane-about">
          {tp.plain && <p className="full">{tp.plain}</p>}
          {tp.api && <p className="small muted">Adds: <code>{tp.api}</code></p>}
        </div>
      )}
      {l.reason && l.status !== "valid" && (
        <p className="callout fail small" style={{ margin: "0 0 12px" }}>
          <strong>{reasonText(l.reason)}.</strong> {capitalize(readable(l.reason.replace(/^[a-z_]+: /, "")))}
        </p>
      )}
      <div className="lane-cols">
        <div>
          <h3>Steps</h3>
          {PHASES.map((p) => (
            <Fragment key={p.name}>
              <h4 className="phase-label">{p.name}</h4>
              <ul className="step-list">
                {phaseSteps(l, p.stages).map((label) => {
                  const status = stepStatus(l, label, dedupeOn);
                  const isRecheck = label === RECHECK.label;
                  const st = isRecheck ? rechecks(l).find((x) => x.st.status === "started" || x.st.status === "retry")?.st : stageView(l, label);
                  const secs = isRecheck ? recheckSecs(l) : stageSecs(st);
                  const note = stepDetail(l, label, status, dedupeOn, nowTs);
                  const running = status === "started" || status === "retry";
                  return (
                    <li key={label} className={status} title={STAGE_TERM[label]!.line}>
                      <span className="ic"><Icon name={STEP_ICON[status] ?? "dot"} className={status === "started" ? "spin" : undefined} /></span>
                      <span>{STAGE_TERM[label]!.short}<span className="visually-hidden">: {STATUS_WORD[status] ?? status}</span></span>
                      <span aria-hidden="true">{secs && !running ? <span className="bar" style={{ width: `${Math.max(2, (secs / maxSecs) * 100)}%` }} /> : null}</span>
                      <span className="d">{running && st && nowTs !== null ? clock(nowTs - st.startTs) : secs !== null ? roughDuration(secs) : ""}</span>
                      <span className="t" title={note || undefined}>{note}</span>
                    </li>
                  );
                })}
              </ul>
            </Fragment>
          ))}
        </div>
        <div>
          <h3>Gates</h3>
          {l.gates.length ? (
            <>
              <p className="small" style={{ margin: "0 0 6px" }}>
                {l.gates.length - notPassed.length} of {l.gates.length} pass{noted ? `, ${noted} logged as a note` : ""}
              </p>
              {gates.length > 0 && (
                <ul className="gate-list stacked">
                  {gates.map((g, i) => (
                    <li key={i}>
                      {g.status === "warn" && NOTE_ONLY.has(g.gate) ? <StatusBadge status="note">Note</StatusBadge> : <StatusBadge status={g.status} />}
                      <span>
                        <span className="mono" title={GATES[g.gate]}>{g.gate}</span>{" "}
                        <span className="muted">
                          {g.detail ? readable(g.detail) : GATES[g.gate] ?? ""}
                          {g.status === "warn" && WARN_NOTE[g.gate] ? <em> ({WARN_NOTE[g.gate]})</em> : null}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {notPassed.length < l.gates.length && (
                <p className="small" style={{ margin: "6px 0 0" }}>
                  <button type="button" className="btn-text" aria-expanded={allGates} onClick={() => setAllGates(!allGates)}>
                    {allGates ? (notPassed.length ? "Show only the gates that did not pass" : "Hide the gates") : `Show all ${l.gates.length} gates`}
                  </button>
                </p>
              )}
            </>
          ) : (
            <p className="muted small">No gate results yet.</p>
          )}
          <h3 style={{ marginTop: 16 }}>Solver attempts</h3>
          {!l.trials.length && l.stages.solver?.status === "started" && (
            <p className="muted small">Haiku is working on the task; its attempts appear here when all of them end.</p>
          )}
          {l.trials.length ? <TrialTables trials={l.trials} /> : l.stages.solver?.status === "started" ? null : (
            <p className="muted small">{noTrialsText(l, solverOn)}</p>
          )}
          <p className="small" style={{ marginTop: 10 }}>
            Cost: generation <strong>{usd(l.costUsd)}</strong> + solver <strong>{usd(solverUsd)}</strong> (billed API cost).
            {exportRow && (
              <>
                {" "}
                <Link to={`/tasks/${run!.export_source ?? run!.run_id}/${exportRow.instance_id}`}>Open the task →</Link>
              </>
            )}
          </p>
        </div>
      </div>
    </>
  );
}

/** A candidate the run has not started yet: a quiet row of the same height, so the list keeps its size as the run
 *  goes. `ended`: the run is over, so it never will. */
function WaitingRow({ num, ended }: { num: number; ended: boolean }) {
  return (
    <li className="lane waiting">
      <div className="lane-main">
        <span className="lane-num" aria-hidden="true">{num}</span>
        <span className="lane-toggle">
          <span className="visually-hidden">Candidate {num}: </span>
          <span className="t">{ended ? "Not started" : "Not started yet"}</span>
          <span className="s">{ended ? "the run ended before it" : "starts after the ones above"}</span>
        </span>
        <span className="lane-prog">
          <span className="pbars" aria-hidden="true">{PHASES.map((p) => <span key={p.name} className={`pbar ${ended ? "skipped" : "pending"}`} />)}</span>
          <span className="now">{ended ? "never started" : "waiting to start"}</span>
        </span>
        <span className="lane-facts">
          <span className="lane-haiku"><span className="lbl" aria-hidden="true">Haiku </span>–</span>
          <span className="num lane-cost">–</span>
          <span className="num lane-time">–</span>
          <span className="lane-result"><StatusBadge status={ended ? "skipped" : "pending"}>{ended ? "Not started" : "Waiting"}</StatusBadge></span>
        </span>
      </div>
    </li>
  );
}

/** `planned`: the run's size (its n), so every row shows from the start. `ended`: the run is over (or its process is gone). */
function Lanes({ s, run, nowTs, planned, ended }: { s: RunState; run: RunDetail | undefined; nowTs: number | null; planned: number; ended: boolean }) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  // The candidates by number (1 for c01), and a waiting row for each planned number not started yet.
  const byNum = new Map(s.laneOrder.map((id, i) => [laneNumber(id, i), id]));
  const total = Math.max(planned, ...byNum.keys(), 0);
  if (!total) return <p className="muted card-body">No candidates yet. Planning starts after the base-health check.</p>;
  const nums = [...new Set([...Array.from({ length: total }, (_, i) => i + 1), ...byNum.keys()])].sort((a, b) => a - b);
  const workers = typeof s.config?.workers === "number" ? s.config.workers : null;
  const solverOn = s.config?.k !== 0; // k = 0: Harbor check only, no solver
  const toggle = (id: string) => setOpen((o) => ({ ...o, [id]: !o[id] }));
  // A click anywhere on the row opens it, unless the reader was selecting text.
  const onRow = (id: string) => (_e: MouseEvent) => {
    if (!window.getSelection()?.toString()) toggle(id);
  };
  return (
    <>
      <ul className="legend phase-legend" aria-label="What the bar colours mean">
        {(["ok", "started", "retry", "failed", "pending"] as const).map((k) => (
          <li key={k}><span className={`pbar ${k}`} aria-hidden="true" />{PHASE_WORD[k]}</li>
        ))}
        <li className="note">Bars: {PHASES.map((p) => p.name).join(" · ")}. Elapsed: planning to last check, queue and checks included; build time is on the task page. Click a row for its steps, gates and solver attempts.</li>
      </ul>
      <div className="lane-head" aria-hidden="true">
        <span>#</span><span>Feature</span><span>Progress</span><span>Haiku</span><span className="num">Cost</span><span className="num">Elapsed</span><span>Result</span>
      </div>
      <ul className="lanes" aria-label="Candidates">
        {nums.map((num) => {
          const id = byNum.get(num);
          if (!id) return <WaitingRow key={`waiting-${num}`} num={num} ended={ended} />;
          const l = s.lanes[id]!;
          const isOpen = !!open[id];
          const solverUsd = l.trials.reduce((a, t) => a + (t.cost_usd ?? 0), 0);
          const end = laneEnd(l, nowTs);
          const tp = titleParts(l.title);
          const fullTitle = plain(l.title) || l.slug || "";
          const now = nowLine(l, s.dedupeOn, nowTs, !!s.finished);
          const hard = !!l.cert?.certifiedHard;
          return (
            <li key={id} className={`lane${isOpen ? " open" : ""}${hard ? " hard" : ""}`}>
              <div className="lane-main" onClick={onRow(id)}>
                <span className="lane-num" aria-hidden="true">{num}</span>
                <button
                  type="button"
                  className="lane-toggle"
                  aria-expanded={isOpen}
                  aria-controls={isOpen ? `lane-${id}` : undefined}
                  title={fullTitle || undefined}
                  onClick={(e) => { e.stopPropagation(); toggle(id); }}
                >
                  <span className="visually-hidden">Candidate {num}: </span>
                  <span className={`t${tp.plain || l.slug ? "" : " muted"}`}>{tp.plain || l.slug || "Planning…"}</span>
                  <span className="s">{l.cell ?? "?"}<span className="visually-hidden"> ({id})</span></span>
                </button>
                <span className="lane-prog">
                  <span className="pbars" role="img" aria-label={PHASES.map((p) => `${p.name} ${PHASE_WORD[phaseState(l, p.stages, s.dedupeOn)]}`).join(", ")}>
                    {PHASES.map((p) => {
                      const st = phaseState(l, p.stages, s.dedupeOn);
                      return <span key={p.name} className={`pbar ${st}`} title={`${p.name}: ${PHASE_WORD[st]}`} />;
                    })}
                  </span>
                  <span className="now" title={now}>{now}</span>
                </span>
                <span className="lane-facts">
                <span className={`lane-haiku${hard ? " hard" : ""}`} title="Haiku solves per package version: original → repaired">
                  <span className="visually-hidden">Haiku: </span><span className="lbl" aria-hidden="true">Haiku </span>{haikuText(l)}
                </span>
                <span className="num lane-cost" title={`Generation ${usd(l.costUsd)} + solver ${usd(solverUsd)} (billed API cost)`}>
                  <span className="visually-hidden">Cost: </span>{usd(l.costUsd + solverUsd)}
                </span>
                <span className="num lane-time" title={isQueued(l) ? "Waiting for a free build worker; its time shows once a worker picks it up" : "From planning to the end of its checks, waiting for a build worker included"}>
                  <span className="visually-hidden">Elapsed: </span>{isQueued(l) || end === null ? "–" : roughDuration(end - l.startedTs)}
                </span>
                <span className="lane-result">{laneResult(l, workers)}</span>
                </span>
              </div>
              {isOpen && (
                <div className="lane-detail" id={`lane-${id}`}>
                  <LaneDetail l={l} run={run} solverOn={solverOn} dedupeOn={s.dedupeOn} nowTs={nowTs} />
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}

type Seg = "done" | "checks" | "building" | "waiting" | "failed" | "stopped" | "unstarted";

const SEG_WORD: Record<Seg, string> = {
  done: "done", checks: "in checks", building: "building", waiting: "waiting", failed: "not valid", stopped: "stopped", unstarted: "not started",
};

/** Where a candidate is, for the run's summary bar: one segment per candidate. */
function laneSeg(l: Lane): Seg {
  if (l.status === "rejected" || l.status === "error") return "failed";
  if (l.status === "aborted") return "stopped";
  if (l.phase === "done") return "done";
  if (l.phase === "checking") return "checks";
  return isQueued(l) ? "waiting" : "building";
}

/** Haiku failed at least 2 of its attempts on the version it first saw (the difficulty rule), before certification. */
function hardForHaiku(l: Lane): boolean {
  if (l.checked && !l.checked.error && l.checked.hard !== null) return l.checked.hard;
  const first = l.trials.find((t) => (t.model ?? "").includes("haiku"))?.version ?? null;
  const ts = l.trials.filter((t) => (t.model ?? "").includes("haiku") && t.version === first);
  return ts.length > 0 && ts.filter((t) => t.reward !== 1).length >= 2;
}

/** Why the run did not end "ok": the reason the engine gave and any run-level gate that failed. */
function RunFailure({ s }: { s: RunState }) {
  if (!s.finished || s.finished.status === "ok") return null;
  const sum = s.finished.summary ?? {};
  const why = str(sum.error) ?? str(sum.reason) ?? str(sum.aborted);
  const failed = s.runGates.filter((g) => g.status === "fail");
  if (!why && !failed.length) return null;
  return (
    <div className="callout fail small">
      {why && <p>{readable(why)}</p>}
      {failed.map((g, i) => (
        <p key={i}><span className="mono">{g.gate}</span> gate failed{g.detail ? `: ${readable(g.detail)}` : ""}</p>
      ))}
    </div>
  );
}

export function RunPage() {
  const { runId = "" } = useParams();
  useTitle(`Run ${runId}`);
  // One request, polled every 5 s only while the run is alive or still starting.
  const [pollMs, setPollMs] = useState<number>();
  const detail = useApi(() => api.run(runId), [runId], pollMs);
  const run = detail.data;
  const following = !!run && (run.alive || run.status === "starting");
  useEffect(() => setPollMs(following ? 5000 : undefined), [following]);
  const ev = useRunEvents(runId, run?.alive);
  const s = ev.state;
  const n = typeof s.config?.n === "number" ? s.config.n : run?.summary?.candidates ?? s.laneOrder.length;
  // finished = build and checks over; "checking" = valid, Haiku / fairness still running
  const lanes = s.laneOrder.map((id) => s.lanes[id]!);
  // One segment per planned candidate, in row order; a candidate not started yet is "waiting".
  const segByNum = new Map(s.laneOrder.map((id, i) => [laneNumber(id, i), laneSeg(s.lanes[id]!)]));
  const segTotal = Math.max(n, ...segByNum.keys(), 0);
  const runEnded = !!s.finished || (ev.mode !== "replay" && !run?.alive);
  const segs: Seg[] = Array.from({ length: segTotal }, (_, i) => segByNum.get(i + 1) ?? (runEnded ? "unstarted" : "waiting"));
  const segCount = (k: Seg) => segs.filter((x) => x === k).length;
  const finished = lanes.filter((l) => l.phase === "done").length;
  const valid = lanes.filter((l) => l.status === "valid").length;
  const rejected = lanes.filter((l) => l.status === "rejected").length;
  const errored = lanes.filter((l) => l.status === "error").length;
  const stopped = lanes.filter((l) => l.status === "aborted").length;
  const certifiedHard = lanes.filter((l) => l.cert?.certifiedHard).length;
  const hardInChecks = lanes.filter((l) => !l.cert && l.status === "valid" && hardForHaiku(l)).length;
  // Tick only while the process is alive: a crashed run (no run_finished) stops at its last event.
  const ticking = ev.mode === "live" && !s.finished && !!run?.alive;
  const now = useNow(ticking);
  // Elapsed = run time of all parts (a resumed run counts each part, not the pause); stops at run_finished.
  const elapsed = runSecs(s, ticking ? now : null);
  const after = s.after;

  // A failed poll keeps the page as it was; only a first load that fails shows the error.
  if (!run) {
    if (isMissing(detail.error)) {
      return <Empty level={1} title="Run not found" action={<Link className="btn" to="/runs">All runs</Link>}><p className="mono">{runId}</p></Empty>;
    }
    if (detail.error) return <><h1>Run {runId}</h1><ErrorState error={detail.error} retry={detail.reload} /></>;
    return <Loading />;
  }

  const statusWord = run.alive ? "running" : run.status;
  const genModel = str(s.config?.gen_model ?? run.run.config?.gen_model);
  const notes = [rejected && `${rejected} rejected`, errored && `${errored} engine error${errored === 1 ? "" : "s"}`, stopped && `${stopped} stopped`].filter(Boolean);
  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumbs"><Link to="/runs">Runs</Link> / {runId}</div>
          <div className="row">
            <h1 className="mono">{runId}</h1>
            {/* during a replay the rows show the past, so the run's final status would contradict them */}
            {ev.mode === "replay" ? <StatusBadge status="pending">Replay</StatusBadge> : <StatusBadge status={statusWord} />}
          </div>
          <p className="lede">
            Started {when(run.run.started_at ?? s.startedTs)}
            {(run.run.backend ?? s.backend) && (run.run.backend ?? s.backend) !== "api" && <> · backend <span className="mono">{run.run.backend ?? s.backend}</span></>}
            {genModel && <> · generation model <span className="mono">{genModel}</span>{genModel === "haiku" ? " (a cheap wiring test, not for real tasks)" : ""}</>}
            {s.cells.length > 0 && <> · cells: <span className="mono">{[...new Set(s.cells)].join(", ")}</span></>}
          </p>
          {run.shipped && (
            <p className="small muted">
              Shipped with the dataset: this is the run's own event log, copied by <code>factory export</code> into <code>dataset/run_logs/{runId}/</code>. Replay it to watch the tasks being made; its tasks open from <code>dataset/</code>.
            </p>
          )}
        </div>
        <div className="row">
          {run.alive ? (
            <ConfirmButton
              label={<><Icon name="stop" />Stop run</>}
              className="btn btn-danger"
              title="Stop this run?"
              body={<p>The run gets a stop signal, cleans up its containers and records status "stopped". Finished candidates stay on disk; the same run id resumes from the cache.</p>}
              confirmLabel="Stop run"
              danger
              onConfirm={async () => {
                await api.stopRun(runId);
                detail.reload();
              }}
            />
          ) : (
            ev.loaded && ev.events.length > 0 && (
              ev.mode === "replay" ? (
                <>
                  <button type="button" className="btn" onClick={() => ev.replay.setPlaying(!ev.replay.playing)} aria-pressed={ev.replay.playing}>
                    <Icon name={ev.replay.playing ? "pause" : "play"} />{ev.replay.playing ? "Pause" : ev.replay.pos >= ev.events.length ? "Play again" : "Play"}
                  </button>
                  <Seg label="Replay speed" value={ev.replay.speed} onChange={ev.replay.setSpeed}
                    options={[{ value: 10, label: "10×" }, { value: 60, label: "60×" }, { value: 600, label: "600×" }, { value: 3600, label: "3600×" }]} />
                  <button type="button" className="btn" onClick={ev.replay.stop}>Show final</button>
                </>
              ) : (
                <button type="button" className="btn" onClick={ev.replay.start}><Icon name="play" />Replay run</button>
              )
            )
          )}
        </div>
      </div>

      <div role="status" aria-live="polite" className="visually-hidden">{s.announcement}</div>

      {ev.error && !isMissing(ev.error) && <ErrorState error={ev.error} />}
      {!ev.loaded && !ev.error && <Loading label="Loading the event log" />}
      {ev.loaded && ev.events.length === 0 && (
        <div className="callout warn"><p>This run has no events yet{run.alive ? ": it is starting up." : "."}</p></div>
      )}

      {ev.loaded && ev.events.length > 0 && (
        <div className="stack" style={{ gap: 20 }}>
          {ev.mode === "replay" && (
            <div className="card card-pad">
              <label htmlFor="seek" className="small">Replay position: event {ev.replay.pos} of {ev.events.length}</label>
              <input id="seek" type="range" min={0} max={ev.events.length} value={ev.replay.pos}
                onChange={(e) => ev.replay.seek(Number(e.target.value))} style={{ width: "100%" }} />
            </div>
          )}
          <div className="stats run-stats">
            <Stat label="Candidates" value={<>{finished}<small>of {segTotal} done</small></>} note={<>
              <span className="segbar" role="img" aria-label={segs.map((x, i) => `${i + 1} ${SEG_WORD[x]}`).join(", ")}>
                {segs.map((x, i) => <span key={i} className={`seg ${x}`} title={`${i + 1}: ${SEG_WORD[x]}`} />)}
              </span>
              <span className="one-line">
                {/* not valid ones are counted on the Valid card */}
                {(["checks", "building", "waiting", "stopped", "unstarted"] as const).filter((k) => segCount(k)).map((k) => `${segCount(k)} ${SEG_WORD[k]}`).join(" · ")
                  || (finished ? "all finished" : "–")}
              </span>
            </>} />
            <Stat label="Valid" value={valid} note={<span className="one-line">{notes.length ? notes.join(" · ") : "none rejected"}</span>} />
            <Stat label="Certified hard" value={<span className={certifiedHard ? "hard-count" : undefined}>{certifiedHard}</span>} note={
              <span className="one-line" title="Hard: Haiku fails at least 2 of its 3 attempts. Certified: the fairness checks passed and Opus solved it from the spec. While the run goes, the note counts tasks Haiku found hard whose fairness checks are still running.">
                {hardInChecks
                  ? `${hardInChecks} hard, in fairness checks`
                  : s.finished && !certifiedHard ? "none in this run" : "hard, fair, solved by Opus"}
              </span>} />
            <Stat label="Cost" value={<span title={`Generation ${usd(s.genUsd)} over ${s.llmCalls} calls (${tokens(s.inputTokens)} in / ${tokens(s.outputTokens)} out${s.cachedCalls ? `, ${s.cachedCalls} from cache, not billed` : ""}) + solver ${usd(s.solverUsd)} over ${s.trials} Haiku and Opus attempts. Billed API cost.${s.finished && valid ? " Per valid task: the generation cost only (rejects included) over the valid tasks, as on the Runs list." : ""}${ticking ? " A model call or solver is counted when it ends." : ""}`}>
              {usd(s.genUsd + s.solverUsd)}</span>} note={
              <span className="one-line">
                {s.finished && valid ? `${usd(genPerValid(run.summary) ?? s.genUsd / valid)} generation per valid task` : `${usd(s.genUsd)} gen + ${usd(s.solverUsd)} solver`}
              </span>} />
            <Stat label="Time" value={duration(elapsed)} note={<span className="one-line">{
              ev.mode === "replay" ? "replay: time at this point" : s.finished ? (s.finished.status === "ok" ? "finished" : `ended: ${(STATUS_WORD[s.finished.status] ?? s.finished.status).toLowerCase()}`) : run.alive ? "running" : "the process is gone"}</span>} />
          </div>
          {s.finished && after.events > 0 && (
            <div className="callout warn">
              <p>
                <strong>{after.events} event{after.events === 1 ? "" : "s"} logged after the run finished</strong>
                {after.lastTs != null && <> (until {when(after.lastTs)})</>}, for example a stage re-run by hand.
                They are in the log and in their candidate's row, but not in the totals above:
                {" "}{usd(after.genUsd)} generation cost over {after.llmCalls} call{after.llmCalls === 1 ? "" : "s"},
                {" "}{usd(after.solverUsd)} solver cost over {after.trials} attempt{after.trials === 1 ? "" : "s"}.
              </p>
            </div>
          )}

          <section className="card" aria-labelledby="h-lanes">
            <div className="card-head">
              <div>
                <h2 id="h-lanes">Candidates</h2>
                <p>
                  {BASE_HEALTH.short}:{" "}
                  {s.baseHealth ? <StatusBadge status={s.baseHealth.status}>{baseHealthText(s.baseHealth.detail) ?? STATUS_WORD[s.baseHealth.status]}</StatusBadge> : <StatusBadge status="pending">waiting</StatusBadge>}
                  {" "}· Click a candidate to see each step, its gates and the solver attempts.
                </p>
              </div>
            </div>
            {/* live: the ticking clock; replay or a log without an end: the time of the last event shown */}
            <Lanes s={s} run={run} nowTs={ticking ? now : s.lastTs} planned={n}
              ended={!!s.finished || (ev.mode !== "replay" && !run.alive)} />
            <p className="card-body small muted" style={{ borderTop: "1px solid var(--line)", margin: 0 }}>
              What each step does: <Link to="/how-it-works">How it works</Link>.
            </p>
          </section>

          {/* Log and result one above the other, each the full width */}
          <section className="card" aria-labelledby="h-log">
            <div className="card-head"><h2 id="h-log">Log</h2><span className="small muted">last {Math.min(s.logs.length, 60)} lines</span></div>
            <div className="card-body">
              <LogTail lines={s.logs.slice(-60)} />
              {run.log_tail && s.finished?.status !== "ok" && (
                <details style={{ marginTop: 10 }}>
                  <summary className="small muted" style={{ cursor: "pointer" }}>Process output (stdout and stderr, for errors)</summary>
                  <pre className="block" style={{ marginTop: 8 }}>{run.log_tail}</pre>
                </details>
              )}
            </div>
          </section>
          <section className="card" aria-labelledby="h-result">
            <div className="card-head"><h2 id="h-result">Result</h2></div>
            <div className="card-body stack" style={{ gap: 10 }}>
              {s.finished ? (
                <>
                  <p><StatusBadge status={s.finished.status} /> after {duration(elapsed)}{s.parts > 1 ? ` of run time over ${s.parts} parts` : ""}</p>
                  <RunFailure s={s} />
                  {run.tasks.length ? (
                    <ul style={{ margin: 0, paddingLeft: 18 }}>
                      {run.tasks.map((t) => (
                        <li key={t.instance_id}>
                          <Link to={`/tasks/${run.export_source ?? runId}/${t.instance_id}`}>{plain(t.title) || t.instance_id}</Link>{" "}
                          {t.certified_hard ? <StatusBadge status="pass">Certified hard</StatusBadge> : t.certified_valid ? <StatusBadge status="pass">Certified valid</StatusBadge> : null}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted small">{run.shipped ? "No task of this run is in dataset/." : run.has_export ? "The export has no tasks." : "No export folder yet (runs/<id>/export/)."}</p>
                  )}
                </>
              ) : (
                <p className="muted">{run.alive ? "The run is still going." : ev.mode === "replay" ? "Replay in progress." : "The run's process is gone and its log has no end (a crash or a hard kill): the rows show where it stopped."}</p>
              )}
            </div>
          </section>

          {run.funnel && run.funnel.steps.some((x) => (x.count ?? 0) > 0) && (
            <section className="card" aria-labelledby="h-rfunnel">
              <div className="card-head">
                <div>
                  <h2 id="h-rfunnel">Gate funnel for this run</h2>
                  {run.alive && <p>So far: {s.laneOrder.length} of {n} candidates started. The counts grow as the run goes.</p>}
                </div>
              </div>
              <div className="card-body"><Funnel data={run.funnel} title={`Gate funnel for run ${runId}`} defs={false} /></div>
            </section>
          )}
        </div>
      )}
    </>
  );
}
