"""Codex CLI discovery and user-scoped LightWorker stdio MCP registration."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from .config import Config, resolve_executable
from .instance_lock import InstanceLock
from .mcp_registration import is_lightworker_stdio


_CODEX_SERVER_NAME = re.compile(r"[A-Za-z0-9_-]+")


def codex_cli_path(command: str) -> str | None:
    executable = resolve_executable(command)
    if executable or command != "codex":
        return executable
    # A desktop-launched Web console may have a shorter PATH than the shell.
    home = Path.home()
    if sys.platform == "win32":
        roaming = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        candidates = [
            roaming / "npm/codex.cmd",
            home / ".local/bin/codex.exe",
            local / "Microsoft/WindowsApps/codex.exe",
        ]
    else:
        candidates = [home / ".local/bin/codex", Path("/usr/local/bin/codex")]
        if sys.platform == "darwin":
            candidates.extend([
                Path("/opt/homebrew/bin/codex"),
                Path("/Applications/Codex.app/Contents/Resources/codex"),
                home / "Applications/Codex.app/Contents/Resources/codex",
            ])
    return next((str(p) for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)


def codex_command_prefix(command: str) -> list[str] | None:
    executable = codex_cli_path(command)
    if not executable:
        return None
    path = Path(executable)
    if sys.platform == "win32" and path.suffix.lower() == ".cmd":
        script = path.parent / "node_modules/@openai/codex/bin/codex.js"
        node = path.parent / "node.exe"
        node_command = str(node) if node.is_file() else resolve_executable("node")
        if script.is_file() and node_command:
            return [node_command, str(script)]
    return [executable]


def _cli_version(executable: str | None) -> str | None:
    prefix = codex_command_prefix(executable) if executable else None
    if not prefix:
        return None
    try:
        result = subprocess.run(
            [*prefix, "--version"], capture_output=True, timeout=3.5, check=False,
            text=True, encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    # Do not surface arbitrary startup diagnostics in the console.
    match = re.search(r"(?im)^(?:codex(?:-cli)?\s+)?v?\d+\.\d+[\w.+-]*", result.stdout or result.stderr)
    return match.group() if result.returncode == 0 and match else None


def codex_mcp_config_path() -> Path:
    override = os.environ.get("CODEX_HOME")
    home = Path(override).expanduser() if override else Path.home() / ".codex"
    return home / "config.toml"


def _server_entry(cfg: Config, lite: bool) -> dict[str, Any]:
    # Force UTF-8 on Windows even when Codex starts Python with redirected pipes.
    args = ["-X", "utf8", "-m", "lightworker", "--home", str(cfg.home)]
    if cfg.explicit_config_path:
        args.extend(["--config", str(cfg.explicit_config_path)])
    args.append("mcp")
    if lite:
        args.append("--lite")
    return {
        "command": sys.executable,
        "args": args,
        "cwd": str(cfg.package_root.parent),
        "startup_timeout_sec": 15,
        "tool_timeout_sec": 60,
        "default_tools_approval_mode": "writes",
    }


def _assignment(key: str, value: Any) -> str:
    # Basic TOML strings and arrays of strings accept JSON quoting.
    return f"{key} = {json.dumps(value, ensure_ascii=False)}\n"


def codex_mcp_snippet(cfg: Config, *, lite: bool, name: str = "lightworker") -> str:
    entry = _server_entry(cfg, lite)
    return f"[mcp_servers.{name}]\n" + "".join(_assignment(k, v) for k, v in entry.items())


def _read_config(path: Path) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return b"", {}
    try:
        config = tomllib.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError("Invalid Codex config.toml. Check its UTF-8 encoding and TOML syntax.") from exc
    if not isinstance(config.get("mcp_servers", {}), dict):
        raise ValueError("Codex mcp_servers must be a TOML table.")
    return raw, config


def _registration(servers: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    names = [name for name, entry in servers.items() if is_lightworker_stdio(entry)]
    if len(names) > 1:
        raise ValueError("Multiple LightWorker entries in Codex config.toml. Keep one before updating.")
    if not names:
        if "lightworker" in servers:
            raise ValueError("Codex MCP name lightworker is used by a different command.")
        return "lightworker", None
    name = names[0]
    if not _CODEX_SERVER_NAME.fullmatch(name):
        raise ValueError("LightWorker needs a Codex MCP name containing only letters, digits, hyphens or underscores.")
    return name, servers[name]


def codex_worker_overrides() -> list[str]:
    """Disable only registered LightWorker servers in child Codex sessions."""
    try:
        _, config = _read_config(codex_mcp_config_path())
    except (OSError, ValueError):
        return []  # Codex reports its own config errors at startup.
    servers = config.get("mcp_servers", {})
    args = []
    for name, entry in servers.items():
        if _CODEX_SERVER_NAME.fullmatch(name) and is_lightworker_stdio(entry) and entry.get("enabled", True):
            args.extend(["--config", f"mcp_servers.{name}.enabled=false"])
    return args


def codex_status(cfg: Config, *, mcp_config_override: Path | None = None) -> dict[str, Any]:
    path = mcp_config_override or codex_mcp_config_path()
    cli_path = codex_cli_path(cfg.codex_command)
    name = None
    entry = None
    error = None
    servers: dict[str, Any] = {}
    try:
        _, config = _read_config(path)
        servers = config.get("mcp_servers", {})
        name, entry = _registration(servers)
    except ValueError as exc:
        error = str(exc)
    except OSError:
        error = "Cannot read Codex config.toml."
    mode = None
    if entry:
        mode = "lite" if "--lite" in entry["args"] else "full"
    return {
        "installed": bool(cli_path or path.is_file()),
        "available": bool(cli_path),
        "cli_path": cli_path,
        "cli_version": _cli_version(cli_path),
        "mcp_config_path": str(path),
        "mcp_configured": bool(entry),
        "mcp_enabled": bool(entry and entry.get("enabled", True)),
        "mcp_mode": mode,
        "mcp_name": name if entry else None,
        "mcp_server_count": len(servers),
        "config_error": error,
    }


def _update_assignments(body: str, changes: dict[str, Any]) -> str:
    """Replace whole assignments, including multi-line args, retaining other settings."""
    lines = []
    pending = ""
    for line in body.splitlines(keepends=True):
        pending += line
        try:
            fields = tomllib.loads(pending)
        except tomllib.TOMLDecodeError:
            continue  # The current string, array or inline table continues.
        key = next(iter(fields), None)
        if key in changes:
            lines.append(_assignment(key, changes.pop(key)))
        else:
            lines.append(pending)
        pending = ""
    if pending:
        raise ValueError("Cannot safely edit the LightWorker MCP table in Codex config.toml.")
    if changes:
        lines.insert(0, "".join(_assignment(k, v) for k, v in changes.items()))
    return "".join(lines)


def _edit_tables(text: str, name: str, changes: dict[str, Any] | None) -> str:
    """Edit only an existing named table. The caller verifies the entire parsed result."""
    header = re.compile(r"(?m)^[ \t]*\[.+\][ \t]*(?:#.*)?\r?$")
    server = re.compile(
        rf"""^\s*\[\s*["']?mcp_servers["']?\s*\.\s*["']?{re.escape(name)}["']?\s*([.\]])"""
    )
    matches = list(header.finditer(text))
    for i in reversed(range(len(matches))):
        current = matches[i]
        target = server.match(current.group())
        if not target:
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        if changes is None:
            # Comments immediately before the next section often describe that section.
            trailing = re.search(r"(?:^[ \t]*(?:#[^\n]*)?\n)+\Z", text[current.end() + 1:end], re.M)
            if trailing:
                end = current.end() + 1 + trailing.start()
            text = text[:current.start()] + text[end:]
        elif target[1] == "]":
            body_start = current.end() + 1
            body = _update_assignments(text[body_start:end], changes)
            text = text[:body_start] + body + text[end:]
    return text


def _render_config(raw: bytes, config: dict[str, Any], cfg: Config, lite: bool, remove: bool) -> bytes:
    """Keep all unrelated TOML, including comments and server-specific tool policies."""
    servers = config.setdefault("mcp_servers", {})
    name, old = _registration(servers)
    text = raw.decode("utf-8-sig")
    crlf = "\r\n" in text
    if crlf:
        text = text.replace("\r\n", "\n")
    if remove:
        if old is None:
            return raw
        del servers[name]
        text = _edit_tables(text, name, None)
    elif old is None:
        servers[name] = _server_entry(cfg, lite)
        separator = "" if not text or text.endswith("\n") else "\n"
        text += separator + codex_mcp_snippet(cfg, lite=lite, name=name)
    else:
        defaults = _server_entry(cfg, lite)
        changes = {
            key: value for key, value in defaults.items()
            if key not in old or (key in {"command", "args", "cwd"} and old[key] != value)
        }
        if old.get("enabled") is False:
            changes["enabled"] = True
        if not changes:
            return raw
        old.update(changes)
        text = _edit_tables(text, name, changes)

    # A table-looking line in a TOML string or an unsupported dotted/inline
    # representation must never lead to a partial or unrelated edit.
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError("Cannot safely edit the LightWorker MCP table in Codex config.toml.") from exc
    parsed.setdefault("mcp_servers", {})
    if parsed != config:
        raise ValueError("Cannot safely edit Codex config.toml. Use a separate [mcp_servers.lightworker] table.")
    if crlf:
        text = text.replace("\n", "\r\n")
    return text.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")


def _save_config(path: Path, original: bytes, updated: bytes) -> str | None:
    backup = None
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temp_path = Path(output.name)
        try:
            output.write(updated)
            output.flush()
            os.fsync(output.fileno())
        except OSError:
            output.close()
            temp_path.unlink(missing_ok=True)
            raise
    try:
        if (path.read_bytes() if path.exists() else b"") != original:
            raise ValueError("Codex config.toml changed during the update. Refresh and retry.")
        if original:
            with tempfile.NamedTemporaryFile(
                dir=path.parent, prefix="config.toml.lightworker-", suffix=".bak", delete=False
            ) as copy:
                copy.write(original)
                backup = copy.name
        os.replace(temp_path, path)
        return backup
    finally:
        temp_path.unlink(missing_ok=True)


def install_codex_mcp(
    cfg: Config,
    *,
    lite: bool = True,
    remove: bool = False,
    mcp_config_override: Path | None = None,
) -> dict[str, Any]:
    path = (mcp_config_override or codex_mcp_config_path()).resolve()
    lock = InstanceLock(path.with_name(".lightworker-mcp.lock"))
    if not lock.acquire():
        raise ValueError("Another LightWorker process is updating Codex. Refresh and retry.")
    try:
        raw, config = _read_config(path)
        updated = _render_config(raw, config, cfg, lite, remove)
        backup = None
        if updated != raw:
            backup = _save_config(path, raw, updated)
            action = "removed" if remove else "installed"
        else:
            action = "not_present" if remove else "unchanged"
    finally:
        lock.release()
    return {
        "action": action,
        "mode": "lite" if lite else "full",
        "mcp_config_path": str(path),
        "backup_path": backup,
        "status": codex_status(cfg, mcp_config_override=path),
    }
