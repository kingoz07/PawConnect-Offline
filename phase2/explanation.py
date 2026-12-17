"""Explanation facility for PawConnect Phase 2.

Records the exact reasoning trace for every chatbot response (intent, facts
examined, rules examined and fired, variable substitutions, intermediate
conclusions, missing information, and final conclusion) so "Why?" queries
produce a faithful, non-generic explanation.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from rules import Atom


@dataclass
class ReasoningTrace:
    """Complete audit trail for a single PawConnect response."""

    query: str
    intent: str
    confidence: float
    entities: dict[str, Any] = field(default_factory=dict)
    inference_mode: str = "knowledge_lookup"
    goal: Atom | None = None
    initial_facts: list[Atom] = field(default_factory=list)
    rules_examined: list[str] = field(default_factory=list)
    rules_fired: list[str] = field(default_factory=list)
    substitutions: list[dict[str, Any]] = field(default_factory=list)
    intermediate_conclusions: list[str] = field(default_factory=list)
    missing_information: list[str] = field(default_factory=list)
    conclusion_status: str = "FACT_FOUND"
    conclusion_summary: str = ""
    sources: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize trace for API responses and session inspection."""
        data = asdict(self)
        data["goal"] = list(self.goal) if self.goal is not None else None
        data["initial_facts"] = [list(f) for f in self.initial_facts]
        return data


class ExplanationFacility:
    """Formats a ReasoningTrace into clear answers for 'Why?' follow-up questions."""

    @staticmethod
    def format_why_answer(trace: ReasoningTrace | None, user_query: str = "") -> str:
        """Return a concrete explanation grounded in the recorded reasoning trace."""
        if trace is None:
            return (
                "There is no earlier PawConnect answer in this session to explain yet. "
                "Ask a question about a pet, adoption eligibility, or care first, then ask 'Why?'."
            )

        lines: list[str] = [
            f"Reasoning for previous query: \"{trace.query}\"",
            f"- Recognized intent: {trace.intent} (confidence {trace.confidence:.2f})",
            f"- Reasoning mode: {trace.inference_mode}",
        ]

        if trace.goal is not None:
            lines.append(f"- Target goal: {trace.goal}")

        if trace.initial_facts:
            shown_facts = ", ".join(str(f) for f in trace.initial_facts[:8])
            extra = f" (+{len(trace.initial_facts) - 8} more)" if len(trace.initial_facts) > 8 else ""
            lines.append(f"- Relevant facts consulted: {shown_facts}{extra}")
        else:
            lines.append("- Relevant facts consulted: none matched in the knowledge base.")

        if trace.rules_examined:
            lines.append(f"- Rules examined: {', '.join(trace.rules_examined)}")
        if trace.rules_fired:
            lines.append(f"- Rules that fired: {', '.join(trace.rules_fired)}")
        elif trace.inference_mode in ("backward_chaining", "forward_chaining"):
            lines.append("- Rules that fired: none.")

        if trace.substitutions:
            sub_text = "; ".join(format_substitution(s) for s in trace.substitutions[:5])
            lines.append(f"- Variable substitutions: {sub_text}")

        if trace.intermediate_conclusions:
            steps: list[str] = []
            for step in trace.intermediate_conclusions:
                if not steps or steps[-1] != step:  # drop repeated consecutive steps
                    steps.append(step)
            lines.append(f"- Intermediate steps: {' -> '.join(steps)}")

        if trace.missing_information:
            lines.append(f"- Missing information identified: {', '.join(trace.missing_information)}")

        lines.append(f"- Final conclusion ({trace.conclusion_status}): {trace.conclusion_summary}")

        if trace.sources:
            lines.append(f"- Cited references: {', '.join(trace.sources)}")

        return "\n".join(lines)


def format_substitution(subst: dict[str, Any]) -> str:
    """Show a substitution in textbook form, e.g. {?person/user, ?age/21}.

    The inference engine renames rule variables apart (?age -> ?age_21) so that
    two uses of one rule cannot clash. For display, chains such as
    ?pet -> ?pet_23 -> Buddy are followed to the final value, internal
    variable-to-variable links are dropped, and the _N suffix is removed.
    """
    import re

    def resolve(value: Any, seen: set[str]) -> Any:
        while isinstance(value, str) and value.startswith("?") and value in subst and value not in seen:
            seen.add(value)
            value = subst[value]
        return value

    shown: dict[str, Any] = {}
    for var in subst:
        value = resolve(var, set())
        if isinstance(value, str) and value.startswith("?"):
            continue  # still unbound: nothing useful to show
        name = re.sub(r"_\d+$", "", var)
        shown.setdefault(name, value)
    if not shown:
        return "{}"
    return "{" + ", ".join(f"{name}/{value}" for name, value in shown.items()) + "}"

