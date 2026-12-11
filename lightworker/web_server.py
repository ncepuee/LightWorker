from __future__ import annotations

import json
import secrets
import sqlite3
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from .config import Config
from .policy import PolicyError
from .rewrite_proxy import pick_free_port, start_rewrite_proxy
from .scheduler import Scheduler
from .service import LightWorkerService
from .store import TaskStore


MAX_BODY_BYTES = 1_048_576
LOCAL_HOSTS = {"127.0.0.1", "::1", "[::1]"}


def host_allowed(host_header: str) -> bool:
    """Accept only exact loopback Host values, optionally with a valid port."""
    raw = host_header.strip().lower()
    if not raw:
        return False
    if raw in LOCAL_HOSTS:
        return True
    if raw.startswith("["):
        end = raw.find("]")
        if end <= 1 or raw[: end + 1] not in LOCAL_HOSTS:
            return False
        rest = raw[end + 1 :]
        return rest == "" or (rest.startswith(":") and rest[1:].isdigit() and 1 <= int(rest[1:]) <= 65535)
    host, separator, port = raw.partition(":")
    if host not in LOCAL_HOSTS:
        return False
    if not separator:
        return True
    return port.isdigit() and 1 <= int(port) <= 65535


def _handler_factory(service: LightWorkerService, token: str, static_root: Path):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"LightWorker/{__version__}"

        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write(f"[web] {self.address_string()} {fmt % args}\n")

        def _host_allowed(self) -> bool:
            return host_allowed(self.headers.get("Host", ""))

        def _common_headers(self, content_type: str, length: int) -> None:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
            )

        def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self._common_headers(content_type, len(body))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload: Any) -> None:
            self._send_bytes(
                status,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                "application/json; charset=utf-8",
            )

        def _error(self, status: int, message: str) -> None:
            self._json(status, {"error": message})

        def _require_local_host(self) -> bool:
            if self._host_allowed():
                return True
            self._error(HTTPStatus.FORBIDDEN, "Invalid Host header")
            return False

        def _require_token(self) -> bool:
            if secrets.compare_digest(self.headers.get("X-LightWorker-Token", ""), token):
                return True
            self._error(HTTPStatus.FORBIDDEN, "Missing or invalid local session token")
            return False

        def _read_json(self) -> dict[str, Any]:
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ValueError("Invalid Content-Length") from exc
            if size <= 0 or size > MAX_BODY_BYTES:
                raise ValueError("Request body must be between 1 byte and 1 MiB")
            raw = self.rfile.read(size)
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("Request body must be valid UTF-8 JSON") from exc
            if not isinstance(value, dict):
                raise ValueError("JSON body must be an object")
            return value

        def do_GET(self) -> None:  # noqa: N802
            if not self._require_local_host():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                if path == "/api/health":
                    self._json(
                        HTTPStatus.OK,
                        {"status": "ok", "service": "lightworker", "version": __version__},
                    )
                    return
                if path == "/api/doctor":
                    self._json(HTTPStatus.OK, service.doctor())
                    return
                if path == "/api/auth/status" and hasattr(service, "auth_status"):
                    query = parse_qs(parsed.query)
                    force = query.get("refresh", ["0"])[0] in {"1", "true", "yes"}
                    self._json(HTTPStatus.OK, service.auth_status(force=force))
                    return
                if path == "/api/models" and hasattr(service, "models_overview"):
                    query = parse_qs(parsed.query)
                    discover = query.get("discover", ["0"])[0] in {"1", "true", "yes"}
                    self._json(HTTPStatus.OK, service.models_overview(discover_live=discover))
                    return
                if path == "/api/tasks":
                    query = parse_qs(parsed.query)
                    status = query.get("status", [None])[0] or None
                    limit = int(query.get("limit", ["200"])[0])
                    self._json(HTTPStatus.OK, service.list_tasks(status, limit))
                    return
                if path == "/api/runs":
                    query = parse_qs(parsed.query)
                    status = query.get("status", [None])[0] or None
                    limit = int(query.get("limit", ["30"])[0])
                    if hasattr(service, "runs"):
                        self._json(HTTPStatus.OK, service.runs.list_runs(status=status, limit=limit))
                    else:
                        self._json(HTTPStatus.OK, {"runs": []})
                    return
                if path.startswith("/api/runs/"):
                    parts = [unquote(part) for part in path.split("/") if part]
                    if len(parts) == 3 and hasattr(service, "runs"):
                        self._json(
                            HTTPStatus.OK,
                            service.runs.run_check(parts[2], wait_seconds=0, peek=True, include_read=True),
                        )
                        return
                if path == "/api/templates":
                    self._json(HTTPStatus.OK, {"templates": service.list_orchestration_templates()})
                    return
                if path.startswith("/api/templates/"):
                    parts = [unquote(part) for part in path.split("/") if part]
                    if len(parts) == 3:
                        self._json(HTTPStatus.OK, service.get_orchestration_template(parts[2]))
                        return
                if path == "/api/cache-metrics":
                    query = parse_qs(parsed.query)
                    raw_model = query.get("model", [None])[0]
                    model = None if raw_model in {None, "", "all", "*"} else raw_model
                    gateway = query.get("gateway", [None])[0] or None
                    raw_window = query.get("window_seconds", [None])[0]
                    window = int(raw_window) if raw_window else None
                    self._json(HTTPStatus.OK, service.cache_metrics(model, gateway, window))
                    return
                if path.startswith("/api/tasks/"):
                    parts = [unquote(part) for part in path.split("/") if part]
                    if len(parts) == 3:
                        self._json(HTTPStatus.OK, service.task(parts[2]))
                        return
                    if len(parts) == 4 and parts[3] == "events":
                        query = parse_qs(parsed.query)
                        after = int(query.get("after", ["0"])[0])
                        limit = int(query.get("limit", ["500"])[0])
                        self._json(HTTPStatus.OK, service.events(parts[2], after, limit))
                        return
                if path in {"/", "/index.html"}:
                    html = (static_root / "index.html").read_text(encoding="utf-8")
                    html = html.replace("__LIGHTWORKER_TOKEN__", token).replace(
                        "__LIGHTWORKER_VERSION__", __version__
                    )
                    self._send_bytes(HTTPStatus.OK, html.encode("utf-8"), "text/html; charset=utf-8")
                    return
                static = {
                    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
                    "/logo.svg": ("logo.svg", "image/svg+xml"),
                    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
                    "/lightworker-app-icon.png": ("lightworker-app-icon.png", "image/png"),
                    "/antigravity-icon.svg": ("antigravity-icon.svg", "image/svg+xml"),
                    "/codex-icon.svg": ("codex-icon.svg", "image/svg+xml"),
                    "/deepseek-icon.svg": ("deepseek-icon.svg", "image/svg+xml"),
                    "/cursor-icon.svg": ("cursor-icon.svg", "image/svg+xml"),
                    "/opencode-icon.svg": ("opencode-icon.svg", "image/svg+xml"),
                    "/workbuddy-icon.svg": ("workbuddy-icon.svg", "image/svg+xml"),
                    "/claude-icon.svg": ("claude-icon.svg", "image/svg+xml"),
                }
                if path in static:
                    name, content_type = static[path]
                    self._send_bytes(HTTPStatus.OK, (static_root / name).read_bytes(), content_type)
                    return
                self._error(HTTPStatus.NOT_FOUND, "Not found")
            except KeyError as exc:
                self._error(HTTPStatus.NOT_FOUND, f"Task not found: {exc.args[0]}")
            except (ValueError, PolicyError) as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))
            except Exception as exc:  # pragma: no cover - defensive HTTP boundary
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Server error: {exc}")

        def do_POST(self) -> None:  # noqa: N802
            if not self._require_local_host() or not self._require_token():
                return
            path = urlparse(self.path).path
            try:
                if path == "/api/orchestrate":
                    body = self._read_json()
                    self._json(HTTPStatus.ACCEPTED, service.orchestrate(**body))
                    return
                if path == "/api/templates/run":
                    body = self._read_json()
                    self._json(
                        HTTPStatus.ACCEPTED,
                        service.run_orchestration_template(
                            str(body["template_id"]),
                            str(body["objective"]),
                            str(body["workspace"]),
                            mode=body.get("mode"),
                            harness=body.get("harness"),
                            model=body.get("model"),
                            profile=body.get("profile"),
                            gateway=body.get("gateway"),
                            max_tasks=body.get("max_tasks"),
                            options=body.get("options") if isinstance(body.get("options"), dict) else None,
                        ),
                    )
                    return
                if path == "/api/tasks":
                    self._json(HTTPStatus.ACCEPTED, service.delegate_task(self._read_json()))
                    return
                if path == "/api/runs" and hasattr(service, "runs"):
                    body = self._read_json()
                    self._json(
                        HTTPStatus.CREATED,
                        service.runs.run_open(
                            str(body["objective"]),
                            str(body["workspace"]),
                            run_id=body.get("run_id"),
                        ),
                    )
                    return
                if path.startswith("/api/runs/") and hasattr(service, "runs"):
                    parts = [unquote(part) for part in path.split("/") if part]
                    if len(parts) == 4 and parts[3] == "spawn":
                        body = self._read_json()
                        self._json(HTTPStatus.ACCEPTED, service.runs.worker_spawn(parts[2], body["tasks"]))
                        return
                    if len(parts) == 4 and parts[3] == "notes":
                        body = self._read_json()
                        self._json(
                            HTTPStatus.CREATED,
                            service.runs.run_note(
                                parts[2],
                                str(body["body"]),
                                task_id=body.get("task_id"),
                                subject=str(body.get("subject", "")),
                                sender="user",
                            ),
                        )
                        return
                if path == "/api/tasks/purge":
                    body = self._read_json()
                    self._json(HTTPStatus.OK, service.purge_history(
                        include_cancelled=bool(body.get("include_cancelled", True))
                    ))
                    return
                if path == "/api/auth/login" and hasattr(service, "auth_login"):
                    body = self._read_json()
                    self._json(
                        HTTPStatus.OK,
                        service.auth_login(
                            str(body["target"]),
                            source=str(body.get("source", "cli")),
                            account_id=body.get("account_id"),
                            reauth=bool(body.get("reauth", False)),
                            device=bool(body.get("device", False)),
                            dry_run=bool(body.get("dry_run", False)),
                        ),
                    )
                    return
                if path == "/api/auth/use" and hasattr(service, "auth_use"):
                    body = self._read_json()
                    self._json(
                        HTTPStatus.OK,
                        service.auth_use(
                            str(body["provider"]),
                            str(body["account_id"]),
                            dry_run=bool(body.get("dry_run", False)),
                        ),
                    )
                    return
                if path == "/api/models/sync" and hasattr(service, "sync_models"):
                    body = self._read_json()
                    self._json(
                        HTTPStatus.OK,
                        service.sync_models(action=str(body.get("action", "sync"))),
                    )
                    return
                if path == "/api/integrations/grok/mcp":
                    body = self._read_json()
                    if any(k not in {"lite", "remove"} or not isinstance(v, bool) for k, v in body.items()):
                        raise ValueError("Expected only boolean lite and remove options.")
                    self._json(HTTPStatus.OK, service.configure_grok_mcp(**body))
                    return
                if path == "/api/integrations/codex/mcp":
                    body = self._read_json()
                    if any(k not in {"lite", "remove"} or not isinstance(v, bool) for k, v in body.items()):
                        raise ValueError("Expected only boolean lite and remove options.")
                    self._json(HTTPStatus.OK, service.configure_codex_mcp(**body))
                    return
                if path == "/api/integrations/opencode/mcp":
                    body = self._read_json()
                    if any(k not in {"lite", "remove"} or not isinstance(v, bool) for k, v in body.items()):
                        raise ValueError("Expected only boolean lite and remove options.")
                    self._json(HTTPStatus.OK, service.configure_opencode_mcp(**body))
                    return
                if path == "/api/integrations/workbuddy/mcp":
                    body = self._read_json()
                    if any(k not in {"lite", "remove"} or not isinstance(v, bool) for k, v in body.items()):
                        raise ValueError("Expected only boolean lite and remove options.")
                    self._json(HTTPStatus.OK, service.configure_workbuddy_mcp(**body))
                    return
                if path == "/api/integrations/claude/mcp":
                    body = self._read_json()
                    if any(k not in {"lite", "remove"} or not isinstance(v, bool) for k, v in body.items()):
                        raise ValueError("Expected only boolean lite and remove options.")
                    self._json(HTTPStatus.OK, service.configure_claude_mcp(**body))
                    return
                if path == "/api/integrations/dsh/bundle":
                    body = self._read_json()
                    if any(k not in {"lite", "remove"} or not isinstance(v, bool) for k, v in body.items()):
                        raise ValueError("Expected only boolean lite and remove options.")
                    if not hasattr(service, "configure_dsh_bundle"):
                        self._error(HTTPStatus.NOT_IMPLEMENTED, "DSH bundle configuration is not supported")
                        return
                    self._json(HTTPStatus.OK, service.configure_dsh_bundle(**body))
                    return
                if path == "/api/integrations/antigravity/mcp" and hasattr(service, "configure_antigravity_mcp"):
                    body = self._read_json()
                    self._json(
                        HTTPStatus.OK,
                        service.configure_antigravity_mcp(
                            lite=bool(body.get("lite", True)),
                            remove=bool(body.get("remove", False)),
                        ),
                    )
                    return
                if path.startswith("/api/tasks/"):
                    parts = [unquote(part) for part in path.split("/") if part]
                    if len(parts) == 4 and parts[3] == "approve":
                        body = self._read_json()
                        self._json(HTTPStatus.OK, service.approve(
                            parts[2], body.get("approval_id"), body.get("scope_digest")
                        ))
                        return
                    if len(parts) == 4 and parts[3] == "deny" and hasattr(service, "runs"):
                        body = self._read_json()
                        self._json(
                            HTTPStatus.OK,
                            service.runs.gate_decide(parts[2], "deny", reason=str(body.get("reason", ""))),
                        )
                        return
                    if len(parts) == 4 and parts[3] == "cancel":
                        self._json(HTTPStatus.OK, service.cancel(parts[2]))
                        return
                    if len(parts) == 4 and parts[3] == "retry-fallback":
                        self._json(HTTPStatus.ACCEPTED, service.retry_fallback(parts[2]))
                        return
                    if len(parts) == 4 and parts[3] == "escalate":
                        body = self._read_json()
                        self._json(HTTPStatus.ACCEPTED, service.escalate(parts[2], body.get("profile")))
                        return
                self._error(HTTPStatus.NOT_FOUND, "Not found")
            except KeyError as exc:
                if path.startswith("/api/tasks/"):
                    self._error(HTTPStatus.NOT_FOUND, f"Task not found: {exc.args[0]}")
                else:
                    self._error(HTTPStatus.BAD_REQUEST, f"Missing field: {exc.args[0]}")
            except sqlite3.IntegrityError as exc:
                self._error(HTTPStatus.BAD_REQUEST, f"Invalid task relationship: {exc}")
            except (TypeError, ValueError, PolicyError) as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))
            except Exception as exc:  # pragma: no cover - defensive HTTP boundary
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Server error: {exc}")

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._error(HTTPStatus.METHOD_NOT_ALLOWED, "Cross-origin requests are not supported")

    return Handler


def create_http_server(
    host: str,
    port: int,
    service: LightWorkerService,
    token: str,
    static_root: Path,
) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), _handler_factory(service, token, static_root))


def run_web(cfg: Config, host: str = "127.0.0.1", port: int = 8766, open_browser: bool = True) -> None:
    if host not in {"127.0.0.1", "::1"}:
        raise ValueError("LightWorker Web only binds to a loopback address")
    rewrite_proxy = None
    for name, gateway in cfg.gateways.items():
        if gateway.enabled and gateway.base_url and not gateway.supports_output_schema:
            try:
                # The proxy forwards the full request path (e.g. /v1/responses),
                # so the upstream root must not include a trailing /v1 segment.
                upstream = gateway.base_url.rstrip("/")
                if upstream.endswith("/v1"):
                    upstream = upstream[:-3]
                api_key = None
                if gateway.api_key_env:
                    api_key = __import__("os").environ.get(gateway.api_key_env)
                proxy_port = pick_free_port(8319)
                proxy_server, _ = start_rewrite_proxy(upstream, api_key, port=proxy_port)
                rewrite_proxy = proxy_server
                cfg.set_gateway_base_url(name, f"http://127.0.0.1:{proxy_port}/v1")
                print(
                    f"Rewrite proxy for gateway {name}: {upstream} -> http://127.0.0.1:{proxy_port}/v1",
                    flush=True,
                )
            except OSError as exc:
                print(f"Warning: failed to start rewrite proxy for gateway {name}: {exc}", flush=True)
    store = TaskStore(cfg.db_path)
    scheduler = Scheduler(cfg, store)
    service = LightWorkerService(cfg, store, scheduler)
    scheduler.start_background(reconcile=True, allow_passive=True)
    token = secrets.token_urlsafe(32)
    static_root = cfg.package_root / "web"
    server = create_http_server(host, port, service, token, static_root)
    display_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    url = f"http://{display_host}:{server.server_address[1]}/"
    print(f"LightWorker Web: {url}", flush=True)
    print("Press Ctrl+C to stop. Mutating API calls require the per-process browser token.", flush=True)
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if rewrite_proxy is not None:
            rewrite_proxy.shutdown()
            rewrite_proxy.server_close()
        scheduler.stop(wait=True)
