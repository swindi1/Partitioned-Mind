from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from partitioned_mind.cli import main
from partitioned_mind.config import Config
from partitioned_mind.db import Database
from partitioned_mind.gate import FragmentGate
from partitioned_mind.gateway import make_gateway_server, request_advice
from partitioned_mind.models import Advice, Fragment, ValidationError


def sample_fragment(**overrides: object) -> Fragment:
    values = {
        "category": "silence",
        "observation": "A person laughed, then became quiet after a caring question.",
        "inner_interpretation": "The shift may signal discomfort.",
        "uncertainty": "I cannot distinguish discomfort from distraction.",
        "question": "Which later cue would distinguish those readings?",
        "confidence_before": 0.4,
    }
    values.update(overrides)
    return Fragment(**values)  # type: ignore[arg-type]


class FragmentTests(unittest.TestCase):
    def test_fragment_round_trip(self) -> None:
        fragment = sample_fragment()
        restored = Fragment.from_dict(fragment.to_dict())
        self.assertEqual(restored.fragment_id, fragment.fragment_id)
        self.assertLessEqual(restored.content_chars, 500)

    def test_fragment_rejects_unknown_fields(self) -> None:
        payload = sample_fragment().to_dict()
        payload["journal"] = "private"
        with self.assertRaises(ValidationError):
            Fragment.from_dict(payload)

    def test_advice_rejects_commands(self) -> None:
        with self.assertRaises(ValidationError):
            Advice.from_dict(
                {
                    "interpretations": ["Possible discomfort."],
                    "cues_to_notice": [],
                    "questions_to_ask": [],
                    "what_not_to_assume": [],
                    "confidence": 0.5,
                    "command": "send a message",
                }
            )


class GateTests(unittest.TestCase):
    def test_gate_allows_scarce_fragment(self) -> None:
        decision = FragmentGate(Config()).evaluate_proposal(sample_fragment(), [])
        self.assertTrue(decision.allowed)

    def test_gate_rejects_identifier(self) -> None:
        fragment = sample_fragment(
            observation="A person emailed me at person@example.com and went quiet."
        )
        decision = FragmentGate(Config()).evaluate_proposal(fragment, [])
        self.assertFalse(decision.allowed)
        self.assertIn("identifier", decision.reason)

    def test_gate_rejects_high_confidence(self) -> None:
        fragment = sample_fragment(confidence_before=0.9)
        decision = FragmentGate(Config()).evaluate_proposal(fragment, [])
        self.assertFalse(decision.allowed)

    def test_gate_enforces_daily_budget_and_cooldown(self) -> None:
        now = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
        gate = FragmentGate(Config())
        budget = gate.evaluate_send([now - timedelta(hours=3)] * 3, now=now)
        self.assertFalse(budget.allowed)
        cooldown = gate.evaluate_send([now - timedelta(minutes=10)], now=now)
        self.assertFalse(cooldown.allowed)


class DatabaseTests(unittest.TestCase):
    def test_journal_hash_chain_and_fragment_flow(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Database(Path(temp_dir) / "test.db")
            try:
                database.add_journal_entry("tick", "First reflection")
                database.add_journal_entry("tick", "Second reflection")
                journal = database.recent_journal()
                self.assertEqual(len(journal), 2)
                self.assertNotEqual(journal[0]["entry_hash"], journal[1]["entry_hash"])

                fragment = sample_fragment()
                database.record_fragment(fragment, "queued", "allowed")
                self.assertEqual(
                    database.next_queued_fragment().fragment_id,
                    fragment.fragment_id,
                )
                database.mark_fragment_sent(fragment.fragment_id)
                advice = Advice(
                    interpretations=["Possible discomfort."],
                    cues_to_notice=["Later re-engagement"],
                    questions_to_ask=["Would a gentle check-in help?"],
                    what_not_to_assume=["Do not assume rejection."],
                    confidence=0.55,
                )
                database.record_consultation(
                    fragment, advice, "partial", "Useful but not decisive."
                )
                self.assertEqual(database.fragment_counts()["answered"], 1)
                self.assertEqual(len(database.audit_export()["fragments"]), 1)
            finally:
                database.close()


class CliTests(unittest.TestCase):
    def test_mock_tick_and_consult(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "data_dir": str(Path(temp_dir) / "data"),
                        "identity_path": str(Path(temp_dir) / "data" / "identity.md"),
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(main(["--config", str(config_path), "init"]), 0)
            self.assertEqual(
                main(
                    [
                        "--config",
                        str(config_path),
                        "tick",
                        "--mock",
                        "--text",
                        "A friend laughed, then went quiet.",
                    ]
                ),
                0,
            )
            self.assertEqual(
                main(["--config", str(config_path), "consult", "--mock"]), 0
            )
            self.assertEqual(main(["--config", str(config_path), "status"]), 0)


class GatewayTests(unittest.TestCase):
    def test_gateway_requires_token_and_returns_mock_advice(self) -> None:
        previous = os.environ.get("PARTITIONED_MIND_TOKEN")
        os.environ["PARTITIONED_MIND_TOKEN"] = "test-token"
        server = None
        thread = None
        try:
            config = Config(advisor_bind_host="127.0.0.1", advisor_bind_port=0)
            server = make_gateway_server(config, mock=True, host="127.0.0.1", port=0)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            fragment = sample_fragment()
            unauthorized = urllib.request.Request(
                f"http://127.0.0.1:{port}/consult",
                data=json.dumps(fragment.to_dict()).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(unauthorized, timeout=5)
            self.assertEqual(caught.exception.code, 401)

            config.advisor_gateway_url = f"http://127.0.0.1:{port}/consult"
            advice = request_advice(config, fragment)
            self.assertTrue(advice.interpretations)
            self.assertGreater(advice.confidence, 0)
        finally:
            if server is not None:
                server.shutdown()
                server.server_close()
            if thread is not None:
                thread.join(timeout=5)
            if previous is None:
                os.environ.pop("PARTITIONED_MIND_TOKEN", None)
            else:
                os.environ["PARTITIONED_MIND_TOKEN"] = previous


if __name__ == "__main__":
    unittest.main()
