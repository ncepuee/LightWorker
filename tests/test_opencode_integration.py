import json
import os
import subprocess
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from lightworker import opencode_integration as ocx
from lightworker.cli import main
from lightworker.config import Config
from lightworker.mcp_server import LITE_TOOLS
from lightworker.service import LightWorkerService
from lightworker.store import TaskStore
from lightworker.web_server import create_http_server


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(tmp_path / "opencode config"))
    # Force the comment-preserving text editor so tests never touch a real CLI.
    monkeypatch.setattr(ocx, "opencode_cli_path", lambda command=None: None)
    return Config(home=tmp_path / "state 中文")


def _entry(path: Path) -> dict:
    return ocx._parse_jsonc(path.read_text(encoding="utf-8"))["mcp"]["servers"]["lightworker"]


@pytest.fixture
def jsonc_path(config):
    path = ocx.opencode_mcp_config_path().with_suffix(".jsonc")
    path.parent.mkdir(parents=True)
    return path


@pytest.mark.parametrize("position", [0, 1, 2], ids=["first", "middle", "last"])
@pytest.mark.parametrize("trailing_comma", [False, True], ids=["plain", "trailing-comma"])
def test_remove_from_jsonc_preserves_neighbors(config, jsonc_path, position, trailing_comma):
    neighbors = {
        "calendar": {"type": "local", "command": ["calendar", "mcp"]},
        "notes": {"type": "local", "command": ["notes", "mcp"]},
    }
    members = [f'"{name}": {json.dumps(entry)}' for name, entry in neighbors.items()]
    members.insert(position, '"lightworker": {"command": ["lightworker", "mcp"]}')
    body = ", // separator note\r\n      ".join(members) + ("," if trailing_comma else "")
    original = (
        '// file header\r\n{\r\n  "theme": "light",\r\n  "mcp": {"servers": {\r\n'
        f'      /* group note */ {body}\r\n      // end of group\r\n  }} }}\r\n}}\r\n'
    ).encode("utf-8-sig")
    jsonc_path.write_bytes(original)

    result = ocx.install_opencode_mcp(config, remove=True)
    assert result["action"] == "removed"
    assert Path(result["backup_path"]).read_bytes() == original
    remaining = jsonc_path.read_bytes()
    text = remaining.decode("utf-8-sig")
    assert remaining.startswith(b"\xef\xbb\xbf") and text.endswith("\r\n")
    assert ocx._parse_jsonc(text) == {"theme": "light", "mcp": {"servers": neighbors}}
    assert text.count("// separator note") == 2
    assert all(note in text for note in ("// file header", "/* group note */", "// end of group"))
    assert ocx.install_opencode_mcp(config, remove=True)["action"] == "not_present"
    assert jsonc_path.read_bytes() == remaining


@pytest.mark.parametrize("note", ["", " /* end of group */"], ids=["plain", "commented"])
def test_remove_only_server_preserves_comments_and_prunes_empty_groups(config, jsonc_path, note):
    original = (
        '// header\n{\n "mcp": {"servers": {\n'
        ' "lightworker": {"command": ["lightworker", "mcp"]}' + note + ',\n}}\n}\n// footer\n'
    )
    jsonc_path.write_bytes(original.encode())
    ocx.install_opencode_mcp(config, remove=True)
    text = jsonc_path.read_bytes().decode()
    assert ocx._parse_jsonc(text) == ({"mcp": {"servers": {}}} if note else {})
    assert text.startswith("// header\n") and text.endswith("\n// footer\n")
    if note:
        assert note in text


@pytest.mark.parametrize("filename, extra", [
    ("opencode.json", {}),
    ("opencode.jsonc", {"timeout": 45, "cwd": "custom-folder", "enabled": False}),
])
def test_update_merges_environment_and_keeps_user_fields(config, jsonc_path, filename, extra):
    path = jsonc_path.with_name(filename)
    old = {
        "type": "local",
        "command": ["python", "-m", "lightworker", "mcp"],
        "environment": {"LANGUAGE": "中文", "PYTHONUTF8": "0"},
        **extra,
    }
    if extra:
        old["environment"]["PYTHONPATH"] = "old"
    neighbor = {"command": ["calendar", "mcp"]}
    document = {"theme": "dark", "mcp": {"servers": {"team": old, "calendar": neighbor}}}
    text = json.dumps(document, indent=2, ensure_ascii=False)
    text = text.replace('"LANGUAGE"', '/* keep language */ "LANGUAGE"')
    text = text.replace('"calendar":', '// calendar settings\n      "calendar":')
    original = text.replace("\n", "\r\n").encode("utf-8-sig")
    path.write_bytes(original)

    result = ocx.install_opencode_mcp(config)
    assert result["action"] == "installed" and result["status"]["mcp_name"] == "team"
    assert Path(result["backup_path"]).read_bytes() == original
    updated = path.read_bytes()
    text = updated.decode("utf-8-sig")
    desired = ocx.opencode_mcp_snippet(config, lite=True)["mcp"]["servers"]["lightworker"]
    expected = {**desired, **extra, "environment": {"LANGUAGE": "中文", **desired["environment"]}}
    if "enabled" in expected:
        expected["enabled"] = True
    assert ocx._parse_jsonc(text) == {
        "theme": "dark", "mcp": {"servers": {"team": expected, "calendar": neighbor}},
    }
    assert '/* keep language */ "LANGUAGE": "中文"' in text and "// calendar settings" in text
    assert updated.startswith(b"\xef\xbb\xbf") and "\n" not in text.replace("\r\n", "")
    assert ocx.install_opencode_mcp(config)["action"] == "unchanged"
    assert path.read_bytes() == updated


@pytest.mark.parametrize("entry", [
    {"command": ["calendar", "mcp", "--label", "lightworker"]},
    {"command": ["python", "-m", "calendar", "mcp", "--label", "lightworker"]},
    {"command": ["python", "calendar.py", "mcp", "--label", "lightworker"]},
    {"command": ["calendar", "-m", "lightworker", "mcp"]},
    {"command": ["lightworker.py", "mcp"]},
    {"command": ["lightworker", "--home", "mcp", "status"]},
    {"type": "remote", "command": ["lightworker", "mcp"]},
])
def test_same_name_external_entry_is_read_only(config, jsonc_path, entry):
    original = ('// team settings\n' + json.dumps({"mcp": {"servers": {"lightworker": entry}}})).encode()
    jsonc_path.write_bytes(original)
    status = ocx.opencode_status(config)
    assert status["config_error"] and not status["mcp_configured"]
    for remove in (False, True):
        with pytest.raises(ValueError, match="different command"):
            ocx.install_opencode_mcp(config, remove=remove)
        assert jsonc_path.read_bytes() == original
    assert not list(jsonc_path.parent.glob("*.bak"))


@pytest.mark.parametrize("command", [
    [str(Path("tools") / "lightworker.exe"), "--home=state", "mcp"],
    ["python3.11", "-u", "-Xutf8", "-m", "lightworker", "--config", "config.toml", "mcp"],
])
def test_manages_recognized_alias_alongside_external_entry(config, jsonc_path, command):
    external = '"lightworker": { /* calendar */ "command": ["calendar", "mcp"] }'
    alias = '"team": ' + json.dumps({"command": command})
    jsonc_path.write_text('{"mcp": {"servers": {' + external + ', ' + alias + '}}}', encoding="utf-8")

    assert ocx.opencode_status(config)["mcp_name"] == "team"
    assert ocx.install_opencode_mcp(config)["status"]["mcp_name"] == "team"
    assert external in jsonc_path.read_text(encoding="utf-8")
    result = ocx.install_opencode_mcp(config, remove=True)
    assert result["action"] == "removed" and not result["status"]["mcp_configured"]
    remaining = jsonc_path.read_text(encoding="utf-8")
    assert external in remaining and set(ocx._parse_jsonc(remaining)["mcp"]["servers"]) == {"lightworker"}


def test_invalid_environment_preserves_original(config, jsonc_path):
    original = b'{"mcp":{"servers":{"lightworker":{"command":["lightworker","mcp"],"environment":"custom"}}}}'
    jsonc_path.write_bytes(original)
    with pytest.raises(ValueError, match="environment"):
        ocx.install_opencode_mcp(config)
    assert jsonc_path.read_bytes() == original
    assert not list(jsonc_path.parent.glob("*.bak"))


@pytest.mark.parametrize("outcome", ["complete", "wrong-settings", "failed"])
def test_validates_cli_output_in_temp_directory(config, monkeypatch, outcome):
    path = ocx.opencode_mcp_config_path()
    expected = ocx.opencode_mcp_snippet(config, lite=True)
    monkeypatch.setattr(ocx, "opencode_cli_path", lambda command=None: "fixture-opencode")
    monkeypatch.setattr(ocx, "_cli_version", lambda executable: None)
    drafts = []

    def write_draft(argv, *, env, **kwargs):
        draft = Path(env["OPENCODE_CONFIG_DIR"]) / "opencode.json"
        drafts.append(draft)
        assert draft.parent != path.parent and not path.exists()
        assert Path(env["OPENCODE_CONFIG"]) == Path(env["XDG_CONFIG_HOME"]) / "opencode" / draft.name == draft
        assert argv[argv.index("--") + 1:] == expected["mcp"]["servers"]["lightworker"]["command"]
        settings = {} if outcome == "complete" else {"theme": "sample"}
        draft.write_text("// CLI draft\n" + json.dumps({**expected, **settings}), encoding="utf-8")
        return subprocess.CompletedProcess(argv, 1 if outcome == "failed" else 0)

    monkeypatch.setattr(ocx.subprocess, "run", write_draft)
    result = ocx.install_opencode_mcp(config)
    assert result["action"] == "installed" and result["backup_path"] is None
    text = path.read_text(encoding="utf-8")
    assert ocx._parse_jsonc(text) == expected
    assert ("// CLI draft" in text) == (outcome == "complete")
    assert ocx.install_opencode_mcp(config, lite=False)["status"]["mcp_mode"] == "full"
    assert len(drafts) == 1 and not drafts[0].exists()


def test_concurrent_file_edit_is_preserved(config, jsonc_path, monkeypatch):
    jsonc_path.write_bytes(b'{"theme": "light"}')
    other_edit = b'{"theme": "dark"}\r\n'
    save = ocx._save_config

    def save_after_user_edit(path, original, updated):
        path.write_bytes(other_edit)
        return save(path, original, updated)

    monkeypatch.setattr(ocx, "_save_config", save_after_user_edit)
    with pytest.raises(ValueError, match="changed during the update"):
        ocx.install_opencode_mcp(config)
    assert jsonc_path.read_bytes() == other_edit
    assert not list(jsonc_path.parent.glob("*.bak"))


def test_failed_atomic_replace_keeps_original_and_exact_backup(config, jsonc_path, monkeypatch):
    original = b'// local settings\r\n{"theme": "light"}\r\n'
    jsonc_path.write_bytes(original)
    temporary_files = []

    def fail_replace(source, target):
        assert target == jsonc_path
        temporary_files.append(source)
        raise OSError("fixture write failure")

    monkeypatch.setattr(ocx.os, "replace", fail_replace)
    with pytest.raises(OSError, match="fixture write failure"):
        ocx.install_opencode_mcp(config)
    assert jsonc_path.read_bytes() == original
    backup, = jsonc_path.parent.glob("*.bak")
    assert backup.read_bytes() == original
    assert len(temporary_files) == 1 and not temporary_files[0].exists()


def test_install_switch_remove_preserves_config_and_launches_stdio(config):
    path = ocx.opencode_mcp_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    original = (
        b'{\r\n  // keep this note\r\n  "theme": "dark",\r\n'
        b'  "mcp": {"servers": {"other": {"type": "local", "command": ["echo"]}}}\r\n}\r\n'
    )
    path.write_bytes(original)
    installed = ocx.install_opencode_mcp(config)
    assert Path(installed["backup_path"]).read_bytes() == original
    assert installed["status"]["mcp_configured"] and installed["status"]["mcp_mode"] == "lite"
    text = path.read_text(encoding="utf-8")
    assert "// keep this note" in text and '"theme": "dark"' in text

    entry = _entry(path)
    assert entry["type"] == "local"
    assert Path(entry["cwd"]) == config.package_root.parent
    assert entry["environment"]["PYTHONPATH"] == str(config.package_root.parent)
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {
            "name": "run_open", "arguments": {"objective": "测试状态目录", "workspace": str(path.parent)},
        }},
    ]
    proc = subprocess.run(
        entry["command"], cwd=entry["cwd"],
        env={**os.environ, **entry["environment"]},
        input="".join(json.dumps({"jsonrpc": "2.0", **req}, ensure_ascii=False) + "\n" for req in requests),
        capture_output=True, text=True, encoding="utf8", timeout=30, check=True,
    )
    replies = {item["id"]: item["result"] for item in map(json.loads, proc.stdout.splitlines())}
    assert replies[1]["serverInfo"]["name"] == "lightworker-lite"
    assert {tool["name"] for tool in replies[2]["tools"]} == {tool["name"] for tool in LITE_TOOLS}
    assert not replies[3]["isError"]
    assert TaskStore(config.db_path).get_run(replies[3]["structuredContent"]["run_id"])["objective"] == "测试状态目录"

    assert ocx.install_opencode_mcp(config)["action"] == "unchanged"
    assert ocx.install_opencode_mcp(config, lite=False)["status"]["mcp_mode"] == "full"
    assert ocx.install_opencode_mcp(config, remove=True)["action"] == "removed"
    after = path.read_text(encoding="utf-8")
    assert "// keep this note" in after
    assert ocx._parse_jsonc(after)["mcp"]["servers"] == {"other": {"type": "local", "command": ["echo"]}}
    assert ocx.install_opencode_mcp(config, remove=True)["action"] == "not_present"


def test_jsonc_comments_survive_install_and_update(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(ocx, "opencode_cli_path", lambda command=None: None)
    config = Config(home=tmp_path / "state")
    path = tmp_path / "opencode.jsonc"
    path.write_text(
        '{\n  // pinned by the team\n  "mcp": {\n    "servers": {\n'
        '      "lightworker": {"type": "local", "command": ["python", "-m", "lightworker", "mcp", "--lite"]}\n'
        "    }\n  }\n}\n",
        encoding="utf-8",
    )
    assert ocx.opencode_mcp_config_path() == path
    result = ocx.install_opencode_mcp(config, lite=False)
    assert result["action"] == "installed"
    assert result["status"]["mcp_mode"] == "full"
    text = path.read_text(encoding="utf-8")
    assert "// pinned by the team" in text
    assert "--lite" not in _entry(path)["command"]
    assert ocx.install_opencode_mcp(config, lite=False)["action"] == "unchanged"


@pytest.mark.parametrize("original", [
    '{"mcp": "invalid"}',
    '{"mcp": null}',
    '{"mcp": {"servers": null}}',
    '{"theme": "light" "mcp": {}}',
    '{"zoom": 1 /* UI setting */ 2}',
    '{"mcp": {"servers": {,}}}',
    "[]",
    '{"mcp": {"servers": {"lightworker": {"url": "http://localhost:1234"}}}}',
    '{"mcp": {"servers": {"lightworker": {"command": ["other-tool", "mcp"]}}}}',
    '{"mcp": {"servers": {'
    '"a": {"command": ["python", "-m", "lightworker", "mcp"]}, '
    '"b": {"command": ["lightworker", "mcp"]}}}}',
])
def test_refuses_to_overwrite_invalid_or_ambiguous_configs(config, original):
    path = ocx.opencode_mcp_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(original.encode())
    assert ocx.opencode_status(config)["config_error"]
    for remove in (True, False):
        with pytest.raises(ValueError):
            ocx.install_opencode_mcp(config, remove=remove)
    assert path.read_bytes() == original.encode()


def test_empty_or_missing_file_is_created(config):
    path = ocx.opencode_mcp_config_path()
    assert not path.exists()
    assert ocx.install_opencode_mcp(config)["action"] == "installed"
    assert ocx.opencode_status(config)["mcp_configured"]
    assert json.loads(path.read_text(encoding="utf-8"))["mcp"]["servers"]["lightworker"]["type"] == "local"


def test_cli_snippet_and_install_share_home_and_explicit_config(config, capsys):
    explicit = config.home.parent / "custom config.toml"
    explicit.write_text('[runner]\nmax_concurrency = 2\n', encoding="utf8")
    base = ["--home", str(config.home), "--config", str(explicit)]
    assert main([*base, "mcp-config", "--format", "opencode", "--lite"]) == 0
    expected = json.loads(capsys.readouterr().out)
    assert main([*base, "mcp-install", "--target", "opencode"]) == 0
    assert json.loads(capsys.readouterr().out)["action"] == "installed"
    entry = _entry(ocx.opencode_mcp_config_path())
    assert entry == expected["mcp"]["servers"]["lightworker"]
    args = entry["command"]
    assert Path(args[args.index("--config") + 1]) == explicit
    assert Path(args[args.index("--home") + 1]) == config.home
    assert main([*base, "mcp-install", "--target", "opencode", "--remove"]) == 0
    assert json.loads(capsys.readouterr().out)["action"] == "removed"


def test_web_registration_requires_token_validates_options_and_invalidates_cache(config):
    config.ensure_dirs()
    service = LightWorkerService(config, TaskStore(config.db_path), None)
    server = create_http_server("127.0.0.1", 0, service, "local-test", config.package_root / "web")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/api/integrations/opencode/mcp"
    client = build_opener(ProxyHandler({}))

    def post(body, token):
        request = Request(url, data=json.dumps(body).encode(), headers={"X-LightWorker-Token": token})
        with client.open(request, timeout=3) as response:
            return json.load(response)

    try:
        for token, body, code in [("", {}, 403), ("local-test", {"remove": "false"}, 400)]:
            with pytest.raises(HTTPError) as error:
                post(body, token)
            assert error.value.code == code
        assert not ocx.opencode_mcp_config_path().exists()
        service.auth_cache._payload = {"old": True}
        assert post({"lite": False}, "local-test")["status"]["mcp_mode"] == "full"
        assert service.auth_cache._payload is None
        assert post({"remove": True}, "local-test")["action"] == "removed"
        icon = config.package_root / "web" / "opencode-icon.svg"
        assert icon.is_file() and b"opencode" in icon.read_bytes()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_sqlite_auth_probe_reports_login_without_reading_tokens(tmp_path, monkeypatch):
    import sqlite3

    from lightworker import auth

    data = tmp_path / "data"
    db = data / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "create table credential "
            "(integration_id text, label text, value text, active integer)"
        )
        conn.execute(
            "insert into credential values ('opencode', 'Default', 'SECRET-TOKEN-VALUE', 1)"
        )
        conn.execute("create table account (email text)")
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("OPENCODE_DATA_DIR", "")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "missing-local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "missing-appdata"))
    state = auth._probe_opencode_auth()
    assert state["state"] == "logged_in" and state["logged_in"]
    assert state["account"] == "Default"
    assert "SECRET-TOKEN-VALUE" not in json.dumps(state)


def test_sqlite_auth_probe_returns_unknown_when_no_credentials(tmp_path, monkeypatch):
    import sqlite3

    from lightworker import auth

    data = tmp_path / "data"
    db = data / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as conn:
        conn.execute("create table credential (integration_id text, label text, active integer)")
        conn.execute("create table account (email text)")
    auth_file = tmp_path / "home" / ".local" / "share" / "opencode" / "auth.json"
    auth_file.parent.mkdir(parents=True)
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("OPENCODE_DATA_DIR", "")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "missing-local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "missing-appdata"))
    assert auth._probe_opencode_auth()["state"] == "unknown"

    auth_file.write_text('{"opencode": {"access": "SECRET"}}', encoding="utf-8")
    state = auth._probe_opencode_auth()
    assert state["state"] == "logged_in" and state["account"] == "opencode"
