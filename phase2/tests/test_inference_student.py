"""Test suite for the three student-implemented inference functions:
    1. unify()
    2. forward_chain()
    3. backward_chain()

Tests both the 3 starter sample rules and your 20 approved domain rules (R01-R20).

Run this file after implementing the TODO functions in phase2/inference_engine.py:
    python PawConnect/phase2/tests/test_inference_student.py
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

PHASE2_DIR = Path(__file__).resolve().parents[1]
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))

from inference_engine import backward_chain, forward_chain, unify
from knowledge_base import KnowledgeBase
from rules import Rule, STARTER_RULES, get_all_rules


class UnifyTests(unittest.TestCase):
    def test_unify_variable_with_constant(self):
        result = unify(("available", "?x"), ("available", "Buddy"))
        self.assertEqual(result, {"?x": "Buddy"})

    def test_unify_multiple_variables(self):
        result = unify(("pet", "?name", "?species"), ("pet", "Luna", "cat"))
        self.assertEqual(result, {"?name": "Luna", "?species": "cat"})

    def test_unify_fails_on_predicate_mismatch(self):
        result = unify(("pet", "?x", "dog"), ("pet", "Luna", "cat"))
        self.assertIsNone(result)

    def test_unify_fails_on_conflicting_repeated_variable(self):
        result = unify(("pair", "?x", "?x"), ("pair", "Buddy", "Max"))
        self.assertIsNone(result)

    def test_unify_does_not_mutate_existing_subst(self):
        existing = {"?x": "Buddy"}
        result = unify(("age", "?x", "?years"), ("age", "Buddy", 2), existing)
        self.assertEqual(result, {"?x": "Buddy", "?years": 2})
        self.assertEqual(existing, {"?x": "Buddy"})


class ForwardChainTests(unittest.TestCase):
    def setUp(self):
        self.kb = KnowledgeBase()
        self.all_rules = get_all_rules()

    def test_forward_chain_species_and_health_rules(self):
        result = forward_chain(self.kb.facts, self.all_rules)
        self.assertTrue(result.proved)
        self.assertIn(("is_dog", "Buddy"), result.derived_facts)
        self.assertIn(("is_cat", "Luna"), result.derived_facts)
        self.assertIn(("report_health_unavailable", "Buddy"), result.derived_facts)
        self.assertIn(("recommended_pet", "Max", "dog", "relaxed"), result.derived_facts)

    def test_forward_chain_eligibility_yes_and_no(self):
        facts_yes = self.kb.working_facts([
            ("applicant_age", "user", 20),
            ("has_suitable_living_space", "user"),
            ("has_household_agreement", "user"),
            ("has_ongoing_budget", "user"),
            ("has_pet_permission", "user"),
        ])
        res_yes = forward_chain(facts_yes, self.all_rules, goal=("eligible_for_adoption", "user"))
        self.assertTrue(res_yes.proved)
        self.assertIn("R06", res_yes.rules_fired)
        self.assertIn("R09", res_yes.rules_fired)

        facts_underage = self.kb.working_facts([
            ("applicant_age", "user", 16),
            ("has_suitable_living_space", "user"),
            ("has_household_agreement", "user"),
            ("has_ongoing_budget", "user"),
            ("has_pet_permission", "user"),
        ])
        res_no = forward_chain(facts_underage, self.all_rules, goal=("eligible_for_adoption", "user"))
        self.assertFalse(res_no.proved)


class BackwardChainTests(unittest.TestCase):
    def setUp(self):
        self.kb = KnowledgeBase()
        self.all_rules = get_all_rules()

    def test_backward_chain_direct_fact(self):
        result = backward_chain(("pet", "Buddy", "dog"), self.kb.facts, self.all_rules)
        self.assertTrue(result.proved)

    def test_backward_chain_proves_species_and_health_missing(self):
        dog_res = backward_chain(("is_dog", "Ruby"), self.kb.facts, self.all_rules)
        self.assertTrue(dog_res.proved)
        self.assertIn("R03", dog_res.rules_fired)

        health_res = backward_chain(("report_health_unavailable", "Luna"), self.kb.facts, self.all_rules)
        self.assertTrue(health_res.proved)
        self.assertIn("R14", health_res.rules_fired)

    def test_backward_chain_recommendation_with_variable(self):
        res = backward_chain(("recommended_pet", "?pet", "dog", "relaxed"), self.kb.facts, self.all_rules)
        self.assertTrue(res.proved)
        self.assertTrue(any("Max" in s.values() for s in res.substitutions))

    def test_backward_chain_eligibility_yes_and_no(self):
        facts_complete = self.kb.working_facts([
            ("applicant_age", "user", 21),
            ("has_suitable_living_space", "user"),
            ("has_household_agreement", "user"),
            ("has_ongoing_budget", "user"),
            ("has_pet_permission", "user"),
        ])
        res_ok = backward_chain(("eligible_for_adoption", "user"), facts_complete, self.all_rules)
        self.assertTrue(res_ok.proved)
        self.assertIn("R09", res_ok.rules_fired)

        facts_incomplete = self.kb.working_facts([("applicant_age", "user", 21)])
        res_missing = backward_chain(("eligible_for_adoption", "user"), facts_incomplete, self.all_rules)
        self.assertFalse(res_missing.proved)

        facts_underage = self.kb.working_facts([
            ("applicant_age", "user", 16),
            ("has_suitable_living_space", "user"),
            ("has_household_agreement", "user"),
            ("has_ongoing_budget", "user"),
            ("has_pet_permission", "user"),
        ])
        res_underage = backward_chain(("eligible_for_adoption", "user"), facts_underage, self.all_rules)
        self.assertFalse(res_underage.proved)

    def test_backward_chain_cycle_protection(self):
        cyclic_rules = [
            Rule("C1", ("loop_a", "?x"), [("loop_b", "?x")]),
            Rule("C2", ("loop_b", "?x"), [("loop_a", "?x")]),
        ]
        result = backward_chain(("loop_a", "Buddy"), self.kb.facts, cyclic_rules)
        self.assertFalse(result.proved)


if __name__ == "__main__":
    unittest.main(verbosity=2)
