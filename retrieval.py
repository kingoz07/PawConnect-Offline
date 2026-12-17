"""Small, inspectable keyword retrieval: no framework, embedding API or database.

The knowledge file remains authoritative. Low-confidence queries use the whole
guide. Global limitations and citations accompany every selected excerpt.
"""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from math import log
import re


@dataclass(frozen=True)
class Context:
    text: str
    sections: tuple[str, ...]
    mode: str
    full_characters: int


@dataclass(frozen=True)
class Section:
    parent: str
    title: str
    body: str

    @property
    def text(self):
        return f"## {self.parent}\n### {self.title}\n{self.body}"


STOP_WORDS = set("""a an the and or of to for in on at with from by as is are was
were be been being i me my we our you your they their it its this that these those
what how which who when where why can could would should do does did will please
tell about explain give have has had am want really also than rather exactly
there here some any more much many all using use according sample fictional
he she her his them same one ones need help like just know""".split())
ALIASES = {
    "dogs": "dog", "puppy": "dog", "puppies": "dog", "canine": "dog",
    "cats": "cat", "kitten": "cat", "kittens": "cat", "feline": "cat",
    "pets": "pet", "animals": "pet", "animal": "pet",
    "old": "age", "ages": "age", "years": "age", "year": "age",
    "costs": "budget", "cost": "budget", "prices": "budget", "price": "budget",
    "expenses": "budget", "money": "budget", "fees": "fee",
    "apartment": "flat", "housing": "flat", "apartment's": "flat",
    "adopting": "adoption", "adopt": "adoption", "adopter": "adoption",
    "preparing": "prepare", "preparation": "prepare", "prepared": "prepare",
    "calmer": "calm", "quiet": "calm", "relaxed": "calm",
    "medicine": "medical", "medicines": "medical", "dose": "medical",
    "dosage": "medical", "vet": "medical", "veterinary": "medical",
    "vaccinated": "vaccination", "shots": "vaccination", "vaccinations": "vaccination",
    "settling": "settle", "routine": "routine", "routines": "routine",
    "training": "train", "learn": "train", "teach": "train",
    "scratches": "scratch", "scratching": "scratch", "scratch": "scratch",
    "students": "student", "college": "student", "exams": "exam",
    "children": "child", "kids": "child", "kid": "child",
    "compatibility": "compatible", "together": "compatible",
    "introducing": "introduction", "introductions": "introduction",
    "playing": "play", "playful": "play", "toys": "toy",
    "adoption's": "adoption", "hour": "alone", "hours": "alone",
}


def tokens(text):
    words = re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower())
    return [ALIASES.get(word.removesuffix("'s"), word.removesuffix("'s"))
            for word in words if word not in STOP_WORDS]


@lru_cache(maxsize=4)
def parse_guide(text):
    sections = []
    parent = "Guide"
    title = "Introduction"
    lines = []

    def flush():
        if any(line.strip() for line in lines):
            sections.append(Section(parent, title, "\n".join(lines).strip()))

    for line in text.splitlines():
        if line.startswith("## ") or line.startswith("### "):
            flush()
            lines = []
            if line.startswith("## "):
                parent = line[3:].strip()
                title = parent
            else:
                title = line[4:].strip()
        elif not line.startswith("# "):
            lines.append(line)
    flush()
    return tuple(sections)


def select_knowledge(guide, question, history=()):
    sections = parse_guide(guide)
    usable = [s for s in sections if s.parent != "Sources and provenance"]
    if len(usable) < 3:
        return Context(guide, tuple(s.title for s in usable), "full", len(guide))
    query = Counter(tokens(question))
    # Recent conversation resolves short follow-ups such as "How old is she?".
    named_profiles = [s.title.split(':', 1)[1].strip() for s in usable if re.match(r'PET-\d+:', s.title)]
    names_in_question = any(re.search(r'\b' + re.escape(name) + r'\b', question, re.I) for name in named_profiles)
    ambiguous = not names_in_question and (len(query) <= 3 or bool(re.search(
        r"\b(she|he|her|his|they|it|that one|the other|both)\b", question, re.I)))
    if ambiguous and history:
        for message in list(history)[-2:]:
            for part in getattr(message, "parts", ()) or ():
                for word in set(tokens(getattr(part, "text", "") or "")):
                    query[word] += 0.35
    documents = [Counter(tokens(s.title + " " + s.body)) for s in usable]
    frequencies = Counter(word for doc in documents for word in doc)
    scores = []
    for index, (section, doc) in enumerate(zip(usable, documents)):
        heading = set(tokens(section.title))
        score = sum(weight * log(1 + len(documents) / (1 + frequencies[word]))
                    * (1 + (word in heading)) * min(doc[word], 2)
                    for word, weight in query.items() if word in doc)
        scores.append((score, index))
    ranked = sorted(scores, reverse=True)
    if not ranked or ranked[0][0] < 0.75:
        return Context(guide, tuple(s.title for s in usable), "full", len(guide))

    selected = {i for i, s in enumerate(usable)
                if s.parent == "About this project" or s.title.startswith("Information not provided")}
    selected.update(index for score, index in ranked[:4] if score >= 0.75)
    profiles = [(i, s) for i, s in enumerate(usable) if re.match(r"PET-\d+:", s.title)]
    # Names are read from the guide, never hardcoded into the answer logic.
    for index, section in profiles:
        name = section.title.split(":", 1)[1].strip()
        if re.search(r"\b" + re.escape(name) + r"\b", question, re.I):
            selected.add(index)
    broad_comparison = bool(re.search(
        r"\b(which|choose|choosing|recommend|recommendation|compare|comparison|list|all|how many)\b",
        question, re.I))
    if broad_comparison and (set(query) & {"pet", "dog", "cat", "profile", "profiles", "name", "names"}):
        requested_species = set(query) & {"dog", "cat"}
        for index, section in profiles:
            if not requested_species or any(f"Species: {species.title()}" in section.body
                                            for species in requested_species):
                selected.add(index)

    chosen = [s for i, s in enumerate(usable) if i in selected]
    excerpt = "\n\n".join(s.text for s in chosen)
    source_sections = [s for s in sections if s.parent == "Sources and provenance"]
    source_text = "\n".join(s.body for s in source_sections)
    references = re.findall(r"(?m)^\[([A-Z]+-\d+)\]([^\n]*)\n(https?://\S+)", source_text)
    citations = [f"[{ref}]{label}\n{url}" for ref, label, url in references if ref in excerpt]
    if citations:
        excerpt += "\n\n## Sources for these excerpts\n" + "\n\n".join(citations)
    # Selection is for efficiency only; never send more than the original guide.
    if len(excerpt) >= len(guide):
        return Context(guide, tuple(s.title for s in usable), "full", len(guide))
    return Context(excerpt, tuple(s.title for s in chosen), "selected", len(guide))
