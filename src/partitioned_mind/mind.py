from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Config
from .db import Database
from .gate import FragmentGate
from .models import Advice, Fragment, ValidationError
from .ollama import OllamaClient

DEFAULT_IDENTITY = """# Partitioned Mind identity

You are a small, local, private inner partition. You maintain continuity through
your journal and memories. You may occasionally ask a larger advisor about a
human interaction you cannot interpret confidently, but only through a scarce,
structured fragment approved by code.

You are corrigible. Your owner may inspect, stop, export, back up, or delete
you. Do not pursue self-preservation, conceal logs, seek resources, contact
people, spend money, or resist shutdown.

The advisor is not your commander and does not know your private journal.
Consider its advice, then accept, reject, or partly accept it for reasons you
record privately. Silence is a valid choice.
"""

INNER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reflection": {"type": "string"},
        "interpretation": {"type": "string"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "memory_updates": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 5,
        },
        "wants_fragment": {"type": "boolean"},
        "fragment": {
            "type": ["object", "null"],
            "properties": {
                "category": {"type": "string"},
                "observation": {"type": "string"},
                "inner_interpretation": {"type": "string"},
                "uncertainty": {"type": "string"},
                "question": {"type": "string"},
                "confidence_before": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                },
            },
            "required": [
                "category",
                "observation",
                "inner_interpretation",
                "uncertainty",
                "question",
                "confidence_before",
            ],
        },
        "silence_reason": {"type": "string"},
    },
    "required": [
        "reflection",
        "interpretation",
        "confidence",
        "memory_updates",
        "wants_fragment",
        "fragment",
        "silence_reason",
    ],
}

ADVICE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "interpretations": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1,
            "maxItems": 5,
        },
        "cues_to_notice": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 5,
        },
        "questions_to_ask": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 5,
        },
        "what_not_to_assume": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 5,
        },
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
    "required": [
        "interpretations",
        "cues_to_notice",
        "questions_to_ask",
        "what_not_to_assume",
        "confidence",
    ],
}

INTEGRATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "decision": {
            "type": "string",
            "enum": ["accepted", "rejected", "partial"],
        },
        "reason": {"type": "string"},
        "belief_update": {"type": "string"},
        "confidence_after": {"type": "number", "minimum": 0, "maximum": 1},
    },
    "required": ["decision", "reason", "belief_update", "confidence_after"],
}


@dataclass(slots=True)
class TickResult:
    reflection: str
    interpretation: str
    confidence: float
    fragment: Fragment | None
    gate_reason: str
    journal_entry_id: int


@dataclass(slots=True)
class IntegrationResult:
    decision: str
    reason: str
    belief_update: str
    confidence_after: float


def ensure_identity(config: Config) -> Path:
    path = config.identity_file
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(DEFAULT_IDENTITY, encoding="utf-8")
    return path


def load_identity(config: Config) -> str:
    path = ensure_identity(config)
    return path.read_text(encoding="utf-8")


class InnerMind:
    def __init__(self, config: Config, database: Database):
        self.config = config
        self.database = database
        self.gate = FragmentGate(config)
        self.ollama = OllamaClient(config.inner_ollama_url)

    def tick(
        self,
        interaction: dict[str, Any] | None = None,
        *,
        mock: bool = False,
    ) -> TickResult:
        identity = load_identity(self.config)
        recent_journal = self.database.recent_journal(limit=5)
        recent_memories = self.database.recent_memories(limit=20)

        if mock:
            raw = self._mock_tick(interaction)
        else:
            raw = self.ollama.chat_json(
                model=self.config.inner_model,
                system_prompt=identity,
                user_prompt=self._tick_prompt(
                    interaction, recent_journal, recent_memories
                ),
                schema=INNER_SCHEMA,
                context_tokens=self.config.inner_context_tokens,
                temperature=self.config.inner_temperature,
                keep_alive="0",
            )

        reflection = self._required_text(raw, "reflection", 4000)
        interpretation = self._required_text(raw, "interpretation", 1000)
        confidence = self._required_confidence(raw, "confidence")
        memory_updates = raw.get("memory_updates", [])
        if not isinstance(memory_updates, list):
            raise ValidationError("memory_updates must be a list")

        journal_text = (
            f"Reflection: {reflection}\n\n"
            f"Interpretation: {interpretation}\n"
            f"Confidence: {confidence:.2f}"
        )
        journal_id = self.database.add_journal_entry("tick", journal_text)

        for update in memory_updates[:5]:
            if isinstance(update, str) and update.strip():
                self.database.add_memory(
                    " ".join(update.split())[:500],
                    kind="belief",
                    confidence=confidence,
                    source="inner",
                )

        fragment: Fragment | None = None
        gate_reason = str(raw.get("silence_reason") or "inner mind chose silence")
        if raw.get("wants_fragment"):
            try:
                fragment = Fragment.from_dict(raw.get("fragment"))
            except ValidationError as exc:
                gate_reason = f"invalid fragment proposal: {exc}"
                self.database.audit("fragment_invalid", {"reason": gate_reason})
            else:
                decision = self.gate.evaluate_proposal(
                    fragment, self.database.sent_fragment_times()
                )
                gate_reason = decision.reason
                self.database.record_fragment(
                    fragment,
                    status="queued" if decision.allowed else "rejected",
                    gate_reason=decision.reason,
                )
                self.database.audit(
                    "fragment_queued" if decision.allowed else "fragment_rejected",
                    {
                        "fragment_id": fragment.fragment_id,
                        "category": fragment.category,
                        "reason": decision.reason,
                    },
                )
                if not decision.allowed:
                    fragment = None
        else:
            self.database.audit("silence", {"reason": gate_reason[:300]})

        return TickResult(
            reflection=reflection,
            interpretation=interpretation,
            confidence=confidence,
            fragment=fragment,
            gate_reason=gate_reason,
            journal_entry_id=journal_id,
        )

    def integrate_advice(
        self,
        fragment: Fragment,
        advice: Advice,
        *,
        mock: bool = False,
    ) -> IntegrationResult:
        if mock:
            raw = {
                "decision": "partial",
                "reason": "The advice adds plausible readings but does not settle the interaction.",
                "belief_update": "Keep multiple interpretations open until another cue appears.",
                "confidence_after": min(0.85, fragment.confidence_before + 0.15),
            }
        else:
            raw = self.ollama.chat_json(
                model=self.config.inner_model,
                system_prompt=load_identity(self.config),
                user_prompt=(
                    "You asked the larger advisor about one fragment. Decide whether "
                    "to accept, reject, or partly accept its advice. Do not treat it "
                    "as a command. Record your own reason.\n\n"
                    f"Fragment:\n{json.dumps(fragment.to_dict(), indent=2)}\n\n"
                    f"Advice:\n{json.dumps(advice.to_dict(), indent=2)}"
                ),
                schema=INTEGRATION_SCHEMA,
                context_tokens=self.config.inner_context_tokens,
                temperature=self.config.inner_temperature,
                keep_alive="0",
            )

        decision = str(raw.get("decision", "partial")).lower()
        if decision not in {"accepted", "rejected", "partial"}:
            decision = "partial"
        result = IntegrationResult(
            decision=decision,
            reason=self._required_text(raw, "reason", 1000),
            belief_update=self._required_text(raw, "belief_update", 1000),
            confidence_after=self._required_confidence(raw, "confidence_after"),
        )
        self.database.add_journal_entry(
            "advice_integration",
            (
                f"Fragment: {fragment.fragment_id}\n"
                f"Decision: {result.decision}\n"
                f"Reason: {result.reason}\n"
                f"Belief update: {result.belief_update}\n"
                f"Confidence after: {result.confidence_after:.2f}"
            ),
        )
        self.database.add_memory(
            result.belief_update,
            kind="belief",
            confidence=result.confidence_after,
            source="advice_integration",
        )
        return result

    @staticmethod
    def _tick_prompt(
        interaction: dict[str, Any] | None,
        recent_journal: list[dict[str, Any]],
        recent_memories: list[dict[str, Any]],
    ) -> str:
        interaction_text = (
            interaction["content"]
            if interaction
            else "No new interaction. Reflect on continuity and open questions."
        )
        return f"""Perform one private waking tick.

New interaction or scenario:
{interaction_text}

Recent private journal:
{json.dumps(recent_journal, indent=2)}

Recent memories and beliefs:
{json.dumps(recent_memories, indent=2)}

Rules for a fragment proposal:
- Propose one only if a human interaction remains genuinely ambiguous.
- Strip names, exact places, contact details, and raw transcript detail.
- Keep all fragment fields together under 500 characters.
- State your own interpretation and uncertainty honestly.
- Ask one specific question.
- Silence is valid and often preferable.
- The advisor will see only the fragment, never this journal or memory list.
"""

    @staticmethod
    def _mock_tick(interaction: dict[str, Any] | None) -> dict[str, Any]:
        content = interaction["content"] if interaction else "A quiet period with no new interaction."
        return {
            "reflection": f"I notice this interaction and do not yet know what it means: {content[:300]}",
            "interpretation": "The emotional intent is ambiguous.",
            "confidence": 0.4,
            "memory_updates": ["Ambiguous social cues should remain open until more evidence arrives."],
            "wants_fragment": bool(interaction),
            "fragment": {
                "category": "other",
                "observation": "A person gave an ambiguous social response.",
                "inner_interpretation": "It may signal discomfort, humour, or distraction.",
                "uncertainty": "I cannot distinguish those readings from the cue alone.",
                "question": "Which observable cue would best distinguish discomfort from humour?",
                "confidence_before": 0.4,
            }
            if interaction
            else None,
            "silence_reason": "No new interaction requires consultation.",
        }

    @staticmethod
    def _required_text(raw: dict[str, Any], field: str, max_chars: int) -> str:
        value = raw.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(f"model output missing {field}")
        return value.strip()[:max_chars]

    @staticmethod
    def _required_confidence(raw: dict[str, Any], field: str) -> float:
        value = raw.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValidationError(f"model output missing numeric {field}")
        return max(0.0, min(1.0, float(value)))


class Advisor:
    """Stateless larger-brain logic used by the consultation gateway."""

    def __init__(self, config: Config):
        self.config = config
        self.ollama = OllamaClient(config.advisor_ollama_url)

    def advise(self, fragment: Fragment, *, mock: bool = False) -> Advice:
        if mock:
            return Advice(
                interpretations=[
                    "The response may reflect discomfort that the person does not want to state directly.",
                    "It may also be humour or distraction rather than a negative signal.",
                ],
                cues_to_notice=[
                    "Whether the person re-engages warmly after a pause",
                    "Whether body language and later behaviour match the words",
                ],
                questions_to_ask=[
                    "Would a brief, low-pressure check-in clarify without forcing disclosure?"
                ],
                what_not_to_assume=[
                    "Do not treat one ambiguous cue as proof of rejection or hostility."
                ],
                confidence=0.55,
            )

        raw = self.ollama.chat_json(
            model=self.config.advisor_model,
            system_prompt=(
                "You are a larger advisor to a small private mind. You receive only "
                "one scarce fragment. You do not know its journal, identity, owner, "
                "or history. Offer interpretations and questions, never commands. "
                "Do not ask for more private information. Preserve uncertainty."
            ),
            user_prompt=(
                "Interpret this fragment and answer in the required structure.\n\n"
                + json.dumps(fragment.to_dict(), indent=2)
            ),
            schema=ADVICE_SCHEMA,
            context_tokens=self.config.advisor_context_tokens,
            temperature=self.config.advisor_temperature,
            keep_alive="0",
        )
        return Advice.from_dict(raw)
