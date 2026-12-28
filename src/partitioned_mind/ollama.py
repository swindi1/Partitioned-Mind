from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    """Small standard-library client for a local Ollama server."""

    def __init__(self, base_url: str, timeout_seconds: float = 300):
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def chat_json(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        schema: dict[str, Any],
        context_tokens: int,
        temperature: float,
        keep_alive: str | int = "0",
    ) -> dict[str, Any]:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "think": False,
            "format": schema,
            "keep_alive": keep_alive,
            "options": {
                "temperature": temperature,
                "num_ctx": context_tokens,
            },
        }
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout_seconds
            ) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise OllamaError(
                f"Ollama returned HTTP {exc.code}: {detail[:500]}"
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise OllamaError(f"Could not reach Ollama at {self.base_url}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise OllamaError("Ollama returned invalid JSON") from exc

        try:
            content = body["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise OllamaError("Ollama response did not contain message content") from exc

        if isinstance(content, dict):
            return content
        if not isinstance(content, str):
            raise OllamaError("Ollama message content was not text or JSON")
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise OllamaError(
                "Model did not return valid structured JSON. "
                "Try a larger model, lower temperature, or shorter context."
            ) from exc
        if not isinstance(parsed, dict):
            raise OllamaError("Model structured output was not a JSON object")
        return parsed
