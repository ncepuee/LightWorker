from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from lightworker import auth
from lightworker.agent_profiles import BUILTIN_PROFILES
from lightworker.auth import (
    _probe_dsh_auth,
    antigravity_mcp_snippet,
    antigravity_status,
    build_login_command,
    install_antigravity_mcp,
    parse_ocx_accounts_payload,
)
from lightworker.cli import main as cli_main
from lightworker.config import Config, load_config
from lightworker.instance_lock import InstanceLock
from lightworker.models import TaskSpec
from lightworker.policy import PolicyError, validate_task
from lightworker.service import LightWorkerService
from lightworker.store import TaskStore
from lightworker.web_server import create_http_server
from lightworker.worker import GenericCliWorker


def test_upgraded_models_preserve_legacy_and_support_synced_models(tmp_path: Path) -> None:
    cfg = Config(home=tmp_path / "state")
    cfg.ensure_dirs()
    assert "gpt-6.2-astra" in cfg.allowed_models
    assert "google-antigravity/gemini-4-hydrogen" in cfg.allowed_models
    assert "google-antigravity/claude-opus-5-5" in cfg.allowed_models
    # Legacy models remain allowlisted for backward compatibility.
    assert "gpt-5.6-sol" in cfg.allowed_models
    assert "gpt-5.6-luna" in cfg.allowed_models

    # Unlisted custom model is rejected until synced.
    bad_spec = TaskSpec(objective="test", workspace=str(tmp_path), model="custom/unlisted-model")
    with pytest.raises(PolicyError, match="not in the allowlist"):
        validate_task(bad_spec, cfg)

    # Persist synced models and confirm reload + validation accepts them.
    cfg.synced_models_path.write_text(
        json.dumps({"updated_at": "2026-12-06T00:00:00Z", "sources": ["opencodex"], "models": ["custom/unlisted-model"]}),
        encoding="utf-8",
    )
    reloaded = load_config(home=cfg.home)
    assert "custom/unlisted-model" in reloaded.synced_models
    assert "custom/unlisted-model" in reloaded.effective_allowed_models()
    validated = validate_task(TaskSpec(objective="test", workspace=str(tmp_path), model="custom/unlisted-model"), reloaded)
    assert validated.model == "custom/unlisted-model"

    cleared = reloaded.clear_synced_models()
    assert cleared["synced_count"] == 0
    assert "custom/unlisted-model" not in reloaded.effective_allowed_models()


@pytest.fixture
def antigravity_profile(tmp_path, monkeypatch):
    path = tmp_path / "mcp_config.json"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(auth, "antigravity_mcp_config_path", lambda: path)
    monkeypatch.setattr(auth, "find_default_antigravity_app_path", lambda: None)
    monkeypatch.setattr(auth, "find_default_antigravity_cli_path", lambda: (None, "none"))
    return Config(home=tmp_path / "state"), path


def test_antigravity_mcp_install_and_remove_preserves_other_servers(antigravity_profile) -> None:
    cfg, mcp_file = antigravity_profile
    initial = {"theme": "深色", "mcpServers": {"existing-tool": {"command": "echo", "env": {"EXAMPLE": "ok"}}}}
    original = (json.dumps(initial, ensure_ascii=False, indent=4) + "\n").replace("\n", "\r\n").encode("utf-8-sig")
    mcp_file.write_bytes(original)

    snippet = antigravity_mcp_snippet(cfg, lite=True)
    assert "lightworker" in snippet["mcpServers"]
    assert snippet["mcpServers"]["lightworker"]["args"] == ["-m", "lightworker", "mcp", "--lite"]

    installed = install_antigravity_mcp(cfg, lite=True, mcp_config_override=mcp_file)
    assert installed["action"] == "installed"
    assert installed["status"]["mcp_configured"] is True
    assert installed["status"]["mcp_mode"] == "lite"
    assert Path(installed["backup_path"]).read_bytes() == original

    installed_bytes = mcp_file.read_bytes()
    assert installed_bytes.startswith(b"\xef\xbb\xbf") and b"\r\n" in installed_bytes
    saved = json.loads(installed_bytes)
    entry = saved["mcpServers"]["lightworker"]
    entry["disabledTools"] = ["example"]
    entry["env"]["EXAMPLE_NOTE"] = "保留"
    customized = json.dumps(saved, ensure_ascii=False, separators=(",", ":")).encode("utf-8-sig")
    mcp_file.write_bytes(customized)
    stamp = mcp_file.stat().st_mtime_ns
    same = install_antigravity_mcp(cfg)
    assert same["action"] == "unchanged" and same["backup_path"] is None
    assert mcp_file.read_bytes() == customized and mcp_file.stat().st_mtime_ns == stamp

    updated = install_antigravity_mcp(cfg, lite=False)
    assert updated["status"]["mcp_mode"] == "full"
    full_bytes = mcp_file.read_bytes()
    full_entry = json.loads(full_bytes)["mcpServers"]["lightworker"]
    assert full_entry == {**entry, "args": entry["args"][:-1]}

    removed = install_antigravity_mcp(cfg, remove=True, mcp_config_override=mcp_file)
    assert removed["action"] == "removed"
    assert removed["status"]["mcp_configured"] is False
    saved_after = mcp_file.read_bytes()
    assert json.loads(saved_after) == initial
    backups = [Path(result["backup_path"]) for result in (installed, updated, removed)]
    assert len(set(backups)) == 3
    assert [path.read_bytes() for path in backups] == [original, customized, full_bytes]
    absent = install_antigravity_mcp(cfg, remove=True)
    assert absent["action"] == "not_present" and absent["backup_path"] is None
    assert mcp_file.read_bytes() == saved_after
    assert set(mcp_file.parent.glob("*.bak")) == set(backups)


@pytest.mark.parametrize("original", [
    b"", b"\xff", b"{", b"[]", b'{"mcpServers":null}', b'{"mcpServers":[]}',
    b'{"mcpServers":{"lightworker":null}}', b'{"mcpServers":{"other":{"args":"one"}}}',
    b'{"mcpServers":{"lightworker":{"command":"lightworker","args":["mcp"],"env":[]}}}',
    b'{"mcpServers":{"other":{},"other":{}}}', b'{"setting":NaN}',
])
def test_antigravity_rejects_malformed_config(antigravity_profile, original):
    cfg, path = antigravity_profile
    path.write_bytes(original)
    status = antigravity_status(cfg)
    assert status["config_error"] and not status["mcp_configured"]
    for remove in (False, True):
        with pytest.raises(ValueError):
            install_antigravity_mcp(cfg, remove=remove)
        assert path.read_bytes() == original
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("servers", [
    {"lightworker": {"command": "echo", "args": ["-m", "lightworker", "mcp"]}},
    {"lightworker": {"command": "python", "args": ["sample.py", "-m", "lightworker", "mcp"]}},
    {"lightworker": {"command": "lightworker", "args": ["--home", "mcp", "doctor"]}},
    {"lightworker": {"serverUrl": "https://example.invalid", "command": "lightworker", "args": ["mcp"]}},
    {"lightworker": {"command": "other"}, "alias": {"command": "lightworker", "args": ["mcp"]}},
    {"one": {"command": "lightworker", "args": ["mcp"]}, "two": {"command": "python", "args": ["-m", "lightworker", "mcp"]}},
])
def test_antigravity_rejects_foreign_or_ambiguous_registration(antigravity_profile, servers):
    cfg, path = antigravity_profile
    original = json.dumps({"mcpServers": servers}).encode()
    path.write_bytes(original)
    status = antigravity_status(cfg)
    assert not status["mcp_configured"] and status["config_error"]
    assert status["mcp_server_count"] == len(servers)
    for remove in (False, True):
        with pytest.raises(ValueError):
            install_antigravity_mcp(cfg, remove=remove)
        assert path.read_bytes() == original
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize(("command", "prefix"), [
    ("lightworker", ["--config=example.toml"]), ("python3.11", ["-X", "utf8", "-m", "lightworker", "--home", "sample"]),
])
def test_antigravity_updates_existing_alias_in_place(antigravity_profile, command, prefix):
    cfg, path = antigravity_profile
    alias = "lightworker-lite"
    path.write_text(json.dumps({"mcpServers": {alias: {"command": command, "args": [*prefix, "mcp", "--lite"]}}}))
    assert antigravity_status(cfg)["mcp_mode"] == "lite"
    assert install_antigravity_mcp(cfg, lite=False)["status"]["mcp_mode"] == "full"
    assert list(json.loads(path.read_bytes())["mcpServers"]) == [alias]
    assert install_antigravity_mcp(cfg, remove=True)["action"] == "removed"
    assert json.loads(path.read_bytes())["mcpServers"] == {}


def test_antigravity_preserves_unmanaged_json_text_and_env(antigravity_profile):
    cfg, path = antigravity_profile
    numeric_setting = b'"scale" : 0.123456789012345678901234500'
    escaped_env = br'"EXAMPLE_LABEL" : "\u0064emo"'
    path.write_bytes(
        b'{' + numeric_setting + b', "mcpServers": {"lightworker": {'
        b'"command":"lightworker", "args":["mcp"], "env":{'
        + escaped_env + b', "PYTHONUTF8":"0"}}, "other":{"command":"echo"}}}'
    )
    assert install_antigravity_mcp(cfg)["status"]["mcp_mode"] == "lite"
    after = path.read_bytes()
    assert numeric_setting in after and escaped_env in after
    assert b'"other":{"command":"echo"}' in after
    assert json.loads(after)["mcpServers"]["lightworker"]["env"]["PYTHONUTF8"] == "1"


def test_antigravity_noop_removal_and_busy_lock(antigravity_profile):
    cfg, path = antigravity_profile
    path = path.parent / "new profile" / path.name
    absent = install_antigravity_mcp(cfg, remove=True, mcp_config_override=path)
    assert absent["action"] == "not_present" and not path.parent.exists()
    lock_path = path.with_name(".lightworker-mcp.lock")
    with InstanceLock(lock_path):
        with pytest.raises(ValueError, match="Another LightWorker"):
            install_antigravity_mcp(cfg, mcp_config_override=path)
        assert list(path.parent.iterdir()) == [lock_path]
    installed = install_antigravity_mcp(cfg, mcp_config_override=path)
    assert installed["action"] == "installed" and installed["backup_path"] is None


@pytest.mark.parametrize("original", [None, b'{"setting":"before"}'])
def test_antigravity_detects_external_edit_before_replace(antigravity_profile, monkeypatch, original):
    cfg, path = antigravity_profile
    if original is not None:
        path.write_bytes(original)
    # Include an empty file appearing while a first registration is being staged.
    concurrent = b"" if original is None else b'{"setting":"edited"}'
    fsync = os.fsync

    def edit_during_flush(fd):
        fsync(fd)
        path.write_bytes(concurrent)

    monkeypatch.setattr(os, "fsync", edit_during_flush)
    with pytest.raises(ValueError, match="changed during"):
        install_antigravity_mcp(cfg)
    assert path.read_bytes() == concurrent
    assert set(path.parent.iterdir()) == {path, path.with_name(".lightworker-mcp.lock")}


def test_antigravity_failed_replace_keeps_original_and_releases_lock(antigravity_profile, monkeypatch):
    cfg, path = antigravity_profile
    original = b'{"setting":"keep"}'
    path.write_bytes(original)

    def fail_replace(src, dst):
        assert Path(src).parent == path.parent and Path(dst) == path
        raise OSError("replace failed")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_replace)
        with pytest.raises(OSError, match="replace failed"):
            install_antigravity_mcp(cfg)
    assert path.read_bytes() == original
    assert set(path.parent.iterdir()) == {path, path.with_name(".lightworker-mcp.lock")}
    assert install_antigravity_mcp(cfg)["action"] == "installed"


@pytest.mark.parametrize("lite", [False, True])
def test_cli_json_and_antigravity_forward_explicit_config(antigravity_profile, monkeypatch, capsys, lite):
    cfg, path = antigravity_profile
    custom = path.parent / "配置 demo.toml"
    custom.write_text("[runner]\nmax_concurrency = 2\n", encoding="utf-8")
    monkeypatch.chdir(path.parent)
    base = ["--home", str(cfg.home), "--config", custom.name]
    tail = ["--config", str(custom), "mcp"] + (["--lite"] if lite else [])
    for fmt in ("json", "antigravity"):
        flags = ["--lite"] if lite else []
        assert cli_main([*base, "mcp-config", "--format", fmt, *flags]) == 0
        servers = json.loads(capsys.readouterr().out)["mcpServers"]
        if fmt == "json":
            entry = servers["lightworker-lite" if lite else "lightworker"]
            assert entry["args"] == ["-m", "lightworker", "--home", str(cfg.home), *tail]
        else:
            entry = servers["lightworker"]
            assert entry["args"] == ["-m", "lightworker", *tail]
            assert entry["env"]["LIGHTWORKER_HOME"] == str(cfg.home)
            assert cli_main([*base, "mcp-install", "--target", "antigravity", "--lite" if lite else "--full"]) == 0
            assert json.loads(capsys.readouterr().out)["status"]["config_error"] is None
            assert json.loads(path.read_bytes()) == {"mcpServers": servers}


def test_antigravity_agentapi_argv_construction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = Config(home=tmp_path / "state")
    profile = BUILTIN_PROFILES["antigravity"]
    worker = GenericCliWorker(cfg, profile)
    fake_bat = tmp_path / "agentapi.bat"
    fake_bat.write_text("@echo off\n", encoding="utf-8")

    monkeypatch.setattr("lightworker.worker.resolve_executable", lambda _cmd: None)
    monkeypatch.setattr("lightworker.worker.find_default_antigravity_cli_path", lambda: (str(fake_bat), "agentapi"))

    spec = TaskSpec(
        objective="inspect repo",
        workspace=str(tmp_path),
        harness="antigravity",
        model="antigravity-managed",
        requested_model="gemini-3.8-flash-high",
        name="probe_ag",
    )
    argv, stdin_text = worker._build_args(spec, str(tmp_path), "hello prompt")
    assert stdin_text is None
    assert argv[0] == str(fake_bat)
    assert argv[1] == "new-conversation"
    assert "--model=gemini-3.8-flash-high" in argv
    assert "--title=probe_ag" in argv
    assert argv[-1] == "hello prompt"


def test_auth_login_command_allowlist_and_ocx_parsing() -> None:
    cmd = build_login_command("claude", source="cli")
    assert cmd["argv"] == ["claude", "auth", "login"]

    dev = build_login_command("codex", source="cli", device=True)
    assert dev["argv"] == ["codex", "login", "--device-auth"]

    reauth = build_login_command("openai", source="ocx", reauth=True, account_id="chatgpt-12345")
    assert reauth["argv"] == ["ocx", "account", "reauth", "openai", "--id", "chatgpt-12345"]

    main_reauth = build_login_command("openai", source="ocx", reauth=True, account_id="__main__")
    assert main_reauth["argv"] == ["ocx", "account", "main", "reauth"]

    zcode_cmd = build_login_command("zcode", source="cli")
    assert zcode_cmd["argv"][-1] == "login"
    assert zcode_cmd["argv"][0] in {"zcode", "node"}

    with pytest.raises(ValueError, match="Unsupported CLI login target"):
        build_login_command("codex; whoami", source="cli")
    with pytest.raises(ValueError, match="Invalid account_id"):
        build_login_command("openai", source="ocx", reauth=True, account_id="bad id; rm -rf")
    with pytest.raises(ValueError, match="Unsupported OpenCodex OAuth provider"):
        build_login_command("evil-provider", source="ocx")

    parsed = parse_ocx_accounts_payload({
        "accounts": [
            {"provider": "openai", "type": "codex", "id": "acc-1", "email": "a***@example.com", "plan": "pro", "active": True, "needsReauth": False, "health": "Healthy"},
            {"provider": "openai", "type": "codex", "id": "acc-2", "email": "b***@example.com", "plan": "plus", "active": False, "needsReauth": True, "health": "Refresh failed"},
            {"provider": "google-antigravity", "type": "oauth", "id": "ag-1", "email": "g***@gmail.com", "active": True, "needsReauth": False, "health": "Healthy"},
            {"provider": "deepseek", "type": "api-key", "id": "dk-1", "label": "sk-****1234", "active": True},
        ]
    })
    assert len(parsed["oauth_accounts"]) == 3
    assert len(parsed["api_key_accounts"]) == 1
    assert parsed["reauth_count"] == 1


def test_multimodel_cache_metrics_aggregates_all_models_and_breaks_down_by_model(tmp_path: Path) -> None:
    cfg = Config(home=tmp_path / "state", cache_min_warm_samples=1, cache_target_hit_rate=0.85)
    cfg.ensure_dirs()
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, None)  # type: ignore[arg-type]

    t1 = store.create_task(TaskSpec(objective="one", workspace=str(tmp_path), model="gpt-6.2-astra"))
    t2 = store.create_task(TaskSpec(objective="two", workspace=str(tmp_path), model="gpt-6.2-astra"))
    t3 = store.create_task(TaskSpec(objective="three", workspace=str(tmp_path), model="google-antigravity/gemini-4-hydrogen"))
    t4 = store.create_task(TaskSpec(objective="four", workspace=str(tmp_path), model="deepseek/deepseek-v4-flash"))

    for tid, model, cohort, inp, cached in (
        (t1, "gpt-6.2-astra", "c-gpt", 100, 20),
        (t2, "gpt-6.2-astra", "c-gpt", 200, 180),
        (t3, "google-antigravity/gemini-4-hydrogen", "c-gem", 150, 90),
        (t4, "deepseek/deepseek-v4-flash", "c-ds", 100, 50),
    ):
        store.add_event(tid, "worker.usage", {
            "cache_cohort": f"cache_cohort.v2:opencodex:{model}",
            "cache_cohort_sha256": cohort,
            "gateway": "opencodex",
            "model": model,
            "route_verification": "verified",
            "input_tokens": inp,
            "cached_input_tokens": cached,
            "uncached_input_tokens": inp - cached,
            "prompt_protocol": "lightworker.prompt.v4",
        })

    # Default model=None aggregates ALL models instead of only DeepSeek.
    all_metrics = service.cache_metrics(window_seconds=3600)
    assert all_metrics["model"] is None
    assert all_metrics["overall"]["samples"] == 4
    assert set(all_metrics["available_models"]) == {
        "deepseek/deepseek-v4-flash",
        "google-antigravity/gemini-4-hydrogen",
        "gpt-6.2-astra",
    }
    by_model = {item["model"]: item for item in all_metrics["by_model"]}
    assert by_model["gpt-6.2-astra"]["warm_samples"] == 1
    assert by_model["gpt-6.2-astra"]["verified_warm_hit_rate"] == pytest.approx(0.9)
    assert all_metrics["target"]["status"] == "achieved"

    # Filtering by a single model still scopes cohorts & overall cleanly while keeping available_models complete.
    gpt_only = service.cache_metrics(model="gpt-6.2-astra", window_seconds=3600)
    assert gpt_only["overall"]["samples"] == 2
    assert len(gpt_only["available_models"]) == 3


def test_web_server_new_agents_models_and_cache_routes(tmp_path: Path) -> None:
    cfg = Config(home=tmp_path / "state")
    cfg.ensure_dirs()
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, None)  # type: ignore[arg-type]
    static_root = Path(__file__).resolve().parents[1] / "lightworker" / "web"
    server = create_http_server("127.0.0.1", 0, service, "tok", static_root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urlopen(Request(f"{base}/api/cache-metrics", headers={"Host": "127.0.0.1"}), timeout=2) as r:
            payload = json.loads(r.read().decode("utf-8"))
            assert r.status == 200
            assert payload["model"] is None
            assert "by_model" in payload

        with urlopen(Request(f"{base}/api/models", headers={"Host": "127.0.0.1"}), timeout=2) as r:
            payload = json.loads(r.read().decode("utf-8"))
            assert r.status == 200
            assert "gpt-6.2-astra" in payload["effective_allowed_models"]

        req = Request(
            f"{base}/api/auth/login",
            data=json.dumps({"target": "claude", "source": "cli", "dry_run": True}).encode("utf-8"),
            headers={"Host": "127.0.0.1", "Content-Type": "application/json", "X-LightWorker-Token": "tok"},
            method="POST",
        )
        with urlopen(req, timeout=2) as r:
            payload = json.loads(r.read().decode("utf-8"))
            assert r.status == 200
            assert payload["dry_run"] is True
            assert payload["argv"] == ["claude", "auth", "login"]

        with urlopen(Request(f"{base}/", headers={"Host": "127.0.0.1"}), timeout=2) as r:
            html = r.read().decode("utf-8")
            assert 'data-route="agents"' in html
            assert 'id="cache-model-filter"' in html
            assert 'id="sys-model-sync-card"' in html
            assert 'id="agents-antigravity-card"' in html
            assert 'id="agents-dsh-card"' in html
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_dsh_auth_reports_headless_credential_sources(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "dsh"))
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    state = _probe_dsh_auth()
    assert state["state"] == "not_logged_in"
    assert state["logged_in"] is False
    assert state["method"] == "DeepSeek API Key"

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    state = _probe_dsh_auth()
    assert state["state"] == "api_key"
    assert state["account"] == "DEEPSEEK_API_KEY"
    assert "test-key" not in repr(state)

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    home = tmp_path / "dsh"
    home.mkdir(parents=True, exist_ok=True)
    (home / ".env").write_text("DEEPSEEK_API_KEY=dotenv-key\n", encoding="utf-8")
    state = _probe_dsh_auth()
    assert state["state"] == "api_key"
    assert state["account"] == "$DSH_HOME/.env"
    assert "dotenv-key" not in repr(state)
