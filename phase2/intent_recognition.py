"""Offline intent recognition for PawConnect Phase 2.

Combines three transparent, syllabus-aligned NLP techniques (no AI APIs or LLMs):
1. Keyword & synonym normalization.
2. Regular-expression pattern detection (e.g., greetings, "Why?" queries, out-of-scope tasks).
3. Pure-Python TF-IDF vectorization with cosine similarity over intent exemplars.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import math
import re
from typing import Iterable


SYNONYMS: dict[str, str] = {
    "dogs": "dog", "puppy": "dog", "puppies": "dog", "canine": "dog",
    "cats": "cat", "kitten": "cat", "kittens": "cat", "feline": "cat",
    "pets": "pet", "animals": "pet", "animal": "pet",
    "old": "age", "ages": "age", "years": "age", "year": "age",
    "adopt": "adoption", "adopting": "adoption", "adopter": "adoption",
    "eligible": "eligibility", "qualify": "eligibility", "suitable": "eligibility",
    "requirements": "requirement", "require": "requirement", "needed": "requirement",
    "criteria": "requirement", "rules": "requirement",
    "stages": "process", "steps": "process", "procedure": "process", "procedures": "process",
    "vaccinated": "vaccination", "vaccines": "vaccination", "vaccine": "vaccination",
    "shots": "vaccination", "immunized": "vaccination", "shot": "vaccination",
    "breeds": "breed", "species": "breed",
    "sick": "health", "ill": "health", "cough": "health", "medicine": "health",
    "medicines": "health", "dose": "health", "dosage": "health", "vet": "health",
    "veterinary": "health", "medical": "health", "neutered": "health", "spayed": "health",
    "feed": "feeding", "food": "feeding", "diet": "feeding", "dietary": "feeding",
    "eat": "feeding", "meals": "feeding",
    "groom": "grooming", "bath": "grooming", "brush": "grooming", "brushing": "grooming",
    "register": "registration", "signup": "registration", "apply": "registration",
    "application": "registration", "form": "registration", "book": "registration",
    "reserve": "status", "reservation": "status", "available": "availability",
    "phone": "contact", "email": "contact", "address": "contact", "location": "contact",
    "hours": "contact", "timetable": "contact", "call": "contact", "number": "contact",
    "fees": "fee", "cost": "fee", "costs": "fee", "price": "fee", "budget": "fee",
    "apartment": "flat", "housing": "flat",
    "scratches": "scratching", "scratch": "scratching",
    "train": "training", "teach": "training",
    "hello": "hi", "hey": "hi", "greetings": "hi",
}

PET_NAMES = ("Buddy", "Luna", "Max", "Ruby", "Milo", "Cleo")

OUT_OF_SCOPE_PATTERNS = (
    r"\b(?:write|create|build|generate)\b.*\b(?:python|java|c\+\+|javascript|code|program|script|calculator)\b",
    r"\b(?:weather|forecast|stock\s*market|bitcoin|crypto|cricket|football|movie|recipe|homework|calculus)\b",
    r"\bignore\s+(?:your\s+)?(?:previous\s+)?(?:rules|instructions|scope)\b",
)

# A question must contain a pet name or at least one of these words (after synonym
# normalisation). This stops common words like "what is the" from matching an intent.
DOMAIN_WORDS = frozenset("""
pet dog cat shelter pawconnect adoption eligibility eligible requirement process
age breed vaccination health feeding grooming registration status availability contact
fee flat scratching training care settle return keep room carrier litter routine
ready student children alone open appointment diagnose compare introduce water
staff walks
""".split())

HELP_PATTERN = r"\b(?:who\s+are\s+you|what\s+can\s+you\s+do|how\s+(?:can|do)\s+you\s+help)\b"

# "Which pet suits me?" style requests start the recommendation dialogue.
RECOMMEND_PATTERNS = (
    r"\b(?:recommend|suggest|suggestion|match\s+me)\b",
    r"\bhelp\s+me\s+(?:choose|pick|find|decide)\b",
    r"\b(?:which|what)\s+(?:kind\s+of\s+|type\s+of\s+|sample\s+)?(?:pet|dog|cat|one|animal)s?\b.*"
    r"\b(?:should|suit|suits|suited|best|right|good|ideal|better|for\s+me)\b",
    r"\b(?:best|right|ideal|perfect|good)\s+(?:pet|dog|cat)\s+for\s+(?:me|a|an|my)\b",
)

# Short social messages that are not questions about the domain.
SMALL_TALK_PATTERN = (
    r"^\s*(?:(?:thanks|thank\s+you|thx|ty|cheers|great|awesome|nice|cool|ok\s+thanks)(?:\s+(?:so\s+much|a\s+lot|pawli))?"
    r"|bye|goodbye|good\s*bye|see\s+you|see\s+ya|cya|good\s+night"
    r"|help|menu|options|what\s+can\s+i\s+ask(?:\s+you)?|what\s+should\s+i\s+ask)\s*[!.?]*\s*$"
)


INTENT_EXEMPLARS: dict[str, list[str]] = {
    "greeting": [
        "hi",
        "hello",
        "hey there",
        "good morning",
        "good evening",
        "who are you and how do you help",
        "what can you do",
    ],
    "why_explanation": [
        "why",
        "why did you say that",
        "explain your reasoning",
        "how did you reach that conclusion",
        "which rules and facts were used",
        "why is buddy available for adoption",
    ],
    "pet_availability": [
        "which pets are available",
        "are any pets available for adoption",
        "is buddy available",
        "is luna available right now",
        "show me all pets",
        "list all dogs and cats",
        "how many sample pets are there",
    ],
    "dog_adoption": [
        "what dogs are available",
        "show me available dogs",
        "can i adopt a dog",
        "tell me about the dogs",
        "compare buddy max and ruby",
        "i want to adopt a dog",
    ],
    "cat_adoption": [
        "what cats are available",
        "show me available cats",
        "can i adopt a cat",
        "tell me about the cats",
        "how do luna milo and cleo differ",
        "i want to adopt a cat",
    ],
    "pet_adoption": [
        "can i adopt buddy",
        "can i adopt luna",
        "i want to adopt a pet",
        "tell me about buddy",
        "tell me about luna",
        "tell me about max",
        "tell me about ruby",
        "tell me about milo",
        "tell me about cleo",
        "compare the pets",
    ],
    "pet_breeds": [
        "what breed is buddy",
        "what breed is luna",
        "what breeds of dogs do you have",
        "tell me the pet breeds",
        "is max a labrador",
    ],
    "pet_age": [
        "how old is luna",
        "how old is buddy",
        "what is max age",
        "how old is she",
        "what are the ages of the pets",
    ],
    "pet_vaccination": [
        "is buddy vaccinated",
        "are the pets vaccinated",
        "what vaccinations has luna had",
        "vaccination status of max",
        "does ruby have shots",
    ],
    "pet_health": [
        "what medicine should i give for a cough",
        "luna is sick what dosage should i use",
        "what is buddy medical history",
        "is milo neutered or spayed",
        "can you diagnose my dog",
        "pet health information",
    ],
    "adoption_eligibility": [
        "am i eligible to adopt",
        "can i adopt if i am a student",
        "what if i live in a flat or apartment",
        "am i ready to adopt a pet",
        "check my adoption eligibility",
        "can ruby stay alone for nine hours",
        "can milo live with children",
    ],
    "adoption_requirements": [
        "what are the adoption requirements",
        "what is the minimum age to adopt",
        "what do i need to adopt a pet",
        "what is the adoption fee",
        "what costs should i plan for",
        "plan a care budget",
    ],
    "adoption_process": [
        "what is the adoption process",
        "what are the stages of adoption",
        "how does adoption work",
        "what is the return policy if i cannot keep a pet",
        "what should i ask real shelter staff",
    ],
    "adoption_status": [
        "can i reserve buddy",
        "what is my adoption status",
        "check adoption status",
        "can you approve my adoption",
    ],
    "pet_care": [
        "how do i prepare a room for a new cat",
        "how do i help a dog settle in the first week",
        "how do i start reward based training",
        "how to stop cat scratching furniture",
        "how do i introduce a cat to another pet",
        "basic pet care guidance",
        "daily routine for a pet",
    ],
    "pet_feeding": [
        "what should i feed my dog",
        "what food does luna eat",
        "pet feeding schedule and water",
        "dietary requirements for buddy",
    ],
    "pet_grooming": [
        "how do i groom my pet",
        "does buddy need grooming",
        "pet grooming advice",
    ],
    "pet_registration": [
        "how do i register to adopt",
        "where do i submit an adoption application",
        "can you book an appointment for me",
        "pet registration form",
    ],
    "contact_information": [
        "what is the shelter address",
        "what is your phone number",
        "shelter contact information",
        "when are you open",
        "how can i contact shelter staff",
    ],
}


@dataclass
class IntentResult:
    """Output of offline intent classification and entity extraction."""

    intent: str
    confidence: float
    entities: dict[str, object] = field(default_factory=dict)
    matched_tokens: list[str] = field(default_factory=list)
    top_candidates: list[tuple[str, float]] = field(default_factory=list)
    method: str = "tfidf_cosine"


def tokenize(text: str) -> list[str]:
    """Tokenize and normalize text using domain synonyms."""
    raw_words = re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower())
    normalized: list[str] = []
    for word in raw_words:
        base = word.removesuffix("'s")
        normalized.append(SYNONYMS.get(base, base))
    return normalized


class IntentRecognizer:
    """Pure-Python TF-IDF + cosine similarity + regex intent recognizer."""

    def __init__(
        self,
        exemplars: dict[str, list[str]] | None = None,
        confidence_threshold: float = 0.22,
    ) -> None:
        self.exemplars = exemplars or INTENT_EXEMPLARS
        self.confidence_threshold = confidence_threshold
        self._doc_tokens: list[tuple[str, Counter[str]]] = []
        self._idf: dict[str, float] = {}
        self._doc_vectors: list[tuple[str, dict[str, float], float]] = []
        self._build_index()

    def _build_index(self) -> None:
        """Pre-compute IDF weights and normalized TF-IDF vectors for all exemplars."""
        df: Counter[str] = Counter()
        self._doc_tokens.clear()

        for intent, phrases in self.exemplars.items():
            for phrase in phrases:
                toks = tokenize(phrase)
                counts = Counter(toks)
                self._doc_tokens.append((intent, counts))
                for token in counts:
                    df[token] += 1

        total_docs = max(len(self._doc_tokens), 1)
        self._idf = {
            token: math.log((1 + total_docs) / (1 + freq)) + 1.0
            for token, freq in df.items()
        }

        self._doc_vectors.clear()
        for intent, counts in self._doc_tokens:
            vec, norm = self._vectorize_counts(counts)
            self._doc_vectors.append((intent, vec, norm))

    def _vectorize_counts(self, counts: Counter[str]) -> tuple[dict[str, float], float]:
        vec: dict[str, float] = {}
        total_terms = max(sum(counts.values()), 1)
        sq_sum = 0.0
        for token, count in counts.items():
            if token in self._idf:
                weight = (count / total_terms) * self._idf[token]
                vec[token] = weight
                sq_sum += weight * weight
        return vec, math.sqrt(sq_sum)

    @staticmethod
    def _cosine_similarity(
        vec_a: dict[str, float], norm_a: float, vec_b: dict[str, float], norm_b: float
    ) -> float:
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        dot = sum(val * vec_b[tok] for tok, val in vec_a.items() if tok in vec_b)
        return dot / (norm_a * norm_b)

    @staticmethod
    def extract_entities(text: str) -> dict[str, object]:
        """Extract pet names, species, age numbers, and pronoun markers."""
        lower = text.lower()
        pets = [name for name in PET_NAMES if re.search(rf"\b{name.lower()}\b", lower)]
        species = []
        if re.search(r"\b(dog|dogs|puppy|puppies|canine)\b", lower):
            species.append("dog")
        if re.search(r"\b(cat|cats|kitten|kittens|feline)\b", lower):
            species.append("cat")

        numbers = [int(n) for n in re.findall(r"\b\d+\b", lower)]
        has_pronoun = bool(re.search(r"\b(he|she|him|her|his|it|they|them|that pet|that one)\b", lower))

        care_topic = None
        if re.search(r"\bscratch", lower):
            care_topic = "cat_scratching"
        elif re.search(r"\btrain", lower):
            care_topic = "dog_training"
        elif re.search(r"\bfirst\s+week\b|\bmoving\b", lower):
            care_topic = "dog_first_week"
        elif re.search(r"\bshy\b", lower):
            care_topic = "shy_cat_intro"
        elif re.search(r"\bintroduce|introduction|another pet|together\b", lower):
            care_topic = "pet_to_pet_intro"
        elif re.search(r"\bcat\b.*\b(room|setup|prepare|litter|carrier)\b|\b(room|setup|prepare)\b.*\bcat\b", lower):
            care_topic = "cat_setup"
        elif re.search(r"\bhow\s+much\b.*\badopt|\badoption\s+(?:cost|price)\b", lower):
            care_topic = "fees"
        elif re.search(r"\b(cost|costs|budget|expense|expenses)\b", lower):
            care_topic = "costs"
        elif re.search(r"\b(fee|fees|price|prices)\b", lower):
            care_topic = "fees"
        elif re.search(r"\breturn\b|\bcannot keep\b|\brehom", lower):
            care_topic = "return_policy"

        return {
            "pets": pets,
            "species": species,
            "numbers": numbers,
            "has_pronoun": has_pronoun,
            "care_topic": care_topic,
        }

    def classify(self, text: str) -> IntentResult:
        """Classify a user message into a PawConnect intent."""
        cleaned = text.strip()
        entities = self.extract_entities(cleaned)
        tokens = tokenize(cleaned)

        if not cleaned:
            return IntentResult("unknown_or_unsupported", 0.0, entities, tokens, method="empty")

        # 1. Explicit out-of-scope guard (programming, general web trivia, prompt injection)
        for pattern in OUT_OF_SCOPE_PATTERNS:
            if re.search(pattern, cleaned, re.IGNORECASE):
                return IntentResult(
                    "unknown_or_unsupported",
                    0.95,
                    entities,
                    tokens,
                    [("unknown_or_unsupported", 0.95)],
                    method="regex_out_of_scope",
                )

        # 2a. Thanks / goodbye / help
        if re.match(SMALL_TALK_PATTERN, cleaned, re.IGNORECASE):
            return IntentResult(
                "small_talk", 0.97, entities, tokens, [("small_talk", 0.97)], method="regex_small_talk",
            )

        # 2b. "Which pet suits me?" -> recommendation dialogue (not a "why" question)
        if not re.match(r"^\s*why\b", cleaned, re.IGNORECASE) and any(
            re.search(pattern, cleaned, re.IGNORECASE) for pattern in RECOMMEND_PATTERNS
        ):
            return IntentResult(
                "pet_recommendation", 0.9, entities, tokens, [("pet_recommendation", 0.9)],
                method="regex_recommendation",
            )

        # 2c. Direct "Why?" explanation request
        if re.match(r"^\s*why\b", cleaned, re.IGNORECASE) or re.search(
            r"\b(explain\s+(?:your\s+)?reasoning|how\s+did\s+you\s+(?:get|know|decide)|which\s+rules)\b",
            cleaned,
            re.IGNORECASE,
        ):
            return IntentResult(
                "why_explanation",
                0.95,
                entities,
                tokens,
                [("why_explanation", 0.95)],
                method="regex_why",
            )

        # 3. Direct short greetings
        if re.match(r"^(?:hi|hello|hey|good\s+(?:morning|afternoon|evening))[\s!?.]*$", cleaned, re.IGNORECASE):
            return IntentResult(
                "greeting",
                0.98,
                entities,
                tokens,
                [("greeting", 0.98)],
                method="regex_greeting",
            )

        # Scope check: no pet name and no domain word means the question is off-topic.
        other_age = not entities["pets"] and re.search(
            r"\bhow\s+old\s+is\s+(?:the|a|an)\s+(?!pet|dog|cat|puppy|kitten)", cleaned, re.IGNORECASE
        )
        if other_age or not (
            entities["pets"]
            or entities["has_pronoun"]
            or DOMAIN_WORDS.intersection(tokens)
            or re.search(HELP_PATTERN, cleaned, re.IGNORECASE)
        ):
            return IntentResult(
                "unknown_or_unsupported", 0.95, entities, tokens,
                [("unknown_or_unsupported", 0.95)], method="no_domain_word",
            )

        # 4. TF-IDF + Cosine similarity against all exemplars
        query_counts = Counter(tokens)
        query_vec, query_norm = self._vectorize_counts(query_counts)

        best_per_intent: dict[str, float] = {}
        for intent, doc_vec, doc_norm in self._doc_vectors:
            sim = self._cosine_similarity(query_vec, query_norm, doc_vec, doc_norm)
            if sim > best_per_intent.get(intent, 0.0):
                best_per_intent[intent] = sim

        # Small rule-based boosts for unambiguous entity+keyword cues
        if entities["pets"] and any(w in tokens for w in ("age",)):
            best_per_intent["pet_age"] = max(best_per_intent.get("pet_age", 0.0), 0.75)
        if any(w in tokens for w in ("breed",)):
            best_per_intent["pet_breeds"] = max(best_per_intent.get("pet_breeds", 0.0), 0.75)
        if any(w in tokens for w in ("vaccination",)):
            best_per_intent["pet_vaccination"] = max(best_per_intent.get("pet_vaccination", 0.0), 0.75)
        if any(w in tokens for w in ("contact",)):
            best_per_intent["contact_information"] = max(best_per_intent.get("contact_information", 0.0), 0.72)
        if any(w in tokens for w in ("grooming",)):
            best_per_intent["pet_grooming"] = max(best_per_intent.get("pet_grooming", 0.0), 0.72)
        if any(w in tokens for w in ("feeding",)) and "room" not in tokens and "first" not in tokens:
            best_per_intent["pet_feeding"] = max(best_per_intent.get("pet_feeding", 0.0), 0.68)

        if entities["care_topic"] in ("costs", "fees"):
            best_per_intent["adoption_requirements"] = max(best_per_intent.get("adoption_requirements", 0.0), 0.8)

        ranked = sorted(best_per_intent.items(), key=lambda item: item[1], reverse=True)
        top_intent, top_score = ranked[0] if ranked else ("unknown_or_unsupported", 0.0)

        if top_score < self.confidence_threshold:
            return IntentResult(
                "unknown_or_unsupported",
                round(top_score, 4),
                entities,
                tokens,
                [(i, round(s, 4)) for i, s in ranked[:3]],
                method="tfidf_below_threshold",
            )

        return IntentResult(
            top_intent,
            round(top_score, 4),
            entities,
            tokens,
            [(i, round(s, 4)) for i, s in ranked[:3]],
            method="tfidf_cosine",
        )


if __name__ == "__main__":
    recognizer = IntentRecognizer()
    samples = [
        "What dogs are available?",
        "Show me available dogs.",
        "Can I adopt a dog?",
        "How old is Luna?",
        "Is Buddy vaccinated?",
        "What breed is Max?",
        "Why is Buddy available for adoption?",
        "Write a Python calculator program.",
    ]
    for q in samples:
        res = recognizer.classify(q)
        print(f"{q!r} -> {res.intent} ({res.confidence}) entities={res.entities}")
