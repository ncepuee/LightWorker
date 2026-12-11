"""Native Claude Code harness.

``ClaudeWorker`` drives ``claude -p`` through its streaming protocol
(``--output-format stream-json --verbose``) instead of the single JSON
document used by generic CLI profiles. That gives LightWorker the same depth
of integration it has with Codex:

* live, compact ``claude.*`` events (init, assistant turns, tool results);
* the backend ``session_id`` and the model Claude Code actually served,
  audited against the requested model (``worker.route_observed``);
* token, prompt-cache and cost telemetry from the terminal ``result`` event,
  mapped onto LightWorker's ``worker.usage`` cache metrics;
* Claude Code's error envelope (``is_error`` / ``api_error`` / error
  subtypes) surfaced as a real task failure instead of an empty result;
* least-privilege launches: plan mode plus a tool denylist for read-only
  tasks, no permission prompts, isolation from the user's hooks, plugins and
  MCP servers, and none of the parent session's ``CLAUDE_CODE_*`` coupling.

The prompt goes over stdin so large Context Packs never hit the Windows
command-line length limit.
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .agent_profiles import AgentProfile, readonly_unsupported_message
from .claude_integration import claude_auth_status, claude_command_prefix, strip_parent_session
from .config import Config
from .models import RunResult, TaskSpec
from .worker import (
    CancelCheck,
    EventCallback,
    GenericCliWorker,
    PidCallback,
    _native_cli_environment,
    _reader,
    _terminate_process_tree,
    build_prompt,
    extract_session_id,
    normalize_worker_result,
    parse_json_candidate,
    prompt_metadata,
    redact_text,
    redact_value,
    sha256_text,
)


CLAUDE_HARNESS = "claude"
CLAUDE_PROTOCOL = "stream-json"
# Defense in depth on top of ``--permission-mode plan`` for read-only tasks.
CLAUDE_READONLY_DISALLOWED_TOOLS = "Edit,Write,NotebookEdit"
_MODEL_FAMILIES = ("fable", "opus", "sonnet", "haiku")
_SYNTHETIC_MODELS = {"<synthetic>", ""}
# A longer served id is the same model only when the extra part is an Anthropic
# dated snapshot, for example ``claude-sonnet-4-5-20250929``. A later release
# such as ``claude-sonnet-4-5`` is not a snapshot of ``claude-sonnet-4``.
_DATED_SNAPSHOT_SUFFIX = re.compile(r"(?:-\d{8})+$")
# Protocol flags ClaudeWorker owns; user ``common_args`` may not override them.
_OWNED_VALUE_FLAGS = {"--output-format", "--input-format"}
_OWNED_BARE_FLAGS = {"-p", "--print", "--verbose"}
_INIT_FIELDS = (
    "session_id",
    "model",
    "permissionMode",
    "cwd",
    "tools",
    "mcp_servers",
    "claude_code_version",
    "apiKeySource",
    "output_style",
)
_MAX_EVENT_STRING = 4000


def claude_environment(cfg: Config, prefixes: tuple[str, ...]) -> dict[str, str]:
    """Least-privilege env that keeps Claude credentials but drops host coupling."""
    return strip_parent_session(_native_cli_environment(cfg, prefixes=prefixes))


def _token(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def claude_usage(usage: Any) -> dict[str, Any] | None:
    """Map Anthropic usage onto LightWorker's cache metrics.

    Anthropic reports ``input_tokens`` *excluding* cache reads and cache
    writes, so the total prompt is the sum of all three; only cache reads are
    hits.  Returns ``None`` for empty or zero-token usage (e.g. auth errors).
    """
    if not isinstance(usage, dict):
        return None
    fresh = _token(usage.get("input_tokens"))
    if fresh is None:
        return None
    cache_read = _token(usage.get("cache_read_input_tokens")) or 0
    cache_write = _token(usage.get("cache_creation_input_tokens")) or 0
    output = _token(usage.get("output_tokens")) or 0
    total_input = fresh + cache_read + cache_write
    if total_input <= 0:
        return None
    return {
        "input_tokens": total_input,
        "cached_input_tokens": cache_read,
        "uncached_input_tokens": fresh + cache_write,
        "cache_creation_input_tokens": cache_write,
        "output_tokens": output,
        "total_tokens": total_input + output,
        "cache_hit_rate": round(cache_read / total_input, 6),
    }


def _matches_requested_model(requested_base: str, observed_text: str) -> bool:
    """True for an exact id, or the same id plus one or more ``-YYYYMMDD`` suffixes."""
    if observed_text == requested_base:
        return True
    prefix = requested_base + "-"
    if not observed_text.startswith(prefix):
        return False
    return _DATED_SNAPSHOT_SUFFIX.fullmatch(observed_text[len(requested_base):]) is not None


def claude_route_verification(requested: str | None, observed: str | None) -> str:
    """Compare a requested ``--model`` (id or alias) with the served model.

    An exact id matches. A longer served id matches only when the remainder is
    a dated snapshot such as ``-20250929``. ``claude-sonnet-4`` observed as
    ``claude-sonnet-4-5`` is a different release and a mismatch.
    """
    observed_text = (observed or "").strip().lower()
    if observed_text in _SYNTHETIC_MODELS:
        return "unverified"
    requested_text = (requested or "").strip().lower()
    if not requested_text or requested_text.endswith("-managed"):
        return "unverified"
    requested_base = re.sub(r"\[[^\]]*\]$", "", requested_text)
    if _matches_requested_model(requested_base, observed_text):
        return "verified"
    if requested_base in _MODEL_FAMILIES:
        family = re.search(rf"(?:^|[-_./]){requested_base}(?:[-_./]|$)", observed_text)
        return "verified" if family else "mismatch"
    if "claude" in requested_base or "/" in requested_base or "." in requested_base:
        return "mismatch"
    # Aliases such as "default", "best" or "opusplan" cannot be checked here.
    return "unverified"


def claude_result_error(event: dict[str, Any]) -> str | None:
    """Explain a ``result`` event that ended in an error, else ``None``."""
    subtype = str(event.get("subtype") or "")
    if subtype == "success" and not event.get("is_error"):
        return None
    if event.get("stop_reason") == "refusal":
        base = "Claude declined the task (refusal)"
    elif subtype == "error_max_budget_usd":
        base = "Claude Code stopped: the claude_max_budget_usd budget was reached"
    elif subtype == "error_max_turns":
        base = "Claude Code stopped: the maximum number of turns was reached"
    elif subtype == "error_max_structured_output_retries":
        base = "Claude Code could not produce output matching the result schema"
    elif subtype == "error_during_execution":
        base = "Claude Code failed during execution"
    else:
        base = "Claude Code reported an error"
    details: list[str] = []
    text = event.get("result")
    if isinstance(text, str) and text.strip():
        details.append(text.strip()[:500])
    errors = event.get("errors")
    if isinstance(errors, list):
        details.extend(str(item)[:300] for item in errors if str(item).strip())
    for key in ("api_error", "api_error_status", "terminal_reason"):
        value = event.get(key)
        if value not in (None, ""):
            details.append(f"{key}={value}")
    message = f"{base}: {'; '.join(details)}" if details else base
    return redact_text(message)


def claude_schema_argument(schema_text: str) -> str:
    """Compact JSON Schema for ``--json-schema``.

    Claude Code's validator only loads its default dialect and rejects
    ``"$schema": ".../draft/2020-12/schema"`` outright, so the dialect
    declaration is dropped; LightWorker's schemas use no 2020-12-only keywords.
    """
    try:
        schema = json.loads(schema_text)
    except json.JSONDecodeError:
        return schema_text.strip()
    if isinstance(schema, dict):
        schema.pop("$schema", None)
    return json.dumps(schema, ensure_ascii=False, separators=(",", ":"))


def _truncate(value: Any) -> Any:
    if isinstance(value, str):
        if len(value) > _MAX_EVENT_STRING:
            return value[:_MAX_EVENT_STRING] + f"…[truncated {len(value) - _MAX_EVENT_STRING} chars]"
        return value
    if isinstance(value, list):
        return [_truncate(item) for item in value]
    if isinstance(value, dict):
        return {key: _truncate(item) for key, item in value.items()}
    return value


def _event_name(event: dict[str, Any]) -> str:
    kind = str(event.get("type") or "event")
    subtype = event.get("subtype")
    if kind == "system" and isinstance(subtype, str) and subtype:
        return f"claude.system.{subtype}"
    return f"claude.{kind}"


def _compact_event(event: dict[str, Any]) -> dict[str, Any]:
    if event.get("type") == "system" and event.get("subtype") == "init":
        compact = {key: event[key] for key in _INIT_FIELDS if key in event}
        servers = compact.get("mcp_servers")
        if isinstance(servers, list):
            compact["mcp_servers"] = [
                {"name": item.get("name"), "status": item.get("status")}
                for item in servers
                if isinstance(item, dict)
            ]
        return compact
    return _truncate(event)


def _served_model(event: dict[str, Any]) -> str | None:
    if event.get("type") == "system" and event.get("subtype") == "init":
        value = event.get("model")
    elif event.get("type") == "assistant" and isinstance(event.get("message"), dict):
        value = event["message"].get("model")
    else:
        return None
    if isinstance(value, str) and value.strip() and value.strip() not in _SYNTHETIC_MODELS:
        return value.strip()
    return None


def _permission_denials(event: dict[str, Any]) -> list[str]:
    denials = event.get("permission_denials")
    if not isinstance(denials, list):
        return []
    return [
        str(item.get("tool_name") or "unknown")
        for item in denials
        if isinstance(item, dict)
    ]


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


class ClaudeWorker(GenericCliWorker):
    """Specialized worker for the Anthropic Claude Code CLI."""

    def __init__(self, cfg: Config, profile: AgentProfile | None = None):
        super().__init__(cfg, profile or cfg.agent_profiles[CLAUDE_HARNESS])

    # -- command line ----------------------------------------------------------

    def _command_prefix(self) -> list[str] | None:
        for candidate in (self.profile.command, *self.profile.command_fallbacks):
            prefix = claude_command_prefix(candidate)
            if prefix:
                return prefix
        return None

    def _extra_args(self) -> list[str]:
        """User ``common_args`` minus the protocol flags ClaudeWorker owns."""
        extras: list[str] = []
        skip_value = False
        for arg in self.profile.common_args:
            if skip_value:
                skip_value = False
                continue
            flag = arg.split("=", 1)[0]
            if flag in _OWNED_VALUE_FLAGS:
                skip_value = "=" not in arg
                continue
            if arg in _OWNED_BARE_FLAGS:
                continue
            extras.append(arg)
        return extras

    def _isolation_args(self) -> list[str]:
        mode = self.cfg.claude_isolation
        if mode == "full":
            return ["--safe-mode", "--strict-mcp-config"]
        if mode == "mcp":
            return ["--strict-mcp-config"]
        return []

    def _build_args(
        self,
        spec: TaskSpec,
        cwd: str,
        prompt: str,
        *,
        prompt_file: Path | None = None,
        schema_text: str | None = None,
    ) -> tuple[list[str], str | None]:
        del cwd, prompt_file  # Popen sets cwd; the prompt always goes on stdin.
        prefix = self._command_prefix()
        if not prefix:
            raise FileNotFoundError(self.profile.command)
        args = [
            *prefix,
            *self._extra_args(),
            "-p",
            "--output-format",
            CLAUDE_PROTOCOL,
            "--verbose",
            "--permission-prompts",
            "none",
            *self._mode_args(spec),
        ]
        if not self._is_write_task(spec):
            args.extend(["--disallowedTools", CLAUDE_READONLY_DISALLOWED_TOOLS])
        args.extend(self._isolation_args())
        if not self.cfg.claude_session_persistence:
            args.append("--no-session-persistence")
        # Execute tasks run in per-task worktrees; keep cwd/git status out of
        # the system prompt so Claude's prompt cache survives across tasks.
        args.append("--exclude-dynamic-system-prompt-sections")
        # Only an explicitly requested model reaches --model; route fields
        # (``claude-managed`` marker, gateway models) are never forwarded.
        model = spec.requested_model
        if self.profile.model_flag and model and not str(model).endswith("-managed"):
            args.extend([self.profile.model_flag, str(model)])
        if spec.requested_reasoning_effort:
            args.extend(["--effort", str(spec.requested_reasoning_effort)])
        if self.cfg.claude_max_budget_usd > 0:
            args.extend(["--max-budget-usd", f"{self.cfg.claude_max_budget_usd:g}"])
        if schema_text:
            args.extend(["--json-schema", claude_schema_argument(schema_text)])
        return args, prompt

    def _environment(self) -> dict[str, str]:
        return claude_environment(self.cfg, self.profile.env_prefixes)

    # -- doctor ------------------------------------------------------------------

    def auth_status(self) -> dict[str, Any] | None:
        """``claude auth status`` summary (cached briefly; never key material)."""
        prefix = self._command_prefix()
        return claude_auth_status(prefix) if prefix else None

    # -- execution -------------------------------------------------------------

    def run(
        self,
        task_id: str,
        spec: TaskSpec,
        cwd: str | Path,
        on_event: EventCallback,
        on_pid: PidCallback,
        is_cancelled: CancelCheck,
    ) -> RunResult:
        if not self._is_write_task(spec) and not self.profile.supports_readonly():
            return RunResult(status="failed", error=readonly_unsupported_message(self.profile))
        resolved_cwd = str(Path(cwd).resolve())
        result_path = self.cfg.results_dir / f"{task_id}.json"
        raw_path = self.cfg.results_dir / f"{task_id}.raw.txt" if self.cfg.retain_redacted_raw_results else None
        self.cfg.results_dir.mkdir(parents=True, exist_ok=True)
        schema_name = "plan.schema.json" if spec.kind == "plan" else "result.schema.json"
        schema_path = self.cfg.schemas_dir / schema_name
        output_schema_text = None
        if schema_path.exists():
            try:
                output_schema_text = json.dumps(
                    json.loads(schema_path.read_text(encoding="utf-8")),
                    ensure_ascii=False,
                    indent=2,
                )
            except (OSError, json.JSONDecodeError):
                output_schema_text = None
        prompt = build_prompt(spec, execution_workspace=resolved_cwd, output_schema_text=output_schema_text)
        metadata = prompt_metadata(spec, prompt, schema_path)
        try:
            args, stdin_text = self._build_args(spec, resolved_cwd, prompt, schema_text=output_schema_text)
        except FileNotFoundError:
            return RunResult(
                status="failed",
                error=f"Claude Code command not found: {self.profile.command}",
            )
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        kwargs: dict[str, Any] = {
            "cwd": resolved_cwd,
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
            "creationflags": creationflags,
            "env": self._environment(),
        }
        if os.name != "nt":
            kwargs["start_new_session"] = True
        try:
            process = subprocess.Popen(args, **kwargs)
        except OSError as exc:
            return RunResult(status="failed", error=f"Failed to launch Claude Code: {exc}")

        def emit(event_type: str, payload: dict[str, Any]) -> None:
            try:
                on_event(event_type, payload)
            except BaseException:
                _terminate_process_tree(process)
                raise

        requested_model = spec.requested_model
        try:
            on_pid(process.pid)
            emit("worker.prompt", {
                **metadata,
                "harness": CLAUDE_HARNESS,
                "command": args[0],
                "protocol": CLAUDE_PROTOCOL,
                "isolation": self.cfg.claude_isolation,
                "requested_model": requested_model,
            })
            assert process.stdin is not None
            process.stdin.write(stdin_text or "")
            process.stdin.close()
        except BaseException:
            _terminate_process_tree(process)
            raise

        output: queue.Queue[tuple[str, str]] = queue.Queue()
        threads = [
            threading.Thread(target=_reader, args=(process.stdout, "stdout", output), daemon=True),
            threading.Thread(target=_reader, args=(process.stderr, "stderr", output), daemon=True),
        ]
        for thread in threads:
            thread.start()
        started = time.monotonic()
        session_id: str | None = None
        init_model: str | None = None
        observed_model: str | None = None
        result_event: dict[str, Any] | None = None
        stderr_tail: list[str] = []
        cancelled = False
        timed_out = False
        while process.poll() is None or any(thread.is_alive() for thread in threads) or not output.empty():
            if is_cancelled() and process.poll() is None:
                cancelled = True
                _terminate_process_tree(process)
            if time.monotonic() - started > spec.timeout_seconds and process.poll() is None:
                timed_out = True
                _terminate_process_tree(process)
            try:
                source, line = output.get(timeout=0.1)
            except queue.Empty:
                continue
            if not line:
                continue
            if source != "stdout":
                safe_line = redact_text(line)
                stderr_tail = [*stderr_tail[-4:], safe_line]
                emit("worker.stderr", {"text": safe_line})
                continue
            try:
                event = redact_value(json.loads(line))
            except json.JSONDecodeError:
                emit("worker.stdout", {"text": redact_text(line)})
                continue
            if not isinstance(event, dict):
                emit("worker.stdout", {"text": redact_text(line)})
                continue
            if event.get("type") == "stream_event":
                continue  # partial deltas; only requested with --include-partial-messages
            name = _event_name(event)
            emit(name, _compact_event(event))
            if session_id is None:
                session_id = extract_session_id(event)
            served = _served_model(event)
            if served:
                if event.get("type") == "system":
                    init_model = init_model or served
                elif observed_model is None:
                    observed_model = served
                    emit("worker.route_observed", {
                        "model": served,
                        "source_event_type": name,
                        "requested_model": requested_model,
                        "verification": claude_route_verification(requested_model, served),
                    })
            if event.get("type") == "result":
                result_event = event
                for tool in _permission_denials(event):
                    emit("claude.permission_denied", {"tool_name": tool, "kind": spec.kind})
        exit_code = process.wait()

        if observed_model is None and init_model:
            observed_model = init_model
            emit("worker.route_observed", {
                "model": init_model,
                "source_event_type": "claude.system.init",
                "requested_model": requested_model,
                "verification": claude_route_verification(requested_model, init_model),
            })
        verification = claude_route_verification(requested_model, observed_model)

        raw = ""
        cost_usd: float | None = None
        denials: list[str] = []
        if result_event is not None:
            session_id = extract_session_id(result_event) or session_id
            structured = result_event.get("structured_output")
            if isinstance(structured, dict):
                raw = json.dumps(structured, ensure_ascii=False)
            elif isinstance(result_event.get("result"), str):
                raw = str(result_event["result"])
            cost_usd = _number(result_event.get("total_cost_usd"))
            denials = _permission_denials(result_event)
            usage = claude_usage(result_event.get("usage"))
            if usage is not None:
                emit("worker.usage", {
                    **usage,
                    "event_id": result_event.get("uuid"),
                    "source_event_type": "claude.result",
                    "model": observed_model or spec.model,
                    "upstream_model": observed_model,
                    "gateway": CLAUDE_HARNESS,
                    "route_verification": verification,
                    "cost_usd": cost_usd,
                    "num_turns": result_event.get("num_turns"),
                    "duration_ms": result_event.get("duration_ms"),
                    "cache_cohort": spec.cache_cohort,
                    "cache_cohort_sha256": metadata["cache_cohort_sha256"],
                    "cache_warm_window_seconds": self.cfg.cache_warm_window_seconds,
                    "context_pack_sha256": spec.context_pack_hash,
                    "context_pack_bytes": metadata["context_pack_bytes"],
                    "prompt_protocol": metadata["protocol"],
                })

        safe_raw = redact_text(raw)
        if raw_path:
            raw_path.write_text(safe_raw, encoding="utf-8")
        raw_reference = str(raw_path) if raw_path else None
        emit("worker.schema_raw_saved" if raw_path else "worker.schema_raw_discarded", {
            "path": raw_reference,
            "bytes": len(safe_raw.encode("utf-8")),
            "sha256": sha256_text(safe_raw),
            "redacted": True,
            "retained": bool(raw_path),
            "harness": CLAUDE_HARNESS,
        })

        def failed(error: str, status: str = "failed") -> RunResult:
            return RunResult(
                status=status,
                error=error,
                exit_code=exit_code,
                result_path=raw_reference,
                session_id=session_id,
            )

        if cancelled:
            return failed("Task was cancelled", status="cancelled")
        if timed_out:
            return failed("Task timed out")
        if result_event is not None:
            error = claude_result_error(result_event)
            if error:
                return failed(error)
        if exit_code != 0 or result_event is None:
            detail = f": {stderr_tail[-1]}" if stderr_tail else ""
            if result_event is None and exit_code == 0:
                return failed(f"Claude Code produced no result event{detail}")
            return failed(f"Claude Code exited with code {exit_code}{detail}")

        result = parse_json_candidate(raw)
        parse_failed = result is None
        if result is None:
            if spec.kind == "plan" or not raw.strip():
                return failed("Claude Code produced no parsable result")
            result = {
                "status": "failed",
                "summary": safe_raw.strip() if raw_path else "Worker returned text instead of the required JSON schema",
                "evidence": [],
                "changed_files": [],
                "tests": [],
                "risks": ["Worker returned text instead of the required JSON schema"],
                "followups": ["Use an independent reviewer when structured evidence is required"],
            }
        if spec.kind == "plan":
            result = redact_value(result)
            result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            emit("worker.schema_validated", {"schema_status": "valid", "kind": "plan", "harness": CLAUDE_HARNESS})
            return RunResult(status="completed", result=result, exit_code=exit_code, result_path=str(result_path), session_id=session_id)
        result = normalize_worker_result(result)
        if parse_failed:
            result["schema_valid"] = False
            result["schema_status"] = "invalid"
            result["raw_json"] = {"text": safe_raw.strip()}
        result.update({
            "raw_result_path": raw_reference,
            "harness": CLAUDE_HARNESS,
            "route_verification": verification,
            "observed_model": observed_model,
            "cost_usd": cost_usd,
            "num_turns": result_event.get("num_turns"),
            "duration_ms": result_event.get("duration_ms"),
            "permission_denials": denials,
        })
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        schema_status = str(result["schema_status"])
        emit(
            "worker.schema_normalized" if schema_status == "normalized" else (
                "worker.schema_validated" if schema_status == "valid" else "worker.schema_invalid"
            ),
            {"schema_status": schema_status, "schema_valid": bool(result["schema_valid"]), "harness": CLAUDE_HARNESS},
        )
        return RunResult(
            status="completed",
            result=result,
            exit_code=exit_code,
            result_path=str(result_path),
            session_id=session_id,
        )
