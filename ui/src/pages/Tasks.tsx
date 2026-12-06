import { useEffect, useMemo, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Async, Empty, NoDataset } from "../components/States";
import { StatusBadge } from "../components/Status";
import { api, genCost, totalCost, type Index, type IndexRow } from "../lib/api";
import { fraction, humanize, mutationPieces, num, pct, plain, runNo, taskLabel, usd, versionWord } from "../lib/format";
import { TERMS } from "../lib/glossary";
import { useApi, useTitle } from "../lib/useApi";

type SortKey = "task" | "f2p" | "haiku" | "opus" | "mutation" | "cert" | "cost";

function sortValue(r: IndexRow, k: SortKey): string | number {
  switch (k) {
    case "task": return r.instance_id;
    case "f2p": return r.f2p ?? -1;
    case "haiku": {
      // the figure shown (attempts solved), then the mean reward under it
      const f = fraction(r.haiku?.resolved_at_k);
      return f ? f[0] * 10 + (r.haiku?.mean_reward ?? 0) : 99;
    }
    case "opus": return r.opus?.solved ? fraction(r.opus.solved)?.[0] ?? 0 : -1;
    case "mutation": {
      // the figure shown first (behavioural pieces caught), then the seeded-bug rate under it
      const p = mutationPieces(r.mutation);
      return p ? (p.of ? p.caught / p.of : 1) * 10 + (r.mutation?.kill_rate ?? 0) : -1;
    }
    case "cert": return r.certified_hard ? 2 : r.certified_valid ? 1 : 0;
    case "cost": return totalCost(r) ?? -1;
  }
}

function mutationCell(r: IndexRow) {
  const m = r.mutation;
  if (!m) return "–";
  const p = mutationPieces(m);
  return (
    <span title="Behavioural pieces of the reference solution a test catches when undone (cosmetic pieces, docstrings or type hints, are not expected to be caught), and the share of seeded one-line bugs caught">
      {p ? `${p.caught} of ${p.of}` : m.hunks_killed ?? "–"}
      {p?.cosmetic ? <span className="muted small"> +{p.cosmetic} cosm.</span> : null}
      {m.status === "warn" && <> <StatusBadge status="warn" title="A piece of the reference solution no test catches, left after a repair: a warning, not a rejection">Warn</StatusBadge></>}
      <span className="sub nowrap">bugs caught {pct(m.kill_rate)}</span>
    </span>
  );
}

/** Why a task Haiku finds hard is not certified hard: the failed or missing checks, in words. */
function notCertifiedWhy(r: IndexRow): string {
  const checks = r.checks ?? {};
  const failed = Object.entries(checks).filter(([, v]) => v === "fail").map(([k]) => humanize(k));
  const missing = Object.entries(checks).filter(([k, v]) => v === "missing" && k !== "difficulty").map(([k]) => humanize(k));
  if (failed.length) return `${failed.join(", ")} failed`;
  if (missing.length) return `${missing.join(", ")} not run`;
  return "see the task";
}

export function TasksPage() {
  useTitle("Tasks");
  const [params, setParams] = useSearchParams();
  const sources = useApi(() => api.sources(), []);
  // Every run under runs/, also those without an export yet (the sources list has only exports).
  const allRuns = useApi(() => api.runs(), []);
  const runIds = (allRuns.data ?? []).map((r) => r.run_id);
  // Assume a dataset until the source list says otherwise, so the picker doesn't flash "none yet".
  const hasDataset = !sources.data || sources.data.some((s) => s.id === "dataset");
  const runSources = (sources.data ?? []).filter((s) => s.id !== "dataset");
  // No source asked for and no dataset: show the newest run that has tasks (sources list runs newest first).
  const explicit = params.get("source");
  // Two tabs: the shipped dataset, and the runs under runs/ (one run at a time). "tab=runs" without a source opens the
  // newest run with tasks, or says there is no run yet.
  const wantRuns = params.get("tab") === "runs" && explicit === null;
  const firstRun = runSources.find((s) => s.tasks > 0)?.id ?? runSources[0]?.id ?? runIds[0];
  const loaded = (sources.data !== undefined || sources.error !== undefined) && (!wantRuns || allRuns.data !== undefined || allRuns.error !== undefined);
  const ready = explicit !== null || loaded;
  const source = explicit ?? (wantRuns ? firstRun : undefined) ?? (hasDataset ? undefined : runSources.find((s) => s.tasks > 0)?.id) ?? "dataset";
  const noRunYet = wantRuns && loaded && !firstRun;
  const tab: "dataset" | "runs" = wantRuns || source !== "dataset" ? "runs" : "dataset";
  const datasetCount = sources.data?.find((s) => s.id === "dataset")?.tasks;
  // Runs to pick from: every export (newest first), then runs that have none yet.
  const runChoices = [
    ...runSources.map((s) => ({ id: s.id, label: `${s.label} (${s.tasks})` })),
    ...runIds.filter((id) => !runSources.some((s) => s.id === id)).map((id) => ({ id, label: `${id} (no export yet)` })),
  ];
  const canLoad = wantRuns ? loaded && !!firstRun : ready;
  const index = useApi(() => (canLoad ? api.tasks(source) : new Promise<Index>(() => {})), [source, canLoad]);
  // Search and sort live in the URL too, so they are still there after opening a task and coming back.
  const q = params.get("q") ?? "";
  const cell = params.get("cell") ?? "";
  const run = params.get("run") ?? "";
  const hardOnly = params.get("hard") === "1";
  const haikuHard = params.get("haiku") === "1";
  const sortParam = /^(-?)(task|f2p|haiku|opus|mutation|cert|cost)$/.exec(params.get("sort") ?? "");
  const sort: { key: SortKey; dir: 1 | -1 } = sortParam ? { key: sortParam[2] as SortKey, dir: sortParam[1] ? -1 : 1 } : { key: "task", dir: 1 };

  // Each change builds on the latest filters, also when two land before the page renders again (the router's
  // params, and its functional update, are only as new as the last render): two quick changes never undo each other.
  const latest = useRef(params);
  useEffect(() => {
    latest.current = params;
  }, [params]);
  const update = (change: (p: URLSearchParams) => void) => {
    const next = new URLSearchParams(latest.current);
    change(next);
    latest.current = next;
    setParams(next, { replace: true });
  };
  const setParam = (k: string, v: string | null) => update((p) => (v ? p.set(k, v) : p.delete(k)));
  const clearFilters = () => update((p) => ["q", "cell", "run", "hard", "haiku"].forEach((k) => p.delete(k)));
  const openTab = (t: "dataset" | "runs") => {
    if (t === tab) return;
    update((p) => {
      p.delete("cell");
      p.delete("run");
      p.delete("tab");
      if (t === "dataset") {
        if (hasDataset) p.delete("source");
        else p.set("source", "dataset");
        return;
      }
      if (firstRun) p.set("source", firstRun);
      else {
        p.delete("source");
        p.set("tab", "runs");
      }
    });
  };
  const setSort = (key: SortKey) => {
    const dir = sort.key === key ? -sort.dir : 1;
    setParam("sort", key === "task" && dir === 1 ? null : `${dir === -1 ? "-" : ""}${key}`);
  };

  const rows = useMemo(() => {
    const all = index.data?.tasks ?? [];
    const needle = q.trim().toLowerCase();
    const filtered = all.filter(
      (r) =>
        (!needle || `${r.instance_id} ${r.title ?? ""} ${r.summary ?? ""}`.toLowerCase().includes(needle)) &&
        (!cell || r.cell === cell) &&
        (!run || r.run === run) &&
        (!hardOnly || r.certified_hard === true) &&
        (!haikuHard || r.haiku?.hard === true),
    );
    return [...filtered].sort((a, b) => {
      const x = sortValue(a, sort.key);
      const y = sortValue(b, sort.key);
      return (x < y ? -1 : x > y ? 1 : 0) * sort.dir;
    });
  }, [index.data, q, cell, run, hardOnly, haikuHard, sort]);

  const cells = useMemo(() => [...new Set((index.data?.tasks ?? []).map((r) => r.cell).filter((c): c is string => !!c))].sort(), [index.data]);
  const runs = useMemo(() => [...new Set((index.data?.tasks ?? []).map((r) => r.run).filter((c): c is string => !!c))].sort(), [index.data]);

  const th = (key: SortKey, label: string, numeric = false) => (
    <th scope="col" className={numeric ? "num" : undefined} aria-sort={sort.key === key ? (sort.dir === 1 ? "ascending" : "descending") : "none"}>
      <button type="button" className="sort" onClick={() => setSort(key)}>
        {label}
        <span aria-hidden="true">{sort.key === key ? (sort.dir === 1 ? "▲" : "▼") : ""}</span>
      </button>
    </th>
  );

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Tasks</h1>
          <p className="lede">Every Harbor task package with its certification, Haiku results and cost. Open one to see the spec, the reference diff, the hidden tests and all evidence.</p>
        </div>
      </div>
      <div className="tabs-row">
        <div className="tabs" role="tablist" aria-label="Which tasks">
          <button type="button" role="tab" aria-selected={tab === "dataset"} onClick={() => openTab("dataset")}>
            Dataset <span className="tab-count">{hasDataset ? datasetCount ?? "" : "none yet"}</span>
          </button>
          <button type="button" role="tab" aria-selected={tab === "runs"} onClick={() => openTab("runs")}>
            Runs <span className="tab-count">{allRuns.data ? runIds.length : ""}</span>
          </button>
        </div>
        {tab === "runs" && runChoices.length > 0 && (
          <div className="tabs-run">
            <label htmlFor="source">Run</label>
            <select id="source" value={source} onChange={(e) => update((p) => { p.set("source", e.target.value); p.delete("cell"); p.delete("tab"); })}>
              {runChoices.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
              {!runChoices.some((r) => r.id === source) && <option value={source}>{source}</option>}
            </select>
          </div>
        )}
      </div>
      {noRunYet ? (
        <Empty title="No runs yet" action={<Link className="btn btn-primary" to="/runs/new">Generate tasks</Link>}>
          <p>Tasks from your own runs show here, one run at a time. Runs live in <code>runs/</code>, which is not part of the repo, so a fresh clone starts with none. The shipped tasks are in the Dataset tab.</p>
        </Empty>
      ) : (
      <Async
        state={index}
        empty={
          source === "dataset" ? (
            <NoDataset />
          ) : allRuns.data && !runIds.includes(source) ? (
            <Empty title={`No source "${source}"`} action={<Link className="btn" to="/tasks">All tasks</Link>}>
              <p>There is no run with this id under <code>runs/</code>.</p>
            </Empty>
          ) : (
            <Empty title={`Run ${source} has no export yet`} action={<Link className="btn btn-primary" to={`/runs/${encodeURIComponent(source)}`}>Open the run</Link>}>
              <p>The run writes <code>runs/{source}/export/</code> when it finishes.</p>
            </Empty>
          )
        }
      >
        {(idx) => (
          <div className="card">
            <div className="toolbar" role="search">
              <div className="field" style={{ flex: "1 1 220px" }}>
                <label htmlFor="q">Search</label>
                <input id="q" type="search" value={q} onChange={(e) => setParam("q", e.target.value || null)} placeholder="Title, id or summary" />
              </div>
              <div className="field">
                <label htmlFor="cell">Cell</label>
                <select id="cell" value={cell} onChange={(e) => setParam("cell", e.target.value || null)}>
                  <option value="">All cells</option>
                  {cells.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              {runs.length > 1 && (
                <div className="field">
                  <label htmlFor="run">Run</label>
                  <select id="run" value={run} onChange={(e) => setParam("run", e.target.value || null)}>
                    <option value="">All runs</option>
                    {runs.map((c) => {
                      const n = runNo(c, idx.source_runs ?? runs);
                      return <option key={c} value={c}>{n ? `Run ${n} (${c})` : c}</option>;
                    })}
                  </select>
                </div>
              )}
              <label className="check" style={{ alignSelf: "center" }}>
                <input type="checkbox" checked={hardOnly} onChange={(e) => setParam("hard", e.target.checked ? "1" : null)} />
                Certified hard only
              </label>
              <label className="check" style={{ alignSelf: "center" }}>
                <input type="checkbox" checked={haikuHard} onChange={(e) => setParam("haiku", e.target.checked ? "1" : null)} />
                Haiku fails ≥2 of 3
              </label>
            </div>
            <details className="legend-line small">
              <summary style={{ cursor: "pointer" }}>What the columns mean</summary>
              <ul style={{ margin: "6px 0 0", paddingLeft: 18 }} className="muted">
                <li>{TERMS.f2p}</li>
                <li>{TERMS.haiku}</li>
                <li>Opus: tasks Haiku found hard get one spec-only solve by Opus (claude-code); solved means the task is solvable from the spec.</li>
                <li>{TERMS.mutation}</li>
                <li>Certified: Valid or Hard, as defined in <Link to="/how-it-works?step=certify">How it works</Link>. "hard, not certified" = Haiku fails it, but a fairness check or the Opus solve is missing or failed.</li>
                <li>Cost: the billed API cost of the task, generation (the model calls that built it, repairs included) plus solver (the Haiku and Opus attempts).</li>
              </ul>
            </details>
            <p className="small muted" style={{ padding: "8px 16px 0" }} aria-live="polite">
              Showing {rows.length} of {idx.tasks.length} tasks
              {(idx.rejected_candidates ?? []).length > 0 && (
                <> · {idx.rejected_candidates!.length} candidate{idx.rejected_candidates!.length === 1 ? "" : "s"} rejected by a gate: see <Link to="/grader">Grader and limits</Link></>
              )}
            </p>
            {rows.length === 0 ? (
              <div className="empty">
                <p>No task matches these filters.</p>
                <button type="button" className="btn" onClick={clearFilters}>Clear filters</button>
              </div>
            ) : (
              <div className="table-wrap">
                <table className="data">
                  <caption className="visually-hidden">Task packages</caption>
                  <thead>
                    <tr>
                      {th("task", "Task")}
                      {th("f2p", "Feature tests", true)}
                      {th("haiku", "Haiku", true)}
                      {th("opus", "Opus")}
                      {th("mutation", "Mutation", true)}
                      {th("cert", "Certified")}
                      {th("cost", "Cost", true)}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => {
                      const solved = fraction(r.haiku?.resolved_at_k);
                      const before = r.before_repair;
                      return (
                        <tr key={r.instance_id}>
                          <td className="title-cell">
                            <Link to={`/tasks/${source}/${r.instance_id}`}>{plain(r.title) || r.instance_id}</Link>
                            <span className="sub">{taskLabel(r.instance_id, idx.source_runs)} · {versionWord(r.version)} version</span>
                            {r.cell && <span className="tag" style={{ marginTop: 4 }}>{r.cell}</span>}
                          </td>
                          <td className="num">{num(r.f2p)}</td>
                          <td className="num">
                            {r.haiku?.resolved_at_k ? (
                              <span>
                                {solved ? `${solved[0]}/${solved[1]} solved` : r.haiku.resolved_at_k}
                                <span className="sub">mean reward {num(r.haiku.mean_reward, 3)}{r.haiku.flipped ? " · label changed between checks" : ""}</span>
                                {before?.hard && !r.haiku.hard && <span className="sub">hard before repair ({before.haiku})</span>}
                              </span>
                            ) : "–"}
                          </td>
                          <td>
                            {r.opus?.solved ? <StatusBadge status={(fraction(r.opus.solved)?.[0] ?? 0) > 0 ? "pass" : "fail"}>{r.opus.solved}</StatusBadge> : <span className="muted">–</span>}
                            {before?.opus && before.opus !== r.opus?.solved && <span className="sub nowrap">{before.opus} before repair</span>}
                          </td>
                          <td className="num wrap">{mutationCell(r)}</td>
                          <td>
                            {r.certified_hard ? (
                              <StatusBadge status="pass">Hard</StatusBadge>
                            ) : r.certified_valid ? (
                              <>
                                <StatusBadge status="pass">Valid</StatusBadge>
                                {r.haiku?.hard && <span className="sub">hard, not certified: {notCertifiedWhy(r)}</span>}
                              </>
                            ) : r.certified_valid === false ? (
                              <StatusBadge status="fail">Not valid</StatusBadge>
                            ) : (
                              <StatusBadge status="missing" />
                            )}
                          </td>
                          <td className="num">
                            {usd(totalCost(r))}
                            {r.cost?.solver_usd != null && <span className="sub nowrap">gen {usd(genCost(r))} · solver {usd(r.cost.solver_usd)}</span>}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Async>
      )}
    </>
  );
}
