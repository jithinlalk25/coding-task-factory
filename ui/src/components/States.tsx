import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../lib/api";
import { useApi } from "../lib/useApi";

/** `visible`: show the label above the placeholder lines (for waits longer than a moment). */
export function Loading({ label = "Loading", visible = false }: { label?: string; visible?: boolean }) {
  return (
    <div role="status" aria-live="polite" className="card card-pad stack" style={{ gap: 10 }}>
      <span className={visible ? "small muted" : "visually-hidden"}>{label}…</span>
      <div className="skeleton" style={{ width: "40%" }} />
      <div className="skeleton" style={{ width: "85%" }} />
      <div className="skeleton" style={{ width: "70%" }} />
    </div>
  );
}

export function ErrorState({ error, retry }: { error: Error; retry?: () => void }) {
  const offline = !(error instanceof ApiError);
  return (
    <div role="alert" className="callout fail">
      <p>
        <strong>{offline ? "Can't reach the local server." : "Something went wrong."}</strong>{" "}
        {offline ? <>Is <code>factory ui</code> still running?</> : error.message}
      </p>
      {retry && (
        <button type="button" className="btn btn-sm" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** `level={1}` when the empty state is the whole page (a not-found page needs its own h1). */
export function Empty({ title, children, action, level = 2 }: { title: string; children?: ReactNode; action?: ReactNode; level?: 1 | 2 }) {
  const H = level === 1 ? "h1" : "h2";
  return (
    <div className="card empty">
      <H>{title}</H>
      {children && <div className="muted">{children}</div>}
      {action}
    </div>
  );
}

/** The one empty state for "there is no dataset/ yet", used on every page that reads it. When finished runs already
 *  have tasks, it says how to make the dataset from them and links to them, instead of asking for a new run. */
export function NoDataset({ children }: { children?: ReactNode }) {
  const sources = useApi(() => api.sources(), []);
  const runs = (sources.data ?? []).filter((s) => s.id !== "dataset" && s.tasks > 0);
  if (!sources.data) return <Loading />;
  if (!runs.length) {
    return (
      <Empty title="No dataset yet" action={<Link className="btn btn-primary" to="/runs/new">Start a run</Link>}>
        <p>Start a run to generate tasks.{children ? <> {children}</> : null}</p>
      </Empty>
    );
  }
  return (
    <Empty title="No dataset yet" action={<Link className="btn btn-primary" to={`/tasks?source=${encodeURIComponent(runs[0]!.id)}`}>See the tasks of {runs[0]!.id}</Link>}>
      <p>
        <code>factory export runs/&lt;run&gt; --out dataset</code> gathers finished runs into <code>dataset/</code>.{" "}
        Finished runs with tasks:{" "}
        {runs.map((r, i) => (
          <span key={r.id}>{i > 0 && ", "}<Link to={`/tasks?source=${encodeURIComponent(r.id)}`} className="mono">{r.id}</Link> ({r.tasks})</span>
        ))}.
        {children ? <> {children}</> : null}
      </p>
    </Empty>
  );
}

/** True when a request failed only because the source has no export yet (the server answers 404). */
export function isMissing(error: Error | undefined): boolean {
  return error instanceof ApiError && error.status === 404;
}

/** Render loading / error / content for one request. A 404 counts as "nothing there yet", not an error. */
export function Async<T>({
  state,
  empty,
  children,
}: {
  state: { data: T | undefined; error: Error | undefined; loading: boolean; reload: () => void };
  empty?: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (state.error) {
    if (state.error instanceof ApiError && state.error.status === 404 && empty) return <>{empty}</>;
    return <ErrorState error={state.error} retry={state.reload} />;
  }
  if (state.data === undefined) return <Loading />;
  return <>{children(state.data)}</>;
}
