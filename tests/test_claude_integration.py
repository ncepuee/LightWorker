from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from lightworker import auth, claude_integration as ci
from lightworker.config import Config


# A stand-in for the Claude Code CLI: implements the read-only probes and the
# `mcp add-json/remove --scope user` commands against $CLAUDE_CONFIG_DIR.
FAKE_CLAUDE = r'''
import json, os, pathlib, sys

args = sys.argv[1:]
config = pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"]) / ".claude.json"
log = pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"]) / "calls.jsonl"
with log.open("a", encoding="utf-8") as stream:
    stream.write(json.dumps({"args": args, "simple": os.environ.get("CLAUDE_CODE_SIMPLE")}) + "\n")

def load():
    return json.loads(config.read_text(encoding="utf-8")) if config.exists() else {}

def save(data):
    config.write_text(json.dumps(data, indent=2), encoding="utf-8")

if args == ["--version"]:
    print("2.1.337 (Claude Code)")
elif args == ["auth", "status"]:
    logged_in = os.environ.get("FAKE_CLAUDE_LOGGED_IN") == "1"
    print(json.dumps({"loggedIn": logged_in, "authMethod": "claude.ai" if logged_in else "none", "apiProvider": "firstParty"}, indent=2))
    sys.exit(0 if logged_in else 1)
elif args[:4] == ["mcp", "add-json", "--scope", "user"]:
    data = load()
    servers = data.setdefault("mcpServers", {})
    if args[4] in servers:
        print(f"MCP server {args[4]} already exists in user config", file=sys.stderr)
        sys.exit(1)
    servers[args[4]] = json.loads(args[5])
    save(data)
    print(f"Added stdio MCP server {args[4]} to user config")
elif args[:4] == ["mcp", "remove", "--scope", "user"]:
    data = load()
    if args[4] not in data.get("mcpServers", {}):
        print(f"No user-scoped MCP server found with name: {args[4]}", file=sys.stderr)
        sys.exit(1)
    del data["mcpServers"][args[4]]
    save(data)
else:
    print("unexpected " + " ".join(args), file=sys.stderr)
    sys.exit(2)
'''


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLAUDE, encoding="utf-8")
    config_dir = tmp_path / "claude-config"
    config_dir.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("CLAUDE_CODE_SIMPLE", "1")  # parent-session coupling to strip
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    prefix = [sys.executable, str(script)]
    monkeypatch.setattr(ci, "claude_command_prefix", lambda command=None: prefix)
    monkeypatch.setattr(ci, "claude_cli_path", lambda command=None: str(script))
    ci.clear_auth_cache()
    yield config_dir
    ci.clear_auth_cache()


def _calls(config_dir: Path) -> list[dict]:
    log = config_dir / "calls.jsonl"
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def _config(config_dir: Path) -> dict:
    return json.loads((config_dir / ".claude.json").read_text(encoding="utf-8"))


def make_cfg(tmp_path: Path) -> Config:
    cfg = Config(home=tmp_path / "lw-home")
    cfg.ensure_dirs()
    return cfg


def test_mcp_config_path_follows_claude_config_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    assert ci.claude_mcp_config_path() == tmp_path / "cfg" / ".claude.json"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert ci.claude_mcp_config_path() == Path.home() / ".claude.json"


def test_status_reports_cli_and_empty_registration(tmp_path, fake_claude):
    status = ci.claude_status(make_cfg(tmp_path))
    assert status["available"] is True
    assert status["installed"] is True
    assert status["cli_version"] == "2.1.337"
    assert status["mcp_configured"] is False
    assert status["mcp_config_path"] == str(fake_claude / ".claude.json")
    assert status["config_error"] is None
    # Probes never inherit the hosting Claude Code session's coupling.
    assert all(call["simple"] is None for call in _calls(fake_claude))


def test_install_update_and_remove_through_claude_cli(tmp_path, fake_claude):
    cfg = make_cfg(tmp_path)
    (fake_claude / ".claude.json").write_text(
        json.dumps({"numStartups": 3, "mcpServers": {"other": {"type": "stdio", "command": "node", "args": ["x.js"]}}}),
        encoding="utf-8",
    )

    installed = ci.install_claude_mcp(cfg, lite=True)
    assert installed["action"] == "installed"
    entry = _config(fake_claude)["mcpServers"]["lightworker"]
    assert entry["command"] == sys.executable
    assert entry["args"][-2:] == ["mcp", "--lite"]
    assert entry["env"]["LIGHTWORKER_HOME"] == str(cfg.home)
    assert installed["status"]["mcp_configured"] is True
    assert installed["status"]["mcp_mode"] == "lite"
    assert installed["status"]["mcp_enabled"] is True
    assert installed["status"]["mcp_server_count"] == 2
    assert _config(fake_claude)["numStartups"] == 3

    assert ci.install_claude_mcp(cfg, lite=True)["action"] == "unchanged"

    updated = ci.install_claude_mcp(cfg, lite=False)
    assert updated["action"] == "updated"
    assert updated["status"]["mcp_mode"] == "full"
    assert _config(fake_claude)["mcpServers"]["lightworker"]["args"][-1] == "mcp"

    removed = ci.install_claude_mcp(cfg, remove=True)
    assert removed["action"] == "removed"
    assert "lightworker" not in _config(fake_claude)["mcpServers"]
    assert "other" in _config(fake_claude)["mcpServers"]
    assert ci.install_claude_mcp(cfg, remove=True)["action"] == "not_present"

    mcp_calls = [call["args"][:2] for call in _calls(fake_claude) if call["args"][:1] == ["mcp"]]
    assert mcp_calls == [["mcp", "add-json"], ["mcp", "remove"], ["mcp", "add-json"], ["mcp", "remove"]]


def test_stale_registration_is_reported_and_repaired(tmp_path, fake_claude):
    cfg = make_cfg(tmp_path)
    missing = tmp_path / "gone"
    (fake_claude / ".claude.json").write_text(
        json.dumps({
            "mcpServers": {
                "lightworker": {
                    "type": "stdio",
                    "command": sys.executable,
                    "args": ["-m", "lightworker", "mcp"],
                    "env": {"PYTHONPATH": str(missing), "EXTRA": "kept"},
                }
            }
        }),
        encoding="utf-8",
    )
    status = ci.claude_status(cfg)
    assert status["mcp_configured"] is True
    assert status["mcp_enabled"] is False
    assert "PYTHONPATH" in status["mcp_issue"]

    repaired = ci.install_claude_mcp(cfg, lite=True)
    assert repaired["action"] == "updated"
    assert repaired["status"]["mcp_issue"] is None
    env = _config(fake_claude)["mcpServers"]["lightworker"]["env"]
    assert env["PYTHONPATH"] == str(cfg.package_root.parent)
    assert env["EXTRA"] == "kept"


def test_foreign_server_named_lightworker_is_not_overwritten(tmp_path, fake_claude):
    (fake_claude / ".claude.json").write_text(
        json.dumps({"mcpServers": {"lightworker": {"type": "http", "url": "https://example.invalid/mcp"}}}),
        encoding="utf-8",
    )
    status = ci.claude_status(make_cfg(tmp_path))
    assert "different command" in status["config_error"]
    with pytest.raises(ValueError, match="different command"):
        ci.install_claude_mcp(make_cfg(tmp_path))
    assert not [call for call in _calls(fake_claude) if call["args"][:1] == ["mcp"]]


def test_install_requires_claude_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setattr(ci, "claude_command_prefix", lambda command=None: None)
    with pytest.raises(ValueError, match="CLI not found"):
        ci.install_claude_mcp(make_cfg(tmp_path))


def test_auth_status_parses_logged_out_report_despite_exit_code(fake_claude, monkeypatch):
    state = ci.claude_login_state()
    assert state["state"] == "not_logged_in"
    assert state["logged_in"] is False

    monkeypatch.setenv("FAKE_CLAUDE_LOGGED_IN", "1")
    state = ci.claude_login_state()
    assert state["state"] == "logged_in"
    assert state["method"] == "Claude OAuth"


def test_probe_auth_uses_claude_login_state(fake_claude):
    assert auth._probe_claude_auth()["state"] == "not_logged_in"


def test_windows_npm_shim_resolves_to_native_binary(tmp_path, monkeypatch):
    shim = tmp_path / "claude.cmd"
    shim.write_text("@echo off\n", encoding="utf-8")
    native = tmp_path / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
    native.parent.mkdir(parents=True)
    native.touch()
    monkeypatch.setattr(ci.sys, "platform", "win32")
    monkeypatch.setattr(ci, "resolve_executable", lambda name: str(shim) if name == "claude" else None)
    assert ci.claude_command_prefix() == [str(native)]
    native.unlink()
    assert ci.claude_command_prefix() == [str(shim)]


def test_login_launch_uses_native_prefix_and_drops_parent_session(monkeypatch):
    launched = {}

    class FakePopen:
        def __init__(self, argv, **kwargs):
            launched["argv"] = argv
            launched["env"] = kwargs.get("env")

    # A POSIX path stays literal inside the AppleScript string. A Windows
    # tmp_path would be backslash-escaped by the macOS launcher and would not
    # match str(path) after that escaping.
    native = "/opt/claude/claude"
    monkeypatch.setattr(auth.sys, "platform", "darwin")
    monkeypatch.setattr(auth, "claude_command_prefix", lambda command=None: [native])
    monkeypatch.setenv("CLAUDE_CODE_SIMPLE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "parent")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")
    monkeypatch.setattr(auth.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(auth.shutil, "which", lambda name: None)
    auth.launch_oauth_login("claude", source="cli")
    command_line = " ".join(launched["argv"])
    assert launched["argv"][0] == "osascript"
    assert f"{native} auth login" in command_line
    # osascript keeps a closing quote after the command.
    assert command_line.replace('"', "").rstrip().endswith("auth login")
    env = launched["env"]
    assert "CLAUDE_CODE_SIMPLE" not in env and "CLAUDE_CODE_SESSION_ID" not in env
    assert env["ANTHROPIC_BASE_URL"] == "https://example.invalid"
