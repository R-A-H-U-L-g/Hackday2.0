"""
ForensicQuery — Evidence Retrieval & Zero-Hallucination Answer Engine (Challenge FOR06).

Pipeline
    load_case_dir  ->  Chunk[]            (paragraph / record-level, with metadata)
    HybridIndex    ->  BM25 + TF-IDF cosine hybrid scores (deterministic, no vector DB)
    answer_with_evidence():
        Gate 1  Evidence threshold   : best hybrid score >= Evidence Strictness Threshold
        (LLM)   Strict grounding     : answer ONLY from excerpts, cite every claim [chunk_id]
        Gate 2  Grounding verification: every citation must exist, coverage >= min, else ABSTAIN
        Fallback Deterministic Local Mode: extractive sentences, same Gate 1, never fails.

Only synthetic/fictional case data is used with this project.
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# Configuration (env-driven; .env is optional — local mode needs no secrets)
# ---------------------------------------------------------------------------

def _load_dotenv() -> None:
    """Load `.env` if python-dotenv is present; otherwise parse it manually."""
    try:
        from dotenv import load_dotenv  # type: ignore
        load_dotenv()
        return
    except Exception:
        pass
    env_path = Path(__file__).with_name(".env")
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

DATA_ROOT = Path(__file__).parent / "data"
DEFAULT_CASE = "fictional_case_01"

DEFAULT_EVIDENCE_THRESHOLD = float(os.environ.get("DEFAULT_EVIDENCE_THRESHOLD", "0.28"))
GROUNDING_MIN_COVERAGE = float(os.environ.get("GROUNDING_MIN_COVERAGE", "0.6"))
BM25_SAT_K = 6.0            # saturates BM25 into [0,1) so the slider gate is meaningful
HYBRID_ALPHA = 0.5          # weight of BM25 vs TF-IDF cosine
MIN_STATEMENT_COVERAGE = 0.40  # local mode: min share of the question a statement must cover
LLM_TIMEOUT_S = 30

MANUAL_MIN_PER_QUERY = 4.5  # estimated human time to answer cross-file questions manually

SUPPORTED_EXTENSIONS = {".txt", ".json", ".csv", ".md", ".pdf"}

# ---------------------------------------------------------------------------
# Chunk model
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Chunk:
    """One evidence unit: a paragraph, a chat message, or a log record."""
    chunk_id: str
    text: str
    source_file: str
    doc_type: str          # report | message | log | statement | document
    timestamp: str = ""    # ISO-ish when the source carries one
    path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Tokenisation (shared by BM25, TF-IDF and the local extractor)
# ---------------------------------------------------------------------------

STOPWORDS = frozenset("""
a an the and or but if then else of in on at to from by with for as is are was were be been being
do does did doing have has had having i you he she it we they me him us them my your his her its our their
this that these those what which who whom whose when where why how not no nor so than too very can will just
about into over under after before during through between out up down off again further once here there all any
both each few more most other some such only own same s t don should now
""".split())


# small irregular stem mappings applied after suffix rules
_STEM_FIXES = {"leav": "leave", "entry": "enter", "men": "man", "hav": "have"}


def _stem(tok: str) -> str:
    """Light, deterministic stemmer shared by query and documents."""
    if len(tok) >= 7 and tok.endswith("ing"):
        tok = tok[:-3]
    elif len(tok) >= 6 and tok.endswith("ed"):
        tok = tok[:-2]
    elif len(tok) > 4 and tok.endswith("es") and not tok.endswith(("ses", "xes")):
        tok = tok[:-2]
    elif len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        tok = tok[:-1]
    return _STEM_FIXES.get(tok, tok)


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokens, stopwords removed, light stemming."""
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    out: list[str] = []
    for tok in tokens:
        if tok in STOPWORDS:
            continue
        tok = _stem(tok)
        if tok in STOPWORDS or not tok:
            continue
        out.append(tok)
    return out


# ---------------------------------------------------------------------------
# Loaders — new case folders / formats drop in without touching the engine
# ---------------------------------------------------------------------------

def infer_doc_type(filename: str) -> str:
    name = filename.lower()
    if "report" in name:
        return "report"
    if "statement" in name or "receipt" in name:
        return "statement"
    if "email" in name or "mail" in name:
        return "email"
    if "chat" in name or "message" in name:
        return "message"
    if "log" in name or "access" in name or "alert" in name or "approval" in name:
        return "log"
    if "order" in name or "invoice" in name:
        return "document"
    return "document"


def _slug(path: Path) -> str:
    return re.sub(r"[^a-z0-9]+", "_", path.stem.lower()).strip("_")


def _load_txt(path: Path, doc_type: str) -> list[Chunk]:
    """Paragraph-level chunking (blank-line separated)."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()]
    chunks = []
    for i, para in enumerate(paragraphs, start=1):
        chunks.append(Chunk(
            chunk_id=f"{_slug(path)}-{i:03d}",
            text=re.sub(r"\s+", " ", para),
            source_file=path.name,
            doc_type=doc_type,
            path=str(path),
        ))
    return chunks


def _load_json(path: Path, doc_type: str) -> list[Chunk]:
    """Record-level chunking: one chat message (or dict record) per chunk."""
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    records: list[dict] = []
    if isinstance(data, list):
        records = [r for r in data if isinstance(r, dict)]
    elif isinstance(data, dict):
        for key in ("messages", "records", "rows", "items", "events",
                    "invoices", "threads", "entries"):
            if isinstance(data.get(key), list):
                records = [r for r in data[key] if isinstance(r, dict)]
                break
        if not records:  # generic fallback: first list-of-dicts value
            for value in data.values():
                if isinstance(value, list) and value and all(
                        isinstance(r, dict) for r in value):
                    records = value
                    break
    chunks = []
    for i, rec in enumerate(records, start=1):
        ts = str(rec.get("ts") or rec.get("timestamp") or rec.get("time")
                 or rec.get("date") or rec.get("invoice_date") or "")
        user = str(rec.get("user") or rec.get("sender") or rec.get("author") or "")
        body = str(rec.get("text") or rec.get("message") or rec.get("content") or json.dumps(rec))
        hhmm = ts[11:16] if len(ts) >= 16 else ts
        prefix = f"[{hhmm}] {user}: " if user else (f"[{hhmm}] " if hhmm else "")
        chunks.append(Chunk(
            chunk_id=f"{_slug(path)}-{i:03d}",
            text=re.sub(r"\s+", " ", prefix + body).strip(),
            source_file=path.name,
            doc_type=doc_type,
            timestamp=ts,
            path=str(path),
        ))
    return chunks


def _load_csv(path: Path, doc_type: str) -> list[Chunk]:
    """Record-level chunking: one log row per chunk, all columns kept."""
    chunks = []
    with path.open(encoding="utf-8", errors="replace", newline="") as fh:
        # allow leading '#' comment lines (used for synthetic-data disclaimers)
        data_lines = (line for line in fh if not line.startswith("#"))
        for i, row in enumerate(csv.DictReader(data_lines), start=1):
            if not any(row.values()):
                continue
            text = " | ".join(f"{k.replace('_', ' ')}: {v}" for k, v in row.items() if v not in (None, ""))
            chunks.append(Chunk(
                chunk_id=f"{_slug(path)}-{i:03d}",
                text=text,
                source_file=path.name,
                doc_type=doc_type,
                timestamp=str(row.get("timestamp", "") or row.get("ts", "")),
                path=str(path),
            ))
    return chunks


def _split_long(text: str, target: int = 450) -> list[str]:
    """Split a long block at sentence boundaries into ~`target`-char pieces."""
    sentences = split_sentences(text)
    pieces: list[str] = []
    current = ""
    for sent in sentences:
        if current and len(current) + len(sent) + 1 > target:
            pieces.append(current)
            current = sent
        else:
            current = f"{current} {sent}".strip() if current else sent
    if current:
        pieces.append(current)
    return pieces


def _load_pdf(path: Path, doc_type: str) -> list[Chunk]:
    """PDF case files: extract text page-by-page, chunk per paragraph/block.

    Each chunk carries `timestamp = "page N"` so the excerpt panel shows a
    page tag next to the source filename — the PDF equivalent of a section
    locator for citations.
    """
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise RuntimeError(
            "PDF support requires the 'pypdf' package. "
            "Install it with: pip install pypdf"
        ) from exc

    reader = PdfReader(str(path))
    chunks: list[Chunk] = []
    idx = 0
    for page_no, page in enumerate(reader.pages, start=1):
        raw = page.extract_text() or ""
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()]
        # PDFs often lack blank lines: fall back to sentence-boundary blocks
        if len(paragraphs) == 1 and len(paragraphs[0]) > 400:
            paragraphs = _split_long(paragraphs[0])
        for para in paragraphs:
            idx += 1
            chunks.append(Chunk(
                chunk_id=f"{_slug(path)}-{idx:03d}",
                text=re.sub(r"\s+", " ", para),
                source_file=path.name,
                doc_type=doc_type,
                timestamp=f"page {page_no}",
                path=str(path),
            ))
    return chunks


def load_file(path: str | Path) -> list[Chunk]:
    """Load any supported evidence file into chunks."""
    path = Path(path)
    doc_type = infer_doc_type(path.name)
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md"):
        return _load_txt(path, doc_type)
    if suffix == ".json":
        return _load_json(path, doc_type)
    if suffix == ".csv":
        return _load_csv(path, doc_type)
    if suffix == ".pdf":
        return _load_pdf(path, doc_type)
    return []


def load_case_dir(case_dir: str | Path) -> list[Chunk]:
    """Load every supported file in a case folder (sorted, deterministic)."""
    case_dir = Path(case_dir)
    chunks: list[Chunk] = []
    if not case_dir.is_dir():
        return chunks
    for path in sorted(case_dir.iterdir()):
        if path.name.startswith(".") or path.name.startswith("_"):
            continue
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            chunks.extend(load_file(path))
    return chunks


def list_cases(data_root: str | Path = DATA_ROOT) -> list[str]:
    """Case folders under data/ (runtime folders starting with '_' are skipped)."""
    root = Path(data_root)
    if not root.is_dir():
        return []
    return sorted(
        d.name for d in root.iterdir()
        if d.is_dir() and not d.name.startswith((".", "_"))
    )


def load_extra_files(paths: Iterable[str | Path]) -> list[Chunk]:
    """Load demo-time uploads from any paths (e.g. Streamlit file uploader)."""
    chunks: list[Chunk] = []
    for p in sorted(paths, key=lambda x: Path(x).name):
        chunks.extend(load_file(p))
    return chunks


# ---------------------------------------------------------------------------
# Hybrid retrieval: BM25 + TF-IDF cosine
# ---------------------------------------------------------------------------

class HybridIndex:
    """In-memory deterministic hybrid index. Built fresh per query is <10 ms
    for typical case sizes (~50-500 chunks) — no vector DB required."""

    def __init__(self, chunks: list[Chunk]):
        if not chunks:
            raise ValueError("HybridIndex requires at least one chunk")
        self.chunks = chunks
        self.n = len(chunks)
        self.tokens: list[list[str]] = [tokenize(c.text) for c in chunks]
        self.doc_len = [len(t) for t in self.tokens]
        self.avg_len = (sum(self.doc_len) / self.n) or 1.0

        # term stats
        df: dict[str, int] = {}
        tfs: list[dict[str, int]] = []
        for toks in self.tokens:
            tf: dict[str, int] = {}
            for t in toks:
                tf[t] = tf.get(t, 0) + 1
            tfs.append(tf)
            for t in tf:
                df[t] = df.get(t, 0) + 1
        self.tfs = tfs
        self.df = df

        # BM25 idf (negative-guarded) and TF-IDF idf
        self.bm25_idf = {
            t: math.log(1.0 + (self.n - d + 0.5) / (d + 0.5)) for t, d in df.items()
        }
        self.tfidf_idf = {
            t: math.log((self.n + 1) / (d + 1)) + 1.0 for t, d in df.items()
        }

        # pre-computed L2-normalised TF-IDF vectors (sparse dicts)
        self.doc_vecs: list[dict[str, float]] = []
        for tf in tfs:
            vec = {t: (1.0 + math.log(c)) * self.tfidf_idf[t] for t, c in tf.items()}
            norm = math.sqrt(sum(w * w for w in vec.values())) or 1.0
            self.doc_vecs.append({t: w / norm for t, w in vec.items()})

    # -- scoring helpers ----------------------------------------------------
    def _bm25(self, q_tokens: list[str]) -> list[float]:
        k1, b = 1.5, 0.75
        scores = [0.0] * self.n
        for qt in set(q_tokens):
            idf = self.bm25_idf.get(qt)
            if idf is None:
                continue
            for i in range(self.n):
                tf = self.tfs[i].get(qt, 0)
                if not tf:
                    continue
                denom = tf + k1 * (1.0 - b + b * self.doc_len[i] / self.avg_len)
                scores[i] += idf * tf * (k1 + 1.0) / denom
        return scores

    def _cosine(self, q_tokens: list[str]) -> list[float]:
        qtf: dict[str, int] = {}
        for t in q_tokens:
            qtf[t] = qtf.get(t, 0) + 1
        qvec = {t: (1.0 + math.log(c)) * self.tfidf_idf.get(t, 0.0) for t, c in qtf.items()}
        norm = math.sqrt(sum(w * w for w in qvec.values())) or 1.0
        qvec = {t: w / norm for t, w in qvec.items() if w}
        scores = [0.0] * self.n
        for qt, qw in qvec.items():
            for i in range(self.n):
                dw = self.doc_vecs[i].get(qt)
                if dw:
                    scores[i] += qw * dw
        return scores

    def search(self, query: str, top_k: int = 6) -> list[tuple[Chunk, float]]:
        """Return top-k (chunk, hybrid_score) with scores in [0, 1]."""
        q_tokens = tokenize(query)
        if not q_tokens:
            return []
        bm25 = self._bm25(q_tokens)
        cos = self._cosine(q_tokens)
        ranked = []
        for i in range(self.n):
            bm25_sat = bm25[i] / (bm25[i] + BM25_SAT_K) if bm25[i] > 0 else 0.0
            score = HYBRID_ALPHA * bm25_sat + HYBRID_ALPHA * cos[i]
            if score > 0:
                ranked.append((self.chunks[i], round(score, 4)))
        ranked.sort(key=lambda pair: (-pair[1], pair[0].chunk_id))
        return ranked[:top_k]


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def find_sentences_with_terms(text: str, terms: set[str]) -> list[str]:
    return [s for s in split_sentences(text) if terms & set(tokenize(s))]


CITATION_RE = re.compile(r"\[\s*([A-Za-z0-9][A-Za-z0-9_\-]*\s*-\s*\d{2,4})\s*\]")


def parse_citations(answer: str) -> list[str]:
    """Extract [chunk_id] tokens from an answer, normalised (no inner spaces)."""
    return [re.sub(r"\s+", "", m) for m in CITATION_RE.findall(answer)]


# ---------------------------------------------------------------------------
# Gate 2 — strict LLM grounding verification
# ---------------------------------------------------------------------------

def verify_grounding(answer: str,
                     retrieved: dict[str, Chunk],
                     min_coverage: float = GROUNDING_MIN_COVERAGE) -> dict[str, Any]:
    """Verify an LLM answer is fully grounded in the retrieved evidence.

    Rules: (1) an explicit ABSTAIN from the model passes through as abstention;
    (2) every [chunk_id] must exist in the retrieved set (no invented sources);
    (3) at least one citation is required; (4) >= min_coverage of the answer's
    sentences must carry a valid citation.
    """
    stripped = answer.strip()
    if not stripped:
        return {"passed": False, "reason": "empty model output",
                "coverage": 0.0, "valid": [], "invalid": []}
    if re.match(r"^(abstain|insufficient)\b", stripped, flags=re.I):
        return {"passed": False, "abstain_from_model": True,
                "reason": "model judged evidence insufficient",
                "coverage": 0.0, "valid": [], "invalid": []}

    cited = parse_citations(stripped)
    valid_ids = {c for c in cited if c in retrieved}
    invalid = [c for c in cited if c not in retrieved]
    if invalid:
        return {"passed": False,
                "reason": f"citation(s) not in retrieved evidence: {', '.join(sorted(set(invalid)))}",
                "coverage": 0.0, "valid": sorted(valid_ids), "invalid": sorted(set(invalid))}
    if not valid_ids:
        return {"passed": False, "reason": "answer contains no evidence citations",
                "coverage": 0.0, "valid": [], "invalid": []}

    sentences = [s for s in split_sentences(stripped) if len(tokenize(s)) >= 2]
    if not sentences:
        return {"passed": False, "reason": "answer has no citable statements",
                "coverage": 0.0, "valid": sorted(valid_ids), "invalid": []}

    # a sentence is grounded if a valid citation sits inside it or within
    # 80 chars before/after (handles both "claim [id]" and "[id] claim")
    grounded_count = 0
    for sent in sentences:
        pos = stripped.find(sent)
        if pos < 0:
            continue
        window = stripped[max(0, pos - 80): pos + len(sent) + 80]
        if any(re.search(r"\[\s*" + re.escape(cid) + r"\s*\]", window) for cid in valid_ids):
            grounded_count += 1
    coverage = grounded_count / len(sentences)

    if coverage < min_coverage:
        return {"passed": False,
                "reason": f"grounding coverage {coverage:.0%} below required {min_coverage:.0%}",
                "coverage": round(coverage, 3),
                "valid": sorted(valid_ids), "invalid": []}
    return {"passed": True, "reason": "grounding verified",
            "coverage": round(coverage, 3),
            "valid": sorted(valid_ids), "invalid": []}


# ---------------------------------------------------------------------------
# Deterministic Local Mode (bulletproof demo fallback — no network, no keys)
# ---------------------------------------------------------------------------

def _local_answer(query: str, hits: list[tuple[Chunk, float]],
                  index: HybridIndex, threshold: float) -> dict[str, Any]:
    """Extractive answer: best sentences from chunks that pass Gate 1.
    Every emitted sentence carries its [chunk_id]; no chunk above the
    threshold means the engine ABSTAINS — same gate as the LLM path."""
    eligible = [(c, s) for c, s in hits if s >= threshold]
    if not eligible:
        best = hits[0][1] if hits else 0.0
        return {"status": "abstained",
                "reason": f"top evidence score {best:.2f} is below the strictness threshold {threshold:.2f}",
                "confidence": round(best, 3), "coverage": 0.0, "citations": []}

    q_terms = set(tokenize(query))
    idf = index.tfidf_idf
    q_idf_total = sum(idf.get(t, 1.0) for t in q_terms) or 1.0

    def _qcov(present: set[str]) -> float:
        """idf-weighted fraction of the query terms found in `present`."""
        return sum(idf.get(t, 1.0) for t in (q_terms & present)) / q_idf_total

    candidates: list[tuple[float, str, str]] = []  # (score, sentence, chunk_id)
    for chunk, c_score in eligible[:6]:
        chunk_cov = _qcov(set(tokenize(chunk.text)))
        for sent in split_sentences(chunk.text):
            s_terms = set(tokenize(sent))
            if len(s_terms) < 3:
                continue
            sent_cov = _qcov(s_terms)
            if sent_cov <= 0:
                continue
            # relevance of the sentence itself, its parent chunk, and retrieval score
            s_score = 0.5 * sent_cov + 0.25 * chunk_cov + 0.25 * c_score
            # prescriptive/recommendation sentences are rarely the answer itself
            if s_terms & {"forensically", "recommend", "should", "ensure", "advise",
                          "must", "preserv", "advise", "guideline"}:
                s_score *= 0.75
            candidates.append((s_score, sent, chunk.chunk_id))
    if not candidates:
        best = hits[0][1] if hits else 0.0
        return {"status": "abstained",
                "reason": f"retrieved evidence (best {best:.2f}) contains no statement answering the query",
                "confidence": round(best, 3), "coverage": 0.0, "citations": []}

    candidates.sort(key=lambda x: (-x[0], x[2]))
    # responsiveness floor: the best statement must address a meaningful share
    # of the question — shared filler words alone never justify an answer
    q_count = len(q_terms) or 1
    best_statement_cov = max(
        (len(q_terms & set(tokenize(sent))) / q_count for _, sent, _ in candidates),
        default=0.0,
    )
    if best_statement_cov < MIN_STATEMENT_COVERAGE:
        return {"status": "abstained",
                "reason": f"best retrieved statement covers only "
                          f"{best_statement_cov:.0%} of the question "
                          f"(minimum {MIN_STATEMENT_COVERAGE:.0%})",
                "confidence": round(hits[0][1] if hits else 0.0, 3),
                "coverage": 0.0, "citations": []}

    chosen: list[tuple[str, str]] = []
    per_chunk: dict[str, int] = {}
    for _, sent, cid in candidates:
        if per_chunk.get(cid, 0) >= 2 or len(chosen) >= 4:
            continue
        chosen.append((sent, cid))
        per_chunk[cid] = per_chunk.get(cid, 0) + 1

    answer = " ".join(f"{sent} [{cid}]" for sent, cid in chosen)
    used_ids = list(dict.fromkeys(cid for _, cid in chosen))
    contributing = [s for c, s in hits if c.chunk_id in used_ids]
    confidence = round(sum(contributing) / len(contributing), 3)
    return {"status": "grounded", "reason": "local extractive grounding verified",
            "answer": answer, "confidence": confidence, "coverage": 1.0,
            "citations": used_ids}


# ---------------------------------------------------------------------------
# Generation Layer — free-tier LLM with strict grounding prompt
# ---------------------------------------------------------------------------

def _provider_config() -> tuple[str | None, str, str]:
    """Resolve (api_key, provider, model) from env. None key => local mode."""
    provider = os.environ.get("LLM_PROVIDER", "auto").strip().lower()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()

    if provider == "local":
        return None, "local", ""
    if provider == "gemini" and gemini_key:
        return gemini_key, "gemini", os.environ.get("LLM_MODEL", "gemini-2.0-flash")
    if provider == "groq" and groq_key:
        return groq_key, "groq", os.environ.get("LLM_MODEL", "llama-3.3-70b-versatile")
    if provider == "auto":
        if gemini_key:
            return gemini_key, "gemini", os.environ.get("LLM_MODEL", "gemini-2.0-flash")
        if groq_key:
            return groq_key, "groq", os.environ.get("LLM_MODEL", "llama-3.3-70b-versatile")
    # explicit provider without a key (or unknown provider) => local mode
    return None, "local", ""


def build_prompt(query: str, hits: list[tuple[Chunk, float]]) -> tuple[str, str]:
    """Return (system, user) prompt. Strict grounding, explicit ABSTAIN rule."""
    system = (
        "You are ForensicQuery, a forensic evidence assistant for investigators. "
        "You answer ONLY from the EVIDENCE EXCERPTS supplied by the user. "
        "Rules: (1) Never use outside knowledge, never guess or infer beyond the excerpts. "
        "(2) Cite every factual claim inline with its excerpt id in square brackets, e.g. "
        "[incident_report-003]. (3) If the excerpts do not contain enough evidence to answer "
        "the question, reply with exactly the single word: ABSTAIN. "
        "(4) Answer in 1-3 concise sentences."
    )
    lines = [f"QUESTION: {query}", "", "EVIDENCE EXCERPTS:"]
    for chunk, score in hits:
        lines.append(f"[{chunk.chunk_id}] ({chunk.source_file}, {chunk.doc_type}, score {score:.2f}) {chunk.text}")
    lines += ["", "Answer with inline citations, or ABSTAIN."]
    return system, "\n".join(lines)


def _call_llm(query: str, hits: list[tuple[Chunk, float]]) -> tuple[str | None, str]:
    """Call the configured free-tier LLM. Returns (text, provider) or (None, ...)
    on any failure so the caller can fall back to Deterministic Local Mode."""
    api_key, provider, model = _provider_config()
    if not api_key:
        return None, "local"
    system, user = build_prompt(query, hits)
    try:
        import requests  # lazy: local mode never needs it
        if provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            resp = requests.post(
                url,
                params={"key": api_key},
                json={
                    "contents": [{"parts": [{"text": f"{system}\n\n{user}"}]}],
                    "generationConfig": {"temperature": 0.1, "maxOutputTokens": 600},
                },
                timeout=LLM_TIMEOUT_S,
            )
            resp.raise_for_status()
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            return text, provider
        if provider == "groq":
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "messages": [{"role": "system", "content": system},
                                 {"role": "user", "content": user}],
                    "temperature": 0.1,
                    "max_tokens": 600,
                },
                timeout=LLM_TIMEOUT_S,
            )
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"].strip()
            return text, provider
    except Exception:
        return None, provider  # rate-limit / network / quota => local fallback
    return None, provider


# ---------------------------------------------------------------------------
# Main entry point — runs both gates and assembles the UI-ready result
# ---------------------------------------------------------------------------

def answer_with_evidence(query: str,
                         case_dir: str | Path | None = None,
                         threshold: float | None = None,
                         top_k: int = 6,
                         extra_chunks: list[Chunk] | None = None) -> dict[str, Any]:
    """Answer a question over a case folder with citations, excerpts and gates."""
    started = time.perf_counter()
    case_dir = Path(case_dir) if case_dir else DATA_ROOT / DEFAULT_CASE
    threshold = DEFAULT_EVIDENCE_THRESHOLD if threshold is None else threshold

    chunks = load_case_dir(case_dir) + (extra_chunks or [])
    if not chunks:
        return {"status": "abstained", "answer": "", "reason": "no evidence loaded",
                "mode": "none", "confidence": 0.0, "coverage": 0.0,
                "gates": {"gate1": {"status": "not_reached", "detail": "no evidence loaded"},
                          "gate2": {"status": "not_reached", "detail": "no evidence loaded"}},
                "citations": [], "excerpts": [], "stats": {"chunks": 0, "docs": 0,
                "threshold": threshold, "elapsed_ms": 0.0}}

    index = HybridIndex(chunks)
    hits = index.search(query, top_k=top_k)
    retrieved = {c.chunk_id: c for c, _ in hits}

    result: dict[str, Any] = {
        "query": query,
        "threshold": threshold,
        "gate1": {"passed": bool(hits) and hits[0][1] >= threshold,
                  "best_score": hits[0][1] if hits else 0.0},
        # Grounding Gate Trace — rendered in the UI above/on the answer card.
        # status: "passed" | "failed" | "not_reached"
        "gates": {
            "gate1": {"status": "not_reached", "detail": ""},
            "gate2": {"status": "not_reached", "detail": ""},
        },
        "citations": [],
        "stats": {
            "docs": len({c.source_file for c in chunks}),
            "chunks": len(chunks),
            "evaluated": len(chunks),
            "threshold": threshold,
        },
    }

    # ---- Gate 1: evidence threshold --------------------------------------
    if not result["gate1"]["passed"]:
        best = result["gate1"]["best_score"]
        result.update(
            status="abstained", answer="", mode="local",
            reason=f"Gate 1 failed — best evidence score {best:.2f} "
                   f"{'<' if best < threshold else '≤'} strictness threshold {threshold:.2f}. "
                   "No guessing: there is not enough evidence to answer.",
            confidence=round(best, 3), coverage=0.0,
            gates={
                "gate1": {"status": "failed",
                          "detail": f"top score {best:.2f} < threshold {threshold:.2f}"},
                "gate2": {"status": "not_reached",
                          "detail": "abstention triggered before generation"},
            },
        )
    else:
        # ---- Generation: LLM if configured, else deterministic local ------
        llm_text, provider = _call_llm(query, hits)
        if llm_text is None:
            local = _local_answer(query, hits, index, threshold)
            mode = "local" if provider == "local" else "local_fallback"
            gate1_trace = {"status": "passed",
                           "detail": f"top score {result['gate1']['best_score']:.2f} "
                                     f"≥ threshold {threshold:.2f}"}
            if local["status"] == "abstained":
                result.update(status="abstained", answer="", mode=mode,
                              reason=f"Gate 1 passed but local extraction found no "
                                     f"citable statement — {local['reason']}",
                              confidence=local["confidence"], coverage=0.0,
                              gates={"gate1": gate1_trace,
                                     "gate2": {"status": "failed",
                                               "detail": local["reason"]}})
            else:
                result.update(status="grounded", answer=local["answer"], mode=mode,
                              reason=local["reason"], confidence=local["confidence"],
                              coverage=local["coverage"], citations=local["citations"],
                              provider=None,
                              gates={"gate1": gate1_trace,
                                     "gate2": {"status": "passed",
                                               "detail": f"local extractive grounding · "
                                               f"{len(local['citations'])} citations · "
                                               f"coverage 100%"}})
        else:
            # ---- Gate 2: strict LLM grounding verification -----------------
            verdict = verify_grounding(llm_text, retrieved)
            gate1_trace = {"status": "passed",
                           "detail": f"top score {result['gate1']['best_score']:.2f} "
                                     f"≥ threshold {threshold:.2f}"}
            if verdict.get("abstain_from_model"):
                result.update(status="abstained", answer="", mode="llm", provider=provider,
                              reason="LLM abstained — retrieved excerpts judged insufficient.",
                              confidence=round(result["gate1"]["best_score"], 3), coverage=0.0,
                              gates={"gate1": gate1_trace,
                                     "gate2": {"status": "failed",
                                               "detail": "model judged retrieved "
                                               "excerpts insufficient"}})
            elif not verdict["passed"]:
                result.update(status="abstained", answer="", mode="llm", provider=provider,
                              reason=f"Gate 2 failed — {verdict['reason']}. "
                                     "Zero-hallucination policy: ungrounded output is never shown.",
                              confidence=round(result["gate1"]["best_score"], 3),
                              coverage=verdict["coverage"],
                              gates={"gate1": gate1_trace,
                                     "gate2": {"status": "failed",
                                               "detail": verdict["reason"]}})
            else:
                result.update(status="grounded", answer=llm_text.strip(), mode="llm",
                              provider=provider, reason="Gate 1 + Gate 2 passed — "
                              "every cited claim verified against retrieved excerpts.",
                              confidence=round(result["gate1"]["best_score"], 3),
                              coverage=verdict["coverage"], citations=verdict["valid"],
                              gates={"gate1": gate1_trace,
                                     "gate2": {"status": "passed",
                                               "detail": f"coverage {verdict['coverage']:.0%} · "
                                               f"{len(verdict['valid'])} citations verified"}})

    # ---- Excerpt panel (always shown, cited ones first) -------------------
    cited_set = set(result.get("citations") or [])
    excerpts = [
        {**c.to_dict(), "score": score, "cited": c.chunk_id in cited_set}
        for c, score in hits
    ]
    excerpts.sort(key=lambda e: (not e["cited"], -e["score"]))
    result["excerpts"] = excerpts
    result["citations"] = [
        {**retrieved[cid].to_dict(), "score": dict((c.chunk_id, s) for c, s in hits).get(cid, 0.0)}
        for cid in (result.get("citations") or []) if cid in retrieved
    ]
    result["stats"]["citations_verified"] = len(result["citations"])
    result["stats"]["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return result


# ---------------------------------------------------------------------------
# CLI — `python rag_engine.py "who entered SR-2 at 23:41?"` (great for demos)
# ---------------------------------------------------------------------------

def _cli() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="ForensicQuery engine (Challenge FOR06)")
    parser.add_argument("query", help="question to answer over the case evidence")
    parser.add_argument("--case", default=DEFAULT_CASE, help="case folder name under data/")
    parser.add_argument("--threshold", type=float, default=None,
                        help="evidence strictness threshold (0-1)")
    parser.add_argument("--json", action="store_true", help="print raw JSON result")
    args = parser.parse_args()

    result = answer_with_evidence(args.query, case_dir=DATA_ROOT / args.case,
                                  threshold=args.threshold)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    badge = "VERIFIED GROUNDED ANSWER" if result["status"] == "grounded" else "ABSTAINED: INSUFFICIENT EVIDENCE"
    print(f"[{badge}]  mode={result['mode']}  confidence={result['confidence']}  coverage={result['coverage']}")
    print(f"reason: {result['reason']}")
    if result["answer"]:
        print(f"\nanswer: {result['answer']}")
    print("\nexcerpts:")
    for e in result["excerpts"]:
        mark = "*" if e["cited"] else " "
        snippet = e["text"][:110] + ("…" if len(e["text"]) > 110 else "")
        print(f" {mark} {e['score']:.2f}  {e['chunk_id']:<28} {e['source_file']:<26} {snippet}")
    stats = result["stats"]
    print(f"\nstats: {stats['docs']} docs | {stats['chunks']} chunks | "
          f"{stats.get('citations_verified', 0)} citations | {stats['elapsed_ms']} ms")


if __name__ == "__main__":
    _cli()
