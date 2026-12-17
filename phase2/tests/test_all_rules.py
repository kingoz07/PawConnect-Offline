"""Every domain rule R01-R22 is (1) logically correct and (2) used by the chatbot.

Part 1 gives each rule the facts its body needs and checks that backward_chain()
proves its head. Facts such as ('available', 'Buddy') or vaccination records are
HYPOTHETICAL test facts only; they are never added to data/knowledge.json.

Part 2 asks real questions and checks that every rule appears in some answer's
reasoning trace (fired, or tried and shown NOT provable because the guide leaves
that fact unspecified).

Run from PawConnect/phase2:
    python tests/test_all_rules.py
"""
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chatbot import PawConnectChatbot
from inference_engine import backward_chain
from knowledge_base import KnowledgeBase
from rules import STUDENT_DOMAIN_RULES, get_all_rules

USER_OK = [
    ("applicant_age", "user", 20), ("has_household_agreement", "user"), ("has_pet_permission", "user"),
    ("has_suitable_living_space", "user"), ("has_ongoing_budget", "user"),
]

# rule id -> (goal, hypothetical extra facts)
RULE_CASES = {
    "R01": (("display_for_adoption", "Buddy"), [("available", "Buddy")]),
    "R02": (("not_available_for_display", "Buddy"), [("adopted", "Buddy")]),
    "R03": (("is_dog", "Max"), []),
    "R04": (("is_cat", "Luna"), []),
    "R05": (("include_in_search", "?pet", "cat"), [("available", "Milo")]),
    "R06": (("age_requirement_satisfied", "user"), USER_OK),
    "R07": (("accommodation_requirement_satisfied", "user"), USER_OK),
    "R08": (("care_commitment_satisfied", "user"), USER_OK),
    "R09": (("eligible_for_adoption", "user"), USER_OK),
    "R10": (("not_currently_eligible", "user"), [("failed_requirement", "user", "applicant_age")]),
    "R11": (("vaccination_verifiable", "Buddy"), [("vaccination_status", "Buddy", "vaccinated")]),
    "R12": (("vaccination_required", "Buddy"), [("vaccination_status", "Buddy", "not_vaccinated")]),
    "R13": (("can_provide_health_details", "Buddy"), [("health_info", "Buddy", "healthy")]),
    "R14": (("report_health_unavailable", "Buddy"), []),
    "R15": (("application_recorded", "user", "Buddy"), [("submitted_application", "user", "Buddy")]),
    "R16": (("sample_application_approvable", "user", "Buddy"),
            USER_OK + [("submitted_application", "user", "Buddy"), ("staff_suitability_review_passed", "user")]),
    "R17": (("adoption_can_complete", "user", "Buddy"),
            USER_OK + [("submitted_application", "user", "Buddy"), ("staff_suitability_review_passed", "user"),
                       ("available", "Buddy")]),
    "R18": (("can_provide_feeding_info", "?topic"), []),
    "R19": (("can_provide_grooming_info", "?topic"), []),
    "R20": (("recommended_pet", "?pet", "dog", "relaxed"), []),
    "R21": (("pet_energy", "Luna", "calm"), []),
    "R22": (("matches_preferences", "?pet", "cat", "calm", "small"), []),
}

QUESTIONS = [
    ["Is Buddy available?"], ["Is Buddy adopted?"], ["What dogs are available?"], ["What cats are available?"],
    ["Am I eligible?", "yes", "yes", "yes", "yes", "yes"], ["Am I eligible?", "yes", "no"],
    ["Is Buddy vaccinated?"], ["What medicine should I give Luna for a cough?"],
    ["Can you approve my adoption?"], ["How do I register to adopt?"],
    ["What should I feed my dog?"], ["How do I groom my pet?"],
    ["Recommend a relaxed dog"], ["Which pet suits me?", "cat", "calm"],
]


class AllRulesTests(unittest.TestCase):
    def test_every_domain_rule_has_a_case(self):
        self.assertEqual(sorted(RULE_CASES), sorted(r.rule_id for r in STUDENT_DOMAIN_RULES))

    def test_each_rule_proves_its_head_when_premises_hold(self):
        kb = KnowledgeBase()
        rules = get_all_rules()
        for rule_id, (goal, extra) in RULE_CASES.items():
            with self.subTest(rule=rule_id):
                result = backward_chain(goal, kb.working_facts(extra), rules)
                self.assertTrue(result.proved, f"{rule_id} did not prove {goal}")
                self.assertIn(rule_id, result.rules_fired)

    def test_unspecified_facts_are_not_invented(self):
        """With the real knowledge base only, these goals must NOT be provable."""
        kb = KnowledgeBase()
        rules = get_all_rules()
        for goal in [("display_for_adoption", "Buddy"), ("vaccination_verifiable", "Buddy"),
                     ("can_provide_health_details", "Luna"), ("adoption_can_complete", "user", "Max")]:
            with self.subTest(goal=goal):
                self.assertFalse(backward_chain(goal, kb.facts, rules).proved)

    def test_every_rule_is_used_by_the_chatbot(self):
        bot = PawConnectChatbot()
        used: set[str] = set()
        for conversation in QUESTIONS:
            sid = str(uuid4())
            for message in conversation:
                trace = bot.answer(sid, message).trace
                used |= set(trace.rules_examined) | set(trace.rules_fired)
        unused = sorted({r.rule_id for r in STUDENT_DOMAIN_RULES} - used)
        self.assertEqual(unused, [], f"Rules never used in any answer: {unused}")

    def test_failed_condition_fires_r10(self):
        bot = PawConnectChatbot()
        sid = str(uuid4())
        for message in ("Am I eligible?", "16"):
            res = bot.answer(sid, message)
        self.assertIn("R10", res.trace.rules_fired)
        why = bot.answer(sid, "Why?").reply
        self.assertIn("R10", why)

    def test_vaccination_why_shows_failed_proof(self):
        bot = PawConnectChatbot()
        sid = str(uuid4())
        bot.answer(sid, "Is Buddy vaccinated?")
        why = bot.answer(sid, "Why?").reply
        self.assertIn("R11", why)
        self.assertIn("NOT proved", why)


if __name__ == "__main__":
    unittest.main(verbosity=1)
