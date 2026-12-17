"""Proof tree and CNF resolution formatting helpers for PawConnect Phase 2.

Supports Assignment Section 6 & 8 requirements:
  1. Forward chaining proof tree formatting.
  2. Backward chaining proof tree formatting.
  3. Horn-rule to CNF clause conversion and negated-query resolution templates.
"""
from __future__ import annotations

from inference_engine import InferenceResult
from rules import Atom, Rule


def rule_to_cnf_clause(rule: Rule) -> str:
    """Convert an implication Rule (B1 AND B2 ... => H) into a CNF disjunction string.

    Logical equivalence:
        (B1 AND B2 ... => H)  ===  (NOT B1 OR NOT B2 ... OR H)
    """
    negated_body = [f"NOT {atom}" for atom in rule.body]
    return " OR ".join(negated_body + [str(rule.head)])


def negate_query(goal: Atom) -> str:
    """Return the negated query clause used to start resolution by refutation."""
    return f"NOT {goal}"


def format_backward_tree(goal: Atom, result: InferenceResult) -> str:
    """Format an InferenceResult from backward_chain() as a readable ASCII proof tree."""
    lines = [f"Goal: {goal}"]
    if not result.proof_steps:
        status = "YES (proved)" if result.proved else "NO (not proved)"
        lines.append(f"+-- Direct check -> {status}")
        return "\n".join(lines)

    for idx, step in enumerate(result.proof_steps, start=1):
        prefix = "+--"
        if step.matched_fact is not None:
            lines.append(
                f"{prefix} [{idx}] {step.goal}  <-- fact {step.matched_fact} "
                f"(subst={step.substitution}) [{step.status}]"
            )
        else:
            lines.append(
                f"{prefix} [{idx}] {step.goal}  <-- rule [{step.rule_id}] "
                f"(subst={step.substitution}) [{step.status}]"
            )
            for sub in step.subgoals:
                lines.append(f"    +-- subgoal: {sub}")

    lines.append(f"Result: {goal} is {'PROVED (YES)' if result.proved else 'NOT PROVED (NO)'}")
    return "\n".join(lines)


def format_forward_tree(facts: list[Atom], result: InferenceResult, goal: Atom | None = None) -> str:
    """Format an InferenceResult from forward_chain() level-by-level."""
    lines = [f"Step 0: Initial facts ({len(facts)} facts in KB)"]
    if not result.proof_steps:
        lines.append("No new rules fired.")
    else:
        for idx, step in enumerate(result.proof_steps, start=1):
            lines.append(
                f"Step {idx}: Rule [{step.rule_id}] fired with {step.substitution} "
                f"=> derived {step.goal}"
            )
    if goal is not None:
        lines.append(f"Target {goal}: {'REACHED (YES)' if result.proved else 'NOT REACHED (NO)'}")
    return "\n".join(lines)


def build_cnf_bundle(goal: Atom, facts: list[Atom], rules: list[Rule]) -> dict[str, object]:
    """Produce CNF clauses + negated query to assist manual/report resolution trees."""
    clauses: list[dict[str, str]] = []
    for idx, rule in enumerate(rules, start=1):
        clauses.append({
            "id": f"C{idx}",
            "source": rule.rule_id,
            "cnf": rule_to_cnf_clause(rule),
        })
    offset = len(clauses)
    for idx, fact in enumerate(facts, start=1):
        clauses.append({
            "id": f"F{idx}",
            "source": "KB_FACT",
            "cnf": str(fact),
        })
    return {
        "clauses": clauses,
        "negated_query_id": f"Q_NEG_{offset + 1}",
        "negated_query": negate_query(goal),
    }


if __name__ == "__main__":
    from inference_engine import backward_chain, forward_chain
    from knowledge_base import KnowledgeBase
    from rules import get_all_rules

    kb = KnowledgeBase()
    rules = get_all_rules()

    sample_queries = [
        (
            "Query 1 (YES - multi-step eligibility)",
            ("eligible_for_adoption", "user"),
            kb.working_facts([
                ("applicant_age", "user", 20),
                ("has_suitable_living_space", "user"),
                ("has_household_agreement", "user"),
                ("has_ongoing_budget", "user"),
                ("has_pet_permission", "user"),
            ]),
        ),
        (
            "Query 2 (YES - variable substitution)",
            ("recommended_pet", "?pet", "dog", "relaxed"),
            kb.facts,
        ),
        (
            "Query 3 (NO - applicant under minimum age 18)",
            ("eligible_for_adoption", "user"),
            kb.working_facts([
                ("applicant_age", "user", 16),
                ("has_suitable_living_space", "user"),
                ("has_household_agreement", "user"),
                ("has_ongoing_budget", "user"),
                ("has_pet_permission", "user"),
            ]),
        ),
    ]

    for title, goal, facts in sample_queries:
        print("=" * 72)
        print(title)
        fc = forward_chain(facts, rules, goal=goal)
        bc = backward_chain(goal, facts, rules)
        print("\n[Forward Chaining Tree]")
        print(format_forward_tree(facts, fc, goal=goal))
        print("\n[Backward Chaining Tree]")
        print(format_backward_tree(goal, bc))
        cnf = build_cnf_bundle(goal, [], rules)
        print(f"\n[CNF Rule Clauses + Negated Query]")
        for c in cnf["clauses"]:
            if c["source"] in ("R06", "R07", "R08", "R09", "R20"):
                print(f"  {c['id']} ({c['source']}): {c['cnf']}")
        print(f"  {cnf['negated_query_id']} (Negated Query): {cnf['negated_query']}\n")
