import ctypes
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from lightworker import workbuddy_integration as wb
from lightworker.agent_profiles import BUILTIN_PROFILES
from lightworker.config import Config
from lightworker.models import TaskSpec
from lightworker.worker import GenericCliWorker


def test_workbuddy_builtin_profile():
    profile = BUILTIN_PROFILES["workbuddy"]
    assert profile.command == "workbuddy"
    assert profile.command_fallbacks == ("codebuddy", "cbc")
    assert profile.prompt_mode == "flag"
    assert profile.prompt_flag == "-p"
    assert profile.readonly_args == ("--permission-mode", "plan")
    assert profile.write_args == ("--permission-mode", "acceptEdits")
    assert profile.output_format == "json_document"
    assert profile.gatewayless is True


def test_workbuddy_command_prefix_uses_node_for_bundled_script(tmp_path, monkeypatch):
    script = tmp_path / "codebuddy"
    script.write_text("#!/usr/bin/env node\n", encoding="utf-8")
    monkeypatch.setattr(wb, "workbuddy_cli_path", lambda command=None: str(script))
    monkeypatch.setattr(wb, "_node_path", lambda: "node")
    assert wb.workbuddy_command_prefix() == ["node", str(script)]


@pytest.fixture
def windows_discovery(tmp_path, monkeypatch):
    monkeypatch.setattr(wb.sys, "platform", "win32")
    for name in ("WORKBUDDY_RESOURCES_PATH", "WORKBUDDY_APP_PATH", "WORKBUDDY_APP_VERSION"):
        monkeypatch.delenv(name, raising=False)
    for name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setattr(wb, "resolve_executable", lambda name: None)
    monkeypatch.setattr(wb, "_windows_fixed_drives", lambda: [tmp_path / "fixed drive"])
    node = tmp_path / "node.exe"
    node.touch()
    monkeypatch.setenv("CODEBUDDY_NODE_BIN", str(node))
    return tmp_path


def make_workbuddy_install(root, resources="versions/1.2.3/resources"):
    cli = root / resources / "app.asar.unpacked" / "cli" / "bin" / "codebuddy"
    cli.parent.mkdir(parents=True)
    cli.write_bytes(b"#!/usr/bin/env node\n")
    desktop = root / "WorkBuddy.exe"
    desktop.touch()
    return desktop, cli


@pytest.mark.parametrize(("variable", "relative"), [
    ("WORKBUDDY_APP_PATH", "."),
    ("WORKBUDDY_APP_PATH", "WorkBuddy.exe"),
    ("WORKBUDDY_APP_PATH", "versions/1.2.3/WorkBuddy.exe"),
    ("WORKBUDDY_RESOURCES_PATH", "."),
    ("WORKBUDDY_RESOURCES_PATH", "versions"),
    ("WORKBUDDY_RESOURCES_PATH", "versions/1.2.3"),
    ("WORKBUDDY_RESOURCES_PATH", "versions/1.2.3/resources"),
    ("WORKBUDDY_RESOURCES_PATH", "versions/1.2.3/resources/app.asar.unpacked/cli/bin"),
])
def test_custom_install_hint(windows_discovery, monkeypatch, variable, relative):
    root = windows_discovery / "custom location" / "自定义安装"
    desktop, cli = make_workbuddy_install(root)
    hint = root / relative
    if hint.suffix == ".exe":
        hint.touch()
    monkeypatch.setenv(variable, str(hint))
    assert wb._install_roots() == [root]
    assert wb.workbuddy_app_path() == str(hint if hint.is_file() else desktop)
    assert wb.workbuddy_cli_path() == str(cli)
    assert wb._app_version() == "1.2.3"


@pytest.mark.parametrize("location", [
    "ProgramFiles/WorkBuddy", "ProgramFiles(x86)/WorkBuddy",
    "LOCALAPPDATA/Programs/WorkBuddy", "fixed drive/WorkBuddy",
])
def test_windows_install_locations(windows_discovery, location):
    root = windows_discovery / location
    desktop, cli = make_workbuddy_install(root)
    assert wb._install_roots() == [root]
    assert wb.workbuddy_app_path() == str(desktop)
    assert wb.workbuddy_cli_path() == str(cli)


def test_windows_fixed_drives_excludes_removable_and_network(monkeypatch):
    types = {"A:\\": 2, "F:\\": 3, "Z:\\": 4}
    mask = sum(1 << (ord(root[0]) - ord("A")) for root in types)
    kernel = SimpleNamespace(GetLogicalDrives=lambda: mask, GetDriveTypeW=types.__getitem__)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=kernel), raising=False)
    assert wb._windows_fixed_drives() == [Path("F:\\")]


def test_unrelated_hint_falls_back_to_install(windows_discovery, monkeypatch):
    unrelated = windows_discovery / "unrelated"
    unrelated.mkdir()
    monkeypatch.setenv("WORKBUDDY_RESOURCES_PATH", str(unrelated))
    root = windows_discovery / "fixed drive" / "WorkBuddy"
    _, cli = make_workbuddy_install(root)
    assert wb._install_roots() == [root]
    assert wb.workbuddy_cli_path() == str(cli)


def test_flat_resources_override_precedes_fixed_drive(windows_discovery, monkeypatch):
    fallback = windows_discovery / "fixed drive" / "WorkBuddy"
    make_workbuddy_install(fallback)
    custom = windows_discovery / "flat install"
    desktop, cli = make_workbuddy_install(custom, "resources")
    monkeypatch.setenv("WORKBUDDY_RESOURCES_PATH", str(custom / "resources"))
    monkeypatch.setenv("WORKBUDDY_APP_PATH", str(custom))
    assert wb._install_roots() == [custom, fallback]
    assert wb.workbuddy_app_path() == str(desktop)
    assert wb.workbuddy_cli_path() == str(cli)


def test_active_resources_and_numeric_versions(windows_discovery, monkeypatch):
    root = windows_discovery / "ProgramFiles" / "WorkBuddy"
    _, older = make_workbuddy_install(root, "versions/1.9.0/resources")
    _, newer = make_workbuddy_install(root, "versions/1.10.0/resources")
    _, flat = make_workbuddy_install(root, "resources")
    assert wb.workbuddy_cli_path() == str(newer)
    assert wb._app_version() == "1.10.0"
    monkeypatch.setenv("WORKBUDDY_RESOURCES_PATH", str(root / "versions/1.9.0/resources"))
    assert wb.workbuddy_cli_path() == str(older)
    assert wb._app_version() == "1.9.0"
    monkeypatch.setenv("WORKBUDDY_RESOURCES_PATH", str(root / "resources"))
    assert wb.workbuddy_cli_path() == str(flat)


def test_desktop_on_path_locates_bundle(windows_discovery, monkeypatch):
    root = windows_discovery / "tools" / "custom"
    desktop, cli = make_workbuddy_install(root)
    commands = {"workbuddy": str(desktop), "workbuddy.exe": str(desktop)}
    monkeypatch.setattr(wb, "resolve_executable", lambda name: commands.get(name.lower()))
    assert wb.workbuddy_app_path() == str(desktop)
    assert wb.workbuddy_cli_path() == str(cli)
    cli.unlink()
    assert wb.workbuddy_cli_path() is None


def test_standalone_workbuddy_cli_on_path(windows_discovery, monkeypatch):
    desktop, _ = make_workbuddy_install(windows_discovery / "fixed drive" / "WorkBuddy")
    cli = windows_discovery / "WorkBuddy.exe"
    cli.touch()
    commands = {"workbuddy": str(cli), "workbuddy.exe": str(cli)}
    monkeypatch.setattr(wb, "resolve_executable", lambda name: commands.get(name.lower()))
    assert wb.workbuddy_cli_path() == str(cli)
    assert wb.workbuddy_app_path() == str(desktop)


@pytest.mark.parametrize(("shim_dir", "extension"), [("npm", ".cmd"), ("node_modules/.bin", ".bat")])
def test_windows_npm_shim_resolves_known_node_script(windows_discovery, monkeypatch, shim_dir, extension):
    directory = windows_discovery / shim_dir
    directory.mkdir(parents=True)
    shim = directory / ("cbc" + extension)
    shim.write_bytes(b"@rem fixture only\r\n")
    modules = directory.parent if directory.name == ".bin" else directory / "node_modules"
    script = modules / "@tencent-ai/codebuddy-code/bin/codebuddy"
    script.parent.mkdir(parents=True)
    script.write_bytes(b"#!/usr/bin/env node\n")
    monkeypatch.setattr(wb, "resolve_executable", lambda name: str(shim) if name == "cbc" else None)
    assert wb.workbuddy_command_prefix("cbc") == [str(windows_discovery / "node.exe"), str(script)]


def test_windows_shim_requires_verified_target(windows_discovery, monkeypatch):
    shim = windows_discovery / "codebuddy.cmd"
    shim.write_bytes(b"@rem fixture only\r\n")
    shim.with_suffix("").write_bytes(b"#!/bin/sh\nexit 0\n")
    monkeypatch.setattr(wb, "resolve_executable", lambda name: str(shim) if name == "codebuddy" else None)
    assert wb.workbuddy_command_prefix() is None
    native = shim.with_suffix(".exe")
    native.touch()
    assert wb.workbuddy_command_prefix() == [str(native)]


def test_windows_skips_unknown_shim_and_rejects_batch_node(windows_discovery, monkeypatch):
    _, cli = make_workbuddy_install(windows_discovery / "fixed drive" / "WorkBuddy")
    shim = windows_discovery / "workbuddy.cmd"
    shim.write_bytes(b"@rem fixture only\r\n")
    monkeypatch.setattr(wb, "resolve_executable", lambda name: str(shim) if name == "workbuddy" else None)
    assert wb.workbuddy_command_prefix() == [str(windows_discovery / "node.exe"), str(cli)]
    monkeypatch.setenv("CODEBUDDY_NODE_BIN", str(shim))
    monkeypatch.delenv("WORKBUDDY_EXTRA_PATHS", raising=False)
    monkeypatch.setattr(wb, "resolve_executable", lambda name: str(shim) if name == "node.exe" else None)
    assert wb.workbuddy_command_prefix() is None


@pytest.mark.skipif(sys.platform != "win32", reason="exercises a Windows npm shim and node.exe")
def test_windows_worker_passes_prompt_as_one_argument(tmp_path, monkeypatch):
    node = shutil.which("node.exe")
    if not node:
        pytest.skip("requires Node")
    shim = tmp_path / "codebuddy.cmd"
    shim.write_bytes(b"@rem fixture only\r\n")
    script = tmp_path / "node_modules/@tencent-ai/codebuddy-code/bin/codebuddy"
    script.parent.mkdir(parents=True)
    script.write_bytes(b"#!/usr/bin/env node\nconsole.log(JSON.stringify(process.argv.slice(2)))\n")
    monkeypatch.setenv("CODEBUDDY_NODE_BIN", node)
    monkeypatch.setattr(wb, "resolve_executable", lambda name: str(shim) if name == "codebuddy" else None)
    cfg = Config(home=tmp_path / "state")
    worker = GenericCliWorker(cfg, cfg.agent_profiles["workbuddy"])
    spec = TaskSpec(objective="inspect", workspace=str(tmp_path), harness="workbuddy")
    prompt = "Summarize A & B (one paragraph).\n第二行"
    args, stdin = worker._build_args(spec, str(tmp_path), prompt)
    assert args[:2] == [node, str(script)] and stdin is None
    result = subprocess.run(args, capture_output=True, encoding="utf-8", timeout=10, check=True)
    assert json.loads(result.stdout)[-2:] == ["-p", prompt]


def test_posix_cli_uses_native_shell_and_node_launchers(tmp_path, monkeypatch):
    monkeypatch.setattr(wb.sys, "platform", "linux")
    monkeypatch.setattr(wb, "_node_path", lambda: "node")
    shell = tmp_path / "codebuddy"
    shell.write_bytes(b"#!/bin/sh\nexit 0\n")
    shell.chmod(0o755)
    assert wb._prefix_for_executable(sys.executable) == [sys.executable]
    shell_prefix = wb._prefix_for_executable(str(shell))
    assert shell_prefix == [str(shell)]
    if os.name == "posix":
        subprocess.run(shell_prefix, check=True, timeout=5)
    shell.write_bytes(b"#!/usr/bin/env -S node --no-warnings\n")
    assert wb._prefix_for_executable(str(shell)) == ["node", str(shell)]
    monkeypatch.setattr(wb, "_node_path", lambda: None)
    assert wb._prefix_for_executable(str(shell)) is None


@pytest.mark.parametrize(("command", "args"), [
    ("lightworker", ["mcp"]),
    ("python3.13", ["-I", "-m", "lightworker", "--config", "custom.toml", "mcp", "--lite"]),
    ("python", ["-X", "utf8", "-m", "lightworker", "--home=state", "mcp"]),
])
def test_recognizes_supported_stdio_commands(command, args):
    assert wb._is_lightworker({"type": "stdio", "command": command, "args": args})


def test_windows_mcp_launchers(windows_discovery):
    for executable, args in [
        ("py.exe", ["-3.13", "-m", "lightworker", "mcp"]),
        ("LightWorker.exe", ["--home", "local state", "mcp", "--lite"]),
    ]:
        assert wb._is_lightworker({"command": str(windows_discovery / executable), "args": args})


@pytest.mark.parametrize("entry", [
    {"command": "another-tool", "args": ["-m", "lightworker", "mcp"]},
    {"command": "helper", "args": ["lightworker-mcp"]},
    {"command": "python", "args": ["helper.py", "-m", "lightworker", "mcp"]},
    {"command": "python", "args": ["-m", "another_module", "lightworker", "mcp"]},
    {"command": "lightworker", "args": ["doctor", "mcp"]},
    {"command": "lightworker", "args": ["--home", "mcp"]},
    {"command": "lightworker", "args": ["mcp", {}]},
    {"type": "sse", "command": "lightworker", "args": ["mcp"]},
    {"url": "http://localhost", "command": "lightworker", "args": ["mcp"]},
])
def test_unrelated_entries_are_not_managed(entry):
    assert not wb._is_lightworker(entry)


@pytest.mark.parametrize("remove", [False, True])
@pytest.mark.parametrize("managed_alias", [False, True])
def test_conflicting_name_preserves_file(tmp_path, remove, managed_alias):
    cfg = Config(home=tmp_path / "state")
    path = tmp_path / "mcp.json"
    servers = {"lightworker": {"command": "other", "args": ["-m", "lightworker", "mcp"]}}
    if managed_alias:
        servers["alias"] = {"command": "python", "args": ["-m", "lightworker", "mcp"]}
    original = json.dumps({"mcpServers": servers}, indent=4).encode("utf-8")
    path.write_bytes(original)
    with pytest.raises(ValueError, match="different command"):
        wb.install_workbuddy_mcp(cfg, remove=remove, mcp_config_override=path)
    assert path.read_bytes() == original
    assert not list(tmp_path.glob("*.bak"))


def test_ambiguous_registrations_and_malformed_env_preserve_file(tmp_path):
    cfg = Config(home=tmp_path / "state")
    path = tmp_path / "mcp.json"
    owned = {"command": "lightworker", "args": ["mcp"]}
    for servers, message in [
        ({"one": owned, "two": owned}, "Multiple LightWorker entries"),
        ({"alias": {**owned, "env": ["custom"]}}, "env must be a JSON object"),
    ]:
        original = json.dumps({"mcpServers": servers}).encode("utf-8")
        path.write_bytes(original)
        with pytest.raises(ValueError, match=message):
            wb.install_workbuddy_mcp(cfg, mcp_config_override=path)
        assert path.read_bytes() == original
        assert not list(tmp_path.glob("*.bak"))


def test_update_preserves_custom_env_and_is_idempotent(tmp_path, monkeypatch):
    cfg = Config(home=tmp_path / "state")
    path = tmp_path / "mcp.json"
    other = {"command": "other", "args": ["lightworker", "mcp"]}
    entry = {
        "command": "python", "args": ["-m", "lightworker", "mcp"],
        "env": {"CUSTOM_OPTION": "demo", "LIGHTWORKER_HOME": "old-state"}, "timeout": 90,
    }
    path.write_text(json.dumps({"mcpServers": {"alias": entry, "other": other}}), encoding="utf-8")
    monkeypatch.setattr(wb, "workbuddy_status", lambda *args, **kwargs: {})
    assert wb.install_workbuddy_mcp(cfg, mcp_config_override=path)["action"] == "updated"
    original = path.read_bytes()
    servers = json.loads(original)["mcpServers"]
    managed = wb.workbuddy_mcp_snippet(cfg, lite=True)["mcpServers"]["lightworker"]["env"]
    assert servers["alias"]["env"] == {**managed, "CUSTOM_OPTION": "demo"}
    assert servers["alias"]["timeout"] == 90
    assert servers["other"] == other
    result = wb.install_workbuddy_mcp(cfg, mcp_config_override=path)
    assert result["action"] == "unchanged" and result["backup_path"] is None
    assert path.read_bytes() == original


def test_install_update_remove_workbuddy_mcp(tmp_path):
    cfg = Config(home=tmp_path / "lw")
    mcp_path = tmp_path / "mcp.json"
    original = {
        "mcpServers": {
            "other": {"type": "stdio", "command": "other", "args": [], "disabled": True}
        }
    }
    mcp_path.write_text(json.dumps(original, indent=2), encoding="utf-8")

    installed = wb.install_workbuddy_mcp(cfg, lite=True, mcp_config_override=mcp_path)
    assert installed["action"] == "installed"
    assert installed["status"]["mcp_configured"] is True
    assert installed["status"]["mcp_enabled"] is True
    assert installed["status"]["mcp_mode"] == "lite"
    assert installed["status"]["mcp_server_count"] == 2

    data = json.loads(mcp_path.read_text(encoding="utf-8"))
    entry = data["mcpServers"]["lightworker"]
    assert "--lite" in entry["args"]
    assert "mcp" in entry["args"]
    assert entry["disabled"] is False
    assert entry["env"]["LIGHTWORKER_HOME"] == str(cfg.home)
    assert "other" in data["mcpServers"]

    again = wb.install_workbuddy_mcp(cfg, lite=True, mcp_config_override=mcp_path)
    assert again["action"] == "unchanged"

    updated = wb.install_workbuddy_mcp(cfg, lite=False, mcp_config_override=mcp_path)
    assert updated["action"] == "updated"
    data = json.loads(mcp_path.read_text(encoding="utf-8"))
    assert "--lite" not in data["mcpServers"]["lightworker"]["args"]

    removed = wb.install_workbuddy_mcp(cfg, remove=True, mcp_config_override=mcp_path)
    assert removed["action"] == "removed"
    data = json.loads(mcp_path.read_text(encoding="utf-8"))
    assert "lightworker" not in data["mcpServers"]
    assert "other" in data["mcpServers"]


def test_workbuddy_status_detects_disabled_entry(tmp_path):
    cfg = Config(home=tmp_path / "lw")
    mcp_path = tmp_path / "mcp.json"
    mcp_path.write_text(json.dumps({
        "mcpServers": {
            "lightworker": {
                "type": "stdio",
                "command": "python",
                "args": ["-m", "lightworker", "mcp", "--lite"],
                "disabled": True,
            }
        }
    }), encoding="utf-8")
    status = wb.workbuddy_status(cfg, mcp_config_override=mcp_path)
    assert status["mcp_configured"] is True
    assert status["mcp_enabled"] is False
    assert status["mcp_mode"] == "lite"
    assert status["mcp_server_count"] == 1


def test_workbuddy_worker_builds_expected_args(monkeypatch):
    cfg = Config()
    profile = cfg.agent_profiles["workbuddy"]
    worker = GenericCliWorker(cfg, profile)
    monkeypatch.setattr(worker, "_command_prefix", lambda: ["node", "codebuddy"])
    spec = TaskSpec(
        objective="summarize",
        workspace=str(Path.cwd()),
        kind="explore",
        harness="workbuddy",
        requested_model="workbuddy/hy3",
        sandbox="read-only",
    )
    args, stdin = worker._build_args(spec, str(Path.cwd()), "PROMPT")
    assert stdin is None
    assert args[:2] == ["node", "codebuddy"]
    assert args[2:4] == ["--output-format", "json"]
    assert args[4:6] == ["--permission-mode", "plan"]
    assert args[6:8] == ["--model", "workbuddy/hy3"]
    assert args[-2:] == ["-p", "PROMPT"]
