import { useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { KV } from "../components/Content";
import { Icon } from "../components/Icon";
import { StatusBadge } from "../components/Status";
import { api, ApiError, type RunRequest } from "../lib/api";
import { usd } from "../lib/format";
import { useApi, useTitle } from "../lib/useApi";

function avg(values: (number | null | undefined)[]): number | null {
  const v = values.filter((x): x is number => typeof x === "number");
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
}

export function NewRunPage() {
  useTitle("New run");
  const navigate = useNavigate();
  const pack = useApi(() => api.defaultPack(), []);
  const doctor = useApi(() => api.doctor(), []);
  const overview = useApi(() => api.overview(), []);
  // The task list is only needed when no finished run in runs/ gives the averages (a fresh clone with dataset/).
  const listSource = !overview.data?.runs.estimate ? overview.data?.dataset?.source : undefined;
  const index = useApi(() => (listSource ? api.tasks(listSource) : Promise.resolve(undefined)), [listSource]);
  const [form, setForm] = useState<RunRequest>({ n: 1, seed: 1, cells: [], k: 3, solver: true, workers: 3, allow_concurrent: false, max_usd: null });
  // The spending limit as typed: empty = no limit.
  const [maxUsd, setMaxUsd] = useState("");
  // What the number fields show while typing; clamped into the form on blur, so clearing a field to retype works.
  const [draft, setDraft] = useState<Partial<Record<"n" | "seed" | "workers", string>>>({});
  const numberField = (key: "n" | "seed" | "workers", lo: number, hi: number, fallback: number) => ({
    value: draft[key] ?? String(form[key]),
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setDraft((d) => ({ ...d, [key]: e.target.value })),
    onBlur: () => {
      const raw = draft[key];
      if (raw !== undefined) set(key, clamp(raw.trim() === "" ? Number.NaN : Number(raw), lo, hi, fallback));
      setDraft((d) => ({ ...d, [key]: undefined }));
    },
  });
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const wallPerTask = useMemo(() => avg((index.data?.tasks ?? []).map((r) => r.wall_seconds)), [index.data]);
  const solverPerTask = useMemo(() => avg((index.data?.tasks ?? []).map((r) => r.cost?.solver_usd)), [index.data]);
  // What one task that turns hard cost in solver attempts (its Opus solve and second Haiku round), from the dataset.
  const hardRange = useMemo(() => {
    const v = (index.data?.tasks ?? []).filter((r) => r.haiku?.hard || r.before_repair?.hard).map((r) => r.cost?.solver_usd).filter((x): x is number => typeof x === "number");
    return v.length ? `${usd(Math.min(...v))}–${usd(Math.max(...v))}` : null;
  }, [index.data]);
  const ds = overview.data?.dataset;
  // Cost per candidate (rejected ones included): the averages over finished runs in runs/, else the dataset's runs.
  const est = overview.data?.runs.estimate ?? null;
  const dsCandidates = ds?.funnel.steps.find((x) => x.key === "candidates")?.count ?? null;
  const dsGen = ds?.gen_usd_all_in ?? ds?.gen_usd_total_runs ?? null;
  const genPerCand = est?.gen_usd_per_candidate ?? (dsGen != null && dsCandidates ? dsGen / dsCandidates : null);
  // Solver cost per valid task: Haiku's k attempts, plus (on tasks that turn hard) an Opus solve and a second Haiku round.
  const solverPerValid = est?.solver_usd_per_valid_task ?? solverPerTask;
  const basedOn = est ? `average of ${est.runs.length} earlier run${est.runs.length === 1 ? "" : "s"}` : "the dataset's tasks";

  const keys = doctor.data?.keys ?? overview.data?.keys ?? {};
  const apiKey = keys.ANTHROPIC_API_KEY;
  const backend = doctor.data?.report?.backend ?? overview.data?.backend ?? null;
  const models = doctor.data?.report?.models ?? overview.data?.models ?? {};
  const settingsLoading = backend === null && (doctor.loading || overview.loading);
  const active = overview.data?.runs.active ?? [];
  // Generation and the Haiku benchmark both run on the API key, so no key means no run.
  const keyMissing = apiKey === "not set" || backend === "none";
  // The environment check tries the key live; a rejected key is worth a warning before spending time on a run.
  const keyCheck = doctor.data?.report?.checks?.find((c) => c.name === "keys");
  const cells = pack.data?.cells ?? [];

  const set = <K extends keyof RunRequest>(k: K, v: RunRequest[K]) => setForm((f) => ({ ...f, [k]: v }));
  const toggleCell = (name: string) =>
    set("cells", form.cells.includes(name) ? form.cells.filter((c) => c !== name) : [...form.cells, name]);

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    // Apply any number still being typed.
    const fix = (key: "n" | "seed" | "workers", lo: number, hi: number, fb: number) => {
      const raw = draft[key];
      return raw === undefined ? form[key] : clamp(raw.trim() === "" ? Number.NaN : Number(raw), lo, hi, fb);
    };
    if (capError) return; // shown under the field
    setForm((f) => ({
      ...f, n: fix("n", 1, 20, 1), seed: fix("seed", 0, 1000000, 1), workers: fix("workers", 1, 8, 3), max_usd: typedCap,
    }));
    setDraft({});
    setError(undefined);
    dialog.current?.showModal();
  };

  const start = async () => {
    setBusy(true);
    setError(undefined);
    try {
      const job = await api.startRun({ ...form, allow_concurrent: active.length > 0 && form.allow_concurrent });
      dialog.current?.close();
      navigate(`/runs/${job.run_id ?? job.id}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not reach the local server.");
    } finally {
      setBusy(false);
    }
  };

  const estGen = genPerCand != null ? genPerCand * form.n : null;
  const estSolver = form.solver && solverPerValid != null ? solverPerValid * form.n : null;
  const noEstimate = "no estimate yet: no finished run to average";
  // Time: one candidate alone takes the earlier runs' wall time per candidate times the workers they used; n
  // candidates on w workers take about n / w of that, and never less than one candidate.
  const oneCand = est?.wall_secs_per_candidate != null ? est.wall_secs_per_candidate * Math.max(1, est.workers) : null;
  const share = Math.max(1, form.n / Math.max(1, form.workers));
  // The spending limit: empty = none; anything else must be a whole number of dollars from 1 to 10,000.
  const capRaw = maxUsd.trim();
  const capNum = Number(capRaw);
  const capError = capRaw !== "" && (Number.isNaN(capNum) || capNum < 1 || capNum > 10000)
    ? "Enter a number from 1 to 10,000, or leave it empty for no limit." : null;
  const typedCap = capRaw === "" || capError ? null : Math.round(capNum);
  const estTotal = estGen != null ? estGen + (estSolver ?? 0) : null;
  const capWarn = typedCap != null && estTotal != null && typedCap < estTotal
    ? `Below the estimate (about ${usd(estTotal, 0)}): the run stops starting new work once ${usd(typedCap, 0)} is billed, so it may end with fewer candidates built.`
    : null;
  const spend: [string, ReactNode][] = [
    ["API key", <StatusBadge status={apiKey ?? "missing"}>{apiKey ?? (settingsLoading ? "checking…" : "unknown")}</StatusBadge>],
    ["Generation model", <span className="mono">{models.generation ?? "–"}</span>],
    ["Generation cost", estGen == null ? noEstimate : `about ${usd(estGen, 0)} (${usd(genPerCand)} per candidate, rejects included; ${basedOn})`],
    ["Solver", form.solver ? <span className="mono">terminus-2 + {models.solver ?? "Haiku"} · {form.k} attempts per valid task</span> : "off"],
    ["Solver cost", !form.solver ? "none" : estSolver == null ? noEstimate
      : `about ${usd(estSolver)} if every candidate is valid: ${usd(solverPerValid)} per valid task on average (${basedOn})${hardRange ? `; a task that turns hard costs ${hardRange} in the dataset, for its Opus solve and second Haiku round` : ""}`],
    ["Expected time", oneCand != null
      ? form.solver
        ? `roughly ${roughDuration(oneCand * share)}, solver included (one candidate alone about ${roughDuration(oneCand)}; ${basedOn}); longer when tasks turn hard`
        : `under ${roughDuration(oneCand * share)} (one candidate alone about ${roughDuration(oneCand)} with the solver; ${basedOn})`
      : wallPerTask != null
        ? `roughly ${roughDuration(wallPerTask * share)} of building${form.solver ? ", plus solver time" : ""}`
        : noEstimate],
    ["Spending limit", typedCap != null ? `stops new calls and checks at ${usd(typedCap, 0)} billed` : "none"],
  ];

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumbs"><Link to="/runs">Runs</Link> / New</div>
          <h1>Generate tasks</h1>
          <p className="lede">Starts <code>factory run</code> in the background. You can close this page; the run keeps going and you can come back to it.</p>
        </div>
      </div>
      <form className="grid cols-main-side" onSubmit={onSubmit} noValidate>
        <section className="card" aria-labelledby="h-settings">
          <div className="card-head"><h2 id="h-settings">Settings</h2></div>
          <div className="card-body stack">
            <div className="grid cols-3">
              <div className="field">
                <label htmlFor="n">Candidates</label>
                <input id="n" type="number" min={1} max={20} {...numberField("n", 1, 20, 1)} aria-describedby="n-hint" />
                <span id="n-hint" className="hint">Ideas to plan and build (1 to 20).</span>
              </div>
              <div className="field">
                <label htmlFor="seed">Seed</label>
                <input id="seed" type="number" min={0} max={1000000} {...numberField("seed", 0, 1000000, 1)} aria-describedby="seed-hint" />
                <span id="seed-hint" className="hint">Same seed, same cell order.</span>
              </div>
              <div className="field">
                <label htmlFor="workers">Workers</label>
                <input id="workers" type="number" min={1} max={8} {...numberField("workers", 1, 8, 3)} aria-describedby="w-hint" />
                <span id="w-hint" className="hint">Candidates built in parallel.</span>
              </div>
            </div>
            <div className="field" style={{ maxWidth: 260 }}>
              <label htmlFor="maxusd">Spending limit ($)</label>
              <input id="maxusd" type="number" min={1} max={10000} step={1} placeholder="no limit" value={maxUsd}
                onChange={(e) => setMaxUsd(e.target.value)} aria-describedby="maxusd-hint maxusd-msg" aria-invalid={!!capError} />
              <span id="maxusd-hint" className="hint">Optional. The run makes no new model call or solver check once its billed cost reaches this (<code>--max-usd</code>).</span>
              <span id="maxusd-msg" role={capError ? "alert" : undefined} className={capError ? "hint field-error" : capWarn ? "hint field-warn" : "hint"}>{capError ?? capWarn ?? ""}</span>
            </div>
            <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
              <legend style={{ fontWeight: 600, marginBottom: 6 }}>Cells to cover</legend>
              <p className="hint small muted" style={{ marginTop: 0 }}>A cell is an area of the repo a feature must cut across. Leave all unticked to cycle through every cell in seeded order.</p>
              {pack.error ? (
                <p className="callout warn">The repo pack could not be read, so every cell will be used.</p>
              ) : !pack.data ? (
                <p className="muted small">Loading the cells…</p>
              ) : (
                <div className="grid cols-2" style={{ gap: 8 }}>
                  {cells.map((c) => (
                    <label key={c.name} className="check">
                      <input type="checkbox" checked={form.cells.includes(c.name)} onChange={() => toggleCell(c.name)} />
                      <span>
                        <span className="mono">{c.name}</span>
                        <span className="small muted" style={{ display: "block" }}>{c.files.join(", ")}</span>
                      </span>
                    </label>
                  ))}
                </div>
              )}
            </fieldset>
            <fieldset style={{ border: 0, padding: 0, margin: 0 }} className="stack">
              <legend style={{ fontWeight: 600, marginBottom: 6 }}>Difficulty benchmark</legend>
              <label className="check">
                <input type="checkbox" checked={form.solver} onChange={(e) => set("solver", e.target.checked)} />
                <span>Run Haiku on every valid task (the standard Harbor solver setup: terminus-2). <strong>Uses your API key.</strong></span>
              </label>
              <div className="field" style={{ maxWidth: 220 }}>
                <label htmlFor="k">Attempts per task (k)</label>
                <select id="k" value={form.k} disabled={!form.solver} onChange={(e) => set("k", Number(e.target.value))}>
                  {[1, 2, 3, 4, 5].map((k) => <option key={k} value={k}>{k}{k === 3 ? " (the difficulty rule)" : ""}</option>)}
                </select>
              </div>
            </fieldset>
          </div>
        </section>
        <aside className="card" aria-labelledby="h-spend">
          <div className="card-head"><h2 id="h-spend">Before you start</h2></div>
          <div className="card-body stack">
            <KV rows={spend} />
            <p className="small muted">
              Every model call is billed to your API key: generation and the solver attempts.{" "}
              {est ? `Estimates are averages over earlier runs (${est.runs.join(", ")}). ` : ds ? "Estimates are the dataset's averages. " : ""}
              A task Haiku finds hard also gets the fairness checks and an Opus solve, which can double its cost, so a run
              with many hard tasks costs more than this.
            </p>
            {active.length > 0 && (
              <div className="callout warn">
                <p>Run <Link to={`/runs/${active[0]}`} className="mono">{active[0]}</Link> is still going. Two runs at once share Docker and the model limits.</p>
                <label className="check">
                  <input type="checkbox" checked={form.allow_concurrent} onChange={(e) => set("allow_concurrent", e.target.checked)} />
                  <span>Start another run anyway</span>
                </label>
              </div>
            )}
            {keyMissing && (
              <div className="callout fail" role="alert">
                <p><code>ANTHROPIC_API_KEY</code> is not set in <code>.env</code>. Generation needs it. Add it, then open <Link to="/environment">Environment</Link> and check again.</p>
              </div>
            )}
            {!keyMissing && keyCheck?.status === "fail" && (
              <div className="callout warn">
                <p><strong>The environment check could not use the API key.</strong> {keyCheck.detail ?? ""}</p>
              </div>
            )}
            <button type="submit" className="btn btn-primary" disabled={keyMissing || !!capError || (active.length > 0 && !form.allow_concurrent)}>
              <Icon name="play" />Review and start
            </button>
          </div>
        </aside>
      </form>
      {/* No closing while the start request is in flight: the run would start anyway. */}
      <dialog ref={dialog} aria-labelledby="dlg-title" onCancel={(e) => busy && e.preventDefault()}>
        <div className="dlg-head"><h2 id="dlg-title">Start this run?</h2></div>
        <div className="dlg-body stack" style={{ gap: 10 }}>
          <p>
            <code>factory run --run-id ui-&lt;date&gt;-&lt;time&gt; --n {form.n} --seed {form.seed} --workers {form.workers}
              {form.cells.length ? ` --cells ${form.cells.join(",")}` : ""}{form.solver ? ` --k ${form.k}` : " --no-solver"}
              {form.max_usd != null ? ` --max-usd ${form.max_usd}` : ""}</code>
          </p>
          <ul style={{ margin: 0, paddingLeft: 20 }}>
            <li>Builds {form.n} candidate{form.n === 1 ? "" : "s"} {form.cells.length ? <>in <span className="mono">{form.cells.join(", ")}</span></> : "across all cells"}.</li>
            <li>Generation uses <span className="mono">{models.generation ?? "the generation model"}</span> on your API key{estGen != null ? `, about ${usd(estGen, 0)}` : ""}.</li>
            <li>{form.solver ? `Runs Haiku ${form.k} time${form.k === 1 ? "" : "s"} on each valid task, plus an Opus solve and a second Haiku round on tasks that turn hard${estSolver != null ? `: about ${usd(estSolver)} on average${hardRange ? `, ${hardRange} for each task that turns hard` : ""}` : ""}.` : "No solver runs, so no spend on attempts."}</li>
            <li>{form.max_usd != null ? `Stops new calls and checks once ${usd(form.max_usd, 0)} is billed.` : "No spending limit."}</li>
          </ul>
          {error && <p className="callout fail" role="alert">{error}</p>}
        </div>
        <div className="dlg-foot">
          <button type="button" className="btn" onClick={() => dialog.current?.close()} disabled={busy}>Cancel</button>
          <button type="button" className="btn btn-primary" onClick={start} disabled={busy}>
            {busy ? "Starting…" : "Start run"}
          </button>
        </div>
      </dialog>
    </>
  );
}

/** Estimates don't deserve seconds: "about 25 min", "about 1 h 10 min". */
function roughDuration(secs: number): string {
  const m = Math.max(1, Math.round(secs / 300) * 5);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
}

function clamp(v: number, lo: number, hi: number, fallback: number): number {
  if (Number.isNaN(v)) return fallback;
  return Math.min(hi, Math.max(lo, Math.round(v)));
}
