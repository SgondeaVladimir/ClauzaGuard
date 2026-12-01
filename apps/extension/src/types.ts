import type { DeadlineRadar, OmissionAudit } from "@clauzaguard/shared";

export interface ExtensionCitedLaw {
  statute_code: string;
  article_number: string;
  snippet: string;
  relevance_score?: number | null;
}

export interface ExtensionFinding {
  clause_index: number;
  section_heading?: string | null;
  original_text: string;
  severity: "SAFE" | "CAUTION" | "ABUSIVE";
  classifier_confidence: number;
  trap_categories: string[];
  plain_explanation?: string | null;
  consumer_impact?: string | null;
  suggested_rewrite?: string | null;
  cited_laws: ExtensionCitedLaw[];
}

export interface ExtensionAnalyzeResponse {
  documentId: string;
  title: string;
  sourceUrl?: string | null;
  detected_language: "ro" | "en";
  risk_score: number;
  executive_summary: string;
  pii_redacted_count: number;
  metrics: {
    total_clauses: number;
    abusive_count: number;
    caution_count: number;
    safe_skipped_count?: number;
    ocr_used: boolean;
    processing_ms: number;
    llm_provider_used?: string;
  };
  findings: ExtensionFinding[];
  omission_audit?: OmissionAudit;
  deadline_radar?: DeadlineRadar;
}

export interface ExtractedPagePayload {
  url: string;
  title: string;
  rawText: string;
  isLegalPage: boolean;
  detectedContractType:
    | "TERMS_OF_SERVICE"
    | "TELECOM"
    | "GYM_SUBSCRIPTION"
    | "RENTAL_LEASE"
    | "OTHER";
  charCount: number;
}

export interface HighlightRequestItem {
  clauseIndex: number;
  severity: "ABUSIVE" | "CAUTION";
  originalText: string;
  plainExplanation?: string | null;
}

export type ExtensionMessage =
  | { type: "LEGAL_PAGE_DETECTED"; isLegal: boolean; url: string }
  | { type: "EXTRACT_PAGE_TEXT" }
  | { type: "APPLY_HIGHLIGHTS"; items: HighlightRequestItem[] }
  | { type: "SCROLL_TO_CLAUSE"; clauseIndex: number }
  | { type: "CLEAR_HIGHLIGHTS" };
