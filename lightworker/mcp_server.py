from __future__ import annotations

import io
import json
import sys
from typing import Any, Callable

from . import __version__
from .cache import CACHE_WINDOW_MAX_SECONDS
from .config import Config, load_config, require_boolean
from .policy import PolicyError
from .scheduler import Scheduler
from .service import LightWorkerService
from .store import TaskStore


LITE_TOOLS: list[dict[str, Any]] = [
    {
        "name": "run_open",
        "description": "Open a durable coordination Run (or resume an existing run_id) and list ready local CLI agents.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "objective": {"type": "string", "description": "Overall goal for this Run."},
                "workspace": {"type": "string", "description": "Absolute path to the local project directory."},
                "run_id": {"type": "string", "description": "Optional existing run_id to resume."},
            },
            "required": ["objective", "workspace"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "worker_spawn",
        "description": "Spawn one or more parallel or dependency-chained workers into a Run. Read-only by default; write workers use an isolated git worktree and wait at an approval gate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string"},
                "tasks": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 12,
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string", "description": "Short human-readable worker title."},
                            "spec": {"type": "string", "description": "Clear, bounded instruction for this worker."},
                            "agent": {"type": "string", "description": "Optional CLI harness (claude, codex, zcode, cursor, opencode, …). Auto-selected if omitted."},
                            "mode": {
                                "type": "string",
                                "enum": ["readonly", "review", "write"],
                                "default": "readonly",
                                "description": "readonly=explore, review=independent verify, write=edit in isolated git worktree behind approval gate.",
                            },
                            "depends_on": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Sibling titles/names in this batch or existing task_ids in the same Run.",
                            },
                            "model": {"type": "string", "description": "Optional model override."},
                            "effort": {"type": "string", "enum": ["low", "medium", "high", "xhigh", "max"]},
                            "allowed_paths": {"type": "array", "items": {"type": "string"}},
                            "success_criteria": {"type": "array", "items": {"type": "string"}},
                            "timeout_seconds": {"type": "integer", "minimum": 10, "maximum": 86400},
                        },
                        "required": ["title", "spec"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["run_id", "tasks"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "run_check",
        "description": "Check or wait (up to 55s) for new Run inbox messages (worker_done, gate, decision, note) and return a compact status receipt with next_action.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string"},
                "wait_seconds": {"type": "number", "minimum": 0, "maximum": 55, "default": 0},
                "peek": {"type": "boolean", "default": False, "description": "Read inbox without marking messages consumed."},
                "include_read": {"type": "boolean", "default": False, "description": "Include already-read inbox messages."},
            },
            "required": ["run_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "worker_read",
        "description": "Read one worker's structured findings (summary, changed_files, evidence, tests, risks, error). Pass full=true for events and route audit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "full": {"type": "boolean", "default": False},
            },
            "required": ["task_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "gate_decide",
        "description": "Respond to a pending write approval gate: deny with a reason, or approve when allow_coordinator_gate_approve is enabled in config.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "decision": {"type": "string", "enum": ["approve", "deny"]},
                "reason": {"type": "string"},
            },
            "required": ["task_id", "decision"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "worker_control",
        "description": "Cancel an active worker, or retry a terminal worker (optionally switching CLI agent, model, effort, or refined spec).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "action": {"type": "string", "enum": ["cancel", "retry"]},
                "agent": {"type": "string"},
                "model": {"type": "string"},
                "effort": {"type": "string", "enum": ["low", "medium", "high", "xhigh", "max"]},
                "spec": {"type": "string"},
            },
            "required": ["task_id", "action"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False},
    },
    {
        "name": "run_note",
        "description": "Post a short coordination note or handoff message into a Run's durable inbox (visible in Web Workbench).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string"},
                "body": {"type": "string", "maxLength": 4000},
                "task_id": {"type": "string"},
                "subject": {"type": "string", "maxLength": 160},
            },
            "required": ["run_id", "body"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
]

TOOLS: list[dict[str, Any]] = [
    {
        "name": "orchestrate",
        "description": "Queue a bounded Lead Codex planning run. It creates a dependency-aware task graph and automatically dispatches allowed child tasks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "objective": {"type": "string"},
                "workspace": {"type": "string"},
                "mode": {
                    "type": "string",
                    "enum": ["plan_only", "auto_readonly", "auto_execute"],
                    "default": "auto_readonly",
                },
                "model": {"type": "string"},
                "profile": {"type": "string"},
                "gateway": {"type": "string"},
                "max_tasks": {"type": "integer", "minimum": 1, "maximum": 12},
                "template_id": {
                    "type": "string",
                    "description": "Optional guided-plan template (magentic_planner, mass_guided, …)",
                },
                "budget": {
                    "type": "object",
                    "properties": {
                        "max_concurrency": {"type": "integer", "minimum": 1},
                        "max_attempts": {"type": "integer", "minimum": 1},
                        "max_retries": {"type": "integer", "minimum": 0},
                        "max_escalations": {"type": "integer", "minimum": 0},
                    },
                    "additionalProperties": False,
                },
                "context_pack": {
                    "oneOf": [
                        {"type": "string", "maxLength": 32768},
                        {"type": "object", "properties": {"name": {"type": "string"}, "version": {"type": "string"}, "content": {"type": "string", "maxLength": 32768}}, "required": ["name", "version", "content"], "additionalProperties": False},
                    ]
                },
            },
            "required": ["objective", "workspace"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "delegate_task",
        "description": "Queue one bounded worker task. Explore/review are read-only; execute uses an isolated git worktree and may require approval.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "objective": {"type": "string"},
                "workspace": {"type": "string"},
                "kind": {"type": "string", "enum": ["explore", "execute", "review"]},
                "model": {"type": "string"},
                "profile": {"type": "string"},
                "gateway": {"type": "string"},
                "harness": {
                    "type": "string",
                    "description": "Worker harness: codex, zcode, or a configured agent profile (claude, cursor, antigravity, opencode, …)",
                },
                "execution_channel": {
                    "type": "string",
                    "enum": ["lightworker_worker", "native_subagent"],
                },
                "required_capabilities": {
                    "type": "array",
                    "uniqueItems": True,
                    "items": {"type": "string", "pattern": "^[a-z][a-z0-9_]{0,63}$"},
                },
                "reasoning_effort": {"type": "string", "enum": ["low", "medium", "high", "xhigh", "max"]},
                "mode": {"type": "string", "enum": ["plan_only", "auto_readonly", "auto_execute"]},
                "timeout_seconds": {"type": "integer", "minimum": 10, "maximum": 86400},
                "allowed_paths": {"type": "array", "items": {"type": "string"}},
                "prohibited_actions": {"type": "array", "items": {"type": "string"}},
                "success_criteria": {"type": "array", "items": {"type": "string"}},
                "dependencies": {"type": "array", "items": {"type": "string"}},
                "name": {"type": "string"},
                "parent_id": {"type": "string"},
                "root_id": {"type": "string"},
                "budget": {
                    "type": "object",
                    "properties": {
                        "max_concurrency": {"type": "integer", "minimum": 1},
                        "max_attempts": {"type": "integer", "minimum": 1},
                        "max_retries": {"type": "integer", "minimum": 0},
                        "max_escalations": {"type": "integer", "minimum": 0},
                    },
                    "additionalProperties": False,
                },
                "context_pack": {
                    "oneOf": [
                        {"type": "string", "maxLength": 32768},
                        {"type": "object", "properties": {"name": {"type": "string"}, "version": {"type": "string"}, "content": {"type": "string", "maxLength": 32768}}, "required": ["name", "version", "content"], "additionalProperties": False},
                    ]
                },
            },
            "required": ["objective", "workspace"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "delegate_batch",
        "description": "Queue up to the configured limit of already-decomposed worker tasks.",
        "inputSchema": {
            "type": "object",
            "properties": {"tasks": {"type": "array", "items": {"type": "object"}, "minItems": 1}},
            "required": ["tasks"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_task",
        "description": "Get one task, its dependencies, and structured result when available.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "claim_native_dispatches",
        "description": "Claim queued Codex-native tickets for this current host. For every ticket, call spawn_agent, then native_subagent_started. This is the real native bridge; it never runs codex exec as a fallback.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "host_id": {"type": "string", "minLength": 1, "maxLength": 128},
                "limit": {"type": "integer", "minimum": 1, "maximum": 12, "default": 3},
                "lease_seconds": {"type": "integer", "minimum": 15, "maximum": 3600, "default": 90},
            },
            "required": ["host_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "native_subagent_started",
        "description": "Acknowledge that the current Codex host spawned a native subagent for a claimed LightWorker ticket.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}, "lease_id": {"type": "string"}, "thread_id": {"type": "string", "minLength": 1, "maxLength": 256}},
            "required": ["task_id", "lease_id", "thread_id"], "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "native_subagent_event",
        "description": "Write a bounded native-thread progress event and refresh its dispatch lease while waiting with wait_threads.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}, "lease_id": {"type": "string"}, "event_type": {"type": "string", "pattern": "^native\\."}, "payload": {"type": "object"}},
            "required": ["task_id", "lease_id", "event_type"], "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "native_subagent_completed",
        "description": "Persist the terminal result returned by a native Codex subagent after wait_threads completes.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}, "lease_id": {"type": "string"}, "status": {"type": "string", "enum": ["completed", "failed", "cancelled", "blocked"]}, "result": {"type": "object"}, "error": {"type": "string"}},
            "required": ["task_id", "lease_id", "status"], "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_task_tree",
        "description": "List every task belonging to an orchestration root.",
        "inputSchema": {
            "type": "object",
            "properties": {"root_id": {"type": "string"}},
            "required": ["root_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "list_tasks",
        "description": "List recent tasks, optionally filtered by status.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 1000},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "wait_tasks",
        "description": "Wait up to 55 seconds for tasks to reach a terminal or approval state.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "timeout_seconds": {"type": "number", "minimum": 0, "maximum": 55},
            },
            "required": ["task_ids"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_events",
        "description": "Read append-only task events after an event cursor.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "after_id": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 2000},
            },
            "required": ["task_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_cache_metrics",
        "description": "Return materialized cold/warm cache telemetry and target status without scanning event JSON.",
        "inputSchema": {
            "type": "object",
            "properties": {"model": {"type": "string"}, "gateway": {"type": "string"}, "window_seconds": {"type": "integer", "minimum": 1, "maximum": CACHE_WINDOW_MAX_SECONDS}},
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "approve_task",
        "description": "Approve a pending task with its bound approval receipt when allow_coordinator_gate_approve is enabled.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "approval_id": {"type": "string"},
                "scope_digest": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
            },
            "required": ["task_id", "approval_id", "scope_digest"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "cancel_task",
        "description": "Cancel a queued or active task and terminate its worker process tree.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False},
    },
    {
        "name": "retry_fallback",
        "description": "Clone a failed read-only task onto its configured fallback gateway. Never falls back automatically.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "escalate_task",
        "description": "Create one budgeted read-only retry using a deeper worker profile. The original task remains unchanged.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}, "profile": {"type": "string"}},
            "required": ["task_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "doctor",
        "description": "Check local Codex, proxy ports, state paths, model allowlist, and concurrency.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "list_orchestration_templates",
        "description": "List built-in multi-agent orchestration templates (ADK/Magentic/Azure-inspired topologies).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_orchestration_template",
        "description": "Show one orchestration template by id.",
        "inputSchema": {
            "type": "object",
            "properties": {"template_id": {"type": "string"}},
            "required": ["template_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "run_orchestration_template",
        "description": "One-click run a researched orchestration template as a fixed DAG or guided planner.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "template_id": {"type": "string"},
                "objective": {"type": "string"},
                "workspace": {"type": "string"},
                "mode": {"type": "string", "enum": ["plan_only", "auto_readonly", "auto_execute"]},
                "harness": {"type": "string"},
                "model": {"type": "string"},
                "profile": {"type": "string"},
                "gateway": {"type": "string"},
                "max_tasks": {"type": "integer", "minimum": 1, "maximum": 12},
            },
            "required": ["template_id", "objective", "workspace"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
]


class MCPServer:
    def __init__(self, cfg: Config, *, lite: bool = False):
        self.cfg = cfg
        self.lite = lite
        self.store = TaskStore(cfg.db_path)
        self.scheduler = Scheduler(cfg, self.store)
        self.service = LightWorkerService(cfg, self.store, self.scheduler)
        lite_handlers: dict[str, Callable[[dict[str, Any]], Any]] = {
            "run_open": lambda a: self.service.runs.run_open(
                a["objective"], a["workspace"], run_id=a.get("run_id")
            ),
            "worker_spawn": lambda a: self.service.runs.worker_spawn(a["run_id"], a["tasks"]),
            "run_check": lambda a: self.service.runs.run_check(
                a["run_id"],
                wait_seconds=float(a.get("wait_seconds", 0)),
                peek=require_boolean(a.get("peek", False), "peek"),
                include_read=require_boolean(a.get("include_read", False), "include_read"),
            ),
            "worker_read": lambda a: self.service.runs.worker_read(
                a["task_id"], full=require_boolean(a.get("full", False), "full")
            ),
            "gate_decide": lambda a: self.service.runs.gate_decide(
                a["task_id"], a["decision"], reason=str(a.get("reason", ""))
            ),
            "worker_control": lambda a: self.service.runs.worker_control(
                a["task_id"],
                a["action"],
                agent=a.get("agent"),
                model=a.get("model"),
                effort=a.get("effort"),
                spec=a.get("spec"),
            ),
            "run_note": lambda a: self.service.runs.run_note(
                a["run_id"],
                a["body"],
                task_id=a.get("task_id"),
                subject=str(a.get("subject", "")),
            ),
        }
        full_handlers: dict[str, Callable[[dict[str, Any]], Any]] = {
            **lite_handlers,
            "orchestrate": lambda a: self.service.orchestrate(**a),
            "delegate_task": self.service.delegate_task,
            "delegate_batch": lambda a: self.service.delegate_batch(a["tasks"]),
            "list_orchestration_templates": lambda _a: self.service.list_orchestration_templates(),
            "get_orchestration_template": lambda a: self.service.get_orchestration_template(a["template_id"]),
            "run_orchestration_template": lambda a: self.service.run_orchestration_template(
                a["template_id"],
                a["objective"],
                a["workspace"],
                mode=a.get("mode"),
                harness=a.get("harness"),
                model=a.get("model"),
                profile=a.get("profile"),
                gateway=a.get("gateway"),
                max_tasks=a.get("max_tasks"),
            ),
            "claim_native_dispatches": lambda a: self.service.claim_native_dispatches(
                a["host_id"], int(a.get("limit", 3)), int(a.get("lease_seconds", 90))
            ),
            "native_subagent_started": lambda a: self.service.native_started(a["task_id"], a["lease_id"], a["thread_id"]),
            "native_subagent_event": lambda a: self.service.native_event(a["task_id"], a["lease_id"], a["event_type"], a.get("payload")),
            "native_subagent_completed": lambda a: self.service.native_completed(
                a["task_id"], a["lease_id"], a["status"], a.get("result"), a.get("error")
            ),
            "get_task": lambda a: self.service.task(a["task_id"]),
            "get_task_tree": lambda a: self.service.task_tree(a["root_id"]),
            "list_tasks": lambda a: self.service.list_tasks(a.get("status"), int(a.get("limit", 100))),
            "wait_tasks": lambda a: self.service.wait_tasks(a["task_ids"], float(a.get("timeout_seconds", 30))),
            "get_events": lambda a: self.service.events(a["task_id"], int(a.get("after_id", 0)), int(a.get("limit", 200))),
            "get_cache_metrics": lambda a: self.service.cache_metrics(a.get("model") or None, a.get("gateway"), int(a["window_seconds"]) if a.get("window_seconds") else None),
            "approve_task": lambda a: self.service.approve_from_coordinator(
                a["task_id"], a.get("approval_id"), a.get("scope_digest")
            ),
            "cancel_task": lambda a: self.service.cancel(a["task_id"]),
            "retry_fallback": lambda a: self.service.retry_fallback(a["task_id"]),
            "escalate_task": lambda a: self.service.escalate(a["task_id"], a.get("profile")),
            "doctor": lambda a: self.service.doctor(),
        }
        self.tools: list[dict[str, Any]] = LITE_TOOLS if lite else [*LITE_TOOLS, *TOOLS]
        self.handlers = lite_handlers if lite else full_handlers

    @staticmethod
    def _write(message: dict[str, Any]) -> None:
        sys.stdout.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
        sys.stdout.flush()

    def _result(self, request_id: Any, result: Any) -> None:
        self._write({"jsonrpc": "2.0", "id": request_id, "result": result})

    def _error(self, request_id: Any, code: int, message: str) -> None:
        self._write({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})

    def run(self) -> None:
        # If the Web console already owns the scheduler lock, MCP stays passive:
        # tool calls still enqueue/read/cancel through the shared SQLite database.
        self.scheduler.start_background(reconcile=True, allow_passive=True)
        try:
            for line in sys.stdin:
                line = line.strip()
                if not line:
                    continue
                try:
                    request = json.loads(line)
                    self._handle(request)
                except json.JSONDecodeError as exc:
                    self._error(None, -32700, f"Parse error: {exc}")
        finally:
            self.scheduler.stop(wait=False)

    def _handle(self, request: dict[str, Any]) -> None:
        request_id = request.get("id")
        method = request.get("method")
        if method == "initialize":
            params = request.get("params") or {}
            lite_instructions = (
                "Lightweight Run-based multi-agent orchestration. Loop: "
                "1) call run_open(objective, workspace) to open a Run and inspect available local CLIs; "
                "2) call worker_spawn(run_id, tasks=[...]) for parallel read-only probes or gated write workers (use depends_on for DAG ordering); "
                "3) call run_check(run_id, wait_seconds=30) to drain inbox deliveries and follow next_action. "
                "Call worker_read(task_id) only when you need detailed findings. "
                "Write workers run in isolated git worktrees behind a human approval gate unless allow_coordinator_gate_approve is enabled."
            )
            full_instructions = (
                "Prefer run_open -> worker_spawn -> run_check -> worker_read for lightweight host-coordinated runs, "
                "or orchestrate / delegate_batch for legacy Lead Codex DAG flows. "
                "Default to read-only. Do not approve execute tasks or expand workspace scope without authorization."
            )
            self._result(
                request_id,
                {
                    "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": "lightworker-lite" if self.lite else "lightworker",
                        "version": __version__,
                    },
                    "instructions": lite_instructions if self.lite else full_instructions,
                },
            )
            return
        if method in {"notifications/initialized", "notifications/cancelled"}:
            return
        if method == "ping":
            self._result(request_id, {})
            return
        if method == "tools/list":
            self._result(request_id, {"tools": self.tools})
            return
        if method == "tools/call":
            params = request.get("params") or {}
            name = params.get("name")
            arguments = params.get("arguments") or {}
            handler = self.handlers.get(str(name))
            if not handler:
                self._error(request_id, -32601, f"Unknown tool: {name}")
                return
            try:
                data = handler(arguments)
                self._result(
                    request_id,
                    {
                        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                        "structuredContent": data,
                        "isError": False,
                    },
                )
            except (KeyError, TypeError, ValueError, PolicyError) as exc:
                data = {"error": str(exc)}
                self._result(
                    request_id,
                    {
                        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                        "structuredContent": data,
                        "isError": True,
                    },
                )
            return
        if request_id is not None:
            self._error(request_id, -32601, f"Method not found: {method}")


def run_mcp(home: str | None = None, config_path: str | None = None, *, lite: bool = False) -> None:
    # MCP stdio uses UTF-8 on the wire, including on Windows with a legacy console encoding.
    for stream in (sys.stdin, sys.stdout):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    MCPServer(load_config(home, config_path), lite=lite).run()
