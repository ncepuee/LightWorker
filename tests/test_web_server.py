from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from lightworker import __version__, dsh_integration
from lightworker.config import Config
from lightworker.service import LightWorkerService
from lightworker.store import TaskStore
from lightworker.web_server import create_http_server, host_allowed


class FakeService:
    class Config:
        cache_warm_window_seconds = 300

    cfg = Config()

    def doctor(self):
        return {"allowed_models": ["gpt-5.6-sol"], "gateways": [{"name": "opencodex", "enabled": True, "reachable": True, "credential_configured": True, "response_mode": "native", "default": True}]}

    def list_tasks(self, status=None, limit=200):
        return {"tasks": [], "status": status, "limit": limit}

    def orchestrate(self, **body):
        return {"root_task_id": "task-test", "status": "queued", **body}

    def list_orchestration_templates(self):
        return [
            {
                "id": "google_adk_graph",
                "name": "Google ADK Graph",
                "category": "parallel",
                "mode": "fixed_dag",
                "description": "fan-out then join",
                "when_to_use": "independent probes",
            }
        ]

    def get_orchestration_template(self, template_id):
        return {"id": template_id, "name": "Template", "mode": "fixed_dag"}

    def run_orchestration_template(self, template_id, objective, workspace, **kwargs):
        return {
            "template_id": template_id,
            "template_mode": "fixed_dag",
            "root_id": "root-template",
            "tasks": [{"task_id": "task-template", "name": "probe_1", "status": "queued"}],
            "objective": objective,
            "workspace": workspace,
            **kwargs,
        }

    def retry_fallback(self, task_id):
        return {"task_id": "task-retry", "status": "queued", "retry_of": task_id, "gateway": "cliproxyapi"}

    def escalate(self, task_id, profile=None):
        return {"task_id": "task-deep", "status": "queued", "escalation_of": task_id, "profile": profile or "deep_worker"}

    def approve(self, task_id, approval_id=None, scope_digest=None):
        return {"task_id": task_id, "status": "queued", "approval_id": approval_id, "scope_digest": scope_digest}

    def configure_claude_mcp(self, *, lite=True, remove=False):
        return {"action": "removed" if remove else "installed", "mode": "lite" if lite else "full", "status": {"mcp_configured": not remove}}

    def cache_metrics(self, model=None, gateway=None, window_seconds=None):
        return {"model": model, "gateway": gateway, "window_seconds": window_seconds, "warm": {"samples": 0, "cache_hit_rate": None}, "cohorts": [], "target": {"status": "insufficient_samples"}}


def request_json(url: str, method: str = "GET", token: str | None = None, body=None):
    headers = {"Host": "127.0.0.1"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["X-LightWorker-Token"] = token
    request = Request(url, data=data, headers=headers, method=method)
    with urlopen(request, timeout=2) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def test_web_health_static_and_mutation_token():
    static_root = Path(__file__).resolve().parents[1] / "lightworker" / "web"
    server = create_http_server("127.0.0.1", 0, FakeService(), "test-token", static_root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, payload = request_json(f"{base}/api/health")
        assert status == 200
        assert payload == {"status": "ok", "service": "lightworker", "version": __version__}

        status, payload = request_json(f"{base}/api/cache-metrics?model=deepseek%2Fdeepseek-v4-flash&window_seconds=60")
        assert status == 200
        assert payload["window_seconds"] == 60

        with urlopen(f"{base}/", timeout=2) as response:
            html = response.read().decode("utf-8")
            assert response.status == 200
            assert "LightWorker" in html
            assert f'aria-label="LightWorker 当前版本">v{__version__}</span>' in html
            assert "__LIGHTWORKER_VERSION__" not in html
            assert "test-token" in html
            assert "/favicon.svg" in html
            assert "/lightworker-app-icon.png" in html
            assert 'class="icon-btn" id="close-task-dialog"' in html
            assert 'id="single-gateway"' in html
            assert 'id="single-profile"' in html
            assert 'id="single-channel"' in html
            assert 'id="template-id"' in html
            assert 'id="dlg-pattern-gallery"' in html
            assert 'id="pattern-gallery"' in html
            assert 'data-route="patterns"' in html
            assert 'id="submit-template"' in html
            assert 'id="submit-pattern"' in html
            assert 'id="detail-route"' in html

        with urlopen(f"{base}/logo.svg", timeout=2) as response:
            assert response.status == 200
            assert response.headers.get_content_type() == "image/svg+xml"
            assert b"LightWorker" in response.read()

        with urlopen(f"{base}/lightworker-app-icon.png", timeout=2) as response:
            assert response.status == 200
            assert response.headers.get_content_type() == "image/png"
            assert response.read(8) == b"\x89PNG\r\n\x1a\n"

        for icon in ("antigravity-icon.svg", "claude-icon.svg", "codex-icon.svg", "deepseek-icon.svg", "cursor-icon.svg"):
            assert f'src="/{icon}"' in html
            with urlopen(f"{base}/{icon}", timeout=2) as response:
                assert response.headers.get_content_type() == "image/svg+xml"
                assert response.read() == (static_root / icon).read_bytes()

        try:
            request_json(
                f"{base}/api/orchestrate",
                method="POST",
                body={"objective": "test", "workspace": "G:\\workspace"},
            )
        except HTTPError as exc:
            assert exc.code == 403
        else:  # pragma: no cover - protects the security boundary
            raise AssertionError("Mutation without a token should be rejected")

        status, payload = request_json(
            f"{base}/api/orchestrate",
            method="POST",
            token="test-token",
            body={"objective": "test", "workspace": "G:\\workspace"},
        )
        assert status == 202
        assert payload["root_task_id"] == "task-test"

        status, payload = request_json(
            f"{base}/api/integrations/claude/mcp",
            method="POST",
            token="test-token",
            body={"lite": False},
        )
        assert status == 200
        assert payload["action"] == "installed" and payload["mode"] == "full"
        with pytest.raises(HTTPError) as rejected:
            request_json(f"{base}/api/integrations/claude/mcp", method="POST", token="test-token", body={"lite": "yes"})
        assert rejected.value.code == 400

        status, payload = request_json(f"{base}/api/templates")
        assert status == 200
        assert payload["templates"][0]["id"] == "google_adk_graph"

        status, payload = request_json(
            f"{base}/api/templates/run",
            method="POST",
            token="test-token",
            body={
                "template_id": "google_adk_graph",
                "objective": "probe",
                "workspace": "G:\\workspace",
            },
        )
        assert status == 202
        assert payload["template_id"] == "google_adk_graph"
        assert payload["root_id"] == "root-template"

        status, payload = request_json(
            f"{base}/api/tasks/task-old/retry-fallback",
            method="POST",
            token="test-token",
            body={},
        )
        assert status == 202
        assert payload["retry_of"] == "task-old"

        status, payload = request_json(
            f"{base}/api/tasks/task-old/escalate",
            method="POST",
            token="test-token",
            body={},
        )
        assert status == 202
        assert payload["profile"] == "deep_worker"

        status, payload = request_json(
            f"{base}/api/tasks/task-write/approve",
            method="POST",
            token="test-token",
            body={"approval_id": "approval-test", "scope_digest": "a" * 64},
        )
        assert status == 200
        assert payload["approval_id"] == "approval-test"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_web_dsh_bundle_route_requires_token_and_creates_bundle(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "dsh-home"))
    monkeypatch.setenv("DSH_PROFILE_DIR", str(tmp_path / "dsh-profile"))
    monkeypatch.setattr(dsh_integration, "dsh_cli_path", lambda command: None)

    cfg = Config(home=tmp_path / "state")
    cfg.ensure_dirs()
    service = LightWorkerService(cfg, TaskStore(cfg.db_path), None)  # type: ignore[arg-type]
    server = create_http_server("127.0.0.1", 0, service, "dsh-token", cfg.package_root / "web")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/api/integrations/dsh/bundle"
    try:
        with pytest.raises(HTTPError) as error:
            request_json(url, method="POST", body={})
        # The shared token middleware reports unauthorized mutations as 403.
        assert error.value.code in {401, 403}

        with pytest.raises(HTTPError) as error:
            request_json(url, method="POST", token="dsh-token", body={"lite": "false"})
        assert error.value.code == 400

        status, payload = request_json(url, method="POST", token="dsh-token", body={"lite": True})
        assert status == 200
        assert payload["action"] in {"created", "updated", "unchanged"}
        bundle_dir = Path(payload["bundle_path"])
        assert bundle_dir.is_dir()
        assert bundle_dir == dsh_integration.dsh_bundle_dir(cfg)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_host_validation_rejects_ambiguous_or_non_loopback_values() -> None:
    assert host_allowed("127.0.0.1:8766")
    assert host_allowed("[::1]:8766")
    assert not host_allowed("localhost:8766")
    assert not host_allowed("127.0.0.1.example:8766")
    assert not host_allowed("127.0.0.1:99999")
