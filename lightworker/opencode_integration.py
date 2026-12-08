"""OpenCode CLI discovery and user-scoped LightWorker stdio MCP registration.

OpenCode keeps machine-wide settings in ``~/.config/opencode/opencode.json``
(or ``opencode.jsonc`` when that is the only file present). The CLI can generate
a fresh registration in a temporary directory. Existing files receive targeted
JSONC edits so user settings and comments survive. LightWorker never reads
credential values out of ``auth.json``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .config import Config, resolve_executable
from .instance_lock import InstanceLock


DEFAULT_MCP_NAME = "lightworker"
_MCP_FILENAMES = ("opencode.json", "opencode.jsonc")
_LINE_END = re.compile(r"[\r\n]")


def opencode_cli_path(command: str | None = None) -> str | None:
    """Resolve the OpenCode CLI, including npm shims a desktop launch may miss."""
    name = command or "opencode"
    executable = resolve_executable(name)
    if executable or (command and command != "opencode"):
        return executable
    # A desktop-launched Web console may have a shorter PATH than the shell.
    home = Path.home()
    if sys.platform == "win32":
        roaming = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        candidates = [
            roaming / "npm/opencode.cmd",
            home / ".local/bin/opencode.exe",
            local / "Microsoft/WindowsApps/opencode.exe",
        ]
    else:
        candidates = [home / ".local/bin/opencode", Path("/usr/local/bin/opencode")]
        if sys.platform == "darwin":
            candidates.append(Path("/opt/homebrew/bin/opencode"))
    return next((str(p) for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)


def _command_prefix_for(executable: str) -> list[str] | None:
    path = Path(executable)
    if sys.platform == "win32" and path.suffix.lower() == ".cmd":
        root = path.parent
        binary = root / "node_modules/@opencode/cli/bin/opencode.exe"
        if binary.is_file():
            return [str(binary)]
        script = root / "node_modules/@opencode/cli/bin/opencode.js"
        node = root / "node.exe"
        node_command = str(node) if node.is_file() else resolve_executable("node")
        if script.is_file() and node_command:
            return [node_command, str(script)]
    return [executable]


def opencode_command_prefix(command: str | None = None) -> list[str] | None:
    executable = opencode_cli_path(command)
    return _command_prefix_for(executable) if executable else None


def _cli_version(executable: str | None) -> str | None:
    if not executable:
        return None
    prefix = _command_prefix_for(executable)
    try:
        result = subprocess.run(
            [*prefix, "--version"], capture_output=True, timeout=3.5, check=False,
            text=True, encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = f"{result.stdout or ''}\n{result.stderr or ''}"
    match = re.search(r"(?i)\bopencode\s+v?\d+\.\d+[\w.+-]*", text)
    if match is None:
        match = re.search(r"(?m)^\s*v?\d+\.\d+[\w.+-]*", text)
    return match.group(0).strip() if result.returncode == 0 and match else None


def _profile_command(cfg: Config) -> str:
    try:
        profile = cfg.worker_profiles.get("opencode")
    except AttributeError:
        profile = None
    return getattr(profile, "command", None) or "opencode"


def opencode_config_dir() -> Path:
    override = os.environ.get("OPENCODE_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "opencode"


def opencode_mcp_config_path(override: Path | None = None) -> Path:
    """Resolve the global file ``opencode mcp add --global`` would write."""
    if override is not None:
        return override
    directory = opencode_config_dir()
    for name in _MCP_FILENAMES:
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return directory / _MCP_FILENAMES[0]


# --------------------------------------------------------------------------- #
# JSONC scanning: whitespace and comments are trivia everywhere.
# --------------------------------------------------------------------------- #


def _skip_trivia(text: str, index: int) -> int:
    size = len(text)
    while index < size:
        char = text[index]
        if char in " \t\r\n":
            index += 1
        elif char == "/" and index + 1 < size and text[index + 1] == "/":
            newline = _LINE_END.search(text, index + 2)
            index = newline.end() if newline else size
        elif char == "/" and index + 1 < size and text[index + 1] == "*":
            end = text.find("*/", index + 2)
            if end < 0:
                raise ValueError("Unterminated comment in the OpenCode configuration.")
            index = end + 2
        else:
            break
    return index


def _scan_string(text: str, index: int) -> int:
    size = len(text)
    index += 1  # opening quote
    while index < size:
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == '"':
            return index + 1
        if char == "\n":
            break
        index += 1
    raise ValueError("Unterminated string in the OpenCode configuration.")


def _scan_value(text: str, index: int) -> int:
    size = len(text)
    if index >= size:
        raise ValueError("Missing value in the OpenCode configuration.")
    char = text[index]
    if char == '"':
        return _scan_string(text, index)
    if char in "{[":
        depth = 0
        while index < size:
            char = text[index]
            if char == '"':
                index = _scan_string(text, index)
                continue
            if char == "/" and index + 1 < size and text[index + 1] in "/*":
                index = _skip_trivia(text, index)
                continue
            if char in "{[":
                depth += 1
            elif char in "}]":
                depth -= 1
                if depth == 0:
                    return index + 1
            index += 1
        raise ValueError("Unterminated value in the OpenCode configuration.")
    end = index
    while end < size and text[end] not in ",}]\r\n\t " and not (
        text[end] == "/" and end + 1 < size and text[end + 1] in "/*"
    ):
        end += 1
    if end == index:
        raise ValueError("Invalid value in the OpenCode configuration.")
    return end


def _root_span(text: str) -> tuple[int, int] | None:
    start = _skip_trivia(text, 0)
    if start >= len(text):
        return None
    return start, _scan_value(text, start)


def _object_entries(text: str, start: int, end: int) -> list[tuple[int, int, int, int]]:
    """Return ``(key_start, key_end, value_start, value_end)`` for every entry."""
    entries: list[tuple[int, int, int, int]] = []
    limit = end - 1  # index of the closing brace
    index = _skip_trivia(text, start + 1)
    while index < limit:
        if text[index] != '"':
            raise ValueError("Unexpected content in the OpenCode configuration object.")
        key_start = index
        key_end = _scan_string(text, index)
        index = _skip_trivia(text, key_end)
        if index >= limit or text[index] != ":":
            raise ValueError("Expected ':' in the OpenCode configuration object.")
        index = _skip_trivia(text, index + 1)
        value_start = index
        value_end = _scan_value(text, index)
        entries.append((key_start, key_end, value_start, value_end))
        index = _skip_trivia(text, value_end)
        if index < limit and text[index] == ",":
            index = _skip_trivia(text, index + 1)
    return entries


def _find_key(text: str, start: int, end: int, key: str) -> tuple[int, int, int, int] | None:
    for entry in _object_entries(text, start, end):
        if json.loads(text[entry[0]:entry[1]]) == key:
            return entry
    return None


def _line_indent(text: str, index: int) -> str:
    begin = text.rfind("\n", 0, index) + 1
    prefix = text[begin:index]
    return prefix if prefix.strip() == "" else ""


def _leading_indent(text: str, index: int) -> str:
    begin = text.rfind("\n", 0, index) + 1
    end = begin
    while end < len(text) and text[end] in " \t":
        end += 1
    return text[begin:end]


def _indent_payload(payload: str, indent: str, newline: str) -> str:
    """Align a pretty-printed value with the entry it is written into."""
    return payload.replace("\n", newline + indent)


def _insert_entry(text: str, span: tuple[int, int], key: str, payload: str) -> str:
    start, end = span
    open_brace, close = start, end - 1
    key_text = json.dumps(key, ensure_ascii=False)
    newline = "\r\n" if "\r\n" in text else "\n"
    first = _skip_trivia(text, open_brace + 1)
    if first >= close:  # empty object (possibly holding only comments)
        base = _leading_indent(text, open_brace)
        inner = base + "  "
        insertion = f"{newline}{inner}{key_text}: {_indent_payload(payload, inner, newline)}{newline}{base}"
        return text[:open_brace + 1] + insertion + text[open_brace + 1:]
    # Prepend before any leading comment so it stays with the original key.
    insert_at = open_brace + 1
    while text[insert_at] in " \t\r\n":
        insert_at += 1
    indent = _line_indent(text, insert_at)
    insertion = f"{key_text}: {_indent_payload(payload, indent, newline)},{newline}{indent}"
    return text[:insert_at] + insertion + text[insert_at:]


def _drop_entry(text: str, span: tuple[int, int], entry: tuple[int, int, int, int]) -> str:
    key_start, _, _, value_end = entry
    # Only the member and one comma belong to this edit. Trivia on either
    # side of that comma can include a neighbor's comment.
    comma = _skip_trivia(text, value_end)
    if text[comma] == ",":
        return text[:key_start] + text[value_end:comma] + text[comma + 1:]
    entries = _object_entries(text, *span)
    position = entries.index(entry)
    if position:  # Last member of an object without a trailing comma.
        comma = _skip_trivia(text, entries[position - 1][3])
        return text[:comma] + text[comma + 1:key_start] + text[value_end:]
    return text[:key_start] + text[value_end:]


def _edit_path(text: str, keys: tuple[str, ...], payload: str | None, *, remove: bool) -> str:
    """Set or delete the value at a dotted path, preserving unrelated bytes."""
    root = _root_span(text)
    if root is None:
        if remove:
            return text
        root = (len(text), len(text) + 2)
        text += "{}"
    while True:
        span = root
        for depth, key in enumerate(keys):
            if text[span[0]] != "{":
                raise ValueError("The OpenCode configuration must be a JSON object.")
            found = _find_key(text, span[0], span[1], key)
            last = depth == len(keys) - 1
            if found is None:
                if last:
                    if remove:
                        return text
                    return _insert_entry(text, span, key, payload or "")
                # Create the missing container, then descend again from the root.
                text = _insert_entry(text, span, key, "{}")
                root = _root_span(text)
                if root is None:  # pragma: no cover - defensive
                    raise ValueError("Cannot edit the OpenCode configuration.")
                break
            if last:
                if remove:
                    return _drop_entry(text, span, found)
                indent = _leading_indent(text, found[2])
                newline = "\r\n" if "\r\n" in text else "\n"
                return text[:found[2]] + _indent_payload(payload or "", indent, newline) + text[found[3]:]
            span = (found[2], found[3])
        else:  # pragma: no cover - the last key always returns
            raise ValueError("Cannot edit the OpenCode configuration.")


def _navigate(text: str, keys: tuple[str, ...]) -> tuple[tuple[int, int], tuple[int, int, int, int]] | None:
    """Resolve a dotted path to ``(parent_span, entry)``; ``None`` when absent."""
    root = _root_span(text)
    if root is None or not keys or text[root[0]] != "{":
        return None
    span = root
    for depth, key in enumerate(keys):
        if text[span[0]] != "{":
            return None
        found = _find_key(text, span[0], span[1], key)
        if found is None:
            return None
        if depth == len(keys) - 1:
            return span, found
        span = (found[2], found[3])
    return None  # pragma: no cover - unreachable


def _prune_empty_parents(text: str, expected: dict[str, Any]) -> str:
    """Prune empty, unannotated server groups from both representations."""
    for keys, parent in ((("mcp", "servers"), expected["mcp"]), (("mcp",), expected)):
        if parent[keys[-1]]:
            break
        resolved = _navigate(text, keys)
        if resolved is None:
            raise ValueError("Cannot locate the OpenCode configuration object.")
        parent_span, entry = resolved
        # Keep groups with comments between the key, colon or braces.
        if not re.fullmatch(r"\s*:\s*\{\s*\}", text[entry[1]:entry[3]]):
            break
        text = _drop_entry(text, parent_span, entry)
        del parent[keys[-1]]
    return text


def _strip_comments(text: str) -> str:
    out: list[str] = []
    index, size = 0, len(text)
    while index < size:
        char = text[index]
        if char == '"':
            end = _scan_string(text, index)
            out.append(text[index:end])
            index = end
        elif text.startswith(("//", "/*"), index):
            end = _skip_trivia(text, index)
            # A JSONC comment separates tokens just as whitespace does.
            out.append("\n" * text.count("\n", index, end) or " ")
            index = end
        else:
            out.append(char)
            index += 1
    return "".join(out)


def _strip_trailing_commas(text: str) -> str:
    out: list[str] = []
    index, size = 0, len(text)
    while index < size:
        char = text[index]
        if char == '"':
            end = _scan_string(text, index)
            out.append(text[index:end])
            index = end
        elif char == ",":
            probe = index + 1
            while probe < size and text[probe] in " \t\r\n":
                probe += 1
            if probe < size and text[probe] in "}]":
                previous = index - 1
                while previous >= 0 and text[previous] in " \t\r\n":
                    previous -= 1
                if previous >= 0 and text[previous] not in "{[,":
                    index += 1
                    continue
            out.append(char)
            index += 1
        else:
            out.append(char)
            index += 1
    return "".join(out)


def _parse_jsonc(text: str) -> Any:
    try:
        return json.loads(_strip_trailing_commas(_strip_comments(text)))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid OpenCode configuration JSON: {exc.msg} (line {exc.lineno})."
        ) from exc


def _read_config(path: Path) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return b"", {}
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("The OpenCode configuration must be UTF-8 encoded.") from exc
    if not text.strip():
        return raw, {}
    config = _parse_jsonc(text)
    if not isinstance(config, dict):
        raise ValueError("The OpenCode configuration must be a JSON object.")
    return raw, config


def _encode(text: str, original: bytes) -> bytes:
    return text.encode("utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8")


# --------------------------------------------------------------------------- #
# Server entry
# --------------------------------------------------------------------------- #


def _server_entry(cfg: Config, lite: bool) -> dict[str, Any]:
    repo_root = str(cfg.package_root.parent)
    # Force UTF-8 on Windows even when OpenCode starts Python with redirected pipes.
    command = [sys.executable, "-X", "utf8", "-m", "lightworker", "--home", str(cfg.home)]
    if cfg.explicit_config_path:
        command.extend(["--config", str(cfg.explicit_config_path)])
    command.append("mcp")
    if lite:
        command.append("--lite")
    return {
        "type": "local",
        "command": command,
        "cwd": repo_root,
        "environment": {"PYTHONPATH": repo_root, "PYTHONUTF8": "1"},
    }


def opencode_mcp_snippet(cfg: Config, *, lite: bool, name: str = DEFAULT_MCP_NAME) -> dict[str, Any]:
    """Build the ``opencode.json`` fragment that registers LightWorker."""
    return {"mcp": {"servers": {name: _server_entry(cfg, lite)}}}


def _servers_of(config: dict[str, Any]) -> dict[str, Any]:
    mcp = config.get("mcp", {})
    if not isinstance(mcp, dict):
        raise ValueError('The OpenCode "mcp" setting must be a JSON object.')
    servers = mcp.get("servers", {})
    if not isinstance(servers, dict):
        raise ValueError('The OpenCode "mcp.servers" setting must be a JSON object.')
    return servers


def _is_lightworker(entry: Any) -> bool:
    if not isinstance(entry, dict) or entry.get("type", "local") != "local" or "url" in entry:
        return False
    command = entry.get("command")
    if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
        return False
    executable = os.path.normcase(Path(command[0]).name).removesuffix(".exe")
    args = command[1:]
    if executable != "lightworker":
        if executable == "py" and os.name == "nt":
            if args and re.fullmatch(r"-3(?:\.\d+)?", args[0]):
                args = args[1:]
        elif command[0] != sys.executable and not re.fullmatch(r"python(?:3(?:\.\d+)?)?", executable):
            return False
        # Recognize interpreter options only before the module selection.
        while args:
            if args[:2] == ["-X", "utf8"]:
                args = args[2:]
            elif args[0] in {"-B", "-E", "-I", "-P", "-s", "-S", "-u", "-Xutf8"}:
                args = args[1:]
            else:
                break
        if args[:2] != ["-m", "lightworker"]:
            return False
        args = args[2:]
    # The CLI consumes its global options before selecting a subcommand.
    while args:
        if args[0] in {"--home", "--config"} and len(args) >= 2 and not args[1].startswith("-"):
            args = args[2:]
        elif args[0].startswith(("--home=", "--config=")):
            args = args[1:]
        else:
            break
    return args in (["mcp"], ["mcp", "--lite"])


def _registration(servers: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    names = [name for name, entry in servers.items() if _is_lightworker(entry)]
    if len(names) > 1:
        raise ValueError(
            "Multiple LightWorker entries in the OpenCode configuration. Keep one before updating."
        )
    if not names:
        if DEFAULT_MCP_NAME in servers:
            raise ValueError("The OpenCode MCP name lightworker is used by a different command.")
        return DEFAULT_MCP_NAME, None
    return names[0], servers[names[0]]


def _entry_enabled(entry: dict[str, Any]) -> bool:
    if "enabled" in entry:
        return bool(entry["enabled"])
    return not bool(entry.get("disabled", False))


def _merge_entry(old: dict[str, Any], desired: dict[str, Any]) -> dict[str, Any]:
    """Refresh command and environment while keeping user-tuned fields."""
    environment = old.get("environment", {})
    if not isinstance(environment, dict):
        raise ValueError('The OpenCode MCP "environment" setting must be a JSON object.')
    merged = {**old, **desired}
    merged["cwd"] = old.get("cwd", desired["cwd"])
    merged["environment"] = {**environment, **desired["environment"]}
    merged.pop("disabled", None)
    if "enabled" in merged:
        merged["enabled"] = True
    return merged


def _cli_add(name: str, entry: dict[str, Any]) -> bytes | None:
    """Generate and validate a fresh config before the atomic install."""
    executable = opencode_cli_path()
    if not executable:
        return None
    prefix = _command_prefix_for(executable)
    command = [*prefix, "mcp", "add", "--global"]
    for key, value in sorted(entry.get("environment", {}).items()):
        command.extend(["--env", f"{key}={value}"])
    command.append(name)
    command.append("--")
    command.extend(str(part) for part in entry["command"])
    try:
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / "opencode"
            config_dir.mkdir()
            path = config_dir / "opencode.json"
            env = {
                **os.environ, "XDG_CONFIG_HOME": directory,
                "OPENCODE_CONFIG_DIR": str(config_dir), "OPENCODE_CONFIG": str(path),
            }
            result = subprocess.run(
                command, capture_output=True, timeout=25, check=False,
                text=True, encoding="utf-8", errors="replace", env=env,
            )
            if result.returncode != 0:
                return None
            data, written = _read_config(path)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return data if written == {"mcp": {"servers": {name: entry}}} else None


def _update_object(text: str, keys: tuple[str, ...], old: dict[str, Any], new: dict[str, Any]) -> str:
    """Edit changed fields individually, leaving custom fields and their trivia in place."""
    for key in old.keys() - new.keys():
        text = _edit_path(text, (*keys, key), None, remove=True)
    for key, value in new.items():
        if key in old and old[key] == value:
            continue
        path = (*keys, key)
        if isinstance(old.get(key), dict) and isinstance(value, dict):
            text = _update_object(text, path, old[key], value)
        else:
            payload = json.dumps(value, ensure_ascii=False, indent=2)
            text = _edit_path(text, path, payload, remove=False)
    return text


def _render_config(
    raw: bytes, config: dict[str, Any], cfg: Config, lite: bool, remove: bool
) -> bytes:
    """Apply the change as a text edit, then prove the parsed result."""
    servers = _servers_of(config)
    name, old = _registration(servers)
    expected_servers = dict(servers)
    if remove:
        if old is None:
            return raw
        del expected_servers[name]
    else:
        desired = _server_entry(cfg, lite)
        expected_servers[name] = _merge_entry(old, desired) if old is not None else desired
        if old == expected_servers[name]:
            return raw

    expected = {**config, "mcp": {**config.get("mcp", {}), "servers": expected_servers}}
    updated = _update_object(raw.decode("utf-8-sig"), (), config, expected)
    if remove:
        updated = _prune_empty_parents(updated, expected)

    parsed = _parse_jsonc(updated)
    if parsed != expected:
        raise ValueError(
            "Cannot safely edit the OpenCode configuration. "
            "Fix the file by hand, then refresh and retry."
        )
    return _encode(updated, raw)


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
            raise ValueError("The OpenCode configuration changed during the update. Refresh and retry.")
        if original:
            backup = _backup(path, original)
        os.replace(temp_path, path)
        return backup
    finally:
        temp_path.unlink(missing_ok=True)


def _backup(path: Path, original: bytes) -> str | None:
    if not original:
        return None
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f"{path.name}.lightworker-", suffix=".bak", delete=False
    ) as copy:
        copy.write(original)
        return copy.name


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #


def opencode_status(cfg: Config, *, mcp_config_override: Path | None = None) -> dict[str, Any]:
    path = mcp_config_override or opencode_mcp_config_path()
    cli_path = opencode_cli_path(_profile_command(cfg))
    name = None
    entry = None
    error = None
    servers: dict[str, Any] = {}
    try:
        _, config = _read_config(path)
        servers = _servers_of(config)
        name, entry = _registration(servers)
    except ValueError as exc:
        error = str(exc)
    except OSError:
        error = "Cannot read the OpenCode configuration."
    mode = None
    if entry:
        mode = "lite" if entry["command"][-1] == "--lite" else "full"
    return {
        "installed": bool(cli_path or path.is_file() or opencode_config_dir().is_dir()),
        "available": bool(cli_path),
        "cli_path": cli_path,
        "cli_version": _cli_version(cli_path),
        "mcp_config_path": str(path),
        "mcp_configured": bool(entry),
        "mcp_enabled": bool(entry and _entry_enabled(entry)),
        "mcp_mode": mode,
        "mcp_name": name if entry else None,
        "mcp_server_count": len(servers),
        "config_error": error,
    }


def install_opencode_mcp(
    cfg: Config,
    *,
    lite: bool = True,
    remove: bool = False,
    mcp_config_override: Path | None = None,
) -> dict[str, Any]:
    path = (mcp_config_override or opencode_mcp_config_path()).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = InstanceLock(path.with_name(".lightworker-mcp.lock"))
    if not lock.acquire():
        raise ValueError("Another LightWorker process is updating OpenCode. Refresh and retry.")
    try:
        original, config = _read_config(path)
        backup = None
        updated = _render_config(original, config, cfg, lite, remove)
        if updated == original:
            action = "not_present" if remove else "unchanged"
        else:
            if not original and path.name == "opencode.json":
                generated = _cli_add(DEFAULT_MCP_NAME, _server_entry(cfg, lite))
                if generated is not None:
                    updated = generated
            backup = _save_config(path, original, updated)
            action = "removed" if remove else "installed"
    finally:
        lock.release()
    return {
        "action": action,
        "mode": "lite" if lite else "full",
        "mcp_config_path": str(path),
        "backup_path": backup,
        "status": opencode_status(cfg, mcp_config_override=path),
    }
