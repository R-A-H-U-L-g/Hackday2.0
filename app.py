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
# Premium enterprise design system (visual only — no logic changes)
# Palette: bg #0B1120 · sidebar #111B2E · card #18243A · accent #3985F5
#          text #E8EEF8 · muted #8996AA · border #29374D
#          success #22C55E · warning #E5A83B · error #EF4444
# ---------------------------------------------------------------------------
st.markdown("""
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
:root {
    --bg: #0B1120; --side: #111B2E; --card: #18243A; --accent: #3985F5;
    --text: #E8EEF8; --muted: #8996AA; --border: #29374D;
    --ok: #22C55E; --warn: #E5A83B; --err: #EF4444;
}
html { scroll-behavior: smooth; }
[id] { scroll-margin-top: 5.5rem; }

/* ---------- Global chrome ---------- */
.stApp, .main .block-container {
    font-family: 'Inter', -apple-system, 'Segoe UI', Roboto, sans-serif;
}
.main .block-container { max-width: 1180px; padding-top: 1.3rem; padding-bottom: 2rem; }
.stApp { background: var(--bg); color: var(--text); }
section[data-testid="stSidebar"] {
    background: var(--side); border-right: 1px solid var(--border);
    transition: box-shadow .2s ease;
}
section[data-testid="stSidebar"] .block-container { padding-top: 1.1rem; padding-left: 1.1rem; padding-right: 1.1rem; }
header[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }
h1, h2, h3 { color: var(--text); letter-spacing: -.01em; font-weight: 700; }
h1 { font-size: 1.55rem !important; }
h2 { font-size: 1.25rem !important; }
h3 { font-size: 1.05rem !important; }
p, li { line-height: 1.6; color: var(--text); }
[data-testid="stCaptionContainer"], small, .stCaption { color: var(--muted) !important; }
[data-testid="stDivider"] hr { border-color: var(--border); opacity: 1; }

/* ---------- Buttons ---------- */
[data-testid="stButton"] button, [data-testid="stDownloadButton"] button {
    background: transparent; border: 1px solid var(--border); color: var(--text);
    border-radius: 8px; font-weight: 600; font-size: .88rem; min-height: 2.55rem;
    transition: background .15s ease, border-color .15s ease, color .15s ease;
}
[data-testid="stButton"] button:hover, [data-testid="stDownloadButton"] button:hover {
    border-color: var(--accent); color: #fff; background: rgba(57,133,245,.10);
}
[data-testid="stFormSubmitButton"] button {
    background: var(--accent) !important; border: 1px solid var(--accent) !important;
    color: #fff !important; border-radius: 8px; font-weight: 600; font-size: .95rem;
    min-height: 2.7rem; padding: 0 1.6rem;
    transition: filter .15s ease, transform .1s ease;
}
[data-testid="stFormSubmitButton"] button:hover { filter: brightness(1.12); }
[data-testid="stFormSubmitButton"] button:active { transform: translateY(1px); }
[data-testid="stButton"] button:focus-visible,
[data-testid="stFormSubmitButton"] button:focus-visible,
[data-testid="stDownloadButton"] button:focus-visible {
    outline: 2px solid var(--accent); outline-offset: 2px;
}

/* ---------- Inputs ---------- */
[data-testid="stTextInput"] input, [data-testid="stFormTextInput"] input {
    background: var(--card); border: 1px solid var(--border); color: var(--text);
    border-radius: 8px; font-size: 1rem; padding: .7rem .9rem;
    transition: border-color .15s ease, box-shadow .15s ease;
}
[data-testid="stTextInput"] input:focus, [data-testid="stFormTextInput"] input:focus {
    border-color: var(--accent); box-shadow: 0 0 0 3px rgba(57,133,245,.18);
}
[data-testid="stTextInput"] input::placeholder { color: var(--muted); opacity: .75; }
[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
    background: var(--card); border: 1px solid var(--border); color: var(--text);
    border-radius: 8px; transition: border-color .15s ease;
}
[data-testid="stSelectbox"] div[data-baseweb="select"]:hover { border-color: var(--accent); }
[data-testid="stSlider"] [role="slider"] {
    background: var(--accent); border: 2px solid #fff;
}
[data-testid="stSlider"] div[data-baseweb="rail"] { background: var(--border); }

/* ---------- Upload dropzone ---------- */
[data-testid="stFileUploader"] section {
    background: var(--side); border: 1px dashed var(--border); border-radius: 10px;
    transition: border-color .15s ease, background .15s ease;
}
[data-testid="stFileUploader"] section:hover {
    border-color: var(--accent); background: rgba(57,133,245,.05);
}
[data-testid="stFileUploader"] label { color: var(--muted); font-weight: 500; }

/* ---------- Expanders ---------- */
[data-testid="stExpander"] details {
    background: var(--card); border: 1px solid var(--border); border-radius: 10px;
    transition: border-color .15s ease;
}
[data-testid="stExpander"] details:hover { border-color: #3a4f6e; }
[data-testid="stExpander"] summary { color: var(--text); font-weight: 600; font-size: .9rem; }

/* ---------- Progress / spinner / notifications ---------- */
[role="progressbar"] { background: #0e1726 !important; border-radius: 999px; }
[role="progressbar"] > div { background: linear-gradient(90deg, #3985F5, #63a3ff) !important; border-radius: 999px; }
[data-testid="stSpinner"] span { color: var(--muted); font-weight: 500; letter-spacing: .02em; }
[data-testid="stNotification"] {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 10px; color: var(--text);
}

/* ---------- Custom components ---------- */
.fq-banner {
    background: rgba(229,168,59,.10); border: 1px solid rgba(229,168,59,.45);
    color: var(--warn); padding: .5rem .9rem; border-radius: 10px;
    font-weight: 600; letter-spacing: .03em; font-size: .83rem;
    text-align: center; margin-bottom: .7rem;
}
.fq-chip {
    display: inline-block; background: rgba(57,133,245,.12); color: #8FB9FF;
    border: 1px solid rgba(57,133,245,.5); border-radius: 999px;
    padding: .12rem .7rem; font-size: .76rem; font-weight: 700;
    letter-spacing: .04em;
}
.fq-hero { display: flex; align-items: center; gap: .8rem; flex-wrap: wrap; margin-top: .1rem; }
.fq-hero h1 { margin: 0; font-size: 1.65rem !important; font-weight: 700; letter-spacing: -.02em; }
.fq-hero p { margin: .2rem 0 0; color: var(--muted); font-size: .92rem; }
.fq-section {
    font-size: .72rem; font-weight: 700; letter-spacing: .11em;
    text-transform: uppercase; color: var(--muted); margin: 1rem 0 .4rem;
}
.fq-strip {
    background: var(--card); border: 1px solid var(--border);
    border-left: 3px solid var(--accent); border-radius: 12px;
    padding: .6rem .95rem; font-size: .87rem; color: var(--muted);
    margin: .2rem 0 .9rem; line-height: 1.65;
}
.fq-strip b { color: var(--text); font-weight: 600; }

/* ---------- Documents overview ---------- */
.fq-docs {
    display: flex; flex-wrap: wrap; gap: .5rem; background: var(--card);
    border: 1px solid var(--border); border-radius: 12px; padding: .7rem .8rem;
    margin-bottom: .4rem;
}
.fq-doc {
    display: flex; align-items: center; gap: .55rem; background: var(--side);
    border: 1px solid var(--border); border-radius: 8px; padding: .4rem .65rem;
    transition: border-color .15s ease, background .15s ease;
}
.fq-doc:hover { border-color: var(--accent); background: rgba(57,133,245,.06); }
.fq-doc-ico { font-size: 1rem; line-height: 1; }
.fq-doc b { display: block; font-size: .79rem; color: var(--text); font-weight: 600; }
.fq-doc small { display: block; font-size: .69rem; color: var(--muted); }

/* ---------- Sidebar brand + navigation ---------- */
.fq-brand { display: flex; align-items: center; gap: .65rem; margin: .15rem 0 .55rem; }
.fq-brand-mark {
    width: 34px; height: 34px; border-radius: 9px; flex: none;
    background: linear-gradient(135deg, #3985F5, #1d4fd8);
    display: flex; align-items: center; justify-content: center; font-size: 1rem;
}
.fq-brand b { display: block; font-size: 1.02rem; color: var(--text); letter-spacing: -.01em; }
.fq-brand small {
    display: block; color: var(--muted); font-size: .66rem;
    letter-spacing: .09em; text-transform: uppercase; font-weight: 600;
}
.fq-nav-label, .fq-side-label {
    font-size: .67rem; font-weight: 700; letter-spacing: .12em;
    text-transform: uppercase; color: var(--muted); margin: .95rem 0 .35rem;
}
.fq-nav { display: flex; flex-direction: column; gap: 2px; }
.fq-nav-item {
    display: flex; align-items: center; gap: .6rem; padding: .52rem .7rem;
    border-radius: 8px; color: var(--muted); text-decoration: none;
    font-size: .9rem; font-weight: 500; border-left: 2px solid transparent;
    transition: background .15s ease, color .15s ease, border-color .15s ease;
}
.fq-nav-item:hover { background: rgba(255,255,255,.05); color: var(--text); }
.fq-nav-item:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.fq-nav-active {
    background: rgba(57,133,245,.14); color: var(--text);
    border-left-color: var(--accent); font-weight: 600;
}
.fq-nav-ico { width: 1.15rem; text-align: center; flex: none; }

/* ---------- Answer card ---------- */
.fq-card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 14px; padding: 1.1rem 1.25rem; margin: .4rem 0 1rem;
    transition: border-color .18s ease;
}
.fq-card:hover { border-color: #3a4f6e; }
.fq-card-ok   { border-left: 4px solid var(--ok); }
.fq-card-warn { border-left: 4px solid var(--warn); }
.fq-gates { display: flex; gap: .6rem; flex-wrap: wrap; margin-bottom: .7rem; }
.fq-gate {
    border-radius: 10px; padding: .42rem .78rem; font-size: .79rem;
    display: inline-flex; flex-direction: column; gap: .12rem; min-width: 14rem;
    transition: border-color .15s ease;
}
.fq-gate small { font-size: .73rem; opacity: .88; font-weight: 400; }
.fq-gate-pass { background: rgba(34,197,94,.10); border: 1px solid rgba(34,197,94,.45); color: #7BE8A6; }
.fq-gate-fail { background: rgba(229,168,59,.10); border: 1px solid rgba(229,168,59,.50); color: #F0CC85; }
.fq-gate-skip { background: var(--side); border: 1px solid var(--border); color: var(--muted); }
.fq-status { font-size: 1.02rem; font-weight: 700; letter-spacing: .03em; }
.fq-status-ok   { color: var(--ok); }
.fq-status-warn { color: var(--warn); }
.fq-answer { font-size: 1.04rem; line-height: 1.7; color: var(--text); margin-top: .6rem; }
.fq-reason { font-size: .94rem; line-height: 1.6; color: #F0CC85; margin-top: .55rem; }
.fq-meta { font-size: .78rem; color: var(--muted); margin-top: .75rem; }
.fq-chip-inline {
    display: inline-block; background: rgba(57,133,245,.12); color: #8FB9FF;
    border: 1px solid rgba(57,133,245,.45); border-radius: 999px;
    padding: .05rem .55rem; font-size: .77rem; font-family: ui-monospace, monospace;
    margin: 0 .15rem; transition: border-color .15s ease;
}
.fq-chip-inline:hover { border-color: var(--accent); }

/* ---------- Evidence excerpts ---------- */
.fq-excerpt {
    background: rgba(11,17,32,.65); border: 1px solid var(--border);
    border-left: 4px solid var(--accent); border-radius: 10px;
    padding: .8rem 1rem; margin: .5rem 0; line-height: 1.6; color: var(--text);
    transition: border-color .15s ease;
}
.fq-excerpt-cited { border-left-color: var(--ok); }
.fq-ex-line { margin: .32rem 0; }
.fq-ex-title { font-weight: 700; letter-spacing: .03em; margin: .15rem 0 .5rem; color: var(--text); }
.fq-ex-sec {
    font-weight: 700; font-size: .78rem; letter-spacing: .09em;
    text-transform: uppercase; color: #8FB9FF; margin: .75rem 0 .3rem;
}
.fq-tag {
    display: inline-block; font-size: .71rem; font-weight: 700;
    background: var(--side); color: var(--muted); border: 1px solid var(--border);
    border-radius: 6px; padding: .09rem .5rem; margin-right: .4rem;
    letter-spacing: .03em;
}
.fq-tag-type { background: rgba(57,133,245,.12); color: #8FB9FF; border-color: rgba(57,133,245,.4); }
.fq-tag-cited { background: rgba(34,197,94,.12); color: #7BE8A6; border-color: rgba(34,197,94,.45); }
.fq-score { font-family: ui-monospace, monospace; color: var(--warn); font-weight: 700; font-size: .8rem; }
mark {
    background: rgba(229,168,59,.30); color: var(--text); font-weight: 600;
    padding: 0 3px; border-radius: 3px;
}

/* ---------- Inventory rows / empty state ---------- */
.fq-inv-row { font-size: .84rem; margin: .35rem 0; color: var(--text); display: flex; align-items: center; gap: .35rem; flex-wrap: wrap; }
.fq-inv-empty { font-size: .84rem; color: var(--muted); }
.fq-empty {
    background: var(--card); border: 1px dashed var(--border); border-radius: 12px;
    padding: 1.15rem 1.3rem; color: var(--muted); font-size: .93rem;
    text-align: center; line-height: 1.65;
}
.fq-empty b { color: var(--text); }

/* ---------- Responsive + motion safety ---------- */
@media (max-width: 900px) {
    .main .block-container { padding-left: 1rem; padding-right: 1rem; }
    .fq-hero h1 { font-size: 1.35rem !important; }
    .fq-gate { min-width: 100%; }
}
@media (prefers-reduced-motion: reduce) {
    html { scroll-behavior: auto; }
    *, *::before, *::after { transition: none !important; animation: none !important; }
}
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


def _fmt_excerpt(text: str, query: str) -> str:
    """Presentation only: turn flattened evidence into scannable points.

    Splits on ' · ' (parenthesis-aware) so titles, numbered sections and
    `Label: value` rows render as clear lines instead of one run-on block.
    """

    def segments(line: str) -> list[str]:
        out: list[str] = []
        cur: list[str] = []
        depth = 0
        i = 0
        while i < len(line):
            c = line[i]
            if c == "(":
                depth += 1
            elif c == ")":
                depth = max(0, depth - 1)
            elif c == "·" and depth == 0 and i > 0 and i + 1 < len(line) \
                    and line[i - 1] == " " and line[i + 1] == " ":
                out.append("".join(cur))
                cur = []
                i += 2
                continue
            cur.append(c)
            i += 1
        out.append("".join(cur))
        return [s.strip() for s in out if s.strip()]

    def is_title(s: str) -> bool:
        letters = [ch for ch in s if ch.isalpha()]
        return (8 <= len(s) <= 120 and len(letters) >= 8
                and sum(ch.isupper() for ch in letters) / len(letters) >= 0.72)

    rows: list[str] = []

    def emit(seg: str, depth: int = 0) -> None:
        if not seg or depth > 3:
            return
        # Numbered section head glued to its body (flattened newlines).
        m = re.match(r"^(\d+\.\s+[A-Z][A-Z\s&/-]{2,})\s+([A-Za-z0-9].+)$", seg)
        if m:
            rows.append(f'<div class="fq-ex-sec">'
                        f'{_highlight(m.group(1).strip(), query)}</div>')
            emit(m.group(2).strip(), depth + 1)
            return
        # All-caps title glued to the first `Label: value` row.
        m = re.match(r"^(.{8,120}?)\s+([A-Za-z][A-Za-z0-9 /&'(-]{0,42}:\s+.+)$",
                     seg)
        if m and is_title(m.group(1)):
            rows.append(f'<div class="fq-ex-title">'
                        f'{_highlight(m.group(1), query)}</div>')
            emit(m.group(2).strip(), depth + 1)
            return
        if re.fullmatch(r"\d+\.\s+[A-Z][A-Z\s&/-]{2,}", seg):
            rows.append(f'<div class="fq-ex-sec">{_highlight(seg, query)}</div>')
            return
        if is_title(seg):
            rows.append(f'<div class="fq-ex-title">{_highlight(seg, query)}</div>')
            return
        m = re.fullmatch(r"([A-Za-z][A-Za-z0-9 /&'(-]{0,42}):\s+(.+)", seg)
        if m:
            rows.append('<div class="fq-ex-line"><b>'
                        + _highlight(m.group(1), query) + ":</b> "
                        + _highlight(m.group(2), query) + "</div>")
            return
        rows.append(f'<div class="fq-ex-line">• {_highlight(seg, query)}</div>')

    for raw in (text.splitlines() or [text]):
        for seg in segments(raw):
            emit(seg)
    return "".join(rows) or f'<div class="fq-ex-line">• {_highlight(text, query)}</div>'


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
            f'<div class="fq-inv-row">'
            f'<span class="fq-tag fq-tag-type">{html.escape(cs[0].doc_type)}</span>'
            f'<b>{html.escape(name)}</b> · {len(cs)}</div>'
        )
    return "".join(rows) or '<div class="fq-inv-empty">No files loaded.</div>'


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
# SIDEBAR — brand, navigation, case, evidence, settings
# ---------------------------------------------------------------------------
with st.sidebar:
    # --- Branding ----------------------------------------------------------
    st.markdown(
        '<div class="fq-brand"><span class="fq-brand-mark">🔍</span>'
        '<div><b>ForensicQuery</b><small>Forensic Intelligence</small></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<span class="fq-chip">CHALLENGE FOR06</span>',
                unsafe_allow_html=True)

    # --- Navigation (smooth-scroll anchors to real page sections) ----------
    st.markdown(
        '<div class="fq-nav-label">Navigation</div>'
        '<nav class="fq-nav" aria-label="Main sections">'
        '<a class="fq-nav-item" href="#overview"><span class="fq-nav-ico">🏠</span>Overview</a>'
        '<a class="fq-nav-item" href="#investigations"><span class="fq-nav-ico">🔎</span>Investigations</a>'
        '<a class="fq-nav-item" href="#documents"><span class="fq-nav-ico">📄</span>Documents</a>'
        '<a class="fq-nav-item fq-nav-active" href="#ask" aria-current="page">'
        '<span class="fq-nav-ico">💬</span>Ask Evidence</a>'
        '<a class="fq-nav-item" href="#explorer"><span class="fq-nav-ico">🧭</span>Evidence Explorer</a>'
        '<a class="fq-nav-item" href="#settings"><span class="fq-nav-ico">⚙️</span>Settings</a>'
        '</nav>',
        unsafe_allow_html=True,
    )

    st.divider()
    st.markdown('<div class="fq-side-label">Active case</div>',
                unsafe_allow_html=True)
    cases = engine.list_cases()
    st.selectbox(
        "Case", cases, key="case", label_visibility="collapsed",
        format_func=lambda c: CASE_META.get(c, {}).get("title", c),
        on_change=_on_case_change,
        help="New folders dropped into data/ appear here automatically.",
    )

    st.caption("Demo tests live on the main screen under the search bar.")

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
        st.caption("Supported formats: **TXT · JSON · CSV · PDF** — "
                   "indexed instantly, no restart needed.")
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

    # --- Collapsible: strictness setting (target of the Settings nav link) -
    st.markdown('<div id="settings"></div>', unsafe_allow_html=True)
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

# --- Hero (Overview) --------------------------------------------------------
result = st.session_state.result
st.markdown(
    '<div class="fq-hero" id="overview"><div>'
    '<h1>ForensicQuery</h1>'
    '<p>Ask questions across evidence — every claim cited, '
    'clean ABSTAIN when evidence is missing.</p>'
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

# --- Case documents overview ------------------------------------------------
def _file_icon(name: str, doc_type: str) -> str:
    if Path(name).suffix.lower() == ".pdf":
        return "📕"
    return {"report": "📝", "message": "💬", "log": "🧾", "statement": "📄",
            "email": "✉️", "document": "📄"}.get(doc_type, "📄")


def _docs_overview_html(chunks: list[engine.Chunk]) -> str:
    per_file: dict[str, list[engine.Chunk]] = {}
    for c in chunks:
        per_file.setdefault(c.source_file, []).append(c)
    cards = []
    for name, cs in sorted(per_file.items()):
        cards.append(
            f'<div class="fq-doc"><span class="fq-doc-ico">'
            f'{_file_icon(name, cs[0].doc_type)}</span>'
            f'<span><b>{html.escape(name)}</b>'
            f'<small>{html.escape(cs[0].doc_type)} · {len(cs)} records</small></span></div>'
        )
    return f'<div class="fq-docs">{"".join(cards)}</div>'


st.markdown('<div class="fq-section" id="documents">📁 Case documents</div>',
            unsafe_allow_html=True)
st.markdown(_docs_overview_html(all_chunks), unsafe_allow_html=True)

# --- 1. MAIN FEATURE: Ask (front and center) --------------------------------
st.markdown('<div id="ask"></div>', unsafe_allow_html=True)
with st.form("ask_form"):
    st.text_input(
        "Ask a question about the case evidence",
        key="query_box",
        placeholder="e.g. Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07?",
    )
    submitted = st.form_submit_button("Ask ⏎", type="primary")

if submitted and st.session_state.query_box.strip():
    with st.spinner("🔎 Searching evidence…"):
        _run_query(st.session_state.query_box.strip())

# --- 2. MAIN FEATURE: one-click demo tests, right under the search bar ------
st.markdown('<div class="fq-section" id="investigations">⚡ One-click demo tests</div>',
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
    st.markdown(
        '<div class="fq-empty"><b>👋 Ready when you are.</b><br>'
        'Run a one-click demo test above, or ask your own question — answers '
        'arrive with inline citations, source excerpts, and an honest ABSTAIN '
        'when the evidence does not exist.</div>',
        unsafe_allow_html=True,
    )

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
        st.markdown(f'<div class="fq-section" id="explorer">{header}</div>',
                    unsafe_allow_html=True)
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
                    f'{_fmt_excerpt(ex["text"], query)}</div>',
                    unsafe_allow_html=True,
                )
    else:
        st.caption("No excerpt matched the query — which is exactly why "
                   "the engine abstained.")

# --- Footer -----------------------------------------------------------------
st.divider()
st.caption("ForensicQuery · Challenge FOR06 · HackDay 2.0 · synthetic case data "
           "only · dual-gate zero-hallucination engine (threshold + grounding).")
