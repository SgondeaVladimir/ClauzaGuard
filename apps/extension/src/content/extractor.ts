import type { ExtractedPagePayload } from "../types";

const LEGAL_URL_RE =
  /\/(terms|tos|terms-of-service|terms-and-conditions|termeni|termeni-si-conditii|conditii|privacy|politica|gdpr|legal|contract|abonament|checkout|regulament|eula|subscriber)/i;

const LEGAL_HEADING_RE =
  /(termeni\s+(?:și|si)\s+condiții|condiții\s+generale|politica\s+de\s+confidențialitate|contract\s+de|terms\s+of\s+(?:service|use)|terms\s+and\s+conditions|privacy\s+policy|user\s+agreement|subscription\s+terms)/i;

const WIKI_HOST_RE =
  /(?:notion\.so|notion\.site|atlassian\.net\/wiki|confluence|sharepoint\.com|gitbook\.io|slab\.com|coda\.io|slite\.com|docs\.google\.com|github\.com\/[^/]+\/[^/]+\/wiki)/i;

const POLICY_HEADING_RE =
  /(standard\s+operating\s+procedure|\bsop\b|runbook|incident\s+response|information\s+security\s+policy|it\s+security\s+policy|politic[ăa]\s+de\s+securitate|procedur[ăa]\s+operațional[ăa]|regulament\s+intern|employee\s+handbook|nis2|iso\s*27001|business\s+continuity|disaster\s+recovery)/i;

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
  ".notion-sidebar-container",
  ".notion-topbar",
  "#ak-side-navigation",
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

export function detectInternalWikiPage(): boolean {
  if (WIKI_HOST_RE.test(window.location.href)) {
    return true;
  }
  const headings = Array.from(document.querySelectorAll("h1, h2, title"))
    .slice(0, 12)
    .map((el) => el.textContent ?? "")
    .join(" ");
  return POLICY_HEADING_RE.test(headings);
}

function guessContractType(
  url: string,
  text: string,
): ExtractedPagePayload["detectedContractType"] {
  const sample = `${url} ${text.slice(0, 2000)}`.toLowerCase();
  if (
    /(chirie|inchiriere|închiriere|locatiune|locațiune|landlord|tenant|lease)/i.test(
      sample,
    )
  ) {
    return "RENTAL_LEASE";
  }
  if (
    /(telecom|vodafone|orange|digi|telekom|roaming|cartel|internet\s+fix)/i.test(
      sample,
    )
  ) {
    return "TELECOM";
  }
  if (
    /(worldclass|stayfit|fitness|gym|sală\s+de\s+fitness|abonament\s+sal)/i.test(
      sample,
    )
  ) {
    return "GYM_SUBSCRIPTION";
  }
  return "TERMS_OF_SERVICE";
}

function guessPolicyCategory(
  url: string,
  title: string,
  text: string,
): ExtractedPagePayload["detectedPolicyCategory"] {
  const sample = `${url} ${title} ${text.slice(0, 2500)}`.toLowerCase();
  if (/(runbook|incident\s+response|răspuns\s+la\s+incidente|raspuns\s+la\s+incidente|dnsc|pagerduty|sev-?1)/i.test(sample)) {
    return "INCIDENT_RUNBOOK";
  }
  if (/(regulament\s+intern|codul\s+muncii|employee\s+handbook|hr\s+policy|cercetare\s+disciplinar|telemunc)/i.test(sample)) {
    return "HR_INTERNAL_REGULATION";
  }
  if (/(gdpr|prelucrarea\s+datelor|data\s+protection|anspdcp|ropa|dpia|dpo)/i.test(sample)) {
    return "PRIVACY_GDPR_POLICY";
  }
  if (/(information\s+security|it\s+security|cybersecurity|iso\s*27001|nis2|oug\s*155|politic[ăa]\s+de\s+securitate|access\s+control|mfa)/i.test(sample)) {
    return "IT_SECURITY_POLICY";
  }
  if (/(sop|standard\s+operating\s+procedure|procedur[ăa]|workflow|step\s+1|pasul\s+1|onboarding|offboarding)/i.test(sample)) {
    return "PROCEDURE_SOP";
  }
  return "PROCEDURE_SOP";
}

function pickPrimaryContainer(): HTMLElement {
  // Prioritize known internal wiki containers (Notion, Confluence, SharePoint) and semantic main content
  const wikiSelectors = [
    ".notion-page-content",
    "[data-testid='renderer-container']",
    ".wiki-content",
    "#main-content",
    "[data-automation-id='CanvasZone']",
    "[data-sp-feature-tag='SitePages']",
    ".markdown-body",
  ];

  for (const selector of wikiSelectors) {
    const el = document.querySelector<HTMLElement>(selector);
    if (el && (el.innerText ?? "").trim().length >= 150) {
      return el;
    }
  }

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

  // Only prefer the scoped container when it contains meaningful prose
  if (best && bestScore >= 400) {
    return best;
  }
  return document.body;
}

/**
 * Extract main legal or corporate policy/SOP prose from the active webpage using
 * Readability-style DOM pruning (works on Consumer ToS pages and Notion/Confluence/SharePoint wikis).
 */
export function extractPageLegalText(): ExtractedPagePayload {
  const root = pickPrimaryContainer();
  const clone = root.cloneNode(true) as HTMLElement;

  clone.querySelectorAll(NOISE_SELECTORS).forEach((node) => node.remove());

  const blocks: string[] = [];
  const blockNodes = clone.querySelectorAll(
    "h1, h2, h3, h4, p, li, tr, blockquote, [data-block-id], section > div",
  );

  const seen = new Set<string>();
  for (const node of Array.from(blockNodes)) {
    // Skip wrapper divs/Notion containers that hold nested block children (avoids duplicates)
    if (
      (node.tagName === "DIV" || node.hasAttribute("data-block-id")) &&
      node.querySelector("p, li, h1, h2, h3, h4, tr, [data-block-id]")
    ) {
      continue;
    }
    const text = (node.textContent ?? "").replace(/\s+/g, " ").trim();
    if (text.length < 12) continue;
    if (seen.has(text)) continue;
    seen.add(text);
    blocks.push(text);
  }

  let rawText = blocks.join("\n");
  if (rawText.length < 120) {
    rawText = (clone.textContent ?? "")
      .replace(/[ \t]+/g, " ")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  const title = document.title || window.location.hostname;

  return {
    url: window.location.href,
    title,
    rawText,
    isLegalPage: detectLegalPage(),
    isInternalWikiPage: detectInternalWikiPage(),
    detectedContractType: guessContractType(window.location.href, rawText),
    detectedPolicyCategory: guessPolicyCategory(window.location.href, title, rawText),
    charCount: rawText.length,
  };
}
