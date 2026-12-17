# PawConnect — Phase 2 (Offline Rule-Based AI Chatbot)

**Course:** Artificial Intelligence (`BCS515B`), Semester V  
**Domain:** Fictional Dog and Cat Adoption & Basic-Care Shelter Guide (`Pawli`)  
**Mode:** 100% Offline, Knowledge-Based Logical Agent (No OpenAI, Gemini, Claude, Groq, or Local LLMs)

---

## 1. What PawConnect Phase 2 Is

Phase 2 rebuilds PawConnect's Phase 1 chatbot without any generative AI API. Instead of sending user messages to Google Gemini or OpenAI, Phase 2 answers questions deterministically using:

1. **Intent Recognition** (`intent_recognition.py`) — Regex guards, synonym normalization, and pure-Python TF-IDF + cosine similarity.
2. **Knowledge Base** (`data/knowledge.json`, `knowledge_base.py`) — Structured first-order predicate facts converted from Phase 1's `knowledge.md` without fabricating pet records or shelter policies.
3. **Rules & Inference Engine** (`rules.py`, `inference_engine.py`) — Horn-style rules with variables (`?x`, `?pet`, `?age`) plus student-implemented `unify()`, `forward_chain()`, and `backward_chain()`.
4. **Dialogue Management** (`dialogue_manager.py`) — Session history, pronoun follow-up resolution (`"How old is she?"`), and missing-information follow-up questions. Follow-ups understand natural replies (`"we rent but the landlord said ok"`, `"y"`, `"not sure"`), read several answers from one sentence, show progress (`Question 2 of 5`), explain `"why do you ask?"`, re-ask when a reply is unclear, and stop on `"stop"`. A **recommendation dialogue** (`"Which pet suits me?"`) asks dog/cat → calm/playful → size (size only when it still narrows the choice) and proves the answer with backward chaining.
5. **Explanation Facility** (`explanation.py`, `proof_tree.py`) — Per-turn `ReasoningTrace` so `"Why?"` explains the actual intent, facts, rules, substitutions, and conclusion.

All original Phase 1 files in `PawConnect/` remain completely untouched.

---

## 2. Project Architecture

```text
PawConnect/
├── (Phase 1 files preserved untouched)
└── phase2/
    ├── app.py                     # FastAPI offline web server + SQLite/privacy integration
    ├── chatbot.py                 # Central orchestrator
    ├── intent_recognition.py      # Offline TF-IDF + cosine similarity + regex recognizer
    ├── knowledge_base.py          # Predicate-fact loader and query helpers
    ├── rules.py                   # Rule dataclass, 3 starter rules, 22 domain rules (R01-R22)
    ├── inference_engine.py        # Student-implemented unify(), forward_chain(), backward_chain()
    ├── dialogue_manager.py        # Session memory, pronoun context, follow-up slot filling
    ├── explanation.py             # ReasoningTrace and "Why?" formatter
    ├── proof_tree.py              # Forward/backward ASCII proof tree & CNF clause helper
    ├── privacy.py                 # Offline personal-detail screening
    ├── storage.py                 # Offline SQLite log (phase2/pawconnect_phase2.db)
    ├── serve_offline.py           # Same web app using only the Python standard library (no pip)
    ├── cli.py                     # Chat with Pawli in the terminal
    ├── data/
    │   └── knowledge.json         # 209 predicate facts + cited care guidance
    ├── static/                    # Preserved PawConnect UI with offline & "Why?" support
    │   ├── index.html
    │   ├── style.css
    │   ├── chat.js
    │   └── favicon.svg
    ├── tests/
    │   ├── test_chatbot.py            # 12 offline end-to-end & web API tests
    │   ├── test_inference_student.py  # 12 unit tests for unify, forward_chain, backward_chain
    │   ├── test_followups.py          # 20 tests: follow-up questions, recommendation, small talk
    │   ├── test_all_rules.py          # 6 tests: every rule R01-R22 proves its head and is used by the bot
    │   ├── test_scope_fixes.py        # 4 off-topic / unknown-name / personality regression tests
    │   └── compare_phase1_phase2.py   # 10-query comparison runner
    ├── requirements.txt           # fastapi, uvicorn, pydantic (zero AI SDKs)
    └── README.md
```

---

## 3. Core Inference Engine & Domain Rules Status

Per the assignment rules (`Section 4` & `Section 7`), the three inference algorithms and domain rules in Phase 2 are implemented without any external solver (`Prolog`/`pyDatalog`) or AI API:

1. **Inference Engine in `phase2/inference_engine.py` (Implemented & Verified):**
   - `unify(x, y, subst=None)` — Robinson unification with occurs check and non-mutating bindings.
   - `forward_chain(facts, rules, goal=None, max_iterations=100)` — Data-driven forward chaining with `standardize_apart()` and fixpoint/goal detection.
   - `backward_chain(goal, facts, rules, subst=None, visited=None)` — Goal-driven recursive AND-OR search with cycle protection and missing-predicate tracking.

2. **Domain Rules in `phase2/rules.py` (Complete — 22 Student Rules + 3 Starter Rules):**
   - `STUDENT_DOMAIN_RULES` contains **22 PawConnect rules (`R01`–`R22`)** covering Pet Availability (`R01`–`R05`), Adoption Eligibility (`R06`–`R10`), Vaccination & Health (`R11`–`R14`), Adoption Application (`R15`–`R17`), Pet Care & Recommendation (`R18`–`R20`), and the Recommendation Dialogue (`R21`–`R22`):
     - `R21`: `personality(?pet, ?trait) ∧ temperament(?trait, ?level) ⇒ pet_energy(?pet, ?level)`
     - `R22`: `pet(?pet, ?species) ∧ pet_energy(?pet, ?level) ∧ size(?pet, ?size) ⇒ matches_preferences(?pet, ?species, ?level, ?size)`
     - **Every rule is used by the chatbot.** Rules whose facts the guide leaves unspecified (`R01`, `R02`, `R05`, `R11`–`R13`, `R15`–`R17`) are still run by backward chaining; the failed proof is shown in "Why?" as evidence that no answer was invented (e.g. "Is Buddy vaccinated?" → `R11` NOT proved: no `vaccination_status(Buddy, ?)` fact). A failed readiness condition is recorded as `failed_requirement(user, …)`, so `R10` proves `not_currently_eligible(user)`. `tests/test_all_rules.py` checks every rule both ways: with hypothetical test-only facts it fires, and with the real knowledge base it is not wrongly proved.
     - Example: "calm cat" proves `matches_preferences(?pet, cat, calm, ?size)` with `{?pet/Luna, ?size/small}` and `{?pet/Cleo, ?size/medium}`. "Either" leaves that argument as a variable.
   - Validate all rules at any time with:
     ```powershell
     python PawConnect\phase2\rules.py
     ```

---

## 4. Knowledge Base & Intent Recognition

### Knowledge Base (`phase2/data/knowledge.json`)
- Contains **209 facts** in tuple form:
  - Pet profiles: `('pet', 'Buddy', 'dog')`, `('age', 'Buddy', 2)`, `('size', 'Buddy', 'medium')`, `('personality', 'Buddy', 'playful')`, etc.
  - Explicitly unspecified attributes: `('unspecified', 'Buddy', 'breed')`, `('unspecified', 'Buddy', 'vaccination_status')`, `('unspecified', 'Buddy', 'real_availability')`, `('shelter_info_unspecified', 'adoption_fee')`, etc.
  - Policies & stages: `('policy', 'minimum_applicant_age', 18)`, `('adoption_stage', 1, 'read_profiles')`, `('readiness_factor', ...)`, `('care_requirement', ...)`.
  - Temperament groups (11 facts): `('temperament', 'quiet', 'calm')`, `('temperament', 'playful', 'active')`, … They group the traits already recorded for each pet as calm or active, so the bot can ask one simple question. No new pet facts were invented.

### Intent Recognition (`phase2/intent_recognition.py`)
Recognizes 20 PawConnect intents (`pet_availability`, `pet_adoption`, `dog_adoption`, `cat_adoption`, `pet_breeds`, `pet_age`, `pet_vaccination`, `pet_health`, `adoption_eligibility`, `adoption_requirements`, `adoption_process`, `adoption_status`, `pet_care`, `pet_feeding`, `pet_grooming`, `pet_registration`, `contact_information`, `greeting`, `why_explanation`, and `unknown_or_unsupported`) using pure-Python TF-IDF + cosine similarity, synonym normalization, and regex patterns. Two regex-detected intents were added: `pet_recommendation` ("Which pet suits me?", "What pet should I get?") and `small_talk` ("thanks", "bye", "help").

---

## 5. How to Run (Completely Offline)

### A. Install minimal web server dependencies (one-time setup)
From `PawConnect\phase2`:
```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### B. Start the Phase 2 web server (works with Wi-Fi / internet turned OFF)
```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --reload
```
Open **http://127.0.0.1:8000/** in your browser.

### C. No pip packages? Use the standard-library server
If FastAPI/Uvicorn cannot be installed (for example, on a demo laptop with no internet), run the same page and API with plain Python:
```powershell
python serve_offline.py
```
Then open **http://127.0.0.1:8000/**. It uses the same chatbot, SQLite log, privacy checks and security headers.

### D. Chat in the terminal
```powershell
python cli.py
```
Type `trace` after an answer to print the full reasoning trace, and `quit` to exit. Terminal chats are not saved.

### Conversations to try
- **Which pet suits me?** → Cat → Calm → Luna and Cleo (then **Why?** shows `R21`, `R22` and `{?pet/Luna}`)
- **I'm 21 and my landlord allows pets, can I adopt Luna?** → it notes two answers and starts at *Question 3 of 5*
- **Am I eligible?** → `yes` → `no, my roommates are against it` → stops early and names the missing condition
- **Am I eligible?** → … → `not sure` → it refuses to guess and lists what is still unconfirmed
- During any check: **why do you ask?** (names the rule), **stop** (cancels)
- **Is Buddy good with kids?** → compatibility is not recorded (no made-up answer)

---

## 6. How to Test

### 1. Run the Phase 2 Chatbot Integration Suite (zero external dependencies)
```powershell
python PawConnect\phase2\tests\test_chatbot.py
```
Covers all 10 required test categories plus offline/zero-AI-import verification.

Follow-up, recommendation and small-talk tests:
```powershell
python PawConnect\phase2\tests\test_followups.py
```

### 2. Run Your Inference Engine Unit Tests (after filling in the 3 TODO functions)
```powershell
python PawConnect\phase2\tests\test_inference_student.py
```

### 3. Run the 10-Query Comparison Runner
Offline Phase 2 only:
```powershell
python PawConnect\phase2\tests\compare_phase1_phase2.py
```
Side-by-side against a running Phase 1 server:
```powershell
python PawConnect\phase2\tests\compare_phase1_phase2.py --phase1-url http://127.0.0.1:8000
```

### 4. Generate Proof Trees for Your 3 Assignment Queries
Run `proof_tree.py` directly to print the verified forward chaining tree, backward chaining tree, and CNF clauses + negated query for these three domain queries:
```powershell
python PawConnect\phase2\proof_tree.py
```

1. **Query 1 (YES — multi-step eligibility):** `('eligible_for_adoption', 'user')` with age `20`, suitable living space, household agreement, ongoing budget, and pet permission (fires `R06`, `R07`, `R08`, `R09`).
2. **Query 2 (YES — variable substitution):** `('recommended_pet', '?pet', 'dog', 'relaxed')` (fires `R20` with substitution `{?pet: 'Max'}`).
3. **Query 3 (NO — failed condition / no empty clause):** `('eligible_for_adoption', 'user')` when `applicant_age` is `16` (`R06` fails `16 >= 18`, `R09` cannot fire, and resolution cannot reach the empty clause).

---

## 7. Final Submission Checklist (GitHub + PDF Report)

- [x] Implement `unify()`, `forward_chain()`, and `backward_chain()` in `phase2/inference_engine.py`
- [x] Pass all tests in `python PawConnect\phase2\tests\test_inference_student.py` (`12/12`) and `python PawConnect\phase2\tests\test_chatbot.py` (`12/12`)
- [ ] Run `python PawConnect\phase2\tests\compare_phase1_phase2.py` (and `--phase1-url` if Phase 1 is running) to fill in your 10-query Phase 1 vs. Phase 2 table
- [ ] Draw/format the Forward Chaining, Backward Chaining, and CNF Resolution proof trees for the 3 queries printed by `proof_tree.py`
- [ ] Write your half-page comparison answer, AI-use declaration, and both team members' names + USNs in your PDF report
- [ ] Initialize Git in `PawConnect/`, push to GitHub (with `phase2/` separate from Phase 1), and verify the repository link is accessible to faculty
