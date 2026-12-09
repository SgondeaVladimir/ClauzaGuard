import type { ExtensionMessage } from "../types";
import {
  detectInternalWikiPage,
  detectLegalPage,
  extractPageLegalText,
} from "./extractor";
import {
  applyHighlights,
  clearHighlights,
  scrollToHighlightedClause,
} from "./highlighter";

// Passively detect consumer legal pages or internal policy/SOP wikis and notify background worker
function notifyLegalDetection(): void {
  const isLegal = detectLegalPage() || detectInternalWikiPage();
  try {
    chrome.runtime.sendMessage({
      type: "LEGAL_PAGE_DETECTED",
      isLegal,
      url: window.location.href,
    } satisfies ExtensionMessage);
  } catch {
    // Ignore when extension context is reloading
  }
}

notifyLegalDetection();

chrome.runtime.onMessage.addListener(
  (message: ExtensionMessage, _sender, sendResponse) => {
    if (message.type === "EXTRACT_PAGE_TEXT") {
      sendResponse(extractPageLegalText());
      return true;
    }

    if (message.type === "APPLY_HIGHLIGHTS") {
      const highlightedCount = applyHighlights(message.items);
      sendResponse({ ok: true, highlightedCount });
      return true;
    }

    if (message.type === "SCROLL_TO_CLAUSE") {
      const scrolled = scrollToHighlightedClause(message.clauseIndex);
      sendResponse({ ok: scrolled });
      return true;
    }

    if (message.type === "CLEAR_HIGHLIGHTS") {
      clearHighlights();
      sendResponse({ ok: true });
      return true;
    }

    return false;
  },
);
