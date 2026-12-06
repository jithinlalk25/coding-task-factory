// A small Python highlighter (keywords, strings, comments, numbers, decorators, calls). Enough for diffs of a
// Python repo; it returns tokens, never HTML, so nothing from the file can be injected into the page.

export type TokKind = "kw" | "str" | "com" | "num" | "fn" | "dec" | "txt";
export interface Tok { k: TokKind; t: string }

const KW = new Set(
  ("False None True and as assert async await break class continue def del elif else except finally for from global " +
    "if import in is lambda nonlocal not or pass raise return try while with yield match case self cls").split(" "),
);

const RE =
  /(#.*$)|([rRbBfFuU]{0,2}("""|'''|"|')(?:\\.|(?!\3).)*(?:\3)?)|(@[A-Za-z_][\w.]*)|(\b\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?\b)|([A-Za-z_]\w*)(?=\s*\()|([A-Za-z_]\w*)/g;

/** A triple-quoted string still open at the end of a line (a docstring spanning lines), or null. */
export type PyOpen = null | '"""' | "'''";

/** One line of Python. `open` is the triple-quoted string left open by the line before; the result says
 *  which one this line leaves open, so a caller can carry it from line to line. */
export function highlightPython(line: string, open: PyOpen = null): { toks: Tok[]; open: PyOpen } {
  const out: Tok[] = [];
  let last = 0;
  let still: PyOpen = null;
  if (open) {
    const end = line.indexOf(open);
    if (end < 0) return { toks: [{ k: "str", t: line }], open };
    out.push({ k: "str", t: line.slice(0, end + 3) });
    last = end + 3;
  }
  RE.lastIndex = last;
  for (let m = RE.exec(line); m; m = RE.exec(line)) {
    if (m.index > last) out.push({ k: "txt", t: line.slice(last, m.index) });
    const [all, com, strTok, quote, dec, numTok, fn, word] = m;
    if (com) out.push({ k: "com", t: all });
    else if (strTok) {
      out.push({ k: "str", t: all });
      // an opening triple quote with no closing one on this line: the string goes on
      const body = all.slice(all.indexOf(quote!) + 3);
      if ((quote === '"""' || quote === "'''") && !body.includes(quote)) still = quote;
    }
    else if (dec) out.push({ k: "dec", t: all });
    else if (numTok) out.push({ k: "num", t: all });
    else if (fn) out.push({ k: KW.has(fn) ? "kw" : "fn", t: all });
    else if (word) out.push({ k: KW.has(word) ? "kw" : "txt", t: all });
    else out.push({ k: "txt", t: all });
    last = m.index + all.length;
    if (all.length === 0) RE.lastIndex++;
  }
  if (last < line.length) out.push({ k: "txt", t: line.slice(last) });
  return { toks: out, open: still };
}

export function langOf(path: string): "python" | "plain" {
  return /\.py$/.test(path) ? "python" : "plain";
}
