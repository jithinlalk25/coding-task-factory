import { Link } from "react-router-dom";
import { Stat } from "../components/Content";
import { Funnel } from "../components/Funnel";
import { Icon } from "../components/Icon";
import { Async, NoDataset } from "../components/States";
import { StatusBadge } from "../components/Status";
import { api, genPerValid, type Index, type Overview } from "../lib/api";
import { duration, fraction, num, shortCommit, str, usd, when } from "../lib/format";
import { useApi, useTitle } from "../lib/useApi";

function runsWord(n: number): string {
  return `${n} run${n === 1 ? "" : "s"}`;
}

function solverSummary(index: Index | undefined) {
  if (!index) return null;
  const rows = index.tasks;
  const withHaiku = rows.filter((r) => r.haiku?.resolved_at_k);
  const hard = withHaiku.filter((r) => r.haiku?.hard === true).length;
  const opusRows = rows.filter((r) => r.opus?.solved);
  const opusSolved = opusRows.filter((r) => (fraction(r.opus?.solved)?.[0] ?? 0) > 0).length;
  const trials = withHaiku.reduce((a, r) => a + (fraction(r.haiku?.resolved_at_k)?.[1] ?? 0), 0);
  const solved = withHaiku.reduce((a, r) => a + (fraction(r.haiku?.resolved_at_k)?.[0] ?? 0), 0);
  return { tasks: withHaiku.length, hard, opusRows: opusRows.length, opusSolved, trials, solved };
}

export function OverviewPage() {
  useTitle("Overview");
  const state = useApi(() => api.overview(), []);
  // The task list of the export the overview shows (dataset/, or the newest run before the first export).
  const source = state.data?.dataset?.source;
  const index = useApi(() => (source ? api.tasks(source) : Promise.resolve(undefined)), [source]);
  // The repo pack's base commit, shown when there is no dataset to read it from.
  const pack = useApi(() => api.defaultPack().catch(() => undefined), []);
  const packCommit = str(pack.data?.repo.base_commit);
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Track 1 · Coding Task Factory</div>
          <h1>Repo in, validated coding tasks out</h1>
          <p className="lede">
            The factory reads one Python repo and builds Harbor feature tasks: a spec, a reference solution, hidden
            tests that fail before and pass after, and a pinned base commit. Every task passes a chain of gates before it ships.
          </p>
        </div>
        <div className="row">
          <Link to="/how-it-works" className="btn">How it works</Link>
          <Link to="/tasks" className="btn">Browse tasks</Link>
          <Link to="/runs/new" className="btn btn-primary"><Icon name="plus" />Generate tasks</Link>
        </div>
      </div>
      <Async state={state}>{(o) => <Body o={o} index={index.data} packCommit={packCommit} />}</Async>
    </>
  );
}

function Body({ o, index, packCommit }: { o: Overview; index: Index | undefined; packCommit: string | null }) {
  const ds = o.dataset;
  const solver = solverSummary(index);
  const latest = o.runs.latest;
  const missingRuns = (ds?.source_runs ?? []).filter((r) => !(o.runs.ids ?? []).includes(r));
  return (
    <div className="stack" style={{ gap: 24 }}>
      {!ds ? (
        <NoDataset />
      ) : (
        <>
          {ds.source !== "dataset" && (
            <div className="callout warn">
              <p>
                <strong>No dataset yet:</strong> the numbers below are from run <Link to={`/runs/${ds.source}`} className="mono">{ds.source}</Link>.{" "}
                <code>factory export runs/&lt;run&gt; --out dataset</code> builds <code>dataset/</code>, which this page then shows.
              </p>
            </div>
          )}
          <section aria-labelledby="h-numbers">
            <div className="section-title" style={{ marginTop: 0 }}>
              <h2 id="h-numbers">{ds.source === "dataset" ? "The shipped dataset" : `Run ${ds.source}`}</h2>
              <p>
                {ds.source === "dataset"
                  ? <>The tasks in <code>dataset/</code>. A run's tasks count here once <code>factory export</code> adds them.</>
                  : "Its export, until there is a dataset."}
              </p>
            </div>
            <div className="stats">
              <Stat
                label={ds.source === "dataset" ? "Tasks shipped" : "Tasks in the run's export"}
                value={num(ds.counts?.tasks)}
                note={`${ds.counts?.tasks != null && ds.counts.certified_valid === ds.counts.tasks
                  ? (ds.counts.tasks === 1 ? "certified valid" : "all certified valid")
                  : `${num(ds.counts?.certified_valid)} certified valid`}, from ${runsWord(ds.source_runs?.length ?? 0)}, across ${ds.cells} cells (areas of the repo)`}
              />
              <Stat label="Certified hard" value={num(ds.counts?.certified_hard)} note="also: Haiku fails ≥2 of 3, Opus solves it from the spec" />
              <Stat
                label="Generation cost per valid task"
                value={usd(ds.usd_per_valid_task_all_in ?? ds.usd_per_valid_task)}
                note={(ds.usd_per_valid_task_all_in != null && ds.usd_per_valid_task != null && Math.abs(ds.usd_per_valid_task_all_in - ds.usd_per_valid_task) >= 0.01
                  ? `billed API cost, ${runsWord(ds.source_runs?.length ?? 0)}, rejected candidates and later repairs included (${usd(ds.usd_per_valid_task)} at the end of the runs)`
                  : `billed API cost, ${runsWord(ds.source_runs?.length ?? 0)}, rejected candidates included`)
                  + (ds.haiku_attempts ? `; plus ${usd(ds.haiku_usd_total)} in all for ${num(ds.haiku_attempts)} Haiku solver attempts` : "")}
              />
            </div>
          </section>

          <section className="card" aria-labelledby="h-funnel">
            <div className="card-head">
              <div>
                <h2 id="h-funnel">Gate funnel</h2>
                <p>How many candidates survive each step, from idea to certified hard task.</p>
              </div>
              <Link className="btn btn-sm" to="/how-it-works">How the steps work</Link>
            </div>
            <div className="card-body">
              <Funnel data={ds.funnel} title={ds.source === "dataset" ? "Gate funnel for the shipped dataset" : `Gate funnel for run ${ds.source}`} rejectedLink="/grader" />
            </div>
          </section>
        </>
      )}

      <section aria-labelledby="h-criteria">
        <div className="section-title">
          <h2 id="h-criteria">Where to check each judging criterion</h2>
        </div>
        <div className="criteria">
          <Link className="criterion" to="/runs">
            <span className="w">Working implementation · 25</span>
            <h3>One command, end to end</h3>
            <p>
              {o.runs.count - o.runs.active.length > 0 ? <>{runsWord(o.runs.count - o.runs.active.length)}, each replayable event by event{o.runs.active.length ? ` (and ${o.runs.active.length} running now)` : ""}{o.runs.shipped?.length ? <> ({o.runs.shipped.length === o.runs.count ? (o.runs.count === 1 ? "shipped" : "all shipped") : `${o.runs.shipped.length} shipped`} with the dataset, in <code>dataset/run_logs/</code>)</> : null}.</> : o.runs.count ? <>{runsWord(o.runs.count)} going now; a finished run is replayable event by event.</> : <>No runs yet. Each run is replayable event by event.</>} Start a new one from this page.
              {missingRuns.length > 0 && <> The dataset's source runs ({missingRuns.join(", ")}) are in neither <code>runs/</code> nor <code>dataset/run_logs/</code>: their evidence is per task, under <code>dataset/evidence/</code>.</>}
            </p>
            <span className="go">Runs →</span>
          </Link>
          <Link className="criterion" to="/tasks">
            <span className="w">Accuracy &amp; validation · 25</span>
            <h3>Fails before, passes after</h3>
            <p>Each task shows its validation matrix, Harbor oracle and nop scores and its mutation kill rate. Validate any task live.</p>
            <span className="go">Tasks →</span>
          </Link>
          <Link className="criterion" to="/variation">
            <span className="w">Meaningful variation · 20</span>
            <h3>Different behaviour, not names</h3>
            <p>Cells across the repo, the building block each feature is built on, and the source files each task touches.</p>
            <span className="go">Variation →</span>
          </Link>
          <Link className="criterion" to="/grader">
            <span className="w">Originality &amp; engineering · 15</span>
            <h3>Gates, cost, honest limits</h3>
            <p>
              Tamper-proof grader, fairness referees, generation cost per valid task{(ds?.usd_per_valid_task_all_in ?? ds?.usd_per_valid_task) ? ` (${usd(ds?.usd_per_valid_task_all_in ?? ds?.usd_per_valid_task)})` : ""} and known limitations.
            </p>
            <span className="go">Grader and limits →</span>
          </Link>
          <Link className="criterion" to="/tasks?haiku=1">
            <span className="w">Practical impact &amp; clarity · 15</span>
            <h3>Hard for Haiku, solvable by Opus</h3>
            <p>
              {solver && solver.tasks
                ? `Latest Haiku check${ds?.latest_benchmark?.date ? ` (${when(ds.latest_benchmark.date)})` : ""}: ${solver.solved} of ${solver.trials} attempts solved; ${solver.hard} of ${solver.tasks} tasks are hard (fails at least 2 of 3). Opus solved ${solver.opusSolved} of ${solver.opusRows} from the spec alone, on the shipped version.`
                : "Haiku results and the Opus spec-only solve, per task."}
            </p>
            <span className="go">Hard tasks →</span>
          </Link>
        </div>
      </section>

      <div className="grid cols-2">
        <section className="card" aria-labelledby="h-latest">
          <div className="card-head">
            <h2 id="h-latest">Latest run</h2>
            <Link className="btn btn-sm" to="/runs">All runs</Link>
          </div>
          <div className="card-body">
            {latest ? (
              <div className="stack" style={{ gap: 8 }}>
                <div className="row spread">
                  <Link to={`/runs/${latest.run_id}`} className="mono">{latest.run_id}</Link>
                  <StatusBadge status={latest.alive ? "running" : latest.status} />
                </div>
                <div className="small muted">
                  {latest.summary
                    ? `${num(latest.summary.valid)} of ${num(latest.summary.candidates)} valid · ${latest.summary.valid
                      ? `${usd(genPerValid(latest.summary))} generation cost per valid task`
                      : `${usd(latest.summary.gen_usd)} generation cost`} · ${duration(latest.summary.wall_secs)}`
                    : `Started ${when(latest.run.started_at)}`}
                </div>
                {ds?.source === "dataset" && !latest.alive && !(ds.source_runs ?? []).includes(latest.run_id) && (
                  <div className="small muted">Not in the shipped dataset: <code>factory export</code> adds its tasks.</div>
                )}
              </div>
            ) : (
              <p className="muted">No runs yet. A run writes its folder under <code>runs/</code>.</p>
            )}
          </div>
        </section>
        <section className="card" aria-labelledby="h-env">
          <div className="card-head">
            <h2 id="h-env">Environment</h2>
            <Link className="btn btn-sm" to="/environment">Details</Link>
          </div>
          <div className="card-body stack" style={{ gap: 8 }}>
            {Object.entries(o.keys).map(([k, v]) => (
              <div className="row spread" key={k}>
                <code>{k}</code>
                <StatusBadge status={v}>{v}</StatusBadge>
              </div>
            ))}
            <div className="row spread">
              <span>Repo pack</span>
              {o.packs.length ? <Link to="/repo" className="mono">{o.packs.join(", ")}</Link> : <span className="mono">none</span>}
            </div>
            {(ds?.base_commit ?? packCommit) && (
              <div className="row spread">
                <span>Base commit</span>
                <span className="mono">{shortCommit(ds?.base_commit ?? packCommit)}</span>
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
