import json
import subprocess
import threading
import tomllib
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from lightworker import auth, codex_integration as codex
from lightworker.cli import main
from lightworker.config import Config
from lightworker.mcp_server import LITE_TOOLS
from lightworker.service import LightWorkerService
from lightworker.store import TaskStore
from lightworker.web_server import create_http_server


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex home"))
    monkeypatch.setattr(codex, "codex_cli_path", lambda _: None)
    return Config(home=tmp_path / "state 中文")


def test_install_switch_remove_preserves_config_and_launches_stdio(config):
    path = codex.codex_mcp_config_path()
    path.parent.mkdir()
    original = b'# custom settings\r\n[mcp_servers.other]\r\ncommand = "other"\r\n'
    path.write_bytes(original)
    installed = codex.install_codex_mcp(config)
    assert Path(installed["backup_path"]).read_bytes() == original
    assert installed["status"]["mcp_configured"] and installed["status"]["mcp_mode"] == "lite"
    entry = tomllib.loads(path.read_text(encoding="utf8"))["mcp_servers"]["lightworker"]
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {
            "name": "run_open", "arguments": {"objective": "测试状态目录", "workspace": str(path.parent)},
        }},
    ]
    proc = subprocess.run(
        [entry["command"], *entry["args"]], cwd=entry["cwd"],
        input="".join(json.dumps({"jsonrpc": "2.0", **req}, ensure_ascii=False) + "\n" for req in requests),
        capture_output=True, text=True, encoding="utf8", timeout=20, check=True,
    )
    replies = {item["id"]: item["result"] for item in map(json.loads, proc.stdout.splitlines())}
    assert replies[1]["serverInfo"]["name"] == "lightworker-lite"
    assert {tool["name"] for tool in replies[2]["tools"]} == {tool["name"] for tool in LITE_TOOLS}
    assert not replies[3]["isError"]
    assert TaskStore(config.db_path).get_run(replies[3]["structuredContent"]["run_id"])["objective"] == "测试状态目录"
    assert codex.codex_worker_overrides() == ["--config", "mcp_servers.lightworker.enabled=false"]
    assert codex.install_codex_mcp(config)["action"] == "unchanged"
    assert codex.install_codex_mcp(config, lite=False)["status"]["mcp_mode"] == "full"
    assert codex.install_codex_mcp(config, remove=True)["action"] == "removed"
    assert path.read_bytes() == original
    assert not codex.codex_worker_overrides()
    assert codex.install_codex_mcp(config, remove=True)["action"] == "not_present"


@pytest.mark.parametrize("name", ["lightworker_lite", "research-coordinator"])
def test_existing_lite_alias_and_tool_policy_survive_update(config, name):
    path = codex.codex_mcp_config_path()
    path.parent.mkdir()
    path.write_text(
        f'# retain\n[mcp_servers."{name}"]\ncommand = "/old-venv/bin/python"\n'
        'args = [\n  "-m", "lightworker", "mcp", "--lite",\n]\n'
        'enabled = false\ndefault_tools_approval_mode = "prompt"\n'
        f'[mcp_servers.{name}.tools.worker_spawn]\napproval_mode = "prompt"\n'
        '# another server\n[mcp_servers.another]\ncommand = "another"\n', encoding="utf8",
    )
    initial = codex.codex_status(config)
    assert initial["mcp_configured"] and not initial["mcp_enabled"]
    assert not codex.codex_worker_overrides()
    res = codex.install_codex_mcp(config, lite=False)
    assert res["status"]["mcp_name"] == name
    assert res["status"]["mcp_enabled"]
    assert codex.codex_worker_overrides() == ["--config", f"mcp_servers.{name}.enabled=false"]
    servers = tomllib.loads(path.read_text(encoding="utf8"))["mcp_servers"]
    assert set(servers) == {name, "another"}
    assert servers[name]["default_tools_approval_mode"] == "prompt"
    assert servers[name]["tools"]["worker_spawn"]["approval_mode"] == "prompt"
    assert "--lite" not in servers[name]["args"]
    codex.install_codex_mcp(config, remove=True)
    assert "# another server" in path.read_text(encoding="utf8")
    assert tomllib.loads(path.read_text(encoding="utf8"))["mcp_servers"] == {"another": {"command": "another"}}


@pytest.mark.parametrize("original", [
    "[mcp_servers.lightworker\n",
    '[mcp_servers.lightworker]\ncommand = "some-other-program"\n',
    '[mcp_servers.lightworker]\ncommand = "some-other-program"\nargs = ["-m", "lightworker", "mcp"]\n',
    '[mcp_servers.lightworker]\ncommand = "python"\nargs = ["-m", "other", "-m", "lightworker", "mcp"]\n',
    '[mcp_servers.lightworker]\nurl = "http://localhost:1234"\n',
    'mcp_servers = "invalid"\n',
    '[mcp_servers.lightworker]\ncommand = "lightworker"\nargs = ["mcp"]\n'
    '[mcp_servers.lightworker_lite]\ncommand = "lightworker"\nargs = ["mcp", "--lite"]\n',
])
def test_refuses_to_overwrite_invalid_or_ambiguous_configs(config, original):
    path = codex.codex_mcp_config_path()
    path.parent.mkdir()
    path.write_bytes(original.encode())
    assert codex.codex_status(config)["config_error"]
    for remove in (True, False):
        with pytest.raises(ValueError):
            codex.install_codex_mcp(config, remove=remove)
    assert path.read_bytes() == original.encode()


def test_cli_snippet_and_install_share_home_and_explicit_config(config, capsys):
    path = config.home.parent / 'custom config.toml'
    path.write_text('[runner]\nmax_concurrency = 2\n', encoding="utf8")
    base = ["--home", str(config.home), "--config", str(path)]
    assert main([*base, "mcp-config", "--format", "codex", "--lite"]) == 0
    expected = tomllib.loads(capsys.readouterr().out)
    assert main([*base, "mcp-install", "--target", "codex"]) == 0
    assert json.loads(capsys.readouterr().out)["action"] == "installed"
    assert tomllib.loads(codex.codex_mcp_config_path().read_text(encoding="utf8")) == expected
    args = expected["mcp_servers"]["lightworker"]["args"]
    assert Path(args[args.index("--config") + 1]) == path
    assert Path(args[args.index("--home") + 1]) == config.home


@pytest.mark.parametrize(("code", "message", "state"), [
    (0, "Logged in using ChatGPT", "logged_in"),
    (0, "Logged in using an API key - private-fragment", "api_key"),
    (1, "Not logged in", "not_logged_in"),
    (124, "status unavailable", "unknown"),
])
def test_auth_uses_selected_local_cli_and_redacts_output(monkeypatch, code, message, state):
    monkeypatch.setattr(auth, "codex_command_prefix", lambda cmd: [cmd])
    def probe(argv, *, timeout):
        assert argv == ["custom-codex", "login", "status"]
        return code, "", message

    monkeypatch.setattr(auth, "_run_quick", probe)
    out = auth._probe_codex_auth("custom-codex")
    assert out["state"] == state
    assert "private-fragment" not in json.dumps(out)
    plan = auth.build_login_command("codex", cfg=Config(codex_command="custom-codex"), device=True)
    assert plan["argv"] == ["custom-codex", "login", "--device-auth"]


def test_web_registration_requires_token_validates_options_and_invalidates_cache(config):
    config.ensure_dirs()
    service = LightWorkerService(config, TaskStore(config.db_path), None)
    server = create_http_server("127.0.0.1", 0, service, "local-test", config.package_root / "web")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/api/integrations/codex/mcp"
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
        assert not codex.codex_mcp_config_path().exists()
        service.auth_cache._payload = {"old": True}
        assert post({"lite": False}, "local-test")["status"]["mcp_mode"] == "full"
        assert service.auth_cache._payload is None
        assert post({"remove": True}, "local-test")["action"] == "removed"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
