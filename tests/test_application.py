"""Isolated behaviour checks: no provider calls and no writes to the real DB."""
from contextlib import ExitStack, closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import json
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient
from google.genai import types
import main
import storage
from retrieval import select_knowledge


class RetrievalChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide = (ROOT / 'knowledge.md').read_text(encoding='utf-8-sig')

    def test_simple_fact_uses_less_context_and_keeps_limits(self):
        context = select_knowledge(self.guide, 'How old is Luna?')
        self.assertIn('PET-002: Luna', context.text)
        self.assertIn('Age: 3 years', context.text)
        self.assertIn('Information not provided', context.text)
        self.assertLess(len(context.text), len(self.guide) * .6)

    def test_pronoun_followup_retains_relevant_profile(self):
        history = [types.Content(role='model', parts=[types.Part(text='Luna is a small cat.')])]
        self.assertIn('PET-002: Luna', select_knowledge(self.guide, 'How old is she?', history).text)

    def test_all_profiles_and_comparison_are_available(self):
        context = select_knowledge(self.guide, 'List all the pets and their ages.')
        for name in ('Buddy', 'Luna', 'Max', 'Ruby', 'Milo', 'Cleo'):
            self.assertIn(name, context.text)

    def test_care_sources_accompany_selected_facts(self):
        context = select_knowledge(self.guide, 'How can I provide a place for my cat to scratch?')
        self.assertIn('Cat scratching and enrichment', context.text)
        self.assertIn('https://www.cats.org.uk/help-and-advice/cat-behaviour/scratching', context.text)

    def test_missing_facts_and_unknown_queries(self):
        context = select_knowledge(self.guide, 'Can Ruby definitely stay alone nine hours?')
        self.assertIn('tolerance of being alone', context.text)
        self.assertEqual(select_knowledge(self.guide, 'zqxjv blorpx').mode, 'full')

    def test_changed_guide_replaces_old_cached_fact(self):
        updated = self.guide.replace('Age: 3 years', 'Age: 5 years')
        self.assertIn('Age: 5 years', select_knowledge(updated, 'How old is Luna?').text)
        self.assertNotIn('Age: 3 years', select_knowledge(updated, 'How old is Luna?').text)


class ApplicationChecks(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.temp = Path(self.stack.enter_context(TemporaryDirectory(prefix='fixture-', dir=ROOT / 'tests')))
        assert self.temp.resolve().is_relative_to((ROOT / 'tests').resolve())
        self.db = self.temp / 'test.db'
        storage.init_db(self.db)
        main.sessions.clear()
        main.in_flight.clear()
        self.stack.enter_context(patch('main.init_db', side_effect=lambda: storage.init_db(self.db)))
        self.stack.enter_context(patch('main.read_messages', side_effect=lambda *a: storage.read_messages(*a, db_path=self.db)))
        self.stack.enter_context(patch('main.delete_session', side_effect=lambda *a: storage.delete_session(*a, db_path=self.db)))
        self.stack.enter_context(patch('main.save_exchange', side_effect=lambda *a: storage.save_exchange(*a, db_path=self.db)))
        self.stack.enter_context(patch('main.dotenv_values', return_value={'GEMINI_API_KEY':'fake-test-key', 'GEMINI_MODEL':'fake-model'}))
        factory = self.stack.enter_context(patch('main.genai.Client'))
        self.generate = factory.return_value.__enter__.return_value.models.generate_content
        self.generate.return_value = SimpleNamespace(text='Luna is 3 years old.', usage_metadata=SimpleNamespace(total_token_count=42))
        self.client = self.stack.enter_context(TestClient(main.app))

    def tearDown(self):
        self.stack.close()
        main.sessions.clear()
        main.in_flight.clear()

    def ask(self, message='How old is Luna?'):
        return self.client.post('/api/chat', json={'message':message})

    def test_four_layer_persona_and_sourced_context_sent_to_provider(self):
        response = self.ask()
        self.assertEqual(response.status_code, 200)
        prompt = self.generate.call_args.kwargs['config']['system_instruction']
        for phrase in ('Name: Pawli', 'Role:', 'Tone:', 'Response style:', 'Custom knowledge:', 'Scope control:', 'Safety and honesty rules:'):
            self.assertIn(phrase, prompt)
        self.assertEqual(response.json()['tokens_used'], 42)
        self.assertTrue(response.json()['log_saved'])

    def test_history_survives_memory_restart_and_is_session_scoped(self):
        self.ask()
        main.sessions.clear()
        history = self.client.get('/api/history').json()['messages']
        self.assertEqual([m['role'] for m in history], ['user', 'assistant'])
        self.ask('How old is she?')
        contents = self.generate.call_args.kwargs['contents']
        self.assertEqual(len(contents), 3)
        self.assertIn('Luna', contents[0].parts[0].text)
        with TestClient(main.app) as other:
            self.assertEqual(other.get('/api/history').json()['messages'], [])

    def test_clear_removes_only_current_session_and_cookie(self):
        self.ask()
        storage.save_exchange('another-session', 'Question', 'Answer', 1, 1, '2026-10-25T00:00:00Z', self.db)
        response = self.client.post('/api/reset')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/history').json()['messages'], [])
        self.assertEqual(len(storage.read_messages('another-session', db_path=self.db)), 2)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM messages').fetchone()[0], 2)

    def test_inflight_duplicate_and_clear_are_rejected(self):
        self.ask()
        sid = self.client.cookies.get('pawconnect_session')
        main.in_flight.add(sid)
        self.assertEqual(self.ask().status_code, 409)
        self.assertEqual(self.client.post('/api/reset').status_code, 409)
        main.in_flight.remove(sid)

    def test_browser_cross_origin_requests_are_rejected(self):
        response = self.client.post('/api/chat', json={'message':'How old is Luna?'}, headers={'Origin':'https://example.com'})
        self.assertEqual(response.status_code, 403)
        self.generate.assert_not_called()
        self.assertEqual(self.client.post('/api/reset', headers={'Origin':'https://example.com'}).status_code, 403)

    def test_own_origin_headers_and_assets(self):
        self.assertEqual(self.client.post('/api/chat', json={'message':'How old is Luna?'}, headers={'Origin':'http://testserver'}).status_code, 200)
        for url in ('/', '/static/chat.js', '/static/style.css', '/favicon.ico', '/api/persona', '/guide'):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn("default-src 'self'", response.headers['content-security-policy'])
        self.assertEqual(self.client.get('/.env').status_code, 404)

    def test_output_privacy_and_truncation_are_not_saved(self):
        self.generate.return_value = SimpleNamespace(text='Email test@example.com', usage_metadata=None)
        self.assertEqual(self.ask().status_code, 502)
        self.generate.return_value = SimpleNamespace(text='Cut off', candidates=[SimpleNamespace(finish_reason='MAX_TOKENS')])
        self.assertEqual(self.ask().status_code, 502)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM messages').fetchone()[0], 0)
        self.assertEqual(main.in_flight, set())

    def test_bot_can_introduce_itself(self):
        self.generate.return_value = SimpleNamespace(text='My name is Pawli. I help with adoption.', usage_metadata=None)
        self.assertEqual(self.ask('Who are you?').status_code, 200)

    def test_bad_persona_configuration_is_handled_before_provider(self):
        with patch('main.persona', side_effect=ValueError('invalid')):
            self.assertEqual(self.ask().status_code, 503)
        self.generate.assert_not_called()

    def test_sql_in_message_remains_text(self):
        text = "What does '); DROP TABLE messages; -- mean?"
        storage.save_exchange('sql-test', text, 'That is outside my scope.', 1, 1, '2026-10-25T00:00:00Z', self.db)
        self.assertEqual(storage.read_messages('sql-test', db_path=self.db)[0]['content'], text)

    def test_logging_rolls_back_whole_exchange(self):
        with self.assertRaises(sqlite3.IntegrityError):
            storage.save_exchange('rollback', 'Question', 'Answer', -1, 1, '2026-10-25T00:00:00Z', self.db)
        self.assertEqual(storage.read_messages('rollback', db_path=self.db), [])


if __name__ == '__main__':
    unittest.main()
