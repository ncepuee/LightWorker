# LightWorker CLI 命令速查

安装：`python -m pip install lightworker`（需要 Python 3.11+）

## 任务编排

```
lightworker doctor                              # 检查 CLI、网关、状态与模型策略
lightworker orchestrate "<目标>" --workspace "<绝对路径>" --mode auto_readonly --run
lightworker submit "<目标>" --workspace "<绝对路径>" --kind explore
lightworker run                                 # 批准写任务后再次推进
lightworker tasks --status awaiting_approval    # 查看待审批任务
lightworker approve <task-id>                  # 批准写任务（需用户明示同意）
lightworker cancel <task-id>                   # 取消任务
lightworker status <task-id>                   # 查看单个任务
lightworker tree <root-id>                     # 查看任务 DAG
```

`--mode` 取值：
- `plan_only`：只生成计划，不执行
- `auto_readonly`（默认）：只读 Worker 自动跑，写任务停审批
- `auto_execute`：写任务也自动排队，仅在用户明确授权时使用

`orchestrate` 和 `submit` 必须带 `--run`，调度器才会真正执行队列。没有 `--run` 时任务只是入队，审批列表里还看不到这次计划拆出来的写任务。用户批准写任务后，再执行一次 `lightworker run`。

## 本地控制台

```
lightworker web --no-open --port 8766
```

然后打开 `http://127.0.0.1:8766/`，可查看任务板、结构化结果、事件时间线，并审批/取消任务。

## 其他集成

```
lightworker mcp-install --target <client>       # client: codex / claude / dsh / workbuddy 等
lightworker mcp-config --format <format>        # 输出 MCP 配置片段
```

## 安全边界

- 只读任务可并行；写任务用隔离 worktree，不自动 commit/merge/push。
- 审批写任务前必须向用户展示任务、目标与 worktree 信息，并取得明确同意。
