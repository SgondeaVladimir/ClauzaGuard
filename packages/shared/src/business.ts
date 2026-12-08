import { z } from "zod";

export const WORKSPACE_MODES = ["CONSUMER", "BUSINESS"] as const;
export type WorkspaceMode = (typeof WORKSPACE_MODES)[number];
export type AppMode = "consumer" | "business";

export const POLICY_CATEGORIES = [
  "IT_SECURITY_POLICY",
  "HR_INTERNAL_REGULATION",
  "PRIVACY_GDPR_POLICY",
  "PROCEDURE_SOP",
  "INCIDENT_RUNBOOK",
  "VENDOR_SUPPLY_CHAIN_POLICY",
  "GENERAL_GOVERNANCE",
] as const;

export const COMPLIANCE_FRAMEWORKS = [
  "NIS2_RO",
  "ISO_27001_2022",
  "GDPR_CORP",
  "CODUL_MUNCII_RO",
  "SOP_QUALITY",
] as const;

export const POLICY_FINDING_TYPES = [
  "AMBIGUOUS_VAGUE",
  "MISSING_OWNER",
  "MISSING_SLA",
  "UNVERIFIABLE_CONTROL",
  "OUTDATED_REFERENCE",
  "BROKEN_PROCESS_STEP",
  "LEGAL_NON_COMPLIANCE",
  "MISSING_METADATA",
] as const;

export const FINDING_SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"] as const;

export const CONTROL_COVERAGE_STATUSES = [
  "COVERED",
  "PARTIAL",
  "MISSING",
  "CONFLICTING",
] as const;

export const WorkspaceModeSchema = z.enum(WORKSPACE_MODES);
export const AppModeSchema = z.enum(["consumer", "business"]);
export const PolicyCategorySchema = z.enum(POLICY_CATEGORIES);
export const ComplianceFrameworkSchema = z.enum(COMPLIANCE_FRAMEWORKS);
export const PolicyFindingTypeSchema = z.enum(POLICY_FINDING_TYPES);
export const FindingSeveritySchema = z.enum(FINDING_SEVERITIES);
export const ControlCoverageStatusSchema = z.enum(CONTROL_COVERAGE_STATUSES);

export type PolicyCategory = z.infer<typeof PolicyCategorySchema>;
export type ComplianceFramework = z.infer<typeof ComplianceFrameworkSchema>;
export type PolicyFindingType = z.infer<typeof PolicyFindingTypeSchema>;
export type FindingSeverity = z.infer<typeof FindingSeveritySchema>;
export type ControlCoverageStatus = z.infer<typeof ControlCoverageStatusSchema>;

export const CreateWorkspaceRequestSchema = z.object({
  name: z.string().trim().min(2, "Workspace name must be at least 2 characters").max(120),
  industry: z.string().trim().max(80).optional().nullable(),
  defaultFrameworks: z
    .array(ComplianceFrameworkSchema)
    .min(1, "Select at least one framework")
    .default(["NIS2_RO", "ISO_27001_2022"]),
});

export const UpdateUserModeRequestSchema = z.object({
  mode: AppModeSchema.optional(),
  preferredMode: WorkspaceModeSchema.optional(),
});

export function toAppMode(mode: WorkspaceMode | string | null | undefined): AppMode {
  return mode === "BUSINESS" || mode === "business" ? "business" : "consumer";
}

export function toWorkspaceMode(mode: AppMode | WorkspaceMode | string | null | undefined): WorkspaceMode {
  return mode === "business" || mode === "BUSINESS" ? "BUSINESS" : "CONSUMER";
}

export type ReadinessBand = "AUDIT_READY" | "MODERATE_GAPS" | "CRITICAL_GAPS";

/** Higher is better for Business Mode Audit Readiness Score (0-100). */
export function getReadinessBand(score: number): ReadinessBand {
  if (score >= 80) return "AUDIT_READY";
  if (score >= 55) return "MODERATE_GAPS";
  return "CRITICAL_GAPS";
}

export const COMPLIANCE_FRAMEWORK_META: Record<
  ComplianceFramework,
  { label: string; shortLabel: string; reference: string; description: string }
> = {
  NIS2_RO: {
    label: "NIS2 Romania",
    shortLabel: "NIS2 RO",
    reference: "OUG 155/2024 & Legea 124/2025",
    description: "DNSC incident reporting (24h/72h), risk management, supply-chain security & governance.",
  },
  ISO_27001_2022: {
    label: "ISO/IEC 27001:2022",
    shortLabel: "ISO 27001",
    reference: "Annex A (A.5–A.8)",
    description: "Organizational, People, Physical & Technological information security controls.",
  },
  GDPR_CORP: {
    label: "GDPR Corporate",
    shortLabel: "GDPR",
    reference: "EU Reg. 2016/679",
    description: "72h breach notification, retention schedules, DPO governance & employee data rights.",
  },
  CODUL_MUNCII_RO: {
    label: "Codul Muncii RO",
    shortLabel: "Codul Muncii",
    reference: "Legea 53/2003 Art. 241–246",
    description: "Mandatory Regulament Intern chapters, disciplinary procedures & lawful sanctions.",
  },
  SOP_QUALITY: {
    label: "SOP Operational Quality",
    shortLabel: "SOP Quality",
    reference: "Operational Excellence",
    description: "Framework-agnostic audit of triggers, role ownership, SLAs, fallbacks & handoffs.",
  },
};

export const POLICY_CATEGORY_META: Record<
  PolicyCategory,
  { label: string; subtitle: string }
> = {
  IT_SECURITY_POLICY: {
    label: "IT Security Policy",
    subtitle: "Access control, backups, incident response & NIS2/ISO",
  },
  HR_INTERNAL_REGULATION: {
    label: "HR Regulament Intern",
    subtitle: "Workplace discipline, rights, safety & Codul Muncii Art. 242",
  },
  PRIVACY_GDPR_POLICY: {
    label: "GDPR Privacy Policy",
    subtitle: "Data retention, breach workflows & DPO responsibilities",
  },
  PROCEDURE_SOP: {
    label: "Operational SOP",
    subtitle: "Step-by-step procedures, approvals & cross-team handoffs",
  },
  INCIDENT_RUNBOOK: {
    label: "Incident Runbook",
    subtitle: "Playbooks, escalation paths, SLAs & recovery fallbacks",
  },
  VENDOR_SUPPLY_CHAIN_POLICY: {
    label: "Vendor & Supply Chain",
    subtitle: "Third-party risk, security clauses & supplier oversight",
  },
  GENERAL_GOVERNANCE: {
    label: "General Governance",
    subtitle: "Corporate standards, guidelines & internal charters",
  },
};

export const BUSINESS_AUDIT_DISCLAIMER = {
  ro: "ClauzaGuard Business oferă pre-audit automatizat asistat de AI pentru identificarea lacunelor și inconsistențelor documentare; nu înlocuiește un audit oficial de certificare ISO/DNSC sau consultanța juridică de specialitate.",
  en: "ClauzaGuard Business provides AI-assisted automated pre-audits to surface documentation gaps and inconsistencies; it does not replace an official ISO/DNSC certification audit or qualified legal counsel.",
} as const;
