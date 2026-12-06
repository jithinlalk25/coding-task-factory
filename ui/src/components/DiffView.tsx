import { useMemo, useState } from "react";
import { highlightPython, langOf, type PyOpen, type Tok } from "../lib/highlight";
import { Icon } from "./Icon";

interface DLine { kind: "add" | "del" | "ctx" | "hunk" | "meta"; text: string; oldNo: number | null; newNo: number | null }
interface DFile { path: string; lines: DLine[]; added: number; removed: number }

function parseDiff(diff: string): DFile[] {
  const files: DFile[] = [];
  let cur: DFile | null = null;
  let oldNo = 0;
  let newNo = 0;
  for (const raw of diff.split("\n")) {
    if (raw.startsWith("diff --git")) {
      const m = / b\/(.+)$/.exec(raw);
      cur = { path: m?.[1] ?? raw, lines: [], added: 0, removed: 0 };
      files.push(cur);
      continue;
    }
    const inHeader = !cur || cur.lines.length === 0;
    if (raw.startsWith("--- ") && (inHeader || /^--- (a\/|\/dev\/null)/.test(raw))) {
      // A file header. Diffs without "diff --git" lines start a new file here.
      if (!cur || cur.lines.length > 0) {
        cur = { path: raw.slice(4).replace(/^a\//, ""), lines: [], added: 0, removed: 0 };
        files.push(cur);
      }
      continue;
    }
    if (raw.startsWith("+++ ") && cur && cur.lines.length === 0) {
      const p = raw.slice(4).replace(/^b\//, "").split("\t")[0] ?? "";
      if (p !== "/dev/null") cur.path = p;
      continue;
    }
    if (inHeader && /^(index |new file|deleted file|similarity|rename |old mode|new mode)/.test(raw)) continue;
    if (!cur) {
      cur = { path: "(patch)", lines: [], added: 0, removed: 0 };
      files.push(cur);
    }
    if (raw.startsWith("@@")) {
      const m = /@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(raw);
      oldNo = m ? Number(m[1]) : 0;
      newNo = m ? Number(m[2]) : 0;
      cur.lines.push({ kind: "hunk", text: raw, oldNo: null, newNo: null });
    } else if (raw.startsWith("+")) {
      cur.lines.push({ kind: "add", text: raw.slice(1), oldNo: null, newNo: newNo++ });
      cur.added++;
    } else if (raw.startsWith("-")) {
      cur.lines.push({ kind: "del", text: raw.slice(1), oldNo: oldNo++, newNo: null });
      cur.removed++;
    } else if (raw.startsWith("\\")) {
      cur.lines.push({ kind: "meta", text: raw, oldNo: null, newNo: null });
    } else if (raw !== "" || cur.lines.length) {
      cur.lines.push({ kind: "ctx", text: raw.startsWith(" ") ? raw.slice(1) : raw, oldNo: oldNo++, newNo: newNo++ });
    }
  }
  return files;
}

function Code({ toks }: { toks: Tok[] }) {
  return (
    <>
      {toks.map((t, i) => (t.k === "txt" ? t.t : <span key={i} className={`tok-${t.k}`}>{t.t}</span>))}
    </>
  );
}

function FileBlock({ file, open }: { file: DFile; open: boolean }) {
  const py = langOf(file.path) === "python";
  // Highlight line by line, carrying an open docstring on each side of the diff (old: context and removed lines,
  // new: context and added lines). A hunk starts fresh: the lines before it are not in the diff.
  const toks = useMemo(() => {
    if (!py) return null;
    let oldOpen: PyOpen = null;
    let newOpen: PyOpen = null;
    return file.lines.map((l) => {
      if (l.kind === "hunk" || l.kind === "meta") {
        oldOpen = newOpen = null;
        return null;
      }
      const r = highlightPython(l.text, l.kind === "del" ? oldOpen : newOpen);
      if (l.kind !== "add") oldOpen = r.open;
      if (l.kind !== "del") newOpen = r.open;
      return r.toks;
    });
  }, [file, py]);
  return (
    <details className="diff-file" open={open}>
      <summary>
        <Icon name="chevron" className="chev" />
        <span>{file.path}</span>
        <span className="counts">
          <span className="add-n">+{file.added}</span>
          <span className="del-n">−{file.removed}</span>
        </span>
      </summary>
      <div className="diff-scroll">
        <table className="diff">
          <tbody>
            {file.lines.map((l, i) =>
              l.kind === "hunk" || l.kind === "meta" ? (
                <tr key={i} className="hunk">
                  <td colSpan={4}>{l.text}</td>
                </tr>
              ) : (
                <tr key={i} className={l.kind}>
                  <td className="ln">{l.oldNo ?? ""}</td>
                  <td className="ln">{l.newNo ?? ""}</td>
                  <td className="sign" aria-hidden="true">{l.kind === "add" ? "+" : l.kind === "del" ? "−" : " "}</td>
                  <td>
                    <span className="visually-hidden">{l.kind === "add" ? "added: " : l.kind === "del" ? "removed: " : ""}</span>
                    {toks?.[i] ? <Code toks={toks[i]!} /> : l.text}
                  </td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** Unified diff, one collapsible block per file, Python syntax highlighting. */
export function DiffView({ diff, emptyText = "No diff." }: { diff: string | null; emptyText?: string }) {
  const files = useMemo(() => (diff ? parseDiff(diff) : []), [diff]);
  const [allOpen, setAllOpen] = useState(true);
  if (!files.length) return <p className="muted">{emptyText}</p>;
  const added = files.reduce((a, f) => a + f.added, 0);
  const removed = files.reduce((a, f) => a + f.removed, 0);
  return (
    <div>
      <div className="row spread" style={{ marginBottom: 10 }}>
        <span className="small muted">
          {files.length} file{files.length === 1 ? "" : "s"} · <span className="add-n">+{added}</span> <span className="del-n">−{removed}</span>
        </span>
        <button type="button" className="btn btn-sm" onClick={() => setAllOpen((v) => !v)}>
          {allOpen ? "Collapse all" : "Expand all"}
        </button>
      </div>
      {files.map((f, i) => (
        <FileBlock key={`${f.path}-${i}-${allOpen}`} file={f} open={allOpen} />
      ))}
    </div>
  );
}
