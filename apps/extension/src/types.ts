import type {
  ComplianceFramework,
  DeadlineRadar,
  OmissionAudit,
  PolicyCategory,
} from "@clauzaguard/shared";

export type ExtensionMode = "consumer" | "business";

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

export interface ExtensionBusinessFinding {
  statement_index?: number | null;
  section_heading?: string | null;
  original_text?: string | null;
  finding_type: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  confidence: number;
  issue_title: string;
  explanation: string;
  audit_impact: string;
  suggested_rewrite?: string | null;
  suggested_owner?: string | null;
  remediation_effort?: string | null;
  cited_control_code?: string | null;
}

export interface ExtensionBusinessControlAssessment {
  control_id: string;
  control_code: string;
  framework: string;
  control_title: string;
  category: string;
  statutory_reference: string;
  status: "COVERED" | "PARTIAL" | "MISSING" | "CONFLICTING";
  matched_section?: string | null;
  evidence_snippet?: string | null;
  gap_explanation?: string | null;
  drafted_clause?: string | null;
}

export interface ExtensionBusinessContradiction {
  is_cross_document: boolean;
  target_policy_id?: string | null;
  target_policy_title?: string | null;
  source_section?: string | null;
  source_excerpt: string;
  target_section?: string | null;
  target_excerpt: string;
  nli_score: number;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  conflict_summary: string;
  recommended_fix: string;
}

export interface ExtensionBusinessGovernanceMetadata {
  document_id?: string | null;
  version?: string | null;
  owner?: string | null;
  approver?: string | null;
  effective_date?: string | null;
  next_review_date?: string | null;
  classification?: string | null;
  missing_fields: string[];
  is_stale: boolean;
  stale_reason?: string | null;
  outdated_reference_labels: string[];
  governance_score: number;
}

export interface ExtensionBusinessAnalyzeResponse {
  policyId: string;
  workspaceId: string;
  workspaceName: string;
  title: string;
  category: PolicyCategory;
  targetFrameworks: ComplianceFramework[];
  sourceUrl?: string | null;
  detected_language: "ro" | "en";
  readiness_score: number;
  sub_scores: {
    compliance: number;
    clarity: number;
    consistency: number;
    governance: number;
  };
  executive_summary: string;
  secrets_redacted_count: number;
  governance_metadata: ExtensionBusinessGovernanceMetadata;
  findings: ExtensionBusinessFinding[];
  control_assessments: ExtensionBusinessControlAssessment[];
  contradictions: ExtensionBusinessContradiction[];
  metrics: {
    statements_count: number;
    controls_evaluated: number;
    processing_ms: number;
  };
}

export interface ExtractedPagePayload {
  url: string;
  title: string;
  rawText: string;
  isLegalPage: boolean;
  isInternalWikiPage: boolean;
  detectedContractType:
    | "TERMS_OF_SERVICE"
    | "TELECOM"
    | "GYM_SUBSCRIPTION"
    | "RENTAL_LEASE"
    | "OTHER";
  detectedPolicyCategory: PolicyCategory;
  charCount: number;
}

export interface HighlightRequestItem {
  clauseIndex: number;
  severity: "ABUSIVE" | "CAUTION" | "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  originalText: string;
  plainExplanation?: string | null;
}

export type ExtensionMessage =
  | { type: "LEGAL_PAGE_DETECTED"; isLegal: boolean; url: string }
  | { type: "EXTRACT_PAGE_TEXT" }
  | { type: "APPLY_HIGHLIGHTS"; items: HighlightRequestItem[] }
  | { type: "SCROLL_TO_CLAUSE"; clauseIndex: number }
  | { type: "CLEAR_HIGHLIGHTS" };
