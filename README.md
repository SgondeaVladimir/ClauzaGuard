# ClauzaGuard — EU & Romanian "Fine Print" Contract Detector

**ClauzaGuard** is a privacy-first web application and Chrome Manifest V3 extension that audits consumer contracts—apartment leases (*contracte de închiriere*), gym memberships, telecom agreements, employment offers, and online Terms of Service—in **Romanian and English**.

Instead of a raw LLM wrapper that hallucinates laws and leaks personal data, ClauzaGuard combines **layout-aware OCR (Docling)**, **local Romanian/EU PII redaction**, a **calibrated multi-task clause risk classifier**, and **hybrid Legal RAG (`pgvector` + Romanian/English full-text search)** grounded in real Romanian and EU consumer protection legislation. Every flagged clause cites exact statutory articles and lets users generate a negotiation email, ANPC complaint, or 14-day withdrawal notice in one click.

---

## Core Features

- **PDF / Scan / DOCX / Paste Contract Audit (Web App):** Upload digital or scanned contracts (up to 15 MB) and inspect an interactive **60/40 split-screen viewer** (`react-pdf`) with clickable red (`ABUSIVE`) and amber (`CAUTION`) bounding-box highlights mapped directly onto the document pages.
- **Deterministic 0–100 Risk Score & Plain-Language Reports:** Mathematical risk score mapped to **Low (0–25)**, **Moderate (26–59)**, and **High (60–100)** bands, expandable Clause Cards, clickable statutory citation modals, and copyable fair replacement wording.
- **Missing Protections Detector (Omission Audit):** Checks what critical consumer safeguards are suspiciously *absent* based on `contractType` (e.g., for Romanian apartment leases: *proces-verbal de predare-primire*, clear deposit return deadline, major/structural repairs responsibility, early-exit notice rule, and landlord visit notice; plus dedicated checklists for Terms of Service, Gym/Telecom subscriptions, and Employment contracts). Explicitly framed as *"Not found in this file — verify before signing"* (with an automatic short-excerpt guardrail) without inflating the Risk Score, and optionally included in Negotiation Email drafts.
- **Deadline & Auto-Renewal Radar (.ics Calendar Export):** Deterministically extracts critical dates, lock-in periods, auto-renewal cancellation cutoffs (e.g. *"60 days before expiration"*), 14-day statutory withdrawal windows (OUG 34/2014), deposit return checks, early-exit notice windows, and monthly payment days from Romanian & English contracts. Handles relative dates seamlessly via an interactive **Contract Start / Signing Date** picker with instant recalculation and one-click RFC 5545 **`.ics` calendar download** (compatible with Google Calendar, Apple Calendar, and Outlook, with built-in `-7d` and `-1d` `VALARM` reminders and zero OAuth required).
- **Live Webpage Scanner (Chrome Manifest V3 Extension):** Automatically detects Terms of Service / Privacy / Checkout pages, opens Chrome's native **Side Panel**, injects non-intrusive red/amber `<mark>` highlights onto the live webpage DOM, displays Missing Protections and Deadline Radar (`.ics` export), and syncs every scan to your Dashboard.
- **One-Click Counter-Actions:** Generate polite or firm **Negotiation Emails**, **ANPC / SAL-ADR Complaints**, or **14-Day Withdrawal Notices** (in Romanian or English) grounded strictly in the contract's verified citations, with Copy and `mailto:` support.
- **Privacy-First Local PII Masking & GDPR Shred:** Automatically detects and masks Romanian **CNP** (modulo-11 checksum & calendar validated), **IBAN**, **phone numbers**, **emails**, and **CI/BI series** *locally* before any external LLM call, plus one-click **"Delete Document & Shred Data"** (overwriting files on disk before unlinking).

---

## System Architecture

```text
+-------------------------------------------------------------------------------+
|                              CLIENT INTERFACES                                |
|  [Next.js 15 Web App (PDF Viewer, Dashboard)]  [Chrome Extension (Manifest V3)]|
+------------------------+------------------------------------+-----------------+
                         | HTTPS / REST (JSON + Cookies/Bearer)|
                         v                                    v
+-------------------------------------------------------------------------------+
|                   APPLICATION BFF & AUTH LAYER (apps/web)                     |
|   - BetterAuth (Email/Password Sessions)    - Private File Storage & Shred    |
|   - Prisma ORM -> PostgreSQL 16 + pgvector  - /api/documents & /api/extension |
+--------------------------------------+----------------------------------------+
                                       | Internal REST API (X-Service-Token)
                                       v
+-------------------------------------------------------------------------------+
|                     PYTHON AI/ML ENGINE (services/ml-engine)                  |
|  Stage 1: Docling 2.151+ (NativePdfPipeline + Full-Page OCR iso:ro / iso:en)  |
|  Stage 2: Legal Clause Segmenter + Local PII Scrubber (CNP, IBAN, Phone, CI)  |
|  Stage 3: Calibrated Clause Risk Classifier (SAFE > 0.92 skips RAG & LLM)     |
|           + Missing Protections Detector (Contract-Type Omission Audit)       |
|           + Deadline & Auto-Renewal Radar (Relative + Exact Date Extractor)   |
|  Stage 4: Hybrid Legal RAG (BAAI/bge-m3 1024-d HNSW + Romanian/EN FTS RRF)    |
|  Stage 5: Grounded LLM Synthesis (Gemini API / OpenAI / Ollama / Offline)     |
|           + Zero-Hallucination Citation Filter + Deterministic Risk Formula   |
+-------------------------------------------------------------------------------+
```

### Deterministic Risk Score Formula

$$\text{RiskScore} = \min\left(100,\; \text{round}\left(\sum_{i \in \text{Abusive}} (18 \cdot c_i) + \sum_{j \in \text{Caution}} (7 \cdot c_j)\right)\right)$$

Where $c_i \in [0, 1]$ is the calibrated Stage-3 classifier confidence for each flagged clause. Every citation returned by the LLM is strictly filtered against the exact Stage-4 retrieved statutory chunks (`_verify_citations`), guaranteeing **0% hallucinated article numbers**.

---

## Indexed Statutory Legal Corpus (`LegalStatuteChunk`)

Pre-indexed into PostgreSQL (`pgvector` HNSW cosine index + stored Romanian `tsvector` GIN index) using `BAAI/bge-m3` embeddings:

| Statute / Directive | Jurisdiction | Consumer Scope |
| --- | --- | --- |
| **Legea nr. 193/2000 & Annex** (+ EU Dir. 93/13/EEC) | Romania / EU | Abusive clauses definition, unilateral price hikes, unilateral termination, disproportionate penalties, hidden renewals, liability waivers, unfair jurisdiction |
| **OUG nr. 34/2014 (Art. 6, 9–16)** | Romania / EU | Distance & online contracts: mandatory 14-day withdrawal right, 14-day refund obligation, transparent return fees |
| **Codul Civil (Art. 1777–1835)** | Romania | Lease law (*locațiune*) & residential rental protections (normal wear & tear / deposit rules Art. 1821, mandatory 60-day notice Art. 1824–1825, null abusive lease clauses Art. 1826) |
| **OUG nr. 140/2021** | Romania / EU | Sale of goods, mandatory 2-year legal conformity guarantee, free 15-day remedies |
| **Legea nr. 363/2007** | Romania | Misleading omissions and aggressive commercial practices |
| **EU GDPR (Art. 6, 7, 17)** | EU-wide | Lawful basis, unbundled & revocable consent, data selling bans, right to erasure |

---

## Monorepo Structure

```text
ClauzaGuard/
├── apps/
│   ├── web/                    # Next.js 15 (App Router, Tailwind CSS v4, react-pdf, BetterAuth)
│   └── extension/              # Chrome Manifest V3 (Vite, @crxjs/vite-plugin, React, Side Panel)
├── services/
│   └── ml-engine/              # Python 3.11+ FastAPI AI/ML microservice
│       ├── app/pipeline/       # ocr_parser, segmenter, pii_scrubber, classifier, omission_detector, deadline_extractor, rag_retriever, synthesizer, orchestrator
│       ├── data/statutes/      # Curated JSON files for RO & EU legislation
│       ├── scripts/            # seed_legal_corpus.py (BAAI/bge-m3 -> pgvector)
│       ├── training/           # prepare_dataset.py, train_classifier.py, evaluate_ablation.py
│       └── tests/              # Unit & integration test suite (pytest)
├── packages/
│   ├── database/               # Prisma schema, migrations, and pgvector HNSW + FTS SQL script
│   └── shared/                 # Shared Zod schemas, RFC 5545 .ics calendar generator, types, and disclaimers
├── docker-compose.yml          # Local PostgreSQL 16 (pgvector/pgvector:pg16) + ML Engine
└── package.json                # pnpm workspace scripts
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

Edit `.env` and optionally paste your `GEMINI_API_KEY` (default model: `gemini-3.5-flash` with automatic fallback to `gemini-3.5-flash-lite` / `gemini-flash-latest`).

### 2. Start PostgreSQL (`pgvector`) & Apply Migrations

Make sure **Docker Desktop** is running, then:

```bash
docker compose up -d postgres
pnpm install
pnpm db:migrate:deploy
pnpm db:setup-vectors
```

### 3. Set Up the Python ML Engine & Seed the Legal Corpus

**Windows (PowerShell):**
```powershell
python -m venv services/ml-engine/.venv
services\ml-engine\.venv\Scripts\pip.exe install -e "services/ml-engine[dev,training]"
services\ml-engine\.venv\Scripts\python.exe services/ml-engine/scripts/seed_legal_corpus.py
services\ml-engine\.venv\Scripts\uvicorn.exe app.main:app --app-dir services/ml-engine --host 127.0.0.1 --port 8000
```

**macOS / Linux:**
```bash
python3 -m venv services/ml-engine/.venv
services/ml-engine/.venv/bin/pip install -e "services/ml-engine[dev,training]"
services/ml-engine/.venv/bin/python services/ml-engine/scripts/seed_legal_corpus.py
services/ml-engine/.venv/bin/uvicorn app.main:app --app-dir services/ml-engine --host 127.0.0.1 --port 8000
```

> FastAPI interactive docs will be available at `http://127.0.0.1:8000/docs`.

### 4. Start the Next.js Web Application

In a second terminal:

```bash
pnpm dev
```

*(Windows shortcut: once setup above is done, you can launch PostgreSQL, FastAPI, and Next.js all at once anytime by running `.\scripts\start-dev.ps1` in PowerShell.)*

Open **http://localhost:3000** — verify all 3 status cards (**PostgreSQL 16**, **pgvector**, **FastAPI ML Engine**) are green (`GET /api/health` → `200 OK`), create an account, and upload a contract (or click **Try Sample Romanian Lease** for an instant demo).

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
# TypeScript typecheck & shared .ics calendar generator tests
pnpm typecheck
pnpm --filter @clauzaguard/shared test

# Python lint & test suite (OCR, PII scrubber, segmenter, omission audit, deadline radar, hybrid RAG, full pipeline)
services/ml-engine/.venv/Scripts/ruff.exe check services/ml-engine/app services/ml-engine/scripts services/ml-engine/training services/ml-engine/tests
services/ml-engine/.venv/Scripts/pytest.exe services/ml-engine/tests -v
```

### Fine-Tune Classifier & Run Ablation Benchmark
```bash
# 1. Prepare stratified train/val/test splits (merges CLAUDETTE ToS + curated Romanian clauses)
python services/ml-engine/training/prepare_dataset.py

# 2. Fine-tune xlm-roberta-base (or dumitrescustefan/bert-base-romanian-cased-v1) with Temperature Scaling
python services/ml-engine/training/train_classifier.py --model xlm-roberta-base --epochs 4

# 3. Run Precision/Recall/Macro-F1, ECE, SAFE-routing efficiency & Citation Faithfulness benchmark
python services/ml-engine/training/evaluate_ablation.py
```

---

## API Overview

| Service | Endpoint | Description |
| --- | --- | --- |
| **Web BFF (`:3000`)** | `GET /api/health` | Verifies PostgreSQL, `pgvector`, and FastAPI ML Engine connectivity |
| **Web BFF (`:3000`)** | `POST /api/documents` | Uploads a contract file or pasted text, runs Stages 1–5, persists report |
| **Web BFF (`:3000`)** | `GET / DELETE /api/documents/[id]` | Fetches audit report or permanently shreds stored file + DB rows |
| **Web BFF (`:3000`)** | `POST /api/documents/[id]/action` | Generates & saves a Negotiation Email, ANPC Complaint, or Withdrawal Notice |
| **Web BFF (`:3000`)** | `POST /api/cron/cleanup` | 30-day TTL automatic uploaded-file shredder (protected by `X-Service-Token`) |
| **Web BFF (`:3000`)** | `POST /api/extension/analyze` | CORS-enabled endpoint for live Chrome Extension webpage scans |
| **ML Engine (`:8000`)** | `POST /v1/analyze/file` | Full Stages 1–5 audit on PDF / DOCX / PNG / JPG uploads |
| **ML Engine (`:8000`)** | `POST /v1/analyze/text` | Fast Stages 2–5 audit on raw text / webpage DOM content |
| **ML Engine (`:8000`)** | `POST /v1/rag/search` | Direct hybrid `pgvector` + Romanian/English FTS statutory lookup |
| **ML Engine (`:8000`)** | `POST /v1/generate-action` | Grounded negotiation email / ANPC / withdrawal draft synthesis |

---

## Legal Disclaimer

> *ClauzaGuard oferă analiză informativă asistată de AI pe baza legislației publice și nu constituie consultanță juridică oficială.*
>
> *ClauzaGuard provides AI-assisted informational analysis based on public legislation and does not constitute official legal advice.*
