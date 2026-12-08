# Multi-Agent Orchestration Patterns

LightWorker ships researched multi-agent topologies as **one-click templates**.
Each template is either:

| Mode | Behavior |
|---|---|
| `fixed_dag` | Expands into a concrete `delegate_batch` task graph |
| `guided_plan` | Queues Lead Codex `orchestrate` with a planner brief that constrains topology choice |

## How to run

```bash
# List templates
lightworker template list

# Inspect one
lightworker template show google_adk_graph

# One-click run (fixed DAG or guided planner)
lightworker template run sequential_pipeline \
  --workspace /path/to/project \
  --mode auto_readonly \
  "Investigate flaky login 500s and propose a minimal fix"

# Or steer free-form orchestrate with a guided template
lightworker orchestrate --template mass_guided \
  --workspace /path/to/project \
  "Design a bounded DAG for migrating auth to sessions"
```

Web Console → New Task → **编排模板 / Templates**.  
MCP: `list_orchestration_templates`, `get_orchestration_template`, `run_orchestration_template`.

## Built-in templates

| ID | Category | Mode | Inspiration |
|---|---|---|---|
| `magentic_planner` | hierarchical | guided_plan | Magentic-One outer/inner ledger (arXiv:2411.04468) |
| `mass_guided` | hierarchical | guided_plan | Google Mass topology search (arXiv:2502.02533) |
| `google_adk_graph` | parallel | fixed_dag | Google ADK Graph fan-out → Join |
| `sequential_pipeline` | sequential | fixed_dag | Azure / ADK sequential pipeline |
| `generate_review` | iterative | fixed_dag | Azure maker–checker / ADK generate→review |
| `iterative_refine` | iterative | fixed_dag | ADK LoopAgent-style one refine cycle |
| `supervisor_specialists` | hierarchical | fixed_dag | ADK coordinator + specialists |
| `debate_council` | collaborative | fixed_dag | Council / diversity fan-out + judge (Mass family) |
| `blackboard_probes` | collaborative | fixed_dag | Google blackboard multi-agent discovery |
| `paper_orchestra` | collaborative | fixed_dag | Google Cloud AI Research PaperOrchestra (arXiv:2604.05018) |

## Pattern map (research → LightWorker)

### 1. Sequential pipeline
Investigate → implement → review. Use when stages are ordered and each needs the previous artifact.

### 2. Parallel fan-out → join (Google ADK Graph)
Independent probes run concurrently; a synthesizer joins evidence. Matches ADK Parallel + JoinNode and Mass parallel topologies.

### 3. Hierarchical planner–worker (Magentic-One)
An orchestrator maintains a task ledger, emits a DAG, workers specialize. LightWorker maps this to guided `orchestrate` plus profiled workers.

### 4. Supervisor + specialists
Supervisor briefs, specialists gather in parallel, supervisor merges. Prefer when one owner must remain accountable.

### 5. Generate → review (maker–checker)
Producer writes; critic verifies against acceptance criteria. Cheap quality gate when checking is easier than first-pass correctness.

### 6. Iterative refine
Draft → critique → refine → final review with a **fixed** iteration budget (one refine cycle). Avoids open-ended loops while keeping a revise pass.

### 7. Debate / council
Multiple advocates propose independently (optionally different harnesses); a judge synthesizes. Useful for diversity before committing.

### 8. Blackboard
Volunteers post partitioned findings; a solver reads the board and resolves. Fits evidence spread across repo / deps / history.

### 9. Mass-guided topology choice
Instead of inventing ad-hoc graphs, the planner must pick among known families (pipeline, fan-out+join, supervisor, generate→review) per Mass design principles: optimize local roles, then topology, then global instructions.

### 10. PaperOrchestra (Research Writing DAG)
Diamond pipeline from Google Cloud AI Research (`arXiv:2604.05018`): `outline` → parallel (`literature_review` + `plotting_visuals`) → `section_writing` → `content_refinement`. Built for turning raw ideas, experimental logs, and conference templates into publication-ready manuscripts or technical reports.

## Choosing a template

| Situation | Prefer |
|---|---|
| Goal is open-ended; steps unknown | `magentic_planner` or `mass_guided` |
| Flow is already clear | `sequential_pipeline` / `google_adk_graph` / `supervisor_specialists` |
| Need a quality gate | `generate_review` or `iterative_refine` |
| Want multi-harness opinions | `debate_council` |
| Evidence is domain-partitioned | `blackboard_probes` |
| Research paper / long-form report with lit & plots | `paper_orchestra` |

## Implementation notes

- Fixed DAGs reuse profiles (`fast_worker`, `executor`, `reviewer`, `deep_worker`) and optional `harness` override for Generic CLI workers.
- Guided plans inject `template_planner_brief` into the planner prompt via task metadata.
- Write tasks still respect `auto_readonly` approvals and isolated worktrees.
- Templates are code-defined in `lightworker/orchestration_templates.py` so they stay reviewable and versioned with the package.
