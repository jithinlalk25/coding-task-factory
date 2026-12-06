import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { KV } from "../components/Content";
import { Icon } from "../components/Icon";
import { Async, Empty } from "../components/States";
import { api, type Pack } from "../lib/api";
import { num, str } from "../lib/format";
import { useApi, useTitle } from "../lib/useApi";

const LANGUAGE: Record<string, string> = { python_pytest: "Python, tests run with pytest" };

/** What each prompt variable is for, so the list reads as "the wording a new repo would change". */
const PROMPT_VAR_LINE: Record<string, string> = {
  system_role: "Who the model plays in every call",
  surfaces_example: "Examples of where a feature can show up",
  hazard_categories_text: "The kinds of interaction a plan must cover",
  deterministic_hint: "How tests stay deterministic",
  integration_example: "An example of an existing integration point",
  dedupe_duplicate_examples: "Examples of two ideas that count as the same capability",
  dedupe_distinct_example: "An example of two ideas that are different",
  probe_interactions: "What the fairness probes should exercise",
  probe_imports: "Imports a probe script may use",
  test_style: "Test helpers and style",
  unchanged_surfaces: "What \"behaves as today\" means for this repo",
  tests_api_rule: "How tests drive the repo",
  deprecated_example: "A deprecated API to avoid",
  existing_ref_example: "How a spec may refer to existing behaviour",
  tests_imports: "Imports a test file may use",
  declined_ideas: "Ideas the maintainers turned down: the planner must not design them",
};

/** Text from the pack file with `backtick` spans shown as code. */
function inlineCode(text: string): ReactNode {
  return text.split(/`([^`]+)`/).map((part, i) => (i % 2 ? <code key={i}>{part}</code> : part));
}

function list(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
}

function mono(v: unknown): ReactNode {
  const s = str(v);
  return s ? <span className="mono">{s}</span> : "–";
}

export function RepoPage() {
  useTitle("Repo");
  const pack = useApi(() => api.defaultPack(), []);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Repo</h1>
          <p className="lede">
            The repository the factory turns into tasks. Everything specific to it lives in one file, the repo pack; the
            pipeline itself is repo-agnostic, so pointing it at another Python repo tested with pytest means writing another
            pack, not changing code.
          </p>
        </div>
        {pack.data && str(pack.data.repo.slug) && str(pack.data.repo.base_commit) && (
          <a className="btn" href={`https://github.com/${str(pack.data.repo.slug)}/tree/${str(pack.data.repo.base_commit)}`} target="_blank" rel="noreferrer">
            <Icon name="external" />View on GitHub at the base commit
          </a>
        )}
      </div>
      <Async state={pack} empty={<Empty title="No repo pack"><p>No <code>packs/&lt;name&gt;/pack.toml</code> was found.</p></Empty>}>
        {(p) => <Body p={p} />}
      </Async>
    </>
  );
}

function Body({ p }: { p: Pack }) {
  const r = p.repo;
  const env = p.environment;
  const nov = p.novelty ?? {};
  const frozen = p.frozen ?? {};
  const plan = p.plan ?? {};
  const vars = Object.entries(p.prompt_vars ?? {}).filter(([, v]) => typeof v === "string") as [string, string][];
  const baseMin = typeof env.base_min_passed === "number" ? env.base_min_passed : null;
  return (
    <div className="stack" style={{ gap: 20 }}>
      <section className="card" aria-labelledby="h-repo">
        <div className="card-head"><h2 id="h-repo">Repository</h2></div>
        <div className="card-body">
          <KV rows={[
            ["Name", str(r.display_name) ?? p.name],
            ["Repository", mono(r.slug)],
            ["Version", str(r.version) ?? "–"],
            ["Base commit", <span className="mono" style={{ overflowWrap: "anywhere" }}>{str(r.base_commit) ?? "–"}</span>],
            ["Licence", str(r.license) ?? "–"],
            ["Language", LANGUAGE[str(r.language) ?? ""] ?? str(r.language) ?? "–"],
            ["Source folder", mono(r.source_dir)],
            ["Test folder", mono(r.test_dir)],
            ["Base health", baseMin != null ? `at least ${num(baseMin)} of the repo's own tests must pass before a run starts` : "–"],
            ["Task folder names", str(r.instance_prefix) ? <><span className="mono">{str(r.instance_prefix)}-&lt;run&gt;-&lt;nn&gt;-&lt;slug&gt;</span></> : "–"],
          ]} />
        </div>
      </section>

      <section className="card" aria-labelledby="h-cells">
        <div className="card-head">
          <div>
            <h2 id="h-cells">Cells</h2>
            <p>
              A <strong>cell</strong> is one area of the repo that spans 3–4 source files, for example value handling, help
              text and shell completion. Every task is given one cell, and its feature must work consistently across those
              files, so it can't be solved by editing a single place. A run cycles through the cells, so tasks spread over
              the code base. How the shipped tasks spread over the cells: <Link to="/variation">Variation</Link>.
            </p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data">
            <caption className="visually-hidden">Cells of the repo pack</caption>
            <thead>
              <tr>
                <th scope="col">Cell</th>
                <th scope="col">What a feature here must cut across</th>
                <th scope="col">Files</th>
              </tr>
            </thead>
            <tbody>
              {p.cells.map((c) => (
                <tr key={c.name}>
                  <td className="mono">{c.name}</td>
                  <td>{c.description ?? "–"}</td>
                  <td><div className="row" style={{ gap: 4 }}>{c.files.map((f) => <span key={f} className="tag">{f}</span>)}</div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {(p.blocks ?? []).length > 0 && (
        <section className="card" aria-labelledby="h-blocks">
          <div className="card-head">
            <div>
              <h2 id="h-blocks">Building blocks</h2>
              <p>The one main mechanism a feature is built around. Each plan names one. While its cell still has an unused block, a block an earlier task already uses triggers one re-plan; after that, repeats are allowed.</p>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data">
              <caption className="visually-hidden">Building blocks of the repo pack</caption>
              <thead><tr><th scope="col">Block</th><th scope="col">What it covers</th><th scope="col">Only in cells</th></tr></thead>
              <tbody>
                {(p.blocks ?? []).map((b) => (
                  <tr key={b.name}>
                    <td className="mono">{b.name}</td>
                    <td>{b.description ?? "–"}</td>
                    <td className="mono small">{b.cells?.length ? b.cells.join(", ") : <span className="muted">any</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="grid cols-2" style={{ alignItems: "start" }}>
        <section className="card" aria-labelledby="h-novelty">
          <div className="card-head">
            <div>
              <h2 id="h-novelty">Where the novelty gate looks</h2>
              <p>A planned feature must not already exist upstream.</p>
            </div>
          </div>
          <div className="card-body">
            <KV rows={[
              ["Upstream main branch", mono(nov.main_url)],
              ["Unreleased changes", str(nov.changes_file) ? <>everything above <span className="mono">{str(nov.changes_heading) ?? "?"}</span> in <span className="mono">{str(nov.changes_file)}</span></> : "–"],
              ["Code searched for new names", list(nov.paths).length ? <span className="mono">{list(nov.paths).join(", ")}</span> : "–"],
              ["Docs compared", list(nov.docs_globs).length ? <span className="mono">{list(nov.docs_globs).join(", ")}</span> : "–"],
              ["Issue and PR titles", str(nov.issues_cache) ? "upstream's open and closed issues and pull requests" : "–"],
            ]} />
          </div>
        </section>
        <section className="card" aria-labelledby="h-frozen">
          <div className="card-head">
            <div>
              <h2 id="h-frozen">Planner rules</h2>
              <p>Given to the planner with every plan: what a feature must not break (new behaviour stays opt-in where the repo's own tests check exact output), and the kinds of interaction it must cover.</p>
            </div>
          </div>
          <div className="card-body stack" style={{ gap: 10 }}>
            {list(frozen.notes).length > 0 && (
              <ul style={{ margin: 0, paddingLeft: 18 }}>{list(frozen.notes).map((n) => <li key={n}>{inlineCode(n)}</li>)}</ul>
            )}
            {str(plan.constraints_note) && <p className="small"><strong>Also:</strong> {inlineCode(str(plan.constraints_note)!)}</p>}
            {list(plan.hazard_categories).length > 0 && (
              <>
                <h3>Interaction kinds a plan must cover (3 per candidate, rotated)</h3>
                <ul style={{ margin: 0, paddingLeft: 18 }}>{list(plan.hazard_categories).map((h) => <li key={h}>{inlineCode(h)}</li>)}</ul>
              </>
            )}
          </div>
        </section>
      </div>

      {vars.length > 0 && (
        <section className="card" aria-labelledby="h-vars">
          <details className="card-body">
            <summary style={{ cursor: "pointer" }}>
              <h2 id="h-vars" style={{ display: "inline" }}>Repo-specific wording in the prompts</h2>{" "}
              <span className="small muted">{vars.length} values fill the shared prompts for {str(r.display_name) ?? p.name}</span>
            </summary>
            <p className="small muted" style={{ marginTop: 10 }}>The prompts are shared by every repo; these values fill their <code>{"{{name}}"}</code> slots for this one.</p>
            <dl className="defs wide">
              {vars.map(([k, v]) => (
                <div key={k}>
                  <dt>
                    {PROMPT_VAR_LINE[k] ?? k}
                    <span className="mono small muted" style={{ display: "block", fontWeight: 400, overflowWrap: "anywhere" }}>{k}</span>
                  </dt>
                  <dd style={{ whiteSpace: "pre-wrap" }}>{v}</dd>
                </div>
              ))}
            </dl>
          </details>
        </section>
      )}

      {p.raw && (
        <section className="card" aria-labelledby="h-raw">
          <details className="card-body">
            <summary style={{ cursor: "pointer" }}><h2 id="h-raw" style={{ display: "inline" }}>The pack file</h2> <span className="mono small muted">{p.path}</span></summary>
            <pre className="block" style={{ marginTop: 10 }}>{p.raw}</pre>
          </details>
        </section>
      )}
    </div>
  );
}
