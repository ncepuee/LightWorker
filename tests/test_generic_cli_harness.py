from pathlib import Path

import pytest

from lightworker.agent_profiles import (
    BUILTIN_PROFILES,
    known_harnesses,
    merge_agent_profiles,
    profile_allows_readonly_kind,
)
from lightworker.config import load_config
from lightworker.models import TaskSpec
from lightworker.policy import PolicyError
from lightworker.service import LightWorkerService
from lightworker.scheduler import Scheduler
from lightworker.store import TaskStore
from lightworker.worker import GenericCliWorker, build_worker


def make_config(tmp_path: Path, text: str = "") -> object:
    config_path = tmp_path / "config.toml"
    if text:
        config_path.write_text(text, encoding="utf-8")
    return load_config(home=tmp_path, config_path=config_path)


def make_spec(**overrides) -> TaskSpec:
    defaults = {"objective": "inspect", "workspace": str(Path("."))}
    defaults.update(overrides)
    return TaskSpec(**defaults)


def test_builtin_profiles_cover_popular_agent_clis():
    expected = {
        "claude",
        "cursor",
        "gemini",
        "opencode",
        "aider",
        "goose",
        "amp",
        "copilot",
        "kimi",
        "qwen",
        "droid",
        "antigravity",
        "crush",
        "pi",
        "grok",
    }
    assert expected.issubset(BUILTIN_PROFILES)
    assert expected.issubset(known_harnesses())


def test_custom_agent_profile_from_config(tmp_path):
    cfg = make_config(
        tmp_path,
        """
[agents.mybot]
command = "mybot"
prompt_mode = "flag"
prompt_flag = "--ask"
readonly_args = ["--plan"]
write_args = ["--edit"]
allow_auto_permissions = true
auto_permission_args = ["--yes"]
""",
    )
    assert "mybot" in cfg.known_harnesses()
    profile = cfg.agent_profiles["mybot"]
    assert profile.command == "mybot"
    assert profile.prompt_flag == "--ask"
    assert profile.allow_auto_permissions is True
    worker = build_worker(cfg, make_spec(harness="mybot"))
    assert isinstance(worker, GenericCliWorker)
    assert worker.profile.name == "mybot"


def test_generic_worker_builds_readonly_and_write_args(tmp_path):
    cfg = make_config(tmp_path)
    worker = GenericCliWorker(cfg, cfg.agent_profiles["claude"])
    readonly = worker._mode_args(make_spec(sandbox="read-only", kind="explore"))
    write = worker._mode_args(make_spec(sandbox="workspace-write", kind="execute"))
    assert readonly == ("--permission-mode", "plan")
    assert write == ("--permission-mode", "acceptEdits")


def test_cursor_readonly_uses_ask_mode(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    worker = GenericCliWorker(cfg, cfg.agent_profiles["cursor"])
    assert worker._mode_args(make_spec(sandbox="read-only", kind="explore")) == ("--mode", "ask")
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["agent"])
    args, _ = worker._build_args(
        make_spec(sandbox="read-only", kind="explore", harness="cursor"),
        str(tmp_path),
        "inspect",
    )
    assert args[args.index("--mode") + 1] == "ask"


def test_aider_keeps_yes_always_behind_opt_in(tmp_path):
    cfg = make_config(tmp_path)
    worker = GenericCliWorker(cfg, cfg.agent_profiles["aider"])
    write = worker._mode_args(make_spec(sandbox="workspace-write", kind="execute"))
    assert "--yes-always" not in write
    assert "--no-auto-commits" in cfg.agent_profiles["aider"].common_args
    opted = make_config(
        tmp_path,
        """
[agents.aider]
allow_auto_permissions = true
""",
    )
    opted_worker = GenericCliWorker(opted, opted.agent_profiles["aider"])
    opted_write = opted_worker._mode_args(make_spec(sandbox="workspace-write", kind="execute"))
    assert "--yes-always" in opted_write


def test_merge_rejects_string_boolean_for_auto_permissions():
    with pytest.raises(ValueError, match="TOML boolean"):
        merge_agent_profiles({"claude": {"allow_auto_permissions": "false"}})


def test_amp_and_continue_use_flag_prompt_mode():
    assert BUILTIN_PROFILES["amp"].prompt_mode == "flag"
    assert BUILTIN_PROFILES["amp"].prompt_flag == "--execute"
    assert BUILTIN_PROFILES["continue"].prompt_mode == "flag"
    assert BUILTIN_PROFILES["continue"].prompt_flag == "-p"
    assert BUILTIN_PROFILES["antigravity"].prompt_mode == "flag"
    assert BUILTIN_PROFILES["antigravity"].prompt_flag == "-p"
    assert BUILTIN_PROFILES["copilot"].prompt_mode == "flag"
    assert BUILTIN_PROFILES["opencode"].readonly_args == ("--agent", "plan")


def test_generic_worker_auto_permissions_opt_in(tmp_path):
    cfg = make_config(
        tmp_path,
        """
[agents.claude]
allow_auto_permissions = true
""",
    )
    worker = GenericCliWorker(cfg, cfg.agent_profiles["claude"])
    write = worker._mode_args(make_spec(sandbox="workspace-write", kind="execute"))
    assert "--dangerously-skip-permissions" in write


def test_builtin_readonly_profiles_are_marked():
    assert BUILTIN_PROFILES["claude"].supports_readonly()
    assert BUILTIN_PROFILES["cursor"].supports_readonly()
    assert BUILTIN_PROFILES["opencode"].supports_readonly()
    assert BUILTIN_PROFILES["aider"].supports_readonly()
    assert BUILTIN_PROFILES["pi"].supports_readonly()
    assert BUILTIN_PROFILES["pi"].readonly_args == ("--tools", "read,grep,find,ls")
    assert not BUILTIN_PROFILES["gemini"].supports_readonly()
    assert not BUILTIN_PROFILES["copilot"].supports_readonly()
    assert profile_allows_readonly_kind("codex", "explore")
    assert profile_allows_readonly_kind("claude", "explore")
    assert not profile_allows_readonly_kind("gemini", "explore")
    assert profile_allows_readonly_kind("gemini", "execute")
    assert BUILTIN_PROFILES["cursor"].command_fallbacks == ("cursor-agent",)
    assert BUILTIN_PROFILES["antigravity"].command_fallbacks == ()


def test_generic_worker_runs_fake_cli(tmp_path):
    script = tmp_path / "fake-agent.py"
    script.write_text(
        "import json,sys\n"
        "print(json.dumps({'status':'completed','summary':'ok','evidence':[],"
        "'changed_files':[],'tests':[],'risks':[],'followups':[]}))\n",
        encoding="utf-8",
    )
    cfg = make_config(
        tmp_path,
        f"""
[agents.fake]
command = "python3"
prompt_mode = "positional"
common_args = ["{script.as_posix()}"]
readonly_args = ["--dry-run"]
output_format = "text"
""",
    )
    worker = GenericCliWorker(cfg, cfg.agent_profiles["fake"])
    result = worker.run(
        "task-fake",
        make_spec(kind="explore", harness="fake"),
        tmp_path,
        on_event=lambda *args: None,
        on_pid=lambda pid: None,
        is_cancelled=lambda: False,
    )
    assert result.status == "completed"
    assert result.result["summary"] == "ok"
    assert result.result["harness"] == "fake"


def test_delegate_task_accepts_claude_without_gateway(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    # Mark claude available indirectly by not requiring binary for queueing.
    queued = service.delegate_task(
        {
            "objective": "review README",
            "workspace": str(tmp_path),
            "kind": "explore",
            "harness": "claude",
        }
    )
    assert queued["status"] == "queued"
    import json

    row = store.get_task(queued["task_id"])
    spec = json.loads(row["spec_json"])
    assert spec["harness"] == "claude"
    assert spec["gateway"] is None
    assert row["model"] == "claude-managed"


def test_delegate_task_rejects_gateway_for_claude(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    with pytest.raises(PolicyError, match="gateway"):
        service.delegate_task(
            {
                "objective": "review",
                "workspace": str(tmp_path),
                "harness": "claude",
                "gateway": "opencodex",
            }
        )


def test_merge_rejects_specialized_override():
    with pytest.raises(ValueError, match="specialized"):
        merge_agent_profiles({"codex": {"command": "nope"}})


def test_merge_rejects_gateway_backed_generic_profile():
    with pytest.raises(ValueError, match="gatewayless=false"):
        merge_agent_profiles({"mybot": {"command": "mybot", "gatewayless": False}})


def test_copilot_profile_does_not_fall_back_to_gh():
    assert BUILTIN_PROFILES["copilot"].command_fallbacks == ()


def test_generic_worker_forwards_requested_model(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    worker = GenericCliWorker(cfg, cfg.agent_profiles["claude"])
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["claude"])
    args, _stdin = worker._build_args(
        make_spec(
            harness="claude",
            model="claude-managed",
            requested_model="claude-sonnet-4-5",
        ),
        str(tmp_path),
        "hello",
    )
    assert "--model" in args
    assert args[args.index("--model") + 1] == "claude-sonnet-4-5"


def test_generic_worker_marks_text_fallback_schema_invalid(tmp_path):
    script = tmp_path / "plain-agent.py"
    script.write_text("print('not json')\n", encoding="utf-8")
    cfg = make_config(
        tmp_path,
        f"""
[agents.plain]
command = "python3"
prompt_mode = "positional"
common_args = ["{script.as_posix()}"]
readonly_args = ["--readonly"]
output_format = "text"
""",
    )
    events: list[tuple[str, dict]] = []
    worker = GenericCliWorker(cfg, cfg.agent_profiles["plain"])
    result = worker.run(
        "task-plain",
        make_spec(kind="explore", harness="plain"),
        tmp_path,
        on_event=lambda event_type, payload: events.append((event_type, payload)),
        on_pid=lambda pid: None,
        is_cancelled=lambda: False,
    )
    assert result.status == "completed"
    assert result.result["schema_valid"] is False
    assert result.result["schema_status"] == "invalid"
    assert any(event == "worker.schema_invalid" for event, _ in events)


def test_delegate_task_rejects_unverified_readonly_harness(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    with pytest.raises(PolicyError, match="verified read-only"):
        service.delegate_task(
            {
                "objective": "review README",
                "workspace": str(tmp_path),
                "kind": "explore",
                "harness": "gemini",
            }
        )


def test_delegate_task_allows_execute_without_readonly_args(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    queued = service.delegate_task(
        {
            "objective": "apply a fix",
            "workspace": str(tmp_path),
            "kind": "execute",
            "harness": "gemini",
        }
    )
    # Write tasks wait for approval under the default auto_readonly mode.
    assert queued["status"] == "awaiting_approval"


def test_readonly_verified_opt_in_allows_explore(tmp_path):
    cfg = make_config(
        tmp_path,
        """
[agents.gemini]
readonly_verified = true
""",
    )
    assert cfg.agent_profiles["gemini"].supports_readonly()
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    queued = service.delegate_task(
        {
            "objective": "review README",
            "workspace": str(tmp_path),
            "kind": "explore",
            "harness": "gemini",
        }
    )
    assert queued["status"] == "queued"


def test_worker_refuses_unverified_readonly_mode(tmp_path):
    cfg = make_config(tmp_path)
    worker = GenericCliWorker(cfg, cfg.agent_profiles["gemini"])
    with pytest.raises(RuntimeError, match="verified read-only"):
        worker._mode_args(make_spec(sandbox="read-only", kind="explore", harness="gemini"))


def test_doctor_lists_harnesses(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    doctor = service.doctor()
    names = {row["name"] for row in doctor["harnesses"]}
    assert {"codex", "zcode", "claude", "cursor", "gemini"}.issubset(names)
    by_name = {row["name"]: row for row in doctor["harnesses"]}
    assert by_name["claude"]["supports_readonly"] is True
    assert by_name["gemini"]["supports_readonly"] is False
