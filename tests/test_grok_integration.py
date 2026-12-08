import json
import tomllib
from pathlib import Path

from lightworker.config import Config
from lightworker.grok_integration import (
    find_grok_cli_path,
    grok_auth_status,
    grok_mcp_config_path,
    install_grok_mcp,
)


def test_install_switch_remove_preserves_unrelated_toml(tmp_path, monkeypatch):
    monkeypatch.setenv("GROK_HOME", str(tmp_path / "grok home"))
    monkeypatch.setattr("lightworker.grok_integration.find_grok_cli_path", lambda command=None: None)
    monkeypatch.setattr("lightworker.grok_integration._cli_version", lambda executable: None)
    cfg = Config(home=tmp_path / "state")
    path = grok_mcp_config_path()
    path.parent.mkdir()
    original = b'# custom\r\n[mcp_servers.other]\r\ncommand = "other"\r\n'
    path.write_bytes(original)

    installed = install_grok_mcp(cfg)
    assert installed["status"]["mcp_configured"] is True
    assert installed["status"]["mcp_mode"] == "lite"
    servers = tomllib.loads(path.read_text(encoding="utf-8"))["mcp_servers"]
    assert servers["other"]["command"] == "other"
    assert "--lite" in servers["lightworker"]["args"]

    assert install_grok_mcp(cfg)["action"] == "unchanged"
    assert install_grok_mcp(cfg, lite=False)["status"]["mcp_mode"] == "full"
    assert install_grok_mcp(cfg, remove=True)["action"] == "removed"
    assert path.read_bytes() == original
    assert install_grok_mcp(cfg, remove=True)["action"] == "not_present"


def test_home_bin_grok_is_found_without_path(tmp_path, monkeypatch):
    home = tmp_path / "grok"
    bindir = home / "bin"
    bindir.mkdir(parents=True)
    executable = bindir / ("grok.exe" if __import__("os").name == "nt" else "grok")
    executable.write_bytes(b"")
    monkeypatch.setenv("GROK_HOME", str(home))
    monkeypatch.setattr("lightworker.grok_integration.resolve_executable", lambda name: None)
    assert find_grok_cli_path("grok") == str(executable)


def test_auth_status_reports_email_and_hides_tokens(tmp_path, monkeypatch):
    home = tmp_path / "grok"
    home.mkdir()
    (home / "auth.json").write_text(
        json.dumps({"access_token": "secret-token-value", "email": "dev@example.com"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("GROK_HOME", str(home))
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    status = grok_auth_status()
    assert status["logged_in"] is True
    assert status["account"] == "dev@example.com"
    assert "secret-token-value" not in json.dumps(status)


def test_empty_auth_file_is_signed_out(tmp_path, monkeypatch):
    home = tmp_path / "grok"
    home.mkdir()
    (home / "auth.json").write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("GROK_HOME", str(home))
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    status = grok_auth_status()
    assert status == {
        "state": "not_logged_in",
        "logged_in": False,
        "method": "Grok Build OAuth",
        "account": None,
        "needs_reauth": False,
    }
