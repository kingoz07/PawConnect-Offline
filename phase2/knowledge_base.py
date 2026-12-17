"""Structured knowledge base loader and fact query helpers for PawConnect Phase 2.

Loads offline predicate facts, reference texts, and citations from
phase2/data/knowledge.json. Facts are stored as immutable Python tuples
so the inference engine can unify variables against them directly, e.g.:
    ('pet', 'Buddy', 'dog')
    ('age', 'Buddy', 2)
    ('unspecified', 'Buddy', 'vaccination_status')
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

Fact = tuple[Any, ...]

DEFAULT_KB_PATH = Path(__file__).resolve().parent / "data" / "knowledge.json"


class KnowledgeBase:
    """Offline repository of PawConnect facts, policies, and reference guidance."""

    def __init__(self, kb_path: Path | str = DEFAULT_KB_PATH) -> None:
        self.kb_path = Path(kb_path)
        self.metadata: dict[str, Any] = {}
        self.persona: dict[str, str] = {}
        self.facts: list[Fact] = []
        self.reference_texts: dict[str, str] = {}
        self.sources: dict[str, str] = {}
        self.reload()

    def reload(self) -> None:
        """Reload facts and reference texts from disk."""
        raw = json.loads(self.kb_path.read_text(encoding="utf-8-sig"))
        self.metadata = raw.get("metadata", {})
        self.persona = raw.get("persona", {})
        self.facts = [tuple(item) for item in raw.get("facts", [])]
        self.reference_texts = raw.get("reference_texts", {})
        self.sources = raw.get("sources", {})

    def get_facts(self, predicate: str | None = None) -> list[Fact]:
        """Return all facts, or filter by predicate name."""
        if predicate is None:
            return list(self.facts)
        return [fact for fact in self.facts if fact and fact[0] == predicate]

    def has_fact(self, fact: Fact) -> bool:
        """Check whether an exact ground fact tuple exists in the knowledge base."""
        return tuple(fact) in self.facts

    def find_facts(self, *pattern: Any) -> list[Fact]:
        """Simple pattern lookup where None acts as a wildcard for exact-length tuples."""
        matches: list[Fact] = []
        for fact in self.facts:
            if len(fact) != len(pattern):
                continue
            if all(p is None or p == f for p, f in zip(pattern, fact)):
                matches.append(fact)
        return matches

    def list_pets(self, species: str | None = None) -> list[str]:
        """Return pet names in KB order, optionally filtered by 'dog' or 'cat'."""
        pets = []
        for fact in self.get_facts("pet"):
            if len(fact) == 3 and (species is None or fact[2] == species.lower()):
                pets.append(str(fact[1]))
        return pets

    def resolve_pet_name(self, candidate: str) -> str | None:
        """Case-insensitive match for a known sample pet name."""
        target = candidate.strip().lower()
        for name in self.list_pets():
            if name.lower() == target:
                return name
        return None

    def get_pet_profile(self, pet_name: str) -> dict[str, Any] | None:
        """Collect all known structured facts for a given sample pet."""
        canonical = self.resolve_pet_name(pet_name)
        if not canonical:
            return None

        species_facts = self.find_facts("pet", canonical, None)
        id_facts = self.find_facts("pet_id", canonical, None)
        age_facts = self.find_facts("age", canonical, None)
        size_facts = self.find_facts("size", canonical, None)
        personality_facts = self.find_facts("personality", canonical, None)
        preference_facts = self.find_facts("prefers", canonical, None)
        planning_facts = self.find_facts("planning_consideration", canonical, None)
        unspecified_facts = self.find_facts("unspecified", canonical, None)

        return {
            "name": canonical,
            "pet_id": id_facts[0][2] if id_facts else None,
            "species": species_facts[0][2] if species_facts else None,
            "age": age_facts[0][2] if age_facts else None,
            "size": size_facts[0][2] if size_facts else None,
            "personalities": [f[2] for f in personality_facts],
            "preferences": [f[2] for f in preference_facts],
            "planning_considerations": [f[2] for f in planning_facts],
            "unspecified_fields": [f[2] for f in unspecified_facts],
            "is_fictional": self.has_fact(("is_fictional_sample", canonical)),
        }

    def is_unspecified_for_pet(self, pet_name: str, attribute: str) -> bool:
        """Return True if a pet attribute is explicitly recorded as unspecified."""
        canonical = self.resolve_pet_name(pet_name)
        if not canonical:
            return False
        return self.has_fact(("unspecified", canonical, attribute))

    def is_shelter_info_unspecified(self, field: str) -> bool:
        """Return True if a shelter-level policy/contact detail is unspecified."""
        return self.has_fact(("shelter_info_unspecified", field))

    def get_policy(self, key: str, default: Any = None) -> Any:
        """Fetch a policy value such as 'minimum_applicant_age'."""
        matches = self.find_facts("policy", key, None)
        return matches[0][2] if matches else default

    def get_adoption_stages(self) -> list[tuple[int, str]]:
        """Return ordered adoption stages from the KB."""
        stages = [(int(f[1]), str(f[2])) for f in self.get_facts("adoption_stage") if len(f) == 3]
        return sorted(stages, key=lambda item: item[0])

    def get_readiness_factors(self) -> list[str]:
        """Return adoption readiness factors listed in the KB."""
        return [str(f[1]) for f in self.get_facts("readiness_factor") if len(f) == 2]

    def get_cost_categories(self) -> dict[str, list[str]]:
        """Return one-time and ongoing pet-care cost categories."""
        one_time = [str(f[2]) for f in self.find_facts("cost_category", "one_time", None)]
        ongoing = [str(f[2]) for f in self.find_facts("cost_category", "ongoing", None)]
        return {"one_time": one_time, "ongoing": ongoing}

    def working_facts(self, extra_facts: list[Fact] | tuple[Fact, ...] = ()) -> list[Fact]:
        """Return a fresh list combining KB facts with session-specific facts."""
        combined = list(self.facts)
        for fact in extra_facts:
            t = tuple(fact)
            if t not in combined:
                combined.append(t)
        return combined


if __name__ == "__main__":
    kb = KnowledgeBase()
    print(f"Loaded {len(kb.facts)} facts for {len(kb.list_pets())} pets.")
    print("Dogs:", kb.list_pets("dog"))
    print("Cats:", kb.list_pets("cat"))
    print("Luna profile:", kb.get_pet_profile("luna"))
    print("Minimum age policy:", kb.get_policy("minimum_applicant_age"))
