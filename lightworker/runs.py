"""Lightweight Run-based multi-agent coordination for LightWorker.

This layer separates coordination state from planning:
- A Run is a durable workspace namespace plus an inbox of worker completions,
  approval gates, and coordinator notes. The host AI (Claude Code, Codex,
  Cursor, Antigravity, …) acts as the coordinator directly without a forced
  upfront planner model.
- Responses are compact receipts (IDs, counts, summaries, and next_action) so
  tool calls do not flood the coordinator's context window.
- Write workers stay isolated in git worktrees behind explicit approval gates.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .approval import stamp_approval
from .models import TERMINAL_STATUSES, TaskSpec
from .policy import PolicyError, topological_order, validate_task

if TYPE_CHECKING:
    from .service import LightWorkerService


_SLUG_NON_ALNUM = re.compile(r"[^a-zA-Z0-9._-]+")
_ALLOWED_SPAWN_MODES = {"readonly", "review", "write"}


def _slug_name(raw: str | None, fallback: str) -> str:
    text = _SLUG_NON_ALNUM.sub("-", str(raw or "").strip()).strip(".-_")
    if not text or not text[0].isalnum():
        text = fallback
    return text[:64]


def _task_title(row: dict[str, Any]) -> str:
    spec: dict[str, Any] = {}
    if row.get("spec_json"):
        try:
            spec = json.loads(row["spec_json"])
        except (TypeError, ValueError):
            spec = {}
    meta = spec.get("metadata") if isinstance(spec.get("metadata"), dict) else {}
    return str(meta.get("title") or row.get("name") or row.get("id") or "")


def _task_harness(row: dict[str, Any]) -> str:
    if row.get("harness"):
        return str(row["harness"])
    if row.get("spec_json"):
        try:
            spec = json.loads(row["spec_json"])
            if spec.get("harness"):
                return str(spec["harness"])
        except (TypeError, ValueError):
            pass
    return "codex"


def _parsed_result(row: dict[str, Any]) -> dict[str, Any] | None:
    if not row.get("result_json"):
        return None
    try:
        value = json.loads(row["result_json"])
        return value if isinstance(value, dict) else {"raw": value}
    except (TypeError, ValueError):
        return None


def _short_summary(row: dict[str, Any], limit: int = 180) -> str | None:
    res = _parsed_result(row)
    text = ""
    if isinstance(res, dict) and res.get("summary"):
        text = str(res["summary"]).strip()
    elif row.get("error"):
        text = str(row["error"]).strip()
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _spawn_next_action(gates: int) -> str:
    if gates:
        return (
            f"{gates} write worker(s) awaiting approval — ask the user to approve in Web UI, "
            "or call run_check(run_id=..., wait_seconds=30) to monitor read-only workers."
        )
    return "Call run_check(run_id=..., wait_seconds=30) to collect worker completions."


class RunCoordinator:
    """Compact Run + Inbox + Gate orchestration facade over LightWorkerService."""

    def __init__(self, service: LightWorkerService):
        self.service = service
        self.cfg = service.cfg
        self.store = service.store

    def available_agents(self) -> list[dict[str, Any]]:
        """List local CLI harnesses with availability and read-only safety."""
        agents: list[dict[str, Any]] = []
        for row in self.service._harness_doctor():
            if not row.get("enabled", True):
                continue
            name = str(row["name"])
            if name == "codex":
                readonly_ok = True
            elif name == "zcode":
                readonly_ok = True
            else:
                readonly_ok = bool(row.get("readonly_supported", False))
            agents.append({
                "name": name,
                "available": bool(row.get("available")),
                "readonly_supported": readonly_ok,
                "description": str(row.get("description") or ""),
            })
        return agents

    def _pick_agent(self, requested: str | None, kind: str) -> str:
        if requested:
            return str(requested).strip()
        need_ro = kind != "execute"
        candidates = self.available_agents()
        by_name = {item["name"]: item for item in candidates}
        preferred = self.cfg.worker_harness or "codex"
        pref_info = by_name.get(preferred)
        if pref_info and pref_info["available"] and (not need_ro or pref_info["readonly_supported"]):
            return preferred
        for item in candidates:
            if item["available"] and (not need_ro or item["readonly_supported"]):
                return item["name"]
        return preferred

    def run_open(
        self,
        objective: str,
        workspace: str,
        *,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a new Run (or resume an existing one) and return ready agents."""
        if run_id:
            existing = self.store.get_run(run_id)
            if not existing:
                raise KeyError(run_id)
            return self._run_open_receipt(existing, resumed=True)

        objective_clean = str(objective or "").strip()
        if not objective_clean:
            raise PolicyError("Run objective cannot be empty")
        ws_path = Path(str(workspace or "")).expanduser().resolve()
        if not ws_path.exists() or not ws_path.is_dir():
            raise PolicyError(f"Workspace does not exist or is not a directory: {ws_path}")

        run = self.store.create_run(objective_clean, str(ws_path))
        self.store.ensure_root_budget(
            run["id"],
            max_concurrency=min(self.cfg.root_max_concurrency, self.cfg.max_concurrency),
            max_attempts=self.cfg.root_max_attempts,
            max_retries=self.cfg.root_max_retries,
            max_escalations=self.cfg.root_max_escalations,
        )
        return self._run_open_receipt(run, resumed=False)

    def _run_open_receipt(self, run: dict[str, Any], *, resumed: bool) -> dict[str, Any]:
        agents = self.available_agents()
        ready = [item["name"] for item in agents if item["available"]]
        return {
            "run_id": run["id"],
            "status": run["status"],
            "resumed": resumed,
            "objective": run["objective"],
            "workspace": run["workspace"],
            "available_agents": ready,
            "agents": agents,
            "next_action": (
                "Call worker_spawn(run_id=..., tasks=[...]) to dispatch one or more workers."
                if ready
                else "No local CLI agent detected; configure a CLI or gateway, or specify a configured agent."
            ),
        }

    def list_runs(self, status: str | None = None, limit: int = 30) -> dict[str, Any]:
        runs = self.store.list_runs(status=status, limit=limit)
        items: list[dict[str, Any]] = []
        for run in runs:
            items.append({
                "run_id": run["id"],
                "objective": run["objective"],
                "workspace": run["workspace"],
                "status": run["status"],
                "counts": run["counts"],
                "unread_messages": run["unread_messages"],
                "created_at": run["created_at"],
                "updated_at": run["updated_at"],
            })
        return {"runs": items}

    def _prepare_worker(self, spec: TaskSpec) -> str:
        self.service._validate_harness_choice(spec.harness)
        self.service._validate_readonly_support(spec.harness, spec.kind)
        native_cli = self.cfg.is_gatewayless_harness(spec.harness)
        if native_cli and spec.execution_channel == "native_subagent":
            raise PolicyError("native_subagent channel requires the codex harness")
        try:
            selected = self.cfg.resolve_profile(
                spec.profile, kind=spec.kind, model=spec.requested_model, gateway=spec.requested_gateway,
                reasoning_effort=spec.requested_reasoning_effort,
            )
            if native_cli:
                route = self.cfg.resolve_native_cli_route(spec.harness, required_capabilities=spec.required_capabilities)
            else:
                route = self.cfg.resolve_route(
                    selected.reasoning_effort, selected.model, selected.gateway,
                    required_capabilities=spec.required_capabilities,
                )
        except ValueError as exc:
            raise PolicyError(str(exc)) from exc
        spec.profile = selected.profile
        spec.reasoning_effort = selected.reasoning_effort
        spec.model = route.model
        spec.gateway = None if native_cli else route.gateway
        spec.upstream_model = route.upstream_model
        spec.response_mode = route.response_mode
        spec.fallback_gateway = route.fallback_gateway
        spec.provider = route.provider
        spec.billing_class = route.billing_class
        spec.required_capabilities = list(route.required_capabilities)
        spec.route_capabilities = list(route.capabilities)
        spec.catalog_revision = route.catalog_revision
        spec.cache_cohort = route.cache_cohort
        self.service._configure_task_cache(spec)
        validate_task(spec, self.cfg)
        if spec.kind == "execute" or spec.mode == "plan_only":
            stamp_approval(spec)
            return "awaiting_approval"
        return "queued"

    def worker_spawn(
        self,
        run_id: str,
        tasks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Spawn one or more workers (parallel or DAG) into an existing Run."""
        run = self.store.get_run(run_id)
        if not run:
            raise KeyError(run_id)
        if not isinstance(tasks, list) or not tasks:
            raise PolicyError("tasks must be a non-empty array")
        if len(tasks) > self.cfg.max_tasks_per_plan:
            raise PolicyError(f"Spawn batch exceeds limit of {self.cfg.max_tasks_per_plan}")

        existing_rows = self.store.list_tasks(root_id=run_id, limit=500)
        existing_by_ref: dict[str, str] = {}
        for row in existing_rows:
            tid = str(row["id"])
            existing_by_ref[tid] = tid
            if row.get("name"):
                existing_by_ref[str(row["name"])] = tid
            title = _task_title(row)
            if title:
                existing_by_ref[title] = tid

        # Prepare batch nodes and resolve intra-batch + cross-turn dependencies.
        used_names = {str(row["name"]) for row in existing_rows if row.get("name")}
        batch_items: list[dict[str, Any]] = []
        batch_ref_to_key: dict[str, str] = {}
        for idx, raw in enumerate(tasks, start=1):
            if not isinstance(raw, dict):
                raise PolicyError("Every task entry must be an object")
            spec_text = str(raw.get("spec") or raw.get("objective") or "").strip()
            if not spec_text:
                raise PolicyError(f"Task #{idx} requires a non-empty spec")
            title = str(raw.get("title") or raw.get("name") or f"worker-{len(existing_rows) + idx}").strip()
            base_slug = _slug_name(raw.get("name") or title, f"worker-{len(existing_rows) + idx}")
            slug = base_slug
            suffix = 2
            while slug in used_names:
                slug = f"{base_slug[:58]}-{suffix}"
                suffix += 1
            used_names.add(slug)

            mode_alias = str(raw.get("mode") or "readonly").strip().lower()
            if mode_alias not in _ALLOWED_SPAWN_MODES:
                raise PolicyError(f"mode must be one of: {', '.join(sorted(_ALLOWED_SPAWN_MODES))}")
            kind = "execute" if mode_alias == "write" else ("review" if mode_alias == "review" else "explore")

            deps_raw = raw.get("depends_on") if raw.get("depends_on") is not None else raw.get("dependencies", [])
            if not isinstance(deps_raw, list):
                raise PolicyError(f"Task {title!r} depends_on must be an array")

            item = {
                "id": slug,
                "title": title,
                "spec": spec_text,
                "mode_alias": mode_alias,
                "kind": kind,
                "agent": str(raw["agent"]).strip() if raw.get("agent") else None,
                "model": str(raw["model"]).strip() if raw.get("model") else None,
                "effort": str(raw["effort"]).strip() if raw.get("effort") else None,
                "allowed_paths": [str(p) for p in raw.get("allowed_paths", [])],
                "success_criteria": [str(s) for s in raw.get("success_criteria", [])],
                "timeout_seconds": int(raw.get("timeout_seconds", self.cfg.default_timeout_seconds)),
                "raw_deps": [str(d).strip() for d in deps_raw if str(d).strip()],
                "workspace": str(raw.get("workspace") or run["workspace"]),
            }
            batch_items.append(item)
            batch_ref_to_key[slug] = slug
            batch_ref_to_key[title] = slug
            if raw.get("id"):
                batch_ref_to_key[str(raw["id"]).strip()] = slug

        # Partition dependencies into intra-batch (for topological ordering) and existing.
        topo_nodes: list[dict[str, Any]] = []
        for item in batch_items:
            intra: list[str] = []
            external: list[str] = []
            for ref in item["raw_deps"]:
                if ref in batch_ref_to_key:
                    target = batch_ref_to_key[ref]
                    if target == item["id"]:
                        raise PolicyError(f"Task {item['title']!r} cannot depend on itself")
                    intra.append(target)
                elif ref in existing_by_ref:
                    external.append(existing_by_ref[ref])
                else:
                    raise PolicyError(f"Unknown dependency in run {run_id}: {ref!r}")
            item["intra_deps"] = intra
            item["external_deps"] = external
            topo_nodes.append({"id": item["id"], "dependencies": intra})

        ordered_nodes = topological_order(topo_nodes)
        item_by_slug = {item["id"]: item for item in batch_items}
        ordered_items = [item_by_slug[node["id"]] for node in ordered_nodes]
        generated_ids = {item["id"]: f"task-{uuid.uuid4().hex[:12]}" for item in ordered_items}

        entries: list[tuple[TaskSpec, str, int]] = []
        spawned_receipts: list[dict[str, Any]] = []
        pending_gates: list[str] = []

        for item in ordered_items:
            task_id = generated_ids[item["id"]]
            kind = item["kind"]
            harness = self._pick_agent(item["agent"], kind)
            resolved_deps = [
                *item["external_deps"],
                *(generated_ids[slug] for slug in item["intra_deps"]),
            ]
            spec = TaskSpec(
                task_id=task_id,
                root_id=run_id,
                name=item["id"],
                kind=kind,
                harness=harness,
                objective=item["spec"],
                workspace=item["workspace"],
                requested_model=item["model"],
                requested_reasoning_effort=item["effort"],
                sandbox="workspace-write" if kind == "execute" else "read-only",
                mode="auto_readonly",
                timeout_seconds=item["timeout_seconds"],
                allowed_paths=item["allowed_paths"],
                prohibited_actions=(
                    ["Do not modify files outside the stated spec"]
                    if kind == "execute"
                    else ["Do not modify files"]
                ),
                success_criteria=item["success_criteria"] or [
                    "Return concise evidence-backed findings"
                    if kind != "execute"
                    else "Implement the requested change cleanly and list modified files"
                ],
                dependencies=resolved_deps,
                metadata={"title": item["title"], "run_id": run_id, "spawn_mode": item["mode_alias"]},
            )
            status = self._prepare_worker(spec)
            if status == "awaiting_approval":
                pending_gates.append(task_id)
            entries.append((spec, status, 0))
            spawned_receipts.append({
                "task_id": task_id,
                "title": item["title"],
                "agent": harness,
                "mode": item["mode_alias"],
                "status": status,
                "depends_on": resolved_deps,
            })

        self.store.create_tasks(
            entries,
            root_budgets={run_id: self.service._root_budget_limits(None)},
        )
        for spec, status, _ in entries:
            assert spec.task_id is not None
            self.service._record_route(spec.task_id, spec)
            self.service._record_acceptance(spec.task_id, spec, status)
        return {
            "run_id": run_id,
            "spawned": spawned_receipts,
            "pending_gates": pending_gates,
            "next_action": _spawn_next_action(len(pending_gates)),
        }

    def run_check(
        self,
        run_id: str,
        *,
        wait_seconds: float = 0,
        peek: bool = False,
        include_read: bool = False,
    ) -> dict[str, Any]:
        """Check or wait on a Run's inbox and return a compact status receipt."""
        clamped_wait = max(0.0, min(float(wait_seconds or 0), 55.0))
        deadline = time.monotonic() + clamped_wait
        while time.monotonic() < deadline and not self.store.unread_run_message_count(run_id):
            counts = self.store.run_task_counts(run_id)
            if counts["queued"] + counts["running"] == 0:
                break
            time.sleep(0.25)

        snapshot = self.store.run_check_snapshot(run_id, peek=peek, include_read=include_read)
        counts = snapshot["counts"]

        workers = [
            {
                "task_id": str(row["id"]),
                "title": _task_title(row),
                "agent": _task_harness(row),
                "kind": str(row["kind"]),
                "status": str(row["status"]),
                "summary": _short_summary(row),
                "worktree_path": row.get("worktree_path"),
            }
            for row in snapshot["workers"]
        ]
        pending_gates = []
        for row in snapshot["pending_gates"]:
            spec = json.loads(row["spec_json"])
            pending_gates.append({
                "task_id": str(row["id"]),
                "title": _task_title(row),
                "agent": _task_harness(row),
                "workspace": str(row["workspace"]),
                "approval_id": spec.get("approval_id"),
                "scope_digest": spec.get("approval_scope_digest"),
            })

        compact_messages = [
            {
                "id": msg["id"],
                "type": msg["msg_type"],
                "task_id": msg["task_id"],
                "sender": msg["sender"],
                "subject": msg["subject"],
                "body": msg["body"],
                "payload": msg["payload"],
                "created_at": msg["created_at"],
            }
            for msg in snapshot["messages"]
        ]

        if pending_gates and (counts["queued"] + counts["running"]) == 0:
            next_action = (
                f"{len(pending_gates)} write worker(s) blocked on approval. "
                "Ask the user to approve in the Web UI (or call gate_decide)."
            )
        elif counts["queued"] + counts["running"] > 0:
            next_action = "Workers are still active; call run_check(run_id=..., wait_seconds=30) to wait for updates."
        elif counts["total"] == 0:
            next_action = "No workers spawned yet; call worker_spawn(run_id=..., tasks=[...])."
        elif counts["failed"] > 0:
            next_action = (
                "Run settled with failures; call worker_read(task_id=...) to inspect errors "
                "or worker_control(task_id=..., action='retry') to retry."
            )
        else:
            next_action = "All workers completed; call worker_read(task_id=...) for detailed findings or report to the user."

        return {
            "run_id": run_id,
            "status": snapshot["status"],
            "done": snapshot["done"],
            "counts": counts,
            "messages": compact_messages,
            "pending_gates": pending_gates,
            "workers": workers,
            "next_action": next_action,
        }

    def worker_read(self, task_id: str, *, full: bool = False) -> dict[str, Any]:
        """Read a worker's structured findings concisely (or full audit when requested)."""
        row = self.store.get_task(task_id)
        if not row:
            raise KeyError(task_id)
        res = _parsed_result(row)
        receipt: dict[str, Any] = {
            "task_id": str(row["id"]),
            "run_id": row.get("root_id"),
            "title": _task_title(row),
            "status": str(row["status"]),
            "agent": _task_harness(row),
            "kind": str(row["kind"]),
            "model": str(row["model"]),
            "workspace": str(row["workspace"]),
            "worktree_path": row.get("worktree_path"),
            "branch_name": row.get("branch_name"),
            "error": row.get("error"),
        }
        if isinstance(res, dict):
            for key in ("summary", "changed_files", "evidence", "tests", "risks", "followups"):
                if key in res:
                    receipt[key] = res[key]
            if "summary" not in receipt:
                receipt["result"] = res
        if full:
            detail = self.service.task(task_id)
            receipt["objective"] = detail.get("objective")
            receipt["dependencies"] = detail.get("dependencies", [])
            receipt["route_audit"] = detail.get("route_audit")
            receipt["events"] = self.store.events(task_id, limit=50)
            if detail.get("result") is not None:
                receipt["raw_result"] = detail["result"]
        return receipt

    def gate_decide(
        self,
        task_id: str,
        decision: str,
        *,
        reason: str = "",
    ) -> dict[str, Any]:
        """Approve (if opt-in enabled) or deny a pending write approval gate."""
        choice = str(decision or "").strip().lower()
        if choice not in {"approve", "deny"}:
            raise PolicyError("decision must be 'approve' or 'deny'")
        row = self.store.get_task(task_id)
        if not row:
            raise KeyError(task_id)
        if row["status"] != "awaiting_approval":
            raise PolicyError(f"Task {task_id} is not awaiting approval (status={row['status']})")
        reason_text = str(reason or "").strip()
        if choice == "deny":
            self.service.cancel(task_id)
            self.store.add_event(task_id, "approval.denied", {"actor": "coordinator", "reason": reason_text})
            run_id = row.get("root_id")
            if run_id and self.store.get_run(str(run_id)):
                self.store.add_run_message(
                    str(run_id),
                    task_id=task_id,
                    sender="coordinator",
                    msg_type="decision",
                    subject=f"Gate denied: {_task_title(row)}",
                    body=reason_text or "Denied by coordinator.",
                    payload={"task_id": task_id, "decision": "denied", "reason": reason_text},
                )
            return {
                "task_id": task_id,
                "decision": "denied",
                "status": "cancelled",
                "reason": reason_text,
                "next_action": "Worker cancelled; spawn an adjusted task or continue with other work.",
            }

        spec = self.store.get_spec(task_id)
        approved = self.service.approve_from_coordinator(task_id, spec.approval_id, spec.approval_scope_digest)
        if reason_text:
            self.store.add_event(task_id, "approval.note", {"actor": "coordinator", "reason": reason_text})
        return {
            "task_id": task_id,
            "decision": "approved",
            "status": approved["status"],
            "reason": reason_text,
            "next_action": "Worker queued; call run_check(run_id=..., wait_seconds=30) to wait for completion.",
        }

    def worker_control(
        self,
        task_id: str,
        action: str,
        *,
        agent: str | None = None,
        model: str | None = None,
        effort: str | None = None,
        spec: str | None = None,
    ) -> dict[str, Any]:
        """Cancel an active worker or retry a finished/failed worker (optionally on another CLI)."""
        act = str(action or "").strip().lower()
        if act not in {"cancel", "retry"}:
            raise PolicyError("action must be 'cancel' or 'retry'")
        row = self.store.get_task(task_id)
        if not row:
            raise KeyError(task_id)
        if act == "cancel":
            res = self.service.cancel(task_id)
            return {
                "task_id": task_id,
                "action": "cancel",
                "status": res["status"],
                "next_action": "Worker cancelled.",
            }

        if row["status"] not in TERMINAL_STATUSES:
            raise PolicyError(f"Retry requires a terminal task (current status={row['status']})")
        run_id = str(row["root_id"] or task_id)
        retry = self.store.get_spec(task_id)
        suffix = uuid.uuid4().hex[:12]
        retry.task_id = f"task-{suffix}"
        retry.root_id = run_id
        retry.name = f"{_slug_name(retry.name or _task_title(row), 'worker')[:46]}-retry-{suffix}"
        retry.metadata.update(title=f"{_task_title(row)} (retry)", run_id=run_id, retry_of=task_id)
        if spec:
            retry.objective = str(spec).strip()
        if agent:
            retry.harness = str(agent).strip()
            if self.cfg.is_gatewayless_harness(retry.harness):
                retry.requested_gateway = None
        if model is not None:
            retry.requested_model = model
        if effort is not None:
            retry.requested_reasoning_effort = effort
        retry.approval_id = retry.approval_scope_digest = None
        retry.approval_scope = {}
        status = self._prepare_worker(retry)
        new_id = self.store.create_worker_retry(task_id, retry, status, root_budget=self.service._root_budget_limits())
        self.service._record_route(new_id, retry)
        self.service._record_acceptance(new_id, retry, status)
        return {
            "run_id": run_id,
            "task_id": new_id,
            "retry_of": task_id,
            "agent": retry.harness,
            "status": status,
            "next_action": _spawn_next_action(int(status == "awaiting_approval")),
        }

    def run_note(
        self,
        run_id: str,
        body: str,
        *,
        task_id: str | None = None,
        subject: str = "",
        sender: str = "coordinator",
    ) -> dict[str, Any]:
        """Post a note or handoff message into a Run's durable inbox."""
        body_clean = str(body or "").strip()
        if not body_clean:
            raise PolicyError("Note body cannot be empty")
        if len(body_clean) > 4000:
            raise PolicyError("Note body exceeds 4000 characters")
        msg = self.store.add_run_message(
            run_id,
            task_id=task_id,
            sender=str(sender or "coordinator")[:64],
            msg_type="note",
            subject=str(subject or "")[:160],
            body=body_clean,
        )
        return {
            "message_id": msg["id"],
            "run_id": run_id,
            "task_id": task_id,
            "created_at": msg["created_at"],
        }
