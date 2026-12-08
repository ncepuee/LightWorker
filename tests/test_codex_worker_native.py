import json
import sys
from dataclasses import replace
from pathlib import Path
from textwrap import dedent
from unittest.mock import Mock

import pytest

from lightworker import worker
from lightworker.agent_profiles import merge_agent_profiles
from lightworker.config import Config, GatewayConfig
from lightworker.models import TaskSpec


@pytest.fixture
def user_home(tmp_path, monkeypatch):
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    home = tmp_path / "user" / ".codex"
    home.mkdir(parents=True)
    monkeypatch.setenv("CODEX_HOME", str(home))
    return home


@pytest.fixture
def fake_codex(tmp_path, monkeypatch):
    script = tmp_path / "codex stub.py"
    script.write_text(dedent("""\
        import json
        import os
        import sys
        from pathlib import Path

        args = sys.argv[1:]
        prompt = sys.stdin.read()
        Path("invocation.json").write_text(json.dumps({
            "args": args, "prompt": prompt, "home": os.getenv("CODEX_HOME"),
            "has_api_key": "OPENAI_API_KEY" in os.environ,
        }), encoding="utf-8")
        if "--output-schema" in args:
            schema = Path(args[args.index("--output-schema") + 1])
            required = json.loads(schema.read_text(encoding="utf-8"))["required"]
            assert "summary" in required
        if "Lead Planner" in prompt:
            result = {"summary": "plan", "tasks": [{
                "id": "check", "kind": "explore", "objective": "check",
                "dependencies": [], "timeout_seconds": 10, "allowed_paths": [],
                "prohibited_actions": [], "success_criteria": ["inspected"],
            }]}
        else:
            result = {
                "status": "completed", "summary": "final", "evidence": [],
                "tests": [], "changed_files": [], "risks": [], "followups": [],
            }
        print(json.dumps({"type": "thread.started", "thread_id": "synthetic-thread"}))
        for text in ("progress", json.dumps(result)):
            print(json.dumps({
                "type": "item.completed", "item": {"type": "agent_message", "text": text},
            }))
        print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 9}}))
    """), encoding="utf-8")
    prefix = Mock(return_value=[sys.executable, "-I", str(script)])
    monkeypatch.setattr(worker, "codex_command_prefix", prefix)
    return prefix


def run_task(cfg, cwd, harness, kind="explore"):
    spec = TaskSpec(
        objective="synthetic task", workspace=str(cwd), kind=kind, harness=harness,
        model="codex-cli-managed" if harness == "codex-cli" else "native-model",
        gateway=cfg.default_gateway if harness == "codex" else None,
    )
    runner = worker.build_worker(cfg, spec)
    assert runner.available()
    events = []
    result = runner.run(
        "synthetic", spec, cwd, on_event=lambda event, data: events.append(event),
        on_pid=lambda pid: None, is_cancelled=lambda: False,
    )
    assert result.status == "completed", result.error
    assert result.session_id == "synthetic-thread"
    assert "turn.completed" in events and "worker.schema_validated" in events
    assert json.loads(Path(result.result_path).read_text(encoding="utf-8")) == result.result
    return result.result, json.loads((cwd / "invocation.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("harness", ["codex", "codex-cli"])
@pytest.mark.parametrize("server_name", [None, "other", "lightworker_lite"])
def test_native_exec_in_non_git_directory(tmp_path, user_home, fake_codex, harness, server_name):
    if server_name is not None:
        entry = 'command = "unrelated"\n'
        if server_name == "lightworker_lite":
            entry = 'command = "python"\nargs = ["-m", "lightworker", "mcp", "--lite"]\n'
        (user_home / "config.toml").write_text(f"[mcp_servers.{server_name}]\n{entry}", encoding="utf-8")
    cfg = Config(home=tmp_path / "state", codex_command="specialized-codex")
    if harness == "codex":
        cfg.default_gateway = "native"
        cfg.gateways["native"] = GatewayConfig("native", None)
    result, child = run_task(cfg, tmp_path, harness)
    args = child["args"]
    assert args[0] == "exec" and args[-1] == "-"
    assert {"--json", "--skip-git-repo-check"} <= set(args)
    assert args[args.index("--sandbox") + 1] == "read-only"
    assert Path(args[args.index("--cd") + 1]) == tmp_path
    assert Path(args[args.index("--output-schema") + 1]) == cfg.schemas_dir / "result.schema.json"
    overrides = [value for flag, value in zip(args, args[1:]) if flag == "--config" and value.startswith("mcp_servers.")]
    assert overrides == (["mcp_servers.lightworker_lite.enabled=false"] if server_name == "lightworker_lite" else [])
    assert child["home"] == str(user_home)
    assert child["has_api_key"] is False
    assert "synthetic task" in child["prompt"]
    assert result["schema_status"] == "valid" and result["summary"] == "final"
    if harness == "codex-cli":
        assert "--model" not in args
    fake_codex.assert_called_with("codex" if harness == "codex-cli" else cfg.codex_command)


@pytest.mark.parametrize("harness", ["codex", "codex-cli"])
def test_native_plan_keeps_optional_fields_in_prompt(tmp_path, user_home, fake_codex, harness):
    cfg = Config(home=tmp_path / "state")
    result, child = run_task(cfg, tmp_path, harness, kind="plan")
    assert "--output-schema" not in child["args"]
    assert '"execution_channel"' in child["prompt"]
    assert result["tasks"][0]["id"] == "check"


@pytest.mark.parametrize("supports_schema", [True, False])
def test_gateway_plan_respects_schema_capability(tmp_path, user_home, fake_codex, supports_schema):
    cfg = Config(home=tmp_path / "state", default_gateway="proxy")
    cfg.gateways["proxy"] = GatewayConfig("proxy", "http://127.0.0.1:9/v1", supports_output_schema=supports_schema)
    _, child = run_task(cfg, tmp_path, "codex", kind="plan")
    args = child["args"]
    assert 'model_provider="proxy"' in args
    if supports_schema:
        assert Path(args[args.index("--output-schema") + 1]) == cfg.schemas_dir / "plan.schema.json"
    else:
        assert "--output-schema" not in args
        assert '"execution_channel"' in child["prompt"]


@pytest.mark.parametrize("harness", ["codex", "codex-cli"])
def test_ignored_user_config_adds_no_mcp_overrides(tmp_path, user_home, fake_codex, monkeypatch, harness):
    overrides = Mock(side_effect=AssertionError("ignored config must not be consulted"))
    monkeypatch.setattr(worker, "codex_worker_overrides", overrides)
    cfg = Config(home=tmp_path / "state", codex_ignore_user_config=(harness == "codex"))
    if harness == "codex-cli":
        profile = cfg.agent_profiles[harness]
        profile.common_args = (*profile.common_args, "--ignore-user-config")
    _, child = run_task(cfg, tmp_path, harness)
    assert child["args"].count("--ignore-user-config") == 1
    assert not any(arg.startswith("mcp_servers.") for arg in child["args"])
    expected_home = cfg.home / "codex-home" if harness == "codex" else user_home
    assert child["home"] == str(expected_home)
    overrides.assert_not_called()


@pytest.mark.parametrize("registered", [False, True])
@pytest.mark.parametrize("has_key", [False, True])
def test_direct_auth_uses_actual_environment(tmp_path, user_home, monkeypatch, registered, has_key):
    cfg = Config(home=tmp_path / "state")
    gateway = cfg.gateway_config("legacy")
    if registered:
        gateway = GatewayConfig("native", None)
        cfg.gateways[gateway.name] = gateway
    if has_key:
        monkeypatch.setenv("OPENAI_API_KEY", "synthetic-openai")
        monkeypatch.setenv("CODEX_API_KEY", "synthetic-codex")
    env = worker.build_worker_environment(cfg, gateway)
    for key, value in (("OPENAI_API_KEY", "synthetic-openai"), ("CODEX_API_KEY", "synthetic-codex")):
        if has_key:
            assert env[key] == value
        else:
            assert key not in env


def test_gateway_keeps_credential_filter_and_placeholder(tmp_path, user_home, monkeypatch):
    cfg = Config(home=tmp_path / "state")
    gateway = GatewayConfig("proxy", "http://127.0.0.1:9/v1")
    cfg.gateways[gateway.name] = gateway
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-account")
    monkeypatch.setenv("CODEX_API_KEY", "synthetic-codex")
    monkeypatch.setenv("PROXY_KEY", "synthetic-proxy")
    env = worker.build_worker_environment(cfg, gateway)
    assert env["OPENAI_API_KEY"] == "sk-local-placeholder"
    assert "PROXY_KEY" not in env
    env = worker.build_worker_environment(cfg, replace(gateway, api_key_env="PROXY_KEY"))
    assert env["OPENAI_API_KEY"] == env["PROXY_KEY"] == "synthetic-proxy"
    env = worker.build_worker_environment(cfg, replace(gateway, base_url=None, api_key_env="PROXY_KEY"))
    assert env["OPENAI_API_KEY"] == env["PROXY_KEY"] == "synthetic-proxy"
    assert "CODEX_API_KEY" not in env


@pytest.mark.parametrize("schema_args", [
    ["--output-schema=custom.json"], ["--output-schema", "custom.json"],
])
def test_custom_codex_profile_flags_are_preserved(tmp_path, user_home, fake_codex, monkeypatch, schema_args):
    cfg = Config(home=tmp_path / "state", codex_ignore_user_config=True)
    cfg.agent_profiles = merge_agent_profiles({"codex-cli": {
        "command": "custom-codex",
        "common_args": ["exec", "--profile", "work", "--json", "--skip-git-repo-check", *schema_args],
    }})
    # This generic profile still loads its own user config, independently of the gateway runner.
    monkeypatch.setattr(worker, "codex_worker_overrides", lambda: ["--config", "mcp_servers.alias.enabled=false"])
    runner = worker.GenericCliWorker(cfg, cfg.agent_profiles["codex-cli"])
    spec = TaskSpec(objective="x", workspace=str(tmp_path), requested_model="explicit")
    args, stdin = runner._build_args(spec, str(tmp_path), "hello")
    assert args[len(fake_codex.return_value):] == [
        "exec", "--profile", "work", "--json", "--skip-git-repo-check", *schema_args,
        "--sandbox", "read-only", "--cd", str(tmp_path), "--model", "explicit",
        "--config", "mcp_servers.alias.enabled=false", "-",
    ]
    assert stdin == "hello"
    fake_codex.assert_called_once_with("custom-codex")


def test_git_worktree_and_profile_command_fallback(tmp_path, user_home, monkeypatch):
    (tmp_path / ".git").write_text("gitdir: ../repo/.git/worktrees/task\n", encoding="utf-8")
    cfg = Config(home=tmp_path / "state")
    profile = replace(cfg.agent_profiles["codex-cli"], command="missing", command_fallbacks=("shim",))
    prefix = Mock(side_effect={"missing": None, "shim": ["node", "codex.js"]}.get)
    monkeypatch.setattr(worker, "codex_command_prefix", prefix)
    runner = worker.GenericCliWorker(cfg, profile)
    spec = TaskSpec(objective="edit", workspace=str(tmp_path), kind="execute", sandbox="workspace-write")
    assert runner.available()
    args, _ = runner._build_args(spec, str(tmp_path), "test")
    assert args[:3] == ["node", "codex.js", "exec"]
    assert "--skip-git-repo-check" not in args
    assert args[args.index("--sandbox") + 1] == "workspace-write"
    assert not worker.CodexWorker(Config(home=cfg.home, codex_command="missing")).available()


@pytest.mark.parametrize("name", ["codex-cli", "my-cli"])
def test_other_profile_commands_receive_no_codex_options(tmp_path, monkeypatch, name):
    cfg = Config(home=tmp_path)
    cfg.agent_profiles = merge_agent_profiles({name: {
        "command": "wrapper", "common_args": ["run"], "prompt_mode": "positional",
        "readonly_args": ["--read"], "cwd_flag": "", "model_flag": "",
    }})
    monkeypatch.setattr(worker, "resolve_executable", lambda cmd: "wrapper-path")
    runner = worker.GenericCliWorker(cfg, cfg.agent_profiles[name])
    spec = TaskSpec(objective="x", workspace=str(tmp_path))
    assert runner._build_args(spec, str(tmp_path), "hello") == (["wrapper-path", "run", "--read", "hello"], None)
