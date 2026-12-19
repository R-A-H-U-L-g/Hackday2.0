# ForensicQuery — Ask Questions Across Evidence

**Challenge ID: FOR06** · HackDay 2.0 · 24-hour prototype · Status: demo-ready

> ⚠ **SYNTHETIC / FICTIONAL CASE DATA ONLY** — every file in `data/` is invented for this
> hackathon. No real credentials, OTPs, PINs, PII, or confidential evidence are used anywhere
> in this repository. The banner is also shown persistently in the UI.

ForensicQuery is a retrieval-based AI assistant over fictional case documents. Ask a question
in plain English; get an answer with **inline citations** (`[chunk_id]`), the **source excerpts
side-by-side**, and — when the evidence is insufficient — a clean **ABSTAIN** instead of a guess.

---

## 1. The Problem vs. Our Solution (Evaluation #1)

| 🧾 Manual search today | ⚡ ForensicQuery |
|---|---|
| Open report + chat JSON + badge CSV + statement separately | One question, all files indexed instantly |
| Skim ~54 records by eye per question (≈ 4–6 min) | Hybrid retrieval answers in < 100 ms |
| Cross-file links (chat ↔ badge ↔ log) easy to miss | Links surfaces automatically with relevance scores |
| No provenance — hard to defend a claim in review | Every claim carries a verifiable `[chunk_id]` citation |
| Investigators either guess or over-qualify | **ABSTAINS** cleanly when evidence is insufficient |

## 2. Features Mapped to the Judging Rubric

| # | Criterion | Where it lives |
|---|---|---|
| 1 | Problem understanding | Empty-state "manual vs cited retrieval" panel (UI) + §1 above |
| 2 | Innovation | **Dual-gate Zero-Hallucination Abstention Engine** + **Confidence & Coverage meters** (`rag_engine.py`) |
| 3 | Technical implementation | Paragraph/record chunking with metadata → hybrid **BM25 + TF-IDF cosine** → free-tier LLM (Gemini/Groq) with strict grounding prompt → **Deterministic Local Mode** fallback |
| 4 | Usability | High-contrast **Investigative Workbench**: case selector, inventory, uploader, strictness slider, 4 one-click demo tests, color-coded status cards |
| 5 | Impact | **Time Saved & Auditability strip**: documents scanned, chunks evaluated, citations verified, est. time saved |
| 6 | Scalability | Loader + chunker are format-pluggable; drop a new folder into `data/` or a new format into `SUPPORTED_EXTENSIONS` — engine code unchanged |
| 7 | Presentation clarity | 5-second-scannable workbench, 4 demo buttons, 2-minute walkthrough (§7) |

## 3. Architecture

```
┌─────────────────────┐      ┌────────────────────────────────────────────────┐
│  Case folder        │      │ rag_engine.py                                 │
│  data/<case>/       │─────▶│  1. Chunker — paragraph (txt) / record         │
│   incident_report   │      │     (json, csv) + metadata: source_file,       │
│   team_chat.json    │      │     doc_type, chunk_id, timestamp              │
│   badge_logs.csv    │      │  2. HybridIndex — BM25 ⊕ TF-IDF cosine         │
│   operator_stmt.txt │      │     (deterministic, in-memory, no vector DB)   │
│  data/_uploads/ ◀───┤      │  3. GATE 1 — best score ≥ strictness threshold │
└─────────────────────┘      │        │ pass            │ fail               │
                             │        ▼                 ▼                    │
                             │  Generation layer    ABSTAIN (no guess)       │
                             │  • free LLM (Gemini / Groq) with              │
                             │    strict grounding prompt                    │
                             │  • or Deterministic Local Mode (offline,      │
                             │    extractive, same Gate 1)                   │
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
│  Sidebar: case · inventory · uploader · strictness slider · 4 demo tests   │
│  Main:   banner → metrics strip → Ask → status card → meters → excerpts    │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Zero-hallucination, in one sentence:** Gate 1 refuses to answer below the evidence
threshold; the LLM is instructed to answer only from excerpts and cite every claim;
Gate 2 then re-checks each citation against the retrieved set and the answer's coverage —
anything that fails is replaced by a visible ABSTAIN, never a plausible-sounding guess.

## 4. Quickstart (local, free, no API key needed)

```bash
git clone <your-public-repo-url> && cd Hackday2.0
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

streamlit run app.py            # → opens the Investigative Workbench
```

Optional LLM mode (free tier) — copy `.env.example` to `.env` and add one key:

```bash
cp .env.example .env            # then paste GEMINI_API_KEY=... or GROQ_API_KEY=...
streamlit run app.py            # with no key, the app runs Deterministic Local Mode
```

Engine CLI (handy for live demos outside the UI):

```bash
python rag_engine.py "Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07?"
python rag_engine.py "What was the attacker's motive?"     # → ABSTAINS
```

Self-tests (no test framework needed):

```bash
python tests/test_engine.py    # 7/7 tests — loading, retrieval, both gates, demo tests
```

## 5. Free Deployment (Streamlit Community Cloud)

1. Push this repository to a **public GitHub repo** (judges need access).
2. Open <https://share.streamlit.io> → **Deploy an app** → pick the repo, `app.py` as the file.
3. Optional: add `GEMINI_API_KEY` under *App settings → Secrets* as
   `GEMINI_API_KEY = "..."` — otherwise the app deploys in deterministic local mode and still demos perfectly.
4. Share the generated `https://<app>.streamlitcloud.app` link in your submission.

No paid services, no database, no vector store — the whole index is built in memory per query (< 10 ms at this scale).

## 6. Project Structure

```
Hackday2.0/
├── app.py                     # Phase 4 — Investigative Workbench (Streamlit UI)
├── rag_engine.py              # Phase 3 — chunking · hybrid retrieval · dual gates · LLM + fallback
├── requirements.txt           # Phase 1 — streamlit, requests, python-dotenv (minimal)
├── .env.example               # Phase 1 — optional free-tier LLM keys
├── .streamlit/config.toml     # high-contrast dark theme
├── data/
│   └── fictional_case_01/     # Phase 2 — 4 interconnected synthetic files
│       ├── incident_report.txt
│       ├── team_chat_messages.json
│       ├── badge_access_logs.csv
│       └── night_operator_statement.txt
├── tests/test_engine.py       # 7 zero-dependency self-tests
└── README.md                  # this file + 7-slide PPT script
```

New evidence formats: add a loader in `rag_engine.py` and extend `SUPPORTED_EXTENSIONS`.
New cases: create `data/<case_name>/` — the sidebar case selector picks it up automatically.

## 7. Two-Minute Live Walkthrough

| Time | Action | What the judge sees |
|---|---|---|
| 0:00 | Point at the banner + manual-vs-ForensicQuery panel | Problem framed in 5 seconds |
| 0:20 | **Test 1** | Green ✅ grounded card, "14 minutes on VR-07", citations, excerpts |
| 0:45 | **Test 2** | Badge log + report excerpts cited together — cross-file synthesis |
| 1:10 | **Test 3** | Contradiction: chat says "in the drawer", log says entry at 23:41 |
| 1:30 | **Test 4** | Amber ⛔ ABSTAINED card — zero fabrication, meters explained |
| 1:50 | Drag the **strictness slider** up and re-run Test 2 | Live gate demo: score drops below threshold → abstain |

## 8. Synthetic Case Notes (what's planted where)

- **Single-file fact** (Test 1): VR-07 USB window 23:48:07 → 00:02:19 ≈ 14 minutes (`incident_report.txt`).
- **Cross-file** (Test 2): entry `23:41:12` by badge `E-2041` (`badge_access_logs.csv`) + USB activity (`incident_report.txt`) + Leo's "on the bus" claim (`team_chat_messages.json`) + operator sighting (`night_operator_statement.txt`).
- **Contradiction** (Test 3): chat 22:30 "badge left in desk drawer" vs. badge log `23:41:12 IN`.
- **Deliberately absent** (Test 4): attacker motive, exact financial loss, external IP — so abstention triggers cleanly.

## 9. 7-Slide PPT Script

### Slide 1 — Problem Statement
**Title:** Investigators drown in scattered evidence
**Bullets:**
- One incident = 4+ file types: reports, chat logs, access logs, statements
- Manual review: ~4–6 minutes per question, 50+ records to skim
- Findings are uncited → hard to audit, easy to misattribute
- Cross-file contradictions hide in plain sight
**Speaker script:** "A security analyst answering one question about last night's incident has to open an incident report, scroll a chat export, scan a badge CSV, and read a witness statement — then reconstruct the timeline in their head. It takes minutes, it's error-prone, and when they report an answer, nobody can prove which line of evidence it came from."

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
- Night-ops / facility supervisors reviewing access events
**Speaker script:** "Our primary user is the security analyst who has to hand a defensible timeline to a manager or regulator. The secondary users are anyone doing document-heavy reconstruction — legal, compliance, audit. The common thread: their answers must be citable, and 'I think' is not an acceptable output."

### Slide 4 — Technical Approach
**Title:** Dual-gate zero-hallucination retrieval
**Bullets:**
- Chunking: paragraphs / records + metadata (source, type, id, timestamp)
- Hybrid retrieval: BM25 + TF-IDF cosine — fast, deterministic, zero vector DB
- **Gate 1:** evidence threshold — below it, ABSTAIN
- Free-tier LLM (Gemini/Groq) with strict grounding prompt
- **Gate 2:** every citation verified against retrieved set + coverage meter
- Deterministic Local Mode: same gate, offline extractive fallback
**Speaker script:** "Documents are chunked with metadata and scored by a hybrid BM25 plus TF-IDF index — no embeddings service, no vector database, runs anywhere in milliseconds. Gate 1 blocks answers below the strictness threshold. If an LLM is configured, it must cite every claim; Gate 2 then re-verifies each citation and measures sentence coverage. If any API key is missing or the API rate-limits, the deterministic local mode takes over with the exact same gate — the demo can never fail."

### Slide 5 — Market & Business Potential
**Title:** Cheap insurance for high-stakes investigation time
**Bullets:**
- Digital forensics & e-discovery is a multi-billion-dollar, double-digit-growth market
- Value lever: analyst hours — minutes saved per question compounds across cases
- Auditable citations reduce rework and liability exposure
- Freemium path: local mode free → team/cloud LLM tier for enterprises
**Speaker script:** "Every minute an investigator spends hunting for facts is billed or burned capacity. At four minutes saved per question and dozens of questions per case, the ROI is immediate. The product can start free — fully offline — and monetise later through team workspaces, managed LLM grounding, and audit exports for regulated industries."

### Slide 6 — Scalability & Future Scope
**Title:** Pluggable by design
**Bullets:**
- New formats = one loader; new cases = one folder under `data/`
- Swap in embeddings/vector DB without changing the gate logic
- Multi-case workspaces, role-based access, full audit trails
- On-prem LLM option for air-gapped forensic labs
**Speaker script:** "The engine is deliberately format-agnostic: drop a PDF or email exporter into the loader and it's indexed. The gates sit above retrieval, so upgrading to embeddings or a vector database improves recall without touching the abstention logic. Future scope adds multi-user workspaces, signed audit exports, and an on-prem model for labs that can't send evidence to the cloud."

### Slide 7 — If We Had More Time
**Title:** What we'd build next
**Bullets:**
- Golden-query evaluation harness with precision/abstention metrics
- PDF/email ingestion + table-aware chunking
- Timeline and entity graphs across files
- Streaming answers with per-claim confidence
- Browser extension: "ask this case" over any evidence viewer
**Speaker script:** "First, a golden-query test set so every retrieval or prompt change is measured on accuracy and abstention quality. Then richer ingestion — PDFs, emails, tables — and a timeline view that visualises contradictions automatically. Longer term, per-claim confidence streaming and a browser extension so investigators can question evidence wherever they're already reading it."

---

*HackDay 2.0 · Challenge FOR06 · ForensicQuery — synthetic data only · built to abstain.*
