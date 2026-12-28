from __future__ import annotations

import hmac
import json
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .config import Config
from .models import Advice, Fragment, ValidationError
from .mind import Advisor

MAX_REQUEST_BYTES = 16_384


class ConsultationError(RuntimeError):
    pass


def request_advice(config: Config, fragment: Fragment) -> Advice:
    """Send one approved fragment to the advisor gateway."""

    if not config.token:
        raise ConsultationError(
            "PARTITIONED_MIND_TOKEN is not set on the inner-partition machine"
        )
    request = urllib.request.Request(
        config.advisor_gateway_url,
        data=json.dumps(fragment.to_dict()).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {config.token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise ConsultationError(
            f"Advisor gateway returned HTTP {exc.code}: {detail[:500]}"
        ) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ConsultationError(f"Could not reach advisor gateway: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ConsultationError("Advisor gateway returned invalid JSON") from exc

    if not isinstance(body, dict) or "advice" not in body:
        raise ConsultationError("Advisor gateway response did not contain advice")
    return Advice.from_dict(body["advice"])


def make_gateway_server(
    config: Config,
    *,
    mock: bool = False,
    host: str | None = None,
    port: int | None = None,
) -> ThreadingHTTPServer:
    if not config.token:
        raise ConsultationError(
            "PARTITIONED_MIND_TOKEN must be set before starting the advisor gateway"
        )

    advisor = Advisor(config)
    expected_token = config.token
    allowed_ip = config.advisor_allowed_client_ip.strip()

    class Handler(BaseHTTPRequestHandler):
        server_version = "PartitionedMindGateway/0.1"

        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            if self.path == "/health":
                self._send_json(200, {"ok": True})
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            started = time.monotonic()
            status = 500
            try:
                if self.path != "/consult":
                    status = 404
                    self._send_json(status, {"error": "not found"})
                    return
                if allowed_ip and self.client_address[0] != allowed_ip:
                    status = 403
                    self._send_json(status, {"error": "client not allowed"})
                    return
                if not self._authorized():
                    status = 401
                    self._send_json(status, {"error": "unauthorized"})
                    return

                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > MAX_REQUEST_BYTES:
                    status = 413
                    self._send_json(status, {"error": "invalid request size"})
                    return
                raw = self.rfile.read(length)
                payload = json.loads(raw.decode("utf-8"))
                fragment = Fragment.from_dict(payload)
                if fragment.content_chars > config.gate_max_fragment_chars:
                    raise ValidationError("fragment exceeds configured character limit")
                advice = advisor.advise(fragment, mock=mock)
                status = 200
                self._send_json(status, {"advice": advice.to_dict()})
            except (json.JSONDecodeError, UnicodeDecodeError):
                status = 400
                self._send_json(status, {"error": "request body must be JSON"})
            except ValidationError as exc:
                status = 422
                self._send_json(status, {"error": str(exc)})
            except Exception as exc:  # Keep gateway errors generic to clients.
                status = 500
                self._send_json(status, {"error": f"advisor unavailable: {exc}"})
            finally:
                elapsed_ms = int((time.monotonic() - started) * 1000)
                # Deliberately no fragment text, token, or advice in logs.
                print(
                    f"consult status={status} latency_ms={elapsed_ms}",
                    flush=True,
                )

        def _authorized(self) -> bool:
            header = self.headers.get("Authorization", "")
            prefix = "Bearer "
            if not header.startswith(prefix):
                return False
            supplied = header[len(prefix) :]
            return hmac.compare_digest(supplied, expected_token)

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            # Suppress default request logging; the handler emits only status
            # and latency for consultations.
            return

    return ThreadingHTTPServer(
        (host or config.advisor_bind_host, port if port is not None else config.advisor_bind_port),
        Handler,
    )


def serve_gateway(config: Config, *, mock: bool = False) -> None:
    server = make_gateway_server(config, mock=mock)
    host, port = server.server_address[:2]
    print(f"Advisor gateway listening on http://{host}:{port}/consult")
    print("Ollama should remain bound to localhost. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAdvisor gateway stopped.")
    finally:
        server.server_close()
