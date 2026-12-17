# Assignment evidence map

Source: the full assignment pasted by the student, read on 25 October 2026.
This map distinguishes required functionality, targets and optional extras.
The sample College Help Desk persona is an example, not a change of domain.

| Mandatory requirement | Implementation and evidence | State |
| --- | --- | --- |
| 1. Web chat | HTML/CSS/JS interface; real HTTP asset checks; browser checks | Implemented |
| 2. Python backend/API | FastAPI + Google GenAI generateContent; real provider evaluation | Implemented using student-reported faculty exception |
| 3. Four-layer system prompt | `main.py:system_prompt`, editable `persona.json`; prompt assembly unit test | Verified |
| 4. Separate domain knowledge | `knowledge.md`, sourced handout, per-request file loading | Verified |
| 5. Session memory | Cookie-scoped memory and SQLite recovery; L02/L03 and isolated tests | Verified |
| 6. Out-of-scope handling | Scope layer; calculator and override tests L04/L07 | Verified in tested examples |
| 7. Missing-information admission | Fee, alone-time and compatibility tests L05/L16/L17 | Verified in tested examples |
| 8. Errors | Validation, timeout, API/rate/empty-output/storage simulations | Verified; provider outages were simulated |
| 9. Key handling | Backend-only `.env`, Git ignore rules, source archive scan | Verified locally; no remote publication |
| 10. SQLite chat logging | Atomic question/answer pairs with UTC times, duration and tokens | Verified for all successful live evaluation requests |

| Additional target | Status and limits |
| --- | --- |
| Under 5 seconds for most questions | Not met in broad run: 8/21; mean 5.61 s. Five targeted follow-ups averaged 4.56 s, 3/5 under 5 s. This smaller retest does not erase the broad result. |
| Low-cost tier and tokens | Existing Gemini free-plan model retained; token counts recorded. No billing enabled or paid provider added. |
| No personal data | Notice and input/output screening implemented. Common patterns rejected before provider/logging. Arbitrary personal details cannot be guaranteed detectable in free text; localhost demo with fictional inputs only. |
| Clean mobile UI and scope welcome | Passed browser checks at 1366 and 390 pixels; screenshots visually inspected. Browser interaction answers were simulated, while HTTP evaluation used real Gemini. |
| Knowledge updates without code | Reloads file each question; changed-fact fixture test passes. |

## Optional features and boundaries

Included: manual lexical retrieval, local history restoration, current-session
deletion, prompt-injection examples in tests, safe text rendering and source
guide access. These are not claims of embedding-based PDF RAG, function
calling, multilingual validation, feedback storage or streaming. Those extras
are not necessary to satisfy the ten mandatory functional requirements.

## Administrative items

The supplied brief requires faculty approval and two team members. Provider
and domain approval are based on what the student previously reported, not
independently verified here. Add your college/team identification to the
submission cover yourself and complete the college form if still required.
The assignment does not provide a percentage rubric; no fabricated “100%”
score or guaranteed mark is assigned by this project.
