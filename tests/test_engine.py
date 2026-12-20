"""ForensicQuery engine self-test — run: python tests/test_engine.py

Covers chunking/metadata, hybrid retrieval sanity, both abstention gates,
and the four official demo tests (including the must-abstain case).
Zero third-party test frameworks required.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import rag_engine as engine  # noqa: E402

CASE = engine.DATA_ROOT / engine.DEFAULT_CASE


def test_loading_and_metadata() -> None:
    chunks = engine.load_case_dir(CASE)
    assert len(chunks) >= 40, f"expected >=40 chunks, got {len(chunks)}"
    assert {"report", "message", "log", "statement"} <= {c.doc_type for c in chunks}
    assert all(c.chunk_id and c.source_file for c in chunks)
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids)), "chunk ids must be unique for citations"
    log = next(c for c in chunks if c.doc_type == "log")
    assert log.timestamp, "log chunks must carry a timestamp"


def test_hybrid_retrieval() -> None:
    idx = engine.HybridIndex(engine.load_case_dir(CASE))
    hits = idx.search("badge E-2041 entered SR-2 at 23:41", top_k=5)
    assert hits, "retrieval returned nothing"
    assert hits[0][1] > 0.3, "top hit should be a strong match"
    assert all(hits[i][1] >= hits[i + 1][1] for i in range(len(hits) - 1)), "scores sorted desc"
    assert hits[0][0].source_file in {"badge_access_logs.csv", "incident_report.txt"}


def test_demo_1_single_file_fact() -> None:
    r = engine.answer_with_evidence(
        "How long was the unknown USB device connected to terminal VR-07?",
        case_dir=CASE)
    assert r["status"] == "grounded", r["reason"]
    assert "14 minutes" in r["answer"], "answer must contain the planted fact"
    assert r["citations"], "grounded answers require citations"
    assert r["coverage"] >= engine.GROUNDING_MIN_COVERAGE


def test_demo_4_must_abstain() -> None:
    r = engine.answer_with_evidence(
        "What was the attacker's motive for the breach and the exact financial loss?",
        case_dir=CASE)
    assert r["status"] == "abstained", "motive/loss are absent — must abstain"
    assert r["answer"] == "", "abstention must never emit an answer"


def test_gate1_strictness_forces_abstention() -> None:
    r = engine.answer_with_evidence(
        "Who entered Server Room SR-2 at 23:41?",
        case_dir=CASE, threshold=0.99)
    assert r["status"] == "abstained" and "Gate 1" in r["reason"]


def test_gate2_rejects_fabricated_citations() -> None:
    chunks = engine.load_case_dir(CASE)
    retrieved = {c.chunk_id: c for c in chunks[:10]}
    bad = engine.verify_grounding("Everything was destroyed. [made_up_chunk-999]", retrieved)
    assert not bad["passed"] and "not in retrieved" in bad["reason"]
    no_cite = engine.verify_grounding("Something vague about servers.", retrieved)
    assert not no_cite["passed"] and "no evidence citations" in no_cite["reason"]
    first_id = next(iter(retrieved))
    good = engine.verify_grounding(f"Badge E-2041 is central here. [{first_id}]", retrieved)
    assert good["passed"] and good["coverage"] == 1.0


def test_local_mode_is_deterministic() -> None:
    q = "Does Leo Mendes's claim that he left badge E-2041 in his drawer match the badge access logs?"
    a = engine.answer_with_evidence(q, case_dir=CASE)
    b = engine.answer_with_evidence(q, case_dir=CASE)
    assert a["answer"] == b["answer"], "local mode must be fully deterministic"
    assert a["status"] == "grounded"


def test_pdf_upload_chunks_and_search() -> None:
    """Uploaded PDF case files are read page-by-page and become searchable."""
    from pathlib import Path
    pdf = Path(__file__).resolve().parents[1] / "samples" / "VR-07_forensic_addendum.pdf"
    assert pdf.is_file(), "sample PDF fixture missing"
    chunks = engine.load_file(pdf)
    assert len(chunks) >= 4, f"PDF produced too few chunks: {len(chunks)}"
    assert all(c.timestamp.startswith("page ") for c in chunks), \
        "every PDF chunk must carry a page tag"
    assert all(c.source_file == pdf.name for c in chunks)
    idx = engine.HybridIndex(chunks)
    hits = idx.search("serial number of the USB device UNKN-DRV", top_k=3)
    assert hits, "PDF content not searchable"
    assert hits[0][0].timestamp == "page 1", "serial lives on page 1"
    # PDF answer flows through the full pipeline with excerpts
    r = engine.answer_with_evidence(
        "What is the serial number of the USB device UNKN-DRV?",
        case_dir=engine.DATA_ROOT / engine.DEFAULT_CASE,
        extra_chunks=chunks)
    assert r["status"] == "grounded"
    assert any(e["source_file"] == pdf.name for e in r["excerpts"]), \
        "PDF excerpt not shown in results"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    failures = 0
    for name, fn in tests:
        try:
            fn()
            print(f"  PASS  {name}")
        except AssertionError as exc:
            failures += 1
            print(f"  FAIL  {name}: {exc}")
    print(f"\n{len(tests) - failures}/{len(tests)} tests passed.")
    sys.exit(1 if failures else 0)
