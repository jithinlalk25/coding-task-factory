import { useId } from "react";
import { Link } from "react-router-dom";
import type { Funnel as FunnelData } from "../lib/api";
import { gateName, num, when } from "../lib/format";

/** Each step in plain words. The export's own definitions (engine shorthand) are used only for a key not listed here. */
const STEP_LINE: Record<string, string> = {
  candidates: "Ideas that passed planning (the plan, novelty and dedupe gates) and were built.",
  rejected: "Candidates a gate stopped, by gate.",
  valid: "Packaged, and the Harbor check passed: the reference solution scores 1.0 three times, an empty solution 0.",
  certified_valid: "Valid, and no validity or fairness check failed (novelty, traceability, mutation, audit, probe referee, \"as today\" probe).",
  hard: "Haiku fails at least 2 of its 3 attempts on the version that ships. A fairness repair can remove the label, so this can be lower than on the first check.",
  certified_hard: "Certified valid and hard, solved by Opus from the spec alone, and no check missing.",
  replanned: "Plans made again after the novelty or dedupe gate turned one down (not counted as candidates).",
};

/** Horizontal funnel: one bar per step, scaled to the first known count; rejections beside the chart. `defs` adds the
 *  step meanings (only one page shows them); `rejectedLink` puts the rejections in one line with a link, for a page
 *  that leaves the full list to another one. */
export function Funnel({ data, title, defs: showDefs = true, rejectedLink }: {
  data: FunnelData; title: string; defs?: boolean; rejectedLink?: string;
}) {
  const id = useId();
  const steps = data.steps.filter((s) => s.count !== null && s.count !== undefined);
  if (!steps.length) return <p className="muted">No funnel data yet.</p>;
  const max = Math.max(...steps.map((s) => s.count ?? 0), 1);
  const rowH = 34;
  const labelW = 150;
  const barW = 420;
  const h = steps.length * rowH + 6;
  const rejectedTotal = data.rejected.reduce((a, r) => a + r.count, 0);
  const dd = data.dedupe;
  const perRun = data.per_run ?? [];
  const asOf = data.as_of;
  const def = (key: string) => STEP_LINE[key] ?? data.definitions?.[key];
  const defs = showDefs ? steps.filter((s) => def(s.key)) : [];
  // the "then ship" line only when it says something the bars don't (some packaged tasks not shipped)
  const shipLine = dd && (dd.packaged !== dd.shipped || dd.shipped !== steps.find((s) => s.key === "certified_valid")?.count
    || dd.shipped_certified_hard !== steps.find((s) => s.key === "certified_hard")?.count);
  return (
    <div className="stack">
    {asOf?.stale && (
      <div className="callout warn">
        <p>
          <strong>These bars count the Haiku labels as they were on {when(asOf.labels_counted)}.</strong> A later benchmark
          ({when(asOf.last_benchmark)}) changed some labels, so the headline numbers and the Tasks page, which use the
          newest labels, can differ from the "hard" bars here.
        </p>
      </div>
    )}
    <div className="grid cols-main-side" style={{ alignItems: "start" }}>
      <figure style={{ margin: 0, minWidth: 0 }}>
        <svg className="chart" viewBox={`0 0 ${labelW + barW + 60} ${h}`} width="100%" role="img" aria-labelledby={`${id}-t ${id}-d`} style={{ maxWidth: 720, display: "block" }}>
          <title id={`${id}-t`}>{title}</title>
          <desc id={`${id}-d`}>{steps.map((s) => `${s.label}: ${s.count}`).join(", ")}</desc>
          {steps.map((s, i) => {
            const w = Math.max(2, ((s.count ?? 0) / max) * barW);
            const y = i * rowH + 4;
            const end = s.key === "certified_hard" || s.key === "certified_valid";
            return (
              <g key={s.key}>
                {def(s.key) && <title>{`${s.label}: ${def(s.key)}`}</title>}
                <text x={labelW - 10} y={y + 17} textAnchor="end" fontSize="13">{s.label}</text>
                <rect className="funnel-track" x={labelW} y={y + 3} width={barW} height={rowH - 12} rx="4" />
                <rect className={`funnel-bar${end ? " end" : ""}`} x={labelW} y={y + 3} width={w} height={rowH - 12} rx="4" />
                <text x={labelW + w + 8} y={y + 17} fontSize="13" fontWeight="650" className="num">{s.count}</text>
              </g>
            );
          })}
        </svg>
      </figure>
      <div>
        <h3 style={{ marginBottom: 6 }}>Rejected by a gate</h3>
        {rejectedLink && data.rejected.length ? (
          <p className="small">
            {num(rejectedTotal)} ({data.rejected.map((r) => `${gateName(r.gate)}: ${num(r.count)}`).join(", ")}). Each one with
            its reason and files: <Link to={rejectedLink}>Grader and limits</Link>.
          </p>
        ) : data.rejected.length ? (
          <table className="data">
            <caption className="visually-hidden">Candidates a gate rejected, by gate</caption>
            <thead>
              <tr>
                <th scope="col">Gate</th>
                <th scope="col" className="num">Candidates</th>
              </tr>
            </thead>
            <tbody>
              {data.rejected.map((r) => (
                <tr key={r.gate}>
                  <td>{gateName(r.gate)}</td>
                  <td className="num">{r.count}</td>
                </tr>
              ))}
              {data.rejected.length > 1 && (
                <tr>
                  <td><strong>Total</strong></td>
                  <td className="num"><strong>{rejectedTotal}</strong></td>
                </tr>
              )}
            </tbody>
          </table>
        ) : (
          <p className="muted small">No rejections recorded for this source.</p>
        )}
        {dd && shipLine && (
          <p className="small" style={{ marginTop: 12 }}>
            <strong>Then ship:</strong> {num(dd.packaged)} packaged tasks → {num(dd.shipped)} certified valid and shipped,{" "}
            {num(dd.shipped_certified_hard)} of them certified hard.
          </p>
        )}
        {asOf?.labels_counted && !asOf.stale && (
          <p className="small muted">Counted on {when(asOf.labels_counted)}.</p>
        )}
      </div>
    </div>
    {defs.length > 0 && (
      <details>
        <summary style={{ cursor: "pointer", fontWeight: 550 }}>What each step means</summary>
        <dl className="defs">
          {defs.map((s) => (
            <div key={s.key}><dt>{s.label}</dt><dd>{def(s.key)}</dd></div>
          ))}
          {data.rejected.some((r) => r.gate === "error") && (
            <div><dt>Engine error</dt><dd>The engine itself failed on a candidate (for example a Docker timeout). It is listed with the rejections but is not a gate's verdict.</dd></div>
          )}
        </dl>
      </details>
    )}
    {perRun.length > 0 && (
      <details>
        <summary style={{ cursor: "pointer", fontWeight: 550 }}>The same funnel per run ({perRun.length} run{perRun.length === 1 ? "" : "s"})</summary>
        <div className="table-wrap" style={{ marginTop: 8 }}>
          <table className="data">
            <caption className="visually-hidden">The gate funnel per run</caption>
            <thead>
              <tr>
                <th scope="col">Run</th>
                <th scope="col" className="num">Candidates</th>
                <th scope="col" className="num">Rejected</th>
                <th scope="col" className="num">Valid</th>
                <th scope="col" className="num">Certified valid</th>
                <th scope="col" className="num">Hard (shipped version)</th>
                <th scope="col" className="num">Certified hard</th>
              </tr>
            </thead>
            <tbody>
              {perRun.map((r) => (
                <tr key={r.run}>
                  <td className="mono">{r.run}</td>
                  <td className="num">{num(r.candidates)}</td>
                  <td className="num">{num(r.rejected)}</td>
                  <td className="num">{num(r.valid)}</td>
                  <td className="num">{num(r.certified_valid)}</td>
                  <td className="num">{num(r.hard)}</td>
                  <td className="num">{num(r.certified_hard)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    )}
    </div>
  );
}
