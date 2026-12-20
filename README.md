# 🔍 ForensicQuery — Ask Questions Across Evidence

**Challenge ID: FOR06** · HackDay 2.0 · 24-hour prototype · Status: demo-ready

!Synthetic Data Only !Challenge FOR06 !Tests !Streamlit

> ⚠ **SYNTHETIC / FICTIONAL CASE DATA ONLY** — every file in `data/` is invented for this
> hackathon. No real credentials, OTPs, PINs, PII, or confidential evidence exist anywhere in
> this repository. The banner is shown persistently in the UI.

---

## 🚀 Quickstart — 3 commands

```bash
git clone <your-public-repo-url> && cd Hackday2.0   # 1. get the code
pip install -r requirements.txt                     # 2. install (streamlit, requests, dotenv)
streamlit run app.py                                # 3. open the Investigative Workbench
```

**Run tests:**

```bash
python tests/test_engine.py                        # 8 unit tests (incl. PDF upload)
python -m unittest tests.test_integration -v       # 12 integration tests (mocked LLM + fallback)
```

**🔗 Live Demo:** `https://<your-app>.streamlitcloud.app` — deploy in 60 s with
[Streamlit Community Cloud](https://share.streamlit.io) (free): pick this repo →
file `app.py` → *Deploy*. *(Paste your link here after deploying.)*

Optional LLM mode: `cp .env.example .env` and add one free-tier key — with **no key the app
runs Deterministic Local Mode and still demos perfectly**.

---

## 🏗 Architecture & Dual-Gate Summary

```
┌─────────────────────┐      ┌────────────────────────────────────────────────┐
│  Case folder        │      │ rag_engine.py                                 │
│  data/<case>/       │─────▶│  1. Chunker — paragraph (txt) / record         │
│  (+ data/_uploads/) │      │     (json, csv) + metadata: source_file,       │
└─────────────────────┘      │     doc_type, chunk_id, timestamp              │
                             │  2. HybridIndex — BM25 ⊕ TF-IDF cosine         │
                             │     (deterministic, in-memory, no vector DB)   │
                             │  3. GATE 1 — best score ≥ strictness threshold │
                             │        │ pass            │ fail               │
                             │        ▼                 ▼                    │
                             │  Generation layer    ABSTAIN (no guess)       │
                             │  • free LLM (Gemini / Groq), strict           │
                             │    grounding prompt                           │
                             │  • or Deterministic Local Mode (offline,      │
                             │    extractive, same Gate 1 + coverage floor)  │
                             │        │                                      │
                             │        ▼                                      │
                             │  GATE 2 — every [chunk_id] must exist in      │
                             │  retrieved set + coverage ≥ 60%               │
                             │        │ pass            │ fail               │
                             │        ▼                 ▼                    │
                             │  GROUNDED answer     ABSTAIN (zero-halluc.)   │
                             └────────────────────────┬─────────────────────┘
                                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ app.py — Investigative Workbench (Streamlit, dark high-contrast theme)      │
│  Sidebar: case selector · inventory · uploader · strictness slider · tests │
│  Main: banner → metrics → Before/After strip → 3-Click Judge Tour →        │
│        Ask → answer card with GROUNDING GATE TRACE → meters →              │
│        audit-brief export → highlighted supporting excerpts                │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Zero-hallucination in one sentence:** Gate 1 refuses to answer below the evidence
threshold; the LLM must answer only from excerpts and cite every claim; Gate 2 re-checks
each citation against the retrieved set plus sentence coverage — anything failing is
replaced by a visible **ABSTAIN**, never a guess. Both gates are rendered live as a
**Grounding Gate Trace** on every answer card (`PASSED` / `TRIGGERED ABSTENTION`).

---

## 📦 Case Pack Overview

| Case | Scenario | Files | Records | Preset tests |
|---|---|---|---|---|
| **Case 01** `fictional_case_01` | Server room intrusion (incident report, chat, badge logs, statement, emails, firewall alerts, visitor log) | 7 | ~86 chunks | 4 — single-file fact · cross-file synthesis · contradiction · **abstain** |
| **Case 02** `fictional_case_02` | Supply-chain invoice discrepancy (PO, invoice JSON, approvals, goods receipt, chat) | 5 | ~45 chunks | 3 — single-file fact · cross-file compliance check · **abstain (PII)** |

Switch cases live in the sidebar — the engine indexes any folder under `data/` with
**zero code changes**; preset questions swap automatically.

---

## 1. The Problem vs. Our Solution (Evaluation #1)

| 🧾 Manual search today | ⚡ ForensicQuery |
|---|---|
| Open report + chat JSON + badge CSV + statement + emails + firewall separately | One question, all files indexed instantly |
| Skim 86+ records by eye per question (≈ 4–6 min) | Hybrid retrieval answers in < 100 ms |
| Cross-file links (chat ↔ badge ↔ log ↔ email) easy to miss | Links surface automatically with relevance scores |
| No provenance — hard to defend a claim in review | Every claim carries a verifiable `[chunk_id]` citation |
| Investigators either guess or over-qualify | **ABSTAINS** cleanly when evidence is insufficient |

The UI shows this as a persistent **Before vs. After strip**: *"manual cross-referencing
across X files / Y records ≈ 4.5 min per question → ForensicQuery in N ms, fully cited."*

## 2. Features Mapped to the Judging Rubric

| # | Criterion | Where it lives |
|---|---|---|
| 1 | Problem understanding | Before/After indicator + empty-state manual-vs-cited panel; 6-file multi-source case |
| 2 | Innovation | **Dual-gate Zero-Hallucination Engine** + visible **Grounding Gate Trace** + Confidence & Coverage meters |
| 3 | Technical implementation | Hybrid BM25 + TF-IDF → free-tier LLM with strict grounding → Gate 2 verification → Deterministic Local Mode; **19 automated tests** |
| 4 | Usability | High-contrast workbench + **3-Click Judge Tour** (45-second guided demo) |
| 5 | Impact | **Time Saved & Auditability strip** + **one-click Audit Brief export (.md/.txt)** |
| 6 | Scalability | Two live case folders, format-pluggable loaders — new case = new folder, no engine changes |
| 7 | Presentation clarity | FOR06 + synthetic badges up top, quickstart first, 4 demo buttons, 2-minute walkthrough |

## 3. Project Structure

```
Hackday2.0/
├── app.py                     # Investigative Workbench (Streamlit UI)
├── rag_engine.py              # chunking · hybrid retrieval · dual gates · LLM + fallback
├── requirements.txt           # streamlit, requests, python-dotenv (minimal)
├── .env.example               # optional free-tier LLM keys
├── .streamlit/config.toml     # high-contrast dark theme
├── data/
│   ├── fictional_case_01/     # Case 01 — server room intrusion (7 files)
│   │   ├── incident_report.txt
│   │   ├── team_chat_messages.json
│   │   ├── badge_access_logs.csv
│   │   ├── night_operator_statement.txt
│   │   ├── email_threads.txt
│   │   ├── firewall_alerts.csv
│   │   └── reception_visitor_log.csv
│   └── fictional_case_02/     # Case 02 — invoice discrepancy (5 files)
│       ├── purchase_order.txt
│       ├── vendor_invoice.json
│       ├── payment_approvals.csv
│       ├── goods_receipt.txt
│       └── procurement_chat.json
├── samples/
│   └── VR-07_forensic_addendum.pdf   # 2-page sample PDF — upload it via the UI
├── tests/
│   ├── test_engine.py         # 8 unit tests (zero-dependency runner, incl. PDF)
│   └── test_integration.py    # 12 integration tests (mocked LLM, unittest)
└── README.md                  # this file + 7-slide PPT script
```

**PDF case files are first-class:** the sidebar uploader accepts
`.txt / .json / .csv / .pdf` — PDFs are read page-by-page (`pypdf`), chunked
with `page N` tags shown on every excerpt, and indexed with zero engine changes.

New evidence formats: add a loader in `rag_engine.py` and extend `SUPPORTED_EXTENSIONS`.
New cases: create `data/<case_name>/` — the sidebar case selector picks it up automatically.

## 4. Two-Minute Live Walkthrough

| Time | Action | What the judge sees |
|---|---|---|
| 0:00 | Point at the banner, **Before/After strip**, and **3-Click Tour** | Problem framed in 5 seconds |
| 0:20 | **Test 1** (Case 01) | ✅ grounded card + **Gate 1/Gate 2 trace** + citations |
| 0:45 | **Test 2** | Cross-file synthesis: badge log + report cited together |
| 1:10 | **Test 3** | Contradiction: chat says "in the drawer", log says 23:41 entry |
| 1:30 | **Test 4** | ⛔ ABSTAIN with both gates visible — zero fabrication |
| 1:50 | Switch **Case 02 → Test B** | Instant re-index of an unrelated scenario |
| 2:05 | **Download Audit Brief** | One-click exportable proof of the whole exchange |

## 5. Synthetic Case Notes (what's planted where)

**Case 01 — Server Room Intrusion**
- **Single-file fact** (Test 1): VR-07 USB window 23:48:07 → 00:02:19 ≈ 14 minutes (`incident_report.txt`).
- **Cross-file** (Test 2): entry `23:41:12` by badge `E-2041` (`badge_access_logs.csv`) + USB activity (`incident_report.txt`) + "on the bus" claim (`team_chat_messages.json`) + operator sighting (`night_operator_statement.txt`).
- **Contradiction** (Test 3): chat 22:30 "badge left in desk drawer" vs. badge log `23:41:12 IN`.
- **Deliberately absent** (Test 4): attacker motive, exact financial loss, external IP — so abstention triggers cleanly.
- **New sources**: `email_threads.txt` (camera maintenance, badge policy, visitor badge), `firewall_alerts.csv` (VR-07 shows no external flows — consistent with "physical-access only") and `reception_visitor_log.csv` (reception sign-ins incl. contractor VIS-0231, cross-linked with the email thread).

**Case 02 — Invoice Discrepancy**
- **Single-file fact** (Test A): invoice `INV-4471` requests USD 47.50/unit, total 23,750.00 (`vendor_invoice.json`).
- **Cross-file** (Test B): PO says 42.00/unit, receipt shows 450 of 500 units, approval happened before receipt (`purchase_order.txt`, `goods_receipt.txt`, `payment_approvals.csv`).
- **Deliberately absent** (Test C): executive personal PII — the engine must abstain, never invent.

## 6. Deployment (both free)

### ▲ Landing page — Vercel (this repo is Vercel-ready)
The static landing page lives in `web/` with a root `vercel.json` that stages it
via the Build Output API (`buildCommand` copies `web/` → `/vercel/output/static`):

1. Push this repository to **public GitHub** (already done for PR #1).
2. Go to <https://vercel.com/new> → **Import** `R-A-H-U-L-g/Hackday2.0` →
   leave **Root Directory** and **Build Command** empty (the repo's
   `vercel.json` handles both) → **Deploy**.
3. Every push redeploys automatically. If the dashboard shows a saved
   Build/Output override, clear it so `vercel.json` applies. The interactive
   workbench itself cannot run on Vercel (Streamlit needs a persistent
   WebSocket server) — link to it from the landing page's Live Demo slot.

### 🖥 The app — Streamlit Community Cloud (free)
1. Open <https://share.streamlit.io> → **Deploy an app** → repo + `app.py`.
2. Optional: add `GEMINI_API_KEY` under *App settings → Secrets* — otherwise the app runs
   deterministic local mode and still demos perfectly.
3. Paste the resulting `https://<app>.streamlitcloud.app` link into the
   README Live Demo slot and the landing page hero.

---

## 7. 7-Slide PPT Script

### Slide 1 — Problem Statement
**Title:** Investigators drown in scattered evidence
**Bullets:**
- One incident = 7+ file types: reports, chat logs, access logs, statements, emails, firewall alerts, visitor logs
- Manual review: ~4–6 minutes per question, 86+ records to skim
- Findings are uncited → hard to audit, easy to misattribute
- Cross-file contradictions hide in plain sight
**Speaker script:** "A security analyst answering one question about last night's incident has to open an incident report, scroll a chat export, scan a badge CSV, read a witness statement, skim an email thread and check firewall alerts — then reconstruct the timeline in their head. It takes minutes, it's error-prone, and when they report an answer, nobody can prove which line of evidence it came from."

### Slide 2 — Proposed Solution
**Title:** ForensicQuery — ask questions across evidence, with citations
**Bullets:**
- Retrieval-based AI assistant over case documents
- Every claim carries an inline `[chunk_id]` citation
- Source excerpts + relevance score shown beside the answer
- **ABSTAINS** when evidence is insufficient — never guesses
**Speaker script:** "ForensicQuery turns a case folder into a question-answering workbench. You type a question, it retrieves the most relevant passages across every file, and answers only from them — each sentence cited. When the files don't contain the answer, it says ABSTAIN. That abstention, not the fluent answer, is the product."

### Slide 3 — Target Users
**Title:** Built for people who must defend every claim
**Bullets:**
- SOC / security operations analysts triaging incidents
- Digital forensics & e-discovery investigators
- Compliance and audit teams reconstructing timelines
- Procurement / AP auditors checking invoice trails
**Speaker script:** "Our primary user is the security analyst who has to hand a defensible timeline to a manager or regulator. The secondary users are anyone doing document-heavy reconstruction — legal, compliance, audit, even procurement forensics, as our second case pack shows. The common thread: their answers must be citable, and 'I think' is not an acceptable output."

### Slide 4 — Technical Approach
**Title:** Dual-gate zero-hallucination retrieval
**Bullets:**
- Chunking: paragraphs / records + metadata (source, type, id, timestamp)
- Hybrid retrieval: BM25 + TF-IDF cosine — fast, deterministic, zero vector DB
- **Gate 1:** evidence threshold — below it, ABSTAIN
- Free-tier LLM (Gemini/Groq) with strict grounding prompt
- **Gate 2:** every citation verified against retrieved set + coverage meter
- Deterministic Local Mode: same gate + coverage floor, offline fallback
- **Both gates visible live** as the Grounding Gate Trace on every answer
**Speaker script:** "Documents are chunked with metadata and scored by a hybrid BM25 plus TF-IDF index — no embeddings service, no vector database, runs anywhere in milliseconds. Gate 1 blocks answers below the strictness threshold. If an LLM is configured, it must cite every claim; Gate 2 then re-verifies each citation and measures sentence coverage — and both gates are printed on the answer card so a judge can audit the decision path in one glance. If any API key is missing or the API rate-limits, the deterministic local mode takes over with the exact same gates — the demo can never fail."

### Slide 5 — Market & Business Potential
**Title:** Cheap insurance for high-stakes investigation time
**Bullets:**
- Digital forensics & e-discovery is a multi-billion-dollar, double-digit-growth market
- Value lever: analyst hours — minutes saved per question compounds across cases
- Auditable citations + exported audit briefs reduce rework and liability exposure
- Freemium path: local mode free → team/cloud LLM tier for enterprises
**Speaker script:** "Every minute an investigator spends hunting for facts is billed or burned capacity. At four minutes saved per question and dozens of questions per case, the ROI is immediate. The one-click audit brief means every answer is also a filed artifact. The product can start free — fully offline — and monetise later through team workspaces, managed LLM grounding, and audit exports for regulated industries."

### Slide 6 — Scalability & Future Scope
**Title:** Proven pluggable — two cases, zero engine changes
**Bullets:**
- Case 01 and Case 02 load from the same engine — new case = one folder
- New formats = one loader; swap in embeddings/vector DB without touching the gates
- Multi-case workspaces, role-based access, full audit trails
- On-prem LLM option for air-gapped forensic labs
**Speaker script:** "We shipped two completely different fictional cases — a server-room intrusion and an invoice discrepancy — from one engine with no code changes between them; the sidebar just discovers them. The gates sit above retrieval, so upgrading to embeddings or a vector database improves recall without touching the abstention logic. Future scope adds multi-user workspaces, signed audit exports, and an on-prem model for labs that can't send evidence to the cloud."

### Slide 7 — If We Had More Time
**Title:** What we'd build next
**Bullets:**
- Golden-query evaluation harness with precision/abstention metrics
- PDF/email ingestion + table-aware chunking
- Timeline and entity graphs across files
- Streaming answers with per-claim confidence
- Browser extension: "ask this case" over any evidence viewer
**Speaker script:** "First, a golden-query test set so every retrieval or prompt change is measured on accuracy and abstention quality — we already ship 19 automated tests. Then richer ingestion — PDFs, emails, tables — and a timeline view that visualises contradictions automatically. Longer term, per-claim confidence streaming and a browser extension so investigators can question evidence wherever they're already reading it."

---

*HackDay 2.0 · Challenge FOR06 · ForensicQuery — synthetic data only · built to abstain.*
