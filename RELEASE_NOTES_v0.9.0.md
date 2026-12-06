# LightWorker v0.9.0

LightWorker 0.9.0 goes beyond Codex and ZCode. A declarative profile layer runs tasks on popular headless agent CLIs, and one-click orchestration templates are available from the CLI, MCP, API, and a new Web Console patterns page.

## What's new vs v0.8.0

### Added

- **Generic Agent CLI Harness**: `GenericCliWorker` plus declarative `AgentProfile` support for Claude Code, Cursor, Gemini, OpenCode, Aider, Goose, Amp, Copilot, Kimi, Qwen, Droid, Antigravity, Crush, Pi, Grok, Continue, Rovo, and custom `[agents.<name>]` profiles.
- **One-click orchestration templates**: Magentic, Google ADK Graph, Mass, Sequential, Maker–Checker, Iterative Refine, Supervisor, Debate, Blackboard, and related topologies via `lightworker template list|show|run`, `orchestrate --template`, MCP, and the Web Console.
- **Orchestration UI**: Web Console “Patterns / 编排” page with topology cards, category filters, detail preview, and one-click dispatch.
- Doctor / harness listing exposes availability and read-only support for every configured CLI.

### Fixed / hardened

- Read-only tasks **fail closed** when a profile has empty `readonly_args` and no explicit `readonly_verified` opt-in (queue time and worker).
- Safer defaults: Cursor ask-mode read-only, OpenCode plan agent, Aider no auto/dirty commits, pi read-only tool allowlist, no dangerous IDE launch fallbacks for Cursor/Antigravity/Copilot.
- Permission-bypass flags stay off unless `allow_auto_permissions = true`.
- Docs clarify that a git worktree is not a sandbox.

### Changed

- Harness validation is specialized workers ∪ enabled agent profiles (no longer hard-coded `codex|zcode`).
- Gateway-less routing generalized via `resolve_native_cli_route()`; gateway-backed generic profiles remain unsupported (use `codex`).

## Verified

- Full local pytest suite green on the release candidate.
- Full CI matrix green across `windows-latest`, `ubuntu-latest`, and `macos-latest` (Python 3.11–3.13) plus package verification.
- Zero third-party runtime dependencies maintained.

## Install

Wheel (CLI + MCP server + Web console):

```bash
python -m pip install https://github.com/ncepuee/LightWorker/releases/download/v0.9.0/lightworker-0.9.0-py3-none-any.whl
lightworker init
lightworker doctor
```

Source checkout:

```bash
git clone --branch v0.9.0 --depth 1 https://github.com/ncepuee/LightWorker.git
cd LightWorker
python -m pip install -e .
```

## Verification assets

- `SHA256SUMS-v0.9.0.txt` covers the attached wheel and source distribution.
- See [CHANGELOG.md](https://github.com/ncepuee/LightWorker/blob/v0.9.0/CHANGELOG.md) and [docs/ORCHESTRATION_PATTERNS.md](https://github.com/ncepuee/LightWorker/blob/v0.9.0/docs/ORCHESTRATION_PATTERNS.md).
