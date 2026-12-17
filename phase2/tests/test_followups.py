"""Tests for follow-up questions, the recommendation dialogue and small talk.

Run from PawConnect/phase2:
    python tests/test_followups.py
"""
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chatbot import PawConnectChatbot
from explanation import format_substitution
from privacy import contains_personal_details


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.bot = PawConnectChatbot()
        self.sid = str(uuid4())

    def say(self, *messages):
        result = None
        for message in messages:
            result = self.bot.answer(self.sid, message)
        return result

    # --- intent fixes -------------------------------------------------
    def test_am_i_eligible_starts_check_not_why(self):
        res = self.say("Am I eligible?")
        self.assertEqual(res.trace.intent, "adoption_eligibility")
        self.assertTrue(res.awaiting_followup)
        self.assertIn("Question 1 of 5", res.reply)

    def test_small_talk_is_not_out_of_scope(self):
        for text in ("thank you", "bye", "help"):
            res = PawConnectChatbot().answer(str(uuid4()), text)
            self.assertEqual(res.trace.intent, "small_talk", text)
            self.assertNotIn("cannot help", res.reply)

    def test_adoption_cost_question_reports_unspecified_fee(self):
        res = self.say("How much does adoption cost?")
        self.assertEqual(res.trace.intent, "adoption_requirements")
        self.assertIn("unspecified", res.reply.lower())

    def test_compatibility_is_unspecified(self):
        res = self.say("Is Buddy good with kids?")
        self.assertEqual(res.trace.conclusion_status, "UNSPECIFIED")
        self.assertIn("not recorded", res.reply)

    # --- eligibility follow-ups ---------------------------------------
    def test_natural_answers_keep_the_check_going(self):
        self.say("Am I eligible to adopt?", "I'm 20", "yes everyone agrees")
        res = self.say("we rent but landlord said ok")
        self.assertTrue(res.awaiting_followup)
        self.assertIn("Question 4 of 5", res.reply)
        res = self.say("y", "yes")
        self.assertEqual(res.trace.conclusion_status, "PROVED_YES")

    def test_several_answers_in_one_message(self):
        res = self.say("I'm 21 and my landlord allows pets, can I adopt Luna?")
        ctx = self.bot.dialogue.get_or_create(self.sid)
        self.assertIn("applicant_age", ctx.answered_slots)
        self.assertIn("has_pet_permission", ctx.answered_slots)
        self.assertIn("Question 3 of 5", res.reply)

    def test_not_sure_is_never_guessed(self):
        res = self.say("Am I eligible?", "yes", "yes", "yes", "yes", "not sure")
        self.assertEqual(res.trace.conclusion_status, "NOT_PROVED")
        self.assertIn("won't guess", res.reply)
        # Asking again re-asks only the unconfirmed question.
        again = self.say("Am I eligible?")
        self.assertIn("budget", again.reply)

    def test_failed_condition_stops_early_with_friendly_label(self):
        res = self.say("Am I eligible?", "yes", "no, my roommates are against it")
        self.assertEqual(res.trace.conclusion_status, "PROVED_NO")
        self.assertIn("agreement from everyone you live with", res.reply)
        self.assertNotIn("has_household_agreement", res.reply)

    def test_i_am_not_means_under_18(self):
        res = self.say("Am I eligible?", "I am not")
        self.assertEqual(res.trace.conclusion_status, "PROVED_NO")
        self.assertIn("under 18", res.reply)

    def test_unclear_reply_is_asked_again(self):
        res = self.say("Am I eligible?", "banana")
        self.assertTrue(res.awaiting_followup)
        self.assertIn("didn't quite catch", res.reply)

    def test_why_do_you_ask_explains_the_rule(self):
        res = self.say("Am I eligible?", "why do you ask?")
        self.assertIn("R06", res.reply)
        self.assertTrue(res.awaiting_followup)

    def test_stop_cancels_the_check(self):
        res = self.say("Am I eligible?", "stop")
        self.assertFalse(res.awaiting_followup)
        self.assertIsNone(self.bot.dialogue.get_or_create(self.sid).pending_slot)

    def test_quick_replies_offered(self):
        self.assertIn("Not sure", self.say("Am I eligible?").quick_replies)

    # --- recommendation dialogue --------------------------------------
    def test_recommendation_asks_then_uses_backward_chaining(self):
        first = self.say("What pet should I get?")
        self.assertEqual(first.trace.intent, "pet_recommendation")
        self.assertEqual(first.quick_replies, ["Dog", "Cat", "Either"])
        self.say("cat")
        res = self.say("calm")
        self.assertIn("Luna", res.reply)
        self.assertIn("Cleo", res.reply)
        self.assertNotIn("Milo", res.reply)
        self.assertIn("R22", res.trace.rules_fired)
        why = self.say("Why?")
        self.assertIn("?pet/Luna", why.reply)

    def test_size_only_asked_when_it_narrows(self):
        self.say("Which pet suits a busy student?", "dog")
        res = self.say("calm")  # only Max matches, so no size question
        self.assertFalse("small, medium or large" in res.reply)
        self.assertIn("Max", res.reply)
        res = self.say("Help me choose a pet", "either", "either")
        self.assertIn("small, medium or large", res.reply)

    def test_recommendation_offers_readiness_check(self):
        self.say("Recommend a calm cat")
        res = self.say("yes")
        self.assertEqual(res.trace.intent, "adoption_eligibility")
        self.assertTrue(res.awaiting_followup)

    def test_pronoun_after_single_recommendation(self):
        self.say("Which dog should I get?", "calm")
        res = self.say("How old is he?")
        self.assertIn("Max", res.reply)

    def test_exact_trait_still_answered_directly(self):
        res = self.say("Recommend a relaxed dog")
        self.assertIn("Max", res.reply)
        self.assertFalse(res.awaiting_followup)

    # --- helpers --------------------------------------------------------
    def test_substitution_format(self):
        self.assertEqual(
            format_substitution({"?person_12": "user", "?age_21": 21, "?min_21": 18}),
            "{?person/user, ?age/21, ?min/18}",
        )

    def test_quick_replies_pass_privacy_check(self):
        for text in ("I'm 18 or older", "I'm under 18", "Not sure", "Either", "Any size"):
            self.assertFalse(contains_personal_details(text), text)


if __name__ == "__main__":
    unittest.main(verbosity=1)
