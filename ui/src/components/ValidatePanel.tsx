import { useEffect, useState } from "react";
import { api, ApiError, type FactoryEvent, type Job } from "../lib/api";
import { readable, str, when } from "../lib/format";
import { Icon } from "./Icon";
import { StatusBadge } from "./Status";

const CHECKS: { key: string; label: string; line: string }[] = [
  { key: "structure", label: "Structure", line: "Files, metadata, no AI tells or secrets" },
  { key: "lint", label: "Harbor lint", line: "Harbor's own task checks" },
  { key: "oracle", label: "Oracle", line: "Reference solution must score 1.0" },
  { key: "nop", label: "Nop", line: "Empty solution must score 0.0" },
];

/** "Validate now": runs `factory validate` on this package and follows its check events live. */
export function ValidatePanel({ source, instanceId }: { source: string; instanceId: string }) {
  const [job, setJob] = useState<Job>();
  const [checks, setChecks] = useState<Record<string, { status: string; detail: string | null }>>({});
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  // Pick up the latest validation of this task (for example after a page refresh). The job list has no result,
  // so read the job itself.
  useEffect(() => {
    let off = false;
    api.jobs("validate").then((jobs) => {
      const mine = jobs.find((j) => j.instance_id === instanceId && j.source === source);
      if (!off && mine) {
        setJob(mine);
        api.job(mine.id).then((full) => !off && setJob(full), () => undefined);
      }
    }, () => undefined);
    return () => {
      off = true;
    };
  }, [source, instanceId]);

  useEffect(() => {
    if (!job) return;
    setChecks({});
    const apply = (ev: FactoryEvent) => {
      if (ev.type !== "check") return;
      const key = str(ev.check);
      if (!key) return;
      setChecks((c) => ({ ...c, [key]: { status: str(ev.status) ?? "started", detail: str(ev.detail) } }));
    };
    const es = new EventSource(api.jobStreamUrl(job.id, 0));
    es.addEventListener("event", (m) => {
      try {
        apply(JSON.parse((m as MessageEvent<string>).data) as FactoryEvent);
      } catch {
        /* skip */
      }
    });
    es.addEventListener("end", () => {
      es.close();
      api.job(job.id).then(setJob, () => undefined);
    });
    return () => es.close();
    // Re-subscribe only when the job id changes.
  }, [job?.id]);

  const start = async () => {
    setBusy(true);
    setError(undefined);
    try {
      setJob(await api.validate(source, instanceId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not reach the local server.");
    } finally {
      setBusy(false);
    }
  };

  const running = job?.running ?? false;
  const result = job?.result;
  const verdict = !running && result && typeof result.valid === "number" && typeof result.total === "number"
    ? (result.valid === result.total ? "valid" : "not valid") : null;
  return (
    <section className="card" aria-labelledby="h-validate">
      <div className="card-head">
        <div>
          <h2 id="h-validate">Validate now</h2>
          <p>Runs <code>factory validate</code>: structure, Harbor lint, oracle and nop, on this machine.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={start} disabled={busy || running}>
          <Icon name={running ? "spinner" : "play"} className={running ? "spin" : undefined} />
          {running ? "Validating…" : job ? "Validate again" : "Validate now"}
        </button>
      </div>
      <div className="card-body">
        {error && <p className="callout fail" role="alert">{error}</p>}
        {!job && (
          <p className="small muted" style={{ margin: "0 0 8px" }}>
            The matrix beside this comes from the shipped evidence. This repeats the check on this machine.
          </p>
        )}
        <ul className="gate-list" aria-live="polite" aria-busy={running}>
          {CHECKS.map((c) => {
            const st = checks[c.key];
            return (
              <li key={c.key}>
                {st ? <StatusBadge status={st.status} /> : <StatusBadge status={running ? "pending" : "missing"}>{running ? undefined : "Not run here"}</StatusBadge>}
                <span>{c.label}</span>
                <span className="muted">{st?.detail ? readable(st.detail) : c.line}</span>
              </li>
            );
          })}
        </ul>
        {job && (
          <p className="row small muted" style={{ marginTop: 10 }}>
            {verdict && <StatusBadge status={verdict === "valid" ? "pass" : "fail"}>{verdict === "valid" ? "Valid" : "Not valid"}</StatusBadge>}
            <span>
              Job <span className="mono">{job.id}</span> started {when(job.started_at)}
              {!running && job.exit_code !== null ? ` · exit code ${job.exit_code}` : ""}
              {verdict ? ` · Harbor ${String(result?.harbor ?? "?")}, ${String(result?.secs ?? "?")} s` : ""}
            </span>
          </p>
        )}
        {job && !running && job.log_tail && Object.keys(checks).length === 0 && (
          <details style={{ marginTop: 8 }}>
            <summary className="small" style={{ cursor: "pointer" }}>Command output</summary>
            <pre className="block" style={{ marginTop: 6 }}>{job.log_tail}</pre>
          </details>
        )}
        <p className="small muted" style={{ marginTop: 10 }}>Needs Docker. Takes about a minute with the image built (a few minutes if Harbor builds it first): the gold runs three times, the empty solution once.</p>
      </div>
    </section>
  );
}
