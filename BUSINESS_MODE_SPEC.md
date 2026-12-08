# Project Specification Addendum: ClauzaGuard Business Mode (`BUSINESS_MODE_SPEC.md`)

> **Instructions for Coding AI:** This specification extends the existing ClauzaGuard codebase defined in `PROJECT_SPEC.md` by adding a completely separate **Business / Corporate Policy & Procedure Audit Mode**.
> **CRITICAL NON-REGRESSION RULE:** Do **not** alter, delete, or break any existing Consumer Mode routes, database columns, ML pipelines, or prompts. All Business Mode features must be built **additively** behind dedicated namespaces (`/business/*`, `/api/business/*`, `/v1/business/*`, and separate Prisma models). Execute strictly in the phased order defined in **Section 9**, verifying each phase's acceptance criteria before advancing.

---

## 1. Product Vision & Dual-Mode Isolation

**ClauzaGuard Business Mode** transforms the underlying document-intelligence engine into an internal **Governance, Risk, Compliance (GRC), and Operational Quality Auditor** for company policies, IT security standards, HR regulations (*Regulament Intern*), and Standard Operating Procedures (SOPs).

Instead of hunting for predatory consumer "fine print," Business Mode audits internal corporate documents for **regulatory compliance gaps, unauditable vague wording, missing role accountability, broken operational handoffs, stale metadata, and contradictions across company policies**.

### Mode Isolation Rules

1. **Zero Data Cross-Contamination:** Consumer contracts remain in the existing `Document` / `ClauseFinding` tables. Corporate policies live in dedicated `CorporateWorkspace`, `PolicyDocument`, `PolicyFinding`, `ComplianceControl`, and `PolicyContradiction` tables.
2. **Independent RAG Corpora:** Consumer Mode queries consumer protection statutes (`LEGEA_193_2000`, `OUG_34_2014`, residential lease articles). Business Mode queries selectable corporate compliance frameworks (`NIS2_RO`, `ISO_27001_2022`, `GDPR_CORP`, `CODUL_MUNCII_RO`, `SOP_QUALITY`).
3. **Separate Prompt & Scoring Logic:** Consumer Mode calculates a *Consumer Trap Risk Score* (lower is better). Business Mode calculates an **Audit Readiness Score** (0–100, **higher is better**).

---

## 2. Mode Switcher & Visual Identity Separation

Users must immediately recognize whether they are auditing a personal contract or a corporate policy.

### A. Global Mode Switcher Component (`WorkspaceModeSwitch.tsx`)

* **Placement:** Top navigation bar, centered or left-aligned next to the logo, visible on all authenticated pages.
* **Interaction:** A segmented pill switch with distinct icons and labels:
* **Personal** (`ShieldCheck` icon — Consumer Contracts)
* **Business** (`Building2` icon — Policies & SOPs)


* **State Persistence:** Store the active mode in `localStorage` (`clauzaguard_mode`) and sync with `User.preferredMode` in PostgreSQL. Switching modes navigates cleanly between `/` (or `/dashboard`) and `/business/dashboard` and updates a root attribute `<html data-mode="consumer" | "business">`.

### B. Distinct Visual Themes (CSS Custom Properties via `data-mode`)

| Visual Element | Consumer Mode (`data-mode="consumer"`) | Business Mode (`data-mode="business"`) |
| --- | --- | --- |
| **Brand Subtitle** | `ClauzaGuard` (Personal) | `ClauzaGuard` + **`BUSINESS`** badge |
| **Primary Accent Color** | Emerald / Indigo (`#4F46E5` / `#10B981`) | Deep Slate Navy / Steel Blue (`#0F172A` / `#0284C7`) with Amber highlights |
| **Surface Tone** | Crisp white / warm soft gray (`#F9FAFB`) | Structured cool slate (`#F1F5F9` light / `#0B1120` dark header bar) |
| **Top Status Strip** | Hidden (clean consumer feel) | Subtle 3px top accent border + compact context bar showing active **Workspace Name** & **Target Frameworks** |
| **Primary Score Widget** | **Risk Score** (0 = Safe Green → 100 = Danger Red) | **Audit Readiness Score** (100 = Audit-Ready Green → 0 = Critical Gaps Red) |
| **Action CTAs** | "Negotiation Email" / "ANPC Complaint" | "Apply Redline Rewrites" / "Export Compliance Matrix" / "Remediation Plan" |

### C. Chrome Extension Behavior (Optional Phase B7)

* Keep the Chrome Extension defaulting to **Consumer Mode** for public websites.
* Add a compact mode toggle inside the Extension Side Panel allowing Business users to switch to **Policy Mode** to audit internal web-hosted SOPs on **Confluence, Notion, SharePoint, or Google Docs**.

---

## 3. Complete Corporate Policy & Procedure Analysis Capabilities

Every uploaded policy, guideline, or SOP runs through **seven analytical lenses**. Each capability below maps directly to concrete ML/code modules in Section 4.

### 1. Governance Metadata & Document Hygiene Audit

Auditors routinely flag incomplete governance headers before reading paragraph one. Extract and verify:

* **Mandatory Metadata Fields:** Document ID, Title, Version Number, Owner Role, Approver Role, Effective Date, Last Reviewed Date, Next Review Date, Confidentiality Classification (*Public / Internal / Confidential / Restricted*), and Target Audience/Scope.
* **Staleness & Review Alerts:** Flag documents with no review date or whose review date is overdue (more than 12 months old).
* **Repealed / Outdated Reference Check:** Flag references to obsolete standards or laws (e.g., `ISO 27001:2013` instead of `2022`, `Legea 362/2018` NIS1 instead of `OUG 155/2024` / `Legea 124/2025` NIS2, `Legea 677/2001` instead of GDPR).

### 2. Multi-Framework Compliance & Control Gap Mapping

Users select one or more compliance packs before scanning:

* **`NIS2_RO` (Romania / EU Cybersecurity):** Transposed via **OUG nr. 155/2024** and approved with amendments by **Legea nr. 124/2025**, plus **DNSC** implementing orders. Checks coverage for risk management measures (Art. 11), mandatory incident reporting timelines (24h early warning / 72h notification to DNSC), business continuity & tested backups, supply-chain security, MFA/access control, NIS officer appointment, and management/staff cybersecurity training obligations (Art. 14).
* **`ISO_27001_2022` (Information Security):** Checks policy alignment against Organizational, People, Physical, and Technological Annex A control themes (A.5–A.8).
* **`GDPR_CORP` (EU Data Protection):** Checks lawful basis definitions, 72-hour breach reporting (Art. 33), data retention periods, Data Protection Officer (DPO) contact paths, employee monitoring proportionality, and access/erasure handling workflows.
* **`CODUL_MUNCII_RO` (Romanian HR / *Regulament Intern*):** Based on **Legea nr. 53/2003, Art. 241–246**. Verifies presence of all mandatory chapters under **Art. 242**: workplace health & safety, non-discrimination & dignity protection, employer/employee rights & obligations, workplace discipline rules, disciplinary offenses & lawful sanctions, formal disciplinary investigation procedure, and professional evaluation criteria. Flags unlawful penalties (e.g., unpermitted salary fines or skipped disciplinary hearings).
* **`SOP_QUALITY` (Framework-Agnostic Operational Excellence):** Checks pure procedural quality for any department (IT, Finance, Logistics, Operations) without requiring a legal framework.

**Output:** Every control in the selected framework(s) is scored as `COVERED`, `PARTIAL`, `MISSING`, or `CONFLICTING`, linked directly to exact document page numbers and bounding boxes.

### 3. Unauditable & Vague Language Detector (Accountability Audit)

Detects language that makes a policy impossible to enforce or audit:

* **Weak Modal Verbs (Normative Strength):** Flags non-binding phrasing (*"should"*, *"may"*, *"tries to"*, *"ideally"*, *"ar trebui"*, *"se recomandă"*, *"după caz"*) in mandatory control statements instead of binding terms (*"must"*, *"shall"*, *"este obligat să"*).
* **Missing Role Ownership (Orphaned Obligations):** Flags passive voice or ambiguous actors (*"Backups are checked regularly"*, *"The relevant team handles alerts"*) where no concrete role (`CISO`, `IT Administrator`, `DPO`, `HR Manager`) is assigned.
* **Missing Concrete SLAs & Frequencies:** Flags subjective timeframes (*"promptly"*, *"periodically"*, *"as soon as possible"*, *"în cel mai scurt timp"*, *"periodic"*) lacking measurable numbers (e.g., *"within 4 hours"*, *"every 90 days"*).
* **Unverifiable / Missing Audit Evidence:** Flags required actions that do not specify what proof or log artifact must be retained to prove compliance during an external audit.

### 4. Internal & Cross-Document Contradiction Engine (NLI + Vector Clustering)

Catches conflicting corporate rules both **inside a single policy** and **across the company's entire Policy Library**:

* **Example Intra-Document Conflict:** Section 3 states *"Passwords expire every 90 days,"* while Section 8 states *"Passwords do not expire unless compromise is suspected."*
* **Example Cross-Document Conflict:** The *Access Control Policy* requires quarterly privileged access reviews, while the *IT Onboarding/Offboarding SOP* schedules annual reviews.
* **How it works technically:** Embeds every normative statement with `BAAI/bge-m3`, retrieves top semantically similar statements across the current document and workspace library, and scores pairs using a multilingual **Natural Language Inference (NLI) Cross-Encoder** (`MoritzLaurer/mDeBERTa-v3-base-mnli-xnli`) to flag high-probability contradictions (`contradiction_score > 0.78`) verified by grounded LLM reasoning to eliminate false positives.

### 5. Operational Process & SOP Logic Checker (For Procedures)

When `documentCategory` is `PROCEDURE_SOP` or `INCIDENT_RUNBOOK`, extracts sequential steps and validates execution resilience:

* **Missing Trigger / Entry & Exit Criteria:** Does the SOP state what starts the process and what defines "Done"?
* **Single Point of Failure / Missing Escalation:** Flags approval or incident steps that have no fallback owner if the primary person is unreachable or on leave.
* **Missing Exception Handling:** Flags linear happy-path steps that omit what to do when a verification, restore, or approval fails.
* **Unassigned Handoffs:** Detects transitions between departments (e.g., HR → IT during employee offboarding) with no defined ticketing channel or SLA.

### 6. Audit-Ready Redline Rewrites, Missing Clause Drafter & Exports

* **Inline Redline Diff:** For every `WEAK_LANGUAGE`, `PARTIAL`, or `CONFLICTING` finding, displays a side-by-side redline diff (strikethrough original text vs. highlighted audit-ready rewrite with placeholders like `[Insert Role]` or `[Insert SLA]`).
* **Missing Control Boilerplate Generator:** For any `MISSING` framework control (e.g., missing DNSC 24h notification section), generates a ready-to-insert policy subsection in Romanian or English tailored to the document's existing tone and numbering style.
* **Exportable Deliverables:**
1. **Compliance Mapping Matrix (`.csv` / `.xlsx`):** Control ID | Requirement | Status | Matched Policy Section | Evidence Snippet | Remediation Needed.
2. **Executive Audit Report (`.md` / `.pdf`):** Readiness score breakdown, top critical gaps, contradiction log, and prioritized 30/60/90-day remediation roadmap.



### 7. Corporate Policy Library & Version Comparison (V1 vs. V2)

* Users organize policies inside a **Corporate Workspace** (e.g., *"Acme SRL — IT & Compliance"*).
* Uploading a revised version (`v2`) of an existing policy runs a **Semantic Policy Diff** (matching clauses by `BAAI/bge-m3` similarity), reporting:
* Score delta (e.g., `Audit Readiness: 54 → 88`).
* Resolved gaps vs. still-open gaps.
* Newly introduced ambiguities or contradictions against other library policies.



---

## 4. The 6-Stage Corporate AI/ML Pipeline (`services/ml-engine`)

Reuse the existing Docling singleton, `BAAI/bge-m3` embedder, and PostgreSQL `pgvector` connection from `PROJECT_SPEC.md`. Add a dedicated corporate pipeline under `services/ml-engine/app/business_pipeline/`.

### Stage B1: Layout-Aware Parsing & Governance Header Extraction

* Reuse `ocr_parser.py` (Docling `iso:ro` / `iso:en`) preserving tables (critical for RACI matrices and revision history tables), numbered headings, and bounding boxes.
* Run `metadata_extractor.py` on Page 1–2 and document headers/footers/tables to extract `PolicyMetadata` (version, owner, approver, effective date, review date, classification, referenced laws) and compute staleness/missing-header flags deterministically.

### Stage B2: Corporate Secret & PII Scrubber (`corp_scrubber.py`)

Extends `pii_scrubber.py` with enterprise confidentiality patterns redacted *locally* before any external LLM call:

* Internal IPv4/IPv6 & CIDR ranges (`10.x.x.x`, `172.16-31.x.x`, `192.168.x.x`) → `[INTERNAL_IP]`
* Secrets / API keys / JWTs / connection strings → `[SECRET_REDACTED]`
* Internal hostnames/AD domains (`*.corp.local`, `srv-*`) → `[INTERNAL_HOST]`
* Romanian CUI/CIF, employee names, emails, phone numbers, CNPs → `[CORP_ENTITY]` / `[EMPLOYEE_PII]`

### Stage B3: Normative Rule-Quality Classifier (`policy_classifier.py`)

Segment the document into **Policy Statements** (preserving parent section path, e.g., `4.2 Backup & Recovery > 4.2.1 Restore Testing`). Score each statement using a hybrid **Deterministic Linguistic Rule Engine + Fine-Tuned Multilingual Transformer (`xlm-roberta-base`)**:

* **Deterministic Pass (Zero-Latency, Explainable):**
* Regex/lexicon checks in Romanian and English for weak modals (`should`, `may`, `might`, `ar trebui`, `se poate`, `opțional`), vague time markers (`periodically`, `promptly`, `timely`, `periodic`, `în timp util`, `cât mai curând`), and passive constructions without actor nouns.


* **ML Multi-Label Classification Pass:**
* Predicts statement type (`OBLIGATION`, `PROCEDURE_STEP`, `DEFINITION`, `ROLE_RESPONSIBILITY`, `EXCEPTION`, `METADATA`) and defect labels (`AMBIGUOUS_VAGUE`, `MISSING_OWNER`, `MISSING_SLA`, `UNVERIFIABLE_CONTROL`, `LEGAL_CONFLICT_RISK`, `BROKEN_PROCESS_STEP`).
* Calibrated probabilities via Temperature Scaling (reusing calibration helper from Consumer Mode).



### Stage B4: Hybrid Compliance Control Gap Mapper (`gap_mapper.py`)

Instead of only searching "statement → law" (like Consumer Mode), Business Mode runs **Bidirectional Coverage Mapping** ("framework control → policy statements"):

1. Load all active `ComplianceControl` records for the user's selected frameworks (e.g., 25 core controls for `NIS2_RO`, 10 mandatory sections for `CODUL_MUNCII_RO` Art. 242, 35 key controls for `ISO_27001_2022`).
2. For each control, run hybrid retrieval (`BAAI/bge-m3` cosine similarity + PostgreSQL full-text search via RRF) against the **current document's embedded statements** (plus optional linked workspace policies).
3. Top-3 candidate policy statements are evaluated against the control's mandatory acceptance criteria to assign:
* `COVERED` (explicit binding rule + owner/timeframe present)
* `PARTIAL` (topic mentioned, but missing specific threshold, owner, or sub-requirement—e.g., mentions incident reporting but omits the 24h DNSC early warning)
* `MISSING` (no semantic match above threshold `0.58` or verified absent)
* `CONFLICTING` (policy explicitly violates the statutory requirement)



### Stage B5: Intra-Document & Cross-Document Contradiction Engine (`contradiction_engine.py`)

1. **Candidate Pair Generation (Fast Vector Filtering):**
* Select all statements classified as `OBLIGATION`, `PROCEDURE_STEP`, or `ROLE_RESPONSIBILITY`.
* Compute pairwise cosine similarity within the document and against `PolicyStatement` vectors from other active policies in the same `CorporateWorkspace`.
* Keep pairs with similarity between `0.62` and `0.94` (high topical overlap, excluding verbatim duplicates) OR pairs sharing matching numeric/entity topics (e.g., both mention *passwords*, *backups*, *retention*, *days/hours*, *approval*).


2. **NLI Cross-Encoder Filtering:**
* Score candidate pairs locally using `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` (supports Romanian & English natively).
* Retain pairs where `P(contradiction) > 0.72`.


3. **LLM Contradiction Verification:**
* Send only top-K filtered candidate pairs (max 15 pairs/doc) to the LLM to verify whether a genuine operational/numeric conflict exists (filtering out legitimate exceptions, such as different rules for *Standard Users* vs. *Privileged Admins*).



### Stage B6: Grounded Synthesis, SOP Logic Audit & Deterministic Readiness Score

* **LLM Grounded Outputs (Strict JSON Schema):**
* Generates redline rewrites for flagged policy defects.
* Generates missing-control boilerplate drafts.
* Runs SOP procedural resilience check if `documentCategory` is `PROCEDURE_SOP` or `INCIDENT_RUNBOOK`.


* **Deterministic Audit Readiness Score (0–100):** Computed strictly in Python as a weighted composite of four transparent sub-scores:

$$\text{ReadinessScore} = \text{round}\left(0.45 \cdot S_{\text{compliance}} + 0.25 \cdot S_{\text{clarity}} + 0.15 \cdot S_{\text{consistency}} + 0.15 \cdot S_{\text{governance}}\right)$$

Where:

* $S_{\text{compliance}} \in [0, 100]$: Percentage of selected framework controls rated `COVERED` (1.0 credit), `PARTIAL` (0.45 credit), `MISSING`/`CONFLICTING` (0.0 credit). (If `SOP_QUALITY` only, replaced by SOP procedural completeness score.)
* $S_{\text{clarity}} \in [0, 100]$: $\max\left(0,\; 100 - 100 \cdot \frac{1.5 \cdot N_{\text{critical\_vague}} + 0.7 \cdot N_{\text{minor\_vague}}}{\max(1,\; N_{\text{obligations}})}\right)$
* $S_{\text{consistency}} \in [0, 100]$: $\max(0,\; 100 - 20 \cdot N_{\text{high\_contradictions}} - 8 \cdot N_{\text{medium\_contradictions}})$
* $S_{\text{governance}} \in [0, 100]$: Percentage of mandatory governance metadata fields present and non-expired (plus penalty for repealed statutory references).

---

## 5. Additive Database Schema (`packages/database/prisma/schema.prisma`)

Append these models and enums to the existing Prisma schema. Only add one optional column (`preferredMode`) and one relation (`corporateWorkspaces`) to the existing `User` model.

```prisma
// === ADDITIVE BUSINESS MODE ENUMS & MODELS ===

enum WorkspaceMode {
  CONSUMER
  BUSINESS
}

enum PolicyCategory {
  IT_SECURITY_POLICY
  HR_INTERNAL_REGULATION // Regulament Intern
  PRIVACY_GDPR_POLICY
  PROCEDURE_SOP
  INCIDENT_RUNBOOK
  VENDOR_SUPPLY_CHAIN_POLICY
  GENERAL_GOVERNANCE
}

enum ComplianceFramework {
  NIS2_RO
  ISO_27001_2022
  GDPR_CORP
  CODUL_MUNCII_RO
  SOP_QUALITY
}

enum PolicyFindingType {
  AMBIGUOUS_VAGUE
  MISSING_OWNER
  MISSING_SLA
  UNVERIFIABLE_CONTROL
  OUTDATED_REFERENCE
  BROKEN_PROCESS_STEP
  LEGAL_NON_COMPLIANCE
  MISSING_METADATA
}

enum FindingSeverity {
  CRITICAL
  HIGH
  MEDIUM
  LOW
}

enum ControlCoverageStatus {
  COVERED
  PARTIAL
  MISSING
  CONFLICTING
}

// Add to existing User model:
// preferredMode       WorkspaceMode        @default(CONSUMER)
// corporateWorkspaces CorporateWorkspace[]

model CorporateWorkspace {
  id                  String                @id @default(cuid())
  ownerId             String
  owner               User                  @relation(fields: [ownerId], references: [id], onDelete: Cascade)
  name                String                // e.g., "Default Company Workspace"
  industry            String?               // e.g., "IT", "Healthcare", "Logistics", "Finance"
  defaultFrameworks   ComplianceFramework[]
  policies            PolicyDocument[]
  contradictions      PolicyContradiction[]
  createdAt           DateTime              @default(now())
  updatedAt           DateTime              @updatedAt

  @@index([ownerId])
}

model PolicyDocument {
  id                     String                 @id @default(cuid())
  workspaceId            String
  workspace              CorporateWorkspace     @relation(fields: [workspaceId], references: [id], onDelete: Cascade)
  parentPolicyId         String?                // Points to previous version for V1 -> V2 diffing
  parentPolicy           PolicyDocument?        @relation("PolicyVersions", fields: [parentPolicyId], references: [id])
  childVersions          PolicyDocument[]       @relation("PolicyVersions")
  versionNumber          Int                    @default(1)
  title                  String
  category               PolicyCategory         @default(GENERAL_GOVERNANCE)
  language               String                 @default("ro")
  targetFrameworks       ComplianceFramework[]
  status                 ScanStatus             @default(QUEUED)
  readinessScore         Int?                   // 0 to 100 overall
  complianceSubScore     Int?
  claritySubScore        Int?
  consistencySubScore    Int?
  governanceSubScore     Int?
  executiveSummary       String?                @db.Text
  metadataJson           Json?                  // Extracted owner, approver, dates, version, stale flags
  sopFlowAuditJson       Json?                  // Entry/exit criteria, escalation gaps, handoff issues
  secretsRedactedCount   Int                    @default(0)
  fileStorageKey         String?
  errorMessage           String?
  statements             PolicyStatement[]
  findings               PolicyFinding[]
  controlAssessments     ControlAssessment[]
  contradictionsAsSource PolicyContradiction[]  @relation("SourcePolicy")
  contradictionsAsTarget PolicyContradiction[]  @relation("TargetPolicy")
  createdAt              DateTime               @default(now())
  updatedAt              DateTime               @updatedAt

  @@index([workspaceId, createdAt])
}

model PolicyStatement {
  id              String                      @id @default(cuid())
  policyId        String
  policy          PolicyDocument              @relation(fields: [policyId], references: [id], onDelete: Cascade)
  statementIndex  Int
  sectionHeading  String?
  statementType   String                      // OBLIGATION | PROCEDURE_STEP | ROLE_RESPONSIBILITY | DEFINITION
  text            String                      @db.Text
  pageNumber      Int?
  boundingBoxJson Json?
  embedding       Unsupported("vector(1024)") // BAAI/bge-m3 embedding for gap mapping & contradictions

  @@index([policyId])
}

model PolicyFinding {
  id                String            @id @default(cuid())
  policyId          String
  policy            PolicyDocument    @relation(fields: [policyId], references: [id], onDelete: Cascade)
  statementIndex    Int?
  sectionHeading    String?
  originalText      String?           @db.Text
  pageNumber        Int?
  boundingBoxJson   Json?
  findingType       PolicyFindingType
  severity          FindingSeverity
  confidence        Float
  issueTitle        String
  explanation       String            @db.Text
  auditImpact       String            @db.Text
  suggestedRewrite  String?           @db.Text // Audit-ready replacement wording
  suggestedOwner    String?           // e.g., "CISO", "HR Manager", "IT Ops Lead"
  remediationEffort String?           // "QUICK_WIN" | "MODERATE" | "STRUCTURAL"
  citedControlCode  String?           // e.g., "NIS2-RO-ART11-B", "CM-ART242-D"

  @@index([policyId, severity])
}

model ComplianceControl {
  id                 String                      @id @default(cuid())
  framework          ComplianceFramework
  controlCode        String                      @unique // e.g., "NIS2_RO_ART13_24H", "ISO27001_A5_24", "CM_ART242_F"
  title              String
  category           String                      // e.g., "Incident Response", "Access Control", "Disciplinary Rules"
  language           String                      @default("ro")
  requirementText    String                      @db.Text
  mandatoryCriteria  String[]                    // Checklist items required for COVERED status
  statutoryReference String                      // e.g., "OUG 155/2024 Art. 13 + Legea 124/2025"
  embedding          Unsupported("vector(1024)")
  assessments        ControlAssessment[]

  @@index([framework])
}

model ControlAssessment {
  id                    String                @id @default(cuid())
  policyId              String
  policy                PolicyDocument        @relation(fields: [policyId], references: [id], onDelete: Cascade)
  controlId             String
  control               ComplianceControl     @relation(fields: [controlId], references: [id], onDelete: Cascade)
  status                ControlCoverageStatus
  matchedSection        String?
  matchedStatementIndex Int?
  evidenceSnippet       String?               @db.Text
  gapExplanation        String?               @db.Text
  draftedClause         String?               @db.Text // Auto-drafted policy subsection when MISSING/PARTIAL

  @@unique([policyId, controlId])
  @@index([policyId, status])
}

model PolicyContradiction {
  id                 String             @id @default(cuid())
  workspaceId        String
  workspace          CorporateWorkspace @relation(fields: [workspaceId], references: [id], onDelete: Cascade)
  sourcePolicyId     String
  sourcePolicy       PolicyDocument     @relation("SourcePolicy", fields: [sourcePolicyId], references: [id], onDelete: Cascade)
  targetPolicyId     String             // Equals sourcePolicyId if intra-document contradiction
  targetPolicy       PolicyDocument     @relation("TargetPolicy", fields: [targetPolicyId], references: [id], onDelete: Cascade)
  isCrossDocument    Boolean            @default(false)
  sourceSection      String?
  sourceExcerpt      String             @db.Text
  targetSection      String?
  targetExcerpt      String             @db.Text
  nliScore           Float              // Calibrated NLI contradiction probability
  severity           FindingSeverity
  conflictSummary    String             @db.Text
  recommendedFix     String             @db.Text
  resolved           Boolean            @default(false)
  createdAt          DateTime           @default(now())

  @@index([workspaceId, isCrossDocument])
}

```

### Additive Vector Index SQL

```sql
CREATE INDEX IF NOT EXISTS policy_statement_embedding_hnsw_idx
ON "PolicyStatement"
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS compliance_control_embedding_hnsw_idx
ON "ComplianceControl"
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

ALTER TABLE "PolicyStatement"
ADD COLUMN IF NOT EXISTS search_vector tsvector
GENERATED ALWAYS AS (
  to_tsvector('romanian', coalesce("sectionHeading", '') || ' ' || coalesce("text", ''))
) STORED;

CREATE INDEX IF NOT EXISTS policy_statement_fts_idx
ON "PolicyStatement" USING GIN (search_vector);

```

---

## 6. API Contracts (Business Mode Namespace)

### Python ML Microservice (`services/ml-engine`, `/v1/business/*`)

#### 1. `POST /v1/business/analyze/file`

Executes Stages B1–B6 on an uploaded corporate policy/SOP PDF or DOCX.

* **Request (`multipart/form-data`):**
* `file`: PDF or DOCX
* `workspace_id`: string (used to fetch existing workspace `PolicyStatement` embeddings for cross-document contradiction checks)
* `category`: `PolicyCategory` enum
* `target_frameworks`: JSON array (e.g. `["NIS2_RO", "ISO_27001_2022"]`)
* `language_hint`: `"ro" | "en" | "auto"`
* `check_cross_doc_contradictions`: boolean (`true` by default)


* **Response (`200 OK`):**

```json
{
  "detected_language": "ro",
  "readiness_score": 61,
  "sub_scores": {
    "compliance": 52,
    "clarity": 68,
    "consistency": 80,
    "governance": 45
  },
  "executive_summary": "Politica de Securitate IT acoperă măsurile de bază privind parolele și backup-ul, dar omite termenele obligatorii de notificare DNSC (24h/72h) și conține 5 obligații formulate vag fără responsabil desemnat.",
  "secrets_redacted_count": 3,
  "governance_metadata": {
    "owner": null,
    "approver": "Director General",
    "version": "1.2",
    "effective_date": "2023-02-10",
    "next_review_date": null,
    "is_stale": true,
    "outdated_references": ["Legea nr. 362/2018 (înlocuită de OUG 155/2024 / Legea 124/2025)"]
  },
  "findings": [
    {
      "statement_index": 14,
      "section_heading": "4.3 Raportarea Incidentelor",
      "original_text": "Incidentele majore ar trebui raportate prompt echipei IT pentru analiză.",
      "page_number": 4,
      "bounding_box": { "x0": 68.0, "y0": 210.5, "x1": 515.2, "y1": 234.0 },
      "finding_type": "MISSING_SLA",
      "severity": "CRITICAL",
      "confidence": 0.96,
      "issue_title": "Formulare neobligatorie și lipsă termen SLA / notificare DNSC",
      "explanation": "Verbul «ar trebui» nu creează o obligație auditabilă, iar termenul «prompt» nu respectă pragurile legale NIS2.",
      "audit_impact": "Neconformitate majoră la audit DNSC / ISO 27001 A.5.24.",
      "suggested_rewrite": "Angajații sunt obligați să raporteze orice incident suspect către Responsabilul NIS / CISO în maximum 2 ore de la detectare, permițând transmiterea avertizării timpurii către DNSC în cel mult 24 de ore.",
      "suggested_owner": "Responsabil NIS / CISO",
      "remediation_effort": "QUICK_WIN",
      "cited_control_code": "NIS2_RO_ART13_24H"
    }
  ],
  "control_assessments": [
    {
      "control_code": "NIS2_RO_ART13_24H",
      "framework": "NIS2_RO",
      "status": "PARTIAL",
      "matched_section": "4.3 Raportarea Incidentelor",
      "evidence_snippet": "Incidentele majore ar trebui raportate prompt echipei IT...",
      "gap_explanation": "Lipsește obligația de avertizare timpurie în 24h și notificare oficială în 72h către DNSC.",
      "drafted_clause": "..."
    }
  ],
  "contradictions": [
    {
      "is_cross_document": true,
      "target_policy_id": "pol_987",
      "target_policy_title": "Procedură Onboarding & Offboarding IT",
      "source_section": "3.1 Control Acces",
      "source_excerpt": "Drepturile conturilor privilegiate se revizuiesc trimestrial.",
      "target_section": "5.2 Revizuire Conturi",
      "target_excerpt": "Revizuirea drepturilor de acces ale angajaților are loc o dată pe an.",
      "nli_score": 0.91,
      "severity": "HIGH",
      "conflict_summary": "Frecvență contradictorie pentru revizuirea conturilor privilegiate (trimestrial vs. anual).",
      "recommended_fix": "Aliniați Procedura de Offboarding pentru a specifica revizuire trimestrială la conturile privilegiate și anuală la conturile standard."
    }
  ],
  "sop_flow_audit": null
}

```

#### 2. `POST /v1/business/draft-missing-control`

Generates a complete, insert-ready policy subsection for a specific `MISSING` or `PARTIAL` control, adapted to the company's industry and the uploaded document's numbering style.

#### 3. `POST /v1/business/diff-versions`

Accepts `old_policy_id` and `new_policy_id` (both already parsed), runs semantic statement alignment via `BAAI/bge-m3`, and returns:

* `score_delta` (overall + per sub-score)
* `resolved_findings` / `persistent_findings` / `new_findings`
* `clause_changes` (`ADDED`, `REMOVED`, `MODIFIED` with semantic similarity score)

#### 4. Next.js BFF Routes (`apps/web/src/app/api/business/*`)

* `GET /api/business/workspaces` & `POST /api/business/workspaces`
* `POST /api/business/policies/upload` (validates file, saves record, triggers ML Engine, stores statements + vectors + findings + assessments)
* `GET /api/business/policies/[id]` (full audit view payload)
* `GET /api/business/policies/[id]/export?format=csv|xlsx|md` (downloads Compliance Mapping Matrix or Executive Audit Report)
* `POST /api/business/policies/[id]/upload-version` (triggers V1 → V2 version comparison)
* `PATCH /api/business/contradictions/[id]` (mark contradiction as resolved)

---

## 7. Frontend Business Workspace UX (`apps/web/src/app/business/*`)

Build four clean, enterprise-grade screens styled with the `data-mode="business"` Slate/Navy theme:

1. **Business Dashboard & Policy Library (`/business/dashboard`):**
* Top KPI strip: **Workspace Average Readiness Score**, **Active Policies**, **Open Critical Compliance Gaps**, **Cross-Document Contradictions**.
* Filterable Policy Library table (Title, Category, Version, Applied Frameworks, Readiness Score bar, Review Status badge: *Current / Overdue*, Actions).
* Quick action button: **"+ Audit Policy / SOP"**.


2. **Policy Upload & Framework Selector (`/business/upload`):**
* Drag-and-drop PDF/DOCX uploader.
* Document Category cards (*IT Security Policy*, *HR Regulament Intern*, *GDPR Privacy*, *Operational SOP / Runbook*, *Vendor Policy*).
* Multi-select **Compliance Framework Checkboxes** (`NIS2 Romania`, `ISO 27001:2022`, `GDPR`, `Codul Muncii RO`, `SOP Quality`).
* Toggle: *"Check for contradictions against existing policies in this workspace"* (enabled by default).
* Live Privacy Badge: *"Corporate Secret Scrubber Active: Internal IPs, API keys, CUI & employee PII redacted locally."*


3. **Split-Screen Policy Audit Workspace (`/business/policies/[id]`):**
* **Left Pane (55%):** Interactive PDF viewer (`react-pdf`) highlighting defects by severity color (Crimson = `CRITICAL`, Orange = `HIGH`, Amber = `MEDIUM`, Slate Blue = `LOW`) with click-to-sync cards.
* **Right Pane (45%) with 5 Clean Tabs:**
1. **Overview & Hygiene:** Radial **Audit Readiness Gauge** + 4 sub-score progress bars + **Governance Metadata Card** (flags missing owner/review date/outdated laws).
2. **Findings & Redlines:** Filterable defect cards (`Missing Owner`, `Missing SLA`, `Weak Language`, `SOP Logic`). Expanding any card shows a **Visual Redline Diff** (red strikethrough vs. green audit-ready rewrite) + **Copy Rewrite** button.
3. **Compliance Matrix:** Interactive checklist grouped by selected framework (`COVERED` / `PARTIAL` / `MISSING` / `CONFLICTING`). Clicking a `MISSING` control opens a **"Draft Missing Clause"** button that inserts ready-to-use text. Includes **"Export Matrix (CSV/XLSX)"**.
4. **Contradictions:** Side-by-side comparison cards showing *Policy A Excerpt* vs. *Policy B Excerpt*, NLI conflict confidence badge, and recommended reconciliation fix with a **"Mark Resolved"** toggle.
5. **Version Diff (when V2+ exists):** Visual Before/After score improvement (`54 → 88`) and list of fixed vs. newly introduced issues.




4. **Workspace Contradictions Center (`/business/contradictions`):**
* A dedicated library-wide view listing every unresolved cross-document conflict across all uploaded company policies.



---

## 8. Additive Directory Structure

Only list **new files** (plus minimal touchpoints on shared root layout/schema) so existing Consumer files stay clean:

```text
clauzaguard/
├── apps/web/src/
│   ├── components/
│   │   └── mode/
│   │       ├── ModeProvider.tsx           # React context + localStorage + data-mode sync
│   │       └── WorkspaceModeSwitch.tsx    # Top-bar Personal | Business segmented switch
│   ├── app/business/
│   │   ├── layout.tsx                     # Business shell, sidebar, workspace selector
│   │   ├── dashboard/page.tsx             # Policy Library & KPI overview
│   │   ├── upload/page.tsx                # Policy upload + framework picker
│   │   ├── policies/[id]/page.tsx         # 5-tab Split-Screen Policy Audit Workspace
│   │   └── contradictions/page.tsx        # Library-wide contradiction tracker
│   ├── components/business/
│   │   ├── ReadinessGauge.tsx             # 0-100 score + 4 sub-score bars
│   │   ├── GovernanceMetadataCard.tsx     # Header completeness & staleness alerts
│   │   ├── RedlineDiffCard.tsx            # Inline word-level strikethrough/add diff
│   │   ├── ComplianceMatrixTable.tsx      # Filterable control coverage + draft modal
│   │   ├── ContradictionCompareCard.tsx   # Side-by-side Policy A vs Policy B viewer
│   │   └── VersionDiffPanel.tsx           # V1 vs V2 semantic diff & score delta
│   └── app/api/business/                  # Dedicated BFF endpoints + CSV/XLSX export
└── services/ml-engine/
    ├── app/
    │   ├── api/business_routes.py         # Mounted under /v1/business
    │   └── business_pipeline/
    │       ├── corp_scrubber.py           # Internal IP, secret, CUI, employee PII scrubber
    │       ├── metadata_extractor.py      # Header/table parser + staleness & repealed law checks
    │       ├── policy_classifier.py       # Weak modal / missing SLA / missing owner detector
    │       ├── gap_mapper.py              # Bidirectional Control -> Policy hybrid RAG mapper
    │       ├── contradiction_engine.py    # BGE-M3 candidate pairer + mDeBERTa NLI scorer
    │       ├── sop_logic_auditor.py       # Process triggers, fallbacks, handoffs auditor
    │       ├── policy_synthesizer.py      # Redlines, missing clauses & deterministic score
    │       ├── version_differ.py          # Semantic V1 vs V2 statement alignment
    │       └── business_orchestrator.py   # End-to-end corporate pipeline runner
    ├── data/frameworks/
    │   ├── nis2_ro.json                   # OUG 155/2024 + Legea 124/2025 + DNSC controls
    │   ├── iso27001_2022.json             # Key Annex A controls (RO + EN)
    │   ├── gdpr_corp.json                 # Enterprise GDPR policy controls (RO + EN)
    │   ├── codul_muncii_ro.json           # Legea 53/2003 Art. 241-246 Regulament Intern
    │   └── sop_quality.json               # Operational SOP quality criteria
    └── scripts/
        └── seed_compliance_controls.py    # Embeds framework controls into ComplianceControl

```

---

## 9. Phased Implementation Plan (Execute Sequentially)

Complete and verify each phase before instructing the coding agent to start the next.

### Phase B1: Dual-Mode Shell, Theme Switcher & Additive Database Schema

* **Goal:** Clean `Personal | Business` switcher with distinct visual identity and new Prisma tables live—without breaking any existing Consumer Mode functionality.
* **Tasks:**
1. Append the Business Mode enums and models from **Section 5** to `schema.prisma`, run Prisma migration, and apply the additive `pgvector` HNSW + FTS SQL indexes.
2. Implement `ModeProvider.tsx`, `WorkspaceModeSwitch.tsx`, and CSS theme variables keyed to `html[data-mode="consumer"]` and `html[data-mode="business"]`.
3. Create the `/business/layout.tsx` shell with an auto-provisioned default `CorporateWorkspace` for each authenticated user and placeholder `/business/dashboard`.


* **Acceptance Criteria:** Toggling between Personal and Business visually transforms the theme/header, switches navigation seamlessly, persists across page reloads, and all existing Consumer Mode routes pass regression checks.

### Phase B2: Compliance Framework Corpus Seeding (`NIS2_RO`, `ISO_27001_2022`, `GDPR_CORP`, `CODUL_MUNCII_RO`, `SOP_QUALITY`)

* **Goal:** Pre-indexed, structured compliance control database searchable via `BAAI/bge-m3`.
* **Tasks:**
1. Author structured JSON files in `services/ml-engine/data/frameworks/` covering at minimum: 20 core controls for `NIS2_RO` (OUG 155/2024 & Legea 124/2025), 25 core Annex A controls for `ISO_27001_2022`, 15 core controls for `GDPR_CORP`, all mandatory chapters of `CODUL_MUNCII_RO` Art. 241–246, and 10 operational checks for `SOP_QUALITY`. Include both Romanian and English titles/criteria.
2. Write and run `seed_compliance_controls.py` to embed and upsert all controls into `ComplianceControl`.


* **Acceptance Criteria:** Database contains all seeded controls with valid 1024-dim vectors, and a test query against `NIS2_RO` retrieves incident reporting controls in under 100ms.

### Phase B3: Corporate Scrubber, Metadata Hygiene & Unauditable Language Engine

* **Goal:** Python service parses a real Romanian or English corporate policy PDF, masks enterprise secrets, checks governance headers, and flags vague/unauditable obligations.
* **Tasks:**
1. Implement `corp_scrubber.py` with unit tests verifying redaction of RFC1918 private IPs, API tokens, CUI/CIF, and employee PII.
2. Implement `metadata_extractor.py` checking owner, approver, version, review date staleness (>12 months), and outdated statutory citations (e.g., `Legea 362/2018`, `ISO 27001:2013`).
3. Implement `policy_classifier.py` combining deterministic RO/EN weak-modal/vague-SLA rules with `xlm-roberta-base` statement classification.


* **Acceptance Criteria:** Uploading a sample IT Security Policy flags passive/vague sentences (*"ar trebui"*, *"periodic"*, missing role owner), detects missing review dates, and logs zero raw internal IPs or employee names.

### Phase B4: Bidirectional Compliance Gap Mapper & SOP Logic Auditor

* **Goal:** Map uploaded policies against selected compliance frameworks and audit procedural logic for SOPs.
* **Tasks:**
1. Implement `gap_mapper.py` executing bidirectional Control → Policy hybrid retrieval (`pgvector` + FTS RRF) and evaluating `COVERED`, `PARTIAL`, `MISSING`, or `CONFLICTING` status.
2. Implement `sop_logic_auditor.py` to verify entry/exit criteria, escalation fallbacks, exception handling, and inter-department handoffs when category is `PROCEDURE_SOP` or `INCIDENT_RUNBOOK`.
3. Implement `policy_synthesizer.py` with strict JSON redline rewrites, missing-control clause drafting, and the deterministic 4-part **Audit Readiness Score** formula.


* **Acceptance Criteria:** Auditing a partial IT policy against `NIS2_RO` accurately marks covered controls (`COVERED`), flags missing 24h/72h DNSC reporting as `MISSING` or `PARTIAL`, generates an insert-ready Romanian/English clause, and outputs a reproducible Readiness Score.

### Phase B5: Intra-Document & Cross-Document Contradiction Engine (NLI)

* **Goal:** Automatically detect conflicting rules inside a policy and across multiple policies in the same workspace.
* **Tasks:**
1. Implement `contradiction_engine.py`: retrieve top semantically overlapping `PolicyStatement` pairs via `BAAI/bge-m3` (`0.62 <= sim <= 0.94`), score locally with `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli`, and verify top pairs via grounded LLM reasoning.
2. Persist confirmed conflicts into `PolicyContradiction` and wire `business_orchestrator.py` + `POST /v1/business/analyze/file`.


* **Acceptance Criteria:** Uploading two test policies containing a deliberate contradiction (e.g., *"backup restore tested monthly"* vs. *"backup restore tested annually"*) detects and flags the exact conflicting excerpts across both documents with `is_cross_document: true`.

### Phase B6: Business Frontend Workspace, Matrix Exports & Version Diffing

* **Goal:** Complete, demo-ready Business Mode UI and downloadable audit deliverables.
* **Tasks:**
1. Build `/business/dashboard`, `/business/upload`, `/business/policies/[id]` (5-tab split-screen viewer), and `/business/contradictions`.
2. Build `RedlineDiffCard.tsx` (word-level visual diff using `diff` npm package) and `ComplianceMatrixTable.tsx` with one-click **"Draft Missing Clause"**.
3. Implement `/api/business/policies/[id]/export` generating `.csv`/`.xlsx` Compliance Mapping Matrices and `.md` Executive Audit Reports.
4. Implement `version_differ.py` and the **"Upload Revised Version (V2)"** flow showing score improvement and resolved vs. new findings.


* **Acceptance Criteria:** User can switch to Business Mode, upload a policy + SOP, inspect PDF highlights and redlines, review cross-document contradictions, upload a fixed V2 policy to watch the Readiness Score jump, and export a clean `.xlsx` Compliance Matrix.

### Phase B7: Optional Chrome Extension Business Toggle & Expert Benchmarks

* **Goal:** Support auditing browser-hosted internal wikis and benchmark accuracy quantitatively.
* **Tasks:**
1. Add a `Personal | Business` toggle inside the Chrome Extension Side Panel allowing scans of Notion/Confluence/SharePoint pages against `SOP_QUALITY` or selected frameworks.
2. Extend `services/ml-engine/training/evaluate_ablation.py` with a Corporate Benchmark suite measuring:
* **Control Gap Recall & F1** on a synthetic gold-standard set of 10 policies with known planted omissions.
* **Contradiction Detection Precision/Recall** comparing naive cosine similarity vs. `mDeBERTa` NLI Cross-Encoder + LLM verification.
* **Redline Citation Faithfulness** ensuring zero invented control IDs or repealed laws.





---

## 10. Non-Functional Guardrails & Disclaimers

* **Audit Disclaimer (Mandatory in UI & Exports):** *"ClauzaGuard Business oferă pre-audit automatizat asistat de AI pentru identificarea lacunelor și inconsistențelor documentare; nu înlocuiește un audit oficial de certificare ISO/DNSC sau consultanța juridică de specialitate."* (plus English equivalent).
* **Strict Workspace Isolation:** Every `/api/business/*` route must enforce `workspace.ownerId === session.user.id` before returning policies, statements, or cross-document contradictions.
* **Graceful Compute Fallback:** If running on a local machine with limited VRAM (e.g., 4GB GPU or CPU-only), allow an environment flag `ENABLE_LOCAL_NLI=false` that falls back cleanly to vector candidate filtering + LLM contradiction verification while keeping the full `mDeBERTa` NLI path enabled when `ENABLE_LOCAL_NLI=true`.