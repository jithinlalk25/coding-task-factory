import DOMPurify from "dompurify";
import { marked } from "marked";

marked.setOptions({ gfm: true, breaks: false });

/** Markdown → sanitized HTML. Specs are generated text; DOMPurify strips scripts, handlers and unsafe URLs.
 *  `shift` moves headings down (1: "#" becomes h2), so embedded documents fit under the page's own headings.
 *  Each table sits in a scroll box, so it can fill the width and still scroll when it is wider.
 *  Both changes are made on the sanitized DOM, never by editing the HTML string: a string edit could break out
 *  of an attribute value and turn sanitized text into live markup. */
export function renderMarkdown(md: string, shift = 0): string {
  const html = marked.parse(md, { async: false });
  const root = DOMPurify.sanitize(html, {
    USE_PROFILES: { html: true }, FORBID_TAGS: ["style", "form", "input", "img"], RETURN_DOM_FRAGMENT: true,
  });
  for (const table of Array.from(root.querySelectorAll("table"))) {
    const box = document.createElement("div");
    box.className = "md-table";
    table.replaceWith(box);
    box.appendChild(table);
  }
  if (shift) {
    for (const h of Array.from(root.querySelectorAll("h1, h2, h3, h4, h5, h6"))) {
      const moved = document.createElement(`h${Math.min(6, Number(h.tagName[1]) + shift)}`);
      for (const a of Array.from(h.attributes)) moved.setAttribute(a.name, a.value);
      moved.append(...Array.from(h.childNodes));
      h.replaceWith(moved);
    }
  }
  const out = document.createElement("div");
  out.appendChild(root);
  return out.innerHTML;
}
