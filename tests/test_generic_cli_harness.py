import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from lightworker.agent_profiles import BUILTIN_PROFILES, known_harnesses, merge_agent_profiles
from lightworker.config import load_config
from lightworker.models import TaskSpec
from lightworker.policy import PolicyError
from lightworker.service import LightWorkerService
from lightworker.scheduler import Scheduler
from lightworker.store import TaskStore
from lightworker.worker import GenericCliWorker, _extract_generic_result_text, build_worker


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
        "dsh",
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


@pytest.mark.parametrize("name", ["grok", "cursor"])
def test_grok_plan_mode_is_advisory_even_with_auto_permissions(tmp_path, monkeypatch, name):
    cfg = make_config(tmp_path, f"[agents.{name}]\nallow_auto_permissions = true")
    profile = cfg.agent_profiles[name]
    assert profile.command == "grok"
    assert "cursor" not in profile.command_fallbacks
    assert not profile.supports_readonly()
    opted = replace(profile, allow_unenforced_readonly=True)
    assert opted.supports_readonly()
    assert not opted.readonly_enforced()
    worker = GenericCliWorker(cfg, opted)
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["grok"])
    args, _ = worker._build_args(
        make_spec(sandbox="read-only", kind="explore", harness=name),
        str(tmp_path),
        "inspect",
    )
    assert args[args.index("--permission-mode") + 1] == "plan"
    assert args[args.index("-p") + 1] == "inspect"
    assert "--always-approve" not in args


def test_gemini_v09_config_and_cli_contract(tmp_path, monkeypatch):
    cfg = make_config(tmp_path, '[runner]\nworker_harness = "gemini"')
    profile = cfg.agent_profiles[cfg.worker_harness]
    worker = GenericCliWorker(cfg, profile)
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["gemini"])
    spec = make_spec(harness="gemini", kind="execute", sandbox="workspace-write", requested_model="fixture-model")
    argv, stdin = worker._build_args(spec, str(tmp_path), "inspect")
    assert argv == ["gemini", "--model", "fixture-model", "-p", "inspect"]
    assert stdin is None
    assert profile.env_prefixes == ("GEMINI_", "GOOGLE_")
    assert not profile.supports_readonly()
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    task = service.delegate_task({"objective": "Update fixture", "kind": "execute", "workspace": str(tmp_path)})
    saved = store.get_spec(task["task_id"])
    assert task["status"] == "awaiting_approval"
    assert (saved.harness, saved.model, saved.gateway) == ("gemini", "gemini-managed", None)
    opted = GenericCliWorker(cfg, replace(profile, allow_auto_permissions=True))
    assert opted._mode_args(spec) == ("--yolo",)
    assert opted._mode_args(make_spec(kind="review", sandbox="read-only")) == ()


@pytest.mark.parametrize("prefix", [["agentapi.exe"], ["language_server", "agentapi"]])
def test_native_antigravity_requires_explicit_readonly_opt_in(tmp_path, monkeypatch, prefix):
    cfg = make_config(tmp_path, '[agents.antigravity]\nreadonly_args = ["--read-only"]')
    profile = cfg.agent_profiles["antigravity"]
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    monkeypatch.setattr("lightworker.config.resolve_executable", lambda _: None)
    assert not profile.to_public_dict()["readonly_enforced"]
    with pytest.raises(PolicyError, match="allow_unenforced_readonly"):
        service.delegate_task({"objective": "inspect", "workspace": str(tmp_path), "harness": "antigravity"})

    # A standalone CLI can be visible at admission, then absent when the worker starts.
    monkeypatch.setattr("lightworker.config.resolve_executable", lambda _: str(tmp_path / "agy"))
    assert profile.readonly_enforced()
    worker = GenericCliWorker(cfg, profile)
    monkeypatch.setattr(worker, "_command_prefix", lambda: prefix)
    launched = []
    popen = subprocess.Popen

    def run_fixture(argv, **kwargs):
        launched.append(argv)
        return popen([sys.executable, "-c", "print('fixture result')"], **kwargs)

    monkeypatch.setattr(subprocess, "Popen", run_fixture)
    spec = make_spec(kind="review", harness="antigravity", workspace=str(tmp_path))
    args = ("task-fixture", spec, tmp_path, lambda *args: None, lambda pid: None, lambda: False)
    result = worker.run(*args)
    assert result.status == "failed"
    assert "allow_unenforced_readonly" in result.error
    assert not launched

    monkeypatch.setattr("lightworker.config.resolve_executable", lambda _: None)
    profile.allow_unenforced_readonly = True
    assert profile.supports_readonly() and not profile.readonly_enforced()
    service._validate_readonly_support("antigravity", "review")
    assert worker.run(*args).status == "completed"
    assert len(launched) == 1
    assert launched[0][:len(prefix) + 1] == [*prefix, "new-conversation"]
    assert "--read-only" not in launched[0]


@pytest.mark.parametrize(("model", "model_args"), [
    ("antigravity-managed", []),
    ("fixture-model", ["--model", "fixture-model"]),
])
def test_antigravity_standalone_keeps_configured_readonly_flags(tmp_path, model, model_args):
    cfg = make_config(
        tmp_path,
        f'[agents.antigravity]\ncommand = "{Path(sys.executable).as_posix()}"\nreadonly_args = ["--read-only"]',
    )
    profile = cfg.agent_profiles["antigravity"]
    worker = GenericCliWorker(cfg, profile)
    assert profile.readonly_enforced()
    spec = make_spec(kind="review", harness="antigravity", model=model)
    argv, _ = worker._build_args(spec, str(tmp_path), "inspect")
    assert argv[1:] == ["--read-only", *model_args, "-p", "inspect"]


@pytest.mark.parametrize("name", ["opencode", "aider"])
def test_opencode_worker_inherits_only_its_xdg_paths(tmp_path, monkeypatch, name):
    cfg = make_config(tmp_path)
    worker = GenericCliWorker(cfg, cfg.agent_profiles[name])
    paths = {
        key: str(tmp_path / key)
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "OPENCODE_CONFIG_DIR", "OPENCODE_DATA_DIR")
    }
    extra = "XDG_CONFIG_HOME_OTHER"
    for key, value in {**paths, extra: "unrelated-fixture"}.items():
        monkeypatch.setenv(key, value)
    script = (
        "import json, os\n"
        f"paths = {{k: os.environ[k] for k in {[*paths, extra]!r} if k in os.environ}}\n"
        "print(json.dumps({'status': 'completed', 'summary': json.dumps(paths)}))"
    )
    monkeypatch.setattr(worker, "_command_prefix", lambda: [sys.executable, "-c", script])
    result = worker.run(
        "xdg-fixture", make_spec(kind="review", harness=name), tmp_path,
        lambda *args: None, lambda pid: None, lambda: False,
    )
    assert result.status == "completed", result.error
    assert json.loads(result.result["summary"]) == (paths if name == "opencode" else {})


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
command = "{Path(sys.executable).as_posix()}"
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
command = "{Path(sys.executable).as_posix()}"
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
    assert {"codex", "zcode", "claude", "cursor", "gemini", "antigravity"}.issubset(names)


READONLY_ENFORCED = {"claude", "opencode", "aider", "pi", "codex-cli", "dsh", "workbuddy"}


def test_builtin_readonly_support_requires_cli_flags():
    for name, profile in BUILTIN_PROFILES.items():
        assert profile.supports_readonly() == (name in READONLY_ENFORCED), name
        assert profile.readonly_enforced() == (name in READONLY_ENFORCED), name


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
@pytest.mark.parametrize("name", ["goose", "grok", "cursor", "antigravity", "gemini"])
def test_delegate_task_rejects_readonly_kind_without_readonly_flags(tmp_path, kind, name):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    with pytest.raises(PolicyError, match="allow_unenforced_readonly"):
        service.delegate_task(
            {"objective": "inspect", "workspace": str(tmp_path), "kind": kind, "harness": name}
        )


@pytest.mark.parametrize("name", ["goose", "grok", "cursor", "antigravity", "gemini"])
def test_delegate_task_allows_execute_without_readonly_flags(tmp_path, name):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    queued = service.delegate_task(
        {"objective": "change", "workspace": str(tmp_path), "kind": "execute", "harness": name}
    )
    assert queued["status"] == "awaiting_approval"
    assert store.get_spec(queued["task_id"]).sandbox == "workspace-write"


def test_delegate_task_readonly_opt_in(tmp_path):
    cfg = make_config(
        tmp_path,
        """
[agents.goose]
allow_unenforced_readonly = true
""",
    )
    assert cfg.agent_profiles["goose"].supports_readonly()
    assert not cfg.agent_profiles["goose"].readonly_enforced()
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    queued = service.delegate_task(
        {"objective": "inspect", "workspace": str(tmp_path), "kind": "explore", "harness": "goose"}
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
        merge_agent_profiles({"goose": {"allow_unenforced_readonly": "true"}})


@pytest.mark.parametrize("name", ["fixture", "grok", "cursor", "gemini"])
def test_generic_worker_refuses_unenforced_readonly_before_launch(tmp_path, monkeypatch, name):
    cfg = make_config(tmp_path, '[agents.fixture]\ncommand = "fixture"')
    worker = GenericCliWorker(cfg, cfg.agent_profiles[name])
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["fixture"])
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("Unexpected worker launch"))
    result = worker.run(
        "task-fixture",
        make_spec(kind="explore", harness=name),
        tmp_path,
        on_event=lambda *args: None,
        on_pid=lambda pid: None,
        is_cancelled=lambda: False,
    )
    assert result.status == "failed"
    assert "allow_unenforced_readonly" in (result.error or "")


def test_doctor_reports_readonly_support(tmp_path):
    cfg = make_config(tmp_path)
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, Scheduler(cfg, store))
    rows = {row["name"]: row for row in service._harness_doctor()}
    assert rows["claude"]["readonly_supported"] is True
    assert rows["goose"]["readonly_supported"] is False
    for name in ("gemini", "grok", "cursor", "antigravity"):
        assert rows[name]["readonly_supported"] is False
        assert rows[name]["readonly_enforced"] is False


def test_dsh_builtin_profile_contract():
    assert "dsh" in BUILTIN_PROFILES
    assert "dsh" in known_harnesses()
    profile = BUILTIN_PROFILES["dsh"]
    assert profile.name == "dsh"
    assert profile.command == "dsh"
    assert profile.prompt_mode == "stdin"
    assert profile.common_args == ("headless", "--json")
    assert profile.readonly_args == ("--permission-mode", "read-only", "--approval-policy", "never")
    assert profile.write_args == ("--permission-mode", "workspace-write", "--approval-policy", "never")
    assert profile.output_format == "json_ndjson"
    # DSH headless exposes neither --model nor --cwd: the process cwd is the workspace.
    assert profile.model_flag is None
    assert profile.cwd_flag is None
    assert profile.gatewayless is True
    assert profile.env_prefixes == ("DEEPSEEK_", "DSH_")
    assert profile.readonly_enforced()


def test_dsh_worker_argv_matches_headless_contract(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    worker = GenericCliWorker(cfg, cfg.agent_profiles["dsh"])
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["dsh"])
    readonly, readonly_stdin = worker._build_args(
        make_spec(sandbox="read-only", kind="execute", harness="dsh"), str(tmp_path), "PROMPT"
    )
    assert readonly == [
        "dsh", "headless", "--json",
        "--permission-mode", "read-only", "--approval-policy", "never", "-",
    ]
    assert readonly_stdin == "PROMPT"
    write, write_stdin = worker._build_args(
        make_spec(sandbox="workspace-write", kind="execute", harness="dsh"), str(tmp_path), "PROMPT"
    )
    assert write == [
        "dsh", "headless", "--json",
        "--permission-mode", "workspace-write", "--approval-policy", "never", "-",
    ]
    assert write_stdin == "PROMPT"


def _ndjson(*events: dict) -> str:
    return "\n".join(json.dumps(event) for event in events)


def test_dsh_ndjson_extraction_prefers_final_event():
    final_result = {
        "status": "completed",
        "summary": "done",
        "evidence": [],
        "changed_files": [],
        "tests": [],
        "risks": [],
        "followups": [],
    }
    stdout = _ndjson(
        {"type": "session", "sessionId": "dsh-session-1", "cwd": "C:/work"},
        {"type": "status", "phase": "turn_start"},
        {"type": "thinking", "text": "considering"},
        {"type": "text", "text": "partial answer chunk"},
        {"type": "tool_call", "callId": "call-1", "tool": "read_file", "input": {"path": "README.md"}},
        {"type": "tool_result", "callId": "call-1", "ok": True},
        {"type": "status", "phase": "turn_end"},
        {"type": "final", "sessionId": "dsh-session-1", "reason": "completed", "text": json.dumps(final_result)},
    )
    raw, session_id = _extract_generic_result_text(stdout, "json_ndjson")
    assert json.loads(raw) == final_result
    assert session_id == "dsh-session-1"


def test_dsh_ndjson_extraction_falls_back_to_last_text_chunk():
    stdout = _ndjson(
        {"type": "session", "sessionId": "dsh-session-2"},
        {"type": "text", "text": "first chunk"},
        {"type": "status", "phase": "step_end"},
        {"type": "text", "text": "second chunk"},
    )
    raw, session_id = _extract_generic_result_text(stdout, "json_ndjson")
    assert raw == "second chunk"
    assert session_id == "dsh-session-2"


def test_codex_ndjson_extraction_still_prefers_agent_message():
    stdout = _ndjson(
        {"type": "thread.started", "thread_id": "thread-1"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "progress"}},
        {"type": "item.completed", "item": {"type": "agent_message", "text": '{"status":"completed"}'}},
        {"type": "turn.completed"},
    )
    raw, session_id = _extract_generic_result_text(stdout, "json_ndjson")
    assert raw == '{"status":"completed"}'
    assert session_id == "thread-1"


def test_dsh_worker_sends_prompt_on_stdin_and_parses_final_ndjson(tmp_path, monkeypatch):
    script = tmp_path / "fake-dsh.py"
    script.write_text(
        "import json, sys\n"
        "prompt = sys.stdin.read()\n"
        "result = {'status': 'completed', 'summary': 'stdin-ok' if prompt.strip() else 'empty',"
        " 'evidence': [], 'changed_files': [], 'tests': [], 'risks': [], 'followups': []}\n"
        "print(json.dumps({'type': 'session', 'sessionId': 'dsh-run-1', 'cwd': '.'}))\n"
        "print(json.dumps({'type': 'text', 'text': 'working'}))\n"
        "print(json.dumps({'type': 'final', 'sessionId': 'dsh-run-1', 'reason': 'completed',"
        " 'text': json.dumps(result)}))\n",
        encoding="utf-8",
    )
    cfg = make_config(tmp_path)
    profile = replace(
        cfg.agent_profiles["dsh"],
        command=Path(sys.executable).as_posix(),
        common_args=(script.as_posix(),),
    )
    worker = GenericCliWorker(cfg, profile)
    monkeypatch.setattr(worker, "_command_prefix", lambda: [sys.executable])
    events: list[str] = []
    result = worker.run(
        "task-dsh",
        make_spec(harness="dsh", kind="explore"),
        tmp_path,
        on_event=lambda event_type, payload: events.append(event_type),
        on_pid=lambda pid: None,
        is_cancelled=lambda: False,
    )
    assert result.status == "completed", result.error
    assert result.result is not None
    assert result.result["summary"] == "stdin-ok"
    assert result.session_id == "dsh-run-1"
    assert "final" in events
