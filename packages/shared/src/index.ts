import { z } from "zod";

export const CONTRACT_SOURCES = [
  "PDF_UPLOAD",
  "IMAGE_UPLOAD",
  "EXTENSION_WEB",
  "PASTE_TEXT",
] as const;

export const CONTRACT_TYPES = [
  "RENTAL_LEASE",
  "TERMS_OF_SERVICE",
  "GYM_SUBSCRIPTION",
  "TELECOM",
  "EMPLOYMENT",
  "INSURANCE",
  "OTHER",
] as const;

export const SCAN_STATUSES = [
  "QUEUED",
  "PARSING_OCR",
  "CLASSIFYING",
  "RETRIEVING_LAW",
  "SYNTHESIZING",
  "COMPLETED",
  "FAILED",
] as const;

export const RISK_SEVERITIES = ["SAFE", "CAUTION", "ABUSIVE"] as const;

export const TRAP_CATEGORIES = [
  "UNILATERAL_MODIFICATION",
  "AUTO_RENEWAL_TRAP",
  "DISPROPORTIONATE_PENALTY",
  "LIABILITY_WAIVER",
  "ILLEGAL_DEPOSIT_RETENTION",
  "RESTRICTED_WITHDRAWAL",
  "DATA_EXPLOITATION",
  "UNFAIR_JURISDICTION",
] as const;

export const DRAFT_TYPES = [
  "NEGOTIATION_EMAIL",
  "ANPC_COMPLAINT",
  "WITHDRAWAL_NOTICE",
] as const;

export const ContractSourceSchema = z.enum(CONTRACT_SOURCES);
export const ContractTypeSchema = z.enum(CONTRACT_TYPES);
export const ScanStatusSchema = z.enum(SCAN_STATUSES);
export const RiskSeveritySchema = z.enum(RISK_SEVERITIES);
export const TrapCategorySchema = z.enum(TRAP_CATEGORIES);
export const DraftTypeSchema = z.enum(DRAFT_TYPES);

export const BoundingBoxSchema = z.object({
  x0: z.number(),
  y0: z.number(),
  x1: z.number(),
  y1: z.number(),
  pageWidth: z.number().optional(),
  pageHeight: z.number().optional(),
});

export const CitedLawSchema = z.object({
  statute_code: z.string(),
  article_number: z.string(),
  snippet: z.string(),
  relevance_score: z.number().optional(),
});

export const ClauseFindingOutputSchema = z.object({
  clause_index: z.number().int().nonnegative(),
  section_heading: z.string().nullable().optional(),
  original_text: z.string(),
  page_number: z.number().int().positive().nullable().optional(),
  bounding_box: BoundingBoxSchema.nullable().optional(),
  severity: RiskSeveritySchema,
  classifier_confidence: z.number().min(0).max(1),
  trap_categories: z.array(z.string()),
  plain_explanation: z.string().nullable().optional(),
  consumer_impact: z.string().nullable().optional(),
  suggested_rewrite: z.string().nullable().optional(),
  cited_laws: z.array(CitedLawSchema).default([]),
});

export const AnalyzeMetricsSchema = z.object({
  total_clauses: z.number().int().nonnegative(),
  abusive_count: z.number().int().nonnegative(),
  caution_count: z.number().int().nonnegative(),
  ocr_used: z.boolean(),
  processing_ms: z.number().nonnegative(),
});

export const MissingProtectionLegalBasisSchema = z.object({
  statute_code: z.string(),
  article_number: z.string(),
});

export const ProtectionCheckItemSchema = z.object({
  code: z.string(),
  title: z.string(),
  status: z.enum(["PRESENT", "MISSING"]),
  importance: z.enum(["CRITICAL", "RECOMMENDED"]),
  why_it_matters: z.string(),
  suggested_clause: z.string(),
  legal_basis: MissingProtectionLegalBasisSchema,
  framing_note: z.string(),
});

export const OmissionAuditSchema = z.object({
  contract_type: z.string(),
  total_checked: z.number().int().nonnegative(),
  present_count: z.number().int().nonnegative(),
  missing_count: z.number().int().nonnegative(),
  is_short_excerpt: z.boolean(),
  short_excerpt_note: z.string().nullable().optional(),
  missing_protections: z.array(ProtectionCheckItemSchema),
  present_protections: z.array(ProtectionCheckItemSchema),
});

export const DeadlineEventTypeSchema = z.enum([
  "WITHDRAWAL_DEADLINE",
  "AUTO_RENEWAL_CUTOFF",
  "LOCK_IN_END",
  "DEPOSIT_RETURN",
  "EARLY_EXIT_NOTICE",
  "CONTRACT_START",
  "CUSTOM_DATE",
]);

export const DeadlineAnchorSchema = z.enum([
  "EXACT_DATE",
  "START_DATE",
  "END_DATE",
]);

export const DeadlineEventSchema = z.object({
  id: z.string(),
  event_type: DeadlineEventTypeSchema,
  title: z.string(),
  description: z.string(),
  urgency: z.enum(["CRITICAL", "IMPORTANT", "INFO"]),
  anchor: DeadlineAnchorSchema,
  exact_date: z.string().nullable().optional(), // YYYY-MM-DD when explicit
  offset_days: z.number().int().default(0),
  offset_months: z.number().int().default(0),
  relative_label: z.string(),
  source_snippet: z.string().nullable().optional(),
});

export const DeadlineRadarSchema = z.object({
  contract_type: z.string(),
  detected_start_date: z.string().nullable().optional(), // YYYY-MM-DD
  detected_end_date: z.string().nullable().optional(), // YYYY-MM-DD
  lock_in_months: z.number().int().positive().nullable().optional(),
  auto_renews: z.boolean().default(false),
  auto_renewal_notice_days: z.number().int().positive().nullable().optional(),
  payment_due_day: z.number().int().min(1).max(31).nullable().optional(),
  needs_start_date_input: z.boolean().default(false),
  deadlines: z.array(DeadlineEventSchema).default([]),
});

export const AnalyzeResponseSchema = z.object({
  detected_language: z.enum(["ro", "en"]),
  risk_score: z.number().int().min(0).max(100),
  executive_summary: z.string(),
  pii_redacted_count: z.number().int().nonnegative(),
  metrics: AnalyzeMetricsSchema,
  findings: z.array(ClauseFindingOutputSchema),
  omission_audit: OmissionAuditSchema.optional(),
  deadline_radar: DeadlineRadarSchema.optional(),
});

export const AnalyzeTextRequestSchema = z.object({
  url: z.string().url().optional(),
  raw_text: z.string().min(20),
  contract_type: ContractTypeSchema.default("TERMS_OF_SERVICE"),
  language_hint: z.enum(["ro", "en", "auto"]).default("auto"),
});

export const GenerateActionRequestSchema = z.object({
  draft_type: DraftTypeSchema,
  language: z.enum(["ro", "en"]).default("ro"),
  tone: z.enum(["polite", "firm"]).default("polite"),
  findings: z.array(ClauseFindingOutputSchema).min(1),
});

export const GenerateActionResponseSchema = z.object({
  subject_line: z.string(),
  body_text: z.string(),
});

export const ServiceCheckSchema = z.object({
  status: z.enum(["ok", "error"]),
  latencyMs: z.number().nonnegative(),
  details: z.string().optional(),
});

export const HealthResponseSchema = z.object({
  status: z.enum(["ok", "degraded"]),
  timestamp: z.string(),
  services: z.object({
    postgres: ServiceCheckSchema,
    pgvector: ServiceCheckSchema,
    mlEngine: ServiceCheckSchema,
  }),
});

export type ContractSource = z.infer<typeof ContractSourceSchema>;
export type ContractType = z.infer<typeof ContractTypeSchema>;
export type ScanStatus = z.infer<typeof ScanStatusSchema>;
export type RiskSeverity = z.infer<typeof RiskSeveritySchema>;
export type TrapCategory = z.infer<typeof TrapCategorySchema>;
export type DraftType = z.infer<typeof DraftTypeSchema>;
export type BoundingBox = z.infer<typeof BoundingBoxSchema>;
export type CitedLaw = z.infer<typeof CitedLawSchema>;
export type ClauseFindingOutput = z.infer<typeof ClauseFindingOutputSchema>;
export type ProtectionCheckItem = z.infer<typeof ProtectionCheckItemSchema>;
export type OmissionAudit = z.infer<typeof OmissionAuditSchema>;
export type DeadlineEventType = z.infer<typeof DeadlineEventTypeSchema>;
export type DeadlineAnchor = z.infer<typeof DeadlineAnchorSchema>;
export type DeadlineEvent = z.infer<typeof DeadlineEventSchema>;
export type DeadlineRadar = z.infer<typeof DeadlineRadarSchema>;
export type AnalyzeResponse = z.infer<typeof AnalyzeResponseSchema>;

export * from "./ics";
export * from "./business";
export type HealthResponse = z.infer<typeof HealthResponseSchema>;

export type RiskBand = "LOW" | "MODERATE" | "HIGH";

export function getRiskBand(score: number): RiskBand {
  if (score <= 25) return "LOW";
  if (score <= 59) return "MODERATE";
  return "HIGH";
}

export const LEGAL_DISCLAIMER = {
  ro: "ClauzaGuard oferă analiză informativă asistată de AI pe baza legislației publice și nu constituie consultanță juridică oficială.",
  en: "ClauzaGuard provides AI-assisted informational analysis based on public legislation and does not constitute official legal advice.",
} as const;
