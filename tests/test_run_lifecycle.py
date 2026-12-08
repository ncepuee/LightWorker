from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
from threading import Barrier, Event
from unittest.mock import Mock

import pytest

from lightworker.config import Config
from lightworker.models import RunResult, TaskSpec
from lightworker.policy import PolicyError
from lightworker.scheduler import Scheduler
from lightworker.service import LightWorkerService
from lightworker.store import TaskStore


@pytest.fixture
def service(tmp_path, monkeypatch):
    cfg = Config(home=tmp_path / "state", worker_harness="claude", root_max_retries=3, poll_interval_seconds=0.01)
    cfg.ensure_dirs()
    store = TaskStore(cfg.db_path)
    worker = Mock()
    worker.run.return_value = RunResult(status="completed", result={"summary": "Fixture reviewed"})
    svc = LightWorkerService(cfg, store, Scheduler(cfg, store, worker))
    monkeypatch.setattr(svc, "_harness_doctor", lambda: [{"name": "claude", "available": True, "readonly_supported": True}])
    return svc


@pytest.fixture
def run_id(service, tmp_path):
    return service.runs.run_open("Review the sample notes", str(tmp_path))["run_id"]


def test_full_counts_and_older_gate_outside_worker_preview(service, run_id, tmp_path, monkeypatch):
    runs, store = service.runs, service.store
    empty = runs.run_check(run_id)
    assert empty["status"] == "active" and not empty["done"]
    tasks = runs.worker_spawn(run_id, [
        {"name": "edit", "spec": "Format sample notes", "mode": "write"},
        {"name": "read", "spec": "Read sample notes"},
    ])["spawned"]
    gate_id, reader_id = (task["task_id"] for task in tasks)
    store.update_status(reader_id, "awaiting_native_dispatch")
    sample = TaskSpec(root_id=run_id, objective="Finished note", workspace=str(tmp_path))
    store.create_tasks([(sample, "completed", 0)] * 1001)

    receipt = runs.run_check(run_id)
    assert receipt["counts"] == {
        "queued": 0, "running": 1, "awaiting_approval": 1, "completed": 1001, "failed": 0, "total": 1003,
    }
    assert receipt["status"] == "active" and not receipt["done"]
    assert len(receipt["workers"]) == 200
    assert gate_id not in {worker["task_id"] for worker in receipt["workers"]}
    assert [gate["task_id"] for gate in receipt["pending_gates"]] == [gate_id]
    assert receipt["pending_gates"][0]["approval_id"] == store.get_spec(gate_id).approval_id
    assert runs.list_runs()["runs"][0]["counts"] == receipt["counts"]

    runs.gate_decide(gate_id, "deny")
    runs.run_check(run_id)  # Drain the decision before polling for the remaining worker.
    monkeypatch.setattr("lightworker.runs.time.sleep", lambda _: store.update_status(reader_id, "completed"))
    settled = runs.run_check(run_id, wait_seconds=5)
    assert settled["done"] and settled["status"] == store.get_run(run_id)["status"] == "completed"
    assert settled["counts"]["completed"] == 1002 and settled["counts"]["failed"] == 1
    assert [msg["task_id"] for msg in settled["messages"]] == [reader_id]


def test_spawn_reopens_run_completed_while_batch_was_prepared(service, run_id, monkeypatch):
    runs, store = service.runs, service.store
    first = runs.worker_spawn(run_id, [{"spec": "Read first note"}])["spawned"][0]
    store.update_status(first["task_id"], "completed")
    prepared, release = Event(), Event()
    create_tasks = store.create_tasks

    def pause_before_insert(*args, **kwargs):
        prepared.set()
        assert release.wait(10)
        return create_tasks(*args, **kwargs)

    monkeypatch.setattr(store, "create_tasks", pause_before_insert)
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(runs.worker_spawn, run_id, [{"spec": "Read second note"}])
        try:
            assert prepared.wait(10)
            assert runs.run_check(run_id)["status"] == "completed"
        finally:
            release.set()
        pending.result(timeout=10)
    assert store.get_run(run_id)["status"] == "active"
    receipt = runs.run_check(run_id)
    assert not receipt["done"] and receipt["counts"]["queued"] == 1


def test_review_retry_keeps_prerequisites_and_reviews_the_same_worktree(service, run_id, tmp_path):
    runs, store = service.runs, service.store
    tasks = runs.worker_spawn(run_id, [
        {"name": "edit", "spec": "Format sample notes", "mode": "write"},
        {"name": "index", "spec": "Index notes"},
        {"name": "review", "spec": "Review formatted notes", "mode": "review", "depends_on": ["index", "edit"]},
    ])["spawned"]
    editor, indexer, reviewer = (task["task_id"] for task in tasks)
    worktree = tmp_path / "formatted-notes"
    worktree.mkdir()
    store.update_status(editor, "completed", worktree_path=str(worktree))
    runs.worker_control(reviewer, "cancel")
    sample = TaskSpec(root_id=run_id, objective="Finished note", workspace=str(tmp_path))
    store.create_tasks([(sample, "completed", 0)] * 501)

    retry = runs.worker_control(reviewer, "retry", spec="Review the final notes", agent="zcode")
    retry_id = retry["task_id"]
    retry_spec = store.get_spec(retry_id)
    assert retry["status"] == "queued" and retry_spec.kind == "review" and retry_spec.harness == "zcode"
    assert retry_spec.objective == "Review the final notes"
    assert retry_spec.dependencies == store.get_spec(reviewer).dependencies
    # Purging finished history must retain the worktree owner while its review is queued.
    assert store.purge_terminal_tasks({"completed"}) == 501
    assert store.dependencies(retry_id) == sorted([editor, indexer])
    assert [task["id"] for task in store.ready_tasks(10)] == [indexer]
    store.update_status(indexer, "completed")
    assert service.scheduler.run_until_idle(timeout=10, reconcile=False)
    service.scheduler.worker.run.assert_called_once()
    assert service.scheduler.worker.run.call_args.args[0] == retry_id
    assert Path(service.scheduler.worker.run.call_args.args[2]) == worktree
    assert store.get_task(retry_id)["status"] == "completed"
    budget = store.root_budget(run_id)
    assert (budget["retries_used"], budget["attempts_used"]) == (1, 1)


@pytest.mark.parametrize("purged", [False, True], ids=["unrecorded-worktree", "purged-dependency"])
def test_review_retry_reports_unavailable_target_before_queueing(service, run_id, purged):
    runs, store = service.runs, service.store
    editor, reviewer = runs.worker_spawn(run_id, [
        {"name": "edit", "spec": "Format notes", "mode": "write"},
        {"name": "review", "spec": "Review notes", "mode": "review", "depends_on": ["edit"]},
    ])["spawned"]
    store.update_status(editor["task_id"], "completed")
    store.update_status(reviewer["task_id"], "failed")
    if purged:
        assert store.purge_terminal_tasks({"completed"}) == 1
    with pytest.raises(PolicyError, match="dependency" if purged else "worktree"):
        runs.worker_control(reviewer["task_id"], "retry")
    assert store.root_budget(run_id)["retries_used"] == 0
    assert store.run_task_counts(run_id)["queued"] == 0


@pytest.mark.parametrize(("same_source", "limit", "error"), [
    (True, 3, "already been retried"),
    (False, 1, "retry budget exhausted"),
])
def test_concurrent_retries_share_original_root_budget(service, tmp_path, same_source, limit, error):
    runs, store = service.runs, service.store
    root = "original-root"
    store.ensure_root_budget(root, max_retries=limit)
    spec = TaskSpec(root_id=root, harness="claude", objective="Read a note", workspace=str(tmp_path))
    first, second = store.create_tasks([(spec, "failed", 0), (spec, "failed", 0)])
    start = Barrier(2)

    def retry(task_id):
        start.wait(timeout=10)
        return runs.worker_control(task_id, "retry")

    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(retry, task_id) for task_id in (first, first if same_source else second)]
    accepted = [request.result() for request in requests if request.exception() is None]
    rejected = [request.exception() for request in requests if request.exception() is not None]
    assert len(accepted) == len(rejected) == 1
    assert isinstance(rejected[0], PolicyError) and error in str(rejected[0])
    successor = accepted[0]
    assert successor["run_id"] == store.get_spec(successor["task_id"]).root_id == root
    assert store.root_budget(root)["max_retries"] == limit
    assert store.root_budget(root)["retries_used"] == 1
    assert store.root_budget(root)["attempts_used"] == 0
    assert runs.run_check(root)["counts"]["total"] == 3
    markers = [e for e in store.events(successor["retry_of"]) if e["event_type"] == "worker.retried"]
    assert [e["payload"]["retry_task_id"] for e in markers] == [successor["task_id"]]
    if same_source:
        store.update_status(successor["task_id"], "failed")
        next_attempt = runs.worker_control(successor["task_id"], "retry")
        assert next_attempt["run_id"] == root and store.root_budget(root)["retries_used"] == 2


@pytest.mark.parametrize(("retries", "claim", "error"), [
    (0, False, "retry budget exhausted"),
    (2, True, "attempt budget exhausted"),
])
def test_legacy_root_limits_apply_before_a_run_is_created(service, tmp_path, retries, claim, error):
    store = service.store
    source = service.delegate_task({
        "objective": "Read notes", "workspace": str(tmp_path),
        "budget": {"max_attempts": 1, "max_retries": retries},
    })["task_id"]
    if claim:
        assert store.claim_task(source)
    store.update_status(source, "failed")
    with pytest.raises(PolicyError, match=error):
        service.runs.worker_control(source, "retry")
    assert store.get_run(source) is None
    assert store.root_budget(source)["retries_used"] == 0
    assert len(store.list_tasks(root_id=source)) == 1


def test_failed_retry_insert_rolls_back_charge_and_link(service, tmp_path):
    store = service.store
    source = service.delegate_task({"objective": "Read notes", "workspace": str(tmp_path)})["task_id"]
    store.update_status(source, "failed")
    # Legacy standalone tasks can have a null root and a budget keyed by their task ID.
    with store.transaction() as conn:
        conn.execute("UPDATE tasks SET root_id=NULL WHERE id=?", (source,))
    duplicate_id = store.get_spec(source)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        store.create_worker_retry(source, duplicate_id, "queued", root_budget=service._root_budget_limits())
    assert store.root_budget(source)["retries_used"] == 0
    assert store.get_run(source) is None
    assert not any(e["event_type"] == "worker.retried" for e in store.events(source))
    assert service.runs.worker_control(source, "retry")["status"] == "queued"
    assert service.runs.run_check(source)["counts"]["total"] == 2


def test_write_retry_gets_fresh_gate_and_uses_coordinator_approval(service, run_id):
    runs, store = service.runs, service.store
    source = runs.worker_spawn(run_id, [{"spec": "Format notes", "mode": "write"}])["spawned"][0]["task_id"]
    original = store.get_spec(source)
    runs.gate_decide(source, "deny")
    assert runs.run_check(run_id)["done"]
    retry = runs.worker_control(source, "retry", spec="Format the first note")
    gate = runs.run_check(run_id)["pending_gates"][0]
    assert retry["status"] == "awaiting_approval" and gate["task_id"] == retry["task_id"]
    assert gate["approval_id"] != original.approval_id and gate["scope_digest"] != original.approval_scope_digest
    with pytest.raises(PolicyError, match="Web UI"):
        runs.gate_decide(retry["task_id"], "approve")
    service.cfg.allow_coordinator_gate_approve = True
    assert runs.gate_decide(retry["task_id"], "approve")["status"] == "queued"
    grants = [e["payload"] for e in store.events(retry["task_id"]) if e["event_type"] == "approval.granted"]
    assert [(g["actor"], g["approval_id"], g["scope_digest"]) for g in grants] == [
        ("mcp_coordinator", gate["approval_id"], gate["scope_digest"]),
    ]
