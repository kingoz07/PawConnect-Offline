"""Create a shareable ZIP from an explicit allowlist; never include live data."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED
import json
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'output'
OUT.mkdir(exist_ok=True)
archive=OUT/'PawConnect-submission.zip'
names=[
 '.env.example','.gitignore','README.md','main.py','persona.json','privacy.py',
 'retrieval.py','storage.py','knowledge.md','requirements.txt','test_set.csv',
 'view_logs.py','check_gemini.py','check_chat_request.py','check_client_reuse.py',
 'package_submission.py',
 'static/index.html','static/chat.js','static/style.css','static/favicon.svg',
 'tests/test_privacy.py','tests/test_application.py','tests/run_checks.py','tests/browser_checks.cjs',
 'docs/project-report.md','docs/demo-viva.md','docs/requirements.md','docs/evaluation.md','docs/build_pdfs.py',
 'docs/evidence/live-broad.json','docs/evidence/live-followup.json',
 'docs/evidence/http-and-simulations.json','docs/evidence/reviewed-cases.json',
 'docs/evidence/browser-results.json','docs/evidence/ui-1366.png','docs/evidence/ui-390.png',
 'output/pdf/PawConnect-project-report.pdf','output/pdf/PawConnect-knowledge-guide.pdf',
]
# Compare privately against the configured credential; do not print its value.
secret=dotenv_values(ROOT/'.env').get('GEMINI_API_KEY','').encode()
for name in names:
    item=ROOT/name
    assert item.is_file() and item.resolve().is_relative_to(ROOT.resolve()), f'Missing/invalid allowed file: {name}'
    assert item.name != '.env' and item.suffix not in ('.db','.sqlite','.sqlite3','.bak')
    if secret and secret in item.read_bytes():
        raise RuntimeError(f'Credential detected in {name}; packaging stopped.')
with ZipFile(archive,'w',ZIP_DEFLATED) as output:
    for name in names:
        output.write(ROOT/name,'PawConnect/'+name)
with ZipFile(archive) as check:
    assert check.testzip() is None
    assert len(check.namelist())==len(names)
manifest={'archive':archive.name,'files':len(names),'bytes':archive.stat().st_size,
 'sha256':sha256(archive.read_bytes()).hexdigest(),
 'checks':['explicit allowlist','configured credential absent from included bytes','no .env/live DB/backups/virtual environment','ZIP integrity verified'],
 'note':'Do not add your .env or local database when sharing this archive.'}
(OUT/'submission-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
print(json.dumps(manifest,indent=2))
