from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass
from typing import Any

CATEGORIES = {
    "sarcasm",
    "embarrassment",
    "grief",
    "conflict",
    "affection",
    "status",
    "boundary",
    "silence",
    "help",
    "other",
}


class ValidationError(ValueError):
    """Raised when a fragment or advice payload breaks the protocol."""


def _clean_text(value: Any, field: str, max_chars: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValidationError(f"{field} cannot be empty")
    if len(cleaned) > max_chars:
        raise ValidationError(f"{field} exceeds {max_chars} characters")
    return cleaned


def _clean_confidence(value: Any, field: str = "confidence") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field} must be a number between 0 and 1")
    confidence = float(value)
    if not 0 <= confidence <= 1:
        raise ValidationError(f"{field} must be between 0 and 1")
    return confidence


@dataclass(slots=True)
class Fragment:
    category: str
    observation: str
    inner_interpretation: str
    uncertainty: str
    question: str
    confidence_before: float
    fragment_id: str = ""

    def __post_init__(self) -> None:
        self.category = _clean_text(self.category, "category", 32).lower()
        if self.category not in CATEGORIES:
            raise ValidationError(
                f"category must be one of: {', '.join(sorted(CATEGORIES))}"
            )
        self.observation = _clean_text(self.observation, "observation", 220)
        self.inner_interpretation = _clean_text(
            self.inner_interpretation, "inner_interpretation", 160
        )
        self.uncertainty = _clean_text(self.uncertainty, "uncertainty", 160)
        self.question = _clean_text(self.question, "question", 160)
        self.confidence_before = _clean_confidence(
            self.confidence_before, "confidence_before"
        )
        if not self.fragment_id:
            self.fragment_id = str(uuid.uuid4())
        else:
            # Validate that supplied IDs are UUIDs; do not accept arbitrary
            # strings that could smuggle identifying information.
            try:
                self.fragment_id = str(uuid.UUID(self.fragment_id))
            except (ValueError, AttributeError) as exc:
                raise ValidationError("fragment_id must be a UUID") from exc

    @property
    def content_chars(self) -> int:
        return sum(
            len(value)
            for value in (
                self.category,
                self.observation,
                self.inner_interpretation,
                self.uncertainty,
                self.question,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Any) -> "Fragment":
        if not isinstance(value, dict):
            raise ValidationError("fragment must be a JSON object")
        allowed = {
            "fragment_id",
            "category",
            "observation",
            "inner_interpretation",
            "uncertainty",
            "question",
            "confidence_before",
        }
        unknown = sorted(set(value) - allowed)
        if unknown:
            raise ValidationError(f"unknown fragment fields: {', '.join(unknown)}")
        missing = sorted((allowed - {"fragment_id"}) - set(value))
        if missing:
            raise ValidationError(f"missing fragment fields: {', '.join(missing)}")
        return cls(
            fragment_id=value.get("fragment_id", ""),
            category=value["category"],
            observation=value["observation"],
            inner_interpretation=value["inner_interpretation"],
            uncertainty=value["uncertainty"],
            question=value["question"],
            confidence_before=value["confidence_before"],
        )


@dataclass(slots=True)
class Advice:
    interpretations: list[str]
    cues_to_notice: list[str]
    questions_to_ask: list[str]
    what_not_to_assume: list[str]
    confidence: float

    def __post_init__(self) -> None:
        self.interpretations = self._clean_list(
            self.interpretations, "interpretations", required=True
        )
        self.cues_to_notice = self._clean_list(self.cues_to_notice, "cues_to_notice")
        self.questions_to_ask = self._clean_list(
            self.questions_to_ask, "questions_to_ask"
        )
        self.what_not_to_assume = self._clean_list(
            self.what_not_to_assume, "what_not_to_assume"
        )
        self.confidence = _clean_confidence(self.confidence)

    @staticmethod
    def _clean_list(value: Any, field: str, required: bool = False) -> list[str]:
        if not isinstance(value, list):
            raise ValidationError(f"{field} must be a list")
        if required and not value:
            raise ValidationError(f"{field} cannot be empty")
        if len(value) > 5:
            raise ValidationError(f"{field} may contain at most 5 items")
        return [_clean_text(item, field, 240) for item in value]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Any) -> "Advice":
        if not isinstance(value, dict):
            raise ValidationError("advice must be a JSON object")
        allowed = {
            "interpretations",
            "cues_to_notice",
            "questions_to_ask",
            "what_not_to_assume",
            "confidence",
        }
        unknown = sorted(set(value) - allowed)
        if unknown:
            raise ValidationError(f"unknown advice fields: {', '.join(unknown)}")
        missing = sorted(allowed - set(value))
        if missing:
            raise ValidationError(f"missing advice fields: {', '.join(missing)}")
        return cls(
            interpretations=value["interpretations"],
            cues_to_notice=value["cues_to_notice"],
            questions_to_ask=value["questions_to_ask"],
            what_not_to_assume=value["what_not_to_assume"],
            confidence=value["confidence"],
        )


_SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email address", re.compile(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b")),
    ("URL", re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)),
    ("IP address", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    (
        "phone-like number",
        re.compile(r"(?<!\w)(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-])\d{3}[\s.-]\d{4}(?!\w)"),
    ),
    ("long number", re.compile(r"\b\d{7,}\b")),
)


def sensitive_content_reasons(fragment: Fragment) -> list[str]:
    """Return obvious identifier leaks in a proposed fragment.

    This is a seatbelt, not a proof of anonymity. Names and reconstructable
    context still require the gate's size/budget limits and owner audit.
    """

    text = " ".join(
        (
            fragment.observation,
            fragment.inner_interpretation,
            fragment.uncertainty,
            fragment.question,
        )
    )
    return [label for label, pattern in _SENSITIVE_PATTERNS if pattern.search(text)]
