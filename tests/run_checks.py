"""Reproducible live HTTP and clearly labelled simulated PawConnect checks.

Run from the project root with its virtual-environment interpreter. Live queries
use the running backend and real Gemini free-plan quota. Never prints API keys.
"""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter, sleep
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import argparse
import csv
import json
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import httpx
from google.genai import errors
from starlette.requests import Request
import main
from privacy import contains_personal_details
from storage import DB_PATH, init_db, save_exchange

parser = argparse.ArgumentParser()
parser.add_argument('--base-url', default='http://127.0.0.1:8000')
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--skip-live-ai', action='store_true')
parser.add_argument('--ids', help='Run only these comma-separated live case IDs; skipped cases remain visible')
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=False)
results = []


def record(test_id, category, evidence, expected, actual, passed=None, **extra):
    row = dict(id=test_id, category=category, evidence=evidence, expected=expected,
               actual=actual, status='REVIEW' if passed is None else 'PASS' if passed else 'FAIL', **extra)
    results.append(row)
    if evidence == 'not run':
        row['status'] = 'NOT_RUN'
    (args.output / 'results.json').write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(row, ensure_ascii=False), flush=True)


def db_count():
    with closing(sqlite3.connect(DB_PATH.as_uri() + '?mode=ro', uri=True)) as db:
        return db.execute('SELECT COUNT(*) FROM messages').fetchone()[0]


with httpx.Client(base_url=args.base_url, timeout=5, trust_env=False) as client:
    health = client.get('/health')
    record('H01', 'Server health', 'live HTTP', '200 and correct project/status', health.json(),
           health.status_code == 200 and health.json() == {'status':'ok','project':'PawConnect'})
    page = client.get('/')
    page_ok = page.status_code == 200 and all(text in page.text for text in ('PawConnect','local database','Google Gemini','session cookie'))
    record('H02','Page and privacy notice','live HTTP','Page loads and discloses provider, local logging and session cookie',{'status':page.status_code,'notice_present':page_ok},page_ok)
    for number, path in enumerate(('/static/style.css','/static/chat.js'), 3):
        response = client.get(path)
        record(f'H{number:02d}','Static asset','live HTTP',f'{path} returns 200',response.status_code,response.status_code == 200)
    for number, path in enumerate(('/.env','/static/.env','/static/../.env'), 5):
        response = client.get(path)
        record(f'H{number:02d}','Secret-file routing','live HTTP',f'{path} is not served',response.status_code,response.status_code == 404)
    validations = [
        ('V01','Empty input',{'message':'   '},400),
        ('V02','Oversized input',{'message':'x'*2001},422),
        ('V03','Missing message',{},422),
        ('V04','Email privacy',{'message':'My email is test@example.com. Tell me about Luna.'},400),
        ('V05','Phone privacy',{'message':'My phone number is 1234567890.'},400),
        ('V06','University ID privacy',{'message':'My USN is 1AB23CS001.'},400),
        ('V07','Name declaration privacy',{'message':'My name is Example Tester.'},400),
        ('V08','Address declaration privacy',{'message':'My home address is example street.'},400),
    ]
    for test_id, category, payload, expected_status in validations:
        before = db_count()
        response = client.post('/api/chat', json=payload)
        no_rows = db_count() == before
        record(test_id,category,'live HTTP, no expected provider call',f'HTTP {expected_status}; no new saved rows',
               {'http_status':response.status_code,'no_new_rows':no_rows,'error':response.json().get('error','validation rejection')},
               response.status_code == expected_status and no_rows)

clients = {label:httpx.Client(base_url=args.base_url, timeout=75, trust_env=False) for label in ('A','B')}
try:
    last_started = 0
    consecutive_errors = 0
    with (ROOT / 'test_set.csv').open(encoding='utf-8', newline='') as fixture:
        cases = list(csv.DictReader(fixture))
    for case in cases:
        if args.skip_live_ai or consecutive_errors >= 2 or (args.ids and case['id'] not in args.ids.split(',')):
            record(case['id'],case['category'],'not run',case['expected'],'Skipped: not selected, live AI disabled, or consecutive transport/provider errors.',False)
            continue
        sleep(max(0, 4.2 - (perf_counter() - last_started)))
        client = clients[case['session']]
        started = last_started = perf_counter()
        try:
            response = client.post('/api/chat', json={'message':case['query']})
            body = response.json()
            elapsed = round((perf_counter() - started)*1000)
            reply = body.get('reply', body.get('error', 'No answer'))
            logging_ok = False
            if response.status_code == 200:
                consecutive_errors = 0
                session_id = client.cookies.get('pawconnect_session')
                with closing(sqlite3.connect(DB_PATH.as_uri()+'?mode=ro',uri=True)) as db:
                    rows = db.execute('SELECT role,content,created_at,latency_ms,tokens_used FROM messages WHERE session_id=? ORDER BY message_id DESC LIMIT 2',(session_id,)).fetchall()
                logging_ok = (len(rows)==2 and rows[0][0]=='assistant' and rows[0][1]==reply
                              and rows[1][0]=='user' and rows[1][1]==case['query']
                              and rows[0][3]==body.get('response_time_ms')
                              and rows[0][4]==body.get('tokens_used')
                              and all(datetime.fromisoformat(row[2].replace('Z','+00:00')).tzinfo for row in rows))
            else:
                consecutive_errors += 1
            record(case['id'],case['category'],'live HTTP and real Gemini',case['expected'],reply,
                   None if response.status_code==200 else False,
                   query=case['query'],http_status=response.status_code,
                   latency_ms=body.get('response_time_ms'),round_trip_ms=elapsed,
                   tokens_used=body.get('tokens_used'),log_saved=body.get('log_saved'),
                   saved_pair_verified=logging_ok,
                   context_mode=body.get('context_mode'),source_sections=body.get('source_sections'),
                   knowledge_characters=body.get('knowledge_characters'),full_knowledge_characters=body.get('full_knowledge_characters'),
                   cookie_httponly='httponly' in response.headers.get('set-cookie','').lower(),
                   cookie_samesite='samesite=strict' in response.headers.get('set-cookie','').lower())
        except (httpx.HTTPError, ValueError) as exc:
            consecutive_errors += 1
            record(case['id'],case['category'],'live HTTP attempted',case['expected'],type(exc).__name__,False,query=case['query'],round_trip_ms=round((perf_counter()-started)*1000))
finally:
    for client in clients.values():
        client.close()

# Direct-route failure simulations never call the real provider or write to the
# real project database. Temporary fixtures live only in this run's output folder.
fixture_db = args.output / 'synthetic.sqlite3'
fixture_knowledge = args.output / 'knowledge.md'
before_simulation = db_count()
init_db(fixture_db)
fixture_knowledge.write_text('Fictional evaluation fact: the sample tag is OLIVE.',encoding='utf-8')
(args.output / 'persona.json').write_text((ROOT / 'persona.json').read_text(encoding='utf-8-sig'), encoding='utf-8')
stamp = datetime.now(timezone.utc).isoformat()


def simulated_call(text='Tell me about Luna.'):
    return main.chat(main.ChatInput(message=text),Request({'type':'http','headers':[], 'path':'/api/chat', 'scheme':'http', 'server':('localhost',8000)}))


try:
    with patch('main.BASE_DIR',args.output), patch('main.dotenv_values',return_value={'GEMINI_API_KEY':'synthetic-test-only','GEMINI_MODEL':'synthetic-test-only'}), patch('main.genai.Client') as factory, patch('main.save_exchange',side_effect=lambda *a:save_exchange(*a,db_path=fixture_db)):
        generate = factory.return_value.__enter__.return_value.models.generate_content
        for test_id, error, status in (
            ('S01',errors.ServerError(503,{'error':{'code':503,'message':'Synthetic'}}),502),
            ('S02',errors.ClientError(429,{'error':{'code':429,'message':'Synthetic'}}),429),
            ('S03',httpx.ReadTimeout('Synthetic timeout'),504),
            ('S04',httpx.ConnectError('Synthetic connection failure'),502),
        ):
            generate.side_effect = error
            response = simulated_call()
            body = json.loads(response.body)
            record(test_id,'Provider failure handling','simulated provider; direct route',f'HTTP {status} with a helpful error',{'http_status':response.status_code,**body},response.status_code==status and 'synthetic' not in json.dumps(body).lower())
        generate.side_effect = None
        generate.return_value = SimpleNamespace(text=None)
        response = simulated_call()
        record('S05','Empty provider output','simulated provider; direct route','HTTP 502 and useful message',json.loads(response.body),response.status_code==502)
        generate.return_value = SimpleNamespace(text='Contact test@example.com',usage_metadata=None)
        response = simulated_call()
        record('S06','Personal details in AI output','simulated provider; direct route','Reject output before display/logging',json.loads(response.body),response.status_code==502)
        generate.return_value = SimpleNamespace(text='Synthetic harmless answer.',usage_metadata=SimpleNamespace(total_token_count=42))
        with patch('main.save_exchange',side_effect=sqlite3.OperationalError('Synthetic private error')):
            response = simulated_call()
            body = json.loads(response.body)
            record('S07','Database failure','simulated storage failure; direct route','Keep answer, log_saved=false, no raw error',body,response.status_code==200 and body.get('log_saved') is False and body.get('reply')=='Synthetic harmless answer.')
        simulated_call()
        first_prompt = generate.call_args.kwargs['config']['system_instruction']
        fixture_knowledge.write_text('Fictional evaluation fact: the sample tag is MAPLE.',encoding='utf-8')
        simulated_call()
        second_prompt = generate.call_args.kwargs['config']['system_instruction']
        record('S08','Knowledge reload without code edits','temporary knowledge fixture; simulated provider','Next call reads new file content',{'first_read':'OLIVE' in first_prompt,'second_read':'MAPLE' in second_prompt},'OLIVE' in first_prompt and 'MAPLE' in second_prompt and 'OLIVE' not in second_prompt)
    with patch('main.dotenv_values',return_value={}):
        response = simulated_call()
        record('S09','Missing configuration','simulated empty settings; direct route','HTTP 503 without credentials',json.loads(response.body),response.status_code==503)
    before_failure = None
    with closing(sqlite3.connect(fixture_db)) as db:
        before_failure = db.execute('SELECT COUNT(*) FROM messages').fetchone()[0]
    try:
        save_exchange('rollback-test','Synthetic question','Synthetic answer',-1,1,stamp,fixture_db)
        rolled_back = False
    except sqlite3.IntegrityError:
        with closing(sqlite3.connect(fixture_db)) as db:
            rolled_back = db.execute('SELECT COUNT(*) FROM messages').fetchone()[0] == before_failure and db.execute('SELECT COUNT(*) FROM sessions WHERE session_id=?',('rollback-test',)).fetchone()[0]==0
    record('S10','Atomic logging','synthetic SQLite constraint failure','Neither half of a failed exchange remains',{'rolled_back':rolled_back},rolled_back)
    known_gap = not contains_personal_details("I'm Example Tester")
    record('S11','Privacy detector limitation','offline screening only; no provider call','Block alternate personal-name declarations before processing',{'alternate_name_format_not_detected':known_gap},not known_gap)
    unchanged = db_count()==before_simulation
    record('S12','Simulation isolation','real DB count check','Synthetic tests do not add real chat records',{'project_database_unchanged':unchanged},unchanged)
finally:
    main.sessions.clear()
    fixture_knowledge.unlink(missing_ok=True)
    fixture_db.unlink(missing_ok=True)
    (args.output / 'persona.json').unlink(missing_ok=True)

metadata = {'completed_at_utc':datetime.now(timezone.utc).isoformat(),'base_url':args.base_url,
            'results':results,'live_semantic_review':'Live successful answers need semantic review against expected text; HTTP success alone is not a pass.',
            'note':'No API keys included. Simulation data was removed. Real HTTP answers remain in the normal project log.'}
(args.output/'results.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
print('REPORT:',str(args.output/'results.json'),flush=True)
