"""ForensicQuery integration tests — LLM path (mocked) + deterministic gates.

Run:
    python -m unittest tests.test_integration -v
    python tests/test_integration.py

Covers (per HackDay FOR06 technical criteria):
  1. Deterministic retrieval + abstention-threshold behaviour, both cases.
  2. LLM generation path with a MOCKED HTTP client:
       - valid context  -> inline citations matching retrieved chunk_ids
       - insufficient context / fabricated citations -> clean abstention
       - API failure or rate-limit -> graceful fallback to Deterministic
         Local Mode without crashing
  3. Optional LIVE check: set GEMINI_API_KEY or GROQ_API_KEY to run one
     real free-tier call (skipped automatically when no key is present).
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import rag_engine as engine  # noqa: E402

CASE1 = engine.DATA_ROOT / "fictional_case_01"
CASE2 = engine.DATA_ROOT / "fictional_case_02"

GEMINI_OK_PAYLOAD = {
    "candidates": [{"content": {"parts": [{"text": ""}]}}]  # filled per test
}


def _gemini_response(text: str) -> MagicMock:
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
    return resp


def _groq_response(text: str) -> MagicMock:
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = {"choices": [{"message": {"content": text}}]}
    return resp


def _top_chunk_id(query: str, case: Path) -> str:
    idx = engine.HybridIndex(engine.load_case_dir(case))
    return idx.search(query, top_k=6)[0][0].chunk_id


class TestDeterministicGates(unittest.TestCase):
    """1. Retrieval + threshold behaviour, no network involved."""

    def test_both_cases_load_cleanly(self) -> None:
        for case in (CASE1, CASE2):
            chunks = engine.load_case_dir(case)
            self.assertGreater(len(chunks), 20, f"{case.name} loaded too little")
            ids = [c.chunk_id for c in chunks]
            self.assertEqual(len(ids), len(set(ids)), "chunk ids must be unique")
            self.assertTrue(any(c.timestamp for c in chunks),
                            f"{case.name}: timestamped records missing")

    def test_cited_answers_on_both_cases(self) -> None:
        r1 = engine.answer_with_evidence(
            "How long was the unknown USB device connected to terminal VR-07?",
            case_dir=CASE1)
        self.assertEqual(r1["status"], "grounded")
        self.assertTrue(r1["citations"])
        self.assertIn("14 minutes", r1["answer"])

        r2 = engine.answer_with_evidence(
            "What unit price and total amount does invoice INV-4471 request?",
            case_dir=CASE2)
        self.assertEqual(r2["status"], "grounded")
        self.assertTrue(r2["citations"])
        retrieved = {e["chunk_id"] for e in r2["excerpts"]}
        for cite in r2["citations"]:
            self.assertIn(cite["chunk_id"], retrieved)

    def test_threshold_gate_forces_abstention(self) -> None:
        r = engine.answer_with_evidence(
            "Who entered Server Room SR-2 at 23:41?",
            case_dir=CASE1, threshold=0.99)
        self.assertEqual(r["status"], "abstained")
        self.assertEqual(r["gates"]["gate1"]["status"], "failed")
        self.assertEqual(r["gates"]["gate2"]["status"], "not_reached")

    def test_unanswerable_questions_abstain_on_both_cases(self) -> None:
        r1 = engine.answer_with_evidence(
            "What was the attacker's motive for the breach and the exact financial loss?",
            case_dir=CASE1)
        self.assertEqual(r1["status"], "abstained")
        self.assertEqual(r1["answer"], "")

        r2 = engine.answer_with_evidence(
            "What is the CEO's home address and mobile phone number?",
            case_dir=CASE2)
        self.assertEqual(r2["status"], "abstained")
        self.assertEqual(r2["answer"], "")


class TestLLMPathMocked(unittest.TestCase):
    """2. Generation path with a mocked HTTP client (no real API calls)."""

    def _run_with_llm_text(self, text: str, provider: str = "gemini") -> dict:
        env = {"LLM_PROVIDER": provider}
        if provider == "gemini":
            env.update({"GEMINI_API_KEY": "test-key", "GROQ_API_KEY": "",
                        "LLM_MODEL": "gemini-2.0-flash"})
        else:
            env.update({"GROQ_API_KEY": "test-key", "GEMINI_API_KEY": "",
                        "LLM_MODEL": "llama-3.3-70b-versatile"})
        with patch.dict(os.environ, env, clear=False), \
             patch("requests.post",
                   return_value=(_gemini_response(text) if provider == "gemini"
                                 else _groq_response(text))):
            return engine.answer_with_evidence(
                "Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07?",
                case_dir=CASE1)

    def test_valid_context_returns_matching_citations(self) -> None:
        cid = _top_chunk_id(
            "Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07?",
            CASE1)
        result = self._run_with_llm_text(
            f"Badge E-2041 entered SR-2 at 23:41:12 [{cid}].")
        self.assertEqual(result["status"], "grounded")
        self.assertEqual(result["mode"], "llm")
        self.assertEqual(result["citations"][0]["chunk_id"], cid)
        self.assertEqual(result["gates"]["gate2"]["status"], "passed")
        self.assertGreaterEqual(result["coverage"],
                                engine.GROUNDING_MIN_COVERAGE)

    def test_groq_provider_shape_also_works(self) -> None:
        cid = _top_chunk_id(
            "Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07?",
            CASE1)
        result = self._run_with_llm_text(
            f"Badge E-2041 entered SR-2 at 23:41:12 [{cid}].", provider="groq")
        self.assertEqual(result["status"], "grounded")
        self.assertEqual(result["mode"], "llm")
        self.assertEqual(result["provider"], "groq")

    def test_fabricated_citation_forces_abstention(self) -> None:
        result = self._run_with_llm_text(
            "The server was wiped clean. [made_up_chunk-999]")
        self.assertEqual(result["status"], "abstained")
        self.assertEqual(result["gates"]["gate1"]["status"], "passed")
        self.assertEqual(result["gates"]["gate2"]["status"], "failed")
        self.assertIn("not in retrieved", result["reason"])

    def test_uncited_answer_forces_abstention(self) -> None:
        result = self._run_with_llm_text(
            "Someone probably entered the server room that night.")
        self.assertEqual(result["status"], "abstained")
        self.assertEqual(result["gates"]["gate2"]["status"], "failed")
        self.assertIn("no evidence citations", result["reason"])

    def test_model_abstain_passes_through(self) -> None:
        result = self._run_with_llm_text("ABSTAIN")
        self.assertEqual(result["status"], "abstained")
        self.assertIn("judged insufficient", result["reason"])

    def test_api_failure_falls_back_to_local_mode(self) -> None:
        env = {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key",
               "GROQ_API_KEY": "", "LLM_MODEL": "gemini-2.0-flash"}
        with patch.dict(os.environ, env, clear=False), \
             patch("requests.post", side_effect=Exception("429 rate limit")):
            result = engine.answer_with_evidence(
                "Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07?",
                case_dir=CASE1)
        self.assertEqual(result["status"], "grounded",
                         "rate-limit must not kill the demo")
        self.assertEqual(result["mode"], "local_fallback")
        self.assertTrue(result["citations"])

    def test_no_api_key_uses_local_mode_without_network(self) -> None:
        env = {"LLM_PROVIDER": "auto", "GEMINI_API_KEY": "",
               "GROQ_API_KEY": ""}
        with patch.dict(os.environ, env, clear=False), \
             patch("requests.post",
                   side_effect=AssertionError("network must not be touched")):
            result = engine.answer_with_evidence(
                "How long was the unknown USB device connected to terminal VR-07?",
                case_dir=CASE1)
        self.assertEqual(result["status"], "grounded")
        self.assertEqual(result["mode"], "local")


@unittest.skipUnless(
    os.environ.get("GEMINI_API_KEY") or os.environ.get("GROQ_API_KEY"),
    "no live API key in environment — set GEMINI_API_KEY or GROQ_API_KEY to enable")
class TestLiveLLM(unittest.TestCase):
    """3. Optional live free-tier check (runs only when a key is configured)."""

    def test_live_call_is_cited_or_abstains(self) -> None:
        result = engine.answer_with_evidence(
            "How long was the unknown USB device connected to terminal VR-07?",
            case_dir=CASE1)
        self.assertIn(result["status"], ("grounded", "abstained"))
        if result["status"] == "grounded":
            self.assertTrue(result["citations"])
            self.assertEqual(result["gates"]["gate2"]["status"], "passed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
