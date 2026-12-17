"""Regression tests for off-topic, unknown-name and personality questions."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chatbot import PawConnectChatbot


class ScopeFixTests(unittest.TestCase):
    def ask(self, question):
        return PawConnectChatbot().answer("t", question).reply

    def test_off_topic(self):
        for q in ("What is the capital of France?", "What is the capital of India?"):
            self.assertIn("cannot help", self.ask(q))

    def test_unknown_name(self):
        self.assertIn("no record", self.ask("How old is Rocky?"))

    def test_personality(self):
        self.assertIn("Yes, Max", self.ask("Is Max calm?"))
        reply = self.ask("Recommend a relaxed dog")
        self.assertIn("Max", reply)
        self.assertNotIn("Ruby", reply)

    def test_adopted(self):
        self.assertIn("not recorded", self.ask("Is Buddy adopted?"))


if __name__ == "__main__":
    unittest.main()
