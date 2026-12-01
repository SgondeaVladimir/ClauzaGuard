import type { DeadlineRadar, OmissionAudit } from "@clauzaguard/shared";

export interface MlEngineHealthResult {
  ok: boolean;
  latencyMs: number;
  statusCode?: number;
  version?: string;
  llmProvider?: string;
  pgvectorVersion?: string | null;
  error?: string;
}

export interface MlBoundingBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  page_width?: number | null;
  page_height?: number | null;
}

export interface MlCitedLaw {
  statute_code: string;
  article_number: string;
  snippet: string;
  relevance_score?: number | null;
}

export interface MlFinding {
  clause_index: number;
  section_heading?: string | null;
  original_text: string;
  page_number?: number | null;
  bounding_box?: MlBoundingBox | null;
  severity: "SAFE" | "CAUTION" | "ABUSIVE";
  classifier_confidence: number;
  trap_categories: string[];
  plain_explanation?: string | null;
  consumer_impact?: string | null;
  suggested_rewrite?: string | null;
  cited_laws: MlCitedLaw[];
}

export interface MlAnalyzeResponse {
  detected_language: "ro" | "en";
  risk_score: number;
  executive_summary: string;
  pii_redacted_count: number;
  low_quality_pages?: number[];
  metrics: {
    total_clauses: number;
    abusive_count: number;
    caution_count: number;
    safe_skipped_count?: number;
    missing_protections_count?: number;
    deadlines_count?: number;
    ocr_used: boolean;
    processing_ms: number;
    classifier_backend?: string;
    llm_provider_used?: string;
  };
  findings: MlFinding[];
  omission_audit?: OmissionAudit;
  deadline_radar?: DeadlineRadar;
}

export interface MlActionDraftResponse {
  subject_line: string;
  body_text: string;
  provider_used?: string;
}

const ML_ENGINE_URL = process.env.ML_ENGINE_URL ?? "http://127.0.0.1:8000";
const ML_SERVICE_TOKEN =
  process.env.ML_SERVICE_TOKEN ?? "clauzaguard-dev-service-token";

export async function checkMlHealth(): Promise<MlEngineHealthResult> {
  const start = Date.now();
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 3500);

  try {
    const response = await fetch(`${ML_ENGINE_URL}/v1/health`, {
      method: "GET",
      headers: {
        "X-Service-Token": ML_SERVICE_TOKEN,
      },
      cache: "no-store",
      signal: controller.signal,
    });

    const latencyMs = Date.now() - start;

    if (!response.ok) {
      return {
        ok: false,
        latencyMs,
        statusCode: response.status,
        error: `ML Engine responded with HTTP ${response.status}`,
      };
    }

    const payload = (await response.json()) as {
      status?: string;
      version?: string;
      llm_provider?: string;
      database?: { status?: string; pgvector_version?: string | null };
    };

    const isHealthy = payload.status === "ok";
    return {
      ok: isHealthy,
      latencyMs,
      statusCode: response.status,
      version: payload.version,
      llmProvider: payload.llm_provider,
      pgvectorVersion: payload.database?.pgvector_version ?? null,
      error: isHealthy
        ? undefined
        : "ML Engine is reachable, but its database check reported degraded status.",
    };
  } catch (err) {
    return {
      ok: false,
      latencyMs: Date.now() - start,
      error:
        err instanceof Error
          ? err.message
          : "Unable to reach Python ML Engine.",
    };
  } finally {
    clearTimeout(timeout);
  }
}

export async function analyzeFileWithMl(params: {
  buffer: Buffer;
  filename: string;
  mimeType: string;
  contractType: string;
  languageHint: string;
  enablePiiRedaction?: boolean;
}): Promise<MlAnalyzeResponse> {
  const formData = new FormData();
  const blob = new Blob([new Uint8Array(params.buffer)], {
    type: params.mimeType || "application/octet-stream",
  });
  formData.append("file", blob, params.filename);
  formData.append("contract_type", params.contractType);
  formData.append("language_hint", params.languageHint);
  formData.append(
    "enable_pii_redaction",
    String(params.enablePiiRedaction ?? true),
  );

  const response = await fetch(`${ML_ENGINE_URL}/v1/analyze/file`, {
    method: "POST",
    headers: {
      "X-Service-Token": ML_SERVICE_TOKEN,
    },
    body: formData,
    cache: "no-store",
    signal: AbortSignal.timeout(180_000),
  });

  if (!response.ok) {
    const errText = await response.text();
    throw new Error(
      `ML Engine file analysis failed (${response.status}): ${errText}`,
    );
  }

  return (await response.json()) as MlAnalyzeResponse;
}

export async function analyzeTextWithMl(params: {
  rawText: string;
  contractType: string;
  languageHint: string;
  url?: string;
  enablePiiRedaction?: boolean;
}): Promise<MlAnalyzeResponse> {
  const response = await fetch(`${ML_ENGINE_URL}/v1/analyze/text`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Service-Token": ML_SERVICE_TOKEN,
    },
    body: JSON.stringify({
      url: params.url,
      raw_text: params.rawText,
      contract_type: params.contractType,
      language_hint: params.languageHint,
      enable_pii_redaction: params.enablePiiRedaction ?? true,
    }),
    cache: "no-store",
    signal: AbortSignal.timeout(90_000),
  });

  if (!response.ok) {
    const errText = await response.text();
    throw new Error(
      `ML Engine text analysis failed (${response.status}): ${errText}`,
    );
  }

  return (await response.json()) as MlAnalyzeResponse;
}

export async function generateActionWithMl(params: {
  draftType: "NEGOTIATION_EMAIL" | "ANPC_COMPLAINT" | "WITHDRAWAL_NOTICE";
  language: "ro" | "en";
  tone: "polite" | "firm";
  findings: Array<{
    section_heading?: string | null;
    original_text: string;
    severity: string;
    plain_explanation?: string | null;
    suggested_rewrite?: string | null;
    cited_laws: MlCitedLaw[];
  }>;
  missingProtections?: Array<{
    code: string;
    title: string;
    importance: string;
    suggested_clause: string;
    legal_basis: { statute_code: string; article_number: string };
  }>;
}): Promise<MlActionDraftResponse> {
  const response = await fetch(`${ML_ENGINE_URL}/v1/generate-action`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Service-Token": ML_SERVICE_TOKEN,
    },
    body: JSON.stringify({
      draft_type: params.draftType,
      language: params.language,
      tone: params.tone,
      findings: params.findings,
      missing_protections: params.missingProtections ?? [],
    }),
    cache: "no-store",
    signal: AbortSignal.timeout(45_000),
  });

  if (!response.ok) {
    const errText = await response.text();
    throw new Error(
      `ML Engine draft generation failed (${response.status}): ${errText}`,
    );
  }

  return (await response.json()) as MlActionDraftResponse;
}
