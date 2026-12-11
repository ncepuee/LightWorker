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

## 5. Native Claude Code harness (`ClaudeWorker`)

`harness = "claude"` runs on a specialized `ClaudeWorker` rather than the
generic profile runner. It still reads the `[agents.claude]` profile (command,
`enabled`, `allow_auto_permissions`, `env_prefixes`; `common_args` are appended
as extra flags), but owns the protocol:

```
claude <extra args> -p --output-format stream-json --verbose --permission-prompts none \
  --permission-mode plan --disallowedTools Edit,Write,NotebookEdit \   # read-only kinds
  --safe-mode --strict-mcp-config --no-session-persistence \
  --exclude-dynamic-system-prompt-sections [--model M] [--effort E] \
  [--max-budget-usd N] --json-schema <result schema>   < prompt on stdin
```

| Concern | Behaviour |
|---|---|
| Launch | An npm `claude.cmd` shim is resolved to the native `claude.exe` inside `@anthropic-ai/claude-code`, so JSON arguments never pass through `cmd.exe` quoting. |
| Prompt | Sent on stdin, so large Context Packs never hit the Windows command-line limit. |
| Events | Each stream line becomes a compact `claude.*` event (`claude.system.init`, `claude.assistant`, `claude.user`, `claude.result`, `claude.permission_denied`). Long strings are truncated and the init event keeps only routing facts. |
| Session | `session_id` → `backend_session_id`. With `claude_session_persistence = true` the worker transcript can be reopened with `claude --resume <id>`. |
| Route audit | The served model (first real `assistant` message, else `system/init`) is recorded in `worker.route_observed`. A requested `--model` id or alias (`sonnet`, `opus[1m]`, …) is checked against it: `verified` / `mismatch`. With no requested model the result is `unverified`. Only an explicit `requested_model` is forwarded to `--model`. |
| Telemetry | The terminal `result` usage is mapped onto `worker.usage`: total input = `input_tokens + cache_read_input_tokens + cache_creation_input_tokens`, cached = cache reads. `total_cost_usd`, turns and duration are kept, and the result carries `cost_usd`, `observed_model`, `num_turns`, `permission_denials`. |
| Failures | Claude Code reports some failures as `subtype: "success"` with `is_error: true` (for example `api_error: "no_credential"` → "Not logged in · Please run /login"). These, refusals, and the `error_max_budget_usd` / `error_max_turns` / `error_max_structured_output_retries` subtypes fail the task with an explanatory error. A crash without a result event reports the last stderr line. |
| Schema | `--json-schema` gets the result/plan schema without its `$schema` dialect line, which Claude Code's validator rejects. |
| Isolation | `[runner] claude_isolation`: `full` (default) = `--safe-mode --strict-mcp-config`, `mcp` = `--strict-mcp-config`, `off` = inherit everything. Variables that bind a process to a parent Claude Code session (`CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`, `CLAUDE_CODE_HOST_*`, `CLAUDE_CODE_MESSAGING_*`, `CLAUDE_CODE_SDK_*`, `CLAUDE_CODE_SIMPLE`, …) are stripped. `ANTHROPIC_*` credentials and base URL, and user settings such as `CLAUDE_CODE_OAUTH_TOKEN` / `CLAUDE_CONFIG_DIR`, pass through. |
| Doctor | The `claude` harness row is `specialized: true` and reports `protocol`, `isolation`, `max_budget_usd` and `session_persistence`. `doctor.claude` and the Agents page report the CLI, `claude auth status` login state and the MCP registration. |

The standalone CLI keeps its own login: the Claude desktop app's sign-in does
not carry over to `claude -p`, so run `claude auth login` once (or provide
`ANTHROPIC_API_KEY` / `CLAUDE_CODE_OAUTH_TOKEN`) before routing tasks to it.
