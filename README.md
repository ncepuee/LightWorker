<p align="center">
  <img src="lightworker/web/logo.svg" alt="LightWorker task graph converging into an execution core" width="112">
</p>

<h1 align="center">LightWorker</h1>

<p align="center">English | <a href="README_CN.md">中文</a></p>

<p align="center"><strong>Local-first multi-agent delegation and approval control for native harnesses.</strong></p>

<p align="center">
  <a href="https://openai.com/codex/"><img alt="Codex" src="https://img.shields.io/badge/Release_harness-Codex-1C5ED6"></a>
  <a href="https://openai.com/"><img alt="GPT-6" src="https://img.shields.io/badge/Release_model-GPT--6-30363D"></a>
  <a href="https://github.com/ncepuee/LightWorker"><img alt="GitHub stars" src="https://img.shields.io/github/stars/ncepuee/LightWorker?logo=github&cacheSeconds=86400"></a>
</p>

<p align="center">
  <a href="https://github.com/ncepuee/LightWorker/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/ncepuee/LightWorker/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/ncepuee/LightWorker/releases/latest"><img alt="Release v0.10.0" src="https://img.shields.io/badge/Release-v0.10.0-31D0AA"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white">
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-31D0AA.svg"></a>
</p>

<p align="center">
  <a href="#installation">Installation</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#web-console">Web Console</a> ·
  <a href="#native-harnesses">Native harnesses</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="https://github.com/ncepuee/LightWorker/releases">Releases</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

<p align="center">
  <a href="https://lobehub.com/icons/antigravity"><img src="lightworker/web/antigravity-icon.svg" alt="Antigravity" width="28" height="28"></a>
  &nbsp;&nbsp;
  <a href="https://lobehub.com/icons/claude"><img src="lightworker/web/claude-icon.svg" alt="Claude Code" width="28" height="28"></a>
  &nbsp;&nbsp;
  <a href="https://lobehub.com/icons/codex"><img src="lightworker/web/codex-icon.svg" alt="Codex" width="28" height="28"></a>
  &nbsp;&nbsp;
  <a href="https://lobehub.com/icons/deepseek"><img src="lightworker/web/deepseek-icon.svg" alt="DeepSeek Harness" width="28" height="28"></a>
  &nbsp;&nbsp;
  <a href="https://lobehub.com/icons/cursor"><img src="lightworker/web/cursor-icon.svg" alt="Grok Build" width="28" height="28"></a>
  &nbsp;&nbsp;
  <a href="https://lobehub.com/icons/opencode"><img src="lightworker/web/opencode-icon.svg" alt="OpenCode" width="28" height="28"></a>
  &nbsp;&nbsp;
  <a href="https://lobehub.com/icons/workbuddy"><img src="lightworker/web/workbuddy-icon.svg" alt="WorkBuddy" width="28" height="28"></a>
  &nbsp;&nbsp;
  <a href="https://lobehub.com/icons/zhipu"><img src="lightworker/web/zhipu-icon.svg" alt="ZCode" width="28" height="28"></a>
</p>

<p align="center"><sub>Antigravity · Claude Code · Codex · DeepSeek Harness · Grok Build · OpenCode · WorkBuddy · ZCode<br>Icons from <a href="https://lobehub.com/icons">LobeHub</a>. Grok Build uses the Cursor mark. ZCode uses the Zhipu mark.</sub></p>

LightWorker is a lightweight, local-first multi-agent task runner with no third-party Python runtime dependencies. Native harness support covers Antigravity, Codex, DeepSeek Harness, Grok Build, OpenCode, WorkBuddy, and ZCode: the Agents page shows sign-in and MCP setup, and the same client can run tasks as a worker. A declarative profile layer also covers other headless CLIs such as Claude Code, Gemini, Aider, and Goose. Read-only tasks are routed to CLI profiles with enforced read-only mode by default; others need an explicit `allow_unenforced_readonly = true`. It persists the task DAG in SQLite, and uses an isolated Git worktree for write tasks.

**New in v0.10.0.** The Agents page brings together sign-in status and LightWorker MCP setup for Antigravity, Codex, DeepSeek Harness, Grok Build, OpenCode and WorkBuddy. Use the seven-tool lite mode to coordinate runs, dispatch workers and handle approvals. [Release notes](RELEASE_NOTES_v0.10.0.md)

## Core Capabilities

| Capability | What it does |
|---|---|
| Native harnesses | Agents-page setup and worker dispatch for Antigravity, Codex, DeepSeek Harness, Grok Build, OpenCode, WorkBuddy, and ZCode, plus other CLI profiles (`claude`, `gemini`, `aider`, …) |
| ZCode Auto-Detection | Zero-config discovery for standard ZCode installation paths: `%ProgramFiles%` / `%LOCALAPPDATA%` on Windows, `/Applications/ZCode.app` or `~/Applications/ZCode.app` on macOS |
| Persistent task DAG | SQLite WAL stores tasks, dependencies, events, PIDs, results, and worktree information |
| Codex-native bridge | Durable native dispatch tickets, lease protection, native thread IDs, and host callbacks for `spawn_agent` / wait results |
| Automatic decomposition and parallelism | Lead Codex generates a directed acyclic task graph; independent read-only Workers can run in parallel |
| One-click orchestration templates | Research-backed topologies (Magentic, Google ADK/Mass, maker–checker, debate, blackboard, …) as fixed DAGs or guided planners — see [ORCHESTRATION_PATTERNS.md](docs/ORCHESTRATION_PATTERNS.md) |
| Reasoning-aware routing | Mechanical tasks go to DeepSeek V4 Flash by default; complex tasks use `gpt-6.2-sol` |
| Approval and isolation | `auto_readonly` runs read-only tasks automatically; write tasks wait for approval and enter an isolated Git worktree |
| Three control surfaces | CLI, native harness MCP, and the local Web Console share the same scheduler and state store |
| Measurable cache optimization | Prompt Protocol v5, strict Cache Cohort v2 isolation, explicit Context Packs, cache-affinity scheduling, and verified warm-cache metrics |
| Dual-gateway profiles | Named Planner, fast, deep, and review profiles can route through OpenCodex or CLIProxyAPI with explicit fallback and route audits |
| Capability-aware routing | Tasks declare required capabilities (e.g. `web_search`); gateways that lack them are excluded up front and fail closed instead of silently degrading |
| Scope-bound approvals | Each approval binds `approval_id` plus a SHA-256 scope digest; a task spec that changes after approval is refused |
| History management | The Web Console can purge terminated tasks with their events and usage records in one click |
| Local-first security | `danger-full-access` is prohibited; an isolated Codex configuration is available; no automatic commit, merge, push, or publish |

## Secure Defaults

| Boundary | Default behavior |
|---|---|
| Web Console | Only the literal loopback addresses `127.0.0.1` / `::1` are allowed |
| Read-only tasks | Can run automatically under `auto_readonly` |
| Write tasks | Manual approval, using an isolated Git worktree |
| User Codex configuration | Native workers reuse the local Codex configuration and disable LightWorker MCP in their own session. Set `codex_ignore_user_config = true` to use an isolated home for the specialized Codex worker |
| Git and external systems | Never automatically commits, merges, pushes, publishes, or grants `danger-full-access` |

See [SECURITY.md](SECURITY.md) for the full threat model and how to report vulnerabilities.

## Requirements

- Python 3.11+
- Git
- One supported harness CLI: Antigravity, Codex, DeepSeek Harness (`dsh`), Grok Build (`grok` or `agent`), OpenCode, WorkBuddy, ZCode (auto-detected on Windows and macOS), or another `[agents.*]` profile
- A working login for that harness, or a configured model gateway
- CLIProxyAPI/OpenCodex Proxy on the current machine (when using non-OpenAI models)

The local development verification environment is Python 3.13, Git 2.51, Codex CLI, ZCode CLI, and SQLite 3.51.

## Installation

Install the CI-verified universal wheel directly from the v0.10.0 GitHub release:

```bash
python -m pip install https://github.com/ncepuee/LightWorker/releases/download/v0.10.0/lightworker-0.10.0-py3-none-any.whl
lightworker init
lightworker doctor
```

SHA-256 checksums for release assets are listed in [`SHA256SUMS-v0.10.0.txt`](https://github.com/ncepuee/LightWorker/releases/download/v0.10.0/SHA256SUMS-v0.10.0.txt). When developing or auditing the source, you can install from a pinned tag:

```bash
git clone --branch v0.10.0 --depth 1 https://github.com/ncepuee/LightWorker.git
cd LightWorker
python -m pip install -e .
```

## Quick Start

You can run it directly after installation:

```powershell
$env:LIGHTWORKER_HOME = "$env:LOCALAPPDATA\LightWorker"
lightworker init
lightworker doctor
```

macOS / Linux:

```bash
export LIGHTWORKER_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/lightworker"
lightworker init
lightworker doctor
```

For a local CLIProxyAPI/OpenCodex setup, we recommend initializing LightWorker with an isolated Codex configuration:

```powershell
lightworker init --force --isolated-codex `
  --codex-base-url "http://127.0.0.1:10100/v1" `
  --model-catalog "$env:USERPROFILE\.codex\opencodex-catalog.json"
```

Submit a read-only DeepSeek V4 Flash investigation:

```powershell
lightworker submit `
  --workspace "/path/to/project" `
  --kind explore `
  --model "deepseek/deepseek-v4-flash" `
  --run `
  "Analyze the project structure and list the three modules that most need tests."
```

Let Lead Codex decompose the task automatically:

```powershell
lightworker orchestrate `
  --workspace "/path/to/project" `
  --mode auto_readonly `
  --run `
  "Find the cause of intermittent HTTP 500 errors in the login endpoint and provide an evidence-backed remediation plan."
```

Or one-click a researched topology template (fixed DAG or guided planner):

```powershell
lightworker template list
lightworker template run google_adk_graph `
  --workspace "/path/to/project" `
  --mode auto_readonly `
  --run `
  "Probe architecture, runtime failures, and tests for the login 500s, then synthesize."
```

Example default routing in v0.10.0:

| Task type | Default model |
|---|---|
| Planner / design / review / debugging / complex coding | `gpt-6.2-sol` |
| Mechanical execution, formatting, and simple retrieval at `low` reasoning effort | `deepseek/deepseek-v4-flash` |
| Executor | `gpt-6.2-astra` |

Without an explicit model or named profile, execute tasks use `gpt-6.2-astra`. Other tasks use the fast model at low reasoning effort and the reasoning model at higher efforts.

Model names and the allowlist can be configured in `%LOCALAPPDATA%\LightWorker\config.toml`.

## Web Console

Run this in the project directory:

```bash
lightworker web
```

The default dashboard listens on port 8766. [Open the Web Console](http://127.0.0.1:8766/).

## Native harnesses

LightWorker registers with the clients you already run, then dispatches tasks back to those harnesses. Open **Agents** in the Web Console for login state and MCP setup. Lite mode exposes seven tools for runs, workers, and approvals. Full mode adds the planner, task graph, and, on Codex, the native subagent bridge. [Open the Agents page](http://127.0.0.1:8766/#/agents).

| | Harness | MCP setup | Worker |
|---|---|---|---|
| <img src="lightworker/web/antigravity-icon.svg" alt="" width="20" height="20"> | [Antigravity](https://lobehub.com/icons/antigravity) | `lightworker mcp-install --target antigravity` writes `~/.gemini/config/mcp_config.json` | `antigravity` |
| <img src="lightworker/web/claude-icon.svg" alt="" width="20" height="20"> | [Claude Code](https://lobehub.com/icons/claude) | `lightworker mcp-install --target claude` runs `claude mcp add-json --scope user` (user scope in `~/.claude.json`) | `ClaudeWorker` |
| <img src="lightworker/web/codex-icon.svg" alt="" width="20" height="20"> | [Codex](https://lobehub.com/icons/codex) | `lightworker mcp-install --target codex` writes `$CODEX_HOME/config.toml` | `CodexWorker` |
| <img src="lightworker/web/deepseek-icon.svg" alt="" width="20" height="20"> | [DeepSeek Harness](https://lobehub.com/icons/deepseek) | `lightworker mcp-install --target dsh` writes a plugin bundle you add from the Plugins page | `dsh` |
| <img src="lightworker/web/cursor-icon.svg" alt="" width="20" height="20"> | [Grok Build](https://lobehub.com/icons/cursor) | `lightworker mcp-install --target grok` writes `~/.grok/config.toml` (`GROK_HOME` overrides the directory) | `grok`, `cursor` |
| <img src="lightworker/web/opencode-icon.svg" alt="" width="20" height="20"> | [OpenCode](https://lobehub.com/icons/opencode) | `lightworker mcp-install --target opencode` writes the user OpenCode config | `opencode` |
| <img src="lightworker/web/workbuddy-icon.svg" alt="" width="20" height="20"> | [WorkBuddy](https://lobehub.com/icons/workbuddy) | `lightworker mcp-install --target workbuddy` writes `~/.workbuddy/mcp.json` | `workbuddy` |
| <img src="lightworker/web/zhipu-icon.svg" alt="" width="20" height="20"> | [ZCode](https://lobehub.com/icons/zhipu) | Worker harness with zero-config path detection. There is no separate MCP installer | `ZCodeWorker` |

`lightworker submit --harness <name>` selects the worker. The sections below are the per-client steps.

## Claude Code

**Agents → Claude Code native integration** shows the detected Claude Code CLI, its local login and the LightWorker MCP entry. **Connect Claude Code** registers LightWorker as a user-scoped MCP server through the official `claude mcp add-json --scope user` / `claude mcp remove --scope user` commands, so a running Claude Code session that rewrites `~/.claude.json` (`$CLAUDE_CONFIG_DIR/.claude.json` when set) never races LightWorker. The card flags a stale entry, such as a moved checkout or a missing interpreter, and **Update MCP** repairs it.

```bash
python -m lightworker mcp-install --target claude
claude mcp get lightworker
```

The standalone CLI keeps its own login, separate from the Claude desktop app. Run `claude auth login` once, or click **OAuth login** on the card, before routing tasks to it. `ANTHROPIC_API_KEY` also works. Use `--full` for the complete toolset and `--remove` to disconnect. Open a new Claude Code session to load the tools.

Claude Code is also a worker harness. `harness = "claude"` runs on `ClaudeWorker`, which streams `claude -p --output-format stream-json`. It records the session id and the model Claude actually served, maps token, prompt-cache and cost telemetry, and enforces read-only tasks with plan mode plus a tool denylist. Workers do not load your hooks, plugins, MCP servers or CLAUDE.md by default (`claude_isolation = "full"`). See [Dual-Worker-Harness](docs/wiki/Dual-Worker-Harness.md#5-native-claude-code-harness-claudeworker).

## Codex MCP

Open **Agents → Native Codex Integration** and click **Connect Codex**. Lite mode exposes seven tools for coordinating runs, workers and approvals. Select **Full** to add the planner, task graph and native subagent bridge. The card shows the local Codex login and the registered toolset. [Open the Agents page](http://127.0.0.1:8766/#/agents).

Run both commands from the Python environment that hosts the console.

```bash
python -m lightworker mcp-install --target codex
codex mcp get lightworker
```

The installer uses `$CODEX_HOME/config.toml` or `~/.codex/config.toml`. It binds the server to the console's Python interpreter and LightWorker state directory. Open a new Codex session to load the tools. To start, ask Codex to use LightWorker to open a run and delegate a read-only task. Use `--full` to change the toolset or `--remove` to disconnect it.

## OpenCode MCP

**Agents → OpenCode native integration** registers LightWorker in OpenCode's user config (`~/.config/opencode/opencode.json`, or `opencode.jsonc` when that is the only file present). The installer prefers the official `opencode mcp add --global` writer so JSONC comments survive, and falls back to a comment-preserving edit of the same file when the CLI is unavailable; `opencode mcp list` only reads project config, so the card reports status by parsing the global file directly.

```bash
python -m lightworker mcp-install --target opencode
```

Check the result on **Agents → OpenCode native integration**: the card shows the detected CLI, the config path and whether LightWorker is registered. Use `--full` for the complete toolset and `--remove` to disconnect. `python -m lightworker mcp-config --format opencode` prints the same fragment as JSON if you would rather paste it yourself. Open a new OpenCode session to load the tools.

## WorkBuddy MCP

**Agents → WorkBuddy native integration** registers LightWorker in WorkBuddy's user config `~/.workbuddy/mcp.json`. Only `mcpServers.lightworker` is added, updated or removed; every other MCP server and its `disabled` flag is preserved, and the file is backed up before writing.

```bash
python -m lightworker mcp-install --target workbuddy
python -m lightworker mcp-config --format workbuddy
```

WorkBuddy requires a one-time Trust action for new stdio MCP servers: after installation, trust LightWorker in WorkBuddy's connector/MCP page and reload MCP before the card reports success. Use `--full` for the complete toolset and `--remove` to disconnect.

WorkBuddy is also a worker harness: the built-in `workbuddy` profile discovers `workbuddy` / `codebuddy` / `cbc` on PATH and the CLI bundled with the desktop app (`WORKBUDDY_RESOURCES_PATH` or `<install-dir>\versions\*\resources\app.asar.unpacked\cli\bin\codebuddy`). It runs one-shot tasks with `codebuddy -p --output-format json`, maps read-only tasks to `--permission-mode plan` and write tasks to `acceptEdits`. Models still use LightWorker's `workbuddy/*` gateway route (OpenCodex → WorkBuddy Bridge); the CLI needs no extra credential.

## DeepSeek Harness

**Agents → DeepSeek Harness native integration** generates a configuration-only DeepSeek Harness plugin bundle — it runs no host code, only inserting DSH's built-in MCP client row — by default under `%LOCALAPPDATA%\LightWorker\dsh\lightworker-dsh-mcp`, with the DeepSeek brand icon, bilingual locale entries and a detail page. After generating it, open DeepSeek Harness Desktop → **Plugins** → **Add plugin** and pick that folder; DSH hot-loads it and starts the LightWorker MCP server, so `mcp__lightworker__*` tools appear in a new session.

```bash
python -m lightworker mcp-install --target dsh
```

Use `--full` for the complete toolset (it regenerates the bundle) and `--remove` to delete the generated bundle; removal is refused while DSH has the plugin installed. DSH strips environment variables whose names contain `KEY`, `PASSWORD`, `SECRET` or `TOKEN`, plus `DSH_*`, from MCP child processes — a gateway that reads keys from the environment needs another credential source in the LightWorker config.

DSH also works as a worker harness: the built-in `dsh` profile runs one task through `dsh headless --json` (read-only tasks use `--permission-mode read-only`, write tasks `workspace-write`, and approvals are fixed to `never`), so the `dsh` CLI must be on PATH and the headless profile must be able to resolve model credentials (`DEEPSEEK_API_KEY` or a `.env` file).

## Antigravity

**Agents → Antigravity native integration** registers LightWorker in `~/.gemini/config/mcp_config.json`. The card shows whether the desktop app and CLI are present and whether the `lightworker` server entry is configured.

```bash
python -m lightworker mcp-install --target antigravity
python -m lightworker mcp-config --format antigravity
```

Use `--full` for the complete toolset and `--remove` to disconnect. Antigravity Desktop uses the signed-in Google account. The built-in `antigravity` profile runs tasks through the Antigravity CLI.

## Grok Build

**Agents → Grok Build native integration** discovers the CLI on `PATH` and under `~/.grok/bin`, then registers LightWorker in `~/.grok/config.toml` with the same `[mcp_servers.lightworker]` tables Codex uses. Set `GROK_HOME` when the config lives somewhere else. The card reports local login without reading credential values.

```bash
python -m lightworker mcp-install --target grok
```

Use `--full` for the complete toolset and `--remove` to disconnect. Open a new Grok Build session to load the tools. The `grok` and `cursor` worker profiles can run an approved single-turn write task.
