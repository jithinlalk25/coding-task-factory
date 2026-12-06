export const dash = "–";

export function usd(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return dash;
  return `$${v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

export function num(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return dash;
  return v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function pct(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return dash;
  return `${(v * 100).toFixed(digits)}%`;
}

export function duration(secs: number | null | undefined): string {
  if (secs === null || secs === undefined || Number.isNaN(secs)) return dash;
  const s = Math.round(secs);
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ${s % 60 ? `${s % 60} s` : ""}`.trim();
  const h = Math.floor(m / 60);
  return `${h} h ${m % 60} min`;
}

export function tokens(v: number | null | undefined): string {
  if (v === null || v === undefined) return dash;
  if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(0)}k`;
  return String(v);
}

export function when(ts: number | string | null | undefined): string {
  if (ts === null || ts === undefined || ts === "") return dash;
  const d = typeof ts === "number" ? new Date(ts * 1000) : new Date(ts);
  if (Number.isNaN(d.getTime())) return String(ts);
  return d.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function shortCommit(c: string | null | undefined): string {
  return c ? c.slice(0, 8) : dash;
}

/** "pallets__click-ui-20261127-181242-07-clirunner-result-prompt-records" → "07-clirunner-result-prompt-records":
 *  the candidate number and slug, without the repo prefix and the run id (which may contain dashes). */
export function shortTask(id: string): string {
  const m = /__.+-(\d{2,3}-[a-z][a-z0-9-]*)$/.exec(id);
  return m?.[1] ?? id;
}

/** The run's number in the dataset (1 for its first source run), or null with one run or an unknown one. */
export function runNo(id: string, runs: readonly string[] | null | undefined): number | null {
  if (!runs || runs.length < 2) return null;
  const i = runs.findIndex((r) => id === r || id.includes(`-${r}-`));
  return i < 0 ? null : i + 1;
}

/** shortTask with the run's number in front, as the docs write it: "1·01-named-tuple-type-fields". Two runs both
 *  number their tasks from 01, so without it the labels repeat. */
export function taskLabel(id: string, runs: readonly string[] | null | undefined): string {
  const n = runNo(id, runs);
  return n === null ? shortTask(id) : `${n}·${shortTask(id)}`;
}

export function humanize(s: string): string {
  return s.replace(/_/g, " ");
}

/** "1/3" → [1, 3] */
export function fraction(s: string | null | undefined): [number, number] | null {
  if (!s) return null;
  const m = /^(\d+)\s*\/\s*(\d+)$/.exec(s);
  return m ? [Number(m[1]), Number(m[2])] : null;
}

export function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

export function str(v: unknown): string | null {
  return typeof v === "string" ? v : typeof v === "number" ? String(v) : null;
}

export function numOr(v: unknown): number | null {
  return typeof v === "number" && !Number.isNaN(v) ? v : null;
}

/** Titles come from model output and may carry Markdown backticks; show them as plain text. */
export function plain(s: string | null | undefined): string {
  return (s ?? "").replace(/`/g, "");
}

/** Version folder names in the evidence → plain words. */
export function versionWord(v: string | null | undefined): string {
  if (!v) return dash;
  const words: Record<string, string> = { tasks: "original", repaired: "repaired", shipped: "shipped", extended: "hand-extended" };
  return words[v] ?? humanize(v);
}

/** A solver attempt's result tag → plain words ("f2p_partial:53/57" → "53 of 57 feature tests"). */
export function trialResult(tag: string | null | undefined): string {
  if (!tag) return "Not solved";
  const m = /^f2p_partial:(\d+)\/(\d+)$/.exec(tag);
  if (m) return `${m[1]} of ${m[2]} feature tests`;
  const words: Record<string, string> = {
    solved: "Solved", p2p_fail: "Broke existing tests", regression: "Broke existing tests", p2p_regression: "Broke existing tests",
    tamper: "Tampered with the test harness (scored 0)", timeout: "Timed out",
    agent_timeout: "Timed out", infra: "Infrastructure failure", error: "Infrastructure failure", no_diff: "Changed nothing",
  };
  const base = tag.split(":")[0]!;
  return words[tag] ?? words[base] ?? humanize(base);
}

/** A rejection reason as the pipeline logs it ("traceability: still_untraceable=1 gold_ok=True") → a short sentence.
 *  The raw reason stays available beside it for anyone who wants the detail. */
export function reasonText(reason: string | null | undefined): string {
  if (!reason) return "";
  const [head, ...rest] = reason.split(":");
  const gate = (head ?? "").trim();
  const tail = rest.join(":");
  const n = (key: string) => new RegExp(`${key}=(\\d+)`).exec(tail)?.[1];
  switch (gate) {
    case "traceability": {
      const k = n("still_untraceable");
      return k ? `Traceability: ${k} checked value${k === "1" ? "" : "s"} not stated in the spec` : "Traceability: tests check things the spec does not state";
    }
    case "mutation":
      return "Mutation: some parts of the reference solution are not caught by any test";
    case "novelty":
      return "Novelty: the feature already exists upstream";
    case "dedupe":
      return "Dedupe: same capability as an earlier task";
    case "gold":
      return "Reference solution never passed its tests";
    case "nop":
      return "Feature tests already pass on the unchanged repo";
    case "regression":
      return "Reference solution breaks existing tests";
    case "harbor":
      return "Harbor's own check failed";
    case "error":
      return "Engine error (not a gate verdict)";
    default:
      return /[{=\[]/.test(tail) ? `${humanize(gate)} (details in the log)` : reason;
  }
}

/** Gate keys as shown in tables. "error" is an infrastructure failure, not a gate verdict. */
/** "mutation" → "Mutation gate", as the other pages name the gates. */
export function gateName(gate: string): string {
  if (gate === "error") return "Engine error (not a gate)";
  const h = humanize(gate);
  return `${h.charAt(0).toUpperCase()}${h.slice(1)} gate`;
}

// ---------- engine text → readable text ----------
// The engine writes progress lines, stage notes and gate details with Python or JSON literals in them
// ("flags={'tests': 1, 'gold': 5}", "oracle=[1.0, 1.0, 1.0]", "{\"ok\": false, ...}"). readable() turns
// those into plain words without changing what they say.

type Lit = null | boolean | string | Lit[] | { [k: string]: Lit };

/** Parse one Python or JSON literal at text[i]: the value (numbers kept as written) and the index after it, or null. */
function parseLit(text: string, i: number): [Lit, number] | null {
  const ws = (j: number) => {
    while (text[j] === " ") j++;
    return j;
  };
  const ch = text[i];
  if (ch === "[" || ch === "(" || ch === "{") {
    const close = ch === "[" ? "]" : ch === "(" ? ")" : "}";
    const dict: Record<string, Lit> = {};
    const list: Lit[] = [];
    const done = (j: number): [Lit, number] => [ch === "{" ? dict : list, j + 1];
    let j = ws(i + 1);
    if (text[j] === close) return done(j);
    for (;;) {
      const item = parseLit(text, j);
      if (!item) return null;
      j = ws(item[1]);
      if (ch === "{") {
        if (text[j] !== ":" || typeof item[0] !== "string") return null;
        const val = parseLit(text, ws(j + 1));
        if (!val) return null;
        dict[item[0]] = val[0];
        j = ws(val[1]);
      } else {
        list.push(item[0]);
      }
      if (text[j] === ",") j = ws(j + 1);
      else if (text[j] !== close) return null;
      if (text[j] === close) return done(j);
    }
  }
  if (ch === "'" || ch === '"') {
    let j = i + 1;
    let out = "";
    while (j < text.length && text[j] !== ch) {
      if (text[j] === "\\" && j + 1 < text.length) j++;
      out += text[j];
      j++;
    }
    return j < text.length ? [out, j + 1] : null;
  }
  const word = /^(None|null|True|true|False|false|-?\d+(?:\.\d+)?(?:e-?\d+)?)/.exec(text.slice(i, i + 40));
  if (!word) return null;
  const w = word[1]!;
  const v: Lit = w === "None" || w === "null" ? null : w === "True" || w === "true" ? true : w === "False" || w === "false" ? false : w;
  return [v, i + w.length];
}

function scalarText(v: Lit): string {
  if (v === null) return "none";
  if (v === true) return "yes";
  if (v === false) return "no";
  if (typeof v !== "string") return litText(v);
  const partial = /^f2p_partial:(\d+\/\d+)$/.exec(v);
  return partial ? `${partial[1]} tests` : v;
}

function litText(v: Lit): string {
  if (Array.isArray(v)) {
    if (!v.length) return "none";
    if (v.every((x) => x === null || typeof x !== "object")) {
      const items = v.map(scalarText);
      const counts = new Map<string, number>();
      for (const x of items) counts.set(x, (counts.get(x) ?? 0) + 1);
      // Repeats read better as counts: "1.0 ×3", "keep ×6, fix ×2".
      if (counts.size < items.length) return [...counts.entries()].map(([k, n]) => (n > 1 ? `${k} ×${n}` : k)).join(", ");
      return items.join(", ");
    }
    return v.map(litText).join("; ");
  }
  if (v !== null && typeof v === "object") {
    return Object.entries(v)
      .filter(([k, x]) => x !== null && k !== "ok") // "ok" repeats the status shown beside the text
      .map(([k, x]) => `${humanize(k)} ${litText(x)}`)
      .join(", ");
  }
  return scalarText(v);
}

/** Engine text in plain words: literals spelled out, `key=value` as "key value", task ids shortened,
 *  and the two mutation measures named as the rest of the UI names them. */
export function readable(text: string | null | undefined): string {
  if (!text) return "";
  const s = text.replace(/\b[a-z0-9]+__[a-z0-9-]+\b/g, (id) => shortTask(id));
  let out = "";
  for (let i = 0; i < s.length; ) {
    const lit = s[i] === "[" || s[i] === "{" ? parseLit(s, i) : null;
    if (lit) {
      out += litText(lit[0]);
      i = lit[1];
    } else {
      out += s[i];
      i++;
    }
  }
  return out
    .replace(/\bhunks[ _]survived[=: ]+(\d+)/g, (_m, n: string) => `changed pieces not caught ${n}`)
    .replace(/\s*\b(?:mutant )?kill[ _]rate[=: ]+(\d*\.?\d+)/g, (_m, r: string) => ` · seeded bugs caught ${Math.round(Number(r) * 100)}%`)
    // "a=1 b=2" → "a 1 · b 2"; no dot at the start or right after a colon or an opening bracket
    .replace(/(^|\s)([A-Za-z_][\w@]*)=/g, (_m, pre: string, key: string, at: number, all: string) =>
      `${pre && !/[:(]$/.test(all.slice(0, at)) ? " · " : pre}${humanize(key)} `)
    .replace(/\bTrue\b/g, "yes").replace(/\bFalse\b/g, "no").replace(/\bNone\b/g, "none")
    .replace(/\bresolved@k\b/g, "solved")
    // "1 attempt(s)", "1 changed block(s)" → singular; other counts → plural
    .replace(/\b(\d+) ((?:[a-z-]+ )?[a-z]+)\(s\)/g, (_m, n: string, w: string) => `${n} ${n === "1" ? w : `${w}s`}`)
    .replace(/\(s\)/g, "s")
    .replace(/\b\d+\.\d{4,}\b/g, (x) => Number(x).toFixed(3)) // 0.83091 → 0.831
    .replace(/^ · /, "")
    .replace(/([,;]) · /g, "$1 ")
    .replace(/ · · /g, " · ");
}

export function capitalize(s: string): string {
  return s ? s[0]!.toUpperCase() + s.slice(1) : s;
}

/** Mutation in the export's terms → what a reader needs: behavioural pieces caught of those that matter.
 *  Cosmetic pieces (docstrings, type hints) are not expected to be caught, so they are listed apart, not missed. */
export function mutationPieces(m: { hunks_killed?: string | null; cosmetic?: number | null; survived?: number | null } | null | undefined):
  { caught: number; of: number; cosmetic: number; missed: number } | null {
  const h = fraction(m?.hunks_killed);
  if (!h) return null;
  const cosmetic = m?.cosmetic ?? 0;
  const missed = m?.survived ?? 0;
  const of = Math.max(0, h[1] - cosmetic);
  return { caught: Math.max(0, of - missed), of, cosmetic, missed };
}
