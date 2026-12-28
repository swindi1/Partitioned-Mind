from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import Advice, Fragment

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS journal_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    tick_type TEXT NOT NULL,
    reflection TEXT NOT NULL,
    previous_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    confidence REAL,
    source TEXT NOT NULL DEFAULT 'inner'
);

CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    intended_reading TEXT
);

CREATE TABLE IF NOT EXISTS fragments (
    fragment_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'sent', 'answered', 'rejected', 'failed')),
    category TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    gate_reason TEXT NOT NULL,
    sent_at TEXT,
    answered_at TEXT
);

CREATE TABLE IF NOT EXISTS consultations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fragment_id TEXT NOT NULL REFERENCES fragments(fragment_id),
    created_at TEXT NOT NULL,
    advice_json TEXT NOT NULL,
    integration_decision TEXT NOT NULL CHECK (
        integration_decision IN ('accepted', 'rejected', 'partial')
    ),
    integration_reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    details_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_fragments_status_created
    ON fragments(status, created_at);
CREATE INDEX IF NOT EXISTS idx_fragments_sent_at
    ON fragments(sent_at);
CREATE INDEX IF NOT EXISTS idx_memories_created
    ON memories(created_at);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def audit(self, event_type: str, details: dict[str, Any] | None = None) -> None:
        self.connection.execute(
            "INSERT INTO audit_events(created_at, event_type, details_json) VALUES (?, ?, ?)",
            (utc_now(), event_type, json.dumps(details or {}, sort_keys=True)),
        )
        self.connection.commit()

    def add_journal_entry(self, tick_type: str, reflection: str) -> int:
        row = self.connection.execute(
            "SELECT entry_hash FROM journal_entries ORDER BY id DESC LIMIT 1"
        ).fetchone()
        previous_hash = row["entry_hash"] if row else "GENESIS"
        created_at = utc_now()
        material = "\n".join((previous_hash, created_at, tick_type, reflection))
        entry_hash = hashlib.sha256(material.encode("utf-8")).hexdigest()
        cursor = self.connection.execute(
            """
            INSERT INTO journal_entries(
                created_at, tick_type, reflection, previous_hash, entry_hash
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (created_at, tick_type, reflection, previous_hash, entry_hash),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def recent_journal(self, limit: int = 10) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT id, created_at, tick_type, reflection, entry_hash
            FROM journal_entries ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def add_memory(
        self,
        content: str,
        kind: str = "belief",
        confidence: float | None = None,
        source: str = "inner",
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO memories(created_at, kind, content, confidence, source)
            VALUES (?, ?, ?, ?, ?)
            """,
            (utc_now(), kind, content, confidence, source),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def recent_memories(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT id, created_at, kind, content, confidence, source
            FROM memories ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def add_interaction(
        self, content: str, kind: str = "scenario", intended_reading: str | None = None
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO interactions(created_at, kind, content, intended_reading)
            VALUES (?, ?, ?, ?)
            """,
            (utc_now(), kind, content, intended_reading),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def get_interaction(self, interaction_id: int) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM interactions WHERE id = ?", (interaction_id,)
        ).fetchone()
        return dict(row) if row else None

    def latest_interaction(self) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM interactions ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None

    def record_fragment(
        self, fragment: Fragment, status: str, gate_reason: str
    ) -> None:
        self.connection.execute(
            """
            INSERT INTO fragments(
                fragment_id, created_at, status, category, payload_json, gate_reason
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                fragment.fragment_id,
                utc_now(),
                status,
                fragment.category,
                json.dumps(fragment.to_dict(), sort_keys=True),
                gate_reason,
            ),
        )
        self.connection.commit()

    def next_queued_fragment(self) -> Fragment | None:
        row = self.connection.execute(
            """
            SELECT payload_json FROM fragments
            WHERE status = 'queued'
            ORDER BY created_at ASC LIMIT 1
            """
        ).fetchone()
        if not row:
            return None
        return Fragment.from_dict(json.loads(row["payload_json"]))

    def fragment_counts(self) -> dict[str, int]:
        rows = self.connection.execute(
            "SELECT status, COUNT(*) AS count FROM fragments GROUP BY status"
        ).fetchall()
        return {row["status"]: int(row["count"]) for row in rows}

    def sent_fragment_times(self) -> list[datetime]:
        rows = self.connection.execute(
            "SELECT sent_at FROM fragments WHERE sent_at IS NOT NULL ORDER BY sent_at"
        ).fetchall()
        return [datetime.fromisoformat(row["sent_at"]) for row in rows]

    def mark_fragment_sent(self, fragment_id: str) -> None:
        self.connection.execute(
            "UPDATE fragments SET status = 'sent', sent_at = ? WHERE fragment_id = ?",
            (utc_now(), fragment_id),
        )
        self.connection.commit()

    def mark_fragment_failed(self, fragment_id: str, reason: str) -> None:
        self.connection.execute(
            """
            UPDATE fragments
            SET status = 'failed', gate_reason = ?
            WHERE fragment_id = ?
            """,
            (reason, fragment_id),
        )
        self.connection.commit()

    def record_consultation(
        self,
        fragment: Fragment,
        advice: Advice,
        decision: str,
        reason: str,
    ) -> int:
        if decision not in {"accepted", "rejected", "partial"}:
            raise ValueError("decision must be accepted, rejected, or partial")
        now = utc_now()
        cursor = self.connection.execute(
            """
            INSERT INTO consultations(
                fragment_id, created_at, advice_json,
                integration_decision, integration_reason
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                fragment.fragment_id,
                now,
                json.dumps(advice.to_dict(), sort_keys=True),
                decision,
                reason,
            ),
        )
        self.connection.execute(
            """
            UPDATE fragments
            SET status = 'answered', answered_at = ?
            WHERE fragment_id = ?
            """,
            (now, fragment.fragment_id),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def list_fragments(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT fragment_id, created_at, status, category, payload_json,
                   gate_reason, sent_at, answered_at
            FROM fragments ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item.pop("payload_json"))
            result.append(item)
        return result

    def audit_export(self) -> dict[str, Any]:
        fragments = self.list_fragments(limit=10000)
        events = [
            {
                **dict(row),
                "details": json.loads(row["details_json"]),
            }
            for row in self.connection.execute(
                "SELECT * FROM audit_events ORDER BY id"
            ).fetchall()
        ]
        for event in events:
            event.pop("details_json", None)
        return {
            "exported_at": utc_now(),
            "fragments": fragments,
            "audit_events": events,
        }

    def status(self) -> dict[str, Any]:
        counts = {}
        for table in (
            "journal_entries",
            "memories",
            "interactions",
            "fragments",
            "consultations",
            "audit_events",
        ):
            row = self.connection.execute(
                f"SELECT COUNT(*) AS count FROM {table}"  # fixed table names only
            ).fetchone()
            counts[table] = int(row["count"])
        counts["fragment_statuses"] = self.fragment_counts()
        return counts
