<p align="center">
  <img src="lightworker/web/logo.svg" alt="LightWorker task graph converging into an execution core" width="112">
</p>

<h1 align="center">LightWorker</h1>

<p align="center"><a href="README.md">English</a> | 中文</p>

<p align="center"><strong>面向 Codex 与 ZCode 的本地优先多 Agent 委派与审批控制调度器。</strong></p>

<p align="center">
  <a href="https://openai.com/codex/"><img alt="ZCode & Codex 支持" src="https://img.shields.io/badge/Dual_Harness-ZCode_%26_Codex-007ACC?logo=data:image/svg%2bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2ZmZiIgZD0iTTEyIDJMMiA3bDEwIDUgMTAtNS0xMC01ek0yIDE3bDEwIDUgMTAtNS0xMC01LXRvLTUtMTB6bTAgLTRsMTAgNSAxMC01LTEwLTUtMTB6Ii8+PC9zdmc+&logoColor=white"></a>
  <a href="https://chatglm.cn/"><img alt="GLM-5.3-Flash Agent used @0.8.0" src="https://img.shields.io/badge/GLM--5.3--Flash-Agent_used%400.8.0-2563EB"></a>
  <a href="https://github.com/ncepuee/LightWorker"><img alt="GitHub stars" src="https://img.shields.io/github/stars/ncepuee/LightWorker?logo=github&cacheSeconds=86400"></a>
</p>

<p align="center">
  <a href="https://github.com/ncepuee/LightWorker/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/ncepuee/LightWorker/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/ncepuee/LightWorker/releases/latest"><img alt="Release v0.9.0" src="https://img.shields.io/badge/Release-v0.9.0-31D0AA"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white">
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-31D0AA.svg"></a>
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#本地管理页">Web Console</a> ·
  <a href="#接入-codex-mcp">Codex MCP</a> ·
  <a href="SECURITY.md">安全策略</a> ·
  <a href="https://github.com/ncepuee/LightWorker/releases">Releases</a> ·
  <a href="CONTRIBUTING.md">贡献</a>
</p>

LightWorker 是一个本地优先、零运行时依赖的轻量多 Agent Worker Runner。它支持 OpenAI Codex 与 ZCode / GLM CLI 专用 Worker，并可通过声明式 Agent Profile 接入 Claude Code、Cursor、Gemini、OpenCode 等主流 headless Agent CLI；用 SQLite 保存任务 DAG，并通过隔离 Git worktree 执行写任务。

正式版 `0.9.0` 新增通用 Agent CLI Harness 与一键编排模板，并继承 `0.8.0` 的任务状态可信、**Dual Worker Harness** 架构，以及 `0.6.0` 的原生 Subagent Bridge 能力：

- **Multi Worker Harness**：`CodexWorker` / `ZCodeWorker` 专用实现 + `GenericCliWorker` 通用 CLI Profile（`claude` / `cursor` / `gemini` / `opencode` 等）；任务 `harness` 字段动态路由。
- **`[agents.*]` 可扩展**：覆盖内置 profile 或注册自定义 agent CLI；默认不开启危险 bypass，写任务仍走审批 + 隔离 worktree。只读任务仅派给能用 `readonly_args` 强制只读的 CLI（`claude` / `cursor` / `opencode` / `aider` / `pi` / `codex-cli`），其余需显式 `allow_unenforced_readonly = true`。
- **ZCode 零配置自动探测**：自动识别标准安装路径——Windows 的系统标准应用路径、`%ProgramFiles%` 及 `%LOCALAPPDATA%`，macOS 的 `/Applications/ZCode.app` 与 `~/Applications/ZCode.app`（CLI 入口为应用包内 `Contents/Resources/glm/zcode.cjs`）。
- **安全模式对齐**：写任务严格映射至 `--mode edit`，只读任务映射至 `--mode plan`，严格拒绝破坏性 `yolo` 模式。
- Lead Codex 自动生成依赖任务图。
- **一键编排模板**：Magentic / Google ADK Graph / Mass / Sequential / Maker–Checker / Debate / Blackboard 等拓扑，见 [ORCHESTRATION_PATTERNS.md](docs/ORCHESTRATION_PATTERNS.md)；`lightworker template run …` 或管理页「编排模板」。
- Explorer、Executor、Reviewer 采用明确角色和结构化结果。
- `auto_readonly` 默认自动运行只读任务，将写任务停在审批状态。
- Codex、ZCode、DeepSeek V4、Claude、Gemini 等模型通过模型目录选择。
- SQLite WAL 保存任务、依赖、事件、PID、结果和 worktree。
- MCP Server 与 CLI 使用同一套调度器和状态库。
- Worker 取消会终止完整进程树。
- 本地管理页可创建、筛选、审批、取消任务，并查看结果与事件流。
- 任务创建时固定网关、上游模型、模型目录 revision 和协议模式；目录改变后旧任务会失败关闭，避免运行中漂移。
- 网关显式声明 `responses`、`translated_responses`、`chat_to_responses`、`web_search`、`codex_tools` 和 `native_subagents` 等能力。
- 审批绑定 `approval_id + scope_digest`，覆盖文件范围、网关、能力、沙箱、worktree 和目录 revision。
- 稳定 Prompt v5 Profile/执行通道前缀与 cache cohort 分组，记录缓存输入 token 和命中率。
- `planner`、`fast_worker`、`deep_worker`、`reviewer` 四个可配置 Worker Profile。
- SQLite 物化冷/暖缓存样本，Dashboard 分开展示总体、冷启动、暖缓存与路由核验状态。
- 不允许 `danger-full-access`，不自动提交、推送或合并。
- Worktree 创建前检查本地与 `origin` 完整 ref 命名空间，创建后核验实际分支和目录归属。

### 0.9.0 本地升级重点

- **通用 Agent CLI Harness**：`GenericCliWorker` 按声明式 profile 运行 Claude Code、Cursor、Gemini、OpenCode、Aider、Goose、Copilot 等 headless CLI；`[agents.*]` 可覆盖内置 profile 或注册自定义 CLI。
- **一键编排模板**：Magentic / Google ADK Graph / Maker–Checker / Debate / Blackboard 等拓扑，CLI、MCP、API 与管理页「编排」页均可一键派发。
- **权限默认收紧**：只读任务仅在 CLI 参数能强制只读时运行；各 CLI 的自动放权参数默认关闭，需 profile 显式开启。

### 0.8.0 本地升级重点

- **原生双执行引擎**：完整实现 `ZCodeWorker` 与 `CodexWorker` 双抽象。
- **Windows ZCode 路径自动发现**：开箱即用支持 Windows ZCode 环境。
- **System Overview & Doctor 支持**：UI 与诊断命令实时展示双 Harness 环境状态。
- **ZCode 路由与结果解析修复**：ZCode 任务不再被错误迁移到网关，兼容 CLI 的多行 JSON 终态输出，并隔离其缓存 Cohort。
- **双 Harness 委派校验**：批量委派、自动规划子任务和管理页均保留 `harness`，并显示 ZCode Provider 套餐状态（不返回密钥）。

### 0.6.0 升级回顾

- **真实 Codex 原生 Subagent Bridge**：支持原生 `spawn_agent` 与等待线程回写。
- **动态能力路由**：网关显式声明能力，按需分发。

### 快速安装

从 v0.9.0 Release 直接安装已验证的通用 Wheel 包：

```bash
python -m pip install https://github.com/ncepuee/LightWorker/releases/download/v0.9.0/lightworker-0.9.0-py3-none-any.whl
lightworker init
lightworker doctor
```
