# ClauzaGuard — Dual-Mode EU & Romanian Contract & Corporate Policy Auditor

**ClauzaGuard** is a privacy-first, **dual-mode** legal & compliance auditing platform (Next.js 15 web app + Chrome Manifest V3 extension + FastAPI AI/ML engine) in **Romanian and English**:

- **Personal Mode (Consumer Fine-Print Detector):** Audits consumer contracts—apartment leases (*contracte de închiriere*), gym memberships, telecom agreements, employment offers, and live Terms of Service—flagging abusive clauses, missing consumer protections, and critical renewal/cancellation deadlines with one-click `.ics` reminders and ANPC/negotiation counter-actions.
- **Business Mode (Corporate Policy, SOP & GRC Auditor):** Audits internal corporate policies, security procedures, employee handbooks (*Regulament Intern*), and SOPs against **86 Romanian & EU compliance controls** (**NIS2 Romania — OUG 155/2024**, **ISO/IEC 27001:2022**, **Corporate GDPR**, **Codul Muncii**, and **SOP Operational Quality**), computing a deterministic **0–100 Audit Readiness Score**, detecting intra- and cross-document contradictions, generating word-level redline rewrites, tracking **V1 → V2 semantic version diffs**, and exporting auditor-ready `.xlsx`, `.csv`, and `.md` reports.

Instead of a raw LLM wrapper that hallucinates laws or leaks sensitive data, ClauzaGuard combines **layout-aware OCR (Docling)**, **local PII & corporate secret redaction**, **calibrated rule/ML classifiers**, **hybrid Legal/GRC RAG (`pgvector` `BAAI/bge-m3` + Romanian/English FTS)**, and **strict citation/control verification** guaranteeing **0% hallucinated article or control codes**.

---

## Core Features

### Personal Mode (Consumer Contracts)
- **PDF / Scan / DOCX / Paste Contract Audit (Web App):** Upload digital or scanned contracts (up to 15 MB) and inspect an interactive **60/40 split-screen viewer** (`react-pdf`) with clickable red (`ABUSIVE`) and amber (`CAUTION`) bounding-box highlights mapped directly onto document pages.
- **Deterministic 0–100 Risk Score & Plain-Language Reports:** Mathematical risk score mapped to **Low (0–25)**, **Moderate (26–59)**, and **High (60–100)** bands, expandable Clause Cards, clickable statutory citation modals, and copyable fair replacement wording.
- **Missing Protections Detector (Omission Audit):** Checks what critical consumer safeguards are suspiciously *absent* based on `contractType` (e.g., for Romanian apartment leases: *proces-verbal de predare-primire*, clear deposit return deadline, major/structural repairs responsibility, early-exit notice rule, and landlord visit notice; plus dedicated checklists for Terms of Service, Gym/Telecom subscriptions, and Employment contracts). Explicitly framed as *"Not found in this file — verify before signing"* without inflating the Risk Score.
- **Deadline & Auto-Renewal Radar (.ics Calendar Export):** Deterministically extracts critical dates, lock-in periods, auto-renewal cancellation cutoffs, 14-day statutory withdrawal windows (OUG 34/2014), deposit return checks, early-exit notice windows, and monthly payment days. Handles relative dates via an interactive **Contract Start / Signing Date** picker and exports RFC 5545 **`.ics` calendar reminders** (Google Calendar, Apple Calendar, Outlook; zero OAuth required).
- **Live Webpage Scanner (Chrome Manifest V3 Extension):** Automatically detects Terms of Service / Privacy / Checkout pages, opens Chrome's native **Side Panel**, injects non-intrusive red/amber `<mark>` highlights onto the live DOM, displays Missing Protections and Deadline Radar, and syncs every scan to your Dashboard.
- **One-Click Counter-Actions:** Generate polite or firm **Negotiation Emails**, **ANPC / SAL-ADR Complaints**, or **14-Day Withdrawal Notices** grounded strictly in verified citations, with Copy and `mailto:` support.
- **Privacy-First Local PII Masking & GDPR Shred:** Masks Romanian **CNP** (modulo-11 checksum validated), **IBAN**, **phone numbers**, **emails**, and **CI/BI series** *locally* before any external LLM call, plus one-click **"Delete Document & Shred Data"** (overwriting files on disk before unlinking).

### Business Mode (Corporate Policies, SOPs & GRC)
- **Instant `Personal | Business` Workspace Switcher:** Segmented header switcher persisted per user (`PATCH /api/user/mode`), dedicated slate/indigo Enterprise Audit theme (`data-mode="business"`), and strict multi-tenant `CorporateWorkspace` owner isolation across every route.
- **Local Corporate Secret & PII Scrubber (`Stage B1`):** Automatically redacts **RFC1918 private IPs** (`10.x`, `172.16-31.x`, `192.168.x`), **API keys / JWTs / AWS keys / connection strings**, internal hostnames (`.internal`, `.corp`, `.local`), Romanian **CUI/CIF**, and employee PII *locally* before any external LLM synthesis.
- **Governance Metadata Hygiene & Repealed Law Detector (`Stage B2`):** Checks mandatory policy headers (Document ID, Version, Owner, Approver, Effective Date, Next Review Date, Classification), flags overdue policies (>12 months stale), and catches references to **repealed statutes/standards** (`Legea 362/2018`, `CERT-RO`, `ISO 27001:2013`, `Legea 677/2001`).
- **Policy Ambiguity & SOP Logic Auditor (`Stage B3`):** Detects weak modal obligations (*"should periodically"*, *"as soon as possible"*, *"se recomandă"*, *"în cel mai scurt timp"*), missing SLAs, passive ownership, unverifiable controls (no audit artifact), and happy-path-only SOPs lacking escalation/rollback/evidence steps.
- **Bidirectional Compliance Gap Mapping (`Stage B4`):** Maps **86 seeded bilingual controls** (`NIS2_RO`, `ISO_27001_2022`, `GDPR_CORP`, `CODUL_MUNCII_RO`, `SOP_QUALITY`) against policy statements via `BAAI/bge-m3` RRF retrieval, scoring each control as `COVERED`, `PARTIAL`, `MISSING`, or `CONFLICTING`, with one-click **"Draft Missing Clause"** generation.
- **Intra- & Cross-Document Contradiction Engine (`Stage B5`):** Detects conflicting cadences, SLAs, retention rules, and prohibitions *within* a single policy and *across* all active documents in the corporate workspace (e.g., *"backup restore tested monthly"* in IT Policy vs. *"annually"* in DR Runbook), with semantic time-bucketing (`CADENCE` vs `RETENTION` vs `SLA_DURATION`), role/scope-tier differentiation guards, and automatic exclusion of superseded parent policy versions.
- **5-Tab Split-Screen Policy Audit Viewer (`/business/policies/[id]`):**
  1. **Overview & Hygiene** — 0–100 radial Audit Readiness Gauge, 4 weighted sub-score bars, executive summary, and Governance Metadata card.
  2. **Findings & Redlines** — Severity/type filters, word-level visual redline diffs (`diff`), copyable audit-ready rewrites, and PDF click-to-sync bounding-box highlights.
  3. **Compliance Matrix** — Framework & status filterable control checklist with inline **"Draft Missing Clause"** and instant `.xlsx` / `.csv` / `.md` export buttons.
  4. **Contradictions** — Side-by-side Policy A vs. Policy B conflicting excerpts, NLI confidence badges, reconciliation guidance, and interactive **Mark Resolved** workflow.
  5. **Version Diff (V1 → V2)** — Inline revised-policy uploader (`POST /api/business/policies/[id]/upload-version`) computing Readiness Score deltas, resolved vs. newly introduced findings, control upgrades (`MISSING → COVERED`), and semantic clause changes (`ADDED`, `REMOVED`, `MODIFIED`) using persisted `BAAI/bge-m3` vectors.
- **Auditor-Ready Exports (`GET /api/business/policies/[id]/export`):**
  - **`.xlsx` (ExcelJS):** Styled 2-sheet workbook (*Compliance Matrix* with color-coded statuses + *Findings & Redlines*) with mandatory legal disclaimer.
  - **`.csv`:** UTF-8 BOM CSV for seamless Romanian diacritics in Microsoft Excel.
  - **`.md`:** Executive Audit Report with governance table, full control matrix, contradictions, prioritized **30 / 60 / 90-Day Remediation Roadmap**, and RO + EN audit disclaimers.
- **Chrome Extension Business Mode (`Personal | Business` Side Panel Toggle):** Audit browser-hosted internal corporate wikis (**Notion**, **Confluence**, **SharePoint**, GitBook, GitHub Wiki) directly from Chrome's Side Panel against `SOP_QUALITY` and any compliance framework (`NIS2_RO`, `ISO_27001_2022`, `GDPR_CORP`, `CODUL_MUNCII_RO`), with severity-colored DOM highlights, local secret masking, and one-click deep-linking into the full split-screen audit & `.xlsx` exporter.

---

## System Architecture

```text
+---------------------------------------------------------------------------------+
|                                CLIENT INTERFACES                                |
|  [Next.js 15 Web App: Personal Mode + Business Mode]  [Chrome Extension MV3]    |
+--------------------------+------------------------------------+-----------------+
                           | HTTPS / REST (JSON + Cookies/Bearer)|
                           v                                    v
+---------------------------------------------------------------------------------+
|                    APPLICATION BFF & AUTH LAYER (apps/web)                      |
|  - BetterAuth (Email/Password Sessions)     - Private File Storage & GDPR Shred |
|  - Prisma ORM -> PostgreSQL 16 + pgvector   - Consumer (/api/documents, /ext)   |
|  - Strict Multi-Tenant Ownership Guards     - Business (/api/business/*)        |
+---------------------------------------+-----------------------------------------+
                                        | Internal REST API (X-Service-Token)
                                        v
+---------------------------------------------------------------------------------+
|                      PYTHON AI/ML ENGINE (services/ml-engine)                   |
|  CONSUMER PIPELINE (/v1/analyze/*):                                             |
|    Stage 1: Docling 2.151+ OCR (iso:ro / iso:en)                                |
|    Stage 2: Legal Clause Segmenter + Local PII Scrubber (CNP, IBAN, Phone, CI)  |
|    Stage 3: Calibrated Clause Risk Classifier + Omission Audit + Deadline Radar |
|    Stage 4: Hybrid Legal RAG (BAAI/bge-m3 1024-d HNSW + RO/EN FTS RRF)          |
|    Stage 5: Grounded LLM Synthesis + Zero-Hallucination Citation Filter         |
|                                                                                 |
|  BUSINESS GRC PIPELINE (/v1/business/*):                                        |
|    Stage B1: Docling Layout OCR + Corporate Secret & PII Scrubber               |
|    Stage B2: Governance Metadata Hygiene & Repealed Statute Detector            |
|    Stage B3: Policy Statement Defect Classifier + SOP Logic Auditor             |
|    Stage B4: Bidirectional Control -> Policy Gap Mapper (86 pgvector Controls)  |
|    Stage B5: Intra- & Cross-Doc Contradiction Engine (NLI + Time/Scope Guards)  |
|    Stage B6: Grounded Policy Synthesizer + V1 -> V2 Semantic Version Differ     |
+---------------------------------------------------------------------------------+
```

### Deterministic Scoring Formulas

**Consumer Risk Score (0–100, lower is safer):**

$$\text{RiskScore} = \min\left(100,\; \text{round}\left(\sum_{i \in \text{Abusive}} (18 \cdot c_i) + \sum_{j \in \text{Caution}} (7 \cdot c_j)\right)\right)$$

**Business Audit Readiness Score (0–100, higher is better):**

$$\text{ReadinessScore} = \text{round}\big(0.45 \cdot S_{\text{compliance}} + 0.25 \cdot S_{\text{clarity}} + 0.15 \cdot S_{\text{consistency}} + 0.15 \cdot S_{\text{governance}}\big)$$

Every statutory citation (Consumer Mode) and compliance control code (Business Mode) returned by the LLM is verified against PostgreSQL-retrieved IDs, guaranteeing **0% hallucinated references**.

---

## Indexed Statutory & Compliance Knowledge Base

Pre-indexed into PostgreSQL (`pgvector` 1024-d HNSW cosine indexes + Romanian `tsvector` GIN indexes) using `BAAI/bge-m3`:

### Consumer Statutory Corpus (`LegalStatuteChunk`)
| Statute / Directive | Jurisdiction | Consumer Scope |
| --- | --- | --- |
| **Legea nr. 193/2000 & Annex** (+ EU Dir. 93/13/EEC) | Romania / EU | Abusive clauses definition, unilateral price hikes, unilateral termination, disproportionate penalties, hidden renewals, liability waivers, unfair jurisdiction |
| **OUG nr. 34/2014 (Art. 6, 9–16)** | Romania / EU | Distance & online contracts: mandatory 14-day withdrawal right, 14-day refund obligation, transparent return fees |
| **Codul Civil (Art. 1777–1835)** | Romania | Lease law (*locațiune*) & residential rental protections (Art. 1821 deposit/wear & tear, Art. 1824–1825 60-day notice, Art. 1826 null clauses) |
| **OUG nr. 140/2021** | Romania / EU | Sale of goods, mandatory 2-year legal conformity guarantee, free 15-day remedies |
| **Legea nr. 363/2007** | Romania | Misleading omissions and aggressive commercial practices |
| **EU GDPR (Art. 6, 7, 17)** | EU-wide | Lawful basis, unbundled & revocable consent, data selling bans, right to erasure |

### Business Compliance Frameworks (`ComplianceControl` — 86 Bilingual RO/EN Controls)
| Framework Code | Controls | Scope & Statutory Basis |
| --- | --- | --- |
| **`NIS2_RO`** | 22 | **OUG nr. 155/2024 & Legea nr. 124/2025** — 24h early warning / 72h notification / 30-day final DNSC PNRISC reporting, MFA, supply-chain security, backup immutability, risk management |
| **`ISO_27001_2022`** | 27 | **ISO/IEC 27001:2022 Annex A** — Information security policies, access reviews, cryptographic controls, SIEM logging, vulnerability management, business continuity, supplier security |
| **`GDPR_CORP`** | 16 | **EU GDPR (Reg. 2016/679) & Legea 190/2018** — 72h ANSPDCP breach reporting, Art. 30 RoPA, DPIA, DPO independence, DSAR 30-day SLA, retention schedules, processor DPAs |
| **`CODUL_MUNCII_RO`** | 11 | **Codul Muncii (Legea 53/2003, Art. 241–252) & Legea 81/2018** — Mandatory *Regulament Intern* clauses, disciplinary inquiry procedures, telework (*telemuncă*), anti-harassment, SSM/PSI |
| **`SOP_QUALITY`** | 10 | **Operational Excellence & Auditability** — Document control metadata, clear RACI role ownership, measurable SLAs, exception/rollback paths, verifiable audit trail artifacts |

---

## Monorepo Structure

```text
ClauzaGuard/
├── apps/
│   ├── web/                          # Next.js 15 (App Router, Tailwind CSS v4, react-pdf, ExcelJS, BetterAuth)
│   │   ├── src/app/business/         # Business Mode screens (dashboard, upload, policies/[id], contradictions)
│   │   ├── src/app/api/business/     # Business BFF routes (workspaces, upload, diff, draft-control, export, contradictions)
│   │   └── src/components/business/  # ReadinessGauge, RedlineDiffCard, ComplianceMatrixTable, VersionDiffPanel, PolicyPdfViewer
│   └── extension/                    # Chrome Manifest V3 (Vite, @crxjs/vite-plugin, React, Side Panel)
├── services/
│   └── ml-engine/                    # Python 3.11+ FastAPI AI/ML microservice
│       ├── app/pipeline/             # Consumer pipeline (ocr_parser, segmenter, pii_scrubber, classifier, omission_detector, deadline_extractor, rag_retriever, synthesizer)
│       ├── app/business_pipeline/    # Business GRC pipeline (corp_scrubber, metadata_extractor, policy_classifier, sop_logic_auditor, gap_mapper, contradiction_engine, policy_synthesizer, version_differ, business_orchestrator)
│       ├── data/statutes/            # Curated Consumer RO & EU legislation JSONs
│       ├── data/frameworks/          # Curated Business Compliance Framework JSONs (86 controls)
│       ├── data/evaluation/          # Gold-standard 10-policy + 16-pair Corporate Benchmark dataset
│       ├── scripts/                  # seed_legal_corpus.py & seed_compliance_controls.py
│       ├── training/                 # prepare_dataset.py, train_classifier.py, evaluate_ablation.py (Consumer + Corporate benchmarks)
│       └── tests/                    # Consumer + Business (B2–B7) pytest suite
├── packages/
│   ├── database/                     # Prisma schema (Consumer + Business models), migrations, pgvector HNSW + FTS SQL
│   └── shared/                       # Shared Zod schemas, mode helpers, RFC 5545 .ics generator, RO/EN disclaimers
├── docker-compose.yml                # Local PostgreSQL 16 (pgvector/pgvector:pg16) + ML Engine
└── package.json                      # pnpm workspace scripts
```

---

## Quickstart (Local Development)

### Prerequisites
- **Node.js 20+** and **pnpm 9+**
- **Python 3.11+**
- **Docker Desktop** (for PostgreSQL 16 + `pgvector`)
- *(Optional)* A free **Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey) — ClauzaGuard also includes a grounded offline fallback when no key is set.

### 1. Clone & Configure Environment

```bash
git clone https://github.com/SgondeaVladimir/ClauzaGuard.git
cd ClauzaGuard
cp .env.example .env
```

Edit `.env` and optionally paste your `GEMINI_API_KEY` (default model: `gemini-3.5-flash` with automatic fallback).

### 2. Start PostgreSQL (`pgvector`) & Apply Migrations

Make sure **Docker Desktop** is running, then:

```bash
docker compose up -d postgres
pnpm install
pnpm db:migrate:deploy
pnpm db:setup-vectors
```

### 3. Set Up the Python ML Engine & Seed Both Knowledge Bases

**Windows (PowerShell):**
```powershell
python -m venv services/ml-engine/.venv
services\ml-engine\.venv\Scripts\pip.exe install -e "services/ml-engine[dev,training]"
services\ml-engine\.venv\Scripts\python.exe services/ml-engine/scripts/seed_legal_corpus.py
services\ml-engine\.venv\Scripts\python.exe services/ml-engine/scripts/seed_compliance_controls.py
services\ml-engine\.venv\Scripts\uvicorn.exe app.main:app --app-dir services/ml-engine --host 127.0.0.1 --port 8000
```

**macOS / Linux:**
```bash
python3 -m venv services/ml-engine/.venv
services/ml-engine/.venv/bin/pip install -e "services/ml-engine[dev,training]"
services/ml-engine/.venv/bin/python services/ml-engine/scripts/seed_legal_corpus.py
services/ml-engine/.venv/bin/python services/ml-engine/scripts/seed_compliance_controls.py
services/ml-engine/.venv/bin/uvicorn app.main:app --app-dir services/ml-engine --host 127.0.0.1 --port 8000
```

> FastAPI interactive docs will be available at `http://127.0.0.1:8000/docs`.

### 4. Start the Next.js Web Application

In a second terminal:

```bash
pnpm dev
```

*(Windows shortcut: once setup above is done, launch PostgreSQL, FastAPI, and Next.js all at once anytime via `.\scripts\start-dev.ps1`.)*

Open **http://localhost:3000** — verify all 3 status cards (**PostgreSQL 16**, **pgvector**, **FastAPI ML Engine**) are green (`GET /api/health` → `200 OK`), create an account, and switch freely between **Personal** (`/dashboard`) and **Business** (`/business/dashboard`) modes in the top bar.

### 5. Build & Load the Chrome Extension (Manifest V3)

```bash
pnpm build:extension
```

1. Open Chrome and navigate to `chrome://extensions`.
2. Enable **Developer mode** (top-right).
3. Click **Load unpacked** and select `apps/extension/dist`.
4. Sign in at `http://localhost:3000`, visit any Terms of Service page, click the **ClauzaGuard** toolbar icon to open the Side Panel, and click **Scan This Page**.

---

## Testing, Training & ML Evaluation

### Run Tests & Linting
```bash
# TypeScript typecheck, shared tests (.ics + business mode schemas), and full build
pnpm -r typecheck
pnpm --filter @clauzaguard/shared test
pnpm build

# Python lint & full test suite (Consumer pipeline + Business Mode Phases B2-B6)
services/ml-engine/.venv/Scripts/ruff.exe check services/ml-engine/app services/ml-engine/scripts services/ml-engine/training services/ml-engine/tests
services/ml-engine/.venv/Scripts/pytest.exe services/ml-engine/tests -v
```

### Run Consumer & Corporate Quantitative Benchmarks (`evaluate_ablation.py`)
```bash
# Run Corporate GRC Benchmark (10 gold-standard policies + 16 contradiction ablation pairs + citation faithfulness)
python services/ml-engine/training/evaluate_ablation.py --suite business

# Run Consumer Mode Evaluation & Ablation Suite
python services/ml-engine/training/evaluate_ablation.py --suite consumer

# Run both suites together
python services/ml-engine/training/evaluate_ablation.py --suite all
```

**Latest Reproducible Corporate GRC Benchmark Results (`--suite business`, offline deterministic mode):**
| Benchmark Dimension | Metric | Result |
| --- | --- | --- |
| **Control Gap Detection** *(10 RO/EN policies, 40 planted omissions + 36 covered controls)* | Precision / Recall / F1 | **94.6% / 87.5% / 90.9%** |
| **Contradiction Ablation** *(16 pairs: 8 conflicts + 8 hard negatives)* | Naive Cosine vs. ClauzaGuard Engine F1 | **80.0% → 94.1%** (`+22.2%` Precision, `+14.1%` F1) |
| **Redline Citation Faithfulness** *(PostgreSQL `ComplianceControl` verification)* | Faithfulness / Invented IDs / Repealed-Law Leaks | **100.0% (`24/24`) / `0` / `0`** |

### Fine-Tune Consumer Classifier
```bash
python services/ml-engine/training/prepare_dataset.py
python services/ml-engine/training/train_classifier.py --model xlm-roberta-base --epochs 4
```

---

## API Overview

### Personal Mode (Consumer)
| Service | Endpoint | Description |
| --- | --- | --- |
| **Web BFF (`:3000`)** | `GET /api/health` | Verifies PostgreSQL, `pgvector`, and FastAPI ML Engine connectivity |
| **Web BFF (`:3000`)** | `GET / PATCH /api/user/mode` | Reads or persists the user's `CONSUMER` / `BUSINESS` mode preference |
| **Web BFF (`:3000`)** | `POST /api/documents` | Uploads a contract file or pasted text, runs Stages 1–5, persists report |
| **Web BFF (`:3000`)** | `GET / DELETE /api/documents/[id]` | Fetches audit report or permanently shreds stored file + DB rows |
| **Web BFF (`:3000`)** | `POST /api/documents/[id]/action` | Generates & saves a Negotiation Email, ANPC Complaint, or Withdrawal Notice |
| **Web BFF (`:3000`)** | `POST /api/cron/cleanup` | 30-day TTL automatic uploaded-file shredder (`X-Service-Token`) |
| **Web BFF (`:3000`)** | `POST /api/extension/analyze` | CORS-enabled endpoint for live Chrome Extension webpage scans |
| **ML Engine (`:8000`)** | `POST /v1/analyze/file` | Full Consumer Stages 1–5 audit on PDF / DOCX / PNG / JPG uploads |
| **ML Engine (`:8000`)** | `POST /v1/analyze/text` | Fast Consumer Stages 2–5 audit on raw text / webpage DOM content |
| **ML Engine (`:8000`)** | `POST /v1/rag/search` | Direct hybrid `pgvector` + Romanian/English FTS statutory lookup |
| **ML Engine (`:8000`)** | `POST /v1/generate-action` | Grounded negotiation email / ANPC / withdrawal draft synthesis |

### Business Mode (Corporate Policies & GRC)
| Service | Endpoint | Description |
| --- | --- | --- |
| **Web BFF (`:3000`)** | `GET / POST /api/business/workspaces` | Lists (auto-provisions) or creates isolated `CorporateWorkspace` tenants |
| **Web BFF (`:3000`)** | `POST /api/business/policies/upload` | Uploads a corporate policy/SOP PDF or DOCX, runs Stages B1–B6, persists full audit |
| **Web BFF (`:3000`)** | `GET / DELETE /api/business/policies/[id]` | Fetches complete policy audit or permanently shreds file + DB rows |
| **Web BFF (`:3000`)** | `GET /api/business/policies/[id]/file` | Streams stored policy PDF securely for the split-screen `PolicyPdfViewer` |
| **Web BFF (`:3000`)** | `POST /api/business/policies/[id]/draft-control` | Generates & persists an audit-ready clause for a `MISSING` / `PARTIAL` control |
| **Web BFF (`:3000`)** | `POST /api/business/policies/[id]/upload-version` | Uploads V2+ revised policy, runs Stages B1–B6, and computes V1→V2 semantic diff |
| **Web BFF (`:3000`)** | `GET /api/business/policies/[id]/diff` | Computes semantic clause alignment & Readiness Score delta between policy versions |
| **Web BFF (`:3000`)** | `GET /api/business/policies/[id]/export?format=` | Downloads Compliance Matrix & Executive Report in `xlsx`, `csv`, or `md` |
| **Web BFF (`:3000`)** | `PATCH /api/business/contradictions/[id]` | Toggles `resolved` status on an intra- or cross-document contradiction |
| **Web BFF (`:3000`)** | `POST /api/extension/business/analyze` | CORS-enabled Chrome Extension endpoint for live Notion/Confluence/SharePoint policy & SOP audits |
| **ML Engine (`:8000`)** | `POST /v1/business/analyze/file` | Full Business Stages B1–B6 orchestrator + `PolicyStatement` pgvector persistence |
| **ML Engine (`:8000`)** | `POST /v1/business/analyze/text` | Stages B1b–B6 orchestrator on live internal wiki text (Notion/Confluence/SharePoint) |
| **ML Engine (`:8000`)** | `POST /v1/business/hygiene-check` | Fast Stages B1–B3 secret redaction, governance hygiene & defect audit |
| **ML Engine (`:8000`)** | `POST /v1/business/gap-audit` | Bidirectional Control → Policy compliance gap mapping + SOP logic audit |
| **ML Engine (`:8000`)** | `POST /v1/business/draft-missing-control` | Grounded corporate boilerplate generator for any seeded `control_code` |
| **ML Engine (`:8000`)** | `POST /v1/business/diff-versions` | Semantic V1 → V2 version comparison using persisted `BAAI/bge-m3` embeddings |

---

## Legal Disclaimers

**Personal Mode:**
> *ClauzaGuard oferă analiză informativă asistată de AI pe baza legislației publice și nu constituie consultanță juridică oficială.*
>
> *ClauzaGuard provides AI-assisted informational analysis based on public legislation and does not constitute official legal advice.*

**Business Mode:**
> *ClauzaGuard Business oferă o evaluare preliminară de conformitate asistată de AI (pre-audit) și nu înlocuiește un audit oficial de certificare ISO 27001, o evaluare oficială DNSC/ANSPDCP sau consultanța unui jurist/auditor autorizat.*
>
> *ClauzaGuard Business provides AI-assisted pre-audit compliance analysis and does not replace an accredited ISO 27001 certification audit, official DNSC/ANSPDCP regulatory assessment, or licensed legal counsel.*
