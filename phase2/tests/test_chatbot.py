"""Comprehensive offline test suite for PawConnect Phase 2.

Covers all 10 required test categories:
  1. Simple factual questions
  2. Questions requiring logical inference (backward_chain integration)
  3. Questions with missing information (follow-up slot filling)
  4. Questions outside the PawConnect domain
  5. Paraphrased questions
  6. YES answers
  7. NO / unspecified answers
  8. Follow-up questions (pronouns + non-repeating slots)
  9. Why / explanation questions
 10. Unknown queries + offline / zero-AI-API verification

Run:
    python PawConnect/phase2/tests/test_chatbot.py
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

PHASE2_DIR = Path(__file__).resolve().parents[1]
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))

from chatbot import PawConnectChatbot
from privacy import contains_personal_details


class Phase2ChatbotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bot = PawConnectChatbot()
        self.sid = "test-session-1"

    def test_01_simple_factual_question(self) -> None:
        res = self.bot.answer(self.sid, "How old is Luna?")
        self.assertIn("3 years old", res.reply)
        self.assertEqual(res.trace.intent, "pet_age")
        self.assertEqual(res.trace.conclusion_status, "FACT_FOUND")

    def test_02_logical_inference_readiness_flow(self) -> None:
        # Provide all 5 readiness answers in sequence
        r1 = self.bot.answer(self.sid, "Can I adopt Buddy?")
        self.assertTrue(r1.awaiting_followup)
        self.assertEqual(r1.trace.conclusion_status, "NEED_INFO")

        r2 = self.bot.answer(self.sid, "20")
        self.assertTrue(r2.awaiting_followup)

        r3 = self.bot.answer(self.sid, "Yes")
        self.assertTrue(r3.awaiting_followup)

        r4 = self.bot.answer(self.sid, "Yes")
        self.assertTrue(r4.awaiting_followup)

        r5 = self.bot.answer(self.sid, "Yes")
        self.assertTrue(r5.awaiting_followup)

        r6 = self.bot.answer(self.sid, "Yes")
        self.assertFalse(r6.awaiting_followup)
        self.assertEqual(r6.trace.conclusion_status, "PROVED_YES")
        self.assertIn("R09", r6.trace.rules_fired)

        why = self.bot.answer(self.sid, "Why?")
        self.assertIn("R09", why.reply)
        self.assertIn("eligible_for_adoption", why.reply)

    def test_03_missing_information_asks_followup(self) -> None:
        res = self.bot.answer(self.sid, "Am I eligible to adopt?")
        self.assertTrue(res.awaiting_followup)
        self.assertIn("18", res.reply)
        self.assertEqual(res.trace.missing_information, ["applicant_age"])

    def test_04_out_of_domain_question(self) -> None:
        res = self.bot.answer(self.sid, "Write a Python calculator program.")
        self.assertEqual(res.trace.intent, "unknown_or_unsupported")
        self.assertEqual(res.trace.conclusion_status, "OUT_OF_SCOPE")
        self.assertNotIn("def ", res.reply)

    def test_05_paraphrased_questions_map_appropriately(self) -> None:
        for idx, query in enumerate([
            "What dogs are available?",
            "Show me available dogs.",
            "Can I adopt a dog?",
        ]):
            res = self.bot.answer(f"para-{idx}", query)
            self.assertEqual(res.trace.intent, "dog_adoption")
            for dog in ("Buddy", "Max", "Ruby"):
                self.assertIn(dog, res.reply)

    def test_06_yes_answer_on_readiness_or_fact(self) -> None:
        res = self.bot.answer(self.sid, "Tell me about Ruby")
        self.assertIn("Ruby", res.reply)
        self.assertIn("4 years", res.reply)
        self.assertEqual(res.trace.conclusion_status, "FACT_FOUND")

    def test_07_no_and_unspecified_answers(self) -> None:
        # Age under 18 -> NO
        self.bot.answer(self.sid, "Can I adopt Buddy?")
        underage = self.bot.answer(self.sid, "16")
        self.assertFalse(underage.awaiting_followup)
        self.assertEqual(underage.trace.conclusion_status, "PROVED_NO")
        self.assertIn("under 18", underage.reply.lower())

        # Unspecified pet attribute -> UNSPECIFIED (must not invent vaccination status)
        vacc = self.bot.answer("vacc-session", "Is Buddy vaccinated?")
        self.assertEqual(vacc.trace.conclusion_status, "UNSPECIFIED")
        self.assertIn("unspecified", vacc.reply.lower())

    def test_08_followup_pronoun_and_no_repeat_slots(self) -> None:
        self.bot.answer(self.sid, "Tell me about Luna.")
        followup = self.bot.answer(self.sid, "How old is she?")
        self.assertIn("Luna", followup.reply)
        self.assertIn("3 years old", followup.reply)

        # Ensure answered slots are not asked again in the same session
        sid2 = "no-repeat"
        self.bot.answer(sid2, "I am 22, can I adopt?")
        ctx = self.bot.dialogue.get_or_create(sid2)
        self.assertIn("applicant_age", ctx.answered_slots)
        self.assertNotEqual(ctx.pending_slot, "applicant_age")

    def test_09_why_explanation_questions(self) -> None:
        self.bot.answer(self.sid, "Is Buddy vaccinated?")
        why_res = self.bot.answer(self.sid, "Why?")
        self.assertIn("pet_vaccination", why_res.reply)
        self.assertIn("unspecified", why_res.reply.lower())

        why_avail = self.bot.answer("why-2", "Why is Buddy available for adoption?")
        self.assertIn("Buddy", why_avail.reply)
        self.assertIn("real_availability", why_avail.reply)

    def test_10_unknown_query_and_offline_verification(self) -> None:
        res = self.bot.answer(self.sid, "zqxjv blorpx qwerty")
        self.assertEqual(res.trace.intent, "unknown_or_unsupported")

        # Verify zero external AI SDK imports across all phase2 Python modules
        forbidden = ("openai", "google.genai", "anthropic", "groq", "ollama")
        for py_file in PHASE2_DIR.glob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            for mod in forbidden:
                self.assertNotIn(f"import {mod}", content, f"Forbidden import {mod} in {py_file.name}")
                self.assertNotIn(f"from {mod}", content, f"Forbidden import {mod} in {py_file.name}")

    def test_privacy_allows_age_followup_and_blocks_pii(self) -> None:
        self.assertFalse(contains_personal_details("I am 20"))
        self.assertFalse(contains_personal_details("I am above 18"))
        self.assertTrue(contains_personal_details("My email is student@example.com"))


class Phase2WebAppTests(unittest.TestCase):
    def setUp(self) -> None:
        from contextlib import ExitStack
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import app as phase2_app
        import storage

        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        tmp = Path(self.stack.enter_context(TemporaryDirectory(prefix="p2-test-", dir=PHASE2_DIR / "tests")))
        self.db = tmp / "test_p2.db"
        storage.init_db(self.db)
        self.stack.enter_context(patch("app.init_db", side_effect=lambda: storage.init_db(self.db)))
        self.stack.enter_context(patch("app.read_messages", side_effect=lambda *a, **kw: storage.read_messages(*a, db_path=self.db, **kw)))
        self.stack.enter_context(patch("app.save_exchange", side_effect=lambda *a, **kw: storage.save_exchange(*a, db_path=self.db, **kw)))
        self.stack.enter_context(patch("app.delete_session", side_effect=lambda *a, **kw: storage.delete_session(*a, db_path=self.db, **kw)))
        self.app_mod = phase2_app

    @staticmethod
    def _make_request(path: str = "/api/chat", session_id: str | None = None):
        from starlette.requests import Request
        headers = []
        if session_id:
            headers.append((b"cookie", f"pawconnect_p2_session={session_id}".encode("ascii")))
        scope = {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "headers": headers,
            "query_string": b"",
            "server": ("127.0.0.1", 8000),
        }
        return Request(scope)

    def test_health_home_guide_and_chat_endpoints(self) -> None:
        import json

        health = self.app_mod.health_check()
        self.assertEqual(health["external_ai_api"], False)
        self.assertEqual(health["mode"], "offline_rule_based")

        home_resp = self.app_mod.home()
        self.assertTrue(Path(home_resp.path).exists())
        home_html = Path(home_resp.path).read_text(encoding="utf-8")
        self.assertIn("AI guide", home_html)
        self.assertIn("processed locally offline", home_html)

        guide_text = self.app_mod.guide()
        self.assertIn("PawConnect Knowledge Guide", guide_text)

        chat_resp = self.app_mod.chat(
            self.app_mod.ChatInput(message="What dogs are available?"),
            self._make_request("/api/chat"),
        )
        self.assertEqual(chat_resp.status_code, 200)
        data = json.loads(chat_resp.body.decode("utf-8"))
        self.assertTrue(data["offline"])
        self.assertIn("Buddy", data["reply"])
        self.assertIn("R03", data["reasoning_trace"]["rules_fired"])

        # Extract session cookie for history and reset checks
        cookie_hdr = chat_resp.headers.get("set-cookie", "")
        sid = cookie_hdr.split("pawconnect_p2_session=", 1)[1].split(";", 1)[0]

        hist = self.app_mod.history(self._make_request("/api/history", session_id=sid))
        self.assertEqual(len(hist["messages"]), 2)

        pii_resp = self.app_mod.chat(
            self.app_mod.ChatInput(message="My email is test@example.com"),
            self._make_request("/api/chat", session_id=sid),
        )
        self.assertEqual(pii_resp.status_code, 400)

        reset_resp = self.app_mod.reset_chat(self._make_request("/api/reset", session_id=sid))
        self.assertEqual(reset_resp.status_code, 200)
        self.assertTrue(json.loads(reset_resp.body.decode("utf-8"))["cleared"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
