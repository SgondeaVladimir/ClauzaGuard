import type { HighlightRequestItem } from "../types";

const STYLE_ELEMENT_ID = "clauzaguard-highlight-styles";

function ensureHighlightStyles(): void {
  if (document.getElementById(STYLE_ELEMENT_ID)) return;
  const style = document.createElement("style");
  style.id = STYLE_ELEMENT_ID;
  style.textContent = `
    mark[data-clauzaguard="abusive"],
    mark[data-clauzaguard="critical"] {
      background: rgba(220, 38, 38, 0.22) !important;
      border-bottom: 2px solid #dc2626 !important;
      color: inherit !important;
      border-radius: 3px;
      padding: 1px 2px;
      transition: box-shadow 0.25s ease, background 0.25s ease;
    }
    mark[data-clauzaguard="high"] {
      background: rgba(234, 88, 12, 0.22) !important;
      border-bottom: 2px solid #ea580c !important;
      color: inherit !important;
      border-radius: 3px;
      padding: 1px 2px;
      transition: box-shadow 0.25s ease, background 0.25s ease;
    }
    mark[data-clauzaguard="caution"],
    mark[data-clauzaguard="medium"] {
      background: rgba(245, 158, 11, 0.25) !important;
      border-bottom: 2px solid #d97706 !important;
      color: inherit !important;
      border-radius: 3px;
      padding: 1px 2px;
      transition: box-shadow 0.25s ease, background 0.25s ease;
    }
    mark[data-clauzaguard="low"] {
      background: rgba(2, 132, 199, 0.18) !important;
      border-bottom: 2px solid #0284c7 !important;
      color: inherit !important;
      border-radius: 3px;
      padding: 1px 2px;
      transition: box-shadow 0.25s ease, background 0.25s ease;
    }
    mark[data-clauzaguard-pulse="true"] {
      box-shadow: 0 0 0 4px rgba(2, 132, 199, 0.45) !important;
      background: rgba(239, 68, 68, 0.35) !important;
    }
  `;
  document.head.appendChild(style);
}

export function clearHighlights(): void {
  const marks = document.querySelectorAll<HTMLElement>("mark[data-clauzaguard]");
  for (const mark of Array.from(marks)) {
    const parent = mark.parentNode;
    if (!parent) continue;
    while (mark.firstChild) {
      parent.insertBefore(mark.firstChild, mark);
    }
    parent.removeChild(mark);
    parent.normalize();
  }
}

function normalizeForMatch(value: string): string {
  return value
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function wrapTextNodeSegment(
  textNode: Text,
  startIdx: number,
  length: number,
  item: HighlightRequestItem,
): boolean {
  const fullText = textNode.nodeValue ?? "";
  if (startIdx < 0 || startIdx + length > fullText.length) return false;

  const mark = document.createElement("mark");
  mark.setAttribute("data-clauzaguard", item.severity.toLowerCase());
  mark.setAttribute("data-clauzaguard-clause", String(item.clauseIndex));
  if (item.plainExplanation) {
    mark.title = `ClauzaGuard (${item.severity}): ${item.plainExplanation}`;
  }

  const range = document.createRange();
  range.setStart(textNode, startIdx);
  range.setEnd(textNode, startIdx + length);
  try {
    range.surroundContents(mark);
    return true;
  } catch {
    return false;
  }
}

function highlightClauseInDom(item: HighlightRequestItem): boolean {
  const snippet = item.originalText.replace(/\s+/g, " ").trim();
  if (snippet.length < 15) return false;

  // Build progressive search probes (full snippet, then first 90 chars, then 55 chars)
  const probes = [
    snippet,
    snippet.slice(0, 95).trim(),
    snippet.slice(0, 55).trim(),
  ].filter((p) => p.length >= 18);

  const normalizedProbes = probes.map(normalizeForMatch);

  // 1. Direct text-node substring match (cleanest visual wrap)
  const walker = document.createTreeWalker(
    document.body,
    NodeFilter.SHOW_TEXT,
    {
      acceptNode(node) {
        const parent = node.parentElement;
        if (!parent) return NodeFilter.FILTER_REJECT;
        const tag = parent.tagName;
        if (
          tag === "SCRIPT" ||
          tag === "STYLE" ||
          tag === "NOSCRIPT" ||
          tag === "MARK" ||
          tag === "TEXTAREA"
        ) {
          return NodeFilter.FILTER_REJECT;
        }
        const val = (node.nodeValue ?? "").trim();
        return val.length >= 18
          ? NodeFilter.FILTER_ACCEPT
          : NodeFilter.FILTER_SKIP;
      },
    },
  );

  let current = walker.nextNode() as Text | null;
  while (current) {
    const raw = current.nodeValue ?? "";
    const normRaw = normalizeForMatch(raw);

    for (let i = 0; i < normalizedProbes.length; i++) {
      const probeNorm = normalizedProbes[i];
      const idx = normRaw.indexOf(probeNorm);
      if (idx !== -1) {
        // Attempt exact raw match first; fallback to highlighting the full matched node
        const directIdx = raw.toLowerCase().indexOf(probes[i].toLowerCase());
        if (directIdx !== -1) {
          if (wrapTextNodeSegment(current, directIdx, probes[i].length, item)) {
            return true;
          }
        } else if (wrapTextNodeSegment(current, 0, raw.length, item)) {
          return true;
        }
      }
    }
    current = walker.nextNode() as Text | null;
  }

  // 2. Fallback: wrap matching block element's first text node when clause spans inline tags
  const shortProbe = normalizedProbes[normalizedProbes.length - 1];
  const candidates = document.querySelectorAll<HTMLElement>("p, li, td, div");
  for (const el of Array.from(candidates)) {
    if (el.querySelector("p, li")) continue;
    if (el.querySelector("mark[data-clauzaguard]")) continue;
    const normEl = normalizeForMatch(el.textContent ?? "");
    if (normEl.includes(shortProbe)) {
      const mark = document.createElement("mark");
      mark.setAttribute("data-clauzaguard", item.severity.toLowerCase());
      mark.setAttribute("data-clauzaguard-clause", String(item.clauseIndex));
      if (item.plainExplanation) {
        mark.title = `ClauzaGuard (${item.severity}): ${item.plainExplanation}`;
      }
      while (el.firstChild) {
        mark.appendChild(el.firstChild);
      }
      el.appendChild(mark);
      return true;
    }
  }

  return false;
}

export function applyHighlights(items: HighlightRequestItem[]): number {
  ensureHighlightStyles();
  clearHighlights();

  let highlightedCount = 0;
  for (const item of items) {
    if (highlightClauseInDom(item)) {
      highlightedCount += 1;
    }
  }
  return highlightedCount;
}

export function scrollToHighlightedClause(clauseIndex: number): boolean {
  const target = document.querySelector<HTMLElement>(
    `mark[data-clauzaguard-clause="${clauseIndex}"]`,
  );
  if (!target) return false;

  target.scrollIntoView({ behavior: "smooth", block: "center" });
  target.setAttribute("data-clauzaguard-pulse", "true");
  setTimeout(() => {
    target.removeAttribute("data-clauzaguard-pulse");
  }, 1600);
  return true;
}
