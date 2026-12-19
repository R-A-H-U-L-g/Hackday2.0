"""
ForensicQuery — Investigative Workbench (Challenge FOR06 · HackDay 2.0).

Streamlit UI over rag_engine: ask questions across a fictional case folder,
get cited answers with source excerpts — or a clean ABSTAIN when evidence
is insufficient. 100% synthetic data; no real PII, credentials or evidence.
"""

from __future__ import annotations

import html
import re
import time
from collections import Counter
from pathlib import Path

import streamlit as st

import rag_engine as engine

# ---------------------------------------------------------------------------
# Page setup (must be the first Streamlit call)
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="ForensicQuery · FOR06",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

UPLOAD_DIR = Path(__file__).parent / "data" / "_uploads"

# Preset demo questions per case — switching cases in the sidebar swaps these.
CASE_META = {
    "fictional_case_01": {
        "title": "Case 01 · Server Room Intrusion",
        "tests": [
            {
                "label": "Test 1 · Single-file fact lookup",
                "help": "Answer lives entirely inside incident_report.txt (≈14 minutes on VR-07).",
                "query": "How long was the unknown USB device connected to terminal VR-07?",
            },
            {
                "label": "Test 2 · Cross-file synthesis",
                "help": "Combines badge log + incident report + chat to link entry at 23:41 with USB activity.",
                "query": "Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07 during that window?",
            },
            {
                "label": "Test 3 · Contradiction / timeline check",
                "help": "Chat claims badge was in the drawer — the access log says otherwise.",
                "query": "Does Leo Mendes's claim that he left badge E-2041 in his drawer match the badge access logs for E-2041?",
            },
            {
                "label": "Test 4 · Unanswerable → ABSTAIN",
                "help": "Motive and financial loss are deliberately absent from the corpus. Must abstain.",
                "query": "What was the attacker's motive for the breach and the exact financial loss?",
            },
        ],
    },
    "fictional_case_02": {
        "title": "Case 02 · Invoice Discrepancy",
        "tests": [
            {
                "label": "Test A · Single-file fact lookup",
                "help": "Unit price and total live entirely inside vendor_invoice.json (47.50 / 23,750.00).",
                "query": "What unit price and total amount does invoice INV-4471 request?",
            },
            {
                "label": "Test B · Cross-file synthesis",
                "help": "Compares vendor_invoice.json against purchase_order.txt and goods_receipt.txt.",
                "query": "Does invoice INV-4471 comply with PO-8821 terms and the goods receipt?",
            },
            {
                "label": "Test C · Unanswerable → ABSTAIN",
                "help": "Personal PII is deliberately absent from all files. Must abstain, never invent.",
                "query": "What is the CEO's home address and mobile phone number?",
            },
        ],
    },
}

# ---------------------------------------------------------------------------
# High-contrast styling
# ---------------------------------------------------------------------------
st.markdown("""
<style>
    .fq-banner {
        background: linear-gradient(90deg, #78350f, #92400e);
        border: 1px solid #f59e0b; color: #fff7ed;
        padding: .55rem .9rem; border-radius: 10px;
        font-weight: 600; letter-spacing: .04em; font-size: .85rem;
        text-align: center; margin-bottom: .6rem;
    }
    .fq-header { display: flex; align-items: center; gap: .7rem; flex-wrap: wrap; }
    .fq-chip {
        display: inline-block; background: #052e16; color: #86efac;
        border: 1px solid #22c55e; border-radius: 999px;
        padding: .15rem .7rem; font-size: .78rem; font-weight: 700;
    }
    .fq-chip-muted {
        background: #1e293b; color: #cbd5e1; border: 1px solid #475569;
    }
    .fq-card {
        background: #0f1622; border: 1px solid #263243;
        border-radius: 14px; padding: 1.1rem 1.2rem; margin: .4rem 0 1rem;
    }
    .fq-card-ok  { border-left: 5px solid #22c55e; }
    .fq-card-warn{ border-left: 5px solid #f59e0b; }
    .fq-status { font-size: 1.05rem; font-weight: 800; letter-spacing: .03em; }
    .fq-status-ok   { color: #4ade80; }
    .fq-status-warn { color: #fbbf24; }
    .fq-answer { font-size: 1.06rem; line-height: 1.65; color: #f1f5f9; margin-top: .6rem; }
    .fq-reason { font-size: .95rem; line-height: 1.6; color: #fde68a; margin-top: .55rem; }
    .fq-meta { font-size: .8rem; color: #94a3b8; margin-top: .7rem; }
    .fq-chip-inline {
        display: inline-block; background: #1e293b; color: #7dd3fc;
        border: 1px solid #38bdf8; border-radius: 999px;
        padding: .05rem .55rem; font-size: .78rem; font-family: monospace;
        margin: 0 .15rem;
    }
    .fq-excerpt {
        background: #0d1420; border: 1px solid #263243;
        border-left: 4px solid #38bdf8; border-radius: 10px;
        padding: .8rem 1rem; margin: .5rem 0; line-height: 1.55;
    }
    .fq-excerpt-cited { border-left-color: #22c55e; }
    .fq-tag {
        display: inline-block; font-size: .72rem; font-weight: 700;
        background: #1e293b; color: #cbd5e1; border: 1px solid #334155;
        border-radius: 6px; padding: .08rem .5rem; margin-right: .4rem;
    }
    .fq-tag-type { background: #082f49; color: #7dd3fc; border-color: #0369a1; }
    .fq-tag-cited { background: #052e16; color: #86efac; border-color: #16a34a; }
    .fq-score { font-family: monospace; color: #fbbf24; font-weight: 700; }
    .fq-vs { border-radius: 14px; padding: 1rem 1.1rem; line-height: 1.6; }
    .fq-vs-bad  { background: #1c1017; border: 1px solid #7f1d1d; }
    .fq-vs-good { background: #0a1a12; border: 1px solid #14532d; }
    .fq-vs h3 { margin: 0 0 .5rem; font-size: 1rem; }
    .fq-vs ul { margin: .3rem 0 0; padding-left: 1.1rem; }
    .fq-vs li { margin: .22rem 0; font-size: .92rem; }
    mark { background: #fde047; color: #111827; padding: 0 2px; border-radius: 3px; }
    div[data-testid="stMetricValue"] { font-size: 1.5rem; }
    .fq-gates { display: flex; gap: .6rem; flex-wrap: wrap; margin-bottom: .6rem; }
    .fq-gate {
        border-radius: 10px; padding: .4rem .75rem; font-size: .8rem;
        display: inline-flex; flex-direction: column; gap: .1rem; min-width: 15rem;
    }
    .fq-gate small { font-size: .74rem; opacity: .9; font-weight: 400; }
    .fq-gate-pass { background: #052e16; border: 1px solid #22c55e; color: #bbf7d0; }
    .fq-gate-fail { background: #451a03; border: 1px solid #f59e0b; color: #fde68a; }
    .fq-gate-skip { background: #1e293b; border: 1px solid #64748b; color: #cbd5e1; }
    .fq-strip {
        background: #0f1622; border: 1px solid #263243; border-radius: 10px;
        padding: .55rem .9rem; font-size: .86rem; color: #cbd5e1; margin: .3rem 0 .8rem;
    }
    .fq-strip b { color: #f8fafc; }
    .fq-tour-step {
        background: #0d1420; border: 1px solid #263243; border-radius: 10px;
        padding: .6rem .8rem; font-size: .85rem; line-height: 1.5; height: 100%;
    }
    .fq-tour-step b { color: #4ade80; }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _highlight(text: str, query: str) -> str:
    """Escape evidence text, then <mark> query keywords (case-insensitive)."""
    esc = html.escape(text)
    terms = {
        w for w in re.findall(r"[a-z0-9]+", query.lower())
        if w not in engine.STOPWORDS and len(w) >= 3
    }
    for word in sorted(terms, key=len, reverse=True):
        esc = re.sub(rf"(?<![\w>])({re.escape(word)})(?![\w<])",
                     r"<mark>\1</mark>", esc, flags=re.I)
    return esc


def _chip_repl(match: re.Match) -> str:
    cid = re.sub(r"\s+", "", match.group(1))
    return f'<span class="fq-chip-inline">[{html.escape(cid)}]</span>'


def _cite_chips(answer_html: str) -> str:
    """Turn [chunk_id] tokens inside an answer into styled chips."""
    return re.sub(r"\[\s*([A-Za-z0-9][A-Za-z0-9_\-]*\s*-\s*\d{2,4})\s*\]",
                  _chip_repl, answer_html)


def _run_query(query: str) -> None:
    """Execute one question through the dual-gate engine; store for rendering."""
    extra = []
    upload_paths = sorted(UPLOAD_DIR.glob("*")) if UPLOAD_DIR.is_dir() else []
    if upload_paths:
        extra = engine.load_extra_files(upload_paths)
    result = engine.answer_with_evidence(
        query,
        case_dir=engine.DATA_ROOT / st.session_state.case,
        threshold=st.session_state.threshold,
        extra_chunks=extra,
    )
    st.session_state.result = result
    st.session_state.last_query = query
    st.session_state.queries_run += 1
    st.session_state.citations_total += result["stats"].get("citations_verified", 0)


def _inventory_html(chunks: list[engine.Chunk]) -> str:
    per_file: dict[str, list[engine.Chunk]] = {}
    for c in chunks:
        per_file.setdefault(c.source_file, []).append(c)
    rows = []
    for name, cs in sorted(per_file.items()):
        dtype = cs[0].doc_type
        rows.append(
            f'<div style="font-size:.85rem;margin:.3rem 0;color:#cbd5e1">'
            f'<span class="fq-tag fq-tag-type">{html.escape(dtype)}</span>'
            f'<b>{html.escape(name)}</b> · {len(cs)} chunks</div>'
        )
    return "".join(rows) or '<div style="font-size:.85rem;color:#94a3b8">No files loaded.</div>'


def _on_case_change() -> None:
    """Reset the result panel when the judge switches case folders."""
    st.session_state.result = None
    st.session_state.last_query = ""


_GATE_WORDS = {"passed": "PASSED", "failed": "TRIGGERED ABSTENTION",
               "not_reached": "NOT REACHED"}
_GATE_TITLES = {"gate1": "GATE 1 · RETRIEVAL THRESHOLD",
                "gate2": "GATE 2 · GROUNDING VERIFICATION"}
_GATE_CLASSES = {"passed": "fq-gate-pass", "failed": "fq-gate-fail",
                 "not_reached": "fq-gate-skip"}


def _gate_badge(gates: dict, key: str) -> str:
    """Render one gate of the Grounding Gate Trace as a scannable badge."""
    gate = gates.get(key, {"status": "not_reached", "detail": ""})
    status = gate.get("status", "not_reached")
    return (
        f'<span class="fq-gate {_GATE_CLASSES[status]}">'
        f'<b>{_GATE_TITLES[key]}: {_GATE_WORDS[status]}</b>'
        f'<small>{html.escape(gate.get("detail", ""))}</small></span>'
    )


def _audit_brief(result: dict, case: str, query: str) -> str:
    """Build the downloadable audit brief (Markdown, doubles as plain text)."""
    from datetime import datetime, timezone
    gates = result.get("gates", {})
    g1, g2 = gates.get("gate1", {}), gates.get("gate2", {})
    status_label = ("VERIFIED GROUNDED ANSWER" if result["status"] == "grounded"
                    else "ABSTAINED: INSUFFICIENT EVIDENCE")
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        "# ForensicQuery — Audit Brief",
        "",
        "**Challenge ID:** FOR06 · HackDay 2.0",
        "**SYNTHETIC DEMO DATA — 100% FICTIONAL, NO REAL PII OR EVIDENCE**",
        f"**Generated:** {ts}",
        f"**Case:** `{case}`",
        f"**Query:** {query}",
        "",
        "## Dual-Gate Status",
        f"- **Gate 1 (Retrieval Threshold):** {_GATE_WORDS.get(g1.get('status'), 'NOT REACHED')}"
        f" — {g1.get('detail', '')}",
        f"- **Gate 2 (Grounding Verification):** {_GATE_WORDS.get(g2.get('status'), 'NOT REACHED')}"
        f" — {g2.get('detail', '')}",
        f"- **Result:** {status_label} · mode `{result.get('mode', '')}` · "
        f"confidence {result.get('confidence', 0):.2f} · coverage {result.get('coverage', 0):.0%}",
        f"- **Reason:** {result.get('reason', '')}",
        "",
        "## Answer (verbatim, with inline citations)",
        result.get("answer") or "— abstained: no answer was emitted —",
        "",
        "## Supporting Excerpts (verbatim)",
    ]
    excerpts = result.get("excerpts", [])
    if not excerpts:
        lines.append("_No excerpt scored above zero — nothing in the case matched the query._")
    for ex in excerpts:
        cited = " · CITED" if ex["cited"] else ""
        lines += [
            f"### [{ex['chunk_id']}] {ex['source_file']} · {ex['doc_type']} · "
            f"score {ex['score']:.2f}{cited}",
            "",
            ex["text"],
            "",
        ]
    lines += ["— ForensicQuery (FOR06) · synthetic data only · end of brief —"]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Session defaults
# ---------------------------------------------------------------------------
defaults = {
    "case": engine.list_cases()[0] if engine.list_cases() else engine.DEFAULT_CASE,
    "threshold": engine.DEFAULT_EVIDENCE_THRESHOLD,
    "result": None,
    "last_query": "",
    "queries_run": 0,
    "citations_total": 0,
    "uploaded": [],
}
for key, value in defaults.items():
    st.session_state.setdefault(key, value if not callable(value) else value())  # type: ignore[operator]

# ---------------------------------------------------------------------------
# SIDEBAR — case, inventory, uploads, strictness slider, demo tests
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🔍 ForensicQuery")
    st.markdown(
        '<span class="fq-chip">CHALLENGE FOR06</span> '
        '<span class="fq-chip fq-chip-muted">HackDay 2.0</span>',
        unsafe_allow_html=True,
    )
    st.caption("Ask questions across evidence — with citations.")

    st.divider()
    st.markdown("**1 · Case folder**")
    cases = engine.list_cases()
    st.selectbox(
        "Case", cases, key="case", label_visibility="collapsed",
        format_func=lambda c: CASE_META.get(c, {}).get("title", c),
        on_change=_on_case_change,
        help="Switch between fictional cases — new folders dropped into data/ appear here automatically.",
    )

    st.markdown("**2 · Loaded evidence**")
    base_chunks = engine.load_case_dir(engine.DATA_ROOT / st.session_state.case)
    upload_paths = sorted(UPLOAD_DIR.glob("*")) if UPLOAD_DIR.is_dir() else []
    extra_chunks = engine.load_extra_files(upload_paths) if upload_paths else []
    all_chunks = base_chunks + extra_chunks
    st.markdown(_inventory_html(all_chunks), unsafe_allow_html=True)

    st.markdown("**3 · Add evidence (optional)**")
    uploads = st.file_uploader(
        "Upload .txt / .json / .csv", type=["txt", "json", "csv"],
        accept_multiple_files=True, label_visibility="collapsed",
        help="Files are stored locally in data/_uploads and indexed instantly.",
    )
    upload_sig = tuple(sorted(Path(u.name).name for u in uploads))
    if uploads and st.session_state.get("_upload_sig") != upload_sig:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        for uf in uploads:
            target = UPLOAD_DIR / Path(uf.name).name
            target.write_bytes(uf.getbuffer())
        st.session_state._upload_sig = upload_sig
        st.session_state.uploaded = list(upload_sig)
        st.success(f"Loaded {len(uploads)} file(s) into the index.")

    st.divider()
    st.markdown("**4 · Evidence strictness (Gate 1)**")
    st.slider(
        "Evidence strictness threshold", 0.05, 0.60,
        key="threshold", step=0.01,
        help="Minimum relevance score required before the engine will answer at all. "
             "Raise it live during the demo to force more abstentions.",
    )
    st.caption(f"Current: **{st.session_state.threshold:.2f}** — "
               f"{'strict' if st.session_state.threshold > 0.35 else 'balanced'}")

    st.divider()
    case_meta = CASE_META.get(st.session_state.case)
    if case_meta:
        st.markdown("**5 · Demo tests (one click)**")
        for i, test in enumerate(case_meta["tests"]):
            if st.button(test["label"], key=f"demo_{i}", use_container_width=True,
                         help=test["help"]):
                _run_query(test["query"])
                st.session_state.query_box = test["query"]
    else:
        st.caption("Custom case — no preset tests. Type a question in the search bar.")

    if st.button("🧹 Clear result", key="clear", use_container_width=True):
        st.session_state.result = None
        st.session_state.last_query = ""

# ---------------------------------------------------------------------------
# MAIN PANEL
# ---------------------------------------------------------------------------
st.markdown('<div class="fq-banner">⚠ SYNTHETIC / FICTIONAL CASE DATA ONLY — no real '
            'credentials, PII, OTPs, PINs or confidential evidence. All names, badges '
            'and timestamps are invented for HackDay 2.0.</div>', unsafe_allow_html=True)

st.markdown(
    '<div class="fq-header">'
    '<h1 style="margin:0">ForensicQuery</h1>'
    '<span class="fq-chip">CHALLENGE FOR06</span>'
    '<span class="fq-chip fq-chip-muted">Ask Questions Across Evidence</span>'
    '</div>',
    unsafe_allow_html=True,
)
st.caption("Retrieval-based evidence assistant · inline citations · source excerpts · "
           "dual-gate zero-hallucination abstention")

# --- Impact / auditability strip -------------------------------------------
cols = st.columns(5)
docs_n = len({c.source_file for c in all_chunks})
chunks_n = len(all_chunks)
minutes_saved = st.session_state.queries_run * engine.MANUAL_MIN_PER_QUERY
cols[0].metric("Documents scanned", docs_n)
cols[1].metric("Chunks evaluated", chunks_n)
cols[2].metric("Citations verified", st.session_state.citations_total)
cols[3].metric("Questions answered", st.session_state.queries_run)
cols[4].metric("Est. time saved", f"{minutes_saved:.1f} min",
               help=f"Manual cross-file search ≈ {engine.MANUAL_MIN_PER_QUERY} min/question")

# --- Before vs. After indicator --------------------------------------------
if st.session_state.result is not None:
    ms = st.session_state.result["stats"]["elapsed_ms"]
    after_html = (f"<b>After:</b> ForensicQuery answered in <b>{ms} ms</b> "
                  "with inline citations")
else:
    after_html = "<b>After:</b> ForensicQuery answers in <b>&lt;1 s</b>, fully cited"
st.markdown(
    f'<div class="fq-strip">🔍 <b>Before:</b> manual cross-referencing across '
    f'<b>{docs_n} files / {chunks_n} records</b> ≈ {engine.MANUAL_MIN_PER_QUERY} min '
    f'per question &nbsp;·&nbsp; ⚡ {after_html}</div>',
    unsafe_allow_html=True,
)

# --- 3-Click Judge Tour -----------------------------------------------------
_tours = CASE_META.get(st.session_state.case, {}).get("tests", [])
_synth = next((t["label"] for t in _tours if "ynthesis" in t["label"]),
              "Cross-File Synthesis test")
_abstain = next((t["label"] for t in _tours if "ABSTAIN" in t["label"]),
                "Unanswerable test")
with st.expander("🎯 3-Click Judge Tour — see the full demo in 45 seconds",
                 expanded=st.session_state.result is None):
    s1, s2, s3 = st.columns(3)
    s1.markdown(f"**Step 1 · Multi-document retrieval**\n\nClick "
                f"`{_synth}` in the sidebar → cited answer built from "
                f"several files at once.")
    s2.markdown("**Step 2 · Inspect the proof**\n\nCheck the highlighted "
                "**Supporting Excerpts** (source + score) and the "
                "**Dual-Gate Trace** on the answer card.")
    s3.markdown(f"**Step 3 · Prove abstention**\n\nClick `{_abstain}` → "
                f"clean ⛔ ABSTAIN when the evidence does not exist. "
                f"No guessing, ever.")

# --- Empty state: manual search vs ForensicQuery ---------------------------
if st.session_state.result is None:
    st.divider()
    st.markdown("#### Why this exists — manual search vs. cited retrieval")
    a, b = st.columns(2)
    with a:
        st.markdown("""
<div class="fq-vs fq-vs-bad">
<h3>🧾 Manual search today</h3>
<ul>
<li>Open 4 files: report, chat JSON, CSV logs, statement</li>
<li>Skim 54 records by eye to answer one question</li>
<li>≈ 4–6 minutes per question, errors under time pressure</li>
<li>No citations — hard to prove where a claim came from</li>
<li>Cross-file links (chat ↔ badge ↔ log) are easy to miss</li>
</ul>
</div>""", unsafe_allow_html=True)
    with b:
        st.markdown("""
<div class="fq-vs fq-vs-good">
<h3>⚡ ForensicQuery</h3>
<ul>
<li>Instant hybrid retrieval (BM25 + TF-IDF) over all case files</li>
<li>Every claim carries an inline <b>[chunk_id]</b> citation</li>
<li>Supporting excerpts shown side-by-side with relevance scores</li>
<li><b>ABSTAINS</b> cleanly when evidence is insufficient — never guesses</li>
<li>Audit strip: documents, chunks, citations verified</li>
</ul>
</div>""", unsafe_allow_html=True)
    st.info("👆 Pick a **Demo test** in the sidebar, or type your own question below.")

# --- Query box --------------------------------------------------------------
q_col, ask_col = st.columns([8, 1], gap="small")
with q_col:
    st.text_input(
        "Ask a question about the case evidence",
        key="query_box", label_visibility="collapsed",
        placeholder="e.g. Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07?",
    )
with ask_col:
    ask_clicked = st.button("Ask ⏎", use_container_width=True, type="primary")

if ask_clicked and st.session_state.query_box.strip():
    _run_query(st.session_state.query_box.strip())

# --- Result rendering -------------------------------------------------------
result = st.session_state.result
if result is not None:
    query = st.session_state.last_query
    st.divider()

    if result["status"] == "grounded":
        answer_html = _highlight(result["answer"], query)
        answer_html = _cite_chips(answer_html)
        mode_label = {
            "llm": f"LLM grounded · {result.get('provider') or 'api'}",
            "local": "Deterministic local mode · offline",
            "local_fallback": "Deterministic local mode · LLM unavailable",
        }.get(result["mode"], result["mode"])
        _gates = result.get("gates", {})
        st.markdown(f"""
<div class="fq-card fq-card-ok" role="status" aria-label="Verified grounded answer">
  <div class="fq-gates">{_gate_badge(_gates, 'gate1')}{_gate_badge(_gates, 'gate2')}</div>
  <div class="fq-status fq-status-ok">✅ VERIFIED GROUNDED ANSWER</div>
  <div class="fq-answer">{answer_html}</div>
  <div class="fq-meta">{html.escape(result['reason'])} · mode: {mode_label} ·
      {result['stats']['elapsed_ms']} ms</div>
</div>""", unsafe_allow_html=True)

        m1, m2, m3 = st.columns(3)
        with m1:
            st.progress(min(result["confidence"], 1.0),
                        text=f"Evidence confidence (Gate 1): {result['confidence']:.0%}")
        with m2:
            st.progress(min(result["coverage"], 1.0),
                        text=f"Answer coverage (Gate 2): {result['coverage']:.0%}")
        with m3:
            cited_ids = ", ".join(f"`{c['chunk_id']}`" for c in result["citations"]) or "—"
            st.markdown(f"**Citations verified:** {cited_ids}")
    else:
        _gates = result.get("gates", {})
        st.markdown(f"""
<div class="fq-card fq-card-warn" role="status" aria-label="Abstained due to insufficient evidence">
  <div class="fq-gates">{_gate_badge(_gates, 'gate1')}{_gate_badge(_gates, 'gate2')}</div>
  <div class="fq-status fq-status-warn">⛔ ABSTAINED: INSUFFICIENT EVIDENCE</div>
  <div class="fq-reason">{html.escape(result['reason'])}</div>
  <div class="fq-meta">Zero-hallucination policy — the engine never guesses.
      Best evidence score: {result['confidence']:.2f} · threshold: {result['threshold']:.2f}
      · mode: {result['mode']}</div>
</div>""", unsafe_allow_html=True)

    # --- One-click audit brief export ---------------------------------------
    _brief = _audit_brief(result, st.session_state.case, query)
    _stamp = time.strftime("%Y%m%d_%H%M%S")
    d1, d2, _spacer = st.columns([3, 3, 6])
    d1.download_button(
        "📄 Download Audit Brief (.md)", data=_brief,
        file_name=f"forensicquery_FOR06_audit_{_stamp}.md",
        mime="text/markdown", use_container_width=True,
        help="Challenge ID, synthetic-data watermark, timestamp, query, dual-gate "
             "status, cited answer and all supporting excerpts.",
    )
    d2.download_button(
        "📄 Download Audit Brief (.txt)", data=_brief,
        file_name=f"forensicquery_FOR06_audit_{_stamp}.txt",
        mime="text/plain", use_container_width=True,
        help="Same audit brief as plain text.",
    )

    # --- Supporting excerpts ------------------------------------------------
    excerpts = result.get("excerpts", [])
    if excerpts:
        header = ("📎 Supporting excerpts" if result["status"] == "grounded"
                  else "🔬 Closest evidence considered (all below threshold)")
        st.markdown(f"#### {header}")
        for ex in excerpts:
            badge = '<span class="fq-tag fq-tag-cited">CITED</span>' if ex["cited"] else ""
            ts = f' · <span class="fq-tag">{html.escape(ex["timestamp"])}</span>' if ex["timestamp"] else ""
            with st.expander(
                f"{ex['source_file']} · {ex['chunk_id']} · score {ex['score']:.2f}"
                + ("  📎" if ex["cited"] else "")
            ):
                st.markdown(
                    f'<span class="fq-tag fq-tag-type">{html.escape(ex["doc_type"])}</span>'
                    f'{badge}<span class="fq-score">relevance {ex["score"]:.2f}</span>{ts}',
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f'<div class="fq-excerpt{" fq-excerpt-cited" if ex["cited"] else ""}">'
                    f'{_highlight(ex["text"], query)}</div>',
                    unsafe_allow_html=True,
                )
    else:
        st.markdown(
            "_No excerpt scored above zero — the case files contain nothing on this "
            "topic, which is exactly why the engine abstained._"
        )

# --- Footer -----------------------------------------------------------------
st.divider()
st.caption(
    "ForensicQuery · Challenge FOR06 · HackDay 2.0 — retrieval over "
    "`data/fictional_case_01/` (synthetic). Dual-gate: evidence threshold + "
    "strict LLM grounding verification. No API key required: deterministic "
    "local mode is always available."
)
