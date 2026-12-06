import { useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { renderMarkdown } from "../lib/markdown";

export function Markdown({ text, className = "prose", shift = 0 }: { text: string; className?: string; shift?: number }) {
  const html = useMemo(() => renderMarkdown(text, shift), [text, shift]);
  // Sanitized by DOMPurify in renderMarkdown.
  return <div className={className} dangerouslySetInnerHTML={{ __html: html }} />;
}

export function Stat({ label, value, unit, note }: { label: string; value: ReactNode; unit?: string; note?: ReactNode }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">
        {value}
        {unit && <small>{unit}</small>}
      </div>
      {note && <div className="stat-note">{note}</div>}
    </div>
  );
}

export interface TabDef { id: string; label: ReactNode; render: () => ReactNode }

/** WAI-ARIA tabs: arrow keys move between tabs, only the active panel is rendered. `initial` and `onChange` let a
 *  page keep the open tab in its URL. */
export function Tabs({ tabs, label, initial, onChange }: { tabs: TabDef[]; label: string; initial?: string | null; onChange?: (id: string) => void }) {
  const [active, setActiveState] = useState(initial ?? tabs[0]?.id);
  const setActive = (id: string) => {
    setActiveState(id);
    onChange?.(id);
  };
  const base = useId();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const current = tabs.find((t) => t.id === active) ?? tabs[0];
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const i = tabs.findIndex((t) => t.id === current?.id);
    let next = -1;
    if (e.key === "ArrowRight") next = (i + 1) % tabs.length;
    else if (e.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = tabs.length - 1;
    if (next < 0) return;
    e.preventDefault();
    const id = tabs[next]!.id;
    setActive(id);
    refs.current[id]?.focus();
  };
  return (
    <div>
      <div role="tablist" aria-label={label} className="tabs" onKeyDown={onKey}>
        {tabs.map((t) => (
          <button
            key={t.id}
            ref={(el) => {
              refs.current[t.id] = el;
            }}
            role="tab"
            type="button"
            id={`${base}-tab-${t.id}`}
            aria-selected={t.id === current?.id}
            aria-controls={`${base}-panel-${t.id}`}
            tabIndex={t.id === current?.id ? 0 : -1}
            onClick={() => setActive(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      {current && (
        <div role="tabpanel" id={`${base}-panel-${current.id}`} aria-labelledby={`${base}-tab-${current.id}`} className="tabpanel" tabIndex={0}>
          {current.render()}
        </div>
      )}
    </div>
  );
}

export function Seg<T extends string | number>({ options, value, onChange, label }: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div className="segctl" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={String(o.value)} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function KV({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <table className="kv">
      <tbody>
        {rows.map(([k, v]) => (
          <tr key={k}>
            <th scope="row">{k}</th>
            <td>{v}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Pretty JSON for raw evidence, inside a collapsible block. */
export function RawJson({ value, summary }: { value: unknown; summary: string }) {
  return (
    <details>
      <summary className="small muted" style={{ cursor: "pointer" }}>{summary}</summary>
      <pre className="block" style={{ marginTop: 8 }}>{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}
