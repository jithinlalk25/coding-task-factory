import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ConfirmButton } from "../components/Confirm";
import { KV } from "../components/Content";
import { Icon } from "../components/Icon";
import { ErrorState, Loading } from "../components/States";
import { StatusBadge } from "../components/Status";
import { api, type Job } from "../lib/api";
import { humanize, when } from "../lib/format";
import { useApi, useTitle } from "../lib/useApi";

const CHECK_LINE: Record<string, string> = {
  docker: "Docker is running and reachable.",
  harbor: "The Harbor command is installed at the pinned 0.25 version.",
  keys: "The API key is set and the Anthropic API accepts it (the value is never shown).",
  repo: "The repo is checked out at the pack's base commit.",
  env_image: "The task's Docker image is built.",
  mounts: "Docker can mount the repo folder (Harbor needs it).",
  solver_image: "Image for the Opus spec-only solve (built when first needed).",
  novelty_main: "A checkout of the repo's main branch for the novelty gate.",
  novelty_issues: "Cached issue and pull-request titles for the novelty gate.",
};

/** The server's backend value ("api" or "none") in words. */
function generationWord(backend: string | null | undefined): ReactNode {
  if (backend === "api") return "Anthropic API, on your key";
  if (backend === "none") return <StatusBadge status="fail">not possible: no API key</StatusBadge>;
  return backend ? <span className="mono">{backend}</span> : "–";
}

/** `ready`: the environment check says everything passes (null while it runs). `runActive`: a run is going,
 *  so setup (which rebuilds the image and caches that run uses) is not offered; the server refuses it too. */
function SetupJob({ pack, ready, runActive }: { pack: string | undefined; ready: boolean | null; runActive: string | undefined }) {
  const [job, setJob] = useState<Job>();
  const jobs = useApi(() => api.jobs("setup"), []);
  useEffect(() => {
    if (jobs.data?.[0]) setJob(jobs.data[0]);
  }, [jobs.data]);
  useEffect(() => {
    if (!job?.running) return;
    const id = window.setInterval(() => api.job(job.id).then(setJob, () => undefined), 2000);
    return () => window.clearInterval(id);
  }, [job?.id, job?.running]);
  // The list has no log text: fetch the job's details once per job (not on every update, or an empty log loops).
  const detailsFor = useRef<string>();
  useEffect(() => {
    if (!job || job.log_tail !== undefined || detailsFor.current === job.id) return;
    detailsFor.current = job.id;
    api.job(job.id).then(setJob, () => undefined);
  }, [job]);
  return (
    <section className="card" aria-labelledby="h-setup">
      <div className="card-head">
        <div>
          <h2 id="h-setup">Setup</h2>
          <p>Runs <code>factory setup</code>: clones the repo at the base commit, builds the task image, runs the base suite, prepares the novelty caches.</p>
        </div>
        <ConfirmButton
          label={<><Icon name="play" />{ready ? "Run setup again" : "Run setup"}</>}
          className={ready === false ? "btn btn-primary" : "btn"}
          disabled={job?.running || !!runActive}
          title="Run setup?"
          body={<p>This downloads the repo and builds a Docker image. It uses no model calls and no API key. It can take several minutes.</p>}
          confirmLabel="Run setup"
          onConfirm={async () => setJob(await api.setup(pack ?? "click"))}
        />
      </div>
      <div className="card-body">
        {runActive && !job?.running && (
          <p className="small muted">
            Setup is off while run <Link to={`/runs/${runActive}`} className="mono">{runActive}</Link> is going: it would rebuild
            the image and caches that run uses.
          </p>
        )}
        {job ? (
          <>
            <p className="row" aria-live="polite">
              <StatusBadge status={job.running ? "running" : job.exit_code === 0 ? "pass" : job.exit_code === null ? "ended" : "fail"}>
                {job.running ? "Running" : job.exit_code === 0 ? "Finished" : job.exit_code === null ? "Ended" : `Failed (exit ${job.exit_code})`}
              </StatusBadge>
              <span className="small muted">started {when(job.started_at)}</span>
            </p>
            {job.log_tail && <pre className="block">{job.log_tail}</pre>}
          </>
        ) : ready === null ? (
          <p className="muted">Waiting for the environment check above…</p>
        ) : ready ? (
          <p className="muted">Already set up: every check above passes. Run it again only to rebuild the image or refresh the novelty caches.</p>
        ) : (
          <p className="muted">Not run from this UI yet. The checks above show what is missing.</p>
        )}
      </div>
    </section>
  );
}

export function SetupPage() {
  useTitle("Environment");
  const doctor = useApi(() => api.doctor(), []);
  // Settings-only read: shows backend and models at once, before the doctor's slower checks answer.
  const quick = useApi(() => api.overview(), []);
  const [refreshing, setRefreshing] = useState(false);
  const [fresh, setFresh] = useState<Awaited<ReturnType<typeof api.doctor>>>();
  const [refreshError, setRefreshError] = useState<Error>();
  const packs = useApi(() => api.packs(), []);
  const packName = packs.data?.[0];
  const d = fresh ?? doctor.data;
  const refresh = async () => {
    setRefreshing(true);
    setRefreshError(undefined);
    try {
      setFresh(await api.doctor(true));
    } catch (e) {
      setRefreshError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setRefreshing(false);
    }
  };
  const report = d?.report;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Environment</h1>
          <p className="lede">What this machine has and which models the factory uses. Results come from <code>factory doctor --json</code>.</p>
        </div>
        <button type="button" className="btn" onClick={refresh} disabled={refreshing}>
          <Icon name="refresh" className={refreshing ? "spin" : undefined} />Check again
        </button>
      </div>
      <div className="stack" style={{ gap: 20 }}>
        <div className="grid cols-main-side" style={{ alignItems: "start" }}>
          <section className="card" aria-labelledby="h-doctor">
            <div className="card-head">
              <h2 id="h-doctor">Checks</h2>
              {report && <StatusBadge status={report.ok ? "pass" : "fail"}>{report.ok ? "Ready" : "Not ready"}</StatusBadge>}
            </div>
            <div className="card-body">
              {refreshError ? <ErrorState error={refreshError} retry={refresh} /> : doctor.error && !fresh && <ErrorState error={doctor.error} retry={doctor.reload} />}
              {!d && !doctor.error && <Loading label="Running the environment check (Docker, Harbor, the API key, images): about 10 seconds" visible />}
              {d && !d.available && (
                <div className="callout warn">
                  <p><strong>The environment check could not run.</strong> Install the package with <code>uv sync</code>, then try again.</p>
                  {d.error && <pre className="block">{d.error}</pre>}
                </div>
              )}
              {report?.checks && (
                <div className="checks">
                  {report.checks.map((c) => (
                    <div className="check-row" key={c.name}>
                      <div className="name">{humanize(c.name)}<span className="why">{CHECK_LINE[c.name] ?? ""}</span></div>
                      <div><StatusBadge status={c.status} /></div>
                      <div className="ev small">{c.detail ?? ""}</div>
                    </div>
                  ))}
                </div>
              )}
              {d && <p className="small muted" style={{ marginTop: 10 }}>Checked {when(d.checked_at)}</p>}
            </div>
          </section>
          <section className="card" aria-labelledby="h-models">
            <div className="card-head"><h2 id="h-models">API key and models</h2></div>
            <div className="card-body stack">
              <KV rows={[
                ["Model calls", generationWord(report?.backend ?? quick.data?.backend)],
                ["Generation and judging", <span className="mono">{report?.models?.generation ?? quick.data?.models?.generation ?? "–"}</span>],
                ["Solver to beat", <span className="mono">{report?.models?.solver ?? quick.data?.models?.solver ?? "–"}</span>],
                ...Object.entries(d?.keys ?? {}).map(([k, v]): [string, ReactNode] => [k, <StatusBadge status={v}>{v}</StatusBadge>]),
              ]} />
              <p className="small muted">The key is read from <code>.env</code> or the shell environment. Generation and the solver attempts are both billed to it. This page shows whether it is set, never its value.</p>
            </div>
          </section>
        </div>

        <SetupJob pack={packName} ready={report ? report.ok === true : d && !d.available ? false : null} runActive={quick.data?.runs.active[0]} />

        <p className="small muted">
          The repository itself (version, base commit, cells, what the novelty gate searches, the repo-specific prompt
          wording) is on the <Link to="/repo">Repo</Link> page.
        </p>
      </div>
    </>
  );
}
