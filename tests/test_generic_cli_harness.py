from pathlib import Path

import pytest

from lightworker.agent_profiles import BUILTIN_PROFILES, known_harnesses, merge_agent_profiles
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
output_format = "text"
allow_unenforced_readonly = true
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
output_format = "text"
allow_unenforced_readonly = true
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


def test_doctor_lists_harnesses(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    doctor = service.doctor()
    names = {row["name"] for row in doctor["harnesses"]}
    assert {"codex", "zcode", "claude", "cursor", "gemini"}.issubset(names)


READONLY_ENFORCED = {"claude", "cursor", "opencode", "aider", "pi", "codex-cli"}


def test_builtin_readonly_support_requires_cli_flags():
    for name, profile in BUILTIN_PROFILES.items():
        assert profile.supports_readonly() == (name in READONLY_ENFORCED), name
        assert profile.supports_readonly() == bool(profile.readonly_args), name


def test_pi_profile_uses_print_mode_and_readonly_tools(tmp_path, monkeypatch):
    profile = BUILTIN_PROFILES["pi"]
    assert profile.common_args == ("-p",)
    assert profile.readonly_args == ("--tools", "read,grep,find,ls", "--no-mcp")
    cfg = make_config(tmp_path)
    worker = GenericCliWorker(cfg, cfg.agent_profiles["pi"])
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["pi"])
    args, stdin_text = worker._build_args(
        make_spec(sandbox="read-only", kind="review", harness="pi"), str(tmp_path), "PROMPT"
    )
    assert args == ["pi", "-p", "--tools", "read,grep,find,ls", "--no-mcp", "PROMPT"]
    assert stdin_text is None
    write_args, _ = worker._build_args(
        make_spec(sandbox="workspace-write", kind="execute", harness="pi"), str(tmp_path), "PROMPT"
    )
    assert "--tools" not in write_args


def test_cursor_profile_does_not_fall_back_to_editor_launcher():
    assert "cursor" not in BUILTIN_PROFILES["cursor"].command_fallbacks


@pytest.mark.parametrize("kind", ["explore", "review"])
def test_delegate_task_rejects_readonly_kind_without_readonly_flags(tmp_path, kind):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    with pytest.raises(PolicyError, match="allow_unenforced_readonly"):
        service.delegate_task(
            {"objective": "inspect", "workspace": str(tmp_path), "kind": kind, "harness": "gemini"}
        )


def test_delegate_task_allows_execute_without_readonly_flags(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    queued = service.delegate_task(
        {"objective": "change", "workspace": str(tmp_path), "kind": "execute", "harness": "gemini"}
    )
    assert queued["task_id"]


def test_delegate_task_readonly_opt_in(tmp_path):
    cfg = make_config(
        tmp_path,
        """
[agents.gemini]
allow_unenforced_readonly = true
""",
    )
    assert cfg.agent_profiles["gemini"].supports_readonly()
    assert not cfg.agent_profiles["gemini"].readonly_enforced()
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    queued = service.delegate_task(
        {"objective": "inspect", "workspace": str(tmp_path), "kind": "explore", "harness": "gemini"}
    )
    assert queued["status"] == "queued"


def test_batch_rejects_readonly_task_without_readonly_flags(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    with pytest.raises(PolicyError, match="read-only flags"):
        service.delegate_batch(
            [{"id": "a", "objective": "inspect", "workspace": str(tmp_path), "kind": "explore", "harness": "goose"}]
        )


def test_merge_rejects_string_boolean_for_unenforced_readonly():
    with pytest.raises(ValueError, match="TOML boolean"):
        merge_agent_profiles({"gemini": {"allow_unenforced_readonly": "true"}})


def test_generic_worker_refuses_readonly_task_without_flags(tmp_path):
    marker = tmp_path / "launched"
    script = tmp_path / "fake-agent.py"
    script.write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
    cfg = make_config(
        tmp_path,
        f"""
[agents.unsafe]
command = "python3"
prompt_mode = "positional"
common_args = ["{script.as_posix()}"]
output_format = "text"
""",
    )
    worker = GenericCliWorker(cfg, cfg.agent_profiles["unsafe"])
    result = worker.run(
        "task-unsafe",
        make_spec(kind="explore", harness="unsafe"),
        tmp_path,
        on_event=lambda *args: None,
        on_pid=lambda pid: None,
        is_cancelled=lambda: False,
    )
    assert result.status == "failed"
    assert "allow_unenforced_readonly" in (result.error or "")
    assert not marker.exists()


def test_doctor_reports_readonly_support(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    rows = {row["name"]: row for row in service._harness_doctor()}
    assert rows["claude"]["readonly_supported"] is True
    assert rows["gemini"]["readonly_supported"] is False
