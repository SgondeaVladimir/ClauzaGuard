export interface BusinessBoundingBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  page_width?: number | null;
  page_height?: number | null;
}

export interface BusinessOutdatedReference {
  code: string;
  matched_text: string;
  replacement: string;
  explanation_ro: string;
  explanation_en: string;
}

export interface BusinessGovernanceMetadata {
  document_id?: string | null;
  title?: string | null;
  version?: string | null;
  owner?: string | null;
  approver?: string | null;
  effective_date?: string | null;
  last_reviewed_date?: string | null;
  next_review_date?: string | null;
  classification?: string | null;
  target_audience?: string | null;
  missing_fields: string[];
  is_stale: boolean;
  stale_reason?: string | null;
  outdated_references: BusinessOutdatedReference[];
  outdated_reference_labels: string[];
  governance_score: number;
}

export interface BusinessMlFinding {
  statement_index?: number | null;
  section_heading?: string | null;
  original_text?: string | null;
  page_number?: number | null;
  bounding_box?: BusinessBoundingBox | null;
  finding_type:
    | "AMBIGUOUS_VAGUE"
    | "MISSING_OWNER"
    | "MISSING_SLA"
    | "UNVERIFIABLE_CONTROL"
    | "OUTDATED_REFERENCE"
    | "BROKEN_PROCESS_STEP"
    | "LEGAL_NON_COMPLIANCE"
    | "MISSING_METADATA";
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

export interface BusinessMlControlAssessment {
  control_id: string;
  control_code: string;
  framework: string;
  control_title: string;
  category: string;
  statutory_reference: string;
  mandatory_criteria: string[];
  status: "COVERED" | "PARTIAL" | "MISSING" | "CONFLICTING";
  similarity_score: number;
  matched_section?: string | null;
  matched_statement_index?: number | null;
  evidence_snippet?: string | null;
  gap_explanation?: string | null;
  drafted_clause?: string | null;
}

export interface BusinessMlContradiction {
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
  verification_backend?: string;
}

export interface BusinessSopFlowAudit {
  step_count: number;
  extracted_steps: Array<{
    step_order: number;
    statement_index: number;
    section_heading?: string | null;
    summary: string;
    has_named_owner: boolean;
    has_sla: boolean;
  }>;
  has_entry_criteria: boolean;
  has_exit_criteria: boolean;
  has_escalation_fallback: boolean;
  has_exception_handling: boolean;
  has_inter_department_handoffs: boolean;
  has_defined_handoff_channel: boolean;
  procedural_score: number;
  issues: Array<{
    code: string;
    finding_type: string;
    severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
    issue_title: string;
    explanation: string;
    audit_impact: string;
    suggested_rewrite: string;
    cited_control_code: string;
  }>;
}

export interface BusinessMlAnalyzeResponse {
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
  governance_metadata: BusinessGovernanceMetadata;
  findings: BusinessMlFinding[];
  control_assessments: BusinessMlControlAssessment[];
  contradictions: BusinessMlContradiction[];
  sop_flow_audit: BusinessSopFlowAudit | null;
  metrics: {
    statements_count: number;
    persisted_statements?: number;
    persisted_contradictions?: number;
    controls_evaluated: number;
    contradiction_candidates?: number;
    nli_backend_used?: string;
    ocr_used: boolean;
    processing_ms: number;
  };
}

export interface BusinessDraftControlResponse {
  control_code: string;
  framework: string;
  statutory_reference: string;
  section_title: string;
  drafted_clause: string;
  disclaimer: string;
  provider_used: string;
}

export interface BusinessVersionDiffResponse {
  old_policy_id: string;
  new_policy_id: string;
  old_title: string;
  new_title: string;
  old_version: number;
  new_version: number;
  score_delta: {
    old_overall: number;
    new_overall: number;
    overall_delta: number;
    old_compliance: number;
    new_compliance: number;
    compliance_delta: number;
    old_clarity: number;
    new_clarity: number;
    clarity_delta: number;
    old_consistency: number;
    new_consistency: number;
    consistency_delta: number;
    old_governance: number;
    new_governance: number;
    governance_delta: number;
  };
  resolved_findings: Array<{
    finding_type: string;
    severity: string;
    issue_title: string;
    section_heading?: string | null;
    cited_control_code?: string | null;
  }>;
  persistent_findings: Array<{
    finding_type: string;
    severity: string;
    issue_title: string;
    section_heading?: string | null;
    cited_control_code?: string | null;
  }>;
  new_findings: Array<{
    finding_type: string;
    severity: string;
    issue_title: string;
    section_heading?: string | null;
    cited_control_code?: string | null;
  }>;
  control_transitions: Array<{
    control_code: string;
    framework: string;
    old_status: string;
    new_status: string;
    direction: "IMPROVED" | "REGRESSED";
  }>;
  clause_changes: Array<{
    change_type: "ADDED" | "REMOVED" | "MODIFIED";
    section_heading?: string | null;
    old_text?: string | null;
    new_text?: string | null;
    similarity_score?: number | null;
  }>;
  new_contradictions_count: number;
  summary: string;
}

const ML_ENGINE_URL = process.env.ML_ENGINE_URL ?? "http://127.0.0.1:8000";
const ML_SERVICE_TOKEN =
  process.env.ML_SERVICE_TOKEN ?? "clauzaguard-dev-service-token";

export async function analyzePolicyFileWithMl(params: {
  buffer: Buffer;
  filename: string;
  mimeType: string;
  workspaceId: string;
  policyId: string;
  category: string;
  targetFrameworks: string[];
  languageHint: string;
  checkCrossDocContradictions: boolean;
}): Promise<BusinessMlAnalyzeResponse> {
  const formData = new FormData();
  const blob = new Blob([new Uint8Array(params.buffer)], {
    type: params.mimeType || "application/pdf",
  });
  formData.append("file", blob, params.filename);
  formData.append("workspace_id", params.workspaceId);
  formData.append("policy_id", params.policyId);
  formData.append("category", params.category);
  formData.append("target_frameworks", JSON.stringify(params.targetFrameworks));
  formData.append("language_hint", params.languageHint);
  formData.append(
    "check_cross_doc_contradictions",
    String(params.checkCrossDocContradictions),
  );

  const response = await fetch(`${ML_ENGINE_URL}/v1/business/analyze/file`, {
    method: "POST",
    headers: { "X-Service-Token": ML_SERVICE_TOKEN },
    body: formData,
    cache: "no-store",
    signal: AbortSignal.timeout(240_000),
  });

  if (!response.ok) {
    const errText = await response.text();
    throw new Error(
      `Business ML analysis failed (${response.status}): ${errText}`,
    );
  }
  return (await response.json()) as BusinessMlAnalyzeResponse;
}

export async function analyzePolicyTextWithMl(params: {
  rawText: string;
  workspaceId: string;
  policyId: string;
  category: string;
  targetFrameworks: string[];
  languageHint: string;
  checkCrossDocContradictions: boolean;
}): Promise<BusinessMlAnalyzeResponse> {
  const response = await fetch(`${ML_ENGINE_URL}/v1/business/analyze/text`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Service-Token": ML_SERVICE_TOKEN,
    },
    body: JSON.stringify({
      raw_text: params.rawText,
      workspace_id: params.workspaceId,
      policy_id: params.policyId,
      category: params.category,
      target_frameworks: params.targetFrameworks,
      language_hint: params.languageHint,
      check_cross_doc_contradictions: params.checkCrossDocContradictions,
    }),
    cache: "no-store",
    signal: AbortSignal.timeout(180_000),
  });

  if (!response.ok) {
    const errText = await response.text();
    throw new Error(
      `Business wiki text analysis failed (${response.status}): ${errText}`,
    );
  }
  return (await response.json()) as BusinessMlAnalyzeResponse;
}

export async function draftMissingControlWithMl(params: {
  controlCode: string;
  language: "ro" | "en";
  industry?: string | null;
  existingNumberingStyle?: string | null;
  documentTitle?: string | null;
}): Promise<BusinessDraftControlResponse> {
  const response = await fetch(
    `${ML_ENGINE_URL}/v1/business/draft-missing-control`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Service-Token": ML_SERVICE_TOKEN,
      },
      body: JSON.stringify({
        control_code: params.controlCode,
        language: params.language,
        industry: params.industry ?? null,
        existing_numbering_style: params.existingNumberingStyle ?? null,
        document_title: params.documentTitle ?? null,
      }),
      cache: "no-store",
      signal: AbortSignal.timeout(60_000),
    },
  );

  if (!response.ok) {
    const errText = await response.text();
    throw new Error(
      `Missing control drafting failed (${response.status}): ${errText}`,
    );
  }
  return (await response.json()) as BusinessDraftControlResponse;
}

export async function diffPolicyVersionsWithMl(params: {
  oldPolicyId: string;
  newPolicyId: string;
}): Promise<BusinessVersionDiffResponse> {
  const response = await fetch(`${ML_ENGINE_URL}/v1/business/diff-versions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Service-Token": ML_SERVICE_TOKEN,
    },
    body: JSON.stringify({
      old_policy_id: params.oldPolicyId,
      new_policy_id: params.newPolicyId,
    }),
    cache: "no-store",
    signal: AbortSignal.timeout(60_000),
  });

  if (!response.ok) {
    const errText = await response.text();
    throw new Error(`Policy version diff failed (${response.status}): ${errText}`);
  }
  return (await response.json()) as BusinessVersionDiffResponse;
}
