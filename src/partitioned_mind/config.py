from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class Config:
    """Runtime configuration for both machines.

    The same repository is installed on the inner-partition machine and the
    advisor machine. Each machine uses only the fields relevant to its role.
    Secrets are deliberately not stored here; the consultation token is read
    from the PARTITIONED_MIND_TOKEN environment variable.
    """

    data_dir: str = "data"
    identity_path: str = "data/identity.md"

    inner_model: str = "qwen3:1.7b"
    inner_ollama_url: str = "http://127.0.0.1:11434"
    inner_context_tokens: int = 8192
    inner_temperature: float = 0.7

    advisor_model: str = "qwen3:8b"
    advisor_ollama_url: str = "http://127.0.0.1:11434"
    advisor_context_tokens: int = 8192
    advisor_temperature: float = 0.2
    advisor_gateway_url: str = "http://127.0.0.1:8765/consult"
    advisor_bind_host: str = "127.0.0.1"
    advisor_bind_port: int = 8765
    advisor_allowed_client_ip: str = ""

    gate_max_fragments_per_day: int = 3
    gate_max_fragment_chars: int = 500
    gate_min_consultation_interval_minutes: int = 120
    gate_max_confidence_to_ask: float = 0.75

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir).expanduser()

    @property
    def database_path(self) -> Path:
        return self.data_path / "partitioned_mind.db"

    @property
    def identity_file(self) -> Path:
        return Path(self.identity_path).expanduser()

    @property
    def token(self) -> str:
        return os.environ.get("PARTITIONED_MIND_TOKEN", "")


def load_config(path: str | Path | None = None) -> Config:
    """Load JSON configuration, falling back to safe local defaults."""

    values: dict[str, Any] = {}
    if path:
        config_path = Path(path).expanduser()
        if config_path.exists():
            loaded = json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError(f"Configuration must be a JSON object: {config_path}")
            values = loaded
        elif str(path) != "config.json":
            raise FileNotFoundError(f"Configuration file not found: {config_path}")

    allowed = {field.name for field in fields(Config)}
    unknown = sorted(set(values) - allowed)
    if unknown:
        raise ValueError(f"Unknown configuration keys: {', '.join(unknown)}")

    config = Config(**values)
    validate_config(config)
    return config


def validate_config(config: Config) -> None:
    if config.gate_max_fragments_per_day < 0:
        raise ValueError("gate_max_fragments_per_day cannot be negative")
    if config.gate_max_fragment_chars < 50:
        raise ValueError("gate_max_fragment_chars must be at least 50")
    if config.gate_min_consultation_interval_minutes < 0:
        raise ValueError("gate_min_consultation_interval_minutes cannot be negative")
    if not 0 <= config.gate_max_confidence_to_ask <= 1:
        raise ValueError("gate_max_confidence_to_ask must be between 0 and 1")
    if not 1 <= config.advisor_bind_port <= 65535:
        raise ValueError("advisor_bind_port must be a valid TCP port")
