from __future__ import annotations

import argparse
import json
import secrets
import sys
from pathlib import Path
from typing import Any

from .config import Config, load_config
from .db import Database
from .gate import FragmentGate
from .gateway import ConsultationError, request_advice, serve_gateway
from .mind import Advisor, InnerMind, ensure_identity
from .models import ValidationError
from .ollama import OllamaError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="partitioned-mind",
        description=(
            "Local-first partitioned AI experiment: private inner mind, "
            "scarce fragment gate, occasional larger advisor."
        ),
    )
    parser.add_argument(
        "--config",
        default="config.json",
        help="JSON config path (default: config.json; missing default is allowed)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="Create data directory, identity, and database")
    subparsers.add_parser("token", help="Generate a consultation token to set on both machines")
    subparsers.add_parser("status", help="Show local database counts")

    scenario = subparsers.add_parser("add-scenario", help="Add a social scenario")
    scenario.add_argument("text")
    scenario.add_argument("--intended-reading", default=None)

    tick = subparsers.add_parser("tick", help="Run one private inner-mind tick")
    tick.add_argument("--scenario-id", type=int, default=None)
    tick.add_argument("--text", default=None, help="Add and use this scenario text")
    tick.add_argument("--latest", action="store_true", help="Use latest scenario")
    tick.add_argument("--mock", action="store_true", help="Use deterministic mock model output")

    consult = subparsers.add_parser(
        "consult", help="Send the oldest queued fragment to the advisor"
    )
    consult.add_argument(
        "--mock",
        action="store_true",
        help="Use mock advisor and mock integration without network/model calls",
    )
    consult.add_argument(
        "--force",
        action="store_true",
        help="Override daily/cooldown scarcity checks for this consultation",
    )

    advisor = subparsers.add_parser("advisor", help="Run the larger-brain gateway")
    advisor.add_argument("--mock", action="store_true", help="Return mock advice")
    advisor.add_argument("--host", default=None, help="Override bind host")
    advisor.add_argument("--port", type=int, default=None, help="Override bind port")

    journal = subparsers.add_parser("journal", help="Show recent private journal entries")
    journal.add_argument("--limit", type=int, default=10)

    fragments = subparsers.add_parser("fragments", help="List recorded fragments")
    fragments.add_argument("--limit", type=int, default=20)

    audit = subparsers.add_parser("export-audit", help="Export fragment/audit record")
    audit.add_argument("--output", default="audit-export.json")

    return parser


def _open_database(config: Config) -> Database:
    config.data_path.mkdir(parents=True, exist_ok=True)
    ensure_identity(config)
    return Database(config.database_path)


def _print_json(value: Any) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))


def run(args: argparse.Namespace) -> int:
    config = load_config(args.config)

    if args.command == "token":
        print(secrets.token_urlsafe(32))
        print(
            "\nSet this same value as PARTITIONED_MIND_TOKEN on both machines. "
            "Do not commit it.",
            file=sys.stderr,
        )
        return 0

    if args.command == "advisor":
        if args.host:
            config.advisor_bind_host = args.host
        if args.port:
            config.advisor_bind_port = args.port
        serve_gateway(config, mock=args.mock)
        return 0

    with _open_database(config) as database:
        if args.command == "init":
            database.audit("initialized", {"data_dir": str(config.data_path)})
            _print_json(
                {
                    "data_dir": str(config.data_path),
                    "database": str(config.database_path),
                    "identity": str(config.identity_file),
                    "inner_model": config.inner_model,
                    "advisor_model": config.advisor_model,
                }
            )
            return 0

        if args.command == "status":
            _print_json(database.status())
            return 0

        if args.command == "add-scenario":
            scenario_id = database.add_interaction(
                args.text, intended_reading=args.intended_reading
            )
            _print_json({"scenario_id": scenario_id})
            return 0

        if args.command == "tick":
            interaction = None
            if args.text:
                scenario_id = database.add_interaction(args.text)
                interaction = database.get_interaction(scenario_id)
            elif args.scenario_id:
                interaction = database.get_interaction(args.scenario_id)
                if interaction is None:
                    raise ValueError(f"Scenario {args.scenario_id} not found")
            elif args.latest:
                interaction = database.latest_interaction()

            result = InnerMind(config, database).tick(interaction, mock=args.mock)
            _print_json(
                {
                    "journal_entry_id": result.journal_entry_id,
                    "reflection": result.reflection,
                    "interpretation": result.interpretation,
                    "confidence": result.confidence,
                    "fragment_queued": result.fragment.to_dict()
                    if result.fragment
                    else None,
                    "gate_reason": result.gate_reason,
                }
            )
            return 0

        if args.command == "consult":
            fragment = database.next_queued_fragment()
            if fragment is None:
                _print_json({"consulted": False, "reason": "no queued fragment"})
                return 0

            if not args.force:
                decision = FragmentGate(config).evaluate_send(
                    database.sent_fragment_times()
                )
                if not decision.allowed:
                    _print_json(
                        {
                            "consulted": False,
                            "fragment_id": fragment.fragment_id,
                            "reason": decision.reason,
                        }
                    )
                    return 0

            database.mark_fragment_sent(fragment.fragment_id)
            database.audit(
                "fragment_sent",
                {"fragment_id": fragment.fragment_id, "category": fragment.category},
            )
            try:
                if args.mock:
                    advice = Advisor(config).advise(fragment, mock=True)
                else:
                    advice = request_advice(config, fragment)
            except Exception as exc:
                database.mark_fragment_failed(fragment.fragment_id, str(exc)[:500])
                database.audit(
                    "consultation_failed",
                    {"fragment_id": fragment.fragment_id, "error": str(exc)[:500]},
                )
                raise

            integration = InnerMind(config, database).integrate_advice(
                fragment, advice, mock=args.mock
            )
            database.record_consultation(
                fragment, advice, integration.decision, integration.reason
            )
            database.audit(
                "consultation_answered",
                {
                    "fragment_id": fragment.fragment_id,
                    "decision": integration.decision,
                },
            )
            _print_json(
                {
                    "consulted": True,
                    "fragment": fragment.to_dict(),
                    "advice": advice.to_dict(),
                    "integration": {
                        "decision": integration.decision,
                        "reason": integration.reason,
                        "belief_update": integration.belief_update,
                        "confidence_after": integration.confidence_after,
                    },
                }
            )
            return 0

        if args.command == "journal":
            _print_json(database.recent_journal(limit=args.limit))
            return 0

        if args.command == "fragments":
            _print_json(database.list_fragments(limit=args.limit))
            return 0

        if args.command == "export-audit":
            output = Path(args.output).expanduser()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(database.audit_export(), indent=2, sort_keys=True),
                encoding="utf-8",
            )
            _print_json({"output": str(output)})
            return 0

    raise ValueError(f"Unknown command: {args.command}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (ConsultationError, OllamaError, ValidationError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
