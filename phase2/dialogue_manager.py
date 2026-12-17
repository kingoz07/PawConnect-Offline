"""Dialogue and session context manager for PawConnect Phase 2.

Maintains per-session conversation history, pronoun/entity retention,
collected user readiness facts, missing-information follow-up questions,
and the most recent ReasoningTrace for "Why?" explanations.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from threading import Lock
from time import monotonic
from typing import Any

from explanation import ReasoningTrace
from rules import Atom

FOLLOWUP_QUESTIONS: dict[str, str] = {
    "applicant_age": "Are you 18 or older? (You can also just type your age.)",
    "has_household_agreement": "Does everyone you live with agree to having a pet at home?",
    "has_pet_permission": "Are pets allowed where you live (for example, has your landlord or housing society said yes)?",
    "has_suitable_living_space": "Do you have a safe space for a pet and time every day to care for it?",
    "has_ongoing_budget": "Have you planned a budget for food, grooming, vet visits and backup care?",
}

# Why each question is asked: shown when the user replies "why do you ask?".
FOLLOWUP_REASONS: dict[str, str] = {
    "applicant_age": "Rule R06 compares your age with the sample policy's minimum age of 18.",
    "has_household_agreement": "Rule R08 needs household agreement as part of the care commitment.",
    "has_pet_permission": "Rule R09 needs permission to keep a pet where you live.",
    "has_suitable_living_space": "Rule R07 needs a suitable living space and daily care time.",
    "has_ongoing_budget": "Rule R08 needs an ongoing care budget as part of the care commitment.",
}

# Friendly names for slots, used instead of raw predicate names in replies.
SLOT_LABELS: dict[str, str] = {
    "applicant_age": "the minimum age of 18",
    "has_household_agreement": "agreement from everyone you live with",
    "has_pet_permission": "permission to keep a pet where you live",
    "has_suitable_living_space": "a suitable space and daily care time",
    "has_ongoing_budget": "an ongoing care budget",
}

ELIGIBILITY_SLOT_ORDER: tuple[str, ...] = (
    "applicant_age",
    "has_household_agreement",
    "has_pet_permission",
    "has_suitable_living_space",
    "has_ongoing_budget",
)

# Recommendation dialogue: questions asked to narrow down a sample pet.
RECOMMENDATION_QUESTIONS: dict[str, str] = {
    "rec_species": "Would you prefer a dog or a cat? (Or say \"either\".)",
    "rec_energy": "Would you like a calm, quiet pet or a playful, active one?",
    "rec_size": "Does size matter to you: small, medium or large? (Or say \"any size\".)",
}
RECOMMENDATION_QUICK_REPLIES: dict[str, list[str]] = {
    "rec_species": ["Dog", "Cat", "Either"],
    "rec_energy": ["Calm", "Playful", "Either"],
    "rec_size": ["Small", "Medium", "Large", "Any size"],
}
YES_NO_QUICK_REPLIES = ["Yes", "No", "Not sure"]

YES_PATTERN = re.compile(
    r"^\s*(?:y|ya|yes|yeah|yep|yup|yess+|sure|of\s+course|definitely|absolutely|certainly|i\s+am|i\s+do|i\s+have|"
    r"we\s+do|we\s+have|we\s+are|they\s+do|they\s+have|it\s+is|correct|true|right|ok|okay|alright|agreed|affirmative)\b",
    re.IGNORECASE,
)
NO_PATTERN = re.compile(
    r"^\s*(?:n|no|nope|nah|not\s+really|not\s+yet|i\s+am\s+not|i'm\s+not|i\s+do\s+not|i\s+don'?t|i\s+have\s+not|"
    r"i\s+haven'?t|we\s+don'?t|we\s+do\s+not|we\s+haven'?t|they\s+don'?t|they\s+do\s+not|it\s+isn'?t|false|never|negative)\b",
    re.IGNORECASE,
)
UNSURE_PATTERN = re.compile(
    r"\b(?:not\s+sure|unsure|i\s+don'?t\s+know|dont\s+know|do\s+not\s+know|idk|no\s+idea|maybe|perhaps|"
    r"not\s+decided|haven'?t\s+decided|depends|not\s+certain)\b",
    re.IGNORECASE,
)
CANCEL_PATTERN = re.compile(
    r"^\s*(?:stop|cancel|quit|exit|skip\s+(?:this|it|the\s+check)|never\s*mind|nevermind|forget\s+it|start\s+over)\b",
    re.IGNORECASE,
)
QUESTION_START = re.compile(
    r"^(?:what|how|which|who|where|when|tell|show|compare|list|is|are|can|could|does|do\s+you|should)\b",
    re.IGNORECASE,
)
WHY_ASK_PATTERN = re.compile(r"^\s*why\b|\bwhy\s+(?:do|did)\s+you\s+(?:ask|need)\b", re.IGNORECASE)

# Free-text cues that answer a readiness slot anywhere in a sentence, so one message
# such as "I'm 20 and my landlord allows pets" can fill several slots at once.
# Each slot has (negative, positive) patterns; negatives are checked first because
# "not allowed" also contains "allowed".
SLOT_CUES: dict[str, tuple[re.Pattern[str], re.Pattern[str]]] = {
    "has_household_agreement": (
        re.compile(
            r"\b(?:family|parents?|roommates?|flatmates?|household|partner|wife|husband|everyone)\b[^.?!]*"
            r"\b(?:don'?t\s+agree|do\s+not\s+agree|doesn'?t\s+agree|disagree|against|said\s+no|refuse|won'?t\s+(?:allow|agree))\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:family|parents?|roommates?|flatmates?|household|partner|wife|husband|everyone|everybody)\b[^.?!]*"
            r"\b(?:agree|agrees|agreed|is\s+fine|are\s+fine|are\s+ok(?:ay)?|on\s+board|support|happy\s+with\s+it|said\s+yes)\b"
            r"|\bi\s+live\s+alone\b",
            re.IGNORECASE,
        ),
    ),
    "has_pet_permission": (
        re.compile(
            r"\bno\s+pets?\s+allowed\b|\bpets?\s+(?:are\s+)?not\s+allowed\b|\bnot\s+(?:allowed|permitted)\s+to\s+keep\b"
            r"|\b(?:landlord|owner|society|building|hostel)\b[^.?!]*\b(?:doesn'?t|does\s+not|won'?t|will\s+not)\s+(?:allow|permit)\b"
            r"|\b(?:landlord|owner|society)\b[^.?!]*\bsaid\s+no\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:landlord|owner|society|building)\b[^.?!]*\b(?:allows?|allowed|permits?|permitted|agreed|said\s+(?:yes|ok|okay)|is\s+(?:fine|ok|okay))\b"
            r"|\bpets?\s+(?:are\s+)?allowed\b|\b(?:i|we)\s+own\s+(?:my|our|the)\s+(?:own\s+)?(?:home|house|flat|apartment)\b"
            r"|\bno\s+landlord\b|\bour\s+own\s+(?:home|house)\b",
            re.IGNORECASE,
        ),
    ),
    "has_suitable_living_space": (
        re.compile(
            r"\b(?:no|not\s+enough|very\s+little|hardly\s+any)\s+(?:space|room|time)\b|\b(?:away|out)\s+all\s+day\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:enough|plenty\s+of|lots\s+of)\s+(?:space|room|time)\b|\b(?:garden|yard|spare\s+room)\b"
            r"|\b(?:safe|suitable)\s+(?:home|space|place|room)\b|\bwork(?:ing)?\s+from\s+home\b",
            re.IGNORECASE,
        ),
    ),
    "has_ongoing_budget": (
        re.compile(
            r"\b(?:can'?t|cannot|can\s+not)\s+afford\b|\bno\s+(?:money|budget|savings)\b|\btight\s+budget\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\bcan\s+afford\b|\bbudget(?:ed)?\s+for\b|\bsaved\s+(?:up|for)\b|\bsavings\b"
            r"|\bplanned\s+(?:for\s+)?(?:the\s+)?(?:costs|expenses|budget)\b|\bhave\s+a\s+budget\b",
            re.IGNORECASE,
        ),
    ),
}
AGE_STATEMENT = re.compile(
    r"\b(?:i\s+am|i'm|im|my\s+age\s+is|age\s+is|aged)\s*(\d{1,3})\b",
    re.IGNORECASE,
)
UNDER_18 = re.compile(r"\b(?:under|below|less\s+than|younger\s+than)\s+18\b", re.IGNORECASE)
OVER_18 = re.compile(r"\b(?:above|over|at\s+least|older\s+than|more\s+than)\s+18\b", re.IGNORECASE)


@dataclass
class FollowupParse:
    """Outcome of reading the user's reply to a pending follow-up question.

    outcome is one of:
      "answered" - the pending slot was filled (yes, no or a value)
      "unsure"   - the user does not know; the slot is recorded as unconfirmed
      "cancel"   - the user wants to stop the current check
      "why"      - the user asked why the question is needed
      "switch"   - the user asked a new question instead
      "unclear"  - the reply could not be understood
    """

    outcome: str
    note: str = ""
    extra_slots: list[str] = field(default_factory=list)


@dataclass
class SessionContext:
    """Conversational state stored for one PawConnect session."""

    session_id: str
    updated_at: float = field(default_factory=monotonic)
    messages: list[dict[str, str]] = field(default_factory=list)
    last_pet: str | None = None
    last_species: str | None = None
    last_intent: str | None = None
    last_trace: ReasoningTrace | None = None
    user_facts: list[Atom] = field(default_factory=list)
    denied_slots: set[str] = field(default_factory=set)
    answered_slots: set[str] = field(default_factory=set)
    pending_slot: str | None = None
    pending_goal_pet: str | None = None
    pending_intent: str | None = None
    pending_query: str | None = None
    unsure_slots: set[str] = field(default_factory=set)
    clarify_attempts: int = 0
    rec_prefs: dict[str, str] = field(default_factory=dict)
    last_recommendations: list[str] = field(default_factory=list)

    def clear_pending(self) -> None:
        """Leave any follow-up flow (eligibility or recommendation)."""
        self.pending_slot = None
        self.pending_intent = None
        self.pending_goal_pet = None
        self.pending_query = None
        self.clarify_attempts = 0

    def add_user_fact(self, fact: Atom) -> None:
        if fact not in self.user_facts:
            self.user_facts.append(fact)

    def next_missing_slot(self, required_slots: tuple[str, ...] = ELIGIBILITY_SLOT_ORDER) -> str | None:
        """Return the first required slot not yet answered in this session."""
        for slot in required_slots:
            if slot not in self.answered_slots:
                return slot
        return None


class DialogueManager:
    """Thread-safe session manager with follow-up parsing and context retention."""

    def __init__(self, max_sessions: int = 100, session_ttl_seconds: int = 3600, max_history: int = 16) -> None:
        self.max_sessions = max_sessions
        self.session_ttl_seconds = session_ttl_seconds
        self.max_history = max_history
        self._sessions: dict[str, SessionContext] = {}
        self._lock = Lock()

    def get_or_create(self, session_id: str) -> SessionContext:
        """Fetch an active session or create a new one, pruning expired entries."""
        now = monotonic()
        with self._lock:
            expired = [
                sid for sid, ctx in self._sessions.items()
                if now - ctx.updated_at > self.session_ttl_seconds
            ]
            for sid in expired:
                del self._sessions[sid]

            if session_id not in self._sessions:
                if len(self._sessions) >= self.max_sessions:
                    oldest = min(self._sessions, key=lambda sid: self._sessions[sid].updated_at)
                    del self._sessions[oldest]
                self._sessions[session_id] = SessionContext(session_id=session_id, updated_at=now)
            ctx = self._sessions[session_id]
            ctx.updated_at = now
            return ctx

    def reset_session(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def record_turn(self, ctx: SessionContext, user_message: str, assistant_reply: str, trace: ReasoningTrace) -> None:
        """Append turn to session history and retain the latest reasoning trace."""
        ctx.messages.append({"role": "user", "content": user_message})
        ctx.messages.append({"role": "assistant", "content": assistant_reply})
        if len(ctx.messages) > self.max_history:
            ctx.messages = ctx.messages[-self.max_history:]
        ctx.last_trace = trace
        ctx.last_intent = trace.intent
        pets = trace.entities.get("pets") or []
        species = trace.entities.get("species") or []
        if pets:
            ctx.last_pet = str(pets[0])
        if species:
            ctx.last_species = str(species[0])
        ctx.updated_at = monotonic()

    @staticmethod
    def resolve_pet_from_context(ctx: SessionContext, entities: dict[str, Any]) -> str | None:
        """Resolve explicit pet name or pronoun follow-up ('she', 'he', 'it')."""
        pets = entities.get("pets") or []
        if pets:
            return str(pets[0])
        if entities.get("has_pronoun") and ctx.last_pet:
            return ctx.last_pet
        return None

    # ------------------------------------------------------------------
    # Reading answers to follow-up questions
    # ------------------------------------------------------------------

    @staticmethod
    def _record_slot(ctx: SessionContext, slot: str, value: bool | int | None) -> str:
        """Store one readiness answer. value None means "not sure"."""
        ctx.answered_slots.add(slot)
        ctx.unsure_slots.discard(slot)
        ctx.denied_slots.discard(slot)
        ctx.user_facts = [f for f in ctx.user_facts if f[0] != slot]
        if value is None:
            ctx.unsure_slots.add(slot)
            return f"{slot} is unconfirmed"
        if slot == "applicant_age":
            age = int(value)
            ctx.add_user_fact(("applicant_age", "user", age))
            if age < 18:
                ctx.denied_slots.add(slot)
            return f"Recorded applicant_age = {age}"
        if value:
            ctx.add_user_fact((slot, "user"))
            return f"Confirmed {slot}"
        ctx.denied_slots.add(slot)
        return f"User indicated NOT {slot}"

    @classmethod
    def extract_slot_answers(cls, ctx: SessionContext, text: str) -> list[str]:
        """Fill any readiness slots stated anywhere in a free-text message.

        Returns the list of slots that were filled. Used both when the user starts
        an eligibility check ("I'm 20 and my landlord allows pets, can I adopt?")
        and while answering follow-up questions.
        """
        filled: list[str] = []
        if UNDER_18.search(text):
            cls._record_slot(ctx, "applicant_age", 17)
            filled.append("applicant_age")
        elif OVER_18.search(text):
            cls._record_slot(ctx, "applicant_age", 18)
            filled.append("applicant_age")
        else:
            age_match = AGE_STATEMENT.search(text)
            if age_match:
                age = int(age_match.group(1))
                if 5 <= age <= 120:
                    cls._record_slot(ctx, "applicant_age", age)
                    filled.append("applicant_age")
        for slot, (negative, positive) in SLOT_CUES.items():
            if negative.search(text):
                cls._record_slot(ctx, slot, False)
                filled.append(slot)
            elif positive.search(text):
                cls._record_slot(ctx, slot, True)
                filled.append(slot)
        return filled

    @classmethod
    def parse_followup_answer(cls, ctx: SessionContext, text: str) -> FollowupParse:
        """Read the user's reply to ctx.pending_slot (a readiness question)."""
        slot = ctx.pending_slot
        cleaned = text.strip()
        if not slot:
            return FollowupParse("switch")
        if CANCEL_PATTERN.search(cleaned):
            return FollowupParse("cancel")
        if WHY_ASK_PATTERN.search(cleaned) and len(cleaned.split()) <= 8:
            return FollowupParse("why")

        # Rich statements first: they may answer the pending slot and others too.
        filled = cls.extract_slot_answers(ctx, cleaned)
        if slot in filled:
            return FollowupParse("answered", f"Read answer for {slot} from the message",
                                 [s for s in filled if s != slot])

        # "Not sure" before "no", because "I don't know" also starts like a "no".
        if UNSURE_PATTERN.search(cleaned):
            return FollowupParse("unsure", cls._record_slot(ctx, slot, None), filled)

        if slot == "applicant_age":
            number = re.fullmatch(r"\s*(\d{1,3})\s*(?:(?:years?|yrs?)(?:\s+old)?)?\s*[.!]?\s*", cleaned, re.IGNORECASE)
            if number and 5 <= int(number.group(1)) <= 120:
                return FollowupParse("answered", cls._record_slot(ctx, slot, int(number.group(1))), filled)

        # "No" is checked before "yes" because "I am not" starts like "I am".
        if NO_PATTERN.search(cleaned):
            value: bool | int = 17 if slot == "applicant_age" else False
            return FollowupParse("answered", cls._record_slot(ctx, slot, value), filled)
        if YES_PATTERN.search(cleaned):
            value = 18 if slot == "applicant_age" else True
            return FollowupParse("answered", cls._record_slot(ctx, slot, value), filled)

        if filled:
            # Other details were understood, but not the one we asked for.
            return FollowupParse("unclear", "", filled)
        if "?" in cleaned or QUESTION_START.match(cleaned):
            return FollowupParse("switch")
        return FollowupParse("unclear")

    @staticmethod
    def parse_recommendation_answer(ctx: SessionContext, text: str) -> FollowupParse:
        """Read the user's reply to a recommendation question (species, energy, size)."""
        slot = ctx.pending_slot
        cleaned = text.strip().lower()
        if CANCEL_PATTERN.search(cleaned):
            return FollowupParse("cancel")
        if WHY_ASK_PATTERN.search(cleaned) and len(cleaned.split()) <= 8:
            return FollowupParse("why")
        either = re.search(
            r"\b(?:either|both|any|anything|no\s+preference|don'?t\s+mind|doesn'?t\s+matter|not\s+sure|"
            r"whatever|no\s+idea|idk|i\s+don'?t\s+know|any\s+size)\b", cleaned)
        value = None
        if slot == "rec_species":
            value = read_species(cleaned)
        elif slot == "rec_energy":
            value = read_energy(cleaned)
        elif slot == "rec_size":
            value = read_size(cleaned, standalone=True)
        if value is None and either:
            value = "either"
        if value is not None and slot:
            ctx.rec_prefs[slot] = value
            return FollowupParse("answered", f"{slot} = {value}")
        if "?" in cleaned or QUESTION_START.match(cleaned):
            return FollowupParse("switch")
        return FollowupParse("unclear")


def read_species(text: str) -> str | None:
    lower = text.lower()
    dog = re.search(r"\b(?:dog|dogs|puppy|puppies|canine)\b", lower)
    cat = re.search(r"\b(?:cat|cats|kitten|kittens|feline)\b", lower)
    if dog and cat:
        return "either"
    if dog:
        return "dog"
    if cat:
        return "cat"
    return None


def read_energy(text: str) -> str | None:
    lower = text.lower()
    calm = re.search(r"\b(?:calm|calmer|quiet|relaxed|gentle|chill|peaceful|low[-\s]energy|lazy|laid[-\s]back|reserved|mellow)\b", lower)
    active = re.search(r"\b(?:playful|active|energetic|lively|fun|high[-\s]energy|sporty|curious|adventurous)\b", lower)
    if calm and not active:
        return "calm"
    if active and not calm:
        return "active"
    if calm and active:
        return "either"
    return None


def read_size(text: str, standalone: bool = False) -> str | None:
    """Read a size preference. In a first message, "small" must describe the pet
    ("a small dog"), so "I live in a small flat" is not read as a size wish."""
    lower = text.lower()
    words = {"small": r"small|tiny|little", "medium": r"medium|mid[-\s]?sized|average", "large": r"large|big"}
    for size, pattern in words.items():
        if standalone and re.search(rf"\b(?:{pattern})\b", lower):
            return size
        if re.search(rf"\b(?:{pattern})(?:[-\s]sized)?\s+(?:dog|cat|pet|one|animal|puppy|kitten)s?\b", lower):
            return size
    return None
