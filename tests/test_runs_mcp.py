from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
from contextlib import redirect_stdout
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from lightworker.cli import main as cli_main
from lightworker.config import Config, load_config
from lightworker.mcp_server import LITE_TOOLS, MCPServer
from lightworker.scheduler import Scheduler
from lightworker.service import LightWorkerService
from lightworker.store import TaskStore
from lightworker.web_server import create_http_server


def test_stdio_uses_utf8_with_a_legacy_console_encoding(tmp_path):
    request = {"jsonrpc": "2.0", "id": "测试 🌐", "method": "tools/list"}
    result = subprocess.run(
        [sys.executable, "-m", "lightworker", "--home", str(tmp_path), "mcp", "--lite"],
        input=(json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"),
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
        timeout=20,
        check=True,
    )
    payload = json.loads(result.stdout.decode("utf-8"))
    assert payload["id"] == request["id"]
    assert len(payload["result"]["tools"]) == 7


def _mcp_call(server: MCPServer, method: str, params: dict | None = None, req_id: int = 1) -> dict:
    buf = io.StringIO()
    with redirect_stdout(buf):
        server._handle({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
    lines = [line for line in buf.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1
    return json.loads(lines[0])


def _tool_call(server: MCPServer, name: str, arguments: dict) -> tuple[bool, dict]:
    resp = _mcp_call(server, "tools/call", {"name": name, "arguments": arguments})
    result = resp["result"]
    return bool(result["isError"]), result["structuredContent"]


def _make_server(tmp_path: Path, *, lite: bool = True, allow_approve: bool = False) -> tuple[MCPServer, Path]:
    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)
    cfg = Config(
        home=tmp_path / "state",
        worker_harness="claude",
        allow_coordinator_gate_approve=allow_approve,
    )
    cfg.ensure_dirs()
    return MCPServer(cfg, lite=lite), ws


def test_lite_mcp_exposes_exact_seven_tools_and_full_keeps_legacy(tmp_path: Path) -> None:
    lite_srv, _ = _make_server(tmp_path, lite=True)
    init = _mcp_call(lite_srv, "initialize", {})
    assert init["result"]["serverInfo"]["name"] == "lightworker-lite"
    listed = _mcp_call(lite_srv, "tools/list", {})
    names = [tool["name"] for tool in listed["result"]["tools"]]
    assert names == [tool["name"] for tool in LITE_TOOLS]
    assert len(names) == 7

    full_srv, _ = _make_server(tmp_path / "full", lite=False)
    full_names = {tool["name"] for tool in _mcp_call(full_srv, "tools/list", {})["result"]["tools"]}
    assert set(names).issubset(full_names)
    assert {"orchestrate", "delegate_task", "doctor", "run_orchestration_template"}.issubset(full_names)


@pytest.mark.parametrize("raw", ['"false"', '"true"', "0", "1"])
def test_coordinator_approval_accepts_only_toml_booleans(tmp_path: Path, raw: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(f"[runner]\nallow_coordinator_gate_approve = {raw}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"allow_coordinator_gate_approve must be a boolean"):
        load_config(home=tmp_path)


@pytest.mark.parametrize(("raw", "expected"), [("false", False), ("true", True)])
def test_coordinator_approval_reads_explicit_boolean(tmp_path: Path, raw: str, expected: bool) -> None:
    assert not load_config(home=tmp_path).allow_coordinator_gate_approve
    (tmp_path / "config.toml").write_text(f"[runner]\nallow_coordinator_gate_approve = {raw}\n", encoding="utf-8")
    assert load_config(home=tmp_path).allow_coordinator_gate_approve is expected


@pytest.mark.parametrize(("section", "name"), [
    ("runner", "allow_dirty_worktree_source"),
    ("runner", "retain_redacted_raw_results"),
    ("runner", "codex_ignore_user_config"),
    ("runner", "codex_sandbox_network_access"),
    ("runner", "cache_affinity_enabled"),
    ("gateways.legacy", "enabled"),
    ("gateways.legacy", "supports_output_schema"),
])
def test_config_flags_reject_quoted_false(tmp_path: Path, section: str, name: str) -> None:
    (tmp_path / "config.toml").write_text(f'[{section}]\n{name} = "false"\n', encoding="utf-8")
    with pytest.raises(ValueError, match=f"{name} must be a boolean"):
        load_config(home=tmp_path)


@pytest.mark.parametrize(("tool", "field"), [("worker_read", "full"), ("run_check", "peek"), ("run_check", "include_read")])
def test_mcp_boolean_fields_reject_strings(tmp_path: Path, tool: str, field: str) -> None:
    srv, _ = _make_server(tmp_path)
    required = {"task_id": "fixture"} if tool == "worker_read" else {"run_id": "fixture"}
    err, result = _tool_call(srv, tool, {**required, field: "false"})
    assert err and f"{field} must be a boolean" in result["error"]


@pytest.mark.parametrize("allowed", [False, True])
def test_full_mcp_approval_checks_policy_receipt_and_actor(tmp_path: Path, allowed: bool) -> None:
    srv, ws = _make_server(tmp_path, lite=False, allow_approve=allowed)
    err, task = _tool_call(srv, "delegate_task", {
        "objective": "Update fixture documentation", "workspace": str(ws), "kind": "execute", "harness": "claude",
    })
    assert not err and task["status"] == "awaiting_approval"
    task_id = task["task_id"]
    spec = srv.store.get_spec(task_id)
    receipt = {"task_id": task_id, "approval_id": spec.approval_id, "scope_digest": spec.approval_scope_digest}
    if allowed:
        err, _ = _tool_call(srv, "approve_task", {**receipt, "scope_digest": "0" * 64})
        assert err
        assert srv.store.get_task(task_id)["status"] == "awaiting_approval"

    err, result = _tool_call(srv, "approve_task", receipt)
    if allowed:
        assert not err and result["status"] == "queued"
        expected_actor = "mcp_coordinator"
    else:
        assert err and "disabled" in result["error"]
        assert srv.store.get_task(task_id)["status"] == "awaiting_approval"
        assert all(e["event_type"] != "approval.granted" for e in srv.store.events(task_id))
        srv.service.approve(task_id, spec.approval_id, spec.approval_scope_digest)
        expected_actor = "local_user"
    grants = [e["payload"] for e in srv.store.events(task_id) if e["event_type"] == "approval.granted"]
    assert [g["actor"] for g in grants] == [expected_actor]


def test_mcp_routes_default_readonly_work_to_an_enforcing_agent(tmp_path: Path, monkeypatch) -> None:
    srv, workspace = _make_server(tmp_path)
    srv.cfg.worker_harness = "grok"
    monkeypatch.setattr("lightworker.worker.CodexWorker.available", lambda self: False)
    monkeypatch.setattr("lightworker.worker.ZCodeWorker.available", lambda self: False)
    monkeypatch.setattr(
        "lightworker.worker.GenericCliWorker.available",
        lambda self: self.profile.name in {"grok", "cursor", "antigravity", "aider"},
    )
    err, opened = _tool_call(srv, "run_open", {"objective": "Inspect fixture", "workspace": str(workspace)})
    assert not err
    agents = {row["name"]: row for row in opened["agents"]}
    for name in ("grok", "cursor", "antigravity"):
        assert agents[name]["available"] and not agents[name]["readonly_supported"]
    err, result = _tool_call(srv, "worker_spawn", {
        "run_id": opened["run_id"], "tasks": [{"title": "Inspect", "spec": "Read fixture"}],
    })
    assert not err
    assert srv.store.get_spec(result["spawned"][0]["task_id"]).harness == "aider"


def test_run_lifecycle_dag_inbox_and_compact_read(tmp_path: Path) -> None:
    srv, ws = _make_server(tmp_path, lite=True)

    err, opened = _tool_call(srv, "run_open", {"objective": "审计认证模块并总结风险", "workspace": str(ws)})
    assert not err
    run_id = opened["run_id"]
    assert run_id.startswith("run-")
    assert opened["status"] == "active"
    assert "next_action" in opened

    # Spawn 2 parallel probes + 1 dependent reviewer referencing Chinese titles.
    err, spawned = _tool_call(
        srv,
        "worker_spawn",
        {
            "run_id": run_id,
            "tasks": [
                {"title": "代码结构调研", "spec": "Inspect auth module layout", "agent": "claude"},
                {"title": "测试覆盖分析", "spec": "Inspect auth tests", "agent": "claude"},
                {
                    "title": "综合审查",
                    "spec": "Merge findings from both probes",
                    "agent": "claude",
                    "mode": "review",
                    "depends_on": ["代码结构调研", "测试覆盖分析"],
                },
            ],
        },
    )
    assert not err
    assert len(spawned["spawned"]) == 3
    by_title = {item["title"]: item for item in spawned["spawned"]}
    assert set(by_title["综合审查"]["depends_on"]) == {
        by_title["代码结构调研"]["task_id"],
        by_title["测试覆盖分析"]["task_id"],
    }

    # Incremental cross-turn spawn depending on an earlier task_id in the same Run.
    probe_id = by_title["代码结构调研"]["task_id"]
    err, followup = _tool_call(
        srv,
        "worker_spawn",
        {
            "run_id": run_id,
            "tasks": [
                {
                    "title": "补充日志排查",
                    "spec": "Check error logs",
                    "agent": "claude",
                    "depends_on": [probe_id],
                }
            ],
        },
    )
    assert not err
    assert followup["spawned"][0]["depends_on"] == [probe_id]

    # Simulate worker completion -> automatic worker_done inbox message.
    srv.store.update_status(
        probe_id,
        "completed",
        result={
            "status": "completed",
            "summary": "Found missing retry guard in auth_login.py",
            "evidence": [{"file": "auth_login.py", "line": 42, "finding": "No backoff on 500"}],
            "changed_files": [],
            "tests": [],
            "risks": ["Burst retries may exhaust pool"],
            "followups": ["Add bounded exponential backoff"],
        },
    )

    # Peek does NOT consume unread inbox messages.
    err, peeked = _tool_call(srv, "run_check", {"run_id": run_id, "peek": True})
    assert not err
    assert len(peeked["messages"]) == 1
    assert peeked["messages"][0]["type"] == "worker_done"
    assert "auth_login.py" in peeked["messages"][0]["body"]

    # Normal run_check drains unread messages (FIFO) and returns compact receipt.
    err, checked = _tool_call(srv, "run_check", {"run_id": run_id})
    assert not err
    assert len(checked["messages"]) == 1
    assert checked["counts"]["completed"] == 1
    assert checked["counts"]["total"] == 4
    assert not checked["done"]

    # Second run_check without new events has empty unread inbox.
    err, checked_again = _tool_call(srv, "run_check", {"run_id": run_id})
    assert not err
    assert checked_again["messages"] == []

    # Compact vs full worker_read.
    err, compact = _tool_call(srv, "worker_read", {"task_id": probe_id})
    assert not err
    assert compact["summary"] == "Found missing retry guard in auth_login.py"
    assert "route_audit" not in compact

    err, full = _tool_call(srv, "worker_read", {"task_id": probe_id, "full": True})
    assert not err
    assert "route_audit" in full
    assert "events" in full


def test_write_gate_default_denies_coordinator_approve_and_supports_opt_in(tmp_path: Path) -> None:
    srv, ws = _make_server(tmp_path / "strict", lite=True, allow_approve=False)
    _, opened = _tool_call(srv, "run_open", {"objective": "Fix login bug", "workspace": str(ws)})
    run_id = opened["run_id"]

    err, spawned = _tool_call(
        srv,
        "worker_spawn",
        {
            "run_id": run_id,
            "tasks": [{"title": "Patch login", "spec": "Fix null deref", "agent": "claude", "mode": "write"}],
        },
    )
    assert not err
    task_id = spawned["spawned"][0]["task_id"]
    assert spawned["spawned"][0]["status"] == "awaiting_approval"
    assert spawned["pending_gates"] == [task_id]

    # Gate message appears in inbox.
    err, check = _tool_call(srv, "run_check", {"run_id": run_id})
    assert not err
    assert any(m["type"] == "gate" for m in check["messages"])
    assert len(check["pending_gates"]) == 1

    # Coordinator cannot self-approve by default.
    err, denied_auto = _tool_call(srv, "gate_decide", {"task_id": task_id, "decision": "approve"})
    assert err
    assert "disabled" in denied_auto["error"]
    assert srv.store.get_task(task_id)["status"] == "awaiting_approval"
    assert all(e["event_type"] != "approval.granted" for e in srv.store.events(task_id))

    # Coordinator CAN deny with a reason.
    err, denied = _tool_call(
        srv,
        "gate_decide",
        {"task_id": task_id, "decision": "deny", "reason": "Need read-only probe first"},
    )
    assert not err
    assert denied["decision"] == "denied"
    assert denied["status"] == "cancelled"

    # With allow_coordinator_gate_approve=True, coordinator approval succeeds.
    srv_opt, ws_opt = _make_server(tmp_path / "optin", lite=True, allow_approve=True)
    _, opened2 = _tool_call(srv_opt, "run_open", {"objective": "Fix login bug", "workspace": str(ws_opt)})
    _, spawned2 = _tool_call(
        srv_opt,
        "worker_spawn",
        {
            "run_id": opened2["run_id"],
            "tasks": [{"title": "Patch login", "spec": "Fix null deref", "agent": "claude", "mode": "write"}],
        },
    )
    tid2 = spawned2["spawned"][0]["task_id"]
    err, approved = _tool_call(
        srv_opt,
        "gate_decide",
        {"task_id": tid2, "decision": "approve", "reason": "Scoped to one file"},
    )
    assert not err
    assert approved["decision"] == "approved"
    assert approved["status"] == "queued"
    grants = [e["payload"] for e in srv_opt.store.events(tid2) if e["event_type"] == "approval.granted"]
    assert [g["actor"] for g in grants] == ["mcp_coordinator"]


def test_worker_control_retry_and_run_note(tmp_path: Path) -> None:
    srv, ws = _make_server(tmp_path, lite=True)
    _, opened = _tool_call(srv, "run_open", {"objective": "Debug flaky test", "workspace": str(ws)})
    run_id = opened["run_id"]
    _, spawned = _tool_call(
        srv,
        "worker_spawn",
        {"run_id": run_id, "tasks": [{"title": "Probe test", "spec": "Inspect flake", "agent": "claude"}]},
    )
    old_id = spawned["spawned"][0]["task_id"]
    srv.store.update_status(old_id, "failed", error="CLI timed out")

    err, refused = _tool_call(
        srv,
        "worker_control",
        {"task_id": old_id, "action": "retry", "agent": "cursor", "spec": "Inspect flake with shorter scope"},
    )
    assert err and "allow_unenforced_readonly" in refused["error"]
    err, retried = _tool_call(
        srv,
        "worker_control",
        {"task_id": old_id, "action": "retry", "agent": "aider", "spec": "Inspect flake with shorter scope"},
    )
    assert not err
    assert retried["retry_of"] == old_id
    assert retried["agent"] == "aider"
    assert retried["status"] == "queued"

    err, note = _tool_call(
        srv,
        "run_note",
        {"run_id": run_id, "body": "Switched retry to aider CLI", "task_id": retried["task_id"]},
    )
    assert not err
    assert note["run_id"] == run_id

    err, check = _tool_call(srv, "run_check", {"run_id": run_id})
    assert not err
    assert any(m["type"] == "note" and "aider CLI" in m["body"] for m in check["messages"])


def test_cli_mcp_config_lite_json_and_toml(tmp_path: Path) -> None:
    buf_json = io.StringIO()
    with redirect_stdout(buf_json):
        rc = cli_main(["--home", str(tmp_path / "state"), "mcp-config", "--lite", "--format", "json"])
    assert rc == 0
    parsed = json.loads(buf_json.getvalue())
    entry = parsed["mcpServers"]["lightworker-lite"]
    assert "--lite" in entry["args"]

    buf_toml = io.StringIO()
    with redirect_stdout(buf_toml):
        rc = cli_main(["--home", str(tmp_path / "state"), "mcp-config", "--lite", "--format", "toml"])
    assert rc == 0
    assert "[mcp_servers.lightworker_lite]" in buf_toml.getvalue()
    assert '"--lite"' in buf_toml.getvalue()


def test_web_api_runs_endpoints_peek_without_consuming_mcp_inbox(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    cfg = Config(home=tmp_path / "state", worker_harness="claude")
    cfg.ensure_dirs()
    store = TaskStore(cfg.db_path)
    scheduler = Scheduler(cfg, store)
    service = LightWorkerService(cfg, store, scheduler)
    static_root = Path(__file__).resolve().parents[1] / "lightworker" / "web"
    server = create_http_server("127.0.0.1", 0, service, "web-tok", static_root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def req(path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
        headers = {"Host": "127.0.0.1"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
            headers["X-LightWorker-Token"] = "web-tok"
        r = Request(f"{base}{path}", data=data, headers=headers, method=method)
        with urlopen(r, timeout=3) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    try:
        st, created = req("/api/runs", "POST", {"objective": "Web Run test", "workspace": str(ws)})
        assert st == 201
        run_id = created["run_id"]

        st, spawned = req(
            f"/api/runs/{run_id}/spawn",
            "POST",
            {"tasks": [{"title": "Write fix", "spec": "Edit readme", "agent": "claude", "mode": "write"}]},
        )
        assert st == 202
        tid = spawned["spawned"][0]["task_id"]

        # Web GET /api/runs/<id> peeks without draining unread messages for MCP.
        st, web_detail = req(f"/api/runs/{run_id}")
        assert st == 200
        assert len(web_detail["messages"]) == 1

        # MCP run_check still sees the unread gate message!
        mcp_check = service.runs.run_check(run_id)
        assert len(mcp_check["messages"]) == 1

        # Human note via Web API shows up in MCP inbox.
        st, note_res = req(f"/api/runs/{run_id}/notes", "POST", {"body": "Hold off until tests pass"})
        assert st == 201
        mcp_check2 = service.runs.run_check(run_id)
        assert any("Hold off until tests pass" in m["body"] for m in mcp_check2["messages"])

        # Deny via Web API cancels the write gate.
        st, denied = req(f"/api/tasks/{tid}/deny", "POST", {"reason": "Not needed"})
        assert st == 200
        assert denied["status"] == "cancelled"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
