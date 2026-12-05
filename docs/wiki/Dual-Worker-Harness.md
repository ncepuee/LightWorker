# Dual Worker Harness

LightWorker v0.7.0 introduces the **Dual Worker Harness** architecture, providing native execution engines for both **OpenAI Codex** and **ZCode / GLM CLI**.

## 1. Overview

Rather than forcing all agent interactions through a single CLI format, LightWorker abstracts execution into two first-class runners:

```
                  ┌──────────────────────┐
                  │ LightWorker Scheduler│
                  └──────────┬───────────┘
                             │
                  build_worker(cfg, spec)
                             │
             ┌───────────────┴───────────────┐
             ▼                               ▼
    ┌─────────────────┐             ┌─────────────────┐
    │   CodexWorker   │             │   ZCodeWorker   │
    │  (codex exec)   │             │ (node zcode.cjs)│
    └─────────────────┘             └─────────────────┘
```

## 2. Worker Specifications

### CodexWorker
- **Command**: `codex exec --json --sandbox <mode>`
- **Isolation**: Runs in an isolated `CODEX_HOME` directory with loopback proxies.
- **Output Parsing**: Real-time streaming JSON event reader tracking progress, token consumption, and terminal results.

### ZCodeWorker
- **Command**: `node <path_to_zcode.cjs> --json -p <prompt> --cwd <dir> --mode <plan|edit>`
- **Zero-Config Discovery**: Scans standard installation directories (`%ProgramFiles%`, `%LOCALAPPDATA%`, and configured paths).
- **Safety Modes**:
  - `workspace-read`: Dispatched under `--mode plan` (safe, strictly non-destructive).
  - `workspace-write`: Dispatched under `--mode edit` after manual task approval.
  - Destructive `yolo` mode is strictly rejected by the harness.

## 3. Dynamic Harness Routing

When submitting tasks via the CLI or MCP, callers can explicitly specify the target execution harness:

```bash
lightworker submit \
  --harness zcode \
  --workspace "/path/to/project" \
  --kind explore \
  --run "Analyze the module dependencies and outline refactoring opportunities."
```

If omitted, the default harness specified in `config.toml` is used.

## 4. Session truth and environment (v0.8.0)

- Each task persists the backend-reported session identifier (`backend_session_id`): codex `thread_id` from `thread.started` events, ZCode `sessionId` from the `--json` document — visible in the task API and the web console detail drawer.
- ZCode's worker environment passes through `ZCODE_*` runtime hints injected by the ZCode desktop app (paths and build metadata only). ZCode 0.17+ needs them to locate its built-in provider config; without them the CLI exits with "无法定位 CLI ZCode Built-in Provider Config".
- Scheduler restarts keep tasks whose worker process is still alive (`task.reconciled`); a reaper clears unowned tasks whose process exited without a result.
