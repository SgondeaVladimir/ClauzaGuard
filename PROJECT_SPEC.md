# Project Specification: ClauzaGuard (EU & Romanian "Fine Print" Contract Detector)

> **Instructions for Coding AI:** Use this specification as the single source of truth for architecture, data models, API contracts, ML pipelines, and UI workflows. Build strictly in the phased order defined in **Section 8**, verifying each phase's acceptance criteria before advancing. Do not skip the local ML classifier or Legal RAG grounding layer in favor of a raw LLM wrapper.

---

## 1. Product Vision & Scope

**ClauzaGuard** is a privacy-first web application and Chrome browser extension that scans consumer contracts—apartment leases (*contracte de închiriere*), gym memberships, telecom agreements, employment offers, car rental policies, and online Terms of Service—in **Romanian and English**.

Instead of generic text summarization, the system combines **layout-aware OCR**, a **fine-tuned multilingual clause risk classifier**, and **Legal Retrieval-Augmented Generation (RAG)** grounded in EU Directives and Romanian consumer legislation. Every flagged trap cites the exact statutory article proving why the clause is aggressive or potentially unenforceable, then lets the user generate a negotiation email or formal consumer dispute draft in one click.

### Core User Deliverables

1. **PDF / Image Contract Audit (Web App):** Drag-and-drop digital or scanned contracts; receive an interactive split-screen viewer highlighting risky clauses directly on the document with a **1-to-100 Risk Score**, plain-language explanations, and exact legal citations.
2. **Live Webpage Scanner (Chrome Manifest V3 Extension):** One-click scan of Terms of Service, checkout fine print, or subscription pages directly in the browser, injecting non-intrusive red/amber highlights and a side-panel risk summary.
3. **One-Click Counter-Actions:** Auto-generate a polite negotiation email requesting specific clause edits (including missing protections to add), or a structured **ANPC / SAL-ADR** formal complaint draft referencing the exact violated articles.
4. **Privacy-First PII Masking:** Automatically detects and redacts sensitive personal data (Romanian CNP, IBAN, phone numbers, email addresses, ID series) *locally* before any external LLM API call.
5. **Missing Protections Detector (Omission Audit):** Checks what critical consumer safeguards are absent based on `contractType` (e.g., handover inventory / *proces-verbal de predare-primire*, clear deposit return deadline, major structural repairs allocation, and early-exit notice rules for Romanian apartment leases), explicitly framed as *"Not found in this file — verify before signing"* with a short-excerpt guardrail so partial summaries never trigger false alarms.
6. **Deadline & Auto-Renewal Radar (.ics Calendar Export):** Extracts every critical contract date, lock-in period, auto-renewal cancellation cutoff, 14-day withdrawal window, deposit return check, and recurring payment day in Romanian & English; provides an interactive Contract Start Date picker for relative windows and a one-click RFC 5545 `.ics` export compatible with Google Calendar, Apple Calendar, and Outlook (with `-7d` / `-1d` `VALARM` reminders and zero OAuth).

---

## 2. System Architecture & Tech Stack

The system uses a **monorepo architecture** separating the TypeScript web/extension frontends from a dedicated Python AI/ML microservice.

```text
+-------------------------------------------------------------------------------+
|                              CLIENT INTERFACES                                |
|  [Next.js Web App (PDF Viewer, Dashboard)]   [Chrome Extension (Manifest V3)] |
+------------------------+------------------------------------+-----------------+
                         | HTTPS / REST (JSON + SSE Progress) |
                         v                                    v
+-------------------------------------------------------------------------------+
|                   APPLICATION API & AUTH LAYER (Next.js API)                  |
|   - BetterAuth (Email/Password + OAuth)   - Rate Limiting & Job Tracking      |
|   - Prisma ORM -> PostgreSQL + pgvector   - S3/Supabase Encrypted Storage     |
+--------------------------------------+----------------------------------------+
                                       | Internal REST API (Service Token)
                                       v
+-------------------------------------------------------------------------------+
|                     PYTHON AI/ML ENGINE (FastAPI + PyTorch)                   |
|  1. Ingestion: Docling 2.140+ (Layout-aware PDF/DOCX/Scan OCR, iso:ro/iso:en) |
|  2. Privacy:   Local PII Scrubber (Regex + NER for CNP, IBAN, Names, Phones)  |
|  3. Stage 1 ML: Fine-tuned XLM-RoBERTa / Romanian BERT Clause Classifier      |
|  4. Stage 2 RAG: Hybrid Search (BAAI/bge-m3 Dense + BM25) over Legal Corpus   |
|  5. Stage 3 Synthesis: Grounded LLM (Structured JSON) + Deterministic Scoring |
+-------------------------------------------------------------------------------+

```

### Concrete Tech Stack

| Layer | Technology Choice | Rationale |
| --- | --- | --- |
| **Web Frontend & BFF** | Next.js (App Router), React, TypeScript, Tailwind CSS, shadcn/ui, `react-pdf` | Fast SSR, clean split-screen PDF rendering, type-safe API routes |
| **Browser Extension** | Chrome Manifest V3, Vite + `@crxjs/vite-plugin`, React, TypeScript | Modern background service worker + Shadow DOM UI isolation |
| **Authentication** | BetterAuth | Lightweight, TypeScript-native session & OAuth management |
| **Database & Vectors** | PostgreSQL 16+ (Supabase-compatible) + `pgvector`, Prisma ORM | Single unified database for relational user data and HNSW vector search |
| **ML Microservice** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, PyTorch, HuggingFace `transformers` | Industry standard for serving OCR, local classifiers, and RAG pipelines |
| **Document Parsing** | **Docling (`docling>=2.140.0`)** with RapidOCR / Tesseract (`iso:ro`, `iso:en`) | Preserves reading order, footnotes, tables (`TableFormer`), and page provenance |
| **Embeddings** | `BAAI/bge-m3` (1024 dimensions, multilingual dense + sparse) | High retrieval accuracy across Romanian and English legal terminology |
| **Clause Classifier** | Fine-tuned `xlm-roberta-base` (multilingual) benchmarked against `dumitrescustefan/bert-base-romanian-cased-v1` | Low-latency local classification providing calibrated probabilities and academic rigor |
| **LLM Synthesis** | Provider-agnostic adapter (Gemini API / OpenAI API / local Ollama) | Strictly constrained to structured JSON outputs grounded in retrieved legal text |

---

## 3. Deep Dive: The 5-Stage AI/ML Pipeline

This pipeline is engineered to avoid generic LLM hallucinations and to stand up to technical review by ML experts.

### Stage 1: Layout-Aware Ingestion & Romanian OCR

* **Library:** Initialize a singleton `DocumentConverter` from `docling.document_converter` at server startup (reusing loaded weights across requests).
* **Scanned Document Handling:** Configure `PdfPipelineOptions(do_ocr=True)`. Use `OcrMode.DEFAULT` for digital PDFs with embedded text layers and automatically fall back to `OcrMode.FULL_PAGE` when text density falls below 50 characters per page (indicating a scanned lease or smartphone photo).
* **Diacritic Preservation:** Pass BCP-47 language tags `iso:ro` and `iso:en` to the OCR engine so Romanian characters (`ă, â, î, ș, ț`) are preserved cleanly.
* **Provenance Tracking:** Export each parsed block with its `page_number`, `bounding_box` (`[x0, y0, x1, y1]`), and `section_heading` so the frontend PDF viewer can highlight the exact rectangle on the page.

### Stage 2: Semantic Clause Segmentation & Local PII Redaction

* **Clause Splitting:** Do not split contracts by arbitrary 500-character windows (which slices legal obligations in half). Use regex + structural heuristics to segment by legal markers (`Art. 1`, `Capitolul`, `1.1.`, `Clause`, bulleted obligations, and paragraph boundaries), attaching the parent section heading to each clause using Docling's `contextualize()` pattern.
* **Local PII Redaction:** Before passing text outside the local Python container, run a deterministic scrubber that replaces sensitive tokens with reversible local placeholders:
* Romanian CNP (13-digit checksum-validated regex) → `[CNP_REDACTED]`
* IBAN (`RO\d{2}[A-Z]{4}[A-Z0-9]{16}`) → `[IBAN_REDACTED]`
* Email addresses, Romanian phone numbers (`+40`/`07...`), and CI series (`[A-Z]{2}\s?\d{6}`) → `[ID_REDACTED]`
* Store the mapping strictly in volatile memory during the request lifecycle; never persist raw PII in third-party LLM logs.



### Stage 3: Tier-1 Fine-Tuned Clause Risk Classifier (Supervised ML)

Every extracted clause is scored locally before hitting the LLM.

* **Training Datasets:**
1. **CLAUDETTE Unfair ToS Corpus** (annotated under EU Directive 93/13/EEC across categories: *Arbitration, Unilateral Change, Unilateral Termination, Limitation of Liability, Content Removal, Contract by Using, Choice of Law, Jurisdiction*).
2. **Romanian Legal Augmentation:** Translate and legally adapt a balanced subset of CLAUDETTE into Romanian, supplemented with 300–500 curated clauses from standard Romanian apartment leases, gym memberships, and telecom contracts labeled by severity.


* **Model Architecture:**
* Primary model: `xlm-roberta-base` with a multi-task classification head predicting:
1. **Risk Level (3-class softmax):** `SAFE` (0), `CAUTION` (1), `ABUSIVE` (2).
2. **Trap Taxonomy (multi-label sigmoid):** `UNILATERAL_MODIFICATION`, `AUTO_RENEWAL_TRAP`, `DISPROPORTIONATE_PENALTY`, `LIABILITY_WAIVER`, `ILLEGAL_DEPOSIT_RETENTION`, `RESTRICTED_WITHDRAWAL`, `DATA_EXPLOITATION`, `UNFAIR_JURISDICTION`.


* Benchmark model (for Romanian-only evaluation): `dumitrescustefan/bert-base-romanian-cased-v1` (trained on a 15GB Romanian corpus).


* **Probability Calibration:** Apply **Temperature Scaling** on the validation split to minimize Expected Calibration Error (ECE) so confidence scores reflect real-world probabilities.
* **Routing Efficiency:** Clauses classified as `SAFE` with calibrated confidence greater than 0.92 skip the expensive LLM synthesis step, slashing API cost and latency by 60%–75%.

### Stage 4: Legal RAG Knowledge Base (Statutory Grounding)

Only clauses flagged as `CAUTION`, `ABUSIVE`, or low-confidence `SAFE` query the pre-indexed legal vector store in PostgreSQL (`pgvector`).

#### Mandatory Statutory Corpus to Pre-Index

| Statute / Directive | Jurisdiction | Core Consumer Scope to Index |
| --- | --- | --- |
| **Legea nr. 193/2000 & Annex** | Romania (transposing EU Directive 93/13/EEC) | Core definition of abusive clauses + statutory Annex list of unfair terms (unilateral price hikes, disproportionate penalties, hidden renewals) |
| **OUG nr. 34/2014 (Art. 9–16)** | Romania (EU Consumer Rights Directive) | Distance & online contracts: mandatory 14-day (or 30-day) withdrawal rights, 14-day refund obligation, transparent return shipping fees |
| **Codul Civil (Art. 1777–1835)** | Romania | General lease law (*Contractul de locațiune*, Art. 1777–1823) and special residential rental protections (*Închirierea locuințelor*, Art. 1824–1835: notice periods, repairs, deposit limits, eviction rules) |
| **OUG nr. 140/2021** | Romania | Sale of goods, 2-year legal conformity guarantee, remedies for defective products |
| **Legea nr. 363/2007** | Romania | Misleading & aggressive commercial practices against consumers |
| **EU GDPR (Art. 6, 7, 17)** | EU-wide | Unbundled consent, data selling restrictions, right to erasure |

* **Hybrid Retrieval Logic:** Combine cosine similarity over `BAAI/bge-m3` vectors with PostgreSQL full-text search (`tsvector` using `'romanian'` and `'english'` dictionaries) merged via **Reciprocal Rank Fusion (RRF)** to retrieve the top 3 matching statutory articles per flagged clause.

### Stage 5: Grounded LLM Synthesis & Deterministic Scoring

* **Strict Grounding Prompt:** Pass the redacted clause, Stage-3 classifier tags, and Stage-4 retrieved statutory chunks to the LLM with JSON Schema enforcement. The LLM must output:
* `plain_language_summary` (1–2 blunt sentences explaining the trap in everyday language)
* `why_it_matters` (concrete financial or legal consequence for the user)
* `cited_articles` (array of exact article IDs *strictly limited* to the retrieved RAG context—never invented)
* `suggested_rewrite` (fair replacement wording the user can propose)


* **Deterministic Document Risk Score (0–100):** Do not let the LLM invent a random score. Compute it mathematically in Python:

$$\text{RiskScore} = \min\left(100,\; \sum_{i \in \text{Abusive}} (18 \cdot c_i) + \sum_{j \in \text{Caution}} (7 \cdot c_j)\right)$$

Where $c_i$ is the calibrated model confidence of each flagged clause. Map the score to clear UI bands: **0–25 (Low Risk / Green)**, **26–59 (Moderate Risk / Amber)**, **60–100 (High Risk / Red)**.

---

## 4. Database Schema (`Prisma` + `pgvector`)

Create the following relational and vector schema in PostgreSQL. Enable the extension via migration SQL (`CREATE EXTENSION IF NOT EXISTS vector;`).

```prisma
// packages/database/prisma/schema.prisma

generator client {
  provider        = "prisma-client-js"
  previewFeatures = ["postgresqlExtensions"]
}

datasource db {
  provider   = "postgresql"
  url        = env("DATABASE_URL")
  extensions = [vector]
}

enum ContractSource {
  PDF_UPLOAD
  IMAGE_UPLOAD
  EXTENSION_WEB
  PASTE_TEXT
}

enum ContractType {
  RENTAL_LEASE
  TERMS_OF_SERVICE
  GYM_SUBSCRIPTION
  TELECOM
  EMPLOYMENT
  INSURANCE
  OTHER
}

enum ScanStatus {
  QUEUED
  PARSING_OCR
  CLASSIFYING
  RETRIEVING_LAW
  SYNTHESIZING
  COMPLETED
  FAILED
}

enum RiskSeverity {
  SAFE
  CAUTION
  ABUSIVE
}

model User {
  id            String     @id @default(cuid())
  email         String     @unique
  name          String?
  emailVerified Boolean    @default(false)
  image         String?
  createdAt     DateTime   @default(now())
  updatedAt     DateTime   @updatedAt
  documents     Document[]
}

model Document {
  id               String          @id @default(cuid())
  userId           String
  user             User            @relation(fields: [userId], references: [id], onDelete: Cascade)
  title            String
  source           ContractSource
  sourceUrl        String?
  contractType     ContractType    @default(OTHER)
  language         String          @default("ro") // "ro" | "en"
  status           ScanStatus      @default(QUEUED)
  riskScore        Int?            // 0 to 100 deterministic score
  executiveSummary String?         @db.Text
  totalClauses     Int             @default(0)
  abusiveCount     Int             @default(0)
  cautionCount     Int             @default(0)
  piiRedactedCount Int             @default(0)
  fileStorageKey   String?         // Encrypted object key (optional, auto-purged after 30d)
  errorMessage     String?
  clauses          ClauseFinding[]
  actionDrafts     ActionDraft[]
  createdAt        DateTime        @default(now())
  updatedAt        DateTime        @updatedAt

  @@index([userId, createdAt])
}

model ClauseFinding {
  id                   String       @id @default(cuid())
  documentId           String
  document             Document     @relation(fields: [documentId], references: [id], onDelete: Cascade)
  clauseIndex          Int
  sectionHeading       String?
  originalText         String       @db.Text
  pageNumber           Int?
  boundingBoxJson      Json?        // { x0, y0, x1, y1, pageWidth, pageHeight }
  severity             RiskSeverity
  classifierConfidence Float        // Calibrated probability [0.0, 1.0]
  trapCategories       String[]     // e.g. ["AUTO_RENEWAL_TRAP", "DISPROPORTIONATE_PENALTY"]
  plainExplanation     String?      @db.Text
  consumerImpact       String?      @db.Text
  suggestedRewrite     String?      @db.Text
  citedLawsJson        Json?        // [{ statuteCode, articleNumber, snippet, relevanceScore }]

  @@index([documentId, severity])
}

model LegalStatuteChunk {
  id            String                      @id @default(cuid())
  statuteCode   String                      // e.g. "LEGEA_193_2000", "OUG_34_2014", "COD_CIVIL"
  statuteTitle  String
  jurisdiction  String                      // "RO" | "EU"
  articleNumber String                      // e.g. "Art. 4 alin. (1)", "Anexa lit. i)"
  contractScope String[]                    // e.g. ["RENTAL_LEASE", "ALL"]
  language      String                      // "ro" | "en"
  content       String                      @db.Text
  embedding     Unsupported("vector(1024)") // BAAI/bge-m3 embedding vector
  createdAt     DateTime                    @default(now())

  @@index([statuteCode, jurisdiction])
}

model ActionDraft {
  id          String   @id @default(cuid())
  documentId  String
  document    Document @relation(fields: [documentId], references: [id], onDelete: Cascade)
  draftType   String   // "NEGOTIATION_EMAIL" | "ANPC_COMPLAINT" | "WITHDRAWAL_NOTICE"
  language    String   @default("ro")
  subjectLine String
  bodyText    String   @db.Text
  createdAt   DateTime @default(now())
}

```

### Vector Index Migration SQL

After running Prisma migrate, create an HNSW index and full-text search column for fast hybrid retrieval:

```sql
CREATE INDEX IF NOT EXISTS legal_statute_embedding_hnsw_idx
ON "LegalStatuteChunk"
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

ALTER TABLE "LegalStatuteChunk"
ADD COLUMN IF NOT EXISTS search_vector tsvector
GENERATED ALWAYS AS (
  to_tsvector('romanian', coalesce("statuteTitle", '') || ' ' || coalesce("articleNumber", '') || ' ' || coalesce("content", ''))
) STORED;

CREATE INDEX IF NOT EXISTS legal_statute_fts_idx
ON "LegalStatuteChunk" USING GIN (search_vector);

```

---

## 5. API Contracts

### Python ML Microservice (`services/ml-engine`, Port `8000`)

#### 1. `POST /v1/analyze/file`

Accepts multipart PDF/DOCX/PNG/JPG upload, executes Stages 1 through 5, and returns the complete structured audit JSON.

* **Request:** `multipart/form-data` (`file`, `contract_type`, `language_hint`, `enable_pii_redaction=true`)
* **Response (`200 OK`):**

```json
{
  "detected_language": "ro",
  "risk_score": 74,
  "executive_summary": "Acest contract de închiriere conține 3 clauze cu risc ridicat privind reținerea abuzivă a garanției și rezilierea unilaterală fără preaviz.",
  "pii_redacted_count": 4,
  "metrics": {
    "total_clauses": 28,
    "abusive_count": 3,
    "caution_count": 4,
    "ocr_used": true,
    "processing_ms": 4820
  },
  "findings": [
    {
      "clause_index": 11,
      "section_heading": "Art. 6 - Garanția",
      "original_text": "Proprietarul își rezervă dreptul de a reține integral garanția pentru orice urmă de uzură normală a pereților.",
      "page_number": 2,
      "bounding_box": { "x0": 72.1, "y0": 412.4, "x1": 520.8, "y1": 448.0 },
      "severity": "ABUSIVE",
      "classifier_confidence": 0.94,
      "trap_categories": ["ILLEGAL_DEPOSIT_RETENTION", "DISPROPORTIONATE_PENALTY"],
      "plain_explanation": "Proprietarul încearcă să îți oprească garanția chiar și pentru uzura normală a locuinței.",
      "consumer_impact": "Poți pierde integral garanția la mutare fără să fi produs daune reale.",
      "suggested_rewrite": "Garanția va fi restituită integral în 15 zile de la predare, cu excepția deteriorărilor care depășesc uzura normală a bunului.",
      "cited_laws": [
        {
          "statute_code": "COD_CIVIL",
          "article_number": "Art. 1821 alin. (1)",
          "snippet": "Locatarul nu răspunde pentru pieirea sau deteriorarea rezultată din vechime ori din folosința normală a bunului."
        }
      ]
    }
  ]
}

```

#### 2. `POST /v1/analyze/text`

Used by the Chrome Extension for webpage Terms of Service / checkout screens (bypasses Docling OCR, runs Stages 2 through 5 in under 2.5 seconds).

* **Request:** `{ "url": "[https://example.ro/termeni](https://example.ro/termeni)", "raw_text": "...", "contract_type": "TERMS_OF_SERVICE", "language_hint": "auto" }`

#### 3. `POST /v1/generate-action`

Generates a negotiation email or formal ANPC/withdrawal notice strictly referencing the document's `ABUSIVE`/`CAUTION` findings.

* **Request:** `{ "draft_type": "NEGOTIATION_EMAIL" | "ANPC_COMPLAINT" | "WITHDRAWAL_NOTICE", "language": "ro" | "en", "tone": "polite" | "firm", "findings": [...] }`
* **Response:** `{ "subject_line": "...", "body_text": "..." }`

---

## 6. Frontend UX & Chrome Extension Specification

### A. Next.js Web Application (`apps/web`)

1. **Upload & Onboarding Screen:**
* Drag-and-drop dropzone accepting `.pdf`, `.docx`, `.png`, `.jpg` (max 15MB).
* Quick contract-type pills (*Chirie / Lease*, *Abonament Sală / Telecom*, *Termeni Online*, *Altele*).
* Live Privacy Badge showing *"PII Redaction Active: CNP & IBAN masked locally."*
* Live streaming progress stepper (*Extracting Layout & OCR → Screening Clauses → Checking Romanian/EU Law → Generating Report*).


2. **Interactive Split-Screen Audit Workspace (Core Screen):**
* **Left Pane (60% width):** Embedded PDF renderer (`react-pdf`) displaying the user's contract with translucent red (`ABUSIVE`) and amber (`CAUTION`) overlay rectangles drawn from `boundingBoxJson`. Clicking any highlight jumps to the explanation card on the right.
* **Right Pane (40% width):**
* Top **Risk Gauge (0–100)** + Executive Summary (3 bullet points max).
* Filterable list of Clause Cards (`All`, `Red Flags Only`, `Cautions`).
* Each Clause Card expands to show: *Plain-English/Romanian Translation*, *Why It Hurts You*, *Exact Law Citation Badge* (expandable full legal text), and *Fair Replacement Clause* (with Copy button).
* Floating CTA bar at bottom: **"Generate Negotiation Email"** and **"Draft ANPC / Withdrawal Notice"**.




3. **History & Analytics Dashboard:**
* List of past scanned documents, total traps caught, ability to delete files permanently (GDPR right-to-be-forgotten button).



### B. Chrome Extension (`apps/extension`, Manifest V3)

* **Automatic Detection:** Content script passively checks URL patterns and page headings (`/terms`, `/termeni-si-conditii`, `/privacy`, `/politica`, `/contract`, checkout modals). If detected, updates extension badge icon with a subtle indicator.
* **One-Click Side Panel:** Uses Chrome's native `chrome.sidePanel` API so the risk report sits cleanly beside the webpage without breaking site layouts.
* **DOM Highlighting:** Matches flagged clause text snippets inside the active webpage DOM, wraps them in `<mark data-clauzaguard="abusive">`, and lets users click a clause in the Side Panel to smooth-scroll straight to that paragraph on the webpage.

---

## 7. Monorepo Directory Structure

```text
clauzaguard/
├── apps/
│   ├── web/                          # Next.js App Router + Tailwind + shadcn/ui
│   │   ├── src/
│   │   │   ├── app/                  # Pages: /, /scan/[id], /dashboard, /auth
│   │   │   ├── app/api/              # BFF routes proxying ML Engine & DB
│   │   │   ├── components/
│   │   │   │   ├── pdf/              # Split-screen PDF viewer + bbox highlights
│   │   │   │   ├── audit/            # RiskGauge, ClauseCard, CitationModal
│   │   │   │   └── actions/          # NegotiationEmail & ANPC Draft modals
│   │   │   └── lib/                  # auth.ts (BetterAuth), prisma.ts, ml-client.ts
│   │   └── package.json
│   └── extension/                    # Chrome Manifest V3 (Vite + CRXJS + React)
│       ├── manifest.json
│       ├── src/
│       │   ├── background/           # Service worker & auth token sync
│       │   ├── content/              # DOM extractor + in-page text highlighter
│       │   └── sidepanel/            # Compact risk summary & clause list UI
│       └── package.json
├── services/
│   └── ml-engine/                    # Python 3.11+ FastAPI AI/ML Microservice
│       ├── app/
│       │   ├── main.py               # FastAPI entry + singleton model loader
│       │   ├── api/routes.py         # /v1/analyze/file, /v1/analyze/text, /v1/generate-action
│       │   ├── pipeline/
│       │   │   ├── ocr_parser.py     # Docling 2.140+ converter + Romanian OCR
│       │   │   ├── segmenter.py      # Clause boundary splitter
│       │   │   ├── pii_scrubber.py   # Local Romanian CNP/IBAN/ID redactor
│       │   │   ├── classifier.py     # Fine-tuned XLM-RoBERTa / RoBERT inference
│       │   │   ├── rag_retriever.py  # pgvector + BM25 RRF legal search
│       │   │   ├── synthesizer.py    # Grounded structured LLM + risk formula
│       │   │   └── orchestrator.py   # End-to-end async pipeline coordinator
│       │   └── core/config.py        # Pydantic settings
│       ├── training/
│       │   ├── prepare_dataset.py    # CLAUDETTE loader + RO legal augmentation
│       │   ├── train_classifier.py   # HuggingFace Trainer + Temperature Scaling
│       │   └── evaluate_ablation.py  # Benchmark suite for expert presentation
│       ├── data/
│       │   └── statutes/             # Curated JSON files for Law 193/2000, OUG 34/2014, Civil Code
│       ├── scripts/
│       │   └── seed_legal_corpus.py  # Embeds statutes with BGE-M3 into pgvector
│       ├── Dockerfile
│       └── pyproject.toml
├── packages/
│   ├── database/                     # Shared Prisma schema & pgvector migrations
│   └── shared/                       # Shared Zod schemas & TypeScript interfaces
├── docker-compose.yml                # Local Postgres (pgvector/pgvector:pg16) + ML Engine
└── package.json                      # Turborepo / pnpm workspaces config

```

---

## 8. Phased Implementation Plan (Execute Sequentially)

Follow these six phases strictly. Complete and test each phase before moving to the next.

### Phase 1: Monorepo Scaffold, Database & Authentication

* **Goal:** Running local PostgreSQL (`pgvector`), Prisma schema pushed, Next.js app + FastAPI health check talking cleanly.
* **Tasks:**
1. Initialize a `pnpm` workspace monorepo with `apps/web`, `packages/database`, `packages/shared`, and `services/ml-engine`.
2. Create `docker-compose.yml` running `pgvector/pgvector:pg16`.
3. Implement the Prisma schema from **Section 4**, run migrations, and execute the HNSW + FTS SQL script.
4. Configure BetterAuth in `apps/web` with email/password sign-up, login, and protected routes.


* **Acceptance Criteria:** User can sign up, sign in, and `GET /api/health` returns `200 OK` verifying both Postgres and FastAPI connectivity.

### Phase 2: Document Ingestion, Romanian OCR & Local PII Scrubber

* **Goal:** Upload a real Romanian scanned PDF lease and cleanly extract structured clauses with coordinates and redacted PII.
* **Tasks:**
1. Build `ocr_parser.py` using `docling>=2.140.0` with `OcrAutoOptions` / Tesseract configured for `iso:ro` and `iso:en`, plus automatic fallback to `OcrMode.FULL_PAGE` for image-only PDFs.
2. Build `segmenter.py` to split Docling output into coherent legal clauses while retaining `page_number` and `bounding_box`.
3. Build `pii_scrubber.py` with unit tests verifying accurate detection and masking of Romanian CNPs (including modulo-11 control digit check), RO IBANs, phone numbers, and emails.


* **Acceptance Criteria:** Uploading a 5-page scanned Romanian PDF returns clean UTF-8 Romanian diacritics, accurate clause splits, bounding boxes, and zero leaked CNP/IBAN strings in logs.

### Phase 3: Legal Knowledge Base & Hybrid RAG Retriever

* **Goal:** Querying any suspicious contract clause retrieves the exact matching Romanian/EU legal article.
* **Tasks:**
1. Create structured JSON seed files in `services/ml-engine/data/statutes/` containing key articles from **Legea 193/2000 (+ Annex)**, **OUG 34/2014 (Art. 9–16)**, **Codul Civil (Art. 1777–1835)**, **OUG 140/2021**, and **Legea 363/2007**.
2. Write `seed_legal_corpus.py` to embed each article using `BAAI/bge-m3` and upsert into `LegalStatuteChunk`.
3. Implement `rag_retriever.py` executing hybrid search (`pgvector` cosine distance + PostgreSQL `ts_rank` full-text search combined via Reciprocal Rank Fusion) filtered by `contract_scope`.


* **Acceptance Criteria:** Querying *"Proprietarul poate rezilia contractul oricând fără preaviz"* returns **Codul Civil Art. 1824–1825** and **Legea 193/2000 Annex** in the top 3 results with latency under 150ms.

### Phase 4: Fine-Tuned Clause Classifier & Synthesis Orchestrator

* **Goal:** End-to-end `/v1/analyze/file` and `/v1/analyze/text` working with real local ML inference + grounded LLM explanation.
* **Tasks:**
1. Build `training/prepare_dataset.py` to download HuggingFace `LawInformedAI/claudette_tos` and merge with a curated Romanian contract clause validation set.
2. Build `training/train_classifier.py` to fine-tune `xlm-roberta-base` (and optionally `dumitrescustefan/bert-base-romanian-cased-v1`) with class-weighted Cross-Entropy loss (to handle imbalanced abusive clauses) and Temperature Scaling calibration.
3. Build `classifier.py` to load the saved checkpoint (with a clean fallback flag for CPU-only development environments).
4. Build `synthesizer.py` enforcing strict JSON schema output from the LLM using only Stage-4 retrieved citations, plus the deterministic Risk Score formula.
5. Build `POST /v1/generate-action` for negotiation emails and ANPC complaint drafts.


* **Acceptance Criteria:** Full pipeline processes a 10-page digital PDF in under 8 seconds, skips LLM calls on high-confidence `SAFE` clauses, and produces valid JSON with zero hallucinated article numbers.

### Phase 5: Next.js Split-Screen Audit UI & Action Generator

* **Goal:** Polished, demo-ready consumer web application.
* **Tasks:**
1. Build the drag-and-drop upload page with real-time step progress indicators.
2. Build the split-screen `/scan/[id]` page using `react-pdf`, rendering clickable red/amber overlays mapped from `boundingBoxJson` synced with the right-hand Clause Cards.
3. Build the Action Generator modal (Negotiation Email / ANPC Draft / 14-Day Withdrawal Notice) with tone toggle and one-click Copy / Mailto buttons.
4. Build `/dashboard` with past scans and permanent deletion controls.


* **Acceptance Criteria:** A user can upload a lease PDF, inspect every highlighted trap visually on the document, view the cited Romanian law, and copy a ready-to-send negotiation email in under 30 seconds.

### Phase 6: Chrome Extension (Manifest V3)

* **Goal:** Live browser scanning of real websites (e.g., eMAG, telecom portals, gym signups, SaaS Terms of Service).
* **Tasks:**
1. Scaffold `apps/extension` using Manifest V3 (`permissions: ["activeTab", "sidePanel", "storage"]`).
2. Write `content/extractor.ts` to cleanly extract main legal text (stripping navbars, footers, and cookie banners via Readability-style heuristics).
3. Write `sidepanel/` UI displaying the Risk Gauge, top red flags, and click-to-scroll DOM highlights injected directly onto the active webpage.
4. Wire extension requests to `POST /api/extension/analyze` authenticated via user session token.


* **Acceptance Criteria:** Opening any Romanian or English Terms of Service page and clicking the extension icon displays the risk score and highlights red-flag sentences directly on the webpage within 3 seconds.

---

## 9. ML Evaluation & Benchmark Suite (For Expert Presentation)

Include a reproducible `services/ml-engine/training/evaluate_ablation.py` script that generates quantitative charts and tables proving technical rigor:

1. **Model Comparison Table:** Evaluate **Precision, Recall, and Macro-F1** specifically on the minority `ABUSIVE` class across four configurations:
* Baseline A: Keyword / Regex heuristic detector
* Baseline B: Zero-shot LLM prompt (no fine-tuning, no RAG)
* Model C: Fine-tuned `xlm-roberta-base` vs. `dumitrescustefan/bert-base-romanian-cased-v1`
* Full System D: Fine-tuned Classifier + Hybrid Legal RAG + Grounded Synthesis


2. **Citation Faithfulness Rate:** Automated verification test checking what percentage of cited legal articles actually exist and match the retrieved corpus (target: **greater than 98%** vs. ~60%–70% for ungrounded LLMs).
3. **Calibration Metrics:** Expected Calibration Error (ECE) and Reliability Diagram before vs. after Temperature Scaling.
4. **Latency & Cost Efficiency:** Benchmark total inference cost and response time saved by Stage-3 `SAFE` clause filtering compared to sending the entire raw contract to a frontier LLM.

---

## 10. Non-Functional Guardrails & Disclaimers

* **Legal Disclaimer (Mandatory UI Requirement):** Every report, extension panel, and generated draft must clearly display a non-intrusive disclaimer: *"ClauzaGuard oferă analiză informativă asistată de AI pe baza legislației publice și nu constituie consultanță juridică oficială."* (and English equivalent).
* **Data Retention:** Uploaded files must never be used to train external models. Provide an immediate **"Delete Document & Shred Data"** button on every report page plus an automatic 30-day TTL cleanup job.
* **Graceful Failure Modes:** If a scan is too blurry (OCR confidence below 0.55), notify the user which exact page failed to read rather than silently producing a false "Safe" score.