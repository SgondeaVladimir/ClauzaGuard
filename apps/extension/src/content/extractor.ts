import type { ExtractedPagePayload } from "../types";

const LEGAL_URL_RE =
  /\/(terms|tos|terms-of-service|terms-and-conditions|termeni|termeni-si-conditii|conditii|privacy|politica|gdpr|legal|contract|abonament|checkout|regulament|eula|subscriber)/i;

const LEGAL_HEADING_RE =
  /(termeni\s+(?:și|si)\s+condiții|condiții\s+generale|politica\s+de\s+confidențialitate|contract\s+de|terms\s+of\s+(?:service|use)|terms\s+and\s+conditions|privacy\s+policy|user\s+agreement|subscription\s+terms)/i;

const NOISE_SELECTORS = [
  "script",
  "style",
  "noscript",
  "svg",
  "canvas",
  "iframe",
  "nav",
  "header",
  "footer",
  "aside",
  "[role='navigation']",
  "[role='banner']",
  "[role='contentinfo']",
  "[aria-hidden='true']",
  "[id*='cookie' i]",
  "[class*='cookie' i]",
  "[id*='consent' i]",
  "[class*='consent' i]",
  "[id*='onetrust' i]",
  "[id*='cybot' i]",
  "[class*='gdpr-banner' i]",
  "[class*='newsletter' i]",
  "[class*='popup' i]",
].join(",");

export function detectLegalPage(): boolean {
  if (LEGAL_URL_RE.test(window.location.href)) {
    return true;
  }
  const headings = Array.from(document.querySelectorAll("h1, h2, title"))
    .slice(0, 12)
    .map((el) => el.textContent ?? "")
    .join(" ");
  return LEGAL_HEADING_RE.test(headings);
}

function guessContractType(
  url: string,
  text: string,
): ExtractedPagePayload["detectedContractType"] {
  const sample = `${url} ${text.slice(0, 2000)}`.toLowerCase();
  if (/(chirie|inchiriere|închiriere|locatiune|locațiune|landlord|tenant|lease)/i.test(sample)) {
    return "RENTAL_LEASE";
  }
  if (/(telecom|vodafone|orange|digi|telekom|roaming|cartel|internet\s+fix)/i.test(sample)) {
    return "TELECOM";
  }
  if (/(worldclass|stayfit|fitness|gym|sală\s+de\s+fitness|abonament\s+sal)/i.test(sample)) {
    return "GYM_SUBSCRIPTION";
  }
  return "TERMS_OF_SERVICE";
}

function pickPrimaryContainer(): HTMLElement {
  const candidates = Array.from(
    document.querySelectorAll<HTMLElement>(
      "main, article, [role='main'], .terms, .legal, #terms, #content, .content",
    ),
  );

  let best: HTMLElement | null = null;
  let bestScore = 0;

  for (const el of candidates) {
    const textLen = (el.innerText ?? "").trim().length;
    if (textLen > bestScore) {
      bestScore = textLen;
      best = el;
    }
  }

  // Only prefer the scoped container when it contains meaningful legal copy
  if (best && bestScore >= 400) {
    return best;
  }
  return document.body;
}

/**
 * Extract main legal prose from the active webpage using Readability-style
 * DOM pruning (stripping navbars, footers, scripts, and cookie banners).
 */
export function extractPageLegalText(): ExtractedPagePayload {
  const root = pickPrimaryContainer();
  const clone = root.cloneNode(true) as HTMLElement;

  clone.querySelectorAll(NOISE_SELECTORS).forEach((node) => node.remove());

  const blocks: string[] = [];
  const blockNodes = clone.querySelectorAll(
    "h1, h2, h3, h4, p, li, td, blockquote, section > div",
  );

  const seen = new Set<string>();
  for (const node of Array.from(blockNodes)) {
    // Skip wrapper divs that contain child paragraphs/headings (avoids duplicates)
    if (
      node.tagName === "DIV" &&
      node.querySelector("p, li, h1, h2, h3, h4")
    ) {
      continue;
    }
    const text = (node.textContent ?? "").replace(/\s+/g, " ").trim();
    if (text.length < 18) continue;
    if (seen.has(text)) continue;
    seen.add(text);
    blocks.push(text);
  }

  let rawText = blocks.join("\n\n");
  if (rawText.length < 120) {
    rawText = (clone.textContent ?? "")
      .replace(/[ \t]+/g, " ")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  return {
    url: window.location.href,
    title: document.title || window.location.hostname,
    rawText,
    isLegalPage: detectLegalPage(),
    detectedContractType: guessContractType(window.location.href, rawText),
    charCount: rawText.length,
  };
}
