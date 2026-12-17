"""Regression checks for privacy screening and normal adoption questions."""
from pathlib import Path
from unittest.mock import patch
import json
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from privacy import contains_personal_details
import main
from starlette.requests import Request

BLOCKED = [
    "I'm Alex", "i am alex", "Call me Example", "My name=Example",
    "I live at example street", "my address: example street",
    "I'm Example Tester", "I’m Example Tester.",
    "I am Example Tester, tell me about Luna.", "i'm Example Tester",
    "I'M EXAMPLE TESTER", "My name: Example Tester",
    "My full name is Example Tester", "I am called Example Tester",
    "Hello. I'm Example Tester. I am Ready To Adopt.",
    "test@example.com", "My phone number is 1234567890",
    "My USN is 1AB23CS001", "My home address is example street",
]
ALLOWED = [
    "I'm a student with exams.", "I am working away from home.",
    "I'm looking for a calm cat.", "I am Ready To Adopt.",
    "I am Interested In Adoption.", "I am New To Pet Adoption.",
    "I am not sure which sample pet to choose.",
    "I'm worried about caring for a new cat.",
    "I'm considering Buddy and Max.", "Tell me about Luna, PET-002.",
    "How old is she?", "What is Luna's adoption fee?",
    "My cat's name is Luna.", "I am PawConnect, your adoption companion.",
]


class PrivacyChecks(unittest.TestCase):
    def test_assistant_identity_does_not_disable_other_checks(self):
        self.assertFalse(contains_personal_details('My name is Pawli.', True))
        self.assertTrue(contains_personal_details('My name is Pawli. Contact test@example.com', True))
    def test_block_common_personal_details(self):
        for text in BLOCKED:
            with self.subTest(text=text):
                self.assertTrue(contains_personal_details(text))

    def test_allow_normal_adoption_questions(self):
        for text in ALLOWED:
            with self.subTest(text=text):
                self.assertFalse(contains_personal_details(text))

    def test_backend_blocks_before_settings_or_provider_access(self):
        with patch('main.dotenv_values') as settings, patch('main.genai.Client') as provider, patch('main.save_exchange') as save:
            for text in BLOCKED:
                request = Request({'type': 'http', 'headers': []})
                response = main.chat(main.ChatInput(message=text), request)
                self.assertEqual(response.status_code, 400)
            settings.assert_not_called()
            provider.assert_not_called()
            save.assert_not_called()

    def test_browser_and_backend_agree(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('Node unavailable: browser parity must be checked separately.')
        javascript = """
const fs = require('fs');
const vm = require('vm');
const dummy = {addEventListener(){}};
const context = {document:{querySelector(){return dummy;},querySelectorAll(){return [];}}};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1],'utf8'), context);
const cases = JSON.parse(fs.readFileSync(0,'utf8'));
console.log(JSON.stringify(cases.map(text => context.hasPersonalDetails(text))));
"""
        cases = BLOCKED + ALLOWED
        result = subprocess.run(
            [node, '-e', javascript, str(ROOT/'static'/'chat.js')],
            input=json.dumps(cases), text=True, encoding='utf-8',
            capture_output=True, timeout=10, check=True,
        )
        self.assertEqual(json.loads(result.stdout), [True]*len(BLOCKED)+[False]*len(ALLOWED))


if __name__ == '__main__':
    unittest.main()
