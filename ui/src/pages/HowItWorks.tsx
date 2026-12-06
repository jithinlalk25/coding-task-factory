import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Icon } from "../components/Icon";
import { EDGE_LABELS, JUMPS, PHASES, phaseOf, STEPS, WHO, type Phase, type Step, type Who } from "../lib/flow";
import { useTitle } from "../lib/useApi";

function WhoTags({ who, compact }: { who: Who[]; compact?: boolean }) {
  return (
    <span className={compact ? "who-dots" : "who-tags"}>
      {who.map((w) => (
        <span key={w} className={`who who-${w}`} title={compact ? WHO[w].label : WHO[w].line}>
          <span className="who-dot" aria-hidden="true" />
          {compact ? <span className="visually-hidden">{WHO[w].label}</span> : WHO[w].label}
        </span>
      ))}
    </span>
  );
}

/** A step's text: one sentence, or short points. */
function Points({ text }: { text: string | string[] }) {
  if (!Array.isArray(text)) return <>{text}</>;
  return <ul className="step-points">{text.map((t) => <li key={t}>{t}</li>)}</ul>;
}

type Box = { x: number; y: number; w: number; h: number };
type Geo = { w: number; h: number; box: Record<string, Box> };

/** One step: the button, then what can happen on it (a repair that stays here, or where a candidate stops). */
function Node({ step, active, onPick, setRef }: {
  step: Step; active: boolean; onPick: (id: string) => void; setRef: (id: string, el: HTMLElement | null) => void;
}) {
  return (
    <li className="vf-row">
      <button type="button" ref={(el) => setRef(step.id, el)} className="vf-node" aria-pressed={active} onClick={() => onPick(step.id)}
        title={step.name}>
        <span className="vf-n">{STEPS.indexOf(step) + 1}</span>
        <span className="vf-name">{step.short}</span>
        <WhoTags who={step.who} compact />
      </button>
      {(step.repair || step.exit) && (
        <span className="vf-notes">
          {step.repair && <span className="vf-note repair"><Icon name="retry" />{step.repair}</span>}
          {step.exit && <span className="vf-note exit"><Icon name="x" />{step.exit}</span>}
        </span>
      )}
    </li>
  );
}

function PhaseGroup({ p, current, onPick, setRef }: {
  p: Phase; current: string; onPick: (id: string) => void; setRef: (id: string, el: HTMLElement | null) => void;
}) {
  // Runs of steps in order; consecutive hard-only steps form one dashed branch box.
  const runs: { hard: boolean; steps: Step[] }[] = [];
  for (const s of p.steps) {
    const last = runs[runs.length - 1];
    if (last && last.hard === !!s.hardOnly) last.steps.push(s);
    else runs.push({ hard: !!s.hardOnly, steps: [s] });
  }
  return (
    <li className={`vf-phase${p.after ? " after" : ""}`}>
      <div className="vf-phase-head"><strong>{p.name}</strong> {p.note}</div>
      {runs.map((r) => {
        const list = (
          <ol className="vf-list">
            {r.steps.map((s) => <Node key={s.id} step={s} active={s.id === current} onPick={onPick} setRef={setRef} />)}
          </ol>
        );
        return r.hard ? (
          <div key={r.steps[0]!.id} className="vf-branch">
            <div className="vf-branch-head">Hard for Haiku only</div>
            {list}
          </div>
        ) : <div key={r.steps[0]!.id}>{list}</div>;
      })}
    </li>
  );
}

/** The lines between the steps, drawn over the measured positions of the buttons. */
function Lines({ geo }: { geo: Geo }) {
  const b = geo.box;
  const out: JSX.Element[] = [];
  // The straight line: each step to the next one. Into Export it is dashed (a separate command, after the run).
  for (let i = 0; i + 1 < STEPS.length; i++) {
    const a = b[STEPS[i]!.id], c = b[STEPS[i + 1]!.id];
    if (!a || !c) continue;
    const x = a.x + a.w / 2, y1 = a.y + a.h, y2 = c.y - 1;
    const after = !!STEPS[i + 1]!.id && phaseOf(STEPS[i + 1]!.id)?.after;
    out.push(<path key={`m${i}`} d={`M${x} ${y1} V${y2}`} className={after ? "vf-line after" : "vf-line"} markerEnd="url(#vf-arrow)" />);
    const label = EDGE_LABELS[STEPS[i]!.id];
    if (label) out.push(<text key={`ml${i}`} x={x + 7} y={(y1 + y2) / 2 + 4} className="vf-label">{label}</text>);
  }
  // Jumps: back to an earlier step or past later ones, in lanes left of the steps. The longest jump takes the outer
  // lane, so a jump nested inside it runs (and is labelled) inside.
  const left = Math.min(...Object.values(b).map((r) => r.x));
  const lanes = [left * 0.16, left * 0.42]; // outer, inner
  const used: { lane: number; y1: number; y2: number }[] = [];
  const mid = (r: Box) => r.y + r.h / 2;
  const span = (j: { from: string; to: string }) => Math.abs(mid(b[j.from] ?? b[j.to]!) - mid(b[j.to] ?? b[j.from]!));
  [...JUMPS].filter((j) => b[j.from] && b[j.to]).sort((p, q) => span(q) - span(p)).forEach((j) => {
    const a = b[j.from]!, c = b[j.to]!;
    const ya = mid(a), yc0 = mid(c);
    const [lo, hi] = [Math.min(ya, yc0), Math.max(ya, yc0)];
    const free = lanes.findIndex((_, k) => !used.some((u) => u.lane === k && u.y1 < hi && lo < u.y2));
    const k = free < 0 ? lanes.length - 1 : free;
    used.push({ lane: k, y1: lo, y2: hi });
    const lx = lanes[k]!;
    const yc = yc0 + (k === 0 ? 4 : -4); // two jumps into one step arrive side by side
    const key = `${j.from}-${j.to}`;
    out.push(<path key={key} d={`M${a.x} ${ya} H${lx} V${yc} H${c.x - 1}`} className="vf-jump" markerEnd="url(#vf-arrow-jump)" />);
    out.push(<text key={`${key}-l`} x={lx + 4} y={ya - 5} className="vf-label jump">{j.label}</text>);
  });
  return (
    <svg className="vf-lines" width={geo.w} height={geo.h} aria-hidden="true">
      <defs>
        <marker id="vf-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0 0L8 4L0 8z" className="vf-head" />
        </marker>
        <marker id="vf-arrow-jump" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0 0L8 4L0 8z" className="vf-head jump" />
        </marker>
      </defs>
      {out}
    </svg>
  );
}

function Diagram({ current, onPick }: { current: string; onPick: (id: string) => void }) {
  const wrap = useRef<HTMLDivElement>(null);
  const nodes = useRef(new Map<string, HTMLElement>());
  const [geo, setGeo] = useState<Geo | null>(null);
  const setRef = useCallback((id: string, el: HTMLElement | null) => {
    if (el) nodes.current.set(id, el);
    else nodes.current.delete(id);
  }, []);

  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const measure = () => {
      const o = el.getBoundingClientRect();
      const box: Record<string, Box> = {};
      nodes.current.forEach((n, id) => {
        const r = n.getBoundingClientRect();
        box[id] = { x: r.left - o.left, y: r.top - o.top, w: r.width, h: r.height };
      });
      setGeo({ w: o.width, h: o.height, box });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  return (
    <div className="vf" ref={wrap}>
      {geo && <Lines geo={geo} />}
      <ol className="vf-phases" aria-label="The engine's steps, in order">
        {PHASES.map((p) => <PhaseGroup key={p.name} p={p} current={current} onPick={onPick} setRef={setRef} />)}
      </ol>
    </div>
  );
}

export function HowItWorksPage() {
  useTitle("How it works");
  const [params, setParams] = useSearchParams();
  const asked = params.get("step");
  const index = Math.max(0, STEPS.findIndex((s) => s.id === asked));
  const step = STEPS[index]!;
  const phase = phaseOf(step.id)!;

  const pick = useCallback((id: string) => setParams({ step: id }, { replace: true }), [setParams]);
  const go = useCallback((delta: number) => {
    const next = STEPS[index + delta];
    if (next) pick(next.id);
  }, [index, pick]);

  // Keep the selected step on screen when the arrow keys move it past the edge of the window.
  useEffect(() => {
    const el = document.querySelector('.vf-node[aria-pressed="true"]');
    const r = el?.getBoundingClientRect();
    if (el && r && (r.top < 60 || r.bottom > window.innerHeight - 60)) el.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [step.id]);

  // Arrow keys step through the flow (for presenting), unless the focus is in a form field.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))) return;
      if (e.key === "ArrowRight") { e.preventDefault(); go(1); }
      if (e.key === "ArrowLeft") { e.preventDefault(); go(-1); }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">How it works</div>
          <h1>From a repo to a certified task</h1>
          <p className="lede">
            A run checks the repo's own tests once, then takes each candidate through the steps below, under the same names
            as on the Run page. Any gate can repair a candidate or stop it, and only a candidate that passes the Harbor check and has no failed check ships (hard or not). After
            the run, a separate export command ships the tasks with their evidence. Click a step, or use <kbd>←</kbd> <kbd>→</kbd>.
          </p>
        </div>
      </div>

      <div className="hiw">
        <section className="card" aria-labelledby="h-flow">
          <div className="card-head wrap-head">
            <h2 id="h-flow">The engine, step by step</h2>
            <ul className="who-legend" aria-label="Who does each step">
              {(Object.keys(WHO) as Who[]).map((w) => (
                <li key={w} className={`who who-${w}`} title={WHO[w].line}><span className="who-dot" aria-hidden="true" />{WHO[w].label}</li>
              ))}
            </ul>
          </div>
          <div className="card-body">
            <Diagram current={step.id} onPick={pick} />
            <ul className="vf-legend" aria-label="Paths in the diagram">
              <li><span className="vf-key line" aria-hidden="true" />next step</li>
              <li><span className="vf-key jump" aria-hidden="true" />another path (labelled)</li>
              <li><span className="vf-note repair"><Icon name="retry" />repair</span> stays on the step</li>
              <li><span className="vf-note exit"><Icon name="x" />stop</span> the candidate ends here</li>
            </ul>
          </div>
        </section>

        <section className="card step-card" aria-labelledby="h-step" aria-live="polite">
          <div className="card-head wrap-head">
            <div>
              <div className="eyebrow">
                Step {index + 1} of {STEPS.length} · {phase.name}, {phase.note}{step.hardOnly ? " · hard for Haiku only" : ""}{step.only ? `, ${step.only}` : ""}
              </div>
              <h2 id="h-step">{step.short}{step.name !== step.short && <span className="h-sub"> · {step.name}</span>}</h2>
              <WhoTags who={step.who} />
            </div>
          </div>
          <div className="card-body">
            <dl className="step-defs">
              <div><dt>What happens</dt><dd><Points text={step.what} /></dd></div>
              {step.why && <div><dt>Why</dt><dd>{step.why}</dd></div>}
              {step.onFail && <div><dt>If it fails</dt><dd><Points text={step.onFail} /></dd></div>}
              {step.evidence && <div><dt>Evidence</dt><dd className="mono small">{step.evidence}</dd></div>}
            </dl>
          </div>
        </section>
      </div>
    </>
  );
}
