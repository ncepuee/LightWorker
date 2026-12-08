from __future__ import annotations

from pathlib import Path

import pytest

from lightworker.config import Config
from lightworker.models import TaskSpec
from lightworker.orchestration_templates import (
    BUILTIN_TEMPLATES,
    expand_template_tasks,
    get_template,
    list_templates,
    template_plan_metadata,
)
from lightworker.policy import PolicyError
from lightworker.service import LightWorkerService
from lightworker.store import TaskStore
from lightworker.worker import build_prompt


def test_builtin_templates_cover_research_families():
    ids = {item.id for item in list_templates()}
    assert ids == set(BUILTIN_TEMPLATES)
    assert {
        "magentic_planner",
        "mass_guided",
        "google_adk_graph",
        "sequential_pipeline",
        "generate_review",
        "iterative_refine",
        "supervisor_specialists",
        "debate_council",
        "blackboard_probes",
        "paper_orchestra",
    } <= ids
    categories = {item.category for item in list_templates()}
    assert {"hierarchical", "parallel", "sequential", "iterative", "collaborative"} <= categories


def test_fixed_dag_expand_parallel_and_sequential():
    parallel = expand_template_tasks(
        "google_adk_graph",
        "diagnose flaky login",
        workspace="/tmp/project",
        mode="auto_readonly",
        harness="claude",
    )
    assert len(parallel) >= 4
    assert {task["id"] for task in parallel} >= {"probe_1", "probe_2", "probe_3", "synthesize"}
    assert parallel[-1]["id"] == "synthesize"
    assert parallel[-1]["dependencies"] == ["probe_1", "probe_2", "probe_3"]
    assert all(task["workspace"] == "/tmp/project" for task in parallel)
    assert all(task["harness"] == "claude" for task in parallel)

    sequential = expand_template_tasks(
        "sequential_pipeline",
        "ship a minimal fix",
        workspace="/tmp/project",
    )
    assert [task["id"] for task in sequential] == ["investigate", "implement", "review"]
    assert sequential[1]["dependencies"] == ["investigate"]
    assert sequential[2]["dependencies"] == ["implement"]

    paper = expand_template_tasks(
        "paper_orchestra",
        "draft CVPR paper from experiment logs",
        workspace="/tmp/project",
        harness="claude",
    )
    assert [task["id"] for task in paper] == [
        "outline",
        "literature_review",
        "plotting_visuals",
        "section_writing",
        "content_refinement",
    ]
    by_id = {task["id"]: task for task in paper}
    assert by_id["outline"]["dependencies"] == []
    assert by_id["literature_review"]["dependencies"] == ["outline"]
    assert by_id["plotting_visuals"]["dependencies"] == ["outline"]
    assert set(by_id["section_writing"]["dependencies"]) == {"literature_review", "plotting_visuals"}
    assert by_id["content_refinement"]["dependencies"] == ["section_writing"]
    assert by_id["plotting_visuals"]["kind"] == "execute"
    assert by_id["section_writing"]["kind"] == "execute"
    assert by_id["content_refinement"]["kind"] == "review"


def test_guided_plan_metadata_and_prompt_brief():
    meta = template_plan_metadata("magentic_planner")
    assert meta["orchestration_template"]["id"] == "magentic_planner"
    assert "ledger" in meta["template_planner_brief"].lower()

    spec = TaskSpec(
        kind="plan",
        objective="plan a migration",
        workspace="/tmp/project",
        model="gpt-test",
        sandbox="read-only",
        mode="auto_readonly",
        metadata={
            "max_tasks": 6,
            **meta,
        },
    )
    prompt = build_prompt(spec)
    assert "Orchestration template: magentic_planner" in prompt
    assert "Template planner brief" in prompt


def test_expand_rejects_guided_and_unknown():
    with pytest.raises(ValueError, match="not a fixed DAG"):
        expand_template_tasks("mass_guided", "x", workspace="/tmp")
    with pytest.raises(KeyError, match="Unknown orchestration template"):
        get_template("not_a_real_template")
    with pytest.raises(ValueError, match="not a guided"):
        template_plan_metadata("sequential_pipeline")


def test_service_run_template_fixed_and_guided(tmp_path: Path):
    cfg = Config(home=tmp_path / "state")
    cfg.ensure_dirs()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    store = TaskStore(cfg.db_path)
    service = LightWorkerService(cfg, store, None)  # type: ignore[arg-type]

    assert len(service.list_orchestration_templates()) == len(BUILTIN_TEMPLATES)
    shown = service.get_orchestration_template("google_adk_graph")
    assert shown["mode"] == "fixed_dag"

    guided = service.run_orchestration_template(
        "magentic_planner",
        "open ended goal",
        str(workspace),
        mode="plan_only",
    )
    assert guided["template_id"] == "magentic_planner"
    assert guided["template_mode"] == "guided_plan"
    assert guided["status"] == "queued"
    plan_row = store.get_task(guided["root_task_id"])
    assert plan_row is not None
    assert plan_row["kind"] == "plan"
    import json

    plan_spec = json.loads(plan_row["spec_json"])
    assert plan_spec["metadata"]["orchestration_template"]["id"] == "magentic_planner"
    assert "ledger" in plan_spec["metadata"]["template_planner_brief"].lower()

    fixed = service.run_orchestration_template(
        "generate_review",
        "write a patch",
        str(workspace),
        mode="auto_readonly",
    )
    assert fixed["template_id"] == "generate_review"
    assert fixed["template_mode"] == "fixed_dag"
    assert fixed["root_id"]
    assert len(fixed["tasks"]) == 2
    names = {item["name"] for item in fixed["tasks"]}
    assert names == {"draft", "critique"}

    with pytest.raises(PolicyError):
        service.run_orchestration_template("missing", "x", str(tmp_path))
