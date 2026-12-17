"""First-order logic Rule representation and starter rule workspace for PawConnect Phase 2.

Academic Note:
    Your assignment requires you to write at least 15 domain-specific rules
    yourself based on PawConnect's actual policies in data/knowledge.json.
    This file provides:
      1. The Rule dataclass and built-in comparison helpers (ge, le, gt, lt, eq, neq).
      2. 3 starter example rules (following Section 4 of the assignment brief).
      3. A clearly marked STUDENT_DOMAIN_RULES list where you add and verify
         your own 15+ PawConnect rules.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

Atom = tuple[Any, ...]

BUILTIN_PREDICATES = {"ge", "le", "gt", "lt", "eq", "neq"}


@dataclass(frozen=True)
class Rule:
    """First-order Horn-style rule: body[0] AND body[1] AND ... => head."""

    rule_id: str
    head: Atom
    body: list[Atom]
    description: str = ""
    askable_predicates: tuple[str, ...] = field(default_factory=tuple)

    def __str__(self) -> str:
        premises = " AND ".join(str(atom) for atom in self.body)
        return f"[{self.rule_id}] {premises} => {self.head}"


def is_builtin(atom: Atom) -> bool:
    """Return True if an atom is a built-in comparison like ('ge', '?age', 18)."""
    return bool(atom) and isinstance(atom[0], str) and atom[0] in BUILTIN_PREDICATES


def resolve_term(term: Any, subst: dict[str, Any]) -> Any:
    """Follow variable bindings in a substitution dictionary."""
    seen: set[str] = set()
    current = term
    while isinstance(current, str) and current.startswith("?") and current in subst:
        if current in seen:
            break
        seen.add(current)
        current = subst[current]
    return current


def eval_builtin(atom: Atom, subst: dict[str, Any]) -> bool:
    """Evaluate a built-in comparison predicate once its variables are bound."""
    if len(atom) != 3:
        return False
    op, left_raw, right_raw = atom
    left = resolve_term(left_raw, subst)
    right = resolve_term(right_raw, subst)
    # Cannot evaluate comparison if either side is still an unbound variable.
    if (isinstance(left, str) and left.startswith("?")) or (
        isinstance(right, str) and right.startswith("?")
    ):
        return False
    try:
        if op == "ge":
            return left >= right
        if op == "le":
            return left <= right
        if op == "gt":
            return left > right
        if op == "lt":
            return left < right
        if op == "eq":
            return left == right
        if op == "neq":
            return left != right
    except TypeError:
        return False
    return False


# ---------------------------------------------------------------------------
# Starter Example Rules (3 sample rules per Assignment Section 4)
# ---------------------------------------------------------------------------
STARTER_RULES: list[Rule] = [
    Rule(
        rule_id="R_SAMPLE_1",
        head=("meets_minimum_age", "?person"),
        body=[
            ("applicant_age", "?person", "?age"),
            ("policy", "minimum_applicant_age", "?min_age"),
            ("ge", "?age", "?min_age"),
        ],
        description="An applicant meets the sample minimum age if their age is at least the policy minimum (18).",
        askable_predicates=("applicant_age",),
    ),
    Rule(
        rule_id="R_SAMPLE_2",
        head=("calmer_dog_profile", "?pet"),
        body=[
            ("pet", "?pet", "dog"),
            ("personality", "?pet", "relaxed"),
        ],
        description="A sample dog with a relaxed personality matches a calmer dog profile.",
    ),
    Rule(
        rule_id="R_SAMPLE_3",
        head=("basic_readiness_checked", "?person"),
        body=[
            ("meets_minimum_age", "?person"),
            ("has_household_agreement", "?person"),
            ("has_pet_permission", "?person"),
        ],
        description="Basic readiness checklist items include minimum age, household agreement, and permission to keep pets.",
        askable_predicates=("has_household_agreement", "has_pet_permission"),
    ),
]


# ---------------------------------------------------------------------------
# Student-Approved Domain Rules (R01-R20, exceeding the 15-rule minimum)
# ---------------------------------------------------------------------------
STUDENT_DOMAIN_RULES: list[Rule] = [
    # A. Pet Availability Rules
    Rule(
        rule_id="R01",
        head=("display_for_adoption", "?pet"),
        body=[("pet_id", "?pet", "?id"), ("available", "?pet")],
        description="If a pet is registered with an ID and marked available, it can be displayed for adoption.",
    ),
    Rule(
        rule_id="R02",
        head=("not_available_for_display", "?pet"),
        body=[("adopted", "?pet")],
        description="If a pet has already been adopted, it cannot be displayed as available.",
    ),
    Rule(
        rule_id="R03",
        head=("is_dog", "?pet"),
        body=[("pet", "?pet", "dog")],
        description="If an animal belongs to the dog species, it is identified as a dog.",
    ),
    Rule(
        rule_id="R04",
        head=("is_cat", "?pet"),
        body=[("pet", "?pet", "cat")],
        description="If an animal belongs to the cat species, it is identified as a cat.",
    ),
    Rule(
        rule_id="R05",
        head=("include_in_search", "?pet", "?species"),
        body=[("available", "?pet"), ("pet", "?pet", "?species")],
        description="If a pet is available and matches the requested species, include it in search results.",
    ),

    # B. Adoption Eligibility Rules
    Rule(
        rule_id="R06",
        head=("age_requirement_satisfied", "?person"),
        body=[
            ("applicant_age", "?person", "?age"),
            ("policy", "minimum_applicant_age", "?min"),
            ("ge", "?age", "?min"),
        ],
        description="If an applicant meets the minimum adoption age (18), the age requirement is satisfied.",
        askable_predicates=("applicant_age",),
    ),
    Rule(
        rule_id="R07",
        head=("accommodation_requirement_satisfied", "?person"),
        body=[("has_suitable_living_space", "?person")],
        description="If an applicant has suitable accommodation for a pet, the accommodation requirement is satisfied.",
        askable_predicates=("has_suitable_living_space",),
    ),
    Rule(
        rule_id="R08",
        head=("care_commitment_satisfied", "?person"),
        body=[("has_household_agreement", "?person"), ("has_ongoing_budget", "?person")],
        description="If an applicant agrees to household care responsibility and ongoing expenses, the care commitment requirement is satisfied.",
        askable_predicates=("has_household_agreement", "has_ongoing_budget"),
    ),
    Rule(
        rule_id="R09",
        head=("eligible_for_adoption", "?person"),
        body=[
            ("age_requirement_satisfied", "?person"),
            ("accommodation_requirement_satisfied", "?person"),
            ("care_commitment_satisfied", "?person"),
            ("has_pet_permission", "?person"),
        ],
        description="If an applicant satisfies all mandatory sample adoption requirements, they meet sample eligibility.",
        askable_predicates=("has_pet_permission",),
    ),
    Rule(
        rule_id="R10",
        head=("not_currently_eligible", "?person"),
        body=[("failed_requirement", "?person", "?req")],
        description="If an applicant fails a mandatory adoption requirement, they are not currently eligible.",
    ),

    # C. Vaccination and Health Rules
    Rule(
        rule_id="R11",
        head=("vaccination_verifiable", "?pet"),
        body=[("vaccination_status", "?pet", "?status")],
        description="If a pet has a recorded vaccination status, its vaccination information is available for verification.",
    ),
    Rule(
        rule_id="R12",
        head=("vaccination_required", "?pet"),
        body=[("vaccination_status", "?pet", "not_vaccinated")],
        description="If a pet is recorded as not vaccinated, vaccination is required according to shelter policy.",
    ),
    Rule(
        rule_id="R13",
        head=("can_provide_health_details", "?pet"),
        body=[("health_info", "?pet", "?details")],
        description="If a pet has recorded health information, the chatbot can provide its health details.",
    ),
    Rule(
        rule_id="R14",
        head=("report_health_unavailable", "?pet"),
        body=[("unspecified", "?pet", "medical_history")],
        description="If a pet has no recorded health information (unspecified), report that the information is unavailable.",
    ),

    # D. Adoption Application Rules
    Rule(
        rule_id="R15",
        head=("application_recorded", "?person", "?pet"),
        body=[("submitted_application", "?person", "?pet")],
        description="If an applicant submits a sample adoption application, it is recorded as submitted.",
    ),
    Rule(
        rule_id="R16",
        head=("sample_application_approvable", "?person", "?pet"),
        body=[
            ("application_recorded", "?person", "?pet"),
            ("eligible_for_adoption", "?person"),
            ("staff_suitability_review_passed", "?person"),
        ],
        description="If a submitted application satisfies eligibility and shelter staff suitability review, it can be approved.",
    ),
    Rule(
        rule_id="R17",
        head=("adoption_can_complete", "?person", "?pet"),
        body=[
            ("sample_application_approvable", "?person", "?pet"),
            ("available", "?pet"),
        ],
        description="If an application is approved and the pet is still available, the adoption can proceed to completion.",
    ),

    # E. Pet Care Rules
    Rule(
        rule_id="R18",
        head=("can_provide_feeding_info", "?topic"),
        body=[("care_requirement", "?topic", "species_appropriate_food", "?src")],
        description="If feeding information is recorded in the knowledge base, the chatbot can provide feeding instructions.",
    ),
    Rule(
        rule_id="R19",
        head=("can_provide_grooming_info", "?topic"),
        body=[("care_requirement", "?topic", "grooming", "?src")],
        description="If grooming information is recorded in the knowledge base, the chatbot can provide grooming instructions.",
    ),
    Rule(
        rule_id="R20",
        head=("recommended_pet", "?pet", "?species", "?pref"),
        body=[("pet", "?pet", "?species"), ("personality", "?pet", "?pref")],
        description="If a pet matches the user's requested species and specified personality preference, it can be recommended.",
    ),

    # F. Recommendation Dialogue Rules (used by the "Which pet suits me?" follow-up questions)
    Rule(
        rule_id="R21",
        head=("pet_energy", "?pet", "?level"),
        body=[("personality", "?pet", "?trait"), ("temperament", "?trait", "?level")],
        description="If a pet has a recorded trait and that trait belongs to a calm/active group, the pet has that energy level.",
    ),
    Rule(
        rule_id="R22",
        head=("matches_preferences", "?pet", "?species", "?level", "?size"),
        body=[("pet", "?pet", "?species"), ("pet_energy", "?pet", "?level"), ("size", "?pet", "?size")],
        description="If a pet's species, energy level and size match what the user asked for, the pet matches their preferences.",
    ),
]


def get_all_rules(include_starter: bool = True) -> list[Rule]:
    """Return all active rules (starter examples + student-authored domain rules)."""
    if include_starter:
        return list(STARTER_RULES) + list(STUDENT_DOMAIN_RULES)
    return list(STUDENT_DOMAIN_RULES)


def validate_rules(rules: list[Rule]) -> dict[str, Any]:
    """Validate rule structure and check the assignment's 15-rule target."""
    issues: list[str] = []
    seen_ids: set[str] = set()
    for rule in rules:
        if not rule.rule_id or rule.rule_id in seen_ids:
            issues.append(f"Duplicate or empty rule_id: {rule.rule_id!r}")
        seen_ids.add(rule.rule_id)
        if not isinstance(rule.head, tuple) or not rule.head:
            issues.append(f"{rule.rule_id}: head must be a non-empty tuple.")
        if not isinstance(rule.body, list) or not rule.body:
            issues.append(f"{rule.rule_id}: body must be a non-empty list of tuples.")
        for atom in rule.body:
            if not isinstance(atom, tuple) or not atom:
                issues.append(f"{rule.rule_id}: invalid body atom {atom!r}.")
    return {
        "total_rules": len(rules),
        "starter_rules": len(STARTER_RULES),
        "student_rules": len(STUDENT_DOMAIN_RULES),
        "meets_minimum_15_student_rules": len(STUDENT_DOMAIN_RULES) >= 15,
        "issues": issues,
    }


if __name__ == "__main__":
    summary = validate_rules(get_all_rules())
    print("Rule summary:", summary)
    for r in get_all_rules():
        print(" ", r)
