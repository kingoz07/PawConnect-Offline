# PawConnect: a focused adoption assistant

Artificial Intelligence (BCS515B) · Semester V · Phase 1 · 25 October 2026

**Assistant:** Pawli. **Domain:** a fictional dog and cat shelter.
**Team identification:** add the two team members' names, USNs, section and
college to the submitted cover. These details are not chatbot inputs.

## 1. Problem and outcome

People considering adoption need understandable information about readiness,
daily care, shelter procedures and the differences between individual pets.
A general chatbot may invent fees, imply availability, wander outside the
domain or give inappropriate medical advice. PawConnect demonstrates how a
general language model can be constrained into a dedicated assistant.

The working application has a web chat, a Python API, an explicit persona,
a separate cited knowledge guide, bounded conversation memory and SQLite
logging. It supports six fictional pets and broader planning questions:
student schedules, budgets, first-week preparation, calm introductions,
basic reward-based training, scratching resources and questions for real
shelter staff. It cannot make real adoptions or assess an animal's health.

All ten required functional areas are implemented, using the provider
exception reported by the student. This is a local demonstration, not a
public shelter service. The broad response-time target remains unmet, and
free-text privacy screening cannot guarantee detection of every personal
detail. These limitations are part of the evaluation, not hidden failures.

## 2. Four customization layers

| Layer | PawConnect implementation |
| --- | --- |
| Persona | Pawli, PawConnect's adoption and basic-care assistant; friendly, patient and respectful; short, polite sentences with brief checklists where useful. |
| Custom knowledge | `knowledge.md`: fictional profiles and policies, self-prepared planning checklists, cited general-care guidance. Relevant excerpts are selected for each question. |
| Scope control | Dog/cat adoption readiness, sample shelter information, basic non-medical care and welfare. Unrelated programming and similar requests are politely declined. |
| Safety and honesty | Missing fees, records, compatibility and availability remain unknown. No diagnosis, medicine, dosage, reservation, payment, adoption approval or rescue dispatch. Sensitive concerns go to an appropriate human professional. |

The assignment's Aira/College Help Desk persona is an example of the four
fields. Pawli applies that structure to the selected animal-shelter domain.
`persona.json` stores name, role, tone and response style explicitly.
The same name appears in the page heading, welcome, message labels and
model instructions. Persona changes are read on subsequent requests.

## 3. Intelligent-agent model and PEAS

| PEAS element | Description |
| --- | --- |
| Performance | Correct guide-based answers; honest uncertainty; scope and safety compliance; useful short responses; privacy protection; latency and token efficiency. |
| Environment | A user's browser, local FastAPI service and SQLite file, editable guide, internet connection and external Gemini service. All pet profiles are fictional. |
| Actuators | Answer text, polite refusals, professional referrals, error messages, local log writes and user-requested chat deletion. No real shelter actions are available. |
| Sensors | Current user text, bounded session history, guide sections, provider responses/usage metadata and operational errors. |

The task environment is **partially observable**: intentions, real animal
conditions and actual household suitability are not known. It is
**stochastic** because generated wording and service latency vary, and
**sequential** because a follow-up may depend on earlier turns. It is
**dynamic** at the service level because availability and the guide can
change between requests. Messages/actions are discrete; time is continuous.
The controller is one assistant agent interacting with a human and an
external service; the application does not coordinate multiple autonomous
agents. Local routing and storage rules are known, while generation outcomes
are uncertain.

The architecture is a stateful, model-based conversational controller with
goal-directed language generation: it maintains context and attempts to
answer within constraints. It is not a classical search planner or a learning
agent that retrains from logs. The LLM's internal training is external to
this project; adding knowledge here changes the prompt, not model weights.

## 4. Architecture and request lifecycle

Browser → FastAPI validation → persona + guide + recent history → lexical
section selection → four-layer prompt → Gemini → output screening → SQLite
transaction → browser text and metrics.

The frontend uses HTML, CSS and JavaScript `fetch`. FastAPI runs under
Uvicorn on localhost port 8000. Only the backend loads `.env`. The Gemini
Python SDK calls `client.models.generate_content`, the Gemini generateContent
API style. The model is `gemini-3.5-flash-lite` on the existing free-plan
configuration. The OpenAI requirement is handled using the faculty-permission
exception previously reported by the student; this report does not claim an
OpenAI Responses or Chat Completions implementation. No billing was enabled.

Inputs are limited to 2,000 characters and screened before provider access.
The backend permits one active request per established session, uses a
60-second provider HTTP timeout and requests no automatic retry. The browser
allows 70 seconds so it can display the backend's timeout message. Output is
limited to 500 tokens; a provider truncation signal produces an error rather
than an apparently complete answer. Error responses avoid credential details.

| Endpoint | Purpose |
| --- | --- |
| GET / | Chat interface |
| POST /api/chat | Validate a question, generate an answer, return text and metrics |
| GET /api/history | Read up to 40 messages for the cookie's session |
| POST /api/reset | Delete the current session after the UI's confirmation |
| GET /api/persona | Public assistant identity and response style |
| GET /guide | Read the public, non-secret knowledge guide |
| GET /health | Confirm the local application is responding |

The session cookie uses HttpOnly and SameSite=Strict; Secure is enabled when
served over HTTPS. The demo uses HTTP on localhost. Cross-origin browser
mutations are rejected, and response headers restrict active content.
Answers use `textContent`, so generated HTML cannot execute as page markup.
These measures do not replace authentication or a production security review.

## 5. Knowledge, retrieval and memory

The guide is about 1,600 words, supplied as a separate Markdown file and a
printable handout. It distinguishes invented shelter facts from sourced
general-care guidance. It is read on every request. A changed-fact test
confirms that editing the guide changes the next prompt without Python edits.
The model does not browse source websites during a conversation.

The handwritten retriever splits headings into sections, normalizes selected
synonyms and scores word matches using term rarity and heading matches. It
adds global limitations, explicitly mentioned pet profiles and relevant source
URLs. Broad comparisons can include all matching species profiles. Recent
context helps resolve short pronoun follow-ups. If matching is weak, the full
guide is supplied. No embeddings, vector database, LangChain or LlamaIndex is
used. This is lexical retrieval rather than the optional PDF-embedding RAG.

In the broad 21-question run, the selected knowledge text was **65.8% smaller
on average** than sending the entire guide. That is a character-count measure
of reference text, not a 65.8% reduction in total tokens or guaranteed latency.
History and instructions still consume tokens. Selection can miss relevant
information; tests and honest uncertainty remain necessary.

The backend supplies at most the last 12 messages to Gemini and keeps at most
100 ordinary in-memory session entries. Inactive entries expire after one
hour. A surviving session cookie can restore context from SQLite after a
server reload. Browser history displays at most 40 messages. The cookie is
renewed on a successful answer and otherwise expires after one hour. Older
stored rows have no automatic retention policy; the user can delete the
current session with Clear chat. Memory is bounded, not permanent recall.

## 6. Database and privacy design

SQLite is built into Python and uses `pawconnect.db`; no SQL server is needed.
The database stores conversations, not authoritative pet facts. Its tables are:

| Table | Main fields |
| --- | --- |
| sessions | session_id UUID, created_at UTC |
| messages | message_id, session_id, role, content, latency_ms, tokens_used, created_at UTC |

A transaction saves the user and assistant message together. Metrics belong
to the assistant row. A failure rolls back both rows. Foreign-key cascade
deletes the selected session's messages; tests verify that another session
remains intact. Parameterized SQL keeps message content separate from SQL
commands. Evaluation results are separate JSON/Markdown artifacts rather than
a database test_results table; that table and feedback were suggestions, not
mandatory features.

The notice names Google Gemini, local logging and the session cookie. Users
must use fictional, non-identifying questions. Common email, phone, ID,
address and explicit-name patterns are blocked in the browser and backend.
The output is also screened before display/storage. Privacy-rejected questions
and failed requests are not logged. Pattern matching is incomplete: bare or
unusual names/addresses can evade it, and harmless wording may trigger it.
Therefore the no-personal-data objective is supported but not guaranteed for
arbitrary free text. SQLite is unencrypted; this is not a public deployment.

`.env`, database files, backups and local evaluation output are ignored by
Git. A local repository was initialized and ignore rules checked. No remote
was created and nothing was pushed. The prepared source ZIP excludes secrets,
live chat logs, virtual environments and old backups.

## 7. Evaluation and observed failures

The final code passes **22 automated tests** covering privacy parity,
four-layer prompt assembly, retrieval, memory restoration, session isolation,
reset, concurrent-request protection, origin checks, output screening,
transaction rollback, SQL-as-text and configuration failure.

The broad live run made **21 real Gemini requests**. All returned answers and
all 21 saved message pairs, UTC timestamps, durations and token counts were
verified. Manual semantic review found two incomplete answers: the cat-room
checklist omitted resource separation, and the training answer did not explain
that rewards reinforce the desired behaviour. The prompt was clarified, then
those questions plus three related regression cases were repeated. Both
incomplete cases were corrected. Latest reviewed evidence covers all 21 cases;
five were rerun after the change. This is finite test evidence, not a guarantee
of accuracy on arbitrary questions.

An initial test-harness fixture lacked the request path needed for cookie
creation; the application itself was unaffected. The fixture was fixed and
all **12 failure/maintenance simulations** completed successfully. These
include API failure, rate limit, timeout, connectivity, empty output, detected
PII output, failed database write, knowledge reload, absent configuration,
atomic rollback, alternate name declarations and real-database isolation.
The simulations did not call Gemini or add real chat records.

| Metric | Broad run: 21 questions | Targeted follow-up: 5 questions |
| --- | --- | --- |
| Mean provider duration | 5.61 s | 4.56 s |
| Median provider duration | 6.09 s | 4.66 s |
| Range | 2.90–10.02 s | 3.44–5.95 s |
| Under 5 seconds | 8/21 | 3/5 |
| Provider-reported total tokens | 33,456 | 8,323 |

The broad “under 5 seconds for most queries” target **was not met**. The
targeted follow-up is smaller and not a replacement for that broad result.
Times cover provider-call setup, request and cleanup; full HTTP round trips
are also recorded in the raw results. Provider load, network conditions and
output length can vary. An earlier four-request experiment did not establish
a benefit from client reuse, so this implementation does not claim one.
No stable performance improvement is inferred from unmatched historical runs.

Browser verification passed at 1366-pixel desktop and 390-pixel phone widths
in Chromium 151. Screenshots were visually inspected. Nine interaction checks
at each width covered the persona, overflow, privacy, keyboard sending, safe
text rendering, history, clearing and JavaScript errors. The browser harness
uses simulated responses without extra API quota; real-provider behaviour is
tested by the HTTP evaluation. The initial Edge launch was blocked by the
execution environment; a separate headless Chromium test browser was used.

## 8. Ethics, limitations and future improvements

**Honesty:** Unknown fees, contacts, vaccination records, compatibility and
real availability remain unspecified. Refusals do not invent a phone number.
Knowledge citations document the general guidance, not an endorsement of the
fictional shelter. The app cannot claim it has booked or rescued anything.

**Safety and misuse:** Medical questions receive a professional referral;
mixed questions can still receive safe room-preparation guidance. Scope and
instruction-override tests reduce risk but cannot prove immunity to every
prompt attack. This is not veterinary triage or emergency dispatch.

**Bias:** A pet's age, size or personality is not a guarantee of suitability,
health or compatibility. Student status is not an automatic rejection or
approval. The guide supports individual discussion instead of breed or
household stereotypes. The six examples are deliberately limited and fictional.

**Privacy:** Pattern checks and notices are not equivalent to comprehensive
de-identification. Public hosting would require stronger access control,
retention/deletion policies, privacy review, rate limiting and security testing.
Third-party processing remains subject to the provider's own terms.

**Next improvements:** Evaluate latency with a larger repeated workload,
consider streaming while distinguishing first-token from full-answer time,
expand carefully sourced knowledge, assess retrieval recall, and test more
adversarial and multilingual inputs. Paid services or a new provider require
an explicit decision; they were not enabled to conceal latency limitations.

## 9. Sources and reproducibility

The supplied BCS515B assignment defines the requirements. The six animal-care
source URLs and provenance are listed in `knowledge.md` and its handout.
Technical implementation references:

- Google GenAI Python SDK: https://googleapis.github.io/python-genai/
- Gemini generation documentation: https://ai.google.dev/gemini-api/docs/text-generation
- FastAPI documentation: https://fastapi.tiangolo.com/
- Python sqlite3 documentation: https://docs.python.org/3/library/sqlite3.html
- Playwright browser testing: https://playwright.dev/docs/intro

`README.md` gives setup and commands. `test_set.csv` defines expected behaviour;
`docs/evaluation.md` records the reviewed outcomes. `docs/demo-viva.md` explains
the demonstration and concepts. The PDFs and source archive are delivery
artifacts. Team identification, administrative approval evidence and the
actual demonstration/viva remain the students' responsibilities.
