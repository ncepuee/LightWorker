"""Claude Code discovery, local login status and user-scoped MCP registration.

Claude Code keeps user-scoped MCP servers in the top-level ``mcpServers`` of
``~/.claude.json`` (``$CLAUDE_CONFIG_DIR/.claude.json`` when that variable is
set). A running Claude Code session rewrites that file continuously, so
LightWorker never edits it directly: registration goes through the official
``claude mcp add-json/remove --scope user`` commands and the file is only read
to report status. Credential values and MCP ``env`` values are never exposed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .config import Config, resolve_executable
from .instance_lock import InstanceLock
from .mcp_registration import is_lightworker_stdio


DEFAULT_MCP_NAME = "lightworker"
CLAUDE_COMMAND = "claude"
_VERSION_RE = re.compile(r"\b(\d+\.\d+\.\d+(?:[\w.+-]*))\b")
_NPM_PACKAGE = Path("node_modules") / "@anthropic-ai" / "claude-code"
# Variables that bind a process to a *parent* Claude Code session (desktop
# host, SDK host, messaging socket). A child CLI is a fresh top-level session,
# so inheriting them would either leak host tokens or change CLI behaviour
# (``CLAUDE_CODE_SIMPLE`` forces --bare, which ignores OAuth logins).
PARENT_SESSION_EXACT = frozenset({
    "CLAUDECODE",
    "CLAUDE_PID",
    "CLAUDE_EFFORT",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_SESSION_ATTENDED",
    "CLAUDE_CODE_SIMPLE",
    "CLAUDE_CODE_SAFE_MODE",
    "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_USER_EMAIL",
    "CLAUDE_CODE_ACCOUNT_UUID",
    "CLAUDE_CODE_ORGANIZATION_UUID",
    "CLAUDE_CODE_STARTUP_FAILURE_RESULTS",
    "CLAUDE_CODE_TERMINAL_MCP_TOOLS",
})
PARENT_SESSION_PREFIXES = (
    "CLAUDE_CODE_HOST_",
    "CLAUDE_CODE_CHILD_",
    "CLAUDE_CODE_MESSAGING_",
    "CLAUDE_CODE_SDK_",
    "CLAUDE_CODE_DESKTOP_",
    "CLAUDE_CODE_EMIT_",
    "CLAUDE_AGENT_SDK_",
)
_AUTH_CACHE_TTL_SECONDS = 60.0
_AUTH_CACHE: dict[tuple[str, ...], tuple[float, dict[str, Any] | None]] = {}
_AUTH_CACHE_LOCK = threading.Lock()


def strip_parent_session(environment: dict[str, str]) -> dict[str, str]:
    """Drop variables that tie a child CLI to the Claude Code session hosting us."""
    return {
        key: value
        for key, value in environment.items()
        if key.upper() not in PARENT_SESSION_EXACT and not key.upper().startswith(PARENT_SESSION_PREFIXES)
    }


def claude_cli_environment() -> dict[str, str]:
    environment = strip_parent_session(dict(os.environ))
    environment.update({"NO_COLOR": "1", "PYTHONIOENCODING": "utf-8"})
    return environment


# -- discovery ---------------------------------------------------------------


def _shim_prefix(shim: Path) -> list[str] | None:
    """Resolve an npm ``claude.cmd`` shim to the native binary it launches.

    Launching the ``.cmd`` would route every argument (including the JSON
    Schema and MCP JSON) through ``cmd.exe`` quoting, so prefer the real
    executable shipped inside the npm package.
    """
    package = shim.parent / _NPM_PACKAGE
    for candidate in (package / "bin" / "claude.exe", shim.with_suffix(".exe")):
        if candidate.is_file():
            return [str(candidate)]
    script = package / "cli.js"
    if script.is_file():
        local_node = shim.parent / "node.exe"
        node = str(local_node) if local_node.is_file() else resolve_executable("node")
        if node and Path(node).suffix.lower() == ".exe":
            return [node, str(script)]
    return [str(shim)]


def claude_command_prefix(command: str | None = None) -> list[str] | None:
    """Argv prefix that launches Claude Code, or ``None`` when it is missing."""
    executable = resolve_executable(command or CLAUDE_COMMAND)
    if not executable:
        return None
    path = Path(executable)
    if sys.platform == "win32" and path.suffix.lower() in {".cmd", ".bat"}:
        return _shim_prefix(path)
    return [str(path)]


def claude_cli_path(command: str | None = None) -> str | None:
    return resolve_executable(command or CLAUDE_COMMAND)


def _run(prefix: list[str], args: list[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*prefix, *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        env=claude_cli_environment(),
    )


def _cli_version(prefix: list[str] | None) -> str | None:
    if not prefix:
        return None
    try:
        result = _run(prefix, ["--version"], timeout=6.0)
    except (OSError, subprocess.SubprocessError):
        return None
    candidates = _VERSION_RE.findall(result.stdout or "")
    return candidates[0] if result.returncode == 0 and candidates else None


# -- login -------------------------------------------------------------------


def _json_document(text: str) -> dict[str, Any] | None:
    text = text.strip()
    start = text.find("{")
    if start < 0:
        return None
    try:
        value = json.loads(text[start:])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def claude_auth_status(prefix: list[str] | None = None, *, use_cache: bool = True) -> dict[str, Any] | None:
    """Summarize ``claude auth status`` (never key material); ``None`` if unknown.

    The command exits 1 when logged out but still prints its JSON report, so
    the document is parsed regardless of the exit code.
    """
    prefix = prefix if prefix is not None else claude_command_prefix()
    if not prefix:
        return None
    key = tuple(prefix)
    now = time.monotonic()
    if use_cache:
        with _AUTH_CACHE_LOCK:
            cached = _AUTH_CACHE.get(key)
            if cached and now - cached[0] < _AUTH_CACHE_TTL_SECONDS:
                return cached[1]
    status: dict[str, Any] | None = None
    try:
        completed = _run(prefix, ["auth", "status"], timeout=10.0)
        document = _json_document(completed.stdout or "")
        if document is not None and "loggedIn" in document:
            status = {
                "logged_in": bool(document.get("loggedIn")),
                "auth_method": str(document.get("authMethod") or "none"),
                "api_provider": str(document.get("apiProvider") or "unknown"),
            }
    except (OSError, subprocess.SubprocessError):
        status = None
    with _AUTH_CACHE_LOCK:
        _AUTH_CACHE[key] = (now, status)
    return status


def clear_auth_cache() -> None:
    with _AUTH_CACHE_LOCK:
        _AUTH_CACHE.clear()


def claude_login_state(prefix: list[str] | None = None) -> dict[str, Any]:
    """Login card state in the shape ``auth.probe_auth_status`` reports."""
    status = claude_auth_status(prefix, use_cache=False)
    if status is not None:
        logged_in = bool(status["logged_in"])
        method = status["auth_method"]
        provider = status["api_provider"]
        if "oauth" in method.lower() or method.lower() in {"claude.ai", "claudeai"}:
            label = "Claude OAuth"
        elif method.lower() in {"none", ""}:
            label = "Anthropic OAuth"
        else:
            label = method
        return {
            "state": "logged_in" if logged_in else "not_logged_in",
            "logged_in": logged_in,
            "method": label,
            "account": (provider if provider != "unknown" else "Anthropic") if logged_in else None,
            "needs_reauth": False,
        }
    if os.environ.get("ANTHROPIC_API_KEY"):
        return {
            "state": "api_key",
            "logged_in": True,
            "method": "api_key_env",
            "account": "ANTHROPIC_API_KEY",
            "needs_reauth": False,
        }
    return {"state": "unknown", "logged_in": False, "method": "Anthropic OAuth", "account": None, "needs_reauth": False}


# -- MCP registration ----------------------------------------------------------


def claude_config_dir() -> Path:
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(override).expanduser() if override else Path.home() / ".claude"


def claude_mcp_config_path(override: Path | None = None) -> Path:
    if override is not None:
        return override
    directory = os.environ.get("CLAUDE_CONFIG_DIR")
    if directory:
        return Path(directory).expanduser() / ".claude.json"
    return Path.home() / ".claude.json"


def _read_servers(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}
    try:
        config = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Claude Code .claude.json is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(config, dict):
        raise ValueError("Claude Code .claude.json root must be a JSON object")
    servers = config.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError("Claude Code mcpServers must be a JSON object")
    return servers


def _registration(servers: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    names = [name for name, entry in servers.items() if is_lightworker_stdio(entry)]
    if DEFAULT_MCP_NAME in servers and DEFAULT_MCP_NAME not in names:
        raise ValueError("Claude Code MCP name lightworker is used by a different command.")
    if len(names) > 1:
        raise ValueError("Multiple LightWorker entries in Claude Code user MCP servers. Keep one before updating.")
    if not names:
        return DEFAULT_MCP_NAME, None
    return names[0], servers[names[0]]


def _entry_issue(entry: dict[str, Any]) -> str | None:
    """Explain why a registered entry cannot start (stale interpreter or path)."""
    command = entry.get("command")
    if isinstance(command, str) and (Path(command).is_absolute() and not Path(command).is_file()):
        return f"Python interpreter not found: {command}"
    env = entry.get("env")
    python_path = env.get("PYTHONPATH") if isinstance(env, dict) else None
    if isinstance(python_path, str) and python_path.strip():
        roots = [Path(part) for part in python_path.split(os.pathsep) if part.strip()]
        if roots and not any((root / "lightworker" / "__init__.py").is_file() for root in roots):
            return f"PYTHONPATH does not contain LightWorker: {python_path}"
    return None


def _server_entry(cfg: Config, lite: bool) -> dict[str, Any]:
    # Force UTF-8 on Windows even when Claude Code starts Python with redirected pipes.
    args = ["-X", "utf8", "-m", "lightworker", "--home", str(cfg.home)]
    if cfg.explicit_config_path:
        args.extend(["--config", str(cfg.explicit_config_path)])
    args.append("mcp")
    if lite:
        args.append("--lite")
    return {
        "type": "stdio",
        "command": sys.executable,
        "args": args,
        "env": {
            "LIGHTWORKER_HOME": str(cfg.home),
            "PYTHONPATH": str(cfg.package_root.parent),
            "PYTHONUTF8": "1",
        },
    }


def claude_mcp_snippet(cfg: Config, *, lite: bool, name: str = DEFAULT_MCP_NAME) -> dict[str, Any]:
    return {"mcpServers": {name: _server_entry(cfg, lite)}}


def claude_status(
    cfg: Config,
    *,
    mcp_config_override: Path | None = None,
    command: str | None = None,
) -> dict[str, Any]:
    path = claude_mcp_config_path(mcp_config_override)
    prefix = claude_command_prefix(command)
    name: str | None = None
    entry: dict[str, Any] | None = None
    error: str | None = None
    servers: dict[str, Any] = {}
    try:
        servers = _read_servers(path)
        name, entry = _registration(servers)
    except ValueError as exc:
        error = str(exc)
    except OSError:
        error = "Cannot read Claude Code .claude.json."
    mode = None
    if entry and isinstance(entry.get("args"), list):
        mode = "lite" if "--lite" in entry["args"] else "full"
    issue = _entry_issue(entry) if entry else None
    return {
        "installed": bool(prefix or path.is_file() or claude_config_dir().is_dir()),
        "available": bool(prefix),
        "cli_path": claude_cli_path(command),
        "cli_version": _cli_version(prefix),
        "mcp_config_path": str(path),
        "mcp_configured": bool(entry),
        "mcp_enabled": bool(entry) and issue is None,
        "mcp_mode": mode,
        "mcp_name": name if entry else None,
        "mcp_server_count": len(servers),
        "mcp_issue": issue,
        "config_error": error,
    }


def _comparable(entry: dict[str, Any] | None) -> dict[str, Any] | None:
    if entry is None:
        return None
    return {key: entry.get(key) for key in ("command", "args", "env")} | {"type": entry.get("type", "stdio")}


def _cli_failure(action: str, result: subprocess.CompletedProcess[str]) -> ValueError:
    detail = (result.stderr or result.stdout or "").strip().splitlines()
    tail = detail[-1][:300] if detail else f"exit code {result.returncode}"
    return ValueError(f"claude mcp {action} failed: {tail}")


def install_claude_mcp(
    cfg: Config,
    *,
    lite: bool = True,
    remove: bool = False,
    mcp_config_override: Path | None = None,
    command: str | None = None,
) -> dict[str, Any]:
    """Register or remove LightWorker as a user-scoped Claude Code MCP server."""
    path = claude_mcp_config_path(mcp_config_override)
    prefix = claude_command_prefix(command)
    if not prefix:
        raise ValueError("Claude Code CLI not found. Install Claude Code before registering the MCP server.")
    lock_dir = claude_config_dir()
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock = InstanceLock(lock_dir / ".lightworker-mcp.lock")
    if not lock.acquire():
        raise ValueError("Another LightWorker process is updating Claude Code. Refresh and retry.")
    try:
        name, old = _registration(_read_servers(path))
        desired = _server_entry(cfg, lite)
        if old is not None:
            old_env = old.get("env", {})
            if not isinstance(old_env, dict):
                raise ValueError("Claude Code MCP env must be a JSON object.")
            # Keep user-added variables; LightWorker owns the launch keys.
            desired["env"] = {**old_env, **desired["env"]}
        if remove:
            action = "removed" if old is not None else "not_present"
        elif _comparable(old) == _comparable(desired):
            action = "unchanged"
        else:
            action = "installed" if old is None else "updated"
        try:
            if action in {"removed", "updated"}:
                result = _run(prefix, ["mcp", "remove", "--scope", "user", name], timeout=30.0)
                if result.returncode != 0:
                    raise _cli_failure("remove", result)
            if action in {"installed", "updated"}:
                payload = json.dumps(desired, ensure_ascii=False, separators=(",", ":"))
                result = _run(prefix, ["mcp", "add-json", "--scope", "user", name, payload], timeout=30.0)
                if result.returncode != 0:
                    raise _cli_failure("add-json", result)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Claude Code did not finish updating its MCP configuration in time.") from exc
        return {
            "action": action,
            "mode": "lite" if lite else "full",
            "mcp_config_path": str(path),
            "backup_path": None,
            "status": claude_status(cfg, mcp_config_override=mcp_config_override, command=command),
        }
    finally:
        lock.release()
