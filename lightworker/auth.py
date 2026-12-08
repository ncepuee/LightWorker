"""Unified OAuth account status, CLI login launcher, and native MCP integrations.

LightWorker never stores, reads, or exposes raw OAuth tokens or API keys.
It inspects public status subcommands and non-secret metadata only, and hands off
interactive browser / device-code authentication directly to each official CLI
or OpenCodex (``ocx``) in a local terminal session.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from pathlib import Path
from typing import Any

from .codex_integration import codex_command_prefix, codex_status
from .grok_integration import grok_auth_status, grok_command_prefix, grok_status
from .opencode_integration import _edit_path, opencode_status
from .workbuddy_integration import workbuddy_status
from .config import (
    Config,
    antigravity_mcp_config_path,
    find_default_antigravity_app_path,
    find_default_antigravity_cli_path,
    find_default_zcode_cli_path,
    resolve_executable,
)
from .dsh_integration import dsh_credential_status, dsh_status
from .instance_lock import InstanceLock
from .mcp_registration import is_lightworker_stdio

_SAFE_ACCOUNT_ID = re.compile(r"^[a-zA-Z0-9._-]{1,96}$")

# Well-known OAuth providers managed by OpenCodex (`ocx account login <provider>`).
OCX_OAUTH_PROVIDERS: tuple[dict[str, str], ...] = (
    {"id": "openai", "label": "OpenAI Codex (ChatGPT OAuth)", "mode": "browser_or_device"},
    {"id": "google-antigravity", "label": "Google Antigravity OAuth", "mode": "browser"},
    {"id": "github-copilot", "label": "GitHub Copilot OAuth", "mode": "device"},
    {"id": "anthropic", "label": "Anthropic Claude OAuth", "mode": "browser"},
    {"id": "xai", "label": "xAI Grok OAuth", "mode": "browser_or_device"},
    {"id": "kimi", "label": "Moonshot Kimi OAuth", "mode": "device"},
    {"id": "cursor", "label": "Cursor OAuth", "mode": "browser"},
    {"id": "kiro", "label": "AWS Kiro OAuth", "mode": "device"},
    {"id": "zed", "label": "Zed OAuth", "mode": "browser"},
    {"id": "workbuddy-ai", "label": "WorkBuddy OAuth", "mode": "browser"},
    {"id": "m365-copilot", "label": "Microsoft 365 Copilot OAuth", "mode": "device"},
)
_OCX_OAUTH_PROVIDER_IDS = frozenset(item["id"] for item in OCX_OAUTH_PROVIDERS)

# Official non-secret CLI OAuth / login commands per LightWorker harness.
CLI_LOGIN_COMMANDS: dict[str, dict[str, Any]] = {
    "codex": {
        "browser": ("codex", "login"),
        "device": ("codex", "login", "--device-auth"),
        "method": "OpenAI ChatGPT OAuth",
        "supports_device": True,
    },
    "codex-cli": {
        "browser": ("codex", "login"),
        "device": ("codex", "login", "--device-auth"),
        "method": "OpenAI ChatGPT OAuth",
        "supports_device": True,
    },
    "claude": {
        "browser": ("claude", "auth", "login"),
        "method": "Anthropic OAuth",
        "supports_device": False,
    },
    "copilot": {
        "browser": ("copilot", "login"),
        "method": "GitHub Copilot OAuth",
        "supports_device": True,
    },
    "cursor": {
        "browser": ("grok", "login"),
        "device": ("grok", "login", "--device-auth"),
        "fallback_browser": ("agent", "login"),
        "method": "Grok Build OAuth",
        "supports_device": True,
        "hint": "Cursor in LightWorker is Grok Build. Complete grok login, then refresh.",
    },
    "opencode": {
        "browser": ("opencode", "auth", "login"),
        "method": "Provider OAuth / API Key",
        "supports_device": False,
    },
    "antigravity": {
        "browser": ("ocx", "account", "login", "google-antigravity"),
        "method": "Google Antigravity OAuth",
        "supports_device": False,
        "hint": "Antigravity Desktop uses your signed-in Google account; OpenCodex can also link google-antigravity OAuth.",
    },
    "zcode": {
        "browser": ("zcode", "login"),
        "method": "Z.AI / GLM Account",
        "supports_device": False,
    },
    "kimi": {
        "browser": ("kimi", "login"),
        "method": "Moonshot Kimi OAuth",
        "supports_device": False,
    },
    "qwen": {
        "browser": ("qwen",),
        "method": "Qwen OAuth",
        "supports_device": False,
    },
    "grok": {
        "browser": ("grok", "login"),
        "device": ("grok", "login", "--device-auth"),
        "fallback_browser": ("agent", "login"),
        "method": "Grok Build OAuth",
        "supports_device": True,
    },
}


def _loopback_no_proxy_env() -> dict[str, str]:
    env = os.environ.copy()
    current = (env.get("NO_PROXY") or env.get("no_proxy") or "").strip()
    parts = {part.strip() for part in current.split(",") if part.strip()}
    parts.update({"127.0.0.1", "localhost", "::1"})
    joined = ",".join(sorted(parts))
    env["NO_PROXY"] = joined
    env["no_proxy"] = joined
    env.setdefault("PYTHONUTF8", "1")
    env["NO_COLOR"] = "1"
    return env


def _run_quick(argv: list[str], *, timeout: float = 3.5) -> tuple[int, str, str]:
    """Run a read-only CLI probe with short timeout and loopback NO_PROXY."""
    if not argv:
        return 127, "", "empty command"
    resolved = resolve_executable(argv[0]) if not Path(argv[0]).is_file() else argv[0]
    if not resolved:
        return 127, "", f"not found: {argv[0]}"
    cmd = [resolved, *argv[1:]]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_loopback_no_proxy_env(),
            check=False,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 124, "", str(exc)


def mcp_cli_args(cfg: Config, *, lite: bool) -> list[str]:
    """Place global configuration options before the MCP subcommand."""
    args = ["--config", str(cfg.explicit_config_path)] if cfg.explicit_config_path is not None else []
    args.append("mcp")
    if lite:
        args.append("--lite")
    return args


def antigravity_mcp_snippet(cfg: Config, *, lite: bool = True) -> dict[str, Any]:
    """Build Antigravity ``mcp_config.json`` snippet for LightWorker."""
    entry = {
        "command": sys.executable,
        "args": ["-m", "lightworker", *mcp_cli_args(cfg, lite=lite)],
        "env": {
            "LIGHTWORKER_HOME": str(cfg.home),
            "PYTHONPATH": str(cfg.package_root.parent),
            "PYTHONUTF8": "1",
        },
    }
    return {
        "mcpServers": {
            "lightworker": entry,
        }
    }


def _read_if_present(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _unique_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate keys in Antigravity mcp_config.json.")
    return obj


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON number {value} in Antigravity mcp_config.json.")


def _read_antigravity_config(path: Path) -> tuple[bytes | None, dict[str, Any]]:
    raw = _read_if_present(path)
    if raw is None:
        return None, {}
    try:
        config = json.loads(
            raw.decode("utf-8-sig"), object_pairs_hook=_unique_json_keys, parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Antigravity mcp_config.json must contain valid UTF-8 JSON.") from exc
    if not isinstance(config, dict):
        raise ValueError("Antigravity mcp_config.json root must be a JSON object.")
    servers = config.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError("Antigravity mcpServers must be a JSON object.")
    for entry in servers.values():
        if not isinstance(entry, dict):
            raise ValueError("Antigravity MCP server entries must be JSON objects.")
        if "command" in entry and (not isinstance(entry["command"], str) or not entry["command"].strip()):
            raise ValueError("Antigravity MCP command must be a non-empty string.")
        args = entry.get("args", [])
        if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
            raise ValueError("Antigravity MCP args must be an array of strings.")
        env = entry.get("env", {})
        if not isinstance(env, dict) or not all(isinstance(value, str) for value in env.values()):
            raise ValueError("Antigravity MCP env must be a JSON object of strings.")
    return raw, config


def _antigravity_registration(servers: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    names = [name for name, entry in servers.items() if is_lightworker_stdio(entry)]
    if "lightworker" in servers and "lightworker" not in names:
        raise ValueError("Antigravity MCP name lightworker is used by a different or unsupported command.")
    if len(names) > 1:
        raise ValueError("Multiple LightWorker MCP entries in Antigravity. Keep one before updating.")
    if not names:
        return "lightworker", None
    name = names[0]
    return name, servers[name]


def antigravity_status(cfg: Config, *, mcp_config_override: Path | None = None) -> dict[str, Any]:
    """Inspect native Google Antigravity Desktop, agentapi CLI, and MCP registration."""
    app_path = find_default_antigravity_app_path()
    cli_path, cli_kind = find_default_antigravity_cli_path()
    mcp_path = mcp_config_override or antigravity_mcp_config_path()
    state_dir = Path.home() / ".gemini" / "antigravity"
    servers: dict[str, Any] = {}
    entry = None
    error = None
    try:
        _, config = _read_antigravity_config(mcp_path)
        servers = config.get("mcpServers", {})
        _, entry = _antigravity_registration(servers)
    except ValueError as exc:
        error = str(exc)
    except OSError:
        error = "Cannot read Antigravity mcp_config.json."
    return {
        "installed": bool(app_path or cli_path or state_dir.is_dir()),
        "available": bool(cli_path),
        "app_path": app_path,
        "cli_path": cli_path,
        "cli_kind": cli_kind,
        "state_dir": str(state_dir) if state_dir.is_dir() else None,
        "mcp_config_path": str(mcp_path),
        "mcp_configured": entry is not None,
        "mcp_mode": ("lite" if entry["args"][-1] == "--lite" else "full") if entry else None,
        "mcp_server_count": len(servers),
        "config_error": error,
    }


def _stage_antigravity_file(path: Path, content: bytes, suffix: str, cleanup: ExitStack) -> Path:
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f"{path.name}.lightworker-", suffix=suffix, delete=False,
    ) as out:
        staged = Path(out.name)
        cleanup.callback(staged.unlink, missing_ok=True)
        out.write(content)
        out.flush()
        os.fsync(out.fileno())
    if staged.read_bytes() != content:
        raise OSError("Cannot verify the staged Antigravity configuration.")
    return staged


def _render_antigravity_config(
    original: bytes | None, config: dict[str, Any], name: str, old: dict[str, Any] | None,
) -> bytes:
    """Edit only managed fields and verify the complete resulting document."""
    text = original.decode("utf-8-sig") if original is not None else "{}\n"
    keys = ("mcpServers", name)
    entry = config["mcpServers"].get(name)
    if entry is None:
        text = _edit_path(text, keys, None, remove=True)
    else:
        changes = {keys: entry}
        if old is not None:
            changes = {(*keys, key): entry[key] for key in ("command", "args") if old.get(key) != entry[key]}
            old_env = old.get("env", {})
            for key, value in entry["env"].items():
                if old_env.get(key) != value:
                    changes[(*keys, "env", key)] = value
        for field, value in changes.items():
            text = _edit_path(text, field, json.dumps(value, ensure_ascii=False, indent=2), remove=False)
    if json.loads(text, object_pairs_hook=_unique_json_keys) != config:
        raise ValueError("Cannot verify the edit to Antigravity mcp_config.json.")
    encoding = "utf-8-sig" if original and original.startswith(b"\xef\xbb\xbf") else "utf-8"
    return text.encode(encoding)


def _save_antigravity_config(path: Path, original: bytes | None, updated: bytes) -> str | None:
    lock = InstanceLock(path.with_name(".lightworker-mcp.lock"))
    if not lock.acquire():
        raise ValueError("Another LightWorker process is updating Antigravity. Refresh and retry.")
    try:
        with ExitStack() as staging, ExitStack() as backups:
            staged = _stage_antigravity_file(path, updated, ".tmp", staging)
            backup = None
            if original is not None:
                backup = _stage_antigravity_file(path, original, ".bak", backups)
                if os.name != "nt":
                    shutil.copymode(path, staged)
            # Also detect editors that do not participate in the LightWorker lock.
            if _read_if_present(path) != original:
                raise ValueError("Antigravity mcp_config.json changed during the update. Refresh and retry.")
            os.replace(staged, path)
            backups.pop_all()
            return str(backup) if backup else None
    finally:
        lock.release()


def install_antigravity_mcp(
    cfg: Config,
    *,
    lite: bool = True,
    remove: bool = False,
    mcp_config_override: Path | None = None,
) -> dict[str, Any]:
    """Safely register or remove LightWorker in Antigravity's ``mcp_config.json``."""
    mcp_path = (mcp_config_override or antigravity_mcp_config_path()).resolve()
    original, config = _read_antigravity_config(mcp_path)
    servers = config.setdefault("mcpServers", {})
    name, old = _antigravity_registration(servers)
    backup_path = None
    if remove:
        action = "not_present"
        if old is not None:
            del servers[name]
            action = "removed"
    else:
        desired = antigravity_mcp_snippet(cfg, lite=lite)["mcpServers"]["lightworker"]
        if old is not None:
            desired = {**old, **desired, "env": {**old.get("env", {}), **desired["env"]}}
        action = "unchanged" if old == desired else "installed"
        servers[name] = desired
    if action in {"installed", "removed"}:
        updated = _render_antigravity_config(original, config, name, old)
        backup_path = _save_antigravity_config(mcp_path, original, updated)
    return {
        "action": action,
        "mode": "lite" if lite else "full",
        "mcp_config_path": str(mcp_path),
        "backup_path": backup_path,
        "status": antigravity_status(cfg, mcp_config_override=mcp_path),
    }


def _probe_claude_auth() -> dict[str, Any]:
    code, stdout, _ = _run_quick(["claude", "auth", "status"], timeout=3.5)
    if code == 0 and stdout.strip():
        try:
            payload = json.loads(stdout)
            if isinstance(payload, dict):
                logged_in = bool(payload.get("loggedIn"))
                method = str(payload.get("authMethod") or "oauth")
                provider = str(payload.get("apiProvider") or "")
                return {
                    "state": "logged_in" if logged_in else "not_logged_in",
                    "logged_in": logged_in,
                    "method": "Claude OAuth" if "oauth" in method.lower() else method,
                    "account": (provider or "Anthropic") if logged_in else None,
                    "needs_reauth": False,
                }
        except json.JSONDecodeError:
            pass
    if os.environ.get("ANTHROPIC_API_KEY"):
        return {
            "state": "api_key",
            "logged_in": True,
            "method": "api_key_env",
            "account": "ANTHROPIC_API_KEY",
            "needs_reauth": False,
        }
    return {"state": "unknown", "logged_in": False, "method": "Anthropic OAuth", "account": None, "needs_reauth": False}


def _probe_codex_auth(command: str) -> dict[str, Any]:
    """Only the selected Codex CLI knows its active login, including OS keychain auth."""
    prefix = codex_command_prefix(command) or [command]
    code, stdout, stderr = _run_quick([*prefix, "login", "status"], timeout=3.5)
    report = (stdout + "\n" + stderr).lower()
    state, method = "unknown", "Codex"
    if "not logged in" in report or "not signed in" in report:
        state = "not_logged_in"
    elif code == 0:
        if "chatgpt" in report:
            state, method = "logged_in", "ChatGPT OAuth"
        elif "api key" in report:
            state, method = "api_key", "API Key"
        elif "logged in" in report:
            state = "logged_in"
    # Status messages can contain key fragments or account identifiers.
    return {
        "state": state,
        "logged_in": state in {"logged_in", "api_key"},
        "method": method,
        "account": None,
        "needs_reauth": False,
    }


def _probe_dsh_auth() -> dict[str, Any]:
    """DSH headless reads model credentials from its environment or ``$DSH_HOME/.env``.

    The DSH Desktop sign-in lives in the managed credential store, which the
    shipped headless profile disables, so it is deliberately not reported here.
    """
    status = dsh_credential_status()
    if status.get("api_key_env"):
        return {
            "state": "api_key",
            "logged_in": True,
            "method": "DeepSeek API Key",
            "account": "DEEPSEEK_API_KEY",
            "needs_reauth": False,
        }
    if status.get("api_key_in_env_file"):
        return {
            "state": "api_key",
            "logged_in": True,
            "method": "DeepSeek API Key",
            "account": "$DSH_HOME/.env",
            "needs_reauth": False,
        }
    return {
        "state": "not_logged_in",
        "logged_in": False,
        "method": "DeepSeek API Key",
        "account": None,
        "needs_reauth": False,
    }


def _probe_copilot_auth(ocx_copilot: dict[str, Any] | None = None) -> dict[str, Any]:
    code, stdout, stderr = _run_quick(["gh", "auth", "status"], timeout=3.0)
    combined = (stdout + "\n" + stderr).strip()
    match = re.search(r"Logged in to [^\s]+ account ([^\s(]+)", combined)
    if code == 0 and match:
        return {
            "state": "logged_in",
            "logged_in": True,
            "method": "GitHub OAuth (gh)",
            "account": match.group(1),
            "needs_reauth": False,
        }
    if ocx_copilot:
        return {
            "state": "needs_reauth" if ocx_copilot.get("needs_reauth") else "logged_in",
            "logged_in": not bool(ocx_copilot.get("needs_reauth")),
            "method": "GitHub Copilot OAuth",
            "account": ocx_copilot.get("email") or ocx_copilot.get("label") or "active",
            "needs_reauth": bool(ocx_copilot.get("needs_reauth")),
        }
    return {"state": "unknown", "logged_in": False, "method": "GitHub Copilot OAuth", "account": None, "needs_reauth": False}


def _probe_zcode_auth(zcode_provider: dict[str, Any] | None = None) -> dict[str, Any]:
    """Non-secret ZCode authentication probe supporting both v1 CLI and v2 Desktop configs."""
    zp = zcode_provider or {}
    prov = zp.get("provider") or zp.get("main_model")
    if prov:
        return {
            "state": "logged_in",
            "logged_in": True,
            "method": "ZCode Plan",
            "account": str(prov),
            "needs_reauth": False,
        }
    v2_dir = Path.home() / ".zcode" / "v2"
    creds_file = v2_dir / "credentials.json"
    v2_cfg = v2_dir / "config.json"
    enabled_names: list[str] = []
    if v2_cfg.is_file():
        try:
            payload = json.loads(v2_cfg.read_text(encoding="utf-8", errors="replace"))
            providers = payload.get("provider") if isinstance(payload, dict) else None
            if isinstance(providers, dict):
                for key, item in providers.items():
                    if isinstance(item, dict) and item.get("enabled"):
                        enabled_names.append(str(item.get("name") or key))
        except (OSError, json.JSONDecodeError):
            pass
    if creds_file.is_file() and creds_file.stat().st_size > 2:
        label = ", ".join(enabled_names[:2]) if enabled_names else "~/.zcode/v2/credentials.json"
        return {
            "state": "logged_in",
            "logged_in": True,
            "method": "ZCode Desktop / CLI",
            "account": label,
            "needs_reauth": False,
        }
    if enabled_names:
        return {
            "state": "logged_in",
            "logged_in": True,
            "method": "ZCode Config",
            "account": ", ".join(enabled_names[:2]),
            "needs_reauth": False,
        }
    return {
        "state": "unknown",
        "logged_in": False,
        "method": "Z.AI / BigModel OAuth",
        "account": None,
        "needs_reauth": False,
    }


def _opencode_db_auth() -> dict[str, Any] | None:
    """Detect credentials in opencode v2+'s SQLite store (metadata only).

    Newer opencode releases moved ``auth.json`` into ``opencode.db``.  Read the
    database strictly read-only and select only labels / emails — never token
    values — so the status badge can tell a real login from "unknown".
    """
    roots: list[Path] = []
    for env_key in ("OPENCODE_DATA_DIR", "XDG_DATA_HOME"):
        value = os.environ.get(env_key)
        if value:
            roots.append(Path(value) / "opencode" if env_key == "XDG_DATA_HOME" else Path(value))
    roots.extend(
        [
            Path.home() / ".local" / "share" / "opencode",
            Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "opencode",
            Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "opencode",
        ]
    )
    seen: set[str] = set()
    for root in roots:
        db = root / "opencode.db"
        key = str(db).lower()
        if key in seen or not db.is_file():
            continue
        seen.add(key)
        try:
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
                conn.execute("PRAGMA query_only = 1")
                labels = [
                    str(row[0])
                    for row in conn.execute(
                        "select label from credential where integration_id = 'opencode' "
                        "and active = 1 order by label limit 8"
                    )
                ]
                if not labels:
                    labels = [
                        str(row[0])
                        for row in conn.execute(
                            "select label from credential where integration_id = 'opencode' "
                            "order by label limit 8"
                        )
                    ]
                emails = [
                    str(row[0])
                    for row in conn.execute("select email from account order by email limit 4")
                ]
            if labels or emails:
                return {
                    "state": "logged_in",
                    "logged_in": True,
                    "method": "OpenCode Auth",
                    "account": ", ".join((emails or labels)[:4]),
                    "needs_reauth": False,
                }
        except (sqlite3.Error, OSError, ValueError):
            continue
    return None


def _probe_opencode_auth() -> dict[str, Any]:
    db_auth = _opencode_db_auth()
    if db_auth is not None:
        return db_auth
    candidates = [
        Path.home() / ".local" / "share" / "opencode" / "auth.json",
        Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "opencode" / "auth.json",
        Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "opencode" / "auth.json",
    ]
    for path in candidates:
        if path.is_file():
            try:
                payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
                if isinstance(payload, dict) and payload:
                    providers = sorted(str(k) for k in payload.keys())[:4]
                    return {
                        "state": "logged_in",
                        "logged_in": True,
                        "method": "OpenCode Auth",
                        "account": ", ".join(providers),
                        "needs_reauth": False,
                    }
            except (OSError, json.JSONDecodeError):
                pass
    return {"state": "unknown", "logged_in": False, "method": "OpenCode OAuth", "account": None, "needs_reauth": False}


def parse_ocx_accounts_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize sanitized ``ocx account list --json`` output (never includes secrets)."""
    raw_accounts = payload.get("accounts") if isinstance(payload, dict) else None
    oauth_accounts: list[dict[str, Any]] = []
    api_key_accounts: list[dict[str, Any]] = []
    if isinstance(raw_accounts, list):
        for item in raw_accounts:
            if not isinstance(item, dict):
                continue
            acc_type = str(item.get("type") or "")
            provider = str(item.get("provider") or "")
            if not provider:
                continue
            entry = {
                "provider": provider,
                "type": acc_type,
                "id": str(item.get("id") or ""),
                "slot_kind": str(item.get("slotKind") or ""),
                "label": str(item.get("label") or ""),
                "email": str(item.get("email") or "") or None,
                "plan": str(item.get("plan") or "") or None,
                "active": bool(item.get("active")),
                "paused": bool(item.get("paused")),
                "needs_reauth": bool(item.get("needsReauth")),
                "health": str(item.get("health") or ("Healthy" if item.get("active") else "")),
                "priority": item.get("priority"),
            }
            if acc_type in {"codex", "oauth"}:
                oauth_accounts.append(entry)
            else:
                api_key_accounts.append({
                    "provider": provider,
                    "type": acc_type or "api-key",
                    "id": entry["id"],
                    "label": entry["label"],
                    "active": entry["active"],
                })
    logged_in_providers: dict[str, int] = {}
    reauth_count = 0
    for acc in oauth_accounts:
        if acc["needs_reauth"]:
            reauth_count += 1
        else:
            logged_in_providers[acc["provider"]] = logged_in_providers.get(acc["provider"], 0) + 1
    catalog = [
        {
            **spec,
            "logged_in_count": logged_in_providers.get(spec["id"], 0),
        }
        for spec in OCX_OAUTH_PROVIDERS
    ]
    return {
        "oauth_accounts": oauth_accounts,
        "api_key_accounts": api_key_accounts,
        "oauth_providers": catalog,
        "reauth_count": reauth_count,
    }


def probe_ocx_accounts() -> dict[str, Any]:
    """Query local OpenCodex (``ocx``) masked account roster."""
    ocx_bin = resolve_executable("ocx")
    if not ocx_bin:
        return {
            "installed": False,
            "reachable": False,
            "oauth_accounts": [],
            "api_key_accounts": [],
            "oauth_providers": [dict(spec, logged_in_count=0) for spec in OCX_OAUTH_PROVIDERS],
            "reauth_count": 0,
        }
    code, stdout, stderr = _run_quick([ocx_bin, "account", "list", "--json"], timeout=4.5)
    if code == 0 and stdout.strip():
        try:
            payload = json.loads(stdout)
            parsed = parse_ocx_accounts_payload(payload)
            return {
                "installed": True,
                "reachable": True,
                **parsed,
            }
        except json.JSONDecodeError:
            pass
    return {
        "installed": True,
        "reachable": False,
        "error": (stderr or stdout).strip()[:200] or "ocx account list unavailable",
        "oauth_accounts": [],
        "api_key_accounts": [],
        "oauth_providers": [dict(spec, logged_in_count=0) for spec in OCX_OAUTH_PROVIDERS],
        "reauth_count": 0,
    }


def format_command(argv: list[str]) -> str:
    if sys.platform == "win32":
        return subprocess.list2cmdline(argv)
    return shlex.join(argv)


def build_login_command(
    target: str,
    *,
    cfg: Config | None = None,
    source: str = "cli",
    account_id: str | None = None,
    reauth: bool = False,
    device: bool = False,
) -> dict[str, Any]:
    """Build a strictly allowlisted OAuth login command (no shell injection)."""
    norm_source = str(source or "cli").strip().lower()
    norm_target = str(target or "").strip().lower()
    if norm_source not in {"cli", "ocx"}:
        raise ValueError(f"Unsupported auth source: {source!r}")

    if account_id is not None:
        account_id = str(account_id).strip()
        if not account_id or not _SAFE_ACCOUNT_ID.fullmatch(account_id):
            raise ValueError(f"Invalid account_id: {account_id!r}")

    if norm_source == "ocx":
        if norm_target not in _OCX_OAUTH_PROVIDER_IDS:
            raise ValueError(
                f"Unsupported OpenCodex OAuth provider: {target!r}. "
                f"Allowed: {', '.join(sorted(_OCX_OAUTH_PROVIDER_IDS))}"
            )
        if reauth:
            if norm_target == "openai" and account_id == "__main__":
                argv = ["ocx", "account", "main", "reauth"]
            else:
                argv = ["ocx", "account", "reauth", norm_target]
                if account_id:
                    argv.extend(["--id", account_id])
        else:
            argv = ["ocx", "account", "login", norm_target]
            if device and norm_target in {"openai", "xai", "kimi", "github-copilot"}:
                argv.append("--device")
        return {
            "source": "ocx",
            "target": norm_target,
            "argv": argv,
            "command": format_command(argv),
            "hint": "Complete the browser or device-code OAuth verification in the opened terminal, then refresh status.",
        }

    spec = CLI_LOGIN_COMMANDS.get(norm_target)
    if not spec:
        raise ValueError(
            f"Unsupported CLI login target: {target!r}. "
            f"Allowed: {', '.join(sorted(CLI_LOGIN_COMMANDS))}"
        )
    if device and spec.get("device"):
        argv = list(spec["device"])
    elif norm_target == "zcode" and not resolve_executable("zcode"):
        zcode_cjs = find_default_zcode_cli_path()
        if zcode_cjs:
            argv = ["node", zcode_cjs, "login"]
        else:
            argv = list(spec["browser"])
    else:
        argv = list(spec["browser"])
        if spec.get("fallback_browser") and not resolve_executable(argv[0]):
            fallback = list(spec["fallback_browser"])
            if resolve_executable(fallback[0]):
                argv = fallback
    if cfg and norm_target == "codex":
        argv[0] = cfg.codex_command
    elif cfg and norm_target == "codex-cli" and norm_target in cfg.agent_profiles:
        argv[0] = cfg.agent_profiles[norm_target].command
    return {
        "source": "cli",
        "target": norm_target,
        "argv": argv,
        "command": format_command(argv),
        "hint": str(spec.get("hint") or "Complete the OAuth sign-in in your browser/terminal, then click Refresh."),
    }


def launch_oauth_login(
    target: str,
    *,
    cfg: Config | None = None,
    source: str = "cli",
    account_id: str | None = None,
    reauth: bool = False,
    device: bool = False,
    dry_run: bool = False,
    interactive_current_tty: bool = False,
) -> dict[str, Any]:
    """Launch an allowlisted OAuth login command safely in an interactive terminal."""
    plan = build_login_command(
        target,
        cfg=cfg,
        source=source,
        account_id=account_id,
        reauth=reauth,
        device=device,
    )
    argv: list[str] = plan["argv"]
    is_codex = plan["source"] == "cli" and plan["target"] in {"codex", "codex-cli"}
    is_grok = plan["source"] == "cli" and plan["target"] in {"grok", "cursor"}
    if is_codex:
        prefix = codex_command_prefix(argv[0])
    elif is_grok:
        prefix = grok_command_prefix(argv[0])
    else:
        resolved = resolve_executable(argv[0])
        prefix = [resolved] if resolved else None
    if dry_run:
        return {
            **plan,
            "executable_found": bool(prefix),
            "launched": False,
            "dry_run": True,
        }
    if not prefix:
        raise ValueError(f"Required CLI command is not installed on PATH: {argv[0]}")
    exec_argv = [*prefix, *argv[1:]]
    env = _loopback_no_proxy_env()

    if interactive_current_tty:
        proc = subprocess.run(exec_argv, env=env, check=False)
        return {
            **plan,
            "executable_found": True,
            "launched": True,
            "exit_code": proc.returncode,
        }

    if sys.platform == "win32":
        # Open a dedicated interactive console window so browser/device OAuth prompts are visible.
        subprocess.Popen(
            exec_argv if is_codex else ["cmd.exe", "/k", subprocess.list2cmdline(exec_argv)],
            env=env,
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        return {
            **plan,
            "executable_found": True,
            "launched": True,
            "mode": "new_console",
        }

    if sys.platform == "darwin":
        escaped = shlex.join(exec_argv).replace("\\", "\\\\").replace('"', '\\"')
        subprocess.Popen(
            ["osascript", "-e", f'tell application "Terminal" to do script "{escaped}"'],
            env=env,
        )
        return {
            **plan,
            "executable_found": True,
            "launched": True,
            "mode": "macos_terminal",
        }

    # Linux / headless fallback: try common terminal emulators, else return copyable command.
    for term in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
        term_bin = resolve_executable(term)
        if term_bin:
            flag = "--" if term == "gnome-terminal" else "-e"
            subprocess.Popen([term_bin, flag, *exec_argv], env=env)
            return {
                **plan,
                "executable_found": True,
                "launched": True,
                "mode": term,
            }
    return {
        **plan,
        "executable_found": True,
        "launched": False,
        "mode": "manual_command",
    }


def switch_ocx_account(provider: str, account_id: str, *, dry_run: bool = False) -> dict[str, Any]:
    """Switch the active OpenCodex OAuth account for ``provider``."""
    norm_provider = str(provider or "").strip().lower()
    if norm_provider not in _OCX_OAUTH_PROVIDER_IDS:
        raise ValueError(f"Unsupported OpenCodex provider: {provider!r}")
    norm_id = str(account_id or "").strip()
    if norm_id == "__main__":
        norm_id = "main"
    if not norm_id or not _SAFE_ACCOUNT_ID.fullmatch(norm_id):
        raise ValueError(f"Invalid account_id: {account_id!r}")
    argv = ["ocx", "account", "use", norm_provider, norm_id]
    if dry_run:
        return {"provider": norm_provider, "account_id": norm_id, "command": format_command(argv), "switched": False}
    code, stdout, stderr = _run_quick(argv, timeout=5.0)
    if code != 0:
        raise ValueError((stderr or stdout).strip() or f"ocx account use exited with code {code}")
    return {
        "provider": norm_provider,
        "account_id": norm_id,
        "command": format_command(argv),
        "switched": True,
        "output": stdout.strip()[:240],
    }


class AuthStatusCache:
    """Lightweight short-TTL cache for OAuth & CLI status probes."""

    def __init__(self, ttl_seconds: float = 12.0):
        self.ttl_seconds = ttl_seconds
        self._expires_at = 0.0
        self._payload: dict[str, Any] | None = None

    def invalidate(self) -> None:
        self._expires_at = 0.0
        self._payload = None

    def get(
        self,
        cfg: Config,
        harnesses: list[dict[str, Any]],
        zcode_provider: dict[str, Any] | None = None,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        now = time.monotonic()
        if not force and self._payload is not None and now < self._expires_at:
            return self._payload
        payload = probe_auth_status(cfg, harnesses, zcode_provider=zcode_provider)
        self._payload = payload
        self._expires_at = now + self.ttl_seconds
        return payload


def _merge_grok_auth(local: dict[str, Any], ocx_account: dict[str, Any] | None, ocx_method: str) -> dict[str, Any]:
    """Prefer the local Grok Build sign-in, then an OpenCodex account of the same provider."""
    if local.get("logged_in"):
        return local
    if ocx_account:
        needs_reauth = bool(ocx_account.get("needs_reauth"))
        return {
            "state": "needs_reauth" if needs_reauth else "logged_in",
            "logged_in": not needs_reauth,
            "method": ocx_method,
            "account": ocx_account.get("email") or ocx_account.get("label") or "active",
            "needs_reauth": needs_reauth,
        }
    return local


def _merge_workbuddy_auth(
    info: dict[str, Any],
    ocx_account: dict[str, Any] | None,
) -> dict[str, Any]:
    """Report WorkBuddy's desktop sign-in without reading any credential value."""
    if ocx_account:
        needs_reauth = bool(ocx_account.get("needs_reauth"))
        return {
            "state": "needs_reauth" if needs_reauth else "logged_in",
            "logged_in": not needs_reauth,
            "method": "WorkBuddy / OpenCodex OAuth",
            "account": ocx_account.get("email") or ocx_account.get("label") or "active",
            "needs_reauth": needs_reauth,
        }
    if info.get("installed"):
        label = info.get("app_version") or info.get("cli_version") or "desktop"
        return {
            "state": "logged_in",
            "logged_in": True,
            "method": f"WorkBuddy Desktop ({label})",
            "account": "WorkBuddy local account",
            "needs_reauth": False,
        }
    return {
        "state": "unknown",
        "logged_in": False,
        "method": "WorkBuddy account",
        "account": None,
        "needs_reauth": False,
    }


def probe_auth_status(
    cfg: Config,
    harnesses: list[dict[str, Any]],
    *,
    zcode_provider: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Collect non-secret OAuth and CLI authentication status across all agents and OpenCodex."""
    by_name = {str(h.get("name")): dict(h) for h in harnesses}
    ag_info = antigravity_status(cfg)

    with ThreadPoolExecutor(max_workers=8) as pool:
        codex_info = pool.submit(codex_status, cfg)
        dsh_info = pool.submit(dsh_status, cfg)
        grok_info = pool.submit(grok_status, cfg)
        opencode_info = pool.submit(opencode_status, cfg)
        workbuddy_info = pool.submit(workbuddy_status, cfg)
        codex_probes = {
            command: pool.submit(_probe_codex_auth, command)
            for command in {
                row["command"] for name, row in by_name.items()
                if name in {"codex", "codex-cli"} and row.get("available")
            }
        }
        fut_ocx = pool.submit(probe_ocx_accounts)
        fut_claude = pool.submit(_probe_claude_auth) if by_name.get("claude", {}).get("available") else None
        fut_copilot = pool.submit(_probe_copilot_auth, None) if by_name.get("copilot", {}).get("available") else None
        ocx = fut_ocx.result()
        claude_auth = fut_claude.result() if fut_claude else None
        copilot_auth = fut_copilot.result() if fut_copilot else None

    ocx_by_provider: dict[str, list[dict[str, Any]]] = {}
    for acc in ocx.get("oauth_accounts", []):
        ocx_by_provider.setdefault(acc["provider"], []).append(acc)

    if copilot_auth and not copilot_auth.get("logged_in") and ocx_by_provider.get("github-copilot"):
        copilot_auth = _probe_copilot_auth(ocx_by_provider["github-copilot"][0])
    grok_local = grok_auth_status()

    cli_items: list[dict[str, Any]] = []
    for row in harnesses:
        name = str(row.get("name") or "")
        available = bool(row.get("available"))
        auth: dict[str, Any]
        if not available:
            auth = {"state": "not_installed", "logged_in": False, "method": CLI_LOGIN_COMMANDS.get(name, {}).get("method"), "account": None, "needs_reauth": False}
        elif name in {"codex", "codex-cli"}:
            auth = codex_probes[row["command"]].result()
        elif name == "claude":
            auth = claude_auth or {"state": "unknown", "logged_in": False, "method": "Anthropic OAuth", "account": None, "needs_reauth": False}
        elif name == "dsh":
            auth = _probe_dsh_auth()
        elif name == "copilot":
            auth = copilot_auth or {"state": "unknown", "logged_in": False, "method": "GitHub Copilot OAuth", "account": None, "needs_reauth": False}
        elif name == "opencode":
            auth = _probe_opencode_auth()
        elif name == "workbuddy":
            auth = _merge_workbuddy_auth(
                workbuddy_info.result(),
                (ocx_by_provider.get("workbuddy-ai") or [None])[0],
            )
        elif name == "antigravity":
            ocx_ag = (ocx_by_provider.get("google-antigravity") or [None])[0]
            if ocx_ag:
                auth = {
                    "state": "needs_reauth" if ocx_ag.get("needs_reauth") else "logged_in",
                    "logged_in": not bool(ocx_ag.get("needs_reauth")),
                    "method": "Google Antigravity OAuth",
                    "account": ocx_ag.get("email") or ocx_ag.get("label") or ag_info.get("cli_kind"),
                    "needs_reauth": bool(ocx_ag.get("needs_reauth")),
                }
            else:
                auth = {
                    "state": "logged_in" if ag_info.get("state_dir") else "unknown",
                    "logged_in": bool(ag_info.get("state_dir")),
                    "method": f"Antigravity Native ({ag_info.get('cli_kind')})",
                    "account": "Antigravity Desktop" if ag_info.get("app_path") else None,
                    "needs_reauth": False,
                }
        elif name == "cursor":
            auth = _merge_grok_auth(grok_local, (ocx_by_provider.get("cursor") or [None])[0], "Cursor OAuth")
        elif name == "zcode":
            auth = _probe_zcode_auth(zcode_provider)
        elif name == "grok":
            auth = _merge_grok_auth(grok_local, (ocx_by_provider.get("xai") or [None])[0], "xAI OAuth")
        else:
            auth = {
                "state": "unknown",
                "logged_in": False,
                "method": CLI_LOGIN_COMMANDS.get(name, {}).get("method") or "CLI Local Auth",
                "account": None,
                "needs_reauth": False,
            }

        login_spec = CLI_LOGIN_COMMANDS.get(name)
        login_cmd = None
        if login_spec:
            try:
                login_cmd = build_login_command(name, source="cli", cfg=cfg)["command"]
            except ValueError:
                login_cmd = None

        cli_items.append({
            **row,
            "is_default": name == cfg.worker_harness,
            "auth": auth,
            "can_login": bool(login_spec and available),
            "supports_device": bool(login_spec and login_spec.get("supports_device")),
            "login_command": login_cmd,
        })

    ready_count = sum(1 for item in cli_items if item["available"])
    logged_in_cli_count = sum(1 for item in cli_items if item["available"] and item["auth"].get("logged_in"))
    oauth_active_count = sum(1 for acc in ocx.get("oauth_accounts", []) if not acc.get("needs_reauth"))

    return {
        "summary": {
            "cli_ready": ready_count,
            "cli_total": len(cli_items),
            "cli_logged_in": logged_in_cli_count,
            "ocx_oauth_healthy": oauth_active_count,
            "ocx_reauth_needed": int(ocx.get("reauth_count", 0)),
        },
        "codex": codex_info.result(),
        "dsh": dsh_info.result(),
        "grok": grok_info.result(),
        "opencode": opencode_info.result(),
        "workbuddy": workbuddy_info.result(),
        "antigravity": ag_info,
        "cli_agents": cli_items,
        "opencodex": ocx,
    }
