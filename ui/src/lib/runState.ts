// Folds the event log (docs/ARCHITECTURE.md, "Event log") into the state the live-run view draws.
// The same reducer serves a live run, a refresh mid-run (replay from seq 1, then stream) and a replay.

import type { FactoryEvent } from "./api";
import { isRecord, numOr, str } from "./format";

export type StageStatus = "pending" | "started" | "ok" | "failed" | "retry" | "skipped";

export interface StageState {
  status: StageStatus; secs: number | null; detail: string | null; ts: number;
  /** When the current run of the stage started (a running stage's clock). */
  startTs: number;
  /** Time of the stage's earlier runs: Harbor, Haiku and Opus run again on a repaired version. */
  earlierSecs: number;
  /** How many times the stage started (1 for most stages). */
  runs: number;
  /** Retries in the current run (gold tries again when its tests fail). */
  retries: number;
  /** Harbor, Haiku and Opus after a fairness repair: the stage as it ended on the original version. */
  original?: Omit<StageState, "original">;
}

/** A stage's time over all its runs. */
export function stageSecs(st: StageState | undefined): number | null {
  if (!st) return null;
  return st.secs === null && st.earlierSecs === 0 ? null : st.earlierSecs + (st.secs ?? 0);
}
export interface GateResult { gate: string; status: string; detail: string | null; ts: number }
export interface TrialResult {
  task: string | null; model: string | null; agent: string | null; trial: number | null; reward: number | null; f2p: string | null;
  tag: string | null; cost_usd: number | null; secs: number | null;
  /** The package version the check ran on ("tasks" = original, "repaired"), from the Harbor stage that opened it. */
  version: string | null;
}

export interface Lane {
  id: string;
  cell: string | null;
  slug: string | null;
  title: string | null;
  task: string | null;
  status: "running" | "valid" | "rejected" | "error" | "aborted";
  /** building until cand_finished; a valid task is then "checking" (Harbor, solver, fairness) until cand_checked. */
  phase: "building" | "checking" | "done";
  /** cand_checked: the final version's difficulty label. */
  checked: { hard: boolean | null; resolvedAtK: string | null; error: string | null } | null;
  /** cand_certified, at the end of the run. */
  cert: { label: string; certifiedValid: boolean; certifiedHard: boolean } | null;
  reason: string | null;
  stages: Record<string, StageState>;
  gates: GateResult[];
  trials: TrialResult[];
  /** Version of the package the current Harbor and solver check runs on. */
  checkVersion: string | null;
  costUsd: number;
  startedTs: number;
  /** When the candidate's work ended: cand_finished, then cand_checked for a valid task. Null while it runs. */
  endTs: number | null;
  /** The plan's main mechanism from the pack's building blocks. */
  block: string | null;
}

export interface LogLine { seq: number; ts: number; level: string; msg: string; cand: string | null }

export interface RunState {
  lastSeq: number;
  runId: string | null;
  config: Record<string, unknown> | null;
  backend: string | null;
  cells: string[];
  /** The dedupe judge runs only when earlier runs exist; the run says so in a log line at its start. */
  dedupeOn: boolean;
  startedTs: number | null;
  lastTs: number | null;
  /** Run time of the parts that ended (a stopped run resumed with the same id has several parts). */
  doneSecs: number;
  /** Start of the current part (the latest run_started). */
  partStartTs: number | null;
  parts: number;
  finished: { status: string; ts: number; summary: Record<string, unknown> | null } | null;
  baseHealth: StageState | null;
  runGates: GateResult[];
  laneOrder: string[];
  lanes: Record<string, Lane>;
  genUsd: number;
  solverUsd: number;
  inputTokens: number;
  outputTokens: number;
  llmCalls: number;
  /** Calls answered from the cache (a resumed or re-run run): nothing billed, so not in genUsd. */
  cachedCalls: number;
  trials: number;
  /** Spend logged after run_finished (for example a stage re-run by hand). Kept out of the run's totals. */
  after: { events: number; genUsd: number; solverUsd: number; llmCalls: number; trials: number; lastTs: number | null };
  logs: LogLine[];
  announcement: string;
}

export const emptyRun: RunState = {
  lastSeq: 0, runId: null, config: null, backend: null, cells: [], dedupeOn: false, startedTs: null, lastTs: null,
  doneSecs: 0, partStartTs: null, parts: 0,
  finished: null, baseHealth: null, runGates: [], laneOrder: [], lanes: {}, genUsd: 0, solverUsd: 0, inputTokens: 0,
  outputTokens: 0, llmCalls: 0, cachedCalls: 0, trials: 0,
  after: { events: 0, genUsd: 0, solverUsd: 0, llmCalls: 0, trials: 0, lastTs: null }, logs: [], announcement: "",
};

const MAX_LOGS = 300;

function detailText(d: unknown): string | null {
  if (d === null || d === undefined) return null;
  if (typeof d === "string") return d;
  if (isRecord(d)) {
    if (typeof d.title === "string") return d.title;
    return JSON.stringify(d);
  }
  return String(d);
}

function lane(state: RunState, id: string, ts: number): [RunState, Lane] {
  const existing = state.lanes[id];
  if (existing) return [state, existing];
  const fresh: Lane = {
    id, cell: null, slug: null, title: null, task: null, status: "running", phase: "building", checked: null,
    cert: null, reason: null, stages: {}, gates: [], trials: [], checkVersion: null, costUsd: 0, startedTs: ts,
    endTs: null, block: null,
  };
  return [{ ...state, laneOrder: [...state.laneOrder, id], lanes: { ...state.lanes, [id]: fresh } }, fresh];
}

function put(state: RunState, l: Lane): RunState {
  return { ...state, lanes: { ...state.lanes, [l.id]: l } };
}

function hardWords(hard: boolean | null, k: string | null): string {
  if (hard === null) return "difficulty not measured";
  return `${hard ? "hard" : "not hard"}${k ? ` (solved ${k})` : ""}`;
}

function log(state: RunState, e: FactoryEvent, level: string, msg: string): RunState {
  const logs = [...state.logs, { seq: e.seq, ts: e.ts, level, msg, cand: e.cand }];
  return { ...state, logs: logs.length > MAX_LOGS ? logs.slice(-MAX_LOGS) : logs };
}

export function reduce(state: RunState, e: FactoryEvent): RunState {
  if (typeof e.seq === "number" && e.seq <= state.lastSeq) return state;
  let s: RunState = { ...state, lastSeq: typeof e.seq === "number" ? e.seq : state.lastSeq, lastTs: e.ts ?? state.lastTs };
  if (s.startedTs === null && typeof e.ts === "number") s.startedTs = e.ts;
  const cand = typeof e.cand === "string" ? e.cand : null;
  // After run_finished and before any resume (a new run_started): shown, but not counted in the run's totals.
  const late = s.finished !== null && e.type !== "run_started";
  if (late) s.after = { ...s.after, events: s.after.events + 1, lastTs: e.ts ?? s.after.lastTs };

  switch (e.type) {
    case "run_started": {
      // A second run_started in the same log is a resume of a stopped run: the run is open again.
      s = {
        ...s,
        finished: null,
        partStartTs: e.ts,
        parts: s.parts + 1,
        runId: str(e.run_id),
        config: isRecord(e.config) ? e.config : null,
        backend: str(e.backend),
        // cells is a list of names, or of {cand, cell} pairs
        cells: Array.isArray(e.cells)
          ? e.cells.map((c) => (typeof c === "string" ? c : isRecord(c) ? str(c.cell) : null)).filter((c): c is string => !!c)
          : [],
        startedTs: state.parts > 0 && state.startedTs !== null ? state.startedTs : e.ts,
      };
      return log(s, e, "info", s.parts > 1 ? `Run ${str(e.run_id) ?? ""} resumed (part ${s.parts})` : `Run ${str(e.run_id) ?? ""} started`);
    }
    case "cand_started": {
      if (!cand) return s;
      const [s2, l] = lane(s, cand, e.ts);
      // A resumed run starts the candidate over: a fresh row (building again until its new cand_finished).
      // Its billed cost so far stays: those calls were paid for.
      return log(put(s2, {
        ...l, cell: str(e.cell) ?? l.cell, startedTs: e.ts, status: "running", phase: "building", checked: null, cert: null,
        reason: null, stages: {}, gates: [], trials: [], checkVersion: null, endTs: null, block: null,
      }), e, "info", `${cand} started (cell ${str(e.cell) ?? "?"})`);
    }
    case "stage": {
      const name = str(e.stage) ?? "?";
      const status = (str(e.status) ?? "started") as StageStatus;
      const fresh: StageState = { status, secs: numOr(e.secs), detail: detailText(e.detail), ts: e.ts, startTs: e.ts, earlierSecs: 0, runs: 1, retries: 0 };
      if (!cand) {
        if (name === "base_health") s = { ...s, baseHealth: fresh };
        if (status === "failed") s = log(s, e, "error", `${name} failed${fresh.detail ? `: ${fresh.detail}` : ""}`);
        return s;
      }
      const [s2, l] = lane(s, cand, e.ts);
      const prev = l.stages[name];
      // A stage that starts again after it ended (Harbor, Haiku and Opus on a repaired version) keeps its earlier time.
      const again = !!prev && status === "started" && prev.status !== "started" && prev.status !== "retry";
      // Which version this run checks: Harbor names it in its start event; Haiku and Opus follow the last Harbor check.
      const version = name === "harbor" && status === "started" ? /\[(\w+)\]/.exec(fresh.detail ?? "")?.[1] ?? null : l.checkVersion;
      const onRepaired = version === "repaired";
      const st: StageState = !prev ? fresh : {
        ...fresh,
        startTs: status === "started" ? e.ts : prev.startTs,
        earlierSecs: again ? prev.earlierSecs + (prev.secs ?? 0) : prev.earlierSecs,
        runs: again ? prev.runs + 1 : prev.runs,
        retries: again ? 0 : prev.retries + (status === "retry" ? 1 : 0),
        original: prev.original ?? (again && onRepaired ? prev : undefined),
      };
      const next: Lane = { ...l, stages: { ...l.stages, [name]: st } };
      // "pallets__…-07-slug [repaired]": the Harbor check, and the solver attempts after it, run on this version
      if (name === "harbor" && status === "started") next.checkVersion = /\[(\w+)\]/.exec(st.detail ?? "")?.[1] ?? null;
      if (name === "plan" && status === "ok" && isRecord(e.detail)) {
        next.slug = str(e.detail.slug) ?? next.slug;
        next.title = str(e.detail.title) ?? next.title;
        next.cell = str(e.detail.cell) ?? next.cell;
        next.block = str(e.detail.building_block) ?? next.block;
      }
      let out = put(s2, next);
      if (status === "failed" || status === "retry") {
        out = log(out, e, status === "failed" ? "error" : "warn", `${cand} ${name} ${status}${st.detail ? `: ${st.detail}` : ""}`);
      }
      return out;
    }
    case "gate": {
      const g: GateResult = { gate: str(e.gate) ?? "?", status: str(e.status) ?? "?", detail: detailText(e.detail), ts: e.ts };
      if (!cand) return { ...s, runGates: [...s.runGates, g] };
      const [s2, l] = lane(s, cand, e.ts);
      // A failed gate fails the stage that ran it: the stage itself ends "ok" (it ran), the gate gives the verdict.
      const stageName = GATE_STAGE[g.gate];
      const stage = stageName ? l.stages[stageName] : undefined;
      const stages = g.status === "fail" && stageName && stage?.status === "ok" ? { ...l.stages, [stageName]: { ...stage, status: "failed" as const } } : l.stages;
      let out = put(s2, { ...l, gates: [...l.gates, g], stages });
      if (g.status === "fail") out = log(out, e, "error", `${cand} gate ${g.gate} failed${g.detail ? `: ${g.detail}` : ""}`);
      return out;
    }
    case "llm_call": {
      if (e.cached === true) return late ? s : { ...s, cachedCalls: s.cachedCalls + 1 }; // replayed from the cache: not spent now
      const cost = numOr(e.cost_usd) ?? 0;
      s = late
        ? { ...s, after: { ...s.after, genUsd: s.after.genUsd + cost, llmCalls: s.after.llmCalls + 1 } }
        : {
            ...s,
            genUsd: s.genUsd + cost,
            inputTokens: s.inputTokens + (numOr(e.input_tokens) ?? 0),
            outputTokens: s.outputTokens + (numOr(e.output_tokens) ?? 0),
            llmCalls: s.llmCalls + 1,
          };
      if (!cand) return s;
      const [s2, l] = lane(s, cand, e.ts);
      return put(s2, { ...l, costUsd: l.costUsd + cost });
    }
    case "trial": {
      const t: TrialResult = {
        task: str(e.task), model: str(e.model), agent: str(e.agent), trial: numOr(e.trial), reward: numOr(e.reward),
        f2p: str(e.f2p), tag: str(e.tag), cost_usd: numOr(e.cost_usd), secs: numOr(e.secs),
        version: cand ? s.lanes[cand]?.checkVersion ?? null : null,
      };
      s = late
        ? { ...s, after: { ...s.after, solverUsd: s.after.solverUsd + (t.cost_usd ?? 0), trials: s.after.trials + 1 } }
        : { ...s, solverUsd: s.solverUsd + (t.cost_usd ?? 0), trials: s.trials + 1 };
      if (!cand) return s;
      const [s2, l] = lane(s, cand, e.ts);
      return put(s2, { ...l, trials: [...l.trials, t] });
    }
    case "cand_finished": {
      if (!cand) return s;
      const [s2, l] = lane(s, cand, e.ts);
      const status = (str(e.status) ?? "error") as Lane["status"];
      const stages = { ...l.stages };
      for (const [k, v] of Object.entries(stages)) if (v.status === "started") stages[k] = { ...v, status: status === "valid" ? "ok" : "failed" };
      const checking = status === "valid" && s.finished === null; // every valid package gets a Harbor check
      const next: Lane = {
        ...l, status, phase: checking ? "checking" : "done", reason: str(e.reason), task: str(e.task) ?? l.task,
        slug: str(e.slug) ?? l.slug, title: str(e.title) ?? l.title, stages, endTs: e.ts,
      };
      const msg = status === "valid"
        ? `${cand} built: valid${checking ? ", checking difficulty" : ""}`
        : `${cand} finished: ${status === "rejected" ? `rejected${next.reason ? `: ${next.reason}` : ""}` : status === "aborted" ? "stopped before it finished" : "error"}`;
      const out = log(put(s2, next), e, status === "valid" ? "info" : "warn", msg);
      return { ...out, announcement: `Candidate ${msg}` };
    }
    case "cand_checked": {
      if (!cand) return s;
      const [s2, l] = lane(s, cand, e.ts);
      const hard = typeof e.hard === "boolean" ? e.hard : null;
      const checked = { hard, resolvedAtK: str(e.resolved_at_k), error: str(e.error) };
      const msg = `${cand} checks done: ${checked.error ? `error (${checked.error})` : hardWords(hard, checked.resolvedAtK)}`;
      const out = log(put(s2, { ...l, phase: "done", checked, endTs: e.ts }), e, checked.error ? "warn" : "info", msg);
      return { ...out, announcement: `Candidate ${msg}` };
    }
    case "cand_certified": {
      if (!cand) return s;
      const [s2, l] = lane(s, cand, e.ts);
      const cert = { label: str(e.label) ?? "certified", certifiedValid: e.certified_valid === true, certifiedHard: e.certified_hard === true };
      return log(put(s2, { ...l, cert }), e, "info", `${cand} ${cert.label}`);
    }
    case "log": {
      if (!cand && /^dedupe: \d+ ideas from earlier runs/.test(str(e.msg) ?? "")) s = { ...s, dedupeOn: true };
      return log(s, e, str(e.level) ?? "info", `${cand ? `${cand} ` : ""}${str(e.msg) ?? ""}`);
    }
    case "run_finished": {
      const status = str(e.status) ?? "ok";
      const part = s.partStartTs ?? s.startedTs;
      s = { ...s, doneSecs: s.doneSecs + (part !== null && typeof e.ts === "number" ? Math.max(0, e.ts - part) : 0), partStartTs: null };
      // Nothing runs after run_finished (also for logs without cand_checked, or a stopped run).
      s = settle(s);
      const out = log({ ...s, finished: { status, ts: e.ts, summary: isRecord(e.summary) ? e.summary : null } }, e,
        status === "ok" ? "info" : "warn", `Run finished: ${status}`);
      return { ...out, announcement: `Run finished: ${status}` };
    }
    default:
      return s;
  }
}

/** Gates whose failure rejects the candidate, and the stage that runs each one. */
const GATE_STAGE: Record<string, string> = {
  novelty: "novelty", dedupe: "dedupe", traceability: "trace", structure: "package", name_integrity: "package", mutation: "mutation",
};

/** The run has ended (run_finished, or its process is gone): every lane is done, a candidate still building was
 *  stopped before it finished, and a stage still running was cut off. */
export function settle(s: RunState): RunState {
  const lanes = Object.fromEntries(Object.entries(s.lanes).map(([k, l]) => {
    if (l.phase === "done" && l.status !== "running") return [k, l];
    const stages = Object.fromEntries(Object.entries(l.stages).map(([n, st]) =>
      [n, st.status === "started" ? { ...st, status: "failed" as const, detail: "cut off: the run ended while this stage ran" } : st]));
    return [k, { ...l, phase: "done" as const, status: l.status === "running" ? "aborted" as const : l.status, stages }];
  }));
  return { ...s, lanes };
}

/** Run time over all parts: finished parts plus the open part up to `now` (live) or the last event (crashed log). */
export function runSecs(s: RunState, now: number | null): number | null {
  if (s.startedTs === null) return null;
  const end = now ?? s.lastTs;
  if (s.partStartTs !== null) return end === null ? s.doneSecs : s.doneSecs + Math.max(0, end - s.partStartTs);
  if (s.parts === 0 && !s.finished) return end === null ? null : Math.max(0, end - s.startedTs); // log without run_started
  return s.doneSecs;
}

export function reduceAll(events: FactoryEvent[], from: RunState = emptyRun): RunState {
  return events.reduce(reduce, from);
}
