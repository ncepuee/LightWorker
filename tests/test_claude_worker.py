"""Native Claude Code harness (ClaudeWorker).

The fake ``claude`` used here is a Python script that reads the prompt from
stdin and replays the stream-json event shapes emitted by Claude Code 2.1.x
(``system/init`` → ``assistant`` → ``result``), including the
``is_error``/``api_error`` envelope Claude Code uses for auth failures.
"""

import json
import sys
from pathlib import Path

import pytest

from lightworker.claude_worker import (
    ClaudeWorker,
    claude_environment,
    claude_result_error,
    claude_route_verification,
    claude_usage,
)
from lightworker.config import load_config
from lightworker.models import TaskSpec
from lightworker.scheduler import Scheduler
from lightworker.service import LightWorkerService
from lightworker.store import TaskStore
from lightworker.worker import build_worker


RESULT = {
    "status": "completed",
    "summary": "claude native ok",
    "evidence": [],
    "changed_files": [],
    "tests": [],
    "risks": [],
    "followups": [],
}


def make_config(tmp_path: Path, text: str = ""):
    config_path = tmp_path / "config.toml"
    if text:
        config_path.write_text(text, encoding="utf-8")
    return load_config(home=tmp_path, config_path=config_path)


def make_spec(**overrides) -> TaskSpec:
    defaults = {"objective": "inspect", "workspace": str(Path(".")), "harness": "claude"}
    defaults.update(overrides)
    return TaskSpec(**defaults)


def fake_claude_config(tmp_path: Path, events: list[dict], *, exit_code: int = 0, extra: str = "") -> object:
    """Point the claude profile at a script that replays ``events`` as NDJSON."""
    script = tmp_path / "fake-claude.py"
    script.write_text(
        "import json, sys\n"
        "prompt = sys.stdin.read()\n"
        "assert 'LightWorker prompt protocol' in prompt, prompt[:200]\n"
        "assert '-p' in sys.argv and 'stream-json' in sys.argv, sys.argv\n"
        f"events = json.loads({json.dumps(json.dumps(events))})\n"
        "for event in events:\n"
        "    print(json.dumps(event), flush=True)\n"
        "print('diagnostic line on stderr', file=sys.stderr)\n"
        f"sys.exit({exit_code})\n",
        encoding="utf-8",
    )
    return make_config(
        tmp_path,
        f"""
[runner]
{extra}

[agents.claude]
command = '{sys.executable}'
common_args = ["{script.as_posix()}"]
""",
    )


def init_event(model: str = "claude-sonnet-5-5") -> dict:
    return {
        "type": "system",
        "subtype": "init",
        "session_id": "claude-session-1",
        "model": model,
        "permissionMode": "plan",
        "cwd": "C:/work",
        "tools": ["Read", "Grep", "Glob", "StructuredOutput"],
        "mcp_servers": [],
        "claude_code_version": "2.1.337",
        "apiKeySource": "none",
        "skills": ["x"] * 50,
        "slash_commands": ["y"] * 50,
    }


def assistant_event(model: str = "claude-sonnet-5-5") -> dict:
    return {
        "type": "assistant",
        "session_id": "claude-session-1",
        "message": {
            "model": model,
            "role": "assistant",
            "content": [{"type": "text", "text": "x" * 9000}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        },
    }


def success_result(**overrides) -> dict:
    event = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "session_id": "claude-session-1",
        "num_turns": 3,
        "duration_ms": 4200,
        "total_cost_usd": 0.0123,
        "result": "",
        "structured_output": RESULT,
        "usage": {
            "input_tokens": 100,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 900,
            "output_tokens": 50,
        },
        "modelUsage": {"claude-sonnet-5-5": {"inputTokens": 100, "outputTokens": 50, "costUSD": 0.0123}},
        "permission_denials": [],
    }
    event.update(overrides)
    return event


def run_worker(cfg, spec: TaskSpec, cwd: Path):
    events: list[tuple[str, dict]] = []
    worker = build_worker(cfg, spec)
    assert isinstance(worker, ClaudeWorker)
    result = worker.run(
        "task-claude",
        spec,
        cwd,
        on_event=lambda event_type, payload: events.append((event_type, payload)),
        on_pid=lambda pid: None,
        is_cancelled=lambda: False,
    )
    return result, events


# --- selection and argv -----------------------------------------------------


def test_build_worker_selects_claude_worker(tmp_path):
    cfg = make_config(tmp_path)
    for name in ("claude",):
        worker = build_worker(cfg, make_spec(harness=name))
        assert isinstance(worker, ClaudeWorker)
        assert worker.profile.name == "claude"


def _argv(cfg, tmp_path, monkeypatch, **spec_overrides):
    worker = ClaudeWorker(cfg)
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["claude"])
    return worker._build_args(
        make_spec(**spec_overrides),
        str(tmp_path),
        "PROMPT_TEXT",
        schema_text='{"type": "object"}',
    )


def test_readonly_argv_uses_stream_json_plan_mode_and_full_isolation(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    args, stdin_text = _argv(
        cfg,
        tmp_path,
        monkeypatch,
        kind="explore",
        sandbox="read-only",
        requested_model="sonnet",
        requested_reasoning_effort="high",
    )
    assert stdin_text == "PROMPT_TEXT"
    assert "PROMPT_TEXT" not in args
    assert args[0] == "claude" and "-p" in args
    assert args[args.index("--output-format") + 1] == "stream-json"
    assert "--verbose" in args
    assert args[args.index("--permission-mode") + 1] == "plan"
    assert args[args.index("--permission-prompts") + 1] == "none"
    assert args[args.index("--disallowedTools") + 1] == "Edit,Write,NotebookEdit"
    assert "--safe-mode" in args and "--strict-mcp-config" in args
    assert "--no-session-persistence" in args
    assert "--exclude-dynamic-system-prompt-sections" in args
    assert args[args.index("--model") + 1] == "sonnet"
    assert args[args.index("--effort") + 1] == "high"
    assert args[args.index("--json-schema") + 1] == '{"type":"object"}'
    assert "--max-budget-usd" not in args
    assert "--dangerously-skip-permissions" not in args


def test_json_schema_drops_dialect_claude_code_cannot_load(tmp_path, monkeypatch):
    """Claude Code 2.1.x rejects ``$schema: draft/2020-12`` passed via --json-schema."""
    cfg = make_config(tmp_path)
    worker = ClaudeWorker(cfg)
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["claude"])
    real_schema = (cfg.schemas_dir / "result.schema.json").read_text(encoding="utf-8")
    assert "draft/2020-12" in real_schema
    args, _ = worker._build_args(
        make_spec(kind="explore", sandbox="read-only"), str(tmp_path), "P", schema_text=real_schema
    )
    passed = json.loads(args[args.index("--json-schema") + 1])
    assert "$schema" not in passed
    assert passed["required"] == json.loads(real_schema)["required"]


def test_write_argv_uses_accept_edits_and_keeps_bypass_opt_in(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    args, _ = _argv(cfg, tmp_path, monkeypatch, kind="execute", sandbox="workspace-write")
    assert args[args.index("--permission-mode") + 1] == "acceptEdits"
    assert "--disallowedTools" not in args
    assert "--dangerously-skip-permissions" not in args
    assert "--model" not in args  # managed marker is never forwarded

    opted = make_config(tmp_path, "[agents.claude]\nallow_auto_permissions = true\n")
    opted_args, _ = _argv(opted, tmp_path, monkeypatch, kind="execute", sandbox="workspace-write")
    assert "--dangerously-skip-permissions" in opted_args
    readonly_args, _ = _argv(opted, tmp_path, monkeypatch, kind="explore", sandbox="read-only")
    assert "--dangerously-skip-permissions" not in readonly_args


def test_claude_runner_options_shape_argv(tmp_path, monkeypatch):
    cfg = make_config(
        tmp_path,
        """
[runner]
claude_isolation = "mcp"
claude_max_budget_usd = 0.75
claude_session_persistence = true
""",
    )
    args, _ = _argv(cfg, tmp_path, monkeypatch, kind="explore", sandbox="read-only")
    assert "--strict-mcp-config" in args
    assert "--safe-mode" not in args
    assert args[args.index("--max-budget-usd") + 1] == "0.75"
    assert "--no-session-persistence" not in args

    off = make_config(tmp_path, '[runner]\nclaude_isolation = "off"\n')
    off_args, _ = _argv(off, tmp_path, monkeypatch, kind="explore", sandbox="read-only")
    assert "--strict-mcp-config" not in off_args and "--safe-mode" not in off_args


def test_user_extra_args_cannot_override_stream_protocol(tmp_path, monkeypatch):
    cfg = make_config(
        tmp_path,
        '[agents.claude]\ncommon_args = ["--output-format", "json", "--add-dir", "../shared"]\n',
    )
    args, _ = _argv(cfg, tmp_path, monkeypatch, kind="explore", sandbox="read-only")
    assert args.count("--output-format") == 1
    assert args[args.index("--output-format") + 1] == "stream-json"
    assert args[args.index("--add-dir") + 1] == "../shared"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('[runner]\nclaude_isolation = "paranoid"\n', "claude_isolation"),
        ("[runner]\nclaude_max_budget_usd = -1\n", "claude_max_budget_usd"),
        ('[runner]\nclaude_session_persistence = "yes"\n', "claude_session_persistence"),
    ],
)
def test_invalid_claude_runner_options_are_rejected(tmp_path, text, message):
    with pytest.raises(ValueError, match=message):
        make_config(tmp_path, text)


def test_environment_strips_parent_claude_session_coupling(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://relay.example")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "tok")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "C:/cfg")
    for name in (
        "CLAUDECODE",
        "CLAUDE_CODE_ENTRYPOINT",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDE_CODE_HOST_SESSION_ID",
        "CLAUDE_CODE_MESSAGING_TOKEN",
        "CLAUDE_CODE_CHILD_SESSION",
        "CLAUDE_CODE_SIMPLE",
        "CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH",
        "CLAUDE_AGENT_SDK_VERSION",
        "CLAUDE_PID",
        "CLAUDE_EFFORT",
    ):
        monkeypatch.setenv(name, "1")
    environment = claude_environment(cfg, ClaudeWorker(cfg).profile.env_prefixes)
    assert environment["ANTHROPIC_BASE_URL"] == "https://relay.example"
    assert environment["ANTHROPIC_AUTH_TOKEN"] == "tok"
    assert environment["CLAUDE_CODE_OAUTH_TOKEN"] == "oauth"
    assert environment["CLAUDE_CONFIG_DIR"] == "C:/cfg"
    for name in (
        "CLAUDECODE",
        "CLAUDE_CODE_ENTRYPOINT",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDE_CODE_HOST_SESSION_ID",
        "CLAUDE_CODE_MESSAGING_TOKEN",
        "CLAUDE_CODE_CHILD_SESSION",
        "CLAUDE_CODE_SIMPLE",
        "CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH",
        "CLAUDE_AGENT_SDK_VERSION",
        "CLAUDE_PID",
        "CLAUDE_EFFORT",
    ):
        assert name not in environment
    assert environment["NO_COLOR"] == "1"


# --- pure helpers -------------------------------------------------------------


def test_usage_maps_anthropic_cache_tokens_to_lightworker_metrics():
    usage = claude_usage({
        "input_tokens": 100,
        "cache_creation_input_tokens": 200,
        "cache_read_input_tokens": 700,
        "output_tokens": 40,
    })
    assert usage == {
        "input_tokens": 1000,
        "cached_input_tokens": 700,
        "uncached_input_tokens": 300,
        "cache_creation_input_tokens": 200,
        "output_tokens": 40,
        "total_tokens": 1040,
        "cache_hit_rate": 0.7,
    }
    assert claude_usage({"input_tokens": 0, "output_tokens": 0}) is None
    assert claude_usage({}) is None


@pytest.mark.parametrize(
    ("requested", "observed", "expected"),
    [
        (None, "claude-sonnet-5-5", "unverified"),
        ("claude-managed", "claude-sonnet-5-5", "unverified"),
        ("claude-sonnet-5-5", "claude-sonnet-5-5", "verified"),
        ("claude-sonnet-4-5", "claude-sonnet-4-5-20250929", "verified"),
        ("claude-sonnet-4", "claude-sonnet-4-20250514", "verified"),
        ("claude-sonnet-4", "claude-sonnet-4-5", "mismatch"),
        ("claude-opus-4", "claude-opus-4-6", "mismatch"),
        ("claude-sonnet-4-5", "claude-sonnet-4-5-latest", "mismatch"),
        ("sonnet", "claude-sonnet-5-5", "verified"),
        ("opus[1m]", "claude-opus-5-5", "verified"),
        ("opus", "claude-sonnet-5-5", "mismatch"),
        ("claude-opus-5-5", "claude-haiku-5-5", "mismatch"),
        ("sonnet", None, "unverified"),
        ("sonnet", "<synthetic>", "unverified"),
    ],
)
def test_route_verification(requested, observed, expected):
    assert claude_route_verification(requested, observed) == expected


def test_result_error_explains_claude_failure_envelopes():
    assert claude_result_error(success_result()) is None
    auth = claude_result_error({
        "type": "result",
        "subtype": "success",
        "is_error": True,
        "api_error": "no_credential",
        "terminal_reason": "api_error",
        "result": "Not logged in · Please run /login",
    })
    assert "Not logged in" in auth and "no_credential" in auth
    budget = claude_result_error({"type": "result", "subtype": "error_max_budget_usd", "is_error": True})
    assert "budget" in budget
    schema = claude_result_error({
        "type": "result",
        "subtype": "error_max_structured_output_retries",
        "is_error": True,
    })
    assert "schema" in schema
    refusal = claude_result_error({
        "type": "result",
        "subtype": "success",
        "is_error": True,
        "stop_reason": "refusal",
        "result": "I can't help with that.",
    })
    assert "declined" in refusal


# --- end-to-end runs against the fake CLI -------------------------------------


def test_run_streams_events_and_records_native_telemetry(tmp_path):
    cfg = fake_claude_config(tmp_path, [init_event(), assistant_event(), success_result()])
    spec = make_spec(kind="explore", sandbox="read-only", requested_model="sonnet", model="claude-managed")
    result, events = run_worker(cfg, spec, tmp_path)

    assert result.status == "completed", result.error
    assert result.session_id == "claude-session-1"
    assert result.result["summary"] == "claude native ok"
    assert result.result["schema_status"] == "valid"
    assert result.result["harness"] == "claude"
    assert result.result["observed_model"] == "claude-sonnet-5-5"
    assert result.result["route_verification"] == "verified"
    assert result.result["cost_usd"] == pytest.approx(0.0123)
    assert result.result["num_turns"] == 3
    assert result.result["permission_denials"] == []

    names = [name for name, _ in events]
    assert names[0] == "worker.prompt"
    assert "claude.system.init" in names
    assert "claude.assistant" in names
    assert "claude.result" in names
    init = next(payload for name, payload in events if name == "claude.system.init")
    assert init["model"] == "claude-sonnet-5-5"
    assert "skills" not in init and "slash_commands" not in init
    assistant = next(payload for name, payload in events if name == "claude.assistant")
    assert len(json.dumps(assistant)) < 9000  # long text blocks are truncated

    observed = [payload for name, payload in events if name == "worker.route_observed"]
    assert len(observed) == 1
    assert observed[0]["model"] == "claude-sonnet-5-5"
    assert observed[0]["verification"] == "verified"

    usage = next(payload for name, payload in events if name == "worker.usage")
    assert usage["input_tokens"] == 1000
    assert usage["cached_input_tokens"] == 900
    assert usage["uncached_input_tokens"] == 100
    assert usage["cache_hit_rate"] == 0.9
    assert usage["cost_usd"] == pytest.approx(0.0123)
    assert usage["model"] == "claude-sonnet-5-5"
    assert usage["gateway"] == "claude"
    assert usage["route_verification"] == "verified"
    assert any(name == "worker.stderr" for name in names)


def test_run_reports_not_logged_in_as_failure(tmp_path):
    error_result = {
        "type": "result",
        "subtype": "success",
        "is_error": True,
        "api_error": "no_credential",
        "terminal_reason": "api_error",
        "session_id": "claude-session-2",
        "result": "Not logged in · Please run /login",
        "usage": {"input_tokens": 0, "output_tokens": 0},
    }
    synthetic = assistant_event(model="<synthetic>")
    cfg = fake_claude_config(tmp_path, [init_event(), synthetic, error_result], exit_code=1)
    result, events = run_worker(cfg, make_spec(kind="explore", sandbox="read-only"), tmp_path)
    assert result.status == "failed"
    assert "Not logged in" in result.error
    assert "no_credential" in result.error
    assert result.session_id == "claude-session-2"
    assert not any(name == "worker.usage" for name, _ in events)
    observed = [payload for name, payload in events if name == "worker.route_observed"]
    assert observed and observed[0]["model"] == "claude-sonnet-5-5"
    assert observed[0]["source_event_type"] == "claude.system.init"


def test_run_without_result_event_surfaces_stderr(tmp_path):
    cfg = fake_claude_config(tmp_path, [], exit_code=2)
    result, _ = run_worker(cfg, make_spec(kind="explore", sandbox="read-only"), tmp_path)
    assert result.status == "failed"
    assert "exited with code 2" in result.error
    assert "diagnostic line on stderr" in result.error


def test_run_records_permission_denials(tmp_path):
    denied = success_result(
        permission_denials=[
            {"tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "rm -rf build"}},
            {"tool_name": "Edit", "tool_use_id": "t2", "tool_input": {}},
        ]
    )
    cfg = fake_claude_config(tmp_path, [init_event(), denied])
    result, events = run_worker(cfg, make_spec(kind="explore", sandbox="read-only"), tmp_path)
    assert result.status == "completed"
    assert result.result["permission_denials"] == ["Bash", "Edit"]
    assert result.result["route_verification"] == "unverified"
    assert any(name == "claude.permission_denied" for name, _ in events)


def test_run_falls_back_to_result_text_when_no_structured_output(tmp_path):
    text_result = success_result(structured_output=None, result=json.dumps(RESULT))
    cfg = fake_claude_config(tmp_path, [init_event(), text_result])
    result, _ = run_worker(cfg, make_spec(kind="explore", sandbox="read-only"), tmp_path)
    assert result.status == "completed"
    assert result.result["summary"] == "claude native ok"


def test_run_refuses_readonly_when_profile_mode_was_cleared(tmp_path):
    cfg = make_config(tmp_path, "[agents.claude]\nreadonly_args = []\n")
    worker = ClaudeWorker(cfg)
    result = worker.run(
        "task-x",
        make_spec(kind="explore", sandbox="read-only"),
        tmp_path,
        on_event=lambda *a: None,
        on_pid=lambda pid: None,
        is_cancelled=lambda: False,
    )
    assert result.status == "failed"
    assert "read-only" in result.error


# --- service / doctor integration ---------------------------------------------


def _service(cfg):
    store = TaskStore(cfg.db_path)
    return LightWorkerService(cfg, store, Scheduler(cfg, store)), store


def test_route_audit_trusts_claude_verification_for_managed_model(tmp_path):
    cfg = make_config(tmp_path)
    service, store = _service(cfg)
    queued = service.delegate_task({
        "objective": "review README",
        "workspace": str(tmp_path),
        "kind": "explore",
        "harness": "claude",
    })
    task_id = queued["task_id"]
    store.add_event(task_id, "worker.route_observed", {
        "model": "claude-sonnet-5-5",
        "source_event_type": "claude.assistant",
        "verification": "unverified",
    })
    audit = service.task(task_id)["route_audit"]
    assert audit["verification"] == "unverified"
    assert audit["observed"]["model"] == "claude-sonnet-5-5"


def test_doctor_marks_claude_specialized(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    service, _ = _service(cfg)
    monkeypatch.setattr(ClaudeWorker, "available", lambda self: True)
    rows = {row["name"]: row for row in service.doctor()["harnesses"]}
    claude = rows["claude"]
    assert claude["specialized"] is True
    assert claude["available"] is True
    assert claude["protocol"] == "stream-json"
    assert claude["isolation"] == "full"
    # Login state comes from probe_auth_status, not from every doctor call.
    assert "auth" not in claude
    assert rows["cursor"]["specialized"] is False


def test_auth_status_parses_cli_json_and_caches(tmp_path, monkeypatch):
    script = tmp_path / "fake-auth.py"
    counter = tmp_path / "calls.txt"
    script.write_text(
        "import json, pathlib, sys\n"
        f"p = pathlib.Path({str(counter)!r})\n"
        "p.write_text(str(int(p.read_text() or '0') + 1) if p.exists() else '1')\n"
        "assert sys.argv[-2:] == ['auth', 'status'], sys.argv\n"
        "print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai', 'apiProvider': 'firstParty', 'email': 'x@y'}))\n",
        encoding="utf-8",
    )
    cfg = make_config(tmp_path, '[agents.claude]\ncommon_args = ["--add-dir", "../shared"]\n')
    monkeypatch.setattr(ClaudeWorker, "_command_prefix", lambda self: [sys.executable, str(script)])
    worker = ClaudeWorker(cfg)
    first = worker.auth_status()
    second = ClaudeWorker(cfg).auth_status()
    assert first == {"logged_in": True, "auth_method": "claude.ai", "api_provider": "firstParty"}
    assert second == first
    assert counter.read_text() == "1"
