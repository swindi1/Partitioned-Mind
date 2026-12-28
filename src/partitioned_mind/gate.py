from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .config import Config
from .models import Fragment, sensitive_content_reasons


@dataclass(slots=True)
class GateDecision:
    allowed: bool
    reason: str


class FragmentGate:
    """Deterministic policy between the private mind and the advisor.

    The model may propose a fragment. This code decides whether it may leave.
    """

    def __init__(self, config: Config):
        self.config = config

    def evaluate_proposal(
        self,
        fragment: Fragment,
        sent_times: list[datetime],
        now: datetime | None = None,
    ) -> GateDecision:
        now = now or datetime.now(timezone.utc)

        if fragment.content_chars > self.config.gate_max_fragment_chars:
            return GateDecision(
                False,
                f"fragment is {fragment.content_chars} characters; "
                f"limit is {self.config.gate_max_fragment_chars}",
            )

        if fragment.confidence_before > self.config.gate_max_confidence_to_ask:
            return GateDecision(
                False,
                "inner confidence is already above the consultation threshold",
            )

        sensitive = sensitive_content_reasons(fragment)
        if sensitive:
            return GateDecision(
                False,
                "possible identifier leak: " + ", ".join(sensitive),
            )

        return self._evaluate_budget(sent_times, now)

    def evaluate_send(
        self,
        sent_times: list[datetime],
        now: datetime | None = None,
    ) -> GateDecision:
        """Re-check scarcity immediately before a queued fragment is sent."""

        now = now or datetime.now(timezone.utc)
        return self._evaluate_budget(sent_times, now)

    def _evaluate_budget(
        self, sent_times: list[datetime], now: datetime
    ) -> GateDecision:
        if self.config.gate_max_fragments_per_day == 0:
            return GateDecision(False, "fragment budget is set to zero")

        today = now.date()
        sent_today = sum(1 for sent_at in sent_times if sent_at.date() == today)
        if sent_today >= self.config.gate_max_fragments_per_day:
            return GateDecision(False, "daily fragment budget exhausted")

        if sent_times and self.config.gate_min_consultation_interval_minutes:
            latest = max(sent_times)
            earliest = latest + timedelta(
                minutes=self.config.gate_min_consultation_interval_minutes
            )
            if now < earliest:
                return GateDecision(
                    False,
                    f"consultation cooldown until {earliest.isoformat(timespec='seconds')}",
                )

        return GateDecision(True, "fragment satisfies gate policy")
