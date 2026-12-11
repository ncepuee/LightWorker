---
name: lightworker
description: 把复杂任务拆成可审查的多智能体任务图，运行只读调查/审查 Worker，并在审批门后执行隔离写任务。用户提到“委派任务给 LightWorker”“查看 LightWorker 任务/审批列表”“审批写任务”“多 Agent 并行调查”时使用。
---

# LightWorker 多智能体任务编排

本技能依赖 `lightworker` 连接器（WorkBuddy 托管的 Python + LightWorker CLI）。它把大目标拆成带依赖关系的 Worker，默认只读；写任务在独立 git worktree 中执行，并停在审批门。

## 前置条件

- 连接器的 `init` 会把 LightWorker 安装到 WorkBuddy 托管的 Python 虚拟环境；用户无需自己安装 Python 或 LightWorker。
- 连接器无需账号、API Key 或 OAuth。若出现“需要授权”类提示，停止重试，告知用户检查连接器状态，不要猜测凭证。
- 任务目标目录必须是用户本机上的**绝对路径**；写任务要求该目录是干净的 Git 仓库。

## 标准工作流

1. 先体检：`lightworker doctor`，确认 CLI、网关与模型策略可用。
2. 生成并执行计划：`lightworker orchestrate "<目标>" --workspace "<绝对路径>" --mode auto_readonly --run`。
   - 没有 `--run` 时，`orchestrate` 只把规划任务放进队列，子任务还没创建，后面的审批列表是空的。
   - `plan_only` 只生成计划；`auto_readonly` 自动跑只读 Worker，写任务停在审批；`auto_execute` 才允许写任务排队。
   - 未经用户明确授权，只用 `auto_readonly`。
3. 查看待审批：`lightworker tasks --status awaiting_approval`。
4. 审批写任务：先向用户展示任务、目标与 worktree 信息；只有用户明确同意才执行 `lightworker approve <task-id>`，否则说明原因并拒绝。
5. 批准后再推进：`lightworker run`。只读任务已在第 2 步跑完；这一步执行刚批准的写任务。
6. 查看本地控制台（可选）：`lightworker web --no-open --port 8766`，然后用浏览器打开 `http://127.0.0.1:8766/`。

## 结果判读

- 以结构化结果中的 `summary`、`evidence`、`changed_files`、`tests` 和 `risks` 作为完成依据，不只看自然语言结论。
- `schema_valid=false` 的结果只能当线索；需要重新派发更窄的任务，不要直接采信“已完成”。
- 只读调查可以并行；写任务必须使用独立 worktree，不自动 commit、merge、push 或发布。

## 安全边界

- 不要在用户未确认前批准写任务或切换到 `auto_execute`。
- 不要放宽并发、任务数、委派深度等默认限制。
- 不要把任务结果当作最终事实；保留 diff、测试和证据供用户复核。
