"""One-click multi-agent orchestration templates.

Templates encode well-known topologies from research and industry practice
(Google ADK workflows, Magentic-One, Azure agent patterns, Mass topology
search) into LightWorker task DAGs or guided planner briefs.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable


TaskBuilder = Callable[[str, dict[str, Any]], list[dict[str, Any]]]


@dataclass(frozen=True, slots=True)
class OrchestrationTemplate:
    """A reusable orchestration recipe."""

    id: str
    name: str
    category: str
    description: str
    sources: tuple[str, ...]
    # fixed_dag: expand into delegate_batch tasks
    # guided_plan: constrain Lead Codex planner via orchestrate metadata
    mode: str
    when_to_use: str
    avoid_when: str
    default_mode: str = "auto_readonly"
    max_tasks: int | None = None
    planner_brief: str | None = None
    build_tasks: TaskBuilder | None = field(default=None, repr=False, compare=False)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "sources": list(self.sources),
            "mode": self.mode,
            "when_to_use": self.when_to_use,
            "avoid_when": self.avoid_when,
            "default_mode": self.default_mode,
            "max_tasks": self.max_tasks,
            "planner_brief": self.planner_brief,
        }


def _task(
    task_id: str,
    kind: str,
    objective: str,
    *,
    dependencies: list[str] | None = None,
    profile: str | None = None,
    harness: str | None = None,
    reasoning_effort: str | None = None,
    timeout_seconds: int = 1800,
    success: list[str] | None = None,
    prohibited: list[str] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": task_id,
        "kind": kind,
        "objective": objective,
        "dependencies": list(dependencies or []),
        "timeout_seconds": timeout_seconds,
        "allowed_paths": [],
        "prohibited_actions": list(
            prohibited
            or (
                ["Do not modify files outside the stated objective"]
                if kind == "execute"
                else ["Do not modify files"]
            )
        ),
        "success_criteria": list(
            success
            or (
                ["Produce evidence-backed findings with concrete file/path references"]
                if kind == "explore"
                else ["Satisfy the objective with verifiable evidence"]
                if kind == "execute"
                else ["Independently verify prior results; list residual risks"]
            )
        ),
    }
    if profile:
        payload["profile"] = profile
    if harness:
        payload["harness"] = harness
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort
    return payload


def _sequential_pipeline(objective: str, options: dict[str, Any]) -> list[dict[str, Any]]:
    harness = options.get("harness")
    return [
        _task(
            "investigate",
            "explore",
            f"Investigate the problem space for: {objective}. Map relevant modules, failure modes, and constraints.",
            profile="fast_worker",
            harness=harness,
            reasoning_effort="medium",
        ),
        _task(
            "implement",
            "execute",
            f"Implement the minimal change that addresses: {objective}. Follow findings from investigate.",
            dependencies=["investigate"],
            profile="executor",
            harness=harness,
            reasoning_effort="max",
        ),
        _task(
            "review",
            "review",
            f"Independently review the investigation and implementation for: {objective}.",
            dependencies=["implement"],
            profile="reviewer",
            harness=harness,
            reasoning_effort="high",
        ),
    ]


def _parallel_map_reduce(objective: str, options: dict[str, Any]) -> list[dict[str, Any]]:
    harness = options.get("harness")
    facets = options.get("facets") or [
        "architecture and module boundaries",
        "runtime failure modes and logs",
        "tests, contracts, and regressions",
    ]
    explores = []
    for index, facet in enumerate(facets[:4], start=1):
        explores.append(
            _task(
                f"probe_{index}",
                "explore",
                f"Independently probe '{facet}' for objective: {objective}. Do not wait on other probes.",
                profile="fast_worker",
                harness=harness,
                reasoning_effort="low",
            )
        )
    deps = [item["id"] for item in explores]
    synthesize = _task(
        "synthesize",
        "review",
        f"Join all probe results and produce a single evidence-ranked answer for: {objective}.",
        dependencies=deps,
        profile="reviewer",
        harness=harness,
        reasoning_effort="high",
    )
    return [*explores, synthesize]


def _generate_review(objective: str, options: dict[str, Any]) -> list[dict[str, Any]]:
    harness = options.get("harness")
    return [
        _task(
            "draft",
            "execute",
            f"Produce the primary artifact/change for: {objective}.",
            profile="executor",
            harness=harness,
            reasoning_effort="max",
        ),
        _task(
            "critique",
            "review",
            f"Critically evaluate the draft against acceptance criteria for: {objective}. Approve or demand concrete fixes.",
            dependencies=["draft"],
            profile="reviewer",
            harness=harness,
            reasoning_effort="high",
        ),
    ]


def _iterative_refine(objective: str, options: dict[str, Any]) -> list[dict[str, Any]]:
    harness = options.get("harness")
    return [
        _task(
            "draft",
            "execute",
            f"First-pass implementation for: {objective}.",
            profile="executor",
            harness=harness,
            reasoning_effort="max",
        ),
        _task(
            "critique",
            "review",
            f"Review the first pass for: {objective}. List blockers and required fixes.",
            dependencies=["draft"],
            profile="reviewer",
            harness=harness,
            reasoning_effort="high",
        ),
        _task(
            "refine",
            "execute",
            f"Apply reviewer-required fixes for: {objective}. Do not expand scope.",
            dependencies=["critique"],
            profile="deep_worker",
            harness=harness,
            reasoning_effort="max",
        ),
        _task(
            "final_review",
            "review",
            f"Final independent verification for: {objective}.",
            dependencies=["refine"],
            profile="reviewer",
            harness=harness,
            reasoning_effort="high",
        ),
    ]


def _supervisor_specialists(objective: str, options: dict[str, Any]) -> list[dict[str, Any]]:
    harness = options.get("harness")
    return [
        _task(
            "supervisor_brief",
            "explore",
            f"Act as supervisor: decompose '{objective}' into specialist angles and list what evidence each must collect.",
            profile="deep_worker",
            harness=harness,
            reasoning_effort="high",
        ),
        _task(
            "specialist_code",
            "explore",
            f"Specialist (code/architecture): gather code-level evidence for: {objective}.",
            dependencies=["supervisor_brief"],
            profile="fast_worker",
            harness=harness,
            reasoning_effort="medium",
        ),
        _task(
            "specialist_runtime",
            "explore",
            f"Specialist (runtime/ops): gather runtime, config, and failure-mode evidence for: {objective}.",
            dependencies=["supervisor_brief"],
            profile="fast_worker",
            harness=harness,
            reasoning_effort="medium",
        ),
        _task(
            "specialist_tests",
            "explore",
            f"Specialist (tests/QA): gather test coverage and regression evidence for: {objective}.",
            dependencies=["supervisor_brief"],
            profile="fast_worker",
            harness=harness,
            reasoning_effort="medium",
        ),
        _task(
            "supervisor_merge",
            "review",
            f"Supervisor merge: reconcile specialist findings into one decision for: {objective}.",
            dependencies=["specialist_code", "specialist_runtime", "specialist_tests"],
            profile="reviewer",
            harness=harness,
            reasoning_effort="high",
        ),
    ]


def _debate_council(objective: str, options: dict[str, Any]) -> list[dict[str, Any]]:
    """Fan-out diversity: optionally different harnesses, then a judge."""
    default_harness = options.get("harness")
    council = options.get("council") or [
        {"id": "advocate_a", "harness": default_harness, "angle": "optimistic / simplest fix"},
        {"id": "advocate_b", "harness": default_harness, "angle": "skeptical / risk-first"},
        {"id": "advocate_c", "harness": default_harness, "angle": "alternative architecture"},
    ]
    tasks = []
    for member in council[:4]:
        member_id = str(member["id"])
        tasks.append(
            _task(
                member_id,
                "explore",
                f"Council member ({member.get('angle')}): independently propose an approach for: {objective}.",
                profile="deep_worker",
                harness=member.get("harness") or default_harness,
                reasoning_effort="high",
            )
        )
    tasks.append(
        _task(
            "judge",
            "review",
            f"Judge: compare council proposals and select/synthesize the best plan for: {objective}.",
            dependencies=[str(member["id"]) for member in council[:4]],
            profile="reviewer",
            harness=default_harness,
            reasoning_effort="high",
        )
    )
    return tasks


def _blackboard_probes(objective: str, options: dict[str, Any]) -> list[dict[str, Any]]:
    """Google blackboard-inspired: independent volunteers post evidence, then synthesizer reads all."""
    harness = options.get("harness")
    return [
        _task(
            "probe_repo",
            "explore",
            f"Blackboard volunteer (repository): post structured findings relevant to: {objective}.",
            profile="fast_worker",
            harness=harness,
        ),
        _task(
            "probe_deps",
            "explore",
            f"Blackboard volunteer (dependencies/APIs): post structured findings relevant to: {objective}.",
            profile="fast_worker",
            harness=harness,
        ),
        _task(
            "probe_history",
            "explore",
            f"Blackboard volunteer (git history/changelog): post structured findings relevant to: {objective}.",
            profile="fast_worker",
            harness=harness,
        ),
        _task(
            "blackboard_solve",
            "review",
            f"Blackboard solver: read all volunteer posts and produce the resolved answer for: {objective}.",
            dependencies=["probe_repo", "probe_deps", "probe_history"],
            profile="reviewer",
            harness=harness,
            reasoning_effort="high",
        ),
    ]


def _paper_orchestra(objective: str, options: dict[str, Any]) -> list[dict[str, Any]]:
    """Google Cloud AI Research PaperOrchestra diamond pipeline.

    Outline -> parallel (Literature Review + Plotting/Visuals) -> Section Writing -> Content Refinement.
    """
    harness = options.get("harness")
    return [
        _task(
            "outline",
            "explore",
            (
                f"OutlineAgent: analyze raw research materials, ideas, experimental logs, and target template/guidelines "
                f"for '{objective}'. Produce a structured section-by-section paper outline with planned figures, tables, "
                f"and key claims."
            ),
            profile="deep_worker",
            harness=harness,
            reasoning_effort="high",
            success=[
                "Produce a section-by-section outline grounded in existing materials and venue constraints",
                "Specify planned figures/tables and claims each section must support",
            ],
        ),
        _task(
            "literature_review",
            "explore",
            (
                f"HybridLiteratureAgent: guided by outline, synthesize related literature for '{objective}'. "
                f"Organize themes, prioritize key papers, and prepare BibTeX references plus a citation map without "
                f"fabricating citations."
            ),
            dependencies=["outline"],
            profile="fast_worker",
            harness=harness,
            reasoning_effort="medium",
            success=[
                "Produce thematic literature synthesis aligned with the outline",
                "Provide verifiable citation mapping and BibTeX entries without fabricated references",
            ],
        ),
        _task(
            "plotting_visuals",
            "execute",
            (
                f"PlottingAgent: guided by outline and experimental logs for '{objective}', write reproducible plotting "
                f"scripts / figure assets and concise figure captions matching the paper's claims."
            ),
            dependencies=["outline"],
            profile="executor",
            harness=harness,
            reasoning_effort="high",
            success=[
                "Generate reproducible plots or diagram assets backed by the experimental logs",
                "Provide clean figure metadata and captions ready for manuscript integration",
            ],
        ),
        _task(
            "section_writing",
            "execute",
            (
                f"SectionWritingAgent: draft the manuscript sections (LaTeX/Markdown per workspace template) for "
                f"'{objective}', weaving together the outline, verified literature citations, and generated figures."
            ),
            dependencies=["literature_review", "plotting_visuals"],
            profile="executor",
            harness=harness,
            reasoning_effort="max",
            success=[
                "Draft cohesive manuscript sections adhering to the outline and template conventions",
                "Accurately cite literature_review sources and reference plotting_visuals figures",
            ],
        ),
        _task(
            "content_refinement",
            "review",
            (
                f"ContentRefinementAgent: critically review the drafted manuscript for '{objective}' — verify claims "
                f"against experimental logs, check citation faithfulness, formatting/venue compliance, and report "
                f"concrete refinement items."
            ),
            dependencies=["section_writing"],
            profile="reviewer",
            harness=harness,
            reasoning_effort="high",
            success=[
                "Audit numerical claims against raw logs and check citation/figure consistency",
                "Deliver prioritized polish and compliance findings before final compilation",
            ],
        ),
    ]


BUILTIN_TEMPLATES: dict[str, OrchestrationTemplate] = {
    "magentic_planner": OrchestrationTemplate(
        id="magentic_planner",
        name="Magentic Planner–Worker",
        category="hierarchical",
        description=(
            "Lead Orchestrator plans a bounded DAG, tracks progress, and workers execute "
            "specialized subtasks — inspired by Magentic-One's outer/inner ledger loops."
        ),
        sources=(
            "Magentic-One (Microsoft Research / AutoGen, arXiv:2411.04468)",
            "ReWOO-style planner / worker / solver separation",
        ),
        mode="guided_plan",
        when_to_use="Open-ended goals that need decomposition before coding or deep investigation.",
        avoid_when="The steps are already known and fixed; use a fixed DAG template instead.",
        default_mode="auto_readonly",
        max_tasks=6,
        planner_brief=(
            "Follow Magentic-One style orchestration:\n"
            "1) Populate a short task ledger: given facts, facts to look up, facts to derive, educated guesses.\n"
            "2) Emit a bounded acyclic DAG of specialist workers (explore/execute/review).\n"
            "3) Parallelize only independent read-only probes.\n"
            "4) Put write/execute work behind clear success criteria; prefer a final review node.\n"
            "5) Prefer recovery-friendly steps (narrow objectives) so a failed node can be retried."
        ),
    ),
    "google_adk_graph": OrchestrationTemplate(
        id="google_adk_graph",
        name="Google ADK Graph (Fan-out → Join)",
        category="parallel",
        description=(
            "Deterministic graph workflow: parallel specialist probes, then a Join/synthesize "
            "node — matching Google ADK Pillar 1 (Graph) fan-out + JoinNode."
        ),
        sources=(
            "Google ADK Workflow patterns (Sequential / Parallel / Coordinator)",
            "ADK 2 Orchestration codelab — Graph workflows L2a fan-out + JoinNode",
            "Multi-Agent Design / Mass (Google, arXiv:2502.02533) topology families",
        ),
        mode="fixed_dag",
        when_to_use="You can draw the flow before running; independent evidence gathering then one merge.",
        avoid_when="Next steps must be chosen dynamically by an LLM mid-flight.",
        default_mode="auto_readonly",
        build_tasks=_parallel_map_reduce,
    ),
    "sequential_pipeline": OrchestrationTemplate(
        id="sequential_pipeline",
        name="Sequential Pipeline",
        category="sequential",
        description="Linear chain: investigate → implement → review. Azure/ADK sequential orchestration.",
        sources=(
            "Azure Architecture Center — Sequential orchestration",
            "Google ADK — Sequential pipeline pattern",
        ),
        mode="fixed_dag",
        when_to_use="Clear ordered stages; each step needs the previous output.",
        avoid_when="Independent work can run in parallel.",
        default_mode="auto_readonly",
        build_tasks=_sequential_pipeline,
    ),
    "generate_review": OrchestrationTemplate(
        id="generate_review",
        name="Generate → Review (Maker–Checker)",
        category="iterative",
        description="Producer creates an artifact; critic verifies against acceptance criteria.",
        sources=(
            "Azure Architecture Center — Maker-checker loops",
            "Google ADK — Generate and review pattern",
        ),
        mode="fixed_dag",
        when_to_use="Output is easier to check than to produce correctly the first time.",
        avoid_when="No clear acceptance criteria for the reviewer.",
        default_mode="auto_readonly",
        build_tasks=_generate_review,
    ),
    "iterative_refine": OrchestrationTemplate(
        id="iterative_refine",
        name="Iterative Refine",
        category="iterative",
        description="Draft → critique → refine → final review with a fixed iteration budget of one refine cycle.",
        sources=(
            "Google ADK — Iterative refinement / LoopAgent pattern",
            "Generator / Critic / Refiner orchestration pattern",
        ),
        mode="fixed_dag",
        when_to_use="Quality benefits from one structured revise cycle without open-ended loops.",
        avoid_when="You need unbounded looping until a threshold (not yet modeled as a runtime loop).",
        default_mode="auto_readonly",
        build_tasks=_iterative_refine,
    ),
    "supervisor_specialists": OrchestrationTemplate(
        id="supervisor_specialists",
        name="Supervisor + Specialists",
        category="hierarchical",
        description="Supervisor briefs, specialists work in parallel, supervisor merges — ADK coordinator style.",
        sources=(
            "Google ADK — Coordinator and dispatcher / Hierarchical task decomposition",
            "Azure / industry Supervisor–Worker pattern",
        ),
        mode="fixed_dag",
        when_to_use="One manager should stay responsible while specialists gather different evidence.",
        avoid_when="A simple pipeline or single worker is enough.",
        default_mode="auto_readonly",
        build_tasks=_supervisor_specialists,
    ),
    "debate_council": OrchestrationTemplate(
        id="debate_council",
        name="Debate Council",
        category="collaborative",
        description="Multiple advocates propose independently; a judge synthesizes or votes.",
        sources=(
            "Broadcast / Federated fan-out pattern",
            "Mass topology search — council / diversity topologies (Google, arXiv:2502.02533)",
        ),
        mode="fixed_dag",
        when_to_use="You want diverse proposals or multi-harness opinions before committing.",
        avoid_when="Latency/cost of N parallel deep workers is not justified.",
        default_mode="auto_readonly",
        build_tasks=_debate_council,
    ),
    "blackboard_probes": OrchestrationTemplate(
        id="blackboard_probes",
        name="Blackboard Probes",
        category="collaborative",
        description=(
            "Independent volunteers post findings to a shared problem board; a solver merges them — "
            "inspired by Google's blackboard multi-agent information discovery work."
        ),
        sources=(
            "Google Research — Blackboard Multi-Agent Systems for Information Discovery in Data Science",
        ),
        mode="fixed_dag",
        when_to_use="Evidence is partitioned across domains and agents should volunteer findings independently.",
        avoid_when="Agents must tightly coordinate mid-step rather than post-and-merge.",
        default_mode="auto_readonly",
        build_tasks=_blackboard_probes,
    ),
    "paper_orchestra": OrchestrationTemplate(
        id="paper_orchestra",
        name="PaperOrchestra (Research Writing DAG)",
        category="collaborative",
        description=(
            "Diamond multi-agent research writing pipeline: outline → parallel literature review & "
            "figure plotting → section writing → content refinement review."
        ),
        sources=(
            "PaperOrchestra: A Multi-Agent Framework for Automated AI Research Paper Writing "
            "(Google Cloud AI Research, arXiv:2604.05018)",
            "https://github.com/google-research/paper-orchestra",
        ),
        mode="fixed_dag",
        when_to_use=(
            "Transforming raw research ideas, experimental logs, and LaTeX/Markdown templates into "
            "a structured manuscript or long-form technical report with figures and citations."
        ),
        avoid_when="Quick single-file code edits or short summaries where a 5-stage pipeline is overkill.",
        default_mode="auto_readonly",
        build_tasks=_paper_orchestra,
    ),
    "mass_guided": OrchestrationTemplate(
        id="mass_guided",
        name="Mass-Guided Topology Plan",
        category="hierarchical",
        description=(
            "Planner is steered by Mass design principles: optimize local roles, then topology "
            "(pipeline / parallel / hierarchy), then global instructions."
        ),
        sources=(
            "Multi-Agent Design: Optimizing Agents with Better Prompts and Topologies (Google, arXiv:2502.02533)",
        ),
        mode="guided_plan",
        when_to_use="You want the planner to choose among known topologies rather than invent ad-hoc graphs.",
        avoid_when="You already know which fixed template fits.",
        default_mode="auto_readonly",
        max_tasks=8,
        planner_brief=(
            "Apply Mass-style multi-agent design:\n"
            "- Prefer small specialist roles with crisp success criteria over one giant agent.\n"
            "- Choose a topology from: sequential pipeline, parallel fan-out+join, supervisor+workers, "
            "or generate→review. State which topology you chose and why.\n"
            "- Keep the DAG acyclic and ≤ max_tasks.\n"
            "- Put expensive/write steps after cheap read-only probes.\n"
            "- End with a review/solve node that aggregates evidence."
        ),
    ),
}


def list_templates() -> list[OrchestrationTemplate]:
    return [BUILTIN_TEMPLATES[key] for key in sorted(BUILTIN_TEMPLATES)]


def get_template(template_id: str) -> OrchestrationTemplate:
    key = str(template_id).strip().lower()
    if key not in BUILTIN_TEMPLATES:
        known = ", ".join(sorted(BUILTIN_TEMPLATES))
        raise KeyError(f"Unknown orchestration template: {template_id!r}. Known: {known}")
    return BUILTIN_TEMPLATES[key]


def expand_template_tasks(
    template_id: str,
    objective: str,
    *,
    workspace: str,
    mode: str | None = None,
    harness: str | None = None,
    options: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Expand a fixed_dag template into delegate_batch payloads."""
    template = get_template(template_id)
    if template.mode != "fixed_dag" or template.build_tasks is None:
        raise ValueError(f"Template {template_id!r} is not a fixed DAG recipe")
    objective = objective.strip()
    if not objective:
        raise ValueError("objective cannot be empty")
    merged = dict(options or {})
    if harness:
        merged["harness"] = harness
    tasks = template.build_tasks(objective, merged)
    run_mode = mode or template.default_mode
    for item in tasks:
        item["workspace"] = workspace
        item["mode"] = run_mode
        item.setdefault("name", item["id"])
    return tasks


def template_plan_metadata(template_id: str) -> dict[str, Any]:
    template = get_template(template_id)
    if template.mode != "guided_plan":
        raise ValueError(f"Template {template_id!r} is not a guided planner recipe")
    return {
        "orchestration_template": template.to_public_dict(),
        "template_planner_brief": template.planner_brief,
    }
