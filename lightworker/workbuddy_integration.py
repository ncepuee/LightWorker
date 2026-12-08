"""WorkBuddy discovery and user-scoped LightWorker stdio MCP registration.

WorkBuddy stores custom MCP servers in ``~/.workbuddy/mcp.json`` and ships a
headless CodeBuddy-compatible CLI inside its desktop installation. This module
only inspects non-secret paths / version metadata, never credential values,
and edits only the LightWorker entry in that JSON file.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path, PureWindowsPath
from string import ascii_uppercase
from typing import Any

from .config import Config, resolve_executable
from .instance_lock import InstanceLock


DEFAULT_MCP_NAME = "lightworker"
_CLI_NAMES = ("workbuddy", "codebuddy", "cbc")
_VERSION_RE = re.compile(r"\b(\d+\.\d+\.\d+(?:[\w.+-]*))\b")
_NODE_SHEBANG = re.compile(rb"^#!\s*(?:\S*/env\s+(?:-S\s+)?|(?:\S*/)?)node(?:js)?(?:\s|$)")


def workbuddy_config_dir() -> Path:
    override = os.environ.get("WORKBUDDY_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".workbuddy"


def workbuddy_mcp_config_path(override: Path | None = None) -> Path:
    if override is not None:
        return override
    return workbuddy_config_dir() / "mcp.json"


def _windows_fixed_drives() -> list[Path]:
    from ctypes import windll

    kernel = windll.kernel32
    mask = kernel.GetLogicalDrives()
    drives = []
    for index, letter in enumerate(ascii_uppercase):
        drive = f"{letter}:\\"
        if mask & (1 << index) and kernel.GetDriveTypeW(drive) == 3:  # DRIVE_FIXED
            drives.append(Path(drive))
    return drives


def _install_root(hint: Path) -> Path | None:
    path = hint.expanduser().absolute()
    if path.is_file():
        path = path.parent
    if path.suffix.lower() == ".app":
        path = path / "Contents" / "Resources"
    if not path.is_dir():
        return None
    for directory in (path, *path.parents):
        if directory.parent.name.lower() == "versions":
            return directory.parent.parent
        if directory.name == "Resources" and directory.parent.name == "Contents":
            return directory
        if (directory / "versions").is_dir() or (directory / "resources" / "app.asar.unpacked").is_dir():
            return directory
    if path.name.lower() == "resources":
        path = path.parent
    return path if (path / "WorkBuddy.exe").is_file() else None


def _is_desktop_exe(path: Path) -> bool:
    return path.name.lower() == "workbuddy.exe" and (
        (path.parent / "versions").is_dir()
        or (path.parent / "resources").is_dir()
        or path.parent.parent.name.lower() == "versions"
    )


def _install_roots() -> list[Path]:
    hints = [
        Path(value) for name in ("WORKBUDDY_RESOURCES_PATH", "WORKBUDDY_APP_PATH")
        if (value := os.environ.get(name))
    ]
    if sys.platform == "win32":
        desktop = resolve_executable("WorkBuddy.exe")
        if desktop and _is_desktop_exe(Path(desktop)):
            hints.append(Path(desktop))
        for name in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            if value := os.environ.get(name):
                hints.append(Path(value) / "WorkBuddy")
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        hints.append(local / "Programs" / "WorkBuddy")
        hints.extend(drive / "WorkBuddy" for drive in _windows_fixed_drives())
    else:
        hints.extend([
            Path.home() / ".local" / "share" / "workbuddy",
            Path("/Applications/WorkBuddy.app/Contents/Resources"),
        ])
    roots: list[Path] = []
    for hint in hints:
        try:
            root = _install_root(hint)
        except OSError:
            continue  # A volume can be locked or unavailable during discovery.
        if root is not None and root not in roots:
            roots.append(root)
    return roots


def workbuddy_app_path() -> str | None:
    """Best-effort WorkBuddy desktop executable / app bundle path."""
    direct = os.environ.get("WORKBUDDY_APP_PATH")
    if direct:
        path = Path(direct).expanduser()
        if path.is_file() or (path.suffix.lower() == ".app" and path.is_dir()):
            return str(path)
    for root in _install_roots():
        if root.name == "Resources" and root.parent.parent.suffix.lower() == ".app":
            return str(root.parent.parent)
        exe = root / "WorkBuddy.exe"
        if exe.is_file():
            return str(exe)
        app = root / "WorkBuddy.app"
        if app.exists():
            return str(app)
        for version in _version_dirs(root):
            if (version / "WorkBuddy.exe").is_file():
                return str(version / "WorkBuddy.exe")
    return None


def _version_dirs(root: Path) -> list[Path]:
    versions = root / "versions"
    if not versions.is_dir():
        return []

    def version_key(path: Path) -> tuple[tuple[int, ...], bool, str]:
        match = re.match(r"(\d+)\.(\d+)\.(\d+)", path.name)
        if not match:
            return (), False, path.name
        return tuple(map(int, match.groups())), match.end() == len(path.name), path.name

    entries = sorted((p for p in versions.iterdir() if p.is_dir()), key=version_key, reverse=True)
    for name in ("WORKBUDDY_RESOURCES_PATH", "WORKBUDDY_APP_PATH"):
        hint = os.environ.get(name)
        if hint:
            path = Path(hint).expanduser().absolute()
            if path.exists() and path.is_relative_to(versions):
                for version in entries:
                    if path.is_relative_to(version):
                        return [version, *(entry for entry in entries if entry != version)]
    return entries


def _app_version() -> str | None:
    env_version = os.environ.get("WORKBUDDY_APP_VERSION")
    if env_version and _VERSION_RE.search(env_version):
        return env_version
    roots = _install_roots()
    versions = _version_dirs(roots[0]) if roots else []
    return next((version.name for version in versions if _VERSION_RE.fullmatch(version.name)), None)


def _node_path() -> str | None:
    env_node = os.environ.get("CODEBUDDY_NODE_BIN")
    if env_node:
        node = Path(env_node).expanduser()
        if node.is_file() and (sys.platform != "win32" or node.suffix.lower() == ".exe"):
            return str(node)
    name = "node.exe" if sys.platform == "win32" else "node"
    extra = os.environ.get("WORKBUDDY_EXTRA_PATHS", "")
    for entry in extra.split(os.pathsep):
        if not entry:
            continue
        candidate = Path(entry) / name
        if candidate.is_file():
            return str(candidate)
    resolved = resolve_executable(name)
    if resolved and sys.platform == "win32" and Path(resolved).suffix.lower() != ".exe":
        return None
    return resolved


def _is_node_script(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            header = stream.readline(256).removeprefix(b"\xef\xbb\xbf")
    except OSError:
        return False
    if header.startswith(b"#!"):
        return bool(_NODE_SHEBANG.match(header))
    return path.suffix.lower() in {".js", ".cjs", ".mjs"} and b"\0" not in header


def _windows_shim_prefix(shim: Path) -> list[str] | None:
    """Find a CLI entry beside a known shim without interpreting batch commands."""
    if shim.stem.lower() not in _CLI_NAMES:
        return None
    native = shim.with_suffix(".exe")
    if native.is_file() and not _is_desktop_exe(native):
        return [str(native)]
    directory = shim.parent
    modules = directory.parent if directory.name == ".bin" else directory / "node_modules"
    scripts = [
        *(shim.with_suffix(ext) for ext in ("", ".js", ".cjs", ".mjs")),
        modules / "@tencent-ai/codebuddy-code/bin/codebuddy",
        modules / "@genie/agent-cli/bin/codebuddy",
    ]
    for script in scripts:
        if _is_node_script(script):
            local_node = directory / "node.exe"
            node = str(local_node) if local_node.is_file() else _node_path()
            return [node, str(script)] if node else None
    return None


def _prefix_for_executable(path: str) -> list[str] | None:
    candidate = Path(path)
    if not candidate.is_file():
        return None
    suffix = candidate.suffix.lower()
    if sys.platform == "win32":
        if suffix == ".exe":
            return None if _is_desktop_exe(candidate) else [str(candidate)]
        if suffix in {".cmd", ".bat"}:
            return _windows_shim_prefix(candidate)
    if _is_node_script(candidate):
        node = _node_path()
        return [node, str(candidate)] if node else None
    if sys.platform != "win32" and os.access(candidate, os.X_OK):
        return [str(candidate)]
    return None


def _cli_candidates(command: str | None) -> Iterator[Path]:
    for name in dict.fromkeys((command or _CLI_NAMES[0], *_CLI_NAMES)):
        executable = resolve_executable(name)
        if executable:
            yield Path(executable)
    for root in _install_roots():
        resources = [version / "resources" for version in _version_dirs(root)]
        flat = root if root.name == "Resources" and root.parent.name == "Contents" else root / "resources"
        explicit = os.environ.get("WORKBUDDY_RESOURCES_PATH")
        if explicit and Path(explicit).expanduser().absolute().is_relative_to(flat):
            resources.insert(0, flat)
        else:
            resources.append(flat)
        for resource_dir in resources:
            bin_dir = resource_dir / "app.asar.unpacked" / "cli" / "bin"
            if not bin_dir.is_dir():
                continue
            for name in _CLI_NAMES:
                for suffix in ("", ".cmd", ".exe"):
                    yield bin_dir / f"{name}{suffix}"


def workbuddy_cli_path(command: str | None = None) -> str | None:
    """Find a launchable headless CLI on PATH or in a desktop installation."""
    for candidate in _cli_candidates(command):
        if _prefix_for_executable(str(candidate)):
            return str(candidate)
    return None


def workbuddy_command_prefix(command: str | None = None) -> list[str] | None:
    path = workbuddy_cli_path(command)
    return _prefix_for_executable(path) if path else None


def _cli_version(prefix: list[str] | None) -> str | None:
    if not prefix:
        return None
    try:
        result = subprocess.run(
            [*prefix, "--version"],
            capture_output=True,
            timeout=4.0,
            check=False,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = f"{result.stdout or ''}\n{result.stderr or ''}"
    candidates = _VERSION_RE.findall(text)
    return candidates[0] if result.returncode == 0 and candidates else None


def _read_config(path: Path) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return b"", {}
    try:
        config = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"WorkBuddy mcp.json is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(config, dict):
        raise ValueError("WorkBuddy mcp.json root must be a JSON object")
    servers = config.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError("WorkBuddy mcpServers must be a JSON object")
    return raw, config


def _is_lightworker(entry: Any) -> bool:
    if not isinstance(entry, dict) or entry.get("type", "stdio") != "stdio" or "url" in entry:
        return False
    command = entry.get("command")
    args = entry.get("args")
    if not isinstance(command, str) or not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        return False
    executable = Path(command).name
    if sys.platform == "win32":
        executable = PureWindowsPath(command).name.lower().removesuffix(".exe")
    if executable != "lightworker":
        py_launcher = sys.platform == "win32" and executable == "py"
        if not (py_launcher or re.fullmatch(r"pythonw?(?:3(?:\.\d+)?)?", executable) or command == sys.executable):
            return False
        if py_launcher and args and re.fullmatch(r"-3(?:\.\d+)?", args[0]):
            args = args[1:]
        while args:
            if args[0] in {"-B", "-E", "-I", "-s", "-u", "-Xutf8"}:
                args = args[1:]
            elif args[:2] == ["-X", "utf8"]:
                args = args[2:]
            else:
                break
        if args[:2] != ["-m", "lightworker"]:
            return False
        args = args[2:]
    # Only global options may precede the actual subcommand.
    while args:
        option, equals, value = args[0].partition("=")
        if option not in {"--home", "--config"}:
            break
        if equals and value:
            args = args[1:]
        elif not equals and len(args) >= 2 and args[1] and not args[1].startswith("-"):
            args = args[2:]
        else:
            return False
    return args in (["mcp"], ["mcp", "--lite"])


def _registration(servers: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    names = [name for name, entry in servers.items() if _is_lightworker(entry)]
    if DEFAULT_MCP_NAME in servers and DEFAULT_MCP_NAME not in names:
        raise ValueError("WorkBuddy MCP name lightworker is used by a different command.")
    if len(names) > 1:
        raise ValueError("Multiple LightWorker entries in WorkBuddy mcp.json. Keep one before updating.")
    if not names:
        return DEFAULT_MCP_NAME, None
    return names[0], servers[names[0]]


def _entry_enabled(entry: dict[str, Any]) -> bool:
    if "enabled" in entry:
        return bool(entry["enabled"])
    return not bool(entry.get("disabled", False))


def _server_entry(cfg: Config, lite: bool) -> dict[str, Any]:
    # Force UTF-8 on Windows even when WorkBuddy starts Python with redirected pipes.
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
        # WorkBuddy gates new stdio servers behind a one-time Trust action.
        "disabled": False,
        "comment": "LightWorker MCP. Trust this server in WorkBuddy once after installation.",
    }


def workbuddy_mcp_snippet(cfg: Config, *, lite: bool, name: str = DEFAULT_MCP_NAME) -> dict[str, Any]:
    return {"mcpServers": {name: _server_entry(cfg, lite)}}


def workbuddy_status(
    cfg: Config,
    *,
    mcp_config_override: Path | None = None,
) -> dict[str, Any]:
    path = mcp_config_override or workbuddy_mcp_config_path()
    prefix = workbuddy_command_prefix()
    name: str | None = None
    entry: dict[str, Any] | None = None
    error: str | None = None
    servers: dict[str, Any] = {}
    try:
        _, config = _read_config(path)
        servers = config.get("mcpServers", {})
        name, entry = _registration(servers)
    except ValueError as exc:
        error = str(exc)
    except OSError:
        error = "Cannot read WorkBuddy mcp.json."
    mode = None
    if entry and isinstance(entry.get("args"), list):
        mode = "lite" if "--lite" in entry["args"] else "full"
    app = workbuddy_app_path()
    installed = bool(app or prefix or workbuddy_config_dir().is_dir())
    return {
        "installed": installed,
        "available": bool(prefix),
        "cli_path": workbuddy_cli_path(),
        "cli_version": _cli_version(prefix),
        "app_path": app,
        "app_version": _app_version(),
        "mcp_config_path": str(path),
        "mcp_configured": bool(entry),
        "mcp_enabled": bool(entry and _entry_enabled(entry)),
        "mcp_mode": mode,
        "mcp_name": name if entry else None,
        "mcp_server_count": len(servers),
        "config_error": error,
    }


def _save_config(path: Path, original: bytes, updated: bytes) -> str | None:
    backup: str | None = None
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
        current = path.read_bytes() if path.exists() else b""
        if current != original:
            raise ValueError("WorkBuddy mcp.json changed during the update. Refresh and retry.")
        if original:
            with tempfile.NamedTemporaryFile(
                dir=path.parent, prefix="mcp.json.lightworker-", suffix=".bak", delete=False
            ) as copy:
                copy.write(original)
                backup = copy.name
        os.replace(temp_path, path)
        return backup
    finally:
        temp_path.unlink(missing_ok=True)


def install_workbuddy_mcp(
    cfg: Config,
    *,
    lite: bool = True,
    remove: bool = False,
    mcp_config_override: Path | None = None,
) -> dict[str, Any]:
    """Safely register or remove LightWorker in WorkBuddy ``mcp.json``."""
    path = (mcp_config_override or workbuddy_mcp_config_path()).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = InstanceLock(path.with_name(".lightworker-mcp.lock"))
    if not lock.acquire():
        raise ValueError("Another LightWorker process is updating WorkBuddy. Refresh and retry.")
    try:
        original, config = _read_config(path)
        servers = config.setdefault("mcpServers", {})
        name, old = _registration(servers)
        desired = _server_entry(cfg, lite)
        if remove:
            if old is None:
                action = "not_present"
            else:
                servers.pop(name, None)
                action = "removed"
        else:
            # Keep user-tuned fields, but always make LightWorker callable/enabled.
            merged = {**(old or {}), **desired}
            env = (old or {}).get("env", {})
            if not isinstance(env, dict):
                raise ValueError("WorkBuddy MCP env must be a JSON object.")
            merged["env"] = {**env, **desired["env"]}
            merged.pop("enabled", None)
            if old == merged:
                action = "unchanged"
            else:
                servers[name] = merged
                action = "installed" if old is None else "updated"
        updated = original
        if remove and action == "removed":
            updated = json.dumps(config, ensure_ascii=False, indent=2).encode("utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8") + b"\n"
        elif not remove and action in {"installed", "updated"}:
            updated = json.dumps(config, ensure_ascii=False, indent=2).encode("utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8") + b"\n"
        backup = _save_config(path, original, updated) if updated != original else None
        return {
            "action": action,
            "mode": "lite" if lite else "full",
            "mcp_config_path": str(path),
            "backup_path": backup,
            "status": workbuddy_status(cfg, mcp_config_override=path),
        }
    finally:
        lock.release()
