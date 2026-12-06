import { Link } from "react-router-dom";
import { Icon } from "../components/Icon";
import { Async, Empty } from "../components/States";
import { StatusBadge } from "../components/Status";
import { api, genPerValid } from "../lib/api";
import { duration, num, pct, usd, when } from "../lib/format";
import { useApi, useTitle } from "../lib/useApi";

/** run.json's started_at (epoch seconds or an ISO string) in epoch seconds. */
function startSecs(v: number | string | null | undefined): number | null {
  if (typeof v === "number") return v;
  if (typeof v === "string") {
    const t = Date.parse(v);
    return Number.isNaN(t) ? null : t / 1000;
  }
  return null;
}

export function RunsPage() {
  useTitle("Runs");
  const runs = useApi(() => api.runs(), [], 10000);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Runs</h1>
          <p className="lede">Each run is one <code>factory run</code> command and one folder under <code>runs/</code>. Open a run to watch it live or replay its event log. Runs marked <em>shipped</em> come with the dataset (<code>dataset/run_logs/</code>), so they can be replayed from a fresh clone.</p>
        </div>
        <Link to="/runs/new" className="btn btn-primary"><Icon name="plus" />New run</Link>
      </div>
      <Async state={runs}>
        {(list) =>
          list.length === 0 ? (
            <Empty title="No runs yet" action={<Link to="/runs/new" className="btn btn-primary">Start the first run</Link>}>
              <p>Runs you start here, or with <code>factory run</code> in a terminal, appear in this list.</p>
            </Empty>
          ) : (
            <div className="card">
              <details className="legend-line small">
                <summary style={{ cursor: "pointer" }}>What the columns mean</summary>
                <ul style={{ margin: "6px 0 0", paddingLeft: 18 }} className="muted">
                  <li>First try: valid tasks whose reference solution passed the hidden tests on its first try.</li>
                  <li>Hard (first check): Haiku fails at least 2 of 3 on the version first built. A fairness repair can remove the label.</li>
                  <li>Certified hard: hard, fair and solved by Opus.</li>
                  <li>Generation cost: the API cost of building the tasks, rejects included, with the cost per valid task below it.</li>
                  <li>Solver cost: the API cost of the Haiku and Opus attempts.</li>
                </ul>
              </details>
              <div className="table-wrap">
              <table className="data wrap-head">
                <caption className="visually-hidden">Pipeline runs, newest first</caption>
                <thead>
                  <tr>
                    <th scope="col">Run</th>
                    <th scope="col">Status</th>
                    <th scope="col">Started</th>
                    <th scope="col" className="num">Candidates</th>
                    <th scope="col" className="num">Valid</th>
                    <th scope="col" className="num">First try</th>
                    <th scope="col" className="num">Hard (first check)</th>
                    <th scope="col" className="num">Certified hard</th>
                    <th scope="col" className="num">Generation cost</th>
                    <th scope="col" className="num">Solver cost</th>
                    <th scope="col" className="num">Wall time</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((r) => (
                    <tr key={r.run_id}>
                      <td className="nowrap">
                        <Link to={`/runs/${r.run_id}`} className="mono">{r.run_id}</Link>
                        {(r.with_dataset ?? r.shipped) && <span className="small muted" style={{ display: "block" }} title="Event log shipped in dataset/run_logs/">shipped</span>}
                      </td>
                      <td><StatusBadge status={r.alive ? "running" : r.status} /></td>
                      <td className="num">{when(r.run.started_at ?? null)}</td>
                      <td className="num">
                        {r.summary ? num(r.summary.candidates) : r.alive && typeof r.run.config?.n === "number" ? <>{num(r.run.config.n)}<span className="small muted" style={{ display: "block" }}>planned</span></> : "–"}
                      </td>
                      <td className="num">{num(r.summary?.valid)}</td>
                      <td className="num">{pct(r.summary?.first_pass_yield)}</td>
                      <td className="num">{num(r.summary?.hard_first_check ?? r.summary?.hard)}</td>
                      <td className="num">{num(r.summary?.certified_hard)}</td>
                      <td className="num">
                        {usd(r.summary?.gen_usd)}
                        {genPerValid(r.summary) != null && (
                          <span className="small muted" style={{ display: "block" }}>{usd(genPerValid(r.summary))} per valid task</span>
                        )}
                      </td>
                      <td className="num">{usd(r.summary?.eval_usd)}</td>
                      <td className="num">
                        {r.summary ? duration(r.summary.wall_secs) : r.alive && startSecs(r.run.started_at) !== null
                          ? <>{duration(Date.now() / 1000 - startSecs(r.run.started_at)!)}<span className="small muted" style={{ display: "block" }}>so far</span></>
                          : "–"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            </div>
          )
        }
      </Async>
    </>
  );
}
