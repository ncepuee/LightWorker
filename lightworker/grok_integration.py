"""Grok Build discovery and user-scoped LightWorker stdio MCP registration.

Grok Build is the Cursor agent on this toolchain. Its config lives in
``~/.grok/config.toml`` and uses the same ``[mcp_servers.<name>]`` tables as Codex.
LightWorker never reads credential values out of ``auth.json``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from .codex_integration import _read_config, _registration, install_codex_mcp
from .config import Config, resolve_executable


_LABEL_KEYS = frozenset({"email", "account", "label", "user", "username"})
_SECRET_KEYS = frozenset({
    "access_token",
    "refresh_token",
    "id_token",
    "token",
    "secret",
    "api_key",
    "password",
    "authorization",
})


def grok_home() -> Path:
    override = os.environ.get("GROK_HOME")
    return Path(override).expanduser() if override else Path.home() / ".grok"


def grok_mcp_config_path() -> Path:
    return grok_home() / "config.toml"


def _home_bin_candidates(name: str) -> list[Path]:
    bindir = grok_home() / "bin"
    if sys.platform == "win32":
        return [bindir / f"{name}.exe", bindir / f"{name}.cmd", bindir / name]
    return [bindir / name]


def _cli_version(executable: str | None) -> str | None:
    if not executable:
        return None
    try:
        result = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            timeout=3.5,
            check=False,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = f"{result.stdout or ''}\n{result.stderr or ''}"
    match = re.search(r"(?i)\bgrok\s+v?\d+\.\d+[\w.+-]*", text)
    if result.returncode == 0 and match:
        return match.group(0)
    return None


def _accepted_grok_binary(path: str) -> bool:
    file = Path(path)
    if file.stem.lower() == "grok" or ".grok" in {part.lower() for part in file.parts}:
        return True
    version = _cli_version(path)
    return bool(version and "grok" in version.lower())


def find_grok_cli_path(command: str | None = None) -> str | None:
    """Resolve the Grok Build CLI, including ``~/.grok/bin`` when PATH is short."""
    names: list[str] = []
    for name in (command, "grok", "agent"):
        if name and name not in names:
            names.append(name)
    for name in names:
        resolved = resolve_executable(name)
        if resolved and _accepted_grok_binary(resolved):
            return resolved
        for candidate in _home_bin_candidates(name):
            if candidate.is_file() and _accepted_grok_binary(str(candidate)):
                return str(candidate)
    return None


def grok_command_prefix(command: str | None = None) -> list[str] | None:
    path = find_grok_cli_path(command)
    return [path] if path else None


def _public_error(exc: ValueError) -> str:
    return str(exc).replace("Codex", "Grok Build")


def grok_status(cfg: Config, *, mcp_config_override: Path | None = None) -> dict[str, Any]:
    path = mcp_config_override or grok_mcp_config_path()
    cli_path = find_grok_cli_path()
    name = None
    entry = None
    error = None
    servers: dict[str, Any] = {}
    try:
        _, config = _read_config(path)
        servers = config.get("mcp_servers", {})
        name, entry = _registration(servers)
    except ValueError as exc:
        error = _public_error(exc)
    except OSError:
        error = "Cannot read Grok Build config.toml."
    mode = None
    if entry:
        mode = "lite" if "--lite" in entry.get("args", []) else "full"
    return {
        "installed": bool(cli_path or path.is_file() or grok_home().is_dir()),
        "available": bool(cli_path),
        "cli_path": cli_path,
        "cli_version": _cli_version(cli_path),
        "mcp_config_path": str(path),
        "mcp_configured": bool(entry),
        "mcp_enabled": bool(entry and entry.get("enabled", True)),
        "mcp_mode": mode,
        "mcp_name": name if entry else None,
        "mcp_server_count": len(servers) if isinstance(servers, dict) else 0,
        "config_error": error,
    }


def install_grok_mcp(
    cfg: Config,
    *,
    lite: bool = True,
    remove: bool = False,
    mcp_config_override: Path | None = None,
) -> dict[str, Any]:
    path = (mcp_config_override or grok_mcp_config_path()).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = install_codex_mcp(cfg, lite=lite, remove=remove, mcp_config_override=path)
    except ValueError as exc:
        raise ValueError(_public_error(exc)) from exc
    return {
        **result,
        "mcp_config_path": str(path),
        "status": grok_status(cfg, mcp_config_override=path),
    }


def _auth_facts(value: Any) -> tuple[bool, str | None]:
    """Return whether a credential exists and a non-secret account label."""
    found_secret = False
    label: str | None = None

    def walk(node: Any) -> None:
        nonlocal found_secret, label
        if isinstance(node, dict):
            for key, item in node.items():
                lowered = str(key).lower()
                if lowered in _SECRET_KEYS:
                    if isinstance(item, str) and item.strip():
                        found_secret = True
                    continue
                if (
                    label is None
                    and lowered in _LABEL_KEYS
                    and isinstance(item, str)
                ):
                    text = item.strip()
                    if text and "@" in text and " " not in text and len(text) <= 128:
                        label = text
                walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(value)
    return found_secret or label is not None, label


def grok_auth_status() -> dict[str, Any]:
    """Inspect Grok Build sign-in without returning tokens or API keys."""
    path = grok_home() / "auth.json"
    logged_in = False
    account = None
    if path.is_file():
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            parsed = None
        if parsed is not None:
            logged_in, account = _auth_facts(parsed)
    if logged_in:
        return {
            "state": "logged_in",
            "logged_in": True,
            "method": "Grok Build OAuth",
            "account": account,
            "needs_reauth": False,
        }
    if os.environ.get("XAI_API_KEY"):
        return {
            "state": "api_key",
            "logged_in": True,
            "method": "api_key_env",
            "account": "XAI_API_KEY",
            "needs_reauth": False,
        }
    return {
        "state": "not_logged_in",
        "logged_in": False,
        "method": "Grok Build OAuth",
        "account": None,
        "needs_reauth": False,
    }
