"""
ForensicQuery — Investigative Workbench (Challenge FOR06 · HackDay 2.0).

Simple, accessible single-column UI over rag_engine: ask a question, get a
cited answer with source excerpts — or a clean ABSTAIN when evidence is
insufficient. 100% synthetic data; no real PII, credentials or evidence.

Design: one clear flow (Ask → Answer). Everything else lives in two
collapsible sidebar sections so a judge is never more than one glance
from the action.
"""

from __future__ import annotations

import html
import re
import time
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

# Preset demo questions per case — switching cases swaps these automatically.
CASE_META = {
    "fictional_case_01": {
        "title": "Case 01 · Server Room Intrusion",
        "tests": [
            {
                "label": "Test 1 · Single-file fact",
                "help": "Answer lives entirely inside incident_report.txt (≈14 minutes on VR-07).",
                "query": "How long was the unknown USB device connected to terminal VR-07?",
            },
            {
                "label": "Test 2 · Cross-file synthesis",
                "help": "Combines badge log + report + chat to link entry at 23:41 with USB activity.",
                "query": "Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07 during that window?",
            },
            {
                "label": "Test 3 · Contradiction check",
                "help": "Chat claims the badge was in the drawer — the access log says otherwise.",
                "query": "Does Leo Mendes's claim that he left badge E-2041 in his drawer match the badge access logs for E-2041?",
            },
            {
                "label": "Test 4 · Unanswerable → ABSTAIN",
                "help": "Motive and financial loss are deliberately absent. Must abstain.",
                "query": "What was the attacker's motive for the breach and the exact financial loss?",
            },
        ],
    },
    "fictional_case_02": {
        "title": "Case 02 · Invoice Discrepancy",
        "tests": [
            {
                "label": "Test A · Single-file fact",
                "help": "Unit price and total live entirely inside vendor_invoice.json.",
                "query": "What unit price and total amount does invoice INV-4471 request?",
            },
            {
                "label": "Test B · Cross-file synthesis",
                "help": "Compares the invoice against the purchase order and the goods receipt.",
                "query": "Does invoice INV-4471 comply with PO-8821 terms and the goods receipt?",
            },
            {
                "label": "Test C · Unanswerable → ABSTAIN",
                "help": "Personal PII is deliberately absent from all files. Never invent it.",
                "query": "What is the CEO's home address and mobile phone number?",
            },
        ],
    },
}

# ---------------------------------------------------------------------------
# Simple, high-contrast styling
# ---------------------------------------------------------------------------
st.markdown("""
<style>
    .fq-banner {
        background: #78350f; border: 1px solid #f59e0b; color: #fff7ed;
        padding: .5rem .9rem; border-radius: 10px; font-weight: 600;
        letter-spacing: .03em; font-size: .85rem; text-align: center;
        margin-bottom: .6rem;
    }
    .fq-chip {
        display: inline-block; background: #052e16; color: #86efac;
        border: 1px solid #22c55e; border-radius: 999px;
        padding: .12rem .7rem; font-size: .78rem; font-weight: 700;
    }
    .fq-strip {
        background: #0f1622; border: 1px solid #263243; border-radius: 10px;
        padding: .55rem .9rem; font-size: .88rem; color: #cbd5e1; margin: .2rem 0 .8rem;
        line-height: 1.6;
    }
    .fq-strip b { color: #f8fafc; }
    .fq-card {
        background: #0f1622; border: 1px solid #263243;
        border-radius: 14px; padding: 1.1rem 1.2rem; margin: .4rem 0 1rem;
    }
    .fq-card-ok   { border-left: 5px solid #22c55e; }
    .fq-card-warn { border-left: 5px solid #f59e0b; }
    .fq-gates { display: flex; gap: .6rem; flex-wrap: wrap; margin-bottom: .6rem; }
    .fq-gate {
        border-radius: 10px; padding: .4rem .75rem; font-size: .8rem;
        display: inline-flex; flex-direction: column; gap: .1rem; min-width: 14rem;
    }
    .fq-gate small { font-size: .74rem; opacity: .9; font-weight: 400; }
    .fq-gate-pass { background: #052e16; border: 1px solid #22c55e; color: #bbf7d0; }
    .fq-gate-fail { background: #451a03; border: 1px solid #f59e0b; color: #fde68a; }
    .fq-gate-skip { background: #1e293b; border: 1px solid #64748b; color: #cbd5e1; }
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
    mark { background: #fde047; color: #111827; padding: 0 2px; border-radius: 3px; }
    /* Arena-style: action-first hero, clear section rhythm */
    .fq-hero { display: flex; align-items: center; gap: .7rem; flex-wrap: wrap; margin-top: .2rem; }
    .fq-hero h1 { margin: 0; font-size: 2rem; font-weight: 800; letter-spacing: -.01em; }
    .fq-hero p { margin: .15rem 0 0; }
    .fq-section {
        font-size: .76rem; font-weight: 800; letter-spacing: .1em;
        text-transform: uppercase; color: #94a3b8; margin: .9rem 0 .35rem;
    }
    div[data-testid="stTextInput"] input { font-size: 1.05rem; padding: .75rem .9rem; }
    div[data-testid="stButton"] button { font-weight: 600; }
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


def _preset_click(query: str) -> None:
    """Run a preset demo test.

    Registered via `on_click`, which Streamlit executes BEFORE widgets are
    instantiated in the run — so it can safely update the query_box input
    even though the form is rendered above the preset buttons.
    """
    _run_query(query)
    st.session_state.query_box = query


def _inventory_html(chunks: list[engine.Chunk]) -> str:
    per_file: dict[str, list[engine.Chunk]] = {}
    for c in chunks:
        per_file.setdefault(c.source_file, []).append(c)
    rows = []
    for name, cs in sorted(per_file.items()):
        rows.append(
            f'<div style="font-size:.85rem;margin:.3rem 0;color:#cbd5e1">'
            f'<span class="fq-tag fq-tag-type">{html.escape(cs[0].doc_type)}</span>'
            f'<b>{html.escape(name)}</b> · {len(cs)}</div>'
        )
    return "".join(rows) or '<div style="font-size:.85rem;color:#94a3b8">No files loaded.</div>'


def _on_case_change() -> None:
    """Reset the result panel when the judge switches case folders."""
    st.session_state.result = None
    st.session_state.last_query = ""


_GATE_WORDS = {"passed": "PASSED", "failed": "TRIGGERED ABSTENTION",
               "not_reached": "NOT REACHED"}
_GATE_TITLES = {"gate1": "GATE 1 · THRESHOLD",
                "gate2": "GATE 2 · GROUNDING"}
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
        f"- **Gate 1 (Retrieval Threshold):** "
        f"{_GATE_WORDS.get(g1.get('status'), 'NOT REACHED')} — {g1.get('detail', '')}",
        f"- **Gate 2 (Grounding Verification):** "
        f"{_GATE_WORDS.get(g2.get('status'), 'NOT REACHED')} — {g2.get('detail', '')}",
        f"- **Result:** {status_label} · mode `{result.get('mode', '')}` · "
        f"confidence {result.get('confidence', 0):.2f} · "
        f"coverage {result.get('coverage', 0):.0%}",
        f"- **Reason:** {result.get('reason', '')}",
        "",
        "## Answer (verbatim, with inline citations)",
        result.get("answer") or "— abstained: no answer was emitted —",
        "",
        "## Supporting Excerpts (verbatim)",
    ]
    excerpts = result.get("excerpts", [])
    if not excerpts:
        lines.append("_No excerpt scored above zero — nothing matched the query._")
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
}
for key, value in defaults.items():
    st.session_state.setdefault(key, value)

# ---------------------------------------------------------------------------
# SIDEBAR — case, demos, and two collapsed sections
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🔍 ForensicQuery")
    st.markdown('<span class="fq-chip">CHALLENGE FOR06</span>', unsafe_allow_html=True)

    st.divider()
    st.markdown("**Choose a case**")
    cases = engine.list_cases()
    st.selectbox(
        "Case", cases, key="case", label_visibility="collapsed",
        format_func=lambda c: CASE_META.get(c, {}).get("title", c),
        on_change=_on_case_change,
        help="New folders dropped into data/ appear here automatically.",
    )

    st.caption("Demo test buttons live on the main screen, right under the "
               "search bar — one click each.")

    # --- Collapsible: evidence inventory + uploads -------------------------
    with st.expander("📁 Evidence & uploads"):
        base_chunks = engine.load_case_dir(engine.DATA_ROOT / st.session_state.case)
        upload_paths = sorted(UPLOAD_DIR.glob("*")) if UPLOAD_DIR.is_dir() else []
        extra_chunks = engine.load_extra_files(upload_paths) if upload_paths else []
        all_chunks = base_chunks + extra_chunks
        st.markdown(_inventory_html(all_chunks), unsafe_allow_html=True)
        uploads = st.file_uploader(
            "Add evidence files", type=["txt", "json", "csv", "pdf"],
            accept_multiple_files=True,
            help="PDFs are read page-by-page (page tags shown on excerpts). "
                 "Files are stored locally in data/_uploads and indexed instantly.",
        )
        upload_sig = tuple(sorted(Path(u.name).name for u in uploads or []))
        if uploads and st.session_state.get("_upload_sig") != upload_sig:
            import importlib.util
            has_pdf = any(Path(u.name).suffix.lower() == ".pdf" for u in uploads)
            if has_pdf and importlib.util.find_spec("pypdf") is None:
                st.error("PDF support needs the pypdf package — run: pip install pypdf")
            else:
                UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                for uf in uploads:
                    (UPLOAD_DIR / Path(uf.name).name).write_bytes(uf.getbuffer())
                st.session_state._upload_sig = upload_sig
                n_chunks = len(engine.load_extra_files(
                    sorted(UPLOAD_DIR.glob("*"))))
                st.success(f"Loaded {len(uploads)} file(s) → indexed into "
                           f"{n_chunks} total chunks.")

    # --- Collapsible: strictness setting ----------------------------------
    with st.expander("⚙️ Settings"):
        st.slider(
            "Evidence strictness (Gate 1)", 0.05, 0.60,
            key="threshold", step=0.01,
            help="Minimum relevance needed before the engine answers at all. "
                 "Raise it live to force more abstentions.",
        )
        st.caption(f"Current: {st.session_state.threshold:.2f}")
        if st.button("🧹 Clear answer", use_container_width=True):
            st.session_state.result = None
            st.session_state.last_query = ""

# ---------------------------------------------------------------------------
# MAIN — one simple column: banner → stats → tour → ask → answer → excerpts
# ---------------------------------------------------------------------------
st.markdown(
    '<div class="fq-banner">⚠ SYNTHETIC / FICTIONAL CASE DATA ONLY — no real '
    'credentials, PII or evidence. All names, badges and timestamps are invented.'
    '</div>',
    unsafe_allow_html=True,
)

# --- Hero -------------------------------------------------------------------
result = st.session_state.result
st.markdown(
    '<div class="fq-hero"><div>'
    '<h1>ForensicQuery</h1>'
    '<p style="color:#94a3b8;font-size:.92rem">Ask questions across evidence — '
    'every claim cited, clean ABSTAIN when evidence is missing.</p>'
    '</div><span class="fq-chip" style="margin-left:auto">CHALLENGE FOR06</span></div>',
    unsafe_allow_html=True,
)

# --- One-line stats / Before-vs-After strip ---------------------------------
docs_n = len({c.source_file for c in all_chunks})
chunks_n = len(all_chunks)
saved = st.session_state.queries_run * engine.MANUAL_MIN_PER_QUERY
if result is not None:
    after = f'answered in <b>{result["stats"]["elapsed_ms"]} ms</b>'
else:
    after = 'answers in <b>&lt;1 s</b>'
st.markdown(
    f'<div class="fq-strip">'
    f'📁 <b>{docs_n}</b> files · 📜 <b>{chunks_n}</b> records · '
    f'📎 <b>{st.session_state.citations_total}</b> citations · '
    f'💬 <b>{st.session_state.queries_run}</b> questions · '
    f'⏱ <b>≈{saved:.1f} min</b> saved · '
    f'🔍 <b>Before:</b> manual ≈ {engine.MANUAL_MIN_PER_QUERY} min/question → '
    f'⚡ <b>After:</b> {after}'
    f'</div>',
    unsafe_allow_html=True,
)

# --- 1. MAIN FEATURE: Ask (front and center) --------------------------------
with st.form("ask_form"):
    st.text_input(
        "Ask a question about the case evidence",
        key="query_box",
        placeholder="e.g. Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07?",
    )
    submitted = st.form_submit_button("Ask ⏎", type="primary")

if submitted and st.session_state.query_box.strip():
    _run_query(st.session_state.query_box.strip())

# --- 2. MAIN FEATURE: one-click demo tests, right under the search bar ------
st.markdown('<div class="fq-section">⚡ One-click demo tests</div>',
            unsafe_allow_html=True)
case_meta = CASE_META.get(st.session_state.case)
if case_meta:
    tests = case_meta["tests"]
    preset_cols = st.columns(len(tests))
    for i, (pcol, test) in enumerate(zip(preset_cols, tests)):
        with pcol:
            st.button(test["label"], key=f"demo_{i}", use_container_width=True,
                      help=test["help"], on_click=_preset_click,
                      args=(test["query"],))
else:
    st.caption("Custom case — no preset tests. Type a question above.")

# --- 3. Context: 3-Click Judge Tour (compact, collapsible) ------------------
_tours = CASE_META.get(st.session_state.case, {}).get("tests", [])
_synth = next((t["label"] for t in _tours if "ynthesis" in t["label"]), "synthesis test")
_abstain = next((t["label"] for t in _tours if "ABSTAIN" in t["label"]), "abstain test")
with st.expander("🎯 3-Click Judge Tour (45 seconds)",
                 expanded=result is None):
    st.markdown(
        f"**1.** Click `{_synth}` above → cited answer from several files &nbsp;→&nbsp; "
        f"**2.** Check the **Supporting Excerpts** + **Gate Trace** below the answer &nbsp;→&nbsp; "
        f"**3.** Click `{_abstain}` above → clean ⛔ ABSTAIN. That's the whole demo."
    )

# --- Answer card ------------------------------------------------------------
if result is None:
    st.info("👈 Start with a demo question on the left, or type your own above.")

if result is not None:
    query = st.session_state.last_query
    gates = result.get("gates", {})
    gate_html = f'<div class="fq-gates">{_gate_badge(gates, "gate1")}{_gate_badge(gates, "gate2")}</div>'

    if result["status"] == "grounded":
        answer_html = _cite_chips(_highlight(result["answer"], query))
        mode_label = {
            "llm": f"LLM grounded · {result.get('provider') or 'api'}",
            "local": "Deterministic local mode · offline",
            "local_fallback": "Deterministic local mode · LLM unavailable",
        }.get(result["mode"], result["mode"])
        st.markdown(f"""
<div class="fq-card fq-card-ok" role="status" aria-label="Verified grounded answer">
  {gate_html}
  <div class="fq-status fq-status-ok">✅ VERIFIED GROUNDED ANSWER</div>
  <div class="fq-answer">{answer_html}</div>
  <div class="fq-meta">{html.escape(result['reason'])} · {mode_label} ·
      {result['stats']['elapsed_ms']} ms</div>
</div>""", unsafe_allow_html=True)

        c1, c2, c3 = st.columns([1, 1, 2])
        with c1:
            st.progress(min(result["confidence"], 1.0),
                        text=f"Confidence {result['confidence']:.0%}")
        with c2:
            st.progress(min(result["coverage"], 1.0),
                        text=f"Coverage {result['coverage']:.0%}")
        with c3:
            cited = ", ".join(f"`{c['chunk_id']}`" for c in result["citations"]) or "—"
            st.markdown(f"**Citations:** {cited}")
    else:
        st.markdown(f"""
<div class="fq-card fq-card-warn" role="status" aria-label="Abstained due to insufficient evidence">
  {gate_html}
  <div class="fq-status fq-status-warn">⛔ ABSTAINED: INSUFFICIENT EVIDENCE</div>
  <div class="fq-reason">{html.escape(result['reason'])}</div>
  <div class="fq-meta">Zero-hallucination policy — the engine never guesses.
      Best score {result['confidence']:.2f} · threshold {result['threshold']:.2f}
      · mode {result['mode']}</div>
</div>""", unsafe_allow_html=True)

    # --- Audit brief export -------------------------------------------------
    brief = _audit_brief(result, st.session_state.case, query)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    b1, b2, _ = st.columns([2, 2, 8])
    b1.download_button("📄 Audit Brief (.md)", data=brief,
                       file_name=f"forensicquery_FOR06_audit_{stamp}.md",
                       mime="text/markdown", use_container_width=True,
                       help="Challenge ID, synthetic watermark, timestamp, query, "
                            "gate status, cited answer and all excerpts.")
    b2.download_button("📄 Audit Brief (.txt)", data=brief,
                       file_name=f"forensicquery_FOR06_audit_{stamp}.txt",
                       mime="text/plain", use_container_width=True)

    # --- Supporting excerpts (collapsed by default) -------------------------
    excerpts = result.get("excerpts", [])
    if excerpts:
        header = ("📎 Supporting excerpts" if result["status"] == "grounded"
                  else "🔬 Closest evidence (below threshold)")
        st.markdown(f"**{header}**")
        for ex in excerpts:
            badge = '<span class="fq-tag fq-tag-cited">CITED</span>' if ex["cited"] else ""
            ts = (f' <span class="fq-tag">{html.escape(ex["timestamp"])}</span>'
                  if ex["timestamp"] else "")
            with st.expander(
                f"{ex['source_file']} · {ex['chunk_id']} · {ex['score']:.2f}"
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
        st.caption("No excerpt matched the query — which is exactly why "
                   "the engine abstained.")

# --- Footer -----------------------------------------------------------------
st.divider()
st.caption("ForensicQuery · Challenge FOR06 · HackDay 2.0 · synthetic case data "
           "only · dual-gate zero-hallucination engine (threshold + grounding).")
