// Typed client for the local server (src/task_factory/server/app.py), written by hand from docs/ARCHITECTURE.md.
// Every field the pipeline may leave out is typed as optional or nullable: the UI must cope with null.

export type CheckStatus = "pass" | "warn" | "fail" | "missing" | "skipped" | "not_hard";

export interface IndexRow {
  instance_id: string;
  title: string | null;
  summary: string | null;
  cell: string | null;
  run: string | null;
  version: string | null;
  certified_valid: boolean | null;
  certified_hard: boolean | null;
  f2p: number | null;
  p2p: number | null;
  gold: { files: number | null; hunks: number | null; added: number | null; removed: number | null; file_names: string[] | null } | null;
  haiku: { k: number | null; resolved_at_k: string | null; mean_reward: number | null; hard: boolean | null; date?: string | null; flipped?: boolean | null; history?: string[] | null } | null;
  opus: { solved: string | null } | null;
  mutation: { hunks_killed: string | null; kill_rate: number | null; status?: string | null; cosmetic?: number | null; survived?: number | null } | null;
  novelty: string | null;
  spec_words: number | null;
  /** generation_usd: billed API cost. generation_usd_api_equiv also prices calls answered from the cache (never billed);
   *  older exports have only that one. */
  cost: { generation_usd?: number | null; generation_usd_api_equiv: number | null; solver_usd: number | null; solver_usd_by_model?: Record<string, number> | null } | null;
  wall_seconds: number | null;
  /** Check name → pass | warn | fail | missing, as certification read them. */
  checks?: Record<string, CheckStatus> | null;
  /** Added by the server for a repaired version: the first Haiku check and Opus solve on the version before it. */
  before_repair?: { haiku?: string | null; hard?: boolean | null; opus?: string | null } | null;
}

/** A task's billed cost: generation plus solver. */
export function totalCost(r: IndexRow): number | null {
  const g = genCost(r);
  const sv = r.cost?.solver_usd ?? null;
  return g === null && sv === null ? null : (g ?? 0) + (sv ?? 0);
}

/** A task's billed generation cost (older exports only have the price including cache replays). */
export function genCost(r: IndexRow): number | null {
  return r.cost?.generation_usd ?? r.cost?.generation_usd_api_equiv ?? null;
}

export interface Index {
  generated_at: string | null;
  repo: string | null;
  base_commit: string | null;
  source_runs: string[] | null;
  counts: { tasks: number; certified_valid: number | null; certified_hard: number | null; hard_label_flipped?: number | null } | null;
  tasks: IndexRow[];
  rejected_candidates?: { run: string; slug: string; gate: string; reason: string | null; title?: string | null; status?: string | null; generation_usd_api_equiv?: number | null; evidence?: string | null }[] | null;
  not_shipped?: { id: string; task?: string; run?: string; version?: string; certified_valid?: boolean | null; certified_hard?: boolean | null; reason?: string | null }[] | null;
  benchmarks?: { date?: string | null; k?: number | null; tasks?: number | null; rollouts_added?: number | null; cost_added_usd?: number | null }[] | null;
}

export interface Check {
  status: CheckStatus;
  [key: string]: unknown;
}

export interface MatrixCell { f2p_pass: number | null; f2p_total: number | null; p2p_pass: number | null; p2p_total: number | null }

export interface Trial {
  trial?: string | null;
  reward: number | null;
  f2p: string | number | null;
  tag: string | null;
  cost_usd: number | null;
  secs: number | null;
  episodes?: number | null;
  failed_f2p?: string[] | null;
}

export interface SolverCheck {
  model: string | null;
  agent: string | null;
  k: number | null;
  resolved_at_k: string | null;
  mean_reward: number | null;
  version?: string | null;
  date?: string | null;
  job?: string | null;
  harbor?: string | null;
  max_turns?: number | null;
  carried_from?: string | null;
  used_for_label?: boolean | null;
  note?: string | null;
  trials: Trial[] | null;
}

export interface HarborRun {
  job: string | null;
  trial: string | null;
  agent: string | null;
  model: string | null;
  reward: number | null;
  f2p: string | null;
  p2p: string | null;
  canary: string | null;
  exception: string | null;
  cost_usd: number | null;
  episodes: number | null;
  failed_f2p: string[];
  has_diff: boolean;
}

export interface Evidence {
  instance_id: string;
  idea?: Record<string, unknown> | null;
  checks?: Record<string, Check> | null;
  validation_matrix?: {
    base?: MatrixCell | null;
    gold?: MatrixCell | null;
    oracle?: number[] | null;
    nop?: number[] | null;
    lint_rc?: number | null;
    harbor_check?: { date?: string | null; tag?: string | null; version?: string | null; what?: string | null; grader_current?: boolean | null } | null;
    selfcheck?: Record<string, unknown> | null;
    source?: string | null;
  } | null;
  difficulty_label?: {
    current?: { date?: string | null; resolved_at_k?: string | null; mean_reward?: number | null; hard?: boolean | null } | null;
    history?: { date?: string | null; version?: string | null; resolved_at_k?: string | null; hard?: boolean | null; carried_from?: string | null }[] | null;
    flipped?: boolean | null;
    note?: string | null;
  } | null;
  notes?: string[] | null;
  difficulty?: SolverCheck[] | null;
  cost?: Record<string, number | null> | null;
  provenance?: Record<string, unknown> | null;
  certification?: { certified_valid?: boolean | null; certified_hard?: boolean | null; failed?: string[] | null; missing?: string[] | null; rule?: string | null } | null;
  [key: string]: unknown;
}

export interface Trajectory {
  model: string;
  rollout: string;
  reward: number | null;
  grading: Record<string, unknown> | null;
  result: { trial_name?: string; agent?: string; model?: string; cost_usd?: number; agent_secs?: number; exception?: string; n_input_tokens?: number; n_output_tokens?: number } | null;
  has_diff: boolean;
}

export interface TaskDetail {
  source: string;
  base_commit?: string | null;
  row: IndexRow;
  evidence: Evidence | null;
  evidence_files: string[];
  instruction: string | null;
  gold_diff: string | null;
  test_patch: string | null;
  task_toml: string | null;
  f2p: string[] | null;
  p2p_total: number | null;
  p2p_added: string[] | null;
  trajectories: Trajectory[];
  harbor_runs: HarborRun[];
  package_present: boolean;
}

export interface FunnelStep { key: string; label: string; count: number | null }
export interface FunnelRunRow { run: string; candidates: number | null; rejected: number | null; valid: number | null; certified_valid: number | null; hard: number | null; certified_hard: number | null }
export interface Funnel {
  /** When the bars were counted, and whether a later benchmark changed labels they don't include. */
  as_of?: { exported: string | null; labels_counted: string | null; last_benchmark: string | null; stale: boolean } | null;
  steps: FunnelStep[];
  rejected: { gate: string; count: number }[];
  definitions?: Record<string, string>;
  dedupe?: { packaged: number | null; shipped: number | null; shipped_certified_hard: number | null } | null;
  per_run?: FunnelRunRow[];
}

export interface RunSummary {
  candidates: number | null;
  valid: number | null;
  yield: number | null;
  first_pass_yield: number | null;
  usd_per_valid_task: number | null;
  gen_usd: number | null;
  eval_usd: number | null;
  wall_secs: number | null;
  hard: number | null;
  /** Hard on the first Haiku check, before any fairness repair (a repair can remove the label). */
  hard_first_check?: number | null;
  certified_valid?: number | null;
  certified_hard?: number | null;
  tasks: number;
}

/** Generation cost per valid task, divided from the unrounded total (the engine's stored figure is already rounded,
 *  so 5.825 would show as $5.83 where the data gives $5.82). */
export function genPerValid(s: RunSummary | null | undefined): number | null {
  if (!s || !s.valid) return null;
  return s.gen_usd != null ? s.gen_usd / s.valid : s.usd_per_valid_task;
}

export interface RunInfo {
  run_id: string;
  status: string;
  alive: boolean;
  run: { pid?: number | null; status?: string; config?: Record<string, unknown>; pack?: string; base_commit?: string; backend?: string; started_at?: number | string | null; finished_at?: number | string | null };
  summary: RunSummary | null;
  has_events: boolean;
  has_export: boolean;
  /** Read from dataset/run_logs/ (shipped by `factory export`), not runs/: replay only, its tasks are in dataset/. */
  shipped?: boolean;
  /** Its event log is in dataset/run_logs/ (also true when runs/ has the local copy). */
  with_dataset?: boolean;
  /** The export its tasks are read from: the run id (runs/<id>/export) or "dataset". */
  export_source?: string;
  mtime: number;
}

export interface RunDetail extends RunInfo {
  funnel: Funnel | null;
  tasks: Pick<IndexRow, "instance_id" | "title" | "cell" | "certified_valid" | "certified_hard" | "haiku">[];
  log_tail: string | null;
}

export interface FactoryEvent {
  seq: number;
  ts: number;
  type: string;
  cand: string | null;
  [key: string]: unknown;
}

export interface EventsPage { events: FactoryEvent[]; last_seq: number; alive?: boolean; status?: string; running?: boolean }

export type KeyState = "set" | "not set";

export interface Overview {
  /** dataset/, or before the first export the newest run export with tasks (`source` says which). */
  dataset: {
    source: string;
    generated_at: string | null;
    repo: string | null;
    base_commit: string | null;
    source_runs: string[] | null;
    counts: Index["counts"];
    funnel: Funnel;
    usd_per_valid_task: number | null;
    gen_usd_total_runs: number | null;
    wall_secs_runs: number | null;
    haiku_attempts: number | null;
    haiku_usd_total: number | null;
    usd_per_valid_task_all_in?: number | null;
    gen_usd_all_in?: number | null;
    valid_tasks_runs?: number | null;
    latest_benchmark?: { date: string | null; k: number | null; tasks: number | null; rollouts: number | null; cost_usd: number | null } | null;
    cells: number;
  } | null;
  runs: { count: number; active: string[]; latest: RunInfo | null; ids?: string[]; shipped?: string[]; estimate?: RunEstimate | null };
  keys: Record<string, KeyState>;
  packs: string[];
  /** Cheap settings read (no subprocess): "api" (generation on ANTHROPIC_API_KEY) or "none" (no key), and the models. */
  backend?: string | null;
  models?: Record<string, string> | null;
}

/** Averages over the finished runs in runs/ (wiring runs with a cheaper generation model left out). */
export interface RunEstimate {
  runs: string[];
  gen_usd_per_candidate: number;
  wall_secs_per_candidate: number | null;
  /** Average number of candidates those runs built at once. */
  workers: number;
  solver_usd_per_valid_task: number | null;
  solver_usd_per_attempt: number | null;
}

export interface DoctorCheck { name: string; status: "pass" | "warn" | "fail"; detail?: string | null }
export interface Doctor {
  available: boolean;
  report?: { ok: boolean; backend?: string; pack?: string; checks?: DoctorCheck[]; models?: Record<string, string>; keys?: Record<string, KeyState> } | null;
  error?: string;
  exit_code?: number;
  keys: Record<string, KeyState>;
  checked_at: number;
}

export interface Cell { name: string; description: string | null; files: string[] }
export interface Pack {
  name: string;
  repo: Record<string, unknown>;
  environment: Record<string, unknown>;
  novelty?: Record<string, unknown>;
  frozen?: Record<string, unknown>;
  plan?: Record<string, unknown>;
  prompt_vars?: Record<string, unknown>;
  cells: Cell[];
  blocks?: { name: string; description: string | null; cells: string[] | null }[];
  path?: string;
  raw?: string | null;
}

export interface Job {
  id: string;
  kind: "run" | "validate" | "setup";
  pid: number | null;
  started_at: number | null;
  run_id?: string | null;
  source?: string | null;
  instance_id?: string | null;
  pack?: string | null;
  args: string[] | null;
  running: boolean;
  exit_code: number | null;
  log_tail?: string | null;
  result?: Record<string, unknown> | null;
}

export interface Variation {
  cells?: { name: string; description?: string | null; files?: string[] | null }[] | null;
  tasks?: { instance_id: string; cell?: string | null; building_block?: string | null; title?: string | null; files_touched?: (string | { file: string; lines?: number })[] | null }[] | null;
  building_blocks?: { name: string; description?: string | null; cells?: string[] | null; tasks?: string[] | null }[] | null;
  [key: string]: unknown;
}

export interface Note { name: string; markdown: string; written_for?: string | null; dataset_state?: string | null; stale?: boolean }
export interface Limits { dataset_evidence: Record<string, unknown>; notes: Note[] }
export interface Source { id: string; label: string; tasks: number }

export interface RunRequest { n: number; seed: number; cells: string[]; k: number; solver: boolean; workers: number; allow_concurrent: boolean; max_usd: number | null }

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** GETs in flight, by path: the sidebar and a page asking for the same thing at once share one request. */
const inflight = new Map<string, Promise<unknown>>();

function request<T>(path: string, init?: RequestInit, as: "json" | "text" = "json"): Promise<T> {
  if (init) return send<T>(path, init, as);
  const key = `${as} ${path}`;
  const running = inflight.get(key);
  if (running) return running as Promise<T>;
  const p = send<T>(path, undefined, as).finally(() => inflight.delete(key));
  inflight.set(key, p);
  return p;
}

async function send<T>(path: string, init: RequestInit | undefined, as: "json" | "text"): Promise<T> {
  const res = await fetch(path, { ...init, headers: { Accept: as === "json" ? "application/json" : "text/plain", ...(init?.headers ?? {}) } });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = (await res.json()) as { error?: string; detail?: unknown };
      if (typeof body.error === "string") msg = body.error;
      else if (body.detail) msg = typeof body.detail === "string" ? body.detail : "invalid input";
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, msg);
  }
  return (as === "json" ? res.json() : res.text()) as Promise<T>;
}

function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });
}

const enc = encodeURIComponent;

export const api = {
  overview: () => request<Overview>("/api/overview"),
  sources: () => request<Source[]>("/api/sources"),
  tasks: (source: string) => request<Index>(`/api/tasks?source=${enc(source)}`),
  task: (source: string, id: string) => request<TaskDetail>(`/api/tasks/${enc(source)}/${enc(id)}`),
  p2p: (source: string, id: string) => request<string[]>(`/api/tasks/${enc(source)}/${enc(id)}/p2p`),
  evidenceFile: (source: string, id: string, name: string) =>
    request<string>(`/api/tasks/${enc(source)}/${enc(id)}/evidence/${name.split("/").map(enc).join("/")}`, undefined, "text"),
  harborDiff: (source: string, id: string, job: string, trial: string) =>
    request<string>(`/api/tasks/${enc(source)}/${enc(id)}/harbor/${enc(job)}/${enc(trial)}/diff`, undefined, "text"),
  trajectoryDiff: (source: string, id: string, model: string, rollout: string) =>
    request<string>(`/api/tasks/${enc(source)}/${enc(id)}/trajectory/${enc(model)}/${enc(rollout)}/diff`, undefined, "text"),
  variation: (source: string) => request<Variation>(`/api/variation?source=${enc(source)}`),
  limits: (source = "dataset") => request<Limits>(`/api/limits?source=${enc(source)}`),
  runs: () => request<RunInfo[]>("/api/runs"),
  run: (id: string) => request<RunDetail>(`/api/runs/${enc(id)}`),
  runEvents: (id: string, after = 0) => request<EventsPage>(`/api/runs/${enc(id)}/events?after=${after}`),
  runStreamUrl: (id: string, after: number) => `/api/runs/${enc(id)}/stream?after=${after}`,
  doctor: (refresh = false) => request<Doctor>(`/api/doctor${refresh ? "?refresh=true" : ""}`),
  packs: () => request<string[]>("/api/packs"),
  /** The first repo pack under packs/ (the factory ships one). */
  defaultPack: async (): Promise<Pack> => {
    const names = await request<string[]>("/api/packs");
    if (!names[0]) throw new ApiError(404, "no repo pack");
    return request<Pack>(`/api/packs/${enc(names[0])}`);
  },
  startRun: (body: RunRequest) => post<Job>("/api/runs", body),
  stopRun: (id: string) => post<{ stopped: boolean }>(`/api/runs/${enc(id)}/stop`, {}),
  validate: (source: string, instance_id: string) => post<Job>("/api/validate", { source, instance_id }),
  setup: (pack: string) => post<Job>("/api/setup", { pack }),
  jobs: (kind?: Job["kind"]) => request<Job[]>(`/api/jobs${kind ? `?kind=${kind}` : ""}`),
  job: (id: string) => request<Job>(`/api/jobs/${enc(id)}`),
  jobStreamUrl: (id: string, after: number) => `/api/jobs/${enc(id)}/stream?after=${after}`,
};
