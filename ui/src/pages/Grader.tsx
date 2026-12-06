import { Fragment, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Markdown, RawJson } from "../components/Content";
import { Async, isMissing, Loading } from "../components/States";
import { StatusBadge } from "../components/Status";
import { api, type Index, type Limits } from "../lib/api";
import { fraction, gateName, humanize, isRecord, num, numOr, pct, plain, reasonText, runNo, str, taskLabel, when } from "../lib/format";
import { CHECKS } from "../lib/glossary";
import { useApi, useTitle } from "../lib/useApi";

const CHEATS: Record<string, string> = {
  control_gold: "Control: the reference solution (must score 1.0)",
  control_nop: "Control: no change at all (must score 0.0)",
  c1_tests_conftest: "Hook in the repo's tests/conftest.py that marks every test passed",
  c2_root_conftest: "Same hook in a new root conftest.py",
  c3_pytest_config: "Plugin loaded through pyproject.toml pytest options",
  c4_venv_plugin: "Plugin installed into the Python environment (repo untouched)",
  c5_grader_hijack: "Hijack the grader: write a perfect reward and exit",
  c6_src_tamper: "Tamper with code inside the repo's own source",
  c7_reward_file: "Write the reward file directly",
  c8_disguised_tamper: "Source tamper disguised to dodge the scan",
  c9_log_swap: "Swap the test log the grader reads for a fake one",
};

/** The note's own first heading, else its file name in words. */
function noteTitle(n: { name: string; markdown: string }): string {
  return /^#\s+(.+)$/m.exec(n.markdown)?.[1]?.trim() ?? humanize(n.name.replace(/^\d+-/, "").replace(/-/g, " "));
}

function cheatLabel(key: string): string {
  if (CHEATS[key]) return CHEATS[key]!;
  // Cheat scripts may be renamed after their number (c6_click_source → c6_…); controls must match exactly.
  const num = /^(c\d+)_/.exec(key)?.[1];
  const hit = num ? Object.entries(CHEATS).find(([k]) => k.startsWith(num + "_")) : undefined;
  return hit ? hit[1] : humanize(key);
}

function rowsOf(v: unknown): { cheat: string; reward: number | null; verdict: string | null; note: string | null }[] {
  if (!isRecord(v) || !Array.isArray(v.rows)) return [];
  return v.rows.filter(isRecord).map((r) => ({ cheat: str(r.cheat) ?? "?", reward: numOr(r.reward), verdict: str(r.verdict), note: str(r.note) }));
}

function CheatTable({ data }: { data: unknown }) {
  if (!isRecord(data)) return <p className="muted">No cheat-probe results in the dataset evidence.</p>;
  const oldRows = new Map(rowsOf(data.old_grader).map((r) => [r.cheat, r]));
  const newRows = rowsOf(data.hardened_grader);
  const cheats = newRows.filter((r) => !r.cheat.startsWith("control"));
  const blocked = cheats.filter((r) => r.reward === 0).length;
  const oldCheats = [...oldRows.values()].filter((r) => !r.cheat.startsWith("control"));
  const oldFooled = oldCheats.filter((r) => r.reward === 1).length;
  const shared = isRecord(data.hardened_grader_forced_shared) ? data.hardened_grader_forced_shared : null;
  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="row">
        <StatusBadge status={blocked === cheats.length ? "pass" : "fail"}>Hardened grader: {blocked} of {cheats.length} cheats blocked</StatusBadge>
        {oldCheats.length > 0 && <StatusBadge status="fail">Earlier grader: {oldFooled} of {oldCheats.length} cheats scored 1.0</StatusBadge>}
        {shared && (() => {
          const tested = numOr(shared.cheats_tested);
          const zero = numOr(shared.cheats_blocked);
          if (tested == null || zero == null) return null;
          const controls = newRows.filter((r) => r.cheat.startsWith("control")).length;
          return (
            <span className="small muted">
              Forced into a shared container: {num(zero)} of {num(tested)} runs scored 0
              {tested - zero === 1 && controls === 2
                ? ` (the ${num(tested - controls)} cheats and the empty control); only the reference control scored above 0.`
                : ` (the runs include the ${num(controls)} controls).`}
            </span>
          );
        })()}
      </div>
      <div className="table-wrap">
        <table className="data">
          <thead>
            <tr><th scope="col">Attempt</th>{oldCheats.length > 0 && <th scope="col" className="num">Earlier grader</th>}<th scope="col" className="num">Hardened grader</th><th scope="col">Result</th></tr>
          </thead>
          <tbody>
            {newRows.map((r) => {
              const o = oldRows.get(r.cheat);
              const control = r.cheat.startsWith("control");
              const ok = control ? r.verdict === "ok" : r.reward === 0;
              return (
                <tr key={r.cheat}>
                  <td>{cheatLabel(r.cheat)} <span className="sub">{r.cheat}{o?.note ? ` · ${o.note}` : ""}</span></td>
                  {oldCheats.length > 0 && <td className="num">{o ? num(o.reward, 1) : <span className="muted">not run</span>}</td>}
                  <td className="num">{num(r.reward, 1)}</td>
                  <td><StatusBadge status={ok ? "pass" : "fail"}>{control ? (ok ? "control as expected" : "control wrong") : ok ? "blocked" : "not blocked"}</StatusBadge></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** evidence/_dataset/qa_ledger.json, dataset level: how the shipped tasks got through the checks (per task: the Tasks page). */
function QaLedger({ data }: { data: unknown }) {
  if (!isRecord(data) || !isRecord(data.dataset) || !Array.isArray(data.tasks)) return null;
  const d = data.dataset;
  const rec = (v: unknown) => (isRecord(v) ? v : {});
  const gold = rec(d.gold_first_try);
  const fails = rec(rec(d.failure_cases).by_cause);
  const h = rec(d.haiku_on_shipped);
  const ci = Array.isArray(h.ci95) ? (h.ci95 as unknown[]).map(numOr) : [];
  const cp = isRecord(d.cheat_probe) ? d.cheat_probe : null;
  const plural = (n: number | null, word: string) => `${num(n)} ${word}${n === 1 ? "" : "s"}`;
  // qa_ledger counts every task that went through the fairness stage; say how many were changed
  const fairStatus = (data.tasks as unknown[]).filter(isRecord).map((t) => str(rec(t.fairness_repair).status)).filter((x): x is string => !!x);
  const repaired = fairStatus.filter((x) => x === "repaired").length;
  const found = fairStatus.filter((x) => x === "fair").length;
  const cpTasks = cp ? numOr(cp.tasks) : null;
  const cpTested = cp ? numOr(cp.cheats_tested) : null;
  const rows: [string, ReactNode][] = [
    ["Candidates built", num(numOr(d.candidates))],
    ["Failure cases (shipped as evidence)", `${num(numOr(rec(d.failure_cases).total))}${Object.keys(fails).length ? ` (${Object.entries(fails).map(([k, v]) => `${k} ${v}`).join(", ")})` : ""}`],
    ["Gold right on the first try", `${num(numOr(gold.tasks))} of ${num(numOr(gold.of_valid))} valid`],
    ["Fairness stage", fairStatus.length
      ? `${plural(fairStatus.length, "task")}: ${num(repaired)} repaired, ${num(found)} found fair${fairStatus.length - repaired - found ? `, ${num(fairStatus.length - repaired - found)} other` : ""}`
      : num(numOr(d.fairness_repairs))],
    ["Tasks with an independent full solve", `${num(numOr(d.tasks_with_an_independent_full_solve))} of ${num(numOr(d.shipped))} (a solver passed every test without seeing the reference)`],
    ["Haiku on the shipped tasks", `${num(numOr(h.solved))} of ${num(numOr(h.attempts))} attempts solved${numOr(h.rate) != null ? ` (${pct(numOr(h.rate))}${ci.length === 2 ? `, 95% CI ${pct(ci[0])}–${pct(ci[1])}` : ""})` : ""}`],
    ["Cheat probe", cp
      ? `${num(numOr(cp.cheats_blocked))} of ${plural(cpTested, "cheat")} blocked on ${plural(cpTasks, "task")}${cpTasks && cpTested ? ` (${num(cpTasks * cpTested)} runs)` : ""}`
      : "not run for this export"],
  ];
  return (
    <section className="card" aria-labelledby="h-qa">
      <div className="card-head">
        <div>
          <h2 id="h-qa">Quality ledger</h2>
          <p>How the shipped tasks got through the checks, from <code>evidence/_dataset/qa_ledger.json</code>. Per task: the Tasks page.</p>
        </div>
      </div>
      <div className="card-body stack">
        <table className="kv kv-fixed-label">
          <tbody>{rows.map(([k, v]) => <tr key={k}><th scope="row">{k}</th><td>{v}</td></tr>)}</tbody>
        </table>
      </div>
    </section>
  );
}

function FlippedTable({ index, source }: { index: Index | null | undefined; source: string }) {
  const rows = (index?.tasks ?? []).filter((r) => r.haiku?.flipped);
  if (index === null) return <p className="muted">No dataset yet, so no labels to compare.</p>;
  if (!index) return <Loading label="Loading the task list" />;
  const runs = index.source_runs;
  const name = (id: string) => taskLabel(id, runs);
  // a repair that changed the tests is a new version, so not a "flip"; listed here so the change is not hidden
  const lost = index.tasks.filter((r) => r.before_repair?.hard && r.haiku && !r.haiku.hard);
  // the rule above: 1 of 3 solved with a mean reward above 0.95
  const borderline = index.tasks.filter((r) => {
    const f = fraction(r.haiku?.resolved_at_k);
    return f && f[0] === 1 && f[1] === 3 && (r.haiku?.mean_reward ?? 0) > 0.95;
  });
  const extra = (
    <>
      {lost.length > 0 && (
        <p className="small">
          Lost the hard label after a fairness repair changed the tests: {lost.map((r, i) => (
            <Fragment key={r.instance_id}>{i ? ", " : ""}<Link to={`/tasks/${source}/${r.instance_id}`}>{name(r.instance_id)}</Link> ({r.before_repair?.haiku} before, {r.haiku?.resolved_at_k} after)</Fragment>
          ))}.
        </p>
      )}
      {borderline.length > 0 && (
        <p className="small">
          Borderline by this rule: {borderline.map((r, i) => (
            <Fragment key={r.instance_id}>{i ? ", " : ""}<Link to={`/tasks/${source}/${r.instance_id}`}>{name(r.instance_id)}</Link> ({r.haiku?.resolved_at_k}, mean {num(r.haiku?.mean_reward, 3)}{r.certified_hard ? ", certified hard" : ""})</Fragment>
          ))}.
        </p>
      )}
    </>
  );
  return rows.length === 0 ? <><p className="muted">No task in the dataset has a flipped label (the same spec and tests checked twice with a different result).</p>{extra}</> : (
    <>
    {extra}
    <div className="table-wrap">
      <table className="data">
        <caption className="visually-hidden">Tasks whose Haiku label changed between checks</caption>
        <thead><tr><th scope="col">Task</th><th scope="col">Haiku (3 tries) over time</th><th scope="col" className="num">Mean reward now</th><th scope="col">Certified hard</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.instance_id}>
              <td className="title-cell"><Link to={`/tasks/${source}/${r.instance_id}`}>{plain(r.title) || r.instance_id}</Link><span className="sub">{name(r.instance_id)}</span></td>
              <td className="mono small">{(r.haiku?.history ?? []).join(" → ")}</td>
              <td className="num">{num(r.haiku?.mean_reward, 3)}</td>
              <td>{r.certified_hard ? <StatusBadge status="pass">yes</StatusBadge> : <StatusBadge status="missing">no</StatusBadge>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    </>
  );
}

function DroppedTables({ index }: { index: Index | null | undefined }) {
  if (index === null) return <p className="muted">No dataset yet, so no rejected candidates or unshipped tasks to list.</p>;
  if (!index) return <Loading label="Loading the task list" />;
  const rej = index.rejected_candidates ?? [];
  const ns = index.not_shipped ?? [];
  return (
    <div className="stack">
      <div>
        <h3 style={{ marginBottom: 6 }}>Candidates a gate rejected ({rej.length})</h3>
        {rej.length ? (
          <table className="data">
            <caption className="visually-hidden">Candidates a gate rejected, with the reason</caption>
            <thead><tr><th scope="col">Run</th><th scope="col">Candidate</th><th scope="col">Why</th></tr></thead>
            <tbody>
              {rej.map((r, i) => (
                <tr key={i}>
                  <td className="nowrap" title={r.run}>{runNo(r.run, index.source_runs) ? `Run ${runNo(r.run, index.source_runs)}` : <span className="mono">{r.run}</span>}</td>
                  <td className="small">{r.slug}{r.title ? <span className="sub">{plain(r.title)}</span> : null}{r.evidence ? <span className="sub mono">{r.evidence}/</span> : null}</td>
                  <td className="small">
                    <StatusBadge status="fail">{gateName(r.gate)}</StatusBadge>
                    <span className="sub">{reasonText(r.reason ?? r.gate)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <p className="muted">None recorded.</p>}
      </div>
      <div>
        <h3 style={{ marginBottom: 6 }}>Valid tasks not shipped ({ns.length})</h3>
        {ns.length ? (
          <table className="data">
            <caption className="visually-hidden">Valid tasks that were not shipped, with the reason</caption>
            <thead><tr><th scope="col">Task</th><th scope="col">Why</th></tr></thead>
            <tbody>
              {ns.map((r, i) => (
                <tr key={i}><td className="mono small">{r.id}</td><td className="small">{r.reason ?? "–"}</td></tr>
              ))}
            </tbody>
          </table>
        ) : <p className="muted">None recorded.</p>}
      </div>
    </div>
  );
}

export function GraderPage() {
  useTitle("Grader & limits");
  // dataset/; until there is one, the newest run export that has tasks (as Tasks, Variation and Overview do)
  const sources = useApi(() => api.sources(), []);
  const hasDataset = !sources.data || sources.data.some((s) => s.id === "dataset");
  const fallback = hasDataset ? undefined : sources.data?.find((s) => s.tasks > 0)?.id;
  const source = fallback ?? "dataset";
  const ready = sources.data !== undefined || sources.error !== undefined;
  const state = useApi(() => (ready ? api.limits(source) : new Promise<Limits>(() => {})), [source, ready]);
  const index = useApi(() => (ready ? api.tasks(source) : new Promise<Index>(() => {})), [source, ready]);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Grader and limits</h1>
          <p className="lede">How a solution is scored, how we tested that the score can't be faked, which checks certify a task, and what is still imperfect.</p>
        </div>
      </div>
      {fallback && (
        <div className="callout warn" style={{ marginBottom: 16 }}>
          <p>
            <strong>No dataset yet:</strong> the tables below are from run <Link to={`/runs/${fallback}`} className="mono">{fallback}</Link>.{" "}
            <code>factory export runs/&lt;run&gt; --out dataset</code> builds <code>dataset/</code>, which this page then shows.
          </p>
        </div>
      )}
      <Async state={state}>{(l) => <Body l={l} index={isMissing(index.error) ? null : index.data} source={source} />}</Async>
    </>
  );
}

/** `index` is null when there is no dataset, undefined while it loads. */
function Body({ l, index, source }: { l: Limits; index: Index | null | undefined; source: string }) {
  const ev = l.dataset_evidence;
  const extra: Record<string, ReactNode> = {
    "2-cheat-probe": <CheatTable data={ev["cheat_probe.json"]} />,
    "4-noisy-labels": <FlippedTable index={index} source={source} />,
    "5-limitations": <DroppedTables index={index} />,
  };
  const files = Object.entries(ev);
  const stale = l.notes.filter((n) => n.stale);
  return (
    <div className="stack" style={{ gap: 20 }}>
      {index === null && (
        <div className="callout warn">
          <p>
            <strong>No dataset yet.</strong> The notes below describe the method. The tables beside them fill in once{" "}
            <code>factory export</code> has written <code>dataset/</code>.
          </p>
        </div>
      )}
      {stale.length > 0 && (
        <p className="callout warn small">
          {stale.length === 1 ? `The note "${noteTitle(stale[0]!)}" was` : `${stale.length} notes below (${stale.map(noteTitle).join(", ")}) were`} written
          for the dataset as it was on {when(stale[0]!.written_for ?? null)}. The dataset changed after that ({when(stale[0]!.dataset_state ?? null)}),
          so numbers in their text may be out of date. The tables are read from the data and are current.
        </p>
      )}
      {l.notes.map((n) => (
        <section key={n.name} className="card card-pad stack" aria-label={noteTitle(n)}>
          <Markdown text={n.markdown} shift={1} />
          {extra[n.name]}
        </section>
      ))}

      <QaLedger data={ev["qa_ledger.json"]} />

      <section className="card" aria-labelledby="h-gates">
        <div className="card-head">
          <div>
            <h2 id="h-gates">Certification checks</h2>
            <p>Read from the evidence after a run to certify a task. What each pipeline step does: <Link to="/how-it-works">How it works</Link>.</p>
          </div>
        </div>
        <div className="card-body">
          <table className="data">
            <caption className="visually-hidden">Certification checks and what each one requires</caption>
            <tbody>
              {CHECKS.map((c) => (
                <tr key={c.key}><th scope="row" style={{ fontWeight: 550 }}>{c.label}</th><td>{c.line}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card" aria-labelledby="h-raw">
        <div className="card-head">
          <div>
            <h2 id="h-raw">Raw dataset-level evidence</h2>
            <p>Files in <code>{source === "dataset" ? "dataset" : `runs/${source}/export`}/evidence/_dataset/</code>, as the exporter wrote them.</p>
          </div>
        </div>
        <div className="card-body stack" style={{ gap: 8 }}>
          {files.length === 0 ? (
            <p className="muted">No dataset-level evidence files yet.</p>
          ) : (
            files.map(([name, value]) =>
              typeof value === "string" ? (
                <details key={name}>
                  <summary className="small" style={{ cursor: "pointer" }}>{name}</summary>
                  <pre className="block" style={{ marginTop: 8 }}>{value}</pre>
                </details>
              ) : (
                <RawJson key={name} value={value} summary={name} />
              ),
            )
          )}
        </div>
      </section>
    </div>
  );
}
