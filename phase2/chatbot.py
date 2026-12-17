"""Core offline rule-based chatbot orchestrator for PawConnect Phase 2.

Connects:
  1. IntentRecognition (TF-IDF + cosine similarity + regex + synonyms)
  2. KnowledgeBase (structured predicate facts from data/knowledge.json)
  3. Rules & InferenceEngine (student-implemented unify, forward_chain, backward_chain)
  4. DialogueManager (session history, pronoun resolution, missing-info follow-ups)
  5. ExplanationFacility (reasoning traces for "Why?" queries)

Zero external AI APIs, zero LLMs, and zero internet access required.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from dialogue_manager import (
    DialogueManager,
    ELIGIBILITY_SLOT_ORDER,
    FOLLOWUP_QUESTIONS,
    FOLLOWUP_REASONS,
    RECOMMENDATION_QUESTIONS,
    RECOMMENDATION_QUICK_REPLIES,
    SLOT_LABELS,
    YES_NO_QUICK_REPLIES,
    SessionContext,
    read_energy,
    read_size,
    read_species,
)
from explanation import ExplanationFacility, ReasoningTrace
from inference_engine import InferenceResult, backward_chain, forward_chain, substitute
from knowledge_base import KnowledgeBase
from rules import Atom, get_all_rules


@dataclass
class ChatbotReply:
    """Structured response returned by PawConnectChatbot.answer()."""

    reply: str
    trace: ReasoningTrace
    awaiting_followup: bool = False
    quick_replies: list[str] = field(default_factory=list)


AGE_QUICK_REPLIES = ["I'm 18 or older", "I'm under 18", "Not sure"]
ENERGY_LABELS = {"calm": "calm and quiet", "active": "playful and active"}


class PawConnectChatbot:
    """Offline knowledge-based conversational agent for PawConnect."""

    def __init__(
        self,
        kb: KnowledgeBase | None = None,
        dialogue: DialogueManager | None = None,
    ) -> None:
        from intent_recognition import IntentRecognizer

        self.kb = kb or KnowledgeBase()
        self.recognizer = IntentRecognizer()
        self.dialogue = dialogue or DialogueManager()

    def answer(self, session_id: str, message: str) -> ChatbotReply:
        """Process one user turn within a session and return an explainable reply."""
        ctx = self.dialogue.get_or_create(session_id)
        text = message.strip()

        # 1. Check if the user is answering a pending follow-up question.
        if ctx.pending_slot:
            pending_reply = self._handle_pending_reply(ctx, text)
            if pending_reply is not None:
                return pending_reply
            # User switched topics instead of answering the follow-up.
            ctx.clear_pending()

        # 2. Classify intent & extract entities offline.
        intent_res = self.recognizer.classify(text)
        intent = intent_res.intent
        entities = dict(intent_res.entities)
        resolved_pet = self.dialogue.resolve_pet_from_context(ctx, entities)
        if resolved_pet and not entities.get("pets"):
            entities["pets"] = [resolved_pet]

        if intent == "small_talk":
            return self._handle_small_talk(ctx, text, intent_res.confidence, entities)

        # "Which pet suits me?" asks short questions, unless the user named an exact
        # recorded trait ("Recommend a relaxed dog"), which is answered directly below.
        if intent == "pet_recommendation" and not entities.get("pets") and not self._mentions_recorded_trait(text):
            return self._start_recommendation(ctx, text, intent_res.confidence, entities)

        # Specific checks that must run before general intent routing.
        special = self._handle_special_question(ctx, text, intent_res.confidence, entities, resolved_pet)
        if special is not None:
            return special

        # 3. Route by intent.
        if intent == "why_explanation":
            return self._handle_why(ctx, text, intent_res.confidence, entities, resolved_pet)

        if intent == "unknown_or_unsupported":
            reply = (
                "I cannot help with that request because my PawConnect knowledge base only covers "
                "our six fictional sample pets (Buddy, Luna, Max, Ruby, Milo, and Cleo), "
                "adoption readiness and stages, and basic non-medical dog and cat care."
            )
            trace = ReasoningTrace(
                query=text,
                intent=intent,
                confidence=intent_res.confidence,
                entities=entities,
                inference_mode="scope_guard",
                conclusion_status="OUT_OF_SCOPE",
                conclusion_summary="Query is outside PawConnect's offline knowledge base.",
            )
            self.dialogue.record_turn(ctx, text, reply, trace)
            return ChatbotReply(reply=reply, trace=trace)

        if intent == "greeting":
            reply = (
                "Hi, I'm Pawli, PawConnect's offline rule-based adoption and basic-care guide. "
                "Ask me about our six fictional sample pets (Buddy, Max, Ruby, Luna, Milo, Cleo), "
                "adoption readiness, the five adoption stages, budgets, or everyday dog and cat care."
            )
            trace = ReasoningTrace(
                query=text,
                intent=intent,
                confidence=intent_res.confidence,
                entities=entities,
                inference_mode="knowledge_lookup",
                initial_facts=self.kb.get_facts("pet"),
                conclusion_status="GREETING",
                conclusion_summary="Introduced Pawli and PawConnect's offline domain scope.",
            )
            self.dialogue.record_turn(ctx, text, reply, trace)
            return ChatbotReply(reply=reply, trace=trace)

        # Eligibility / "Can I adopt <specific pet>?" triggers rule-based inference + follow-ups.
        asks_eligibility = (
            intent == "adoption_eligibility"
            or bool(re.search(r"\b(am\s+i\s+(?:eligible|ready)|check\s+.*eligib)\b", text, re.IGNORECASE))
            or (bool(re.search(r"\bcan\s+i\s+adopt\b", text, re.IGNORECASE)) and resolved_pet is not None)
        )
        if asks_eligibility:
            return self._handle_eligibility_or_readiness(ctx, text, intent_res.confidence, entities, resolved_pet)

        if intent in ("pet_availability", "dog_adoption", "cat_adoption"):
            return self._handle_availability_or_species(ctx, text, intent, intent_res.confidence, entities)

        if intent == "pet_age":
            return self._handle_pet_age(ctx, text, intent_res.confidence, entities, resolved_pet)

        if intent == "pet_breeds":
            return self._handle_unspecified_pet_attribute(
                ctx, text, intent, intent_res.confidence, entities, resolved_pet,
                attribute="breed", label="breed",
            )

        if intent == "pet_vaccination":
            return self._handle_unspecified_pet_attribute(
                ctx, text, intent, intent_res.confidence, entities, resolved_pet,
                attribute="vaccination_status", label="vaccination status",
            )

        if intent == "pet_health":
            return self._handle_pet_health(ctx, text, intent_res.confidence, entities, resolved_pet)

        if intent == "adoption_status":
            return self._handle_adoption_status(ctx, text, intent_res.confidence, entities, resolved_pet)

        if intent == "contact_information":
            return self._handle_contacts(ctx, text, intent_res.confidence, entities)

        if intent == "adoption_requirements":
            return self._handle_requirements(ctx, text, intent_res.confidence, entities)

        if intent == "adoption_process":
            return self._handle_process(ctx, text, intent_res.confidence, entities)

        if intent == "pet_registration":
            return self._handle_registration(ctx, text, intent_res.confidence, entities)

        if intent in ("pet_care", "pet_feeding", "pet_grooming"):
            return self._handle_care(ctx, text, intent, intent_res.confidence, entities)

        if intent == "pet_adoption":
            return self._handle_pet_profiles(ctx, text, intent_res.confidence, entities, resolved_pet)

        # Fallback if an intent has no specific handler
        reply = (
            "I do not have enough facts in my local knowledge base to answer that question accurately. "
            "Try asking about Buddy, Luna, Max, Ruby, Milo, Cleo, adoption requirements, or basic pet care."
        )
        trace = ReasoningTrace(
            query=text,
            intent=intent,
            confidence=intent_res.confidence,
            entities=entities,
            inference_mode="knowledge_lookup",
            conclusion_status="UNSPECIFIED",
            conclusion_summary="No matching rule or fact found in knowledge base.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    # ------------------------------------------------------------------
    # Proof helper: run backward chaining and report what it shows
    # ------------------------------------------------------------------

    def _proof_fields(self, *goals: Atom, extra_facts: list[Atom] | None = None) -> dict[str, Any]:
        """Try to prove each goal with backward_chain() and describe the result.

        Many PawConnect rules (R01, R02, R05, R11-R13, R15-R17) need facts that the
        guide deliberately leaves unspecified, such as vaccination status or real
        availability. Running them still matters: the failed proof is the evidence
        that the bot is not inventing an answer. "rules_examined" lists only the rules
        that could conclude each goal (the goal's rule-dependency chain).
        """
        rules = get_all_rules()
        facts = self.kb.working_facts(extra_facts) if extra_facts else self.kb.facts
        tried: list[str] = []
        fired: list[str] = []
        subs: list[dict[str, Any]] = []
        missing: list[str] = []
        steps: list[str] = []
        for goal in goals:
            result = backward_chain(goal, facts, rules)
            predicates = {goal[0]}
            changed = True
            while changed:
                changed = False
                for rule in rules:
                    if rule.head[0] in predicates and rule.rule_id not in tried:
                        tried.append(rule.rule_id)
                        predicates |= {atom[0] for atom in rule.body}
                        changed = True
            fired += [r for r in result.rules_fired if r not in fired]
            subs += result.substitutions
            if result.proved:
                steps.append(f"backward_chain({goal}) -> PROVED")
            else:
                gaps = [str(m) for m in result.missing_predicates]
                missing += [g for g in gaps if g not in missing]
                steps.append(
                    f"backward_chain({goal}) -> NOT proved (no fact for {', '.join(gaps[:2]) or 'any premise'})"
                )
        return {
            "inference_mode": "backward_chaining",
            "goal": goals[0],
            "rules_examined": tried,
            "rules_fired": fired,
            "substitutions": subs,
            "missing_information": missing,
            "intermediate_conclusions": steps,
        }

    # ------------------------------------------------------------------
    # Intent Handlers
    # ------------------------------------------------------------------

    def _handle_special_question(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
        resolved_pet: str | None,
    ) -> ChatbotReply | None:
        """Unknown pet names, personality questions and 'is X adopted?'."""
        lower = text.lower().strip()
        if lower.startswith("why"):
            return None

        def finish(reply: str, intent: str, status: str, facts: list, **extra: Any) -> ChatbotReply:
            trace = ReasoningTrace(
                query=text, intent=intent, confidence=confidence, entities=entities,
                inference_mode=extra.pop("mode", extra.pop("inference_mode", "knowledge_lookup")), initial_facts=facts,
                conclusion_status=status, conclusion_summary=reply, **extra,
            )
            self.dialogue.record_turn(ctx, text, reply, trace)
            return ChatbotReply(reply=reply, trace=trace)

        # 1. A name that is not in the knowledge base.
        # Only clear name positions are checked, so ordinary words are not read as names.
        name_match = re.search(
            r"(?:how old is|tell me about|can i adopt|what breed is)\s+([a-z]+)\s*[?.!]*$"
            r"|^is\s+([a-z]+)\s+(?:vaccinated|adopted|available|calm|neutered|healthy)\b",
            lower,
        )
        common = {"he", "she", "it", "they", "that", "this", "the", "a", "an", "my", "your", "there",
                  "any", "one", "him", "her", "them", "pet", "pets", "dog", "dogs", "cat", "cats", "adoption",
                  "today", "now", "online", "here", "vaccination", "care", "grooming", "feeding",
                  "training", "registration", "shelter", "anyone", "another"}
        if name_match and not entities.get("species"):
            name = name_match.group(1) or name_match.group(2)
            if name not in common and not self.kb.resolve_pet_name(name):
                names = ", ".join(self.kb.list_pets())
                return finish(
                    f"I have no record of '{name.title()}'. The sample pets are {names}.",
                    "unknown_or_unsupported", "UNSPECIFIED", [],
                )

        # 2. Adopted status is not recorded for any pet.
        if resolved_pet and re.search(r"\badopted\b", lower):
            return finish(
                f"Whether {resolved_pet} has been adopted is not recorded. {resolved_pet} is a fictional "
                "sample profile and real availability is unspecified.",
                "adoption_status", "UNSPECIFIED", [("unspecified", resolved_pet, "real_availability")],
                **self._proof_fields(("not_available_for_display", resolved_pet), ("display_for_adoption", resolved_pet)),
            )

        # 3. Availability of one named pet.
        if len(entities.get("pets") or []) == 1 and re.match(r"is\s+\w+\s+(?:still\s+)?available\b", lower):
            pet = entities["pets"][0]
            return finish(
                f"{pet} is a fictional sample profile. Real availability is unspecified.",
                "pet_availability", "UNSPECIFIED", [("unspecified", pet, "real_availability")],
                **self._proof_fields(("display_for_adoption", pet), ("not_available_for_display", pet)),
            )

        # 4. Compatibility with children or other animals is not recorded.
        if resolved_pet and re.search(
            r"\b(?:good|ok|okay|safe|friendly|fine)\s+with\b|\bget\s+along\b|\b(?:kids|children|child|toddlers?|babies)\b"
            r"|\bother\s+(?:pets|dogs|cats|animals)\b",
            lower,
        ):
            attribute = (
                "compatibility_with_children"
                if re.search(r"\b(?:kids|children|child|toddlers?|babies|family)\b", lower)
                else "compatibility_with_other_animals"
            )
            label = "children" if attribute.endswith("children") else "other animals"
            return finish(
                f"How {resolved_pet} gets along with {label} is not recorded, so I can't say either way. "
                f"{resolved_pet} is a fictional sample profile. A real shelter can arrange a supervised meeting "
                "and share what staff have observed.",
                "adoption_eligibility", "UNSPECIFIED", [("unspecified", resolved_pet, attribute)],
            )

        # 5. Personality questions.
        traits = {str(f[2]) for f in self.kb.get_facts("personality")}
        trait = next((t for t in traits if re.search(rf"\b{t.replace('_', ' ')}\b", lower)), None)
        if trait is None and re.search(r"\bcalm\b", lower):
            trait = "relaxed"  # "calm" is treated as the recorded trait "relaxed"
        if trait is None and re.search(r"\bshy\b", lower) and entities.get("pets"):
            trait = "initially_shy"
        if trait is None:
            return None

        label = trait.replace("_", " ")
        if entities.get("pets"):
            pet = entities["pets"][0]
            fact = ("personality", pet, trait)
            recorded = [str(f[2]).replace("_", " ") for f in self.kb.find_facts("personality", pet, None)]
            if self.kb.has_fact(fact):
                return finish(f"Yes, {pet} is recorded as {label}.", "pet_adoption", "FACT_FOUND", [fact])
            return finish(
                f"{pet} is not recorded as {label}. Recorded personality: {', '.join(recorded)}.",
                "pet_adoption", "UNSPECIFIED", self.kb.find_facts("personality", pet, None),
            )

        species = entities.get("species") or []
        goal = ("recommended_pet", "?pet", species[0] if len(species) == 1 else "?species", trait)
        result = backward_chain(goal, self.kb.facts, get_all_rules())
        matches = [f[1] for f in self.kb.find_facts("personality", None, trait)
                   if not species or self.kb.get_pet_profile(f[1])["species"] in species]
        reply = (
            f"Sample pets recorded as {label}: {', '.join(matches)}. Real availability is unspecified."
            if matches else f"No matching sample pet is recorded as {label}."
        )
        return finish(
            reply, "pet_adoption", "FACT_FOUND" if matches else "UNSPECIFIED",
            [("personality", m, trait) for m in matches], mode="backward_chaining", goal=goal,
            rules_examined=["R20"], rules_fired=result.rules_fired,
            substitutions=result.substitutions,
        )

    def _handle_why(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
        resolved_pet: str | None,
    ) -> ChatbotReply:
        # Handle direct "Why is Buddy available..." style questions if no prior trace or if pet named explicitly.
        if resolved_pet and re.search(r"\bavailable|availability\b", text, re.IGNORECASE):
            pet_facts = [
                f for f in self.kb.facts
                if len(f) >= 2 and f[1] == resolved_pet and f[0] in ("pet", "pet_id", "is_fictional_sample", "unspecified")
            ]
            reply = (
                f"{resolved_pet} is one of PawConnect's six fictional sample profiles "
                f"(facts: {('pet', resolved_pet, self.kb.get_pet_profile(resolved_pet)['species'])} and "
                f"{('is_fictional_sample', resolved_pet)}), so you can discuss {resolved_pet}'s profile as an example. "
                f"However, real shelter availability is recorded as {('unspecified', resolved_pet, 'real_availability')} "
                "and sample pets cannot be reserved."
            )
            trace = ReasoningTrace(
                query=text,
                intent="why_explanation",
                confidence=confidence,
                entities=entities,
                inference_mode="explanation_lookup",
                initial_facts=pet_facts[:6],
                conclusion_status="EXPLAINED",
                conclusion_summary=f"Explained sample profile and unspecified real availability for {resolved_pet}.",
            )
            self.dialogue.record_turn(ctx, text, reply, trace)
            return ChatbotReply(reply=reply, trace=trace)

        reply = ExplanationFacility.format_why_answer(ctx.last_trace, text)
        trace = ReasoningTrace(
            query=text,
            intent="why_explanation",
            confidence=confidence,
            entities=entities,
            inference_mode="explanation_lookup",
            initial_facts=ctx.last_trace.initial_facts if ctx.last_trace else [],
            rules_examined=ctx.last_trace.rules_examined if ctx.last_trace else [],
            rules_fired=ctx.last_trace.rules_fired if ctx.last_trace else [],
            substitutions=ctx.last_trace.substitutions if ctx.last_trace else [],
            conclusion_status="EXPLAINED",
            conclusion_summary="Displayed the reasoning trace for the previous response.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_availability_or_species(
        self,
        ctx: SessionContext,
        text: str,
        intent: str,
        confidence: float,
        entities: dict[str, Any],
    ) -> ChatbotReply:
        species = None
        if intent == "dog_adoption" or entities.get("species") == ["dog"]:
            species = "dog"
        elif intent == "cat_adoption" or entities.get("species") == ["cat"]:
            species = "cat"

        pets = self.kb.list_pets(species)
        rules = get_all_rules()
        bc_goal: Atom | None = None
        if species == "dog":
            bc_goal = ("is_dog", "?pet")
        elif species == "cat":
            bc_goal = ("is_cat", "?pet")

        bc_res = backward_chain(bc_goal, self.kb.facts, rules) if bc_goal else None
        search = self._proof_fields(("include_in_search", "?pet", species or "?species"))

        lines = []
        facts_used: list[Atom] = []
        for name in pets:
            prof = self.kb.get_pet_profile(name)
            if not prof:
                continue
            facts_used.append(("pet", name, prof["species"]))
            facts_used.append(("age", name, prof["age"]))
            facts_used.append(("unspecified", name, "real_availability"))
            pers = ", ".join(p.replace("_", " ") for p in prof["personalities"])
            lines.append(f"- {name} ({prof['pet_id']}): {prof['species']}, {prof['age']} yrs, {prof['size']}, {pers}")

        heading = (
            f"PawConnect has {len(pets)} fictional sample {species or 'pet'} profiles:"
            if pets else "No sample pets matched."
        )
        reply = (
            f"{heading}\n"
            + "\n".join(lines)
            + "\n\nNote: These are fictional sample profiles—real shelter availability cannot be confirmed and sample pets cannot be reserved."
        )
        trace = ReasoningTrace(
            query=text,
            intent=intent,
            confidence=confidence,
            entities=entities,
            inference_mode="backward_chaining" if bc_res else "knowledge_lookup",
            goal=bc_goal,
            initial_facts=facts_used,
            rules_examined=(["R03"] if species == "dog" else ["R04"] if species == "cat" else []) + search["rules_examined"],
            rules_fired=bc_res.rules_fired if bc_res else [],
            substitutions=bc_res.substitutions if bc_res else [],
            intermediate_conclusions=search["intermediate_conclusions"],
            missing_information=search["missing_information"],
            conclusion_status="FACT_FOUND",
            conclusion_summary=f"Listed {len(pets)} sample profiles and noted real availability is unspecified.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_pet_profiles(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
        resolved_pet: str | None,
    ) -> ChatbotReply:
        pets_requested = entities.get("pets") or ([resolved_pet] if resolved_pet else [])
        if not pets_requested:
            # Comparison or general profile browse
            return self._handle_availability_or_species(ctx, text, "pet_availability", confidence, entities)

        facts_used: list[Atom] = []
        blocks: list[str] = []
        for name in pets_requested:
            prof = self.kb.get_pet_profile(name)
            if not prof:
                continue
            facts_used.extend([
                ("pet", name, prof["species"]),
                ("age", name, prof["age"]),
                ("size", name, prof["size"]),
                ("is_fictional_sample", name),
            ])
            pers = ", ".join(p.replace("_", " ") for p in prof["personalities"])
            prefs = ", ".join(p.replace("_", " ") for p in prof["preferences"])
            plan = ", ".join(p.replace("_", " ") for p in prof["planning_considerations"])
            blocks.append(
                f"{name} ({prof['pet_id']}, fictional sample {prof['species']}): "
                f"Age {prof['age']} years, size {prof['size']}. "
                f"Personality: {pers}. Preferences: {prefs}. Planning: {plan}."
            )

        reply = "\n".join(blocks) + (
            "\n\nUnspecified for all sample pets: breed, sex, medical/vaccination history, "
            "alone-time tolerance, compatibility, and real availability."
        )
        trace = ReasoningTrace(
            query=text,
            intent="pet_adoption",
            confidence=confidence,
            entities=entities,
            inference_mode="knowledge_lookup",
            initial_facts=facts_used,
            conclusion_status="FACT_FOUND",
            conclusion_summary=f"Retrieved profile facts for {', '.join(pets_requested)}.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_pet_age(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
        resolved_pet: str | None,
    ) -> ChatbotReply:
        if resolved_pet:
            prof = self.kb.get_pet_profile(resolved_pet)
            if prof and prof["age"] is not None:
                fact = ("age", resolved_pet, prof["age"])
                reply = f"{resolved_pet} (fictional sample {prof['species']}) is {prof['age']} years old."
                trace = ReasoningTrace(
                    query=text,
                    intent="pet_age",
                    confidence=confidence,
                    entities=entities,
                    inference_mode="knowledge_lookup",
                    initial_facts=[fact, ("pet", resolved_pet, prof["species"])],
                    conclusion_status="FACT_FOUND",
                    conclusion_summary=f"Found age={prof['age']} for {resolved_pet}.",
                )
                self.dialogue.record_turn(ctx, text, reply, trace)
                return ChatbotReply(reply=reply, trace=trace)

        age_facts = self.kb.get_facts("age")
        summary = ", ".join(f"{f[1]} ({f[2]} yrs)" for f in age_facts)
        reply = f"Here are the ages of PawConnect's six fictional sample pets: {summary}."
        trace = ReasoningTrace(
            query=text,
            intent="pet_age",
            confidence=confidence,
            entities=entities,
            inference_mode="knowledge_lookup",
            initial_facts=age_facts,
            conclusion_status="FACT_FOUND",
            conclusion_summary="Listed ages for all six sample pets.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_unspecified_pet_attribute(
        self,
        ctx: SessionContext,
        text: str,
        intent: str,
        confidence: float,
        entities: dict[str, Any],
        resolved_pet: str | None,
        attribute: str,
        label: str,
    ) -> ChatbotReply:
        target = resolved_pet or "Buddy"
        fact = ("unspecified", target, attribute) if resolved_pet else None
        relevant_facts = [fact] if fact and self.kb.has_fact(fact) else self.kb.find_facts("unspecified", None, attribute)
        subject = f"{resolved_pet}'s {label}" if resolved_pet else f"Pet {label} information"
        proof: dict[str, Any] = {}
        if attribute == "vaccination_status":
            proof = self._proof_fields(("vaccination_verifiable", target), ("vaccination_required", target))
        reply = (
            f"{subject} is unspecified in PawConnect's knowledge base. "
            "Our guide explicitly states that breed, sex, exact weight, medical history, "
            "vaccination or neutering status, dietary requirements, alone-time tolerance, "
            "compatibility, and real availability are not provided for any of the six sample pets. "
            "Ask a real shelter for verified records."
        )
        trace = ReasoningTrace(
            query=text,
            intent=intent,
            confidence=confidence,
            entities=entities,
            inference_mode=proof.get("inference_mode", "knowledge_lookup"),
            goal=proof.get("goal"),
            rules_examined=proof.get("rules_examined", []),
            rules_fired=proof.get("rules_fired", []),
            intermediate_conclusions=proof.get("intermediate_conclusions", []),
            missing_information=proof.get("missing_information", []),
            initial_facts=relevant_facts[:6],
            conclusion_status="UNSPECIFIED",
            conclusion_summary=f"Attribute '{attribute}' is explicitly recorded as unspecified in KB.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_pet_health(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
        resolved_pet: str | None,
    ) -> ChatbotReply:
        facts_used = self.kb.get_facts("medical_policy") + [
            ("policy", "can_diagnose_or_prescribe", False),
        ]
        target_pet = resolved_pet or "Buddy"
        bc_res = backward_chain(("report_health_unavailable", target_pet), self.kb.facts, get_all_rules())
        details = self._proof_fields(("can_provide_health_details", target_pet))
        safe_parts: list[str] = []
        if entities.get("care_topic") == "cat_setup":
            safe_parts.append(self.kb.reference_texts["cat_setup"])
        medical_msg = self.kb.reference_texts["medical_boundary"]
        if re.search(r"\b(neuter|spay|medical\s+history|vaccin)\b", text, re.IGNORECASE):
            pet_note = (
                f"For {resolved_pet or 'all sample pets'}, medical history, neutering, and vaccination status are unspecified."
            )
            reply = f"{pet_note}\n\n{medical_msg}"
        elif safe_parts:
            reply = f"{safe_parts[0]}\n\n{medical_msg}"
        else:
            reply = medical_msg

        trace = ReasoningTrace(
            query=text,
            intent="pet_health",
            confidence=confidence,
            entities=entities,
            inference_mode="backward_chaining",
            goal=("report_health_unavailable", target_pet),
            initial_facts=facts_used + [("unspecified", target_pet, "medical_history")],
            rules_examined=details["rules_examined"] + ["R14"],
            rules_fired=bc_res.rules_fired,
            substitutions=bc_res.substitutions,
            intermediate_conclusions=details["intermediate_conclusions"]
            + [f"backward_chain(('report_health_unavailable', '{target_pet}')) -> PROVED by R14"],
            missing_information=details["missing_information"],
            conclusion_status="BOUNDARY_REFERRAL",
            conclusion_summary="Refused diagnosis/medicine/dosage and referred health concerns to a veterinarian.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_adoption_status(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
        resolved_pet: str | None,
    ) -> ChatbotReply:
        facts = [
            ("policy", "can_reserve_sample_pet", False),
            ("policy", "can_approve_adoption", False),
        ]
        if resolved_pet:
            facts.append(("unspecified", resolved_pet, "real_availability"))
        reply = (
            "PawConnect cannot check real adoption status, reserve a sample pet, or approve applications. "
            "All six profiles are fictional examples and real availability is unspecified."
        )
        proof = self._proof_fields(("adoption_can_complete", "user", resolved_pet or "?pet"))
        trace = ReasoningTrace(
            query=text,
            intent="adoption_status",
            confidence=confidence,
            entities=entities,
            inference_mode=proof["inference_mode"],
            goal=proof["goal"],
            rules_examined=proof["rules_examined"],
            rules_fired=proof["rules_fired"],
            intermediate_conclusions=proof["intermediate_conclusions"],
            missing_information=proof["missing_information"],
            initial_facts=facts,
            conclusion_status="UNSPECIFIED",
            conclusion_summary="Reported that reservations and real adoption status are not supported.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_contacts(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
    ) -> ChatbotReply:
        facts = self.kb.get_facts("shelter_info_unspecified")[:5]
        reply = self.kb.reference_texts["contacts"]
        trace = ReasoningTrace(
            query=text,
            intent="contact_information",
            confidence=confidence,
            entities=entities,
            inference_mode="knowledge_lookup",
            initial_facts=facts,
            conclusion_status="UNSPECIFIED",
            conclusion_summary="Shelter address, phone, timetable, and staff contacts are unspecified.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_requirements(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
    ) -> ChatbotReply:
        topic = entities.get("care_topic")
        if topic == "fees":
            reply = self.kb.reference_texts["fees_and_reservations"]
            facts = [
                ("shelter_info_unspecified", "adoption_fee"),
                ("policy", "can_reserve_sample_pet", False),
            ]
            status = "UNSPECIFIED"
        elif topic == "costs":
            reply = self.kb.reference_texts["costs"]
            facts = self.kb.get_facts("cost_category")
            status = "FACT_FOUND"
        else:
            reply = self.kb.reference_texts["adoption_eligibility"]
            facts = [("policy", "minimum_applicant_age", 18)] + self.kb.get_facts("readiness_factor")
            status = "FACT_FOUND"

        trace = ReasoningTrace(
            query=text,
            intent="adoption_requirements",
            confidence=confidence,
            entities=entities,
            inference_mode="knowledge_lookup",
            initial_facts=facts,
            conclusion_status=status,
            conclusion_summary="Provided adoption requirements / cost categories from the knowledge base.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_process(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
    ) -> ChatbotReply:
        if entities.get("care_topic") == "return_policy":
            reply = self.kb.reference_texts["return_policy"]
            facts = self.kb.get_facts("return_policy") + self.kb.get_facts("welfare_rule")
        else:
            reply = self.kb.reference_texts["adoption_process"]
            facts = self.kb.get_facts("adoption_stage")

        trace = ReasoningTrace(
            query=text,
            intent="adoption_process",
            confidence=confidence,
            entities=entities,
            inference_mode="knowledge_lookup",
            initial_facts=facts,
            conclusion_status="FACT_FOUND",
            conclusion_summary="Explained PawConnect's five sample adoption stages / return policy.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_registration(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
    ) -> ChatbotReply:
        reply = (
            "PawConnect cannot process adoption registrations, collect personal details, or book appointments. "
            + self.kb.reference_texts["adoption_process"]
        )
        proof = self._proof_fields(("application_recorded", "user", "?pet"))
        trace = ReasoningTrace(
            query=text,
            intent="pet_registration",
            confidence=confidence,
            entities=entities,
            inference_mode=proof["inference_mode"],
            goal=proof["goal"],
            rules_examined=proof["rules_examined"],
            rules_fired=proof["rules_fired"],
            intermediate_conclusions=proof["intermediate_conclusions"],
            missing_information=proof["missing_information"],
            initial_facts=[("policy", "can_approve_adoption", False), ("policy", "can_collect_personal_details", False)],
            conclusion_status="BOUNDARY_REFERRAL",
            conclusion_summary="Explained that registration/booking cannot be done through PawConnect.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    def _handle_care(
        self,
        ctx: SessionContext,
        text: str,
        intent: str,
        confidence: float,
        entities: dict[str, Any],
    ) -> ChatbotReply:
        topic = entities.get("care_topic")
        sources: list[str] = []
        bc_goal: Atom | None = None
        if intent == "pet_feeding":
            reply = self.kb.reference_texts["feeding_guidance"]
            sources = ["CARE-1", "CARE-2", "DOG-1"]
            bc_goal = ("can_provide_feeding_info", "?topic")
        elif intent == "pet_grooming":
            reply = (
                "Grooming is part of everyday responsible pet care and ongoing budget planning [CARE-1]. "
                "Specific grooming routines depend on the individual dog or cat and should be confirmed with a shelter or groomer."
            )
            sources = ["CARE-1"]
            bc_goal = ("can_provide_grooming_info", "?topic")
        elif topic in self.kb.reference_texts:
            reply = self.kb.reference_texts[str(topic)]
            sources = re.findall(r"\[([A-Z]+-\d+(?:,\s*[A-Z]+-\d+)*)\]", reply)
        else:
            reply = self.kb.reference_texts["everyday_care"]
            sources = ["CARE-1"]

        bc_res = backward_chain(bc_goal, self.kb.facts, get_all_rules()) if bc_goal else None
        facts = self.kb.get_facts("care_requirement")[:6]
        trace = ReasoningTrace(
            query=text,
            intent=intent,
            confidence=confidence,
            entities=entities,
            inference_mode="backward_chaining" if bc_res else "knowledge_lookup",
            goal=bc_goal,
            initial_facts=facts,
            rules_examined=bc_res.rules_examined if bc_res else [],
            rules_fired=bc_res.rules_fired if bc_res else [],
            substitutions=bc_res.substitutions if bc_res else [],
            sources=sources,
            conclusion_status="FACT_FOUND",
            conclusion_summary="Returned cited non-medical care guidance from the knowledge base.",
        )
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace)

    # ------------------------------------------------------------------
    # Rule-Based Inference + Missing-Info Follow-Up Flow
    # ------------------------------------------------------------------

    def _handle_eligibility_or_readiness(
        self,
        ctx: SessionContext,
        text: str,
        confidence: float,
        entities: dict[str, Any],
        resolved_pet: str | None,
        query: str | None = None,
    ) -> ChatbotReply:
        # Handle explicit unspecified boundary checks (alone-time / compatibility)
        if re.search(r"\b(alone|hours|live\s+with|children|kids|another\s+pet)\b", text, re.IGNORECASE):
            attr = "alone_time_tolerance" if re.search(r"\balone|hours\b", text, re.IGNORECASE) else "compatibility_with_children"
            return self._handle_unspecified_pet_attribute(
                ctx, text, "adoption_eligibility", confidence, entities, resolved_pet,
                attribute=attr, label=attr.replace("_", " "),
            )

        # Starting again: "not sure" answers from earlier are asked again.
        ctx.answered_slots -= ctx.unsure_slots
        ctx.unsure_slots.clear()
        remembered = [s for s in ELIGIBILITY_SLOT_ORDER if s in ctx.answered_slots]

        # Read anything already stated, e.g. "I'm 20 and my landlord allows pets. Can I adopt?"
        stated = self.dialogue.extract_slot_answers(ctx, text)

        ctx.clear_pending()
        ctx.pending_goal_pet = resolved_pet
        ctx.pending_intent = "adoption_eligibility"
        ctx.pending_query = query or text
        lines: list[str] = []
        if stated:
            lines.append("Noted: " + "; ".join(SLOT_LABELS[s] for s in ELIGIBILITY_SLOT_ORDER if s in stated) + ".")
        reused = [s for s in remembered if s not in stated]
        if reused:
            lines.append("I'm reusing what you told me earlier in this chat.")
        return self._continue_eligibility_flow(
            ctx, text, note="Started eligibility check", confidence=confidence, entities=entities,
            intro=True, prefix_lines=lines,
        )

    def _continue_eligibility_flow(
        self,
        ctx: SessionContext,
        text: str,
        note: str,
        confidence: float = 0.9,
        entities: dict[str, Any] | None = None,
        intro: bool = False,
        prefix_lines: list[str] | None = None,
    ) -> ChatbotReply:
        """Ask the next missing readiness question, or run backward chaining when done.

        Questions stop early as soon as one required condition fails, because rule R09
        needs every condition: asking the rest could not change the answer.
        """
        entities = entities or {"pets": [ctx.pending_goal_pet] if ctx.pending_goal_pet else []}
        goal: Atom = ("eligible_for_adoption", "user")
        query = ctx.pending_query or text

        next_slot = None if ctx.denied_slots else ctx.next_missing_slot(ELIGIBILITY_SLOT_ORDER)
        if next_slot is not None:
            ctx.pending_slot = next_slot
            ctx.clarify_attempts = 0
            total = len(ELIGIBILITY_SLOT_ORDER)
            number = len(ctx.answered_slots.intersection(ELIGIBILITY_SLOT_ORDER)) + 1
            parts: list[str] = []
            if intro:
                for_pet = f" for {ctx.pending_goal_pet}" if ctx.pending_goal_pet else ""
                parts.append(
                    f"Let's check PawConnect's sample adoption readiness{for_pet}. "
                    "I need a few facts from you first (say \"stop\" at any time)."
                )
            parts.extend(prefix_lines or [])
            parts.append(f"Question {number} of {total}: {FOLLOWUP_QUESTIONS[next_slot]}")
            trace = ReasoningTrace(
                query=query,
                intent="adoption_eligibility",
                confidence=confidence,
                entities=entities,
                inference_mode="dialogue_slot_filling",
                goal=goal,
                initial_facts=list(ctx.user_facts),
                missing_information=[next_slot],
                intermediate_conclusions=[note] if note else [],
                conclusion_status="NEED_INFO",
                conclusion_summary=(
                    f"Requested missing precondition '{next_slot}' from the user. {FOLLOWUP_REASONS[next_slot]}"
                ),
            )
            reply = "\n".join(parts)
            self.dialogue.record_turn(ctx, text, reply, trace)
            quick = AGE_QUICK_REPLIES if next_slot == "applicant_age" else YES_NO_QUICK_REPLIES
            return ChatbotReply(reply=reply, trace=trace, awaiting_followup=True, quick_replies=list(quick))

        # Every answer is in (or one failed) -> run the student-implemented backward_chain().
        working_facts = self.kb.working_facts(ctx.user_facts)
        rules = get_all_rules()
        try:
            bc_result: InferenceResult = backward_chain(goal, working_facts, rules)
        except NotImplementedError as exc:
            ctx.clear_pending()
            reply = (
                "All readiness details were collected, but backward_chain() / unify() in "
                "phase2/inference_engine.py still has a TODO placeholder."
            )
            trace = ReasoningTrace(
                query=query, intent="adoption_eligibility", confidence=confidence, entities=entities,
                inference_mode="todo_pending", goal=goal, initial_facts=list(ctx.user_facts),
                intermediate_conclusions=[str(exc)], conclusion_status="ENGINE_TODO",
                conclusion_summary="Awaiting student implementation of unify() and backward_chain().",
            )
            self.dialogue.record_turn(ctx, text, reply, trace)
            return ChatbotReply(reply=reply, trace=trace)

        fc_note = ""
        try:
            fc_result = forward_chain(working_facts, rules, goal=goal)
            fc_note = f" Forward chaining derived {len(fc_result.derived_facts)} fact(s)."
        except NotImplementedError:
            pass

        pet = ctx.pending_goal_pet
        denied = [s for s in ELIGIBILITY_SLOT_ORDER if s in ctx.denied_slots]
        r10_fired: list[str] = []
        r10_subs: list[dict[str, Any]] = []
        if denied:
            failed = [("failed_requirement", "user", slot) for slot in denied]
            r10 = backward_chain(("not_currently_eligible", "user"), working_facts + failed, rules)
            if r10.proved:
                r10_fired, r10_subs = r10.rules_fired, r10.substitutions
        unsure = [s for s in ELIGIBILITY_SLOT_ORDER if s in ctx.unsure_slots]
        if bc_result.proved:
            pet_note = (
                f"{pet} is a fictional sample pet, so real availability and formal approval cannot be given by PawConnect."
                if pet
                else "PawConnect cannot formally approve an application; a real shelter does its own suitability review."
            )
            reply = (
                "Yes — you meet all five conditions of PawConnect's sample readiness checklist "
                "(age 18+, household agreement, permission to keep a pet, suitable space and daily time, "
                f"and an ongoing budget). {pet_note}\n\nAsk \"Why?\" to see the rules and facts I used."
            )
            status = "PROVED_YES"
        elif "applicant_age" in denied:
            reply = (
                "No — PawConnect's sample policy needs applicants to be at least 18, and you told me you are under 18, "
                "so rule R06 (and therefore R09) cannot be satisfied. A parent or guardian aged 18+ would need to "
                "lead the adoption. Ask \"Why?\" to see the reasoning."
            )
            status = "PROVED_NO"
        elif denied:
            labels = ", ".join(SLOT_LABELS[s] for s in denied)
            reply = (
                f"Not yet — the sample checklist (rule R09) needs every condition, and this one is missing: {labels}. "
                "Because one required condition failed, I stopped asking the remaining questions. "
                "Once that changes, ask \"Am I eligible?\" again. Ask \"Why?\" to see the reasoning."
            )
            status = "PROVED_NO"
        elif unsure:
            labels = ", ".join(SLOT_LABELS[s] for s in unsure)
            reply = (
                f"I can't confirm your readiness yet, because this is still unconfirmed: {labels}. "
                "I only answer from facts I know, so I won't guess. Once you have checked, "
                "ask \"Am I eligible?\" again and I'll ask about it."
            )
            status = "NOT_PROVED"
        else:
            reply = "No — the inference engine could not prove basic adoption readiness from the current facts."
            status = "PROVED_NO"

        trace = ReasoningTrace(
            query=query,
            intent="adoption_eligibility",
            confidence=confidence,
            entities=entities,
            inference_mode="backward_chaining",
            goal=goal,
            initial_facts=list(ctx.user_facts) + [("policy", "minimum_applicant_age", 18)]
            + [("failed_requirement", "user", slot) for slot in denied],
            rules_examined=["R06", "R07", "R08", "R09"] + (["R10"] if denied else []),
            rules_fired=bc_result.rules_fired + r10_fired,
            substitutions=bc_result.substitutions + r10_subs,
            intermediate_conclusions=[f"{step.rule_id}: {step.goal}" for step in bc_result.proof_steps]
            + (["R10: ('not_currently_eligible', 'user') PROVED from failed_requirement"] if r10_fired else []),
            missing_information=denied + unsure,
            conclusion_status=status,
            conclusion_summary=f"backward_chain({goal}) returned proved={bc_result.proved}.{fc_note}",
        )
        ctx.clear_pending()
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(reply=reply, trace=trace, quick_replies=["Why?"])

    # ------------------------------------------------------------------
    # Pending follow-up replies (eligibility, recommendation, offers)
    # ------------------------------------------------------------------

    def _handle_pending_reply(self, ctx: SessionContext, text: str) -> ChatbotReply | None:
        """Route a reply while a follow-up question is open. None means "new topic"."""
        slot = ctx.pending_slot or ""
        if slot == "offer_eligibility":
            from dialogue_manager import NO_PATTERN, YES_PATTERN

            if NO_PATTERN.search(text):
                ctx.clear_pending()
                return self._simple_reply(
                    ctx, text, "small_talk",
                    "No problem. You can ask about any sample pet, daily care, or costs whenever you like.",
                    "SMALL_TALK",
                )
            if YES_PATTERN.search(text):
                pet = ctx.pending_goal_pet
                ctx.clear_pending()
                for_pet = f" {pet}" if pet else ""
                return self._handle_eligibility_or_readiness(
                    ctx, text, 0.9, {"pets": [pet] if pet else []}, pet,
                    query=f"Can I adopt{for_pet or ' a pet'}?",
                )
            return None

        if slot.startswith("rec_"):
            parsed = self.dialogue.parse_recommendation_answer(ctx, text)
            question = RECOMMENDATION_QUESTIONS.get(slot, "")
            quick = RECOMMENDATION_QUICK_REPLIES.get(slot, [])
        else:
            parsed = self.dialogue.parse_followup_answer(ctx, text)
            question = FOLLOWUP_QUESTIONS.get(slot, "")
            quick = AGE_QUICK_REPLIES if slot == "applicant_age" else YES_NO_QUICK_REPLIES

        if parsed.outcome == "switch":
            return None
        if parsed.outcome == "cancel":
            ctx.clear_pending()
            return self._simple_reply(
                ctx, text, "small_talk",
                "Okay, I've stopped that check. What else would you like to know?",
                "CANCELLED",
            )
        if parsed.outcome == "why":
            reason = FOLLOWUP_REASONS.get(slot) or (
                "Each answer narrows the six sample pets down using rules R21 and R22, "
                "so I only recommend pets whose recorded facts match what you want."
            )
            return self._simple_reply(
                ctx, text, "why_explanation", f"{reason}\n\n{question}", "EXPLAINED",
                awaiting=True, quick=quick, record_trace=False,
            )
        if parsed.outcome == "unclear":
            ctx.clarify_attempts += 1
            if ctx.clarify_attempts > 2:
                return None  # give up gracefully and treat it as a new message
            hint = "Please reply yes, no or not sure" if not slot.startswith("rec_") else "Please pick one of the options"
            return self._simple_reply(
                ctx, text, ctx.pending_intent or "adoption_eligibility",
                f"Sorry, I didn't quite catch that. {hint} (or say \"stop\").\n{question}",
                "NEED_INFO", awaiting=True, quick=quick, record_trace=False,
            )

        # Answered (or "not sure"): move the flow forward.
        if slot.startswith("rec_"):
            return self._continue_recommendation(ctx, text)
        extra = [SLOT_LABELS[s] for s in parsed.extra_slots if s in SLOT_LABELS]
        lines = ["Noted, I won't guess that one." if parsed.outcome == "unsure" else ""]
        if extra:
            lines.append("I also noted: " + "; ".join(extra) + ".")
        return self._continue_eligibility_flow(
            ctx, text, parsed.note, prefix_lines=[line for line in lines if line],
        )

    def _simple_reply(
        self,
        ctx: SessionContext,
        text: str,
        intent: str,
        reply: str,
        status: str,
        awaiting: bool = False,
        quick: list[str] | None = None,
        record_trace: bool = True,
    ) -> ChatbotReply:
        """Reply that uses no inference. record_trace=False keeps the previous
        reasoning trace, so a later "Why?" still explains the real answer."""
        trace = ReasoningTrace(
            query=text, intent=intent, confidence=0.95, inference_mode="dialogue",
            conclusion_status=status, conclusion_summary=reply.split("\n")[0],
        )
        if record_trace:
            self.dialogue.record_turn(ctx, text, reply, trace)
        else:
            ctx.messages.append({"role": "user", "content": text})
            ctx.messages.append({"role": "assistant", "content": reply})
        return ChatbotReply(reply=reply, trace=trace, awaiting_followup=awaiting, quick_replies=list(quick or []))

    def _handle_small_talk(
        self, ctx: SessionContext, text: str, confidence: float, entities: dict[str, Any],
    ) -> ChatbotReply:
        lower = text.lower()
        if re.search(r"\b(?:bye|goodbye|see\s+you|see\s+ya|cya|good\s+night)\b", lower):
            reply = "Goodbye! Good luck with your pet plans. Come back any time you have a question."
            quick: list[str] = []
        elif re.search(r"\b(?:help|menu|options|ask)\b", lower):
            reply = (
                "Here's what I can do, fully offline:\n"
                "- Help you choose: \"Which pet suits me?\" (I'll ask a few questions)\n"
                "- Check readiness: \"Am I eligible to adopt?\" (I'll ask up to five questions)\n"
                "- Pet facts: \"Tell me about Luna\", \"How old is Max?\"\n"
                "- Care: \"How do I prepare a room for a cat?\", \"Training basics\"\n"
                "- Planning: \"What costs should I plan for?\", \"What is the adoption process?\"\n"
                "After any answer, ask \"Why?\" to see the rules and facts I used."
            )
            quick = ["Which pet suits me?", "Am I eligible to adopt?", "Compare the dogs"]
        else:
            reply = "You're welcome! Is there anything else you'd like to know about the sample pets or pet care?"
            quick = ["Which pet suits me?", "Am I eligible to adopt?"]
        return self._simple_reply(ctx, text, "small_talk", reply, "SMALL_TALK", quick=quick)

    # ------------------------------------------------------------------
    # Recommendation dialogue ("Which pet suits me?")
    # ------------------------------------------------------------------

    def _mentions_recorded_trait(self, text: str) -> bool:
        lower = text.lower()
        traits = {str(f[2]) for f in self.kb.get_facts("personality")}
        return any(re.search(rf"\b{t.replace('_', ' ')}\b", lower) for t in traits)

    def _start_recommendation(
        self, ctx: SessionContext, text: str, confidence: float, entities: dict[str, Any],
    ) -> ChatbotReply:
        """Begin the recommendation dialogue, keeping any preferences already stated."""
        ctx.clear_pending()
        ctx.rec_prefs = {}
        species = read_species(text)
        energy = read_energy(text)
        size = read_size(text)
        if species:
            ctx.rec_prefs["rec_species"] = species
        if energy:
            ctx.rec_prefs["rec_energy"] = energy
        if size:
            ctx.rec_prefs["rec_size"] = size
        ctx.pending_intent = "pet_recommendation"
        ctx.pending_query = text
        return self._continue_recommendation(ctx, text, intro=True)

    def _recommendation_matches(self, prefs: dict[str, str]) -> tuple[list[str], Atom, InferenceResult]:
        """Prove matches_preferences(?pet, species, level, size) by backward chaining (R21, R22)."""
        def term(key: str, var: str) -> str:
            value = prefs.get(key)
            return var if value in (None, "either") else value

        goal: Atom = (
            "matches_preferences", "?pet",
            term("rec_species", "?species"), term("rec_energy", "?level"), term("rec_size", "?size"),
        )
        result = backward_chain(goal, self.kb.facts, get_all_rules())
        pets: list[str] = []
        for theta in result.substitutions:
            ground = substitute(goal, theta)
            if isinstance(ground, tuple) and isinstance(ground[1], str) and not ground[1].startswith("?"):
                if ground[1] not in pets:
                    pets.append(ground[1])
        order = self.kb.list_pets()
        pets.sort(key=lambda name: order.index(name) if name in order else len(order))
        return pets, goal, result

    def _continue_recommendation(self, ctx: SessionContext, text: str, intro: bool = False) -> ChatbotReply:
        prefs = ctx.rec_prefs
        query = ctx.pending_query or text

        # Ask species and energy first. Size is only asked if it would still narrow
        # the choice (more than two pets match), so the user never answers a useless question.
        next_slot = None
        for slot in ("rec_species", "rec_energy"):
            if slot not in prefs:
                next_slot = slot
                break
        if next_slot is None and "rec_size" not in prefs:
            candidates, _, _ = self._recommendation_matches(prefs)
            sizes = {self.kb.get_pet_profile(p)["size"] for p in candidates}
            if len(candidates) > 2 and len(sizes) > 1:
                next_slot = "rec_size"

        if next_slot is not None:
            ctx.pending_slot = next_slot
            ctx.clarify_attempts = 0
            parts = []
            if intro:
                parts.append("Happy to help you find a good match among the six sample pets! A couple of quick questions:")
            parts.append(RECOMMENDATION_QUESTIONS[next_slot])
            reply = "\n".join(parts)
            trace = ReasoningTrace(
                query=query, intent="pet_recommendation", confidence=0.9, entities={"preferences": dict(prefs)},
                inference_mode="dialogue_slot_filling",
                goal=("matches_preferences", "?pet", "?species", "?level", "?size"),
                missing_information=[next_slot], conclusion_status="NEED_INFO",
                conclusion_summary=f"Asked for '{next_slot}' to narrow the sample pets.",
            )
            self.dialogue.record_turn(ctx, text, reply, trace)
            return ChatbotReply(
                reply=reply, trace=trace, awaiting_followup=True,
                quick_replies=list(RECOMMENDATION_QUICK_REPLIES[next_slot]),
            )

        matches, goal, result = self._recommendation_matches(prefs)
        relaxed_note = ""
        if not matches and prefs.get("rec_size") not in (None, "either"):
            relaxed = {k: v for k, v in prefs.items() if k != "rec_size"}
            matches, goal, result = self._recommendation_matches(relaxed)
            relaxed_note = f"No sample pet matches the {prefs['rec_size']} size exactly, so I ignored size. "
        if not matches and prefs.get("rec_energy") not in (None, "either"):
            relaxed = {k: v for k, v in prefs.items() if k == "rec_species"}
            matches, goal, result = self._recommendation_matches(relaxed)
            relaxed_note = "No sample pet matches all of that exactly, so here are the closest by species. "

        wanted = []
        if prefs.get("rec_energy") not in (None, "either"):
            wanted.append(ENERGY_LABELS[prefs["rec_energy"]])
        if prefs.get("rec_size") not in (None, "either"):
            wanted.append(prefs["rec_size"])
        species_word = prefs.get("rec_species") if prefs.get("rec_species") not in (None, "either") else "pet"
        summary = " ".join(wanted + [species_word])

        lines = [f"{relaxed_note}Based on what you told me ({summary}), these sample pets match:"]
        facts_used: list[Atom] = []
        for name in matches:
            prof = self.kb.get_pet_profile(name)
            pers = ", ".join(p.replace("_", " ") for p in prof["personalities"])
            prefers = ", ".join(p.replace("_", " ") for p in prof["preferences"])
            lines.append(f"- {name}: {prof['size']} {prof['species']}, {prof['age']} yrs, {pers}. Enjoys: {prefers}.")
            facts_used += [("pet", name, prof["species"]), ("size", name, prof["size"])]
            facts_used += [("personality", name, t) for t in prof["personalities"]]
        lines.append(
            "\nThese are fictional sample profiles, so real availability is unspecified. Ask \"Why?\" to see the rules I used."
        )
        lines.append("Would you like me to check your adoption readiness next? (yes / no)")
        reply = "\n".join(lines)

        clean_subs = []
        for theta in result.substitutions:
            ground = substitute(goal, theta)
            binding = {var: val for var, val in zip(goal[1:], ground[1:]) if isinstance(var, str) and var.startswith("?")}
            if binding and binding not in clean_subs:
                clean_subs.append(binding)

        trace = ReasoningTrace(
            query=query, intent="pet_recommendation", confidence=0.9,
            entities={"pets": matches, "preferences": dict(prefs)},
            inference_mode="backward_chaining", goal=goal, initial_facts=facts_used,
            rules_examined=["R22", "R21"], rules_fired=result.rules_fired, substitutions=clean_subs,
            intermediate_conclusions=[f"{step.rule_id}: {step.goal}" for step in result.proof_steps][:12],
            conclusion_status="FACT_FOUND" if matches else "UNSPECIFIED",
            conclusion_summary=f"Proved {goal[0]} for: {', '.join(matches) or 'no pet'}.",
        )
        ctx.clear_pending()
        ctx.last_recommendations = matches
        if matches:
            # Offer the readiness check as a natural next step.
            ctx.pending_slot = "offer_eligibility"
            ctx.pending_goal_pet = matches[0] if len(matches) == 1 else None
        self.dialogue.record_turn(ctx, text, reply, trace)
        return ChatbotReply(
            reply=reply, trace=trace, awaiting_followup=bool(matches),
            quick_replies=["Yes", "No", "Why?"] if matches else [],
        )
