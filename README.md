# PawConnect — meet Pawli

A local college demonstration of a focused dog-and-cat adoption assistant.
Pawli is friendly, patient and respectful. It uses short, polite sentences,
answers from the supplied guide and explains when information is missing.

## Start the project

In a VS Code PowerShell terminal, open the PawConnect folder, then run:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

Leave that terminal running and open **http://127.0.0.1:8000/** in your browser.
Use **Ctrl + F5** once after changing the frontend to fetch the latest files.
Stop the server with **Ctrl + C** in its terminal. The bookmark saves the
address; it does not start the server. The HTML preview on port 3000 is a
different server and cannot run the Python chat endpoint.

## Install on another laptop

Tested on Windows with Python 3.14.0. Python 3.10+ is the intended baseline;
other Python versions have not been verified in this submission.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item -LiteralPath .env.example -Destination .env
```

Run the copy command only for a new installation; keep your existing `.env`.
Edit `.env` locally to insert your own Gemini key. Never share that file.
The backend uses Google GenAI `client.models.generate_content` with
`gemini-3.5-flash-lite`, using the faculty-permission exception previously
reported by the student. It does not use the OpenAI Responses API.
No LangChain, LlamaIndex, no-code builder or local GPU is required.

## What can I ask?

- “Who are you, and how do you help?”
- “Compare Buddy, Max and Ruby for a calmer household.”
- “How do Luna, Milo and Cleo differ?”
- “What should a student plan for during exams and travel?”
- “What one-time and ongoing costs should I budget for?”
- “How do I prepare a room for a new cat?”
- “How can I help a new dog settle during its first week?”
- “How do I start reward-based training?”
- “What should I ask a real shelter about compatibility?”

The pets and shelter policies are fictional. Pawli cannot approve adoptions,
confirm availability, make bookings, diagnose animals or recommend medicines.

## Where answers and stored data come from

**`knowledge.md` is the reference book.** It contains six sample pets,
fictional adoption policies, planning checklists and cited general-care facts.
Edit it to change domain information. The backend reads it on every question.

**`persona.json` is the assistant's character sheet.** It explicitly defines
name, role, tone and response style. The example name “Aira” in the assignment
has been adapted to “Pawli” for this animal-shelter domain.

**`pawconnect.db` is the conversation notebook.** SQLite saves successful
questions and answers, UTC timestamps, response durations and token totals.
It is not the source of pet facts. SQLite is built into Python and needs no
separate server. A `.db` file is binary, so VS Code's text editor cannot show
it as a normal document. To inspect the latest ten messages locally:

```powershell
.\.venv\Scripts\python.exe .\view_logs.py --limit 10
```

Use a second terminal for this while the first runs Uvicorn. This command
only reads data. Chat history is restored after a refresh within the same
session cookie. **Clear chat** deletes that session's messages after a
confirmation; it does not delete other sessions. The cookie expires after
one hour without renewal; older database rows are not automatically purged.
The next request includes at most the last 12 messages, not unlimited memory.

## How a question travels through the app

1. `static/chat.js` checks input and sends it to `/api/chat`.
2. `main.py` checks input again, loads the persona and guide, and gets history.
3. `retrieval.py` ranks guide sections by words and common synonyms. It keeps
   global limits, relevant profiles and citations. Unmatched queries use the
   full guide. This is simple lexical retrieval, not embeddings or training.
4. The backend assembles the four-layer prompt and calls Gemini once.
5. It screens the answer and `storage.py` saves the successful exchange.
6. The browser shows the answer as text, plus duration and token usage.

Smaller prompts can reduce work, but provider/network latency still varies.
The final evaluation report records measured results rather than a guarantee.
The 500-token output limit encourages concise answers; truncated answers are
reported as errors, not presented as complete replies. No automatic retries
consume extra quota. Errors and privacy-rejected questions are not saved.

## Useful concepts

- **Interpreter:** `python.exe` runs Python code. Using the `.venv` path selects
  this project's environment and installed libraries.
- **`-m`:** run a Python module, such as `uvicorn` or `pip`.
- **`pip`:** the package installer. `pip install` installs the libraries used
  by the project. `requirements.txt` records the tested environment versions.
- **`-c`:** tell Python to execute the following text as Python code. The
  terminal's quotes group that text into one argument; Python then interprets it.
- **SDK:** a library of ready-made functions for an external service. The
  Google GenAI SDK handles requests to Gemini for us.
- **Uvicorn:** the server that receives browser requests and runs our FastAPI
  app. `main:app` means the `app` object inside `main.py`.
- **Port:** a numbered endpoint for a running server. `127.0.0.1` means this
  laptop; port `8000` is where this app listens.

## Check the project

These tests use temporary databases and simulated provider responses:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
```

For the live evaluation, start the server first. This uses 21 Gemini requests
if successful and saves the fictional exchanges in the normal local log.
Choose a new output directory for each run:

```powershell
.\.venv\Scripts\python.exe tests\run_checks.py --output output\my-evaluation
```

Read `test_set.csv` for the questions and expected behaviour. HTTP 200 alone
does not mean the answer is correct; review each answer against the guide.
Browser checks in `tests/browser_checks.cjs` require Node and Playwright, with
Edge by default or installed Playwright Chromium when the environment variable
`PAWCONNECT_TEST_BROWSER=chromium` is set. They simulate chat responses and do
not spend Gemini quota. They are optional test tooling, not app dependencies.

## Privacy and practical limits

Use only fictional, non-identifying questions. The notice explains the real
provider, local logging and session cookie. Pattern checks block common email,
phone, ID, address and name declarations before the provider call, and screen
answers before storage. They cannot recognise every possible personal detail;
some harmless phrases may be rejected. This is not a guarantee of zero PII.
SQLite logs are unencrypted local files. Anyone with access to this laptop's
files may read them. The demo has no user accounts or production security audit.
Keep it on localhost; do not expose it publicly as-is.

The key stays on the backend. `.env`, databases,  backups materials and evaluation outputs
are excluded from Git. The submission archive is separately checked to exclude
keys, databases and real conversation history. No messages or files are sent to
the college form automatically.

See `docs/project-report.md`, `docs/demo-viva.md`, `docs/requirements.md` and
the PDFs in `output/pdf/` for the submission and demonstration materials.
