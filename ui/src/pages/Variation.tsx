import { useMemo } from "react";
import { Link } from "react-router-dom";
import { Async, Empty, NoDataset } from "../components/States";
import { api, type Index, type Pack, type Variation } from "../lib/api";
import { plain, runNo, shortTask, taskLabel } from "../lib/format";
import { useApi, useTitle } from "../lib/useApi";

interface TaskFiles { id: string; title: string | null; cell: string | null; files: Map<string, number | null> }

function buildModel(v: Variation | undefined, index: Index) {
  const titles = new Map(index.tasks.map((r) => [r.instance_id, r.title]));
  const tasks: TaskFiles[] = [];
  if (v?.tasks?.length) {
    for (const t of v.tasks) {
      const files = new Map<string, number | null>();
      for (const f of t.files_touched ?? []) {
        if (typeof f === "string") files.set(f, null);
        else if (f && typeof f.file === "string") files.set(f.file, typeof f.lines === "number" ? f.lines : null);
      }
      tasks.push({ id: t.instance_id, title: t.title ?? titles.get(t.instance_id) ?? null, cell: t.cell ?? null, files });
    }
  } else {
    for (const r of index.tasks) {
      tasks.push({ id: r.instance_id, title: r.title, cell: r.cell, files: new Map((r.gold?.file_names ?? []).map((f) => [f, null])) });
    }
  }
  // Show files relative to their common folder (src/click/core.py → core.py).
  const all = tasks.flatMap((t) => [...t.files.keys()]);
  const prefix = commonDir(all);
  if (prefix) {
    for (const t of tasks) t.files = new Map([...t.files.entries()].map(([f, v]) => [f.slice(prefix.length), v]));
  }
  const fileCount = new Map<string, number>();
  for (const t of tasks) for (const f of t.files.keys()) fileCount.set(f, (fileCount.get(f) ?? 0) + 1);
  const files = [...fileCount.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([f]) => f);
  const byCell = new Map<string, TaskFiles[]>();
  for (const t of tasks) {
    const c = t.cell ?? "(none)";
    byCell.set(c, [...(byCell.get(c) ?? []), t]);
  }
  const maxLines = Math.max(0, ...tasks.flatMap((t) => [...t.files.values()].map((x) => x ?? 0)));
  return { tasks, files, fileCount, byCell, maxLines, prefix };
}

function commonDir(paths: string[]): string {
  if (!paths.length) return "";
  let p = paths[0]!.slice(0, paths[0]!.lastIndexOf("/") + 1);
  for (const x of paths) while (p && !x.startsWith(p)) p = p.slice(0, p.slice(0, -1).lastIndexOf("/") + 1);
  return p;
}

function heatClass(lines: number | null | undefined, touched: boolean, maxLines: number): string {
  if (!touched) return "h0";
  if (lines == null || maxLines === 0) return "h3";
  const q = lines / maxLines;
  return q > 0.6 ? "h4" : q > 0.3 ? "h3" : q > 0.1 ? "h2" : "h1";
}

export function VariationPage() {
  useTitle("Variation");
  // The dataset; until there is one, the newest finished run that has tasks (as the Tasks page does).
  const sources = useApi(() => api.sources(), []);
  const hasDataset = !sources.data || sources.data.some((s) => s.id === "dataset");
  const fallback = hasDataset ? undefined : sources.data?.find((s) => s.id !== "dataset" && s.tasks > 0)?.id;
  const source = fallback ?? "dataset";
  const ready = sources.data !== undefined || sources.error !== undefined;
  const index = useApi(() => (ready ? api.tasks(source) : new Promise<Index>(() => {})), [source, ready]);
  const variation = useApi(() => (ready ? api.variation(source).catch(() => undefined) : Promise.resolve(undefined)), [source, ready]);
  const pack = useApi(() => api.defaultPack().catch(() => undefined), []);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Variation</h1>
          <p className="lede">
            Tasks differ in what they do and in the code they touch. Each run spreads them over <strong>cells</strong> (areas of
            the repo) and <strong>building blocks</strong> (kinds of mechanism), and the novelty and dedupe gates drop ideas that
            already exist or repeat an earlier task.
          </p>
        </div>
      </div>
      {fallback && (
        <div className="callout warn" style={{ marginBottom: 16 }}>
          <p>
            <strong>No dataset yet:</strong> this shows the tasks of run <Link to={`/runs/${fallback}`} className="mono">{fallback}</Link>.{" "}
            <code>factory export runs/&lt;run&gt; --out dataset</code> builds <code>dataset/</code>, which this page then shows.
          </p>
        </div>
      )}
      <Async state={index} empty={<NoDataset>This page is worked out from the tasks in <code>dataset/</code>.</NoDataset>}>
        {(idx) => idx.tasks.length ? <Body idx={idx} v={variation.data} pack={pack.data} source={source} /> : <Empty title="No tasks yet"><p>Variation needs at least one task.</p></Empty>}
      </Async>
    </>
  );
}

/** "07-clirunner-result-prompt-records" → "07", or "2·07" when the dataset has more than one run. */
function taskNo(id: string, runs: readonly string[] | null | undefined): string {
  const no = /^(\d+)-/.exec(shortTask(id))?.[1] ?? "";
  const n = runNo(id, runs);
  return n === null ? no : `${n}·${no}`;
}

function Body({ idx, v, pack, source }: { idx: Index; v: Variation | undefined; pack: Pack | undefined; source: string }) {
  const m = useMemo(() => buildModel(v, idx), [v, idx]);
  // The dataset's own cell list first (it may hold a cell the current pack no longer has), then the pack's.
  const cellInfo = new Map<string, { files: string[] }>((pack?.cells ?? []).map((c) => [c.name, { files: c.files ?? [] }]));
  for (const c of v?.cells ?? []) if (c?.name && c.files?.length) cellInfo.set(c.name, { files: c.files });
  // Every cell of the pack, also one where no task shipped (a rejected candidate, or none planned there yet).
  for (const name of cellInfo.keys()) if (!m.byCell.has(name)) m.byCell.set(name, []);
  const runs = idx.source_runs;
  const hard = new Set(idx.tasks.filter((r) => r.certified_hard).map((r) => r.instance_id));
  const titles = new Map(idx.tasks.map((r) => [r.instance_id, plain(r.title)]));
  const tag = (id: string) => (
    <Link key={id} to={`/tasks/${source}/${id}`} className={`tag${hard.has(id) ? " hard" : ""}`} title={`${titles.get(id) || id}${hard.has(id) ? " (certified hard)" : ""}`}>
      {taskLabel(id, runs)}{hard.has(id) && <span className="visually-hidden"> (certified hard)</span>}
    </Link>
  );
  return (
    <div className="stack" style={{ gap: 24 }}>
      <section className="card" aria-labelledby="h-cells">
        <div className="card-head">
          <div>
            <h2 id="h-cells">Cells × tasks</h2>
            <p>
              {m.byCell.size} cells, {m.tasks.length} tasks{[...m.byCell.values()].some((x) => !x.length) ? "; a cell with 0 has no shipped task" : ""}.
              {hard.size > 0 && <> A green edge marks a certified-hard task ({hard.size}).</>}
            </p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data">
            <caption className="visually-hidden">Tasks per cell</caption>
            <thead>
              <tr><th scope="col">Cell</th><th scope="col" className="num">Tasks</th><th scope="col">Share</th><th scope="col">Tasks in this cell</th></tr>
            </thead>
            <tbody>
              {[...m.byCell.entries()].sort((a, b) => b[1].length - a[1].length).map(([cell, list]) => (
                <tr key={cell}>
                  <td style={{ minWidth: 180 }}>
                    <span className="mono">{cell}</span>
                    {cellInfo.get(cell)?.files.length ? <span className="sub">{cellInfo.get(cell)!.files.join(", ")}</span> : null}
                  </td>
                  <td className="num">{list.length}</td>
                  <td style={{ minWidth: 120 }}>
                    <div className="progress" role="img" aria-label={`${list.length} of ${m.tasks.length} tasks`}>
                      <span style={{ width: `${(list.length / Math.max(1, m.tasks.length)) * 100}%` }} />
                    </div>
                  </td>
                  <td>
                    <div className="row" style={{ gap: 4 }}>
                      {!list.length && <span className="muted small">none shipped</span>}
                      {list.map((t) => tag(t.id))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {(v?.building_blocks ?? []).length > 0 && (
        <section className="card" aria-labelledby="h-blocks">
          <div className="card-head">
            <div>
              <h2 id="h-blocks">Building blocks × tasks</h2>
              <p>The one main mechanism each feature is built around. What each block covers: <Link to="/repo">Repo</Link>.</p>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data">
              <caption className="visually-hidden">Tasks per building block</caption>
              <thead>
                <tr><th scope="col">Building block</th><th scope="col" className="num">Tasks</th><th scope="col">Tasks built on it</th></tr>
              </thead>
              <tbody>
                {(v?.building_blocks ?? []).map((b) => (
                  <tr key={b.name}>
                    <td className="mono">{b.name}</td>
                    <td className="num">{(b.tasks ?? []).length}</td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        {(b.tasks ?? []).map((id) => tag(id))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="card" aria-labelledby="h-heat">
        <div className="card-head">
          <div>
            <h2 id="h-heat">Source files each reference solution touches</h2>
            <p>Rows are tasks, columns are files{m.prefix ? <> in <code>{m.prefix}</code></> : null}, most-touched first. {m.maxLines ? "Darker = more changed lines." : "Filled = the reference diff changes this file."}</p>
          </div>
        </div>
        <div className="card-body">
          <div className="legend" style={{ marginBottom: 10 }}>
            <span><span className="sw" style={{ background: "var(--heat-0)" }} />not touched</span>
            {m.maxLines ? (
              <>
                <span><span className="sw" style={{ background: "var(--heat-1)" }} />few lines</span>
                <span><span className="sw" style={{ background: "var(--heat-4)" }} />many lines</span>
              </>
            ) : <span><span className="sw" style={{ background: "var(--heat-3)" }} />touched</span>}
          </div>
          <div className="table-wrap">
            <table className="heat">
              <caption className="visually-hidden">Files touched by each task's reference solution</caption>
              <thead>
                <tr>
                  <td />
                  {m.files.map((f) => <th scope="col" key={f}>{f} ({m.fileCount.get(f)})</th>)}
                </tr>
              </thead>
              <tbody>
                {m.tasks.map((t) => (
                  <tr key={t.id}>
                    <th scope="row" className="rowhead" title={`${taskLabel(t.id, runs)} · ${t.cell ?? ""}`}>
                      <span className="muted mono">{taskNo(t.id, runs)}</span> <Link to={`/tasks/${source}/${t.id}`}>{plain(t.title) || shortTask(t.id)}</Link>
                    </th>
                    {m.files.map((f) => {
                      const touched = t.files.has(f);
                      const lines = t.files.get(f);
                      return (
                        <td key={f} className={heatClass(lines, touched, m.maxLines)} title={`${taskLabel(t.id, runs)} · ${f}: ${touched ? (lines != null ? `${lines} lines` : "touched") : "not touched"}`}>
                          <span className="visually-hidden">{touched ? (lines != null ? `touched, ${lines} lines` : "touched") : "not touched"}</span>
                          {touched && lines != null ? <span aria-hidden="true">{lines}</span> : null}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  );
}
