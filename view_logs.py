"""Read the local SQLite log without creating or changing a database."""
import argparse
from contextlib import closing
import sqlite3
from storage import DB_PATH

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--limit', type=int, default=10, help='Latest messages to display (1 to 100)')
args = parser.parse_args()
if not 1 <= args.limit <= 100:
    parser.error('--limit must be between 1 and 100')
if not DB_PATH.exists():
    parser.exit(1, 'No database yet. Start PawConnect first.\n')
with closing(sqlite3.connect(DB_PATH.as_uri() + '?mode=ro', uri=True)) as db:
    for table in ('sessions', 'messages'):
        print(f'{table.title()}: {db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]}')
    rows = db.execute('SELECT message_id,role,content,created_at,latency_ms,tokens_used FROM messages ORDER BY message_id DESC LIMIT ?', (args.limit,)).fetchall()
for number, role, content, stamp, latency, tokens in reversed(rows):
    print(f'\n#{number} | {role} | {stamp}')
    print(content)
    if role == 'assistant':
        print(f'Response: {latency} ms | Tokens: {tokens}')
