"""Declarative profiles for third-party agent CLIs.

Codex and ZCode keep specialized workers. Everything else is driven by an
``AgentProfile`` that describes how to launch the CLI, pass the prompt, map
sandbox modes, and parse output. Users can override or add profiles under
``[agents.<name>]`` in ``config.toml``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any


SPECIALIZED_HARNESSES = frozenset({"codex", "zcode"})


def is_antigravity_agentapi(argv: Sequence[str]) -> bool:
    if not argv:
        return False
    executable = Path(argv[0])
    return (
        executable.name.lower().startswith("agentapi")
        or executable.stem.lower() == "language_server"
        or (len(argv) > 1 and argv[1] == "agentapi")
    )


@dataclass(slots=True)
class AgentProfile:
    """How LightWorker launches one headless agent CLI."""

    name: str
    command: str
    description: str = ""
    # prompt_mode: positional (last argv), flag (-p VALUE), or stdin
    prompt_mode: str = "positional"
    prompt_flag: str | None = None
    common_args: tuple[str, ...] = ()
    readonly_args: tuple[str, ...] = ()
    write_args: tuple[str, ...] = ()
    # Opt-in unrestricted flags for disposable worktrees only.
    auto_permission_args: tuple[str, ...] = ()
    cwd_flag: str | None = None
    model_flag: str | None = None
    # text | json_document | json_ndjson
    output_format: str = "text"
    gatewayless: bool = True
    env_prefixes: tuple[str, ...] = ()
    allow_auto_permissions: bool = False
    # Read-only tasks run in the original workspace, so they are refused unless
    # ``readonly_args`` makes the CLI itself read-only. Setting this accepts a
    # prompt-only restriction for CLIs that offer no read-only flags.
    allow_unenforced_readonly: bool = False
    enabled: bool = True
    # Extra executable names tried when ``command`` is missing from PATH.
    command_fallbacks: tuple[str, ...] = ()

    def readonly_enforced(self, argv: Sequence[str] | None = None) -> bool:
        """Whether the selected launcher enforces the original workspace boundary."""
        if not self.readonly_args or self.name in {"grok", "cursor"}:
            # Grok Build's plan mode is advisory on both aliases.
            return False
        if self.name == "antigravity":
            if argv is None:
                from .config import resolve_executable

                for command in (self.command, *self.command_fallbacks):
                    executable = resolve_executable(command)
                    if executable:
                        argv = (executable, *self.common_args)
                        break
            # Only the standalone CLI receives the configured mode flags.
            # If it is missing, the desktop bridge is the only fallback.
            return bool(argv) and not is_antigravity_agentapi(argv)
        return True

    def supports_readonly(self, argv: Sequence[str] | None = None) -> bool:
        return self.allow_unenforced_readonly is True or self.readonly_enforced(argv)

    def to_public_dict(self, *, available: bool | None = None) -> dict[str, Any]:
        enforced = self.readonly_enforced()
        payload: dict[str, Any] = {
            "name": self.name,
            "command": self.command,
            "description": self.description,
            "prompt_mode": self.prompt_mode,
            "output_format": self.output_format,
            "gatewayless": self.gatewayless,
            "enabled": self.enabled,
            "allow_auto_permissions": self.allow_auto_permissions,
            "readonly_supported": enforced or self.allow_unenforced_readonly is True,
            "readonly_enforced": enforced,
            "specialized": False,
        }
        if available is not None:
            payload["available"] = available
        return payload


def _profile(**kwargs: Any) -> AgentProfile:
    return AgentProfile(**kwargs)


# Built-in profiles follow each CLI's documented non-interactive entrypoint.
# Flags prefer safer permission modes by default; ``allow_auto_permissions``
# (config) opts into worktree-friendly bypass flags when the user enables them.
BUILTIN_PROFILES: dict[str, AgentProfile] = {
    "claude": _profile(
        name="claude",
        command="claude",
        description="Anthropic Claude Code CLI (native stream-json harness)",
        prompt_mode="flag",
        prompt_flag="-p",
        # Served by the specialized ClaudeWorker, which owns the protocol flags
        # (-p, --output-format stream-json, --permission-prompts none, isolation).
        # common_args here are extra user flags appended after the executable.
        common_args=(),
        readonly_args=("--permission-mode", "plan"),
        write_args=("--permission-mode", "acceptEdits"),
        auto_permission_args=("--dangerously-skip-permissions",),
        model_flag="--model",
        output_format="json_document",
        env_prefixes=("ANTHROPIC_", "CLAUDE_"),
    ),
    "cursor": _profile(
        name="cursor",
        command="grok",
        # Grok Build ships as ``grok`` and ``agent``. ``cursor`` is only the editor.
        command_fallbacks=("agent",),
        description="Cursor (Grok Build)",
        prompt_mode="flag",
        prompt_flag="-p",
        common_args=("--output-format", "json"),
        readonly_args=("--permission-mode", "plan"),
        write_args=("--permission-mode", "acceptEdits"),
        auto_permission_args=("--always-approve",),
        cwd_flag="--cwd",
        model_flag="--model",
        output_format="json_document",
        env_prefixes=("GROK_", "XAI_", "CURSOR_"),
    ),
    "gemini": _profile(
        name="gemini",
        command="gemini",
        description="Google Gemini CLI",
        prompt_mode="flag",
        prompt_flag="-p",
        auto_permission_args=("--yolo",),
        model_flag="--model",
        output_format="text",
        env_prefixes=("GEMINI_", "GOOGLE_"),
    ),
    "opencode": _profile(
        name="opencode",
        command="opencode",
        description="OpenCode CLI",
        prompt_mode="positional",
        common_args=("run",),
        # Plan agent denies file edits; Build remains the write path.
        readonly_args=("--agent", "plan"),
        write_args=("--agent", "build"),
        model_flag="--model",
        output_format="text",
        env_prefixes=("OPENCODE_",),
    ),
    "workbuddy": _profile(
        name="workbuddy",
        command="workbuddy",
        command_fallbacks=("codebuddy", "cbc"),
        description="WorkBuddy Code / CodeBuddy headless CLI",
        prompt_mode="flag",
        prompt_flag="-p",
        common_args=("--output-format", "json"),
        readonly_args=("--permission-mode", "plan"),
        write_args=("--permission-mode", "acceptEdits"),
        auto_permission_args=("--dangerously-skip-permissions",),
        model_flag="--model",
        output_format="json_document",
        env_prefixes=("WORKBUDDY_", "CODEBUDDY_"),
    ),
    "aider": _profile(
        name="aider",
        command="aider",
        description="Aider coding agent",
        prompt_mode="flag",
        prompt_flag="--message",
        common_args=("--no-auto-commits", "--no-dirty-commits"),
        readonly_args=("--dry-run",),
        write_args=(),
        auto_permission_args=("--yes-always",),
        output_format="text",
        env_prefixes=("AIDER_", "OPENAI_", "ANTHROPIC_"),
    ),
    "goose": _profile(
        name="goose",
        command="goose",
        description="Block Goose CLI",
        prompt_mode="flag",
        prompt_flag="--text",
        common_args=("run", "-q"),
        output_format="text",
        env_prefixes=("GOOSE_",),
    ),
    "amp": _profile(
        name="amp",
        command="amp",
        description="Amp CLI",
        prompt_mode="flag",
        prompt_flag="--execute",
        auto_permission_args=("--yolo",),
        output_format="text",
        env_prefixes=("AMP_",),
    ),
    "copilot": _profile(
        name="copilot",
        command="copilot",
        description="GitHub Copilot CLI",
        # Flag mode keeps -p adjacent to the prompt when auto-permission args are inserted.
        prompt_mode="flag",
        prompt_flag="-p",
        auto_permission_args=("--yolo",),
        output_format="text",
        env_prefixes=("GH_", "GITHUB_", "COPILOT_"),
    ),
    "kimi": _profile(
        name="kimi",
        command="kimi",
        description="Moonshot Kimi Code CLI",
        prompt_mode="flag",
        prompt_flag="-p",
        auto_permission_args=("--yolo",),
        output_format="text",
        env_prefixes=("KIMI_", "MOONSHOT_"),
    ),
    "qwen": _profile(
        name="qwen",
        command="qwen",
        description="Qwen Code CLI",
        prompt_mode="flag",
        prompt_flag="-p",
        output_format="text",
        env_prefixes=("QWEN_", "DASHSCOPE_"),
    ),
    "droid": _profile(
        name="droid",
        command="droid",
        description="Factory Droid CLI",
        prompt_mode="positional",
        common_args=("exec",),
        output_format="text",
        env_prefixes=("FACTORY_", "DROID_"),
    ),
    "antigravity": _profile(
        name="antigravity",
        command="agy",
        command_fallbacks=("antigravity",),
        description="Google Antigravity (agy CLI / native agentapi)",
        prompt_mode="flag",
        prompt_flag="-p",
        model_flag="--model",
        output_format="text",
        env_prefixes=("ANTIGRAVITY_", "AGY_"),
    ),
    "crush": _profile(
        name="crush",
        command="crush",
        description="Charm Crush CLI",
        prompt_mode="positional",
        common_args=("run",),
        auto_permission_args=("--yolo",),
        output_format="text",
        env_prefixes=("CRUSH_",),
    ),
    "pi": _profile(
        name="pi",
        command="pi",
        description="Pi agent CLI",
        # -p/--print is a boolean (run once and exit); the prompt is positional.
        prompt_mode="positional",
        common_args=("-p",),
        # Pi has no approval system and enables bash/edit/write by default;
        # --tools replaces that set, and --no-mcp drops MCP tools it keeps.
        readonly_args=("--tools", "read,grep,find,ls", "--no-mcp"),
        output_format="text",
        env_prefixes=("PI_",),
    ),
    "codex-cli": _profile(
        # Escape hatch that still uses GenericCliWorker + plain ``codex exec``
        # without LightWorker's gateway injection — useful for stock OpenAI login.
        name="codex-cli",
        command="codex",
        description="Stock Codex CLI without LightWorker gateway injection",
        prompt_mode="stdin",
        common_args=("exec", "--json", "--ephemeral"),
        readonly_args=("--sandbox", "read-only"),
        write_args=("--sandbox", "workspace-write"),
        cwd_flag="--cd",
        model_flag="--model",
        output_format="json_ndjson",
        gatewayless=True,
        env_prefixes=("OPENAI_", "CODEX_"),
    ),
    "dsh": _profile(
        name="dsh",
        command="dsh",
        description="DeepSeek Harness one-shot CLI",
        # ``dsh headless`` reads the task from stdin when "-" is passed.
        prompt_mode="stdin",
        common_args=("headless", "--json"),
        # Headless sessions have no human approval channel, so approvals must be
        # "never"; each permission preset is enforced by the CLI itself.
        readonly_args=("--permission-mode", "read-only", "--approval-policy", "never"),
        write_args=("--permission-mode", "workspace-write", "--approval-policy", "never"),
        output_format="json_ndjson",
        gatewayless=True,
        env_prefixes=("DEEPSEEK_", "DSH_"),
    ),
    "grok": _profile(
        name="grok",
        command="grok",
        command_fallbacks=("agent",),
        description="Grok Build CLI",
        prompt_mode="flag",
        prompt_flag="-p",
        common_args=("--output-format", "json"),
        readonly_args=("--permission-mode", "plan"),
        write_args=("--permission-mode", "acceptEdits"),
        auto_permission_args=("--always-approve",),
        cwd_flag="--cwd",
        model_flag="--model",
        output_format="json_document",
        env_prefixes=("GROK_", "XAI_"),
    ),
    "continue": _profile(
        name="continue",
        command="cn",
        command_fallbacks=("continue",),
        description="Continue CLI",
        prompt_mode="flag",
        prompt_flag="-p",
        output_format="text",
        env_prefixes=("CONTINUE_",),
    ),
    "rovo": _profile(
        name="rovo",
        command="acli",
        description="Atlassian Rovo Dev CLI",
        prompt_mode="positional",
        common_args=("rovodev", "run"),
        output_format="text",
        env_prefixes=("ATLASSIAN_", "ROVO_"),
    ),
}


def builtin_harness_names() -> frozenset[str]:
    return SPECIALIZED_HARNESSES | frozenset(BUILTIN_PROFILES)


def merge_agent_profiles(
    overrides: dict[str, dict[str, Any]] | None = None,
) -> dict[str, AgentProfile]:
    """Return builtin profiles with optional ``[agents.*]`` overrides applied."""
    profiles = {name: replace(profile) for name, profile in BUILTIN_PROFILES.items()}
    if not overrides:
        return profiles
    for name, raw in overrides.items():
        key = str(name).strip().lower()
        if not key or key in SPECIALIZED_HARNESSES:
            raise ValueError(
                f"Agent profile {key!r} conflicts with a specialized harness; "
                "configure codex/zcode under [runner] instead"
            )
        if not isinstance(raw, dict):
            raise ValueError(f"[agents.{key}] must be a table")
        base = profiles.get(key, AgentProfile(name=key, command=key))
        profiles[key] = _apply_override(base, raw)
    return profiles


def _as_str_tuple(value: object, field_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a string or array of strings")
    return tuple(str(item) for item in value)


def _apply_override(base: AgentProfile, raw: dict[str, Any]) -> AgentProfile:
    allowed = {
        "command",
        "description",
        "prompt_mode",
        "prompt_flag",
        "common_args",
        "readonly_args",
        "write_args",
        "auto_permission_args",
        "cwd_flag",
        "model_flag",
        "output_format",
        "gatewayless",
        "env_prefixes",
        "allow_auto_permissions",
        "allow_unenforced_readonly",
        "enabled",
        "command_fallbacks",
    }
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ValueError(f"Unknown agent profile fields: {unknown}")
    kwargs: dict[str, Any] = {"name": base.name}
    for field_name in allowed:
        if field_name not in raw:
            kwargs[field_name] = getattr(base, field_name)
            continue
        value = raw[field_name]
        if field_name in {
            "common_args",
            "readonly_args",
            "write_args",
            "auto_permission_args",
            "env_prefixes",
            "command_fallbacks",
        }:
            kwargs[field_name] = _as_str_tuple(value, field_name)
        elif field_name in {"gatewayless", "allow_auto_permissions", "allow_unenforced_readonly", "enabled"}:
            if not isinstance(value, bool):
                raise ValueError(f"{field_name} must be a TOML boolean (true/false)")
            kwargs[field_name] = value
        elif field_name in {"prompt_flag", "cwd_flag", "model_flag"}:
            kwargs[field_name] = None if value in (None, "") else str(value)
        else:
            kwargs[field_name] = str(value)
    prompt_mode = str(kwargs["prompt_mode"])
    if prompt_mode not in {"positional", "flag", "stdin"}:
        raise ValueError("prompt_mode must be positional, flag, or stdin")
    output_format = str(kwargs["output_format"])
    if output_format not in {"text", "json_document", "json_ndjson"}:
        raise ValueError("output_format must be text, json_document, or json_ndjson")
    if prompt_mode == "flag" and not kwargs.get("prompt_flag"):
        raise ValueError("prompt_flag is required when prompt_mode is flag")
    if not kwargs.get("command"):
        raise ValueError("command is required")
    # GenericCliWorker does not yet inject OpenAI-compatible gateway credentials
    # or provider overrides; refuse gateway-backed profiles until that lands.
    if not kwargs.get("gatewayless", True):
        raise ValueError(
            f"Agent profile {base.name!r} sets gatewayless=false, but LightWorker "
            "only supports gateway-less generic CLIs today; use the codex harness "
            "for gateway routing"
        )
    return AgentProfile(**kwargs)


def known_harnesses(profiles: dict[str, AgentProfile] | None = None) -> frozenset[str]:
    names = set(SPECIALIZED_HARNESSES)
    source = profiles if profiles is not None else BUILTIN_PROFILES
    names.update(name for name, profile in source.items() if profile.enabled)
    return frozenset(names)


def is_gatewayless_harness(
    harness: str,
    profiles: dict[str, AgentProfile] | None = None,
) -> bool:
    if harness == "zcode":
        return True
    if harness == "codex":
        return False
    source = profiles if profiles is not None else BUILTIN_PROFILES
    profile = source.get(harness)
    return bool(profile and profile.gatewayless)


def readonly_unsupported_message(profile: AgentProfile) -> str:
    return (
        f"Harness {profile.name!r} cannot enforce read-only flags on this route. "
        "Use an approved execute task in an isolated worktree, or set "
        f"[agents.{profile.name}] allow_unenforced_readonly = true to accept a "
        "prompt-only restriction"
    )


def managed_model_marker(harness: str) -> str:
    return f"{harness}-managed"
