"""Rule-based Inference Engine architecture for PawConnect Phase 2.

ACADEMIC INTEGRITY NOTICE:
    Per the BCS515B Phase 2 Assignment requirements, you must implement the
    three core inference functions yourself:
      1. unify(x, y, subst=None)
      2. forward_chain(facts, rules, goal=None, max_iterations=100)
      3. backward_chain(goal, facts, rules, subst=None, visited=None)

    Do NOT import Prolog, pyDatalog, or any external solver to replace these.
    The surrounding data structures (InferenceResult, ProofStep, substitute,
    standardize_apart) are provided to keep your implementation clean and
    compatible with DialogueManager, Explanation, and the unit test suite.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from rules import Atom, Rule, eval_builtin, is_builtin, resolve_term


@dataclass
class ProofStep:
    """One recorded inference step for explanation and proof-tree generation."""

    rule_id: str
    goal: Atom
    subgoals: list[Atom] = field(default_factory=list)
    substitution: dict[str, Any] = field(default_factory=dict)
    matched_fact: Atom | None = None
    status: str = "PROVED"  # PROVED | FAILED | DERIVED


@dataclass
class InferenceResult:
    """Structured result returned by forward_chain() or backward_chain()."""

    proved: bool
    substitutions: list[dict[str, Any]] = field(default_factory=list)
    derived_facts: list[Atom] = field(default_factory=list)
    rules_examined: list[str] = field(default_factory=list)
    rules_fired: list[str] = field(default_factory=list)
    proof_steps: list[ProofStep] = field(default_factory=list)
    missing_predicates: list[Atom] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Surrounding Helper Functions (Safe Utility Helpers)
# ---------------------------------------------------------------------------

def is_variable(term: Any) -> bool:
    """Return True if term is a logic variable (string starting with '?')."""
    return isinstance(term, str) and term.startswith("?")


def substitute(atom: Atom | Any, subst: dict[str, Any]) -> Any:
    """Apply a substitution dictionary recursively to an atom or term.

    Example:
        substitute(('age', '?pet', '?a'), {'?pet': 'Buddy', '?a': 2})
        -> ('age', 'Buddy', 2)
    """
    if is_variable(atom):
        resolved = resolve_term(atom, subst)
        if isinstance(resolved, tuple):
            return substitute(resolved, subst)
        return resolved
    if isinstance(atom, tuple):
        return tuple(substitute(item, subst) for item in atom)
    if isinstance(atom, list):
        return [substitute(item, subst) for item in atom]
    return atom


def standardize_apart(rule: Rule, suffix: int) -> Rule:
    """Rename variables in a rule to prevent name collisions across recursion levels.

    Example:
        '?pet' -> '?pet_1'
    """
    mapping: dict[str, str] = {}

    def rename_term(term: Any) -> Any:
        if is_variable(term):
            if term not in mapping:
                mapping[term] = f"{term}_{suffix}"
            return mapping[term]
        if isinstance(term, tuple):
            return tuple(rename_term(t) for t in term)
        return term

    return Rule(
        rule_id=rule.rule_id,
        head=rename_term(rule.head),
        body=[rename_term(atom) for atom in rule.body],
        description=rule.description,
        askable_predicates=rule.askable_predicates,
    )


# ---------------------------------------------------------------------------
# STUDENT-IMPLEMENTED INFERENCE FUNCTIONS
# ---------------------------------------------------------------------------

def unify(
    x: Any,
    y: Any,
    subst: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Unify two terms or predicate tuples, returning a fresh substitution."""
    theta = {} if subst is None else dict(subst)

    def occurs(var: str, value: Any, bindings: dict[str, Any]) -> bool:
        value = resolve_term(value, bindings)
        if value == var:
            return True
        if isinstance(value, (tuple, list)):
            return any(occurs(var, item, bindings) for item in value)
        return False

    def unify_var(var: str, value: Any, bindings: dict[str, Any]):
        value = resolve_term(value, bindings)
        if var in bindings:
            return unify(bindings[var], value, bindings)
        if is_variable(value) and value in bindings:
            return unify(var, bindings[value], bindings)
        if occurs(var, value, bindings):
            return None
        result = dict(bindings)
        result[var] = value
        return result

    x = resolve_term(x, theta) if is_variable(x) else x
    y = resolve_term(y, theta) if is_variable(y) else y

    if x == y:
        return theta
    if is_variable(x):
        return unify_var(x, y, theta)
    if is_variable(y):
        return unify_var(y, x, theta)
    if isinstance(x, (tuple, list)) and isinstance(y, (tuple, list)):
        if len(x) != len(y):
            return None
        current = theta
        for left, right in zip(x, y):
            current = unify(left, right, current)
            if current is None:
                return None
        return current
    return None


def _unique_append(items: list, value: Any) -> None:
    if value not in items:
        items.append(value)


def _match_body(
    body: list[Atom],
    known_facts: list[Atom],
    initial_subst: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Return every substitution satisfying a rule body against known facts."""
    states = [dict(initial_subst or {})]
    for atom in body:
        next_states: list[dict[str, Any]] = []
        for theta in states:
            grounded_atom = substitute(atom, theta)
            if is_builtin(grounded_atom):
                if eval_builtin(grounded_atom, theta):
                    _unique_append(next_states, theta)
                continue
            for fact in known_facts:
                new_theta = unify(atom, fact, theta)
                if new_theta is not None:
                    _unique_append(next_states, new_theta)
        states = next_states
        if not states:
            break
    return states


def forward_chain(
    facts: list[Atom],
    rules: list[Rule],
    goal: Atom | None = None,
    max_iterations: int = 100,
) -> InferenceResult:
    """Derive facts repeatedly until the goal is found or a fixed point is reached."""
    known: list[Atom] = list(dict.fromkeys(facts))
    initial = set(known)
    derived: list[Atom] = []
    rules_examined: list[str] = []
    rules_fired: list[str] = []
    proof_steps: list[ProofStep] = []

    def goal_matches(candidates: list[Atom]):
        matches = []
        if goal is None:
            return matches
        for candidate in candidates:
            theta = unify(goal, candidate)
            if theta is not None:
                _unique_append(matches, theta)
        return matches

    initial_matches = goal_matches(known)
    if goal is not None and initial_matches:
        return InferenceResult(
            proved=True,
            substitutions=initial_matches,
            derived_facts=[],
            rules_examined=[],
            rules_fired=[],
            proof_steps=[],
        )

    for iteration in range(max_iterations):
        new_this_round: list[Atom] = []
        for rule in rules:
            _unique_append(rules_examined, rule.rule_id)
            # Rename variables per rule/iteration to avoid accidental collisions.
            std_rule = standardize_apart(rule, iteration)
            substitutions = _match_body(std_rule.body, known)
            for theta in substitutions:
                conclusion = substitute(std_rule.head, theta)
                if any(is_variable(term) for term in conclusion):
                    continue
                if conclusion not in known and conclusion not in new_this_round:
                    new_this_round.append(conclusion)
                    derived.append(conclusion)
                    _unique_append(rules_fired, rule.rule_id)
                    proof_steps.append(
                        ProofStep(
                            rule_id=rule.rule_id,
                            goal=conclusion,
                            subgoals=[substitute(a, theta) for a in std_rule.body],
                            substitution=dict(theta),
                            status="DERIVED",
                        )
                    )

        if not new_this_round:
            break
        known.extend(new_this_round)

        matches = goal_matches(new_this_round)
        if goal is not None and matches:
            return InferenceResult(
                proved=True,
                substitutions=matches,
                derived_facts=derived,
                rules_examined=rules_examined,
                rules_fired=rules_fired,
                proof_steps=proof_steps,
            )

    final_matches = goal_matches(known)
    return InferenceResult(
        proved=(bool(final_matches) if goal is not None else True),
        substitutions=final_matches,
        derived_facts=[fact for fact in derived if fact not in initial],
        rules_examined=rules_examined,
        rules_fired=rules_fired,
        proof_steps=proof_steps,
    )


def backward_chain(
    goal: Atom,
    facts: list[Atom],
    rules: list[Rule],
    subst: dict[str, Any] | None = None,
    visited: set[Atom] | None = None,
) -> InferenceResult:
    """Prove a goal recursively using facts and Horn-style rules."""
    starting_subst = dict(subst or {})
    rules_examined: list[str] = []
    rules_fired: list[str] = []
    proof_steps: list[ProofStep] = []
    missing_predicates: list[Atom] = []
    call_counter = [0]

    def prove(
        target: Atom,
        theta: dict[str, Any],
        path: set[Atom],
    ) -> list[dict[str, Any]]:
        current_goal = substitute(target, theta)
        if not isinstance(current_goal, tuple):
            return []

        # A cycle on the current recursion path cannot establish a proof.
        if current_goal in path:
            return []

        if is_builtin(current_goal):
            if eval_builtin(current_goal, theta):
                return [dict(theta)]
            _unique_append(missing_predicates, current_goal)
            proof_steps.append(
                ProofStep(
                    rule_id="BUILTIN",
                    goal=current_goal,
                    substitution=dict(theta),
                    status="FAILED",
                )
            )
            return []

        # Facts are the base case. Keep all matching substitutions.
        fact_solutions: list[dict[str, Any]] = []
        for fact in facts:
            fact_theta = unify(current_goal, fact, theta)
            if fact_theta is not None:
                _unique_append(fact_solutions, fact_theta)
                proof_steps.append(
                    ProofStep(
                        rule_id="FACT",
                        goal=current_goal,
                        substitution=dict(fact_theta),
                        matched_fact=fact,
                        status="PROVED",
                    )
                )
        if fact_solutions:
            return fact_solutions

        next_path = set(path)
        next_path.add(current_goal)
        all_solutions: list[dict[str, Any]] = []

        for rule in rules:
            _unique_append(rules_examined, rule.rule_id)
            call_counter[0] += 1
            std_rule = standardize_apart(rule, call_counter[0])
            head_theta = unify(current_goal, std_rule.head, theta)
            if head_theta is None:
                continue

            # AND: each body atom must be proved, threading substitutions.
            states = [head_theta]
            failed_for_rule: list[Atom] = []
            for subgoal in std_rule.body:
                next_states: list[dict[str, Any]] = []
                for state in states:
                    answers = prove(subgoal, state, next_path)
                    for answer in answers:
                        _unique_append(next_states, answer)
                if not next_states:
                    failed_for_rule.append(substitute(subgoal, head_theta))
                    states = []
                    break
                states = next_states

            if states:
                _unique_append(rules_fired, rule.rule_id)
                for answer in states:
                    _unique_append(all_solutions, answer)
                proof_steps.append(
                    ProofStep(
                        rule_id=rule.rule_id,
                        goal=current_goal,
                        subgoals=[substitute(a, states[0]) for a in std_rule.body],
                        substitution=dict(states[0]),
                        status="PROVED",
                    )
                )
            else:
                for failed in failed_for_rule:
                    _unique_append(missing_predicates, failed)
                proof_steps.append(
                    ProofStep(
                        rule_id=rule.rule_id,
                        goal=current_goal,
                        subgoals=[substitute(a, head_theta) for a in std_rule.body],
                        substitution=dict(head_theta),
                        status="FAILED",
                    )
                )

        if not all_solutions:
            # Only record a missing leaf when no rule can establish the goal.
            if not any(
                unify(current_goal, rule.head) is not None for rule in rules
            ):
                _unique_append(missing_predicates, current_goal)
        return all_solutions

    solutions = prove(goal, starting_subst, set(visited or set()))
    return InferenceResult(
        proved=bool(solutions),
        substitutions=solutions,
        derived_facts=[],
        rules_examined=rules_examined,
        rules_fired=rules_fired,
        proof_steps=proof_steps,
        missing_predicates=[] if solutions else missing_predicates,
    )
