<p align="center">
  <img src="lightworker/web/logo.svg" alt="LightWorker task graph converging into an execution core" width="112">
</p>

<h1 align="center">LightWorker</h1>

<p align="center"><a href="README.md">English</a> | 中文</p>

<p align="center"><strong>面向多种原生 Harness 的本地优先多 Agent 委派与审批控制调度器。</strong></p>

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
  <a href="#快速安装">快速安装</a> ·
  <a href="#本地管理页">Web Console</a> ·
  <a href="#原生-harness">原生 Harness</a> ·
  <a href="SECURITY.md">安全策略</a> ·
  <a href="https://github.com/ncepuee/LightWorker/releases">Releases</a> ·
  <a href="CONTRIBUTING.md">贡献</a>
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

<p align="center"><sub>Antigravity · Claude Code · Codex · DeepSeek Harness · Grok Build · OpenCode · WorkBuddy · ZCode<br>图标来自 <a href="https://lobehub.com/icons">LobeHub</a>。Grok Build 使用 Cursor 标，ZCode 使用智谱标。</sub></p>

LightWorker 是一个本地优先、零运行时依赖的轻量多 Agent Worker Runner。原生 Harness 覆盖 Antigravity、Claude Code、Codex、DeepSeek Harness、Grok Build、OpenCode、WorkBuddy 和 ZCode：执行端页面显示登录与 MCP 接入，同一个客户端也可以作为 Worker 跑任务。声明式 Agent Profile 还可以接入 Gemini、Aider、Goose 等 headless CLI。任务 DAG 存在 SQLite，写任务进入隔离 Git worktree。

**v0.10.0 新增功能。** 执行端页面统一显示 Antigravity、Codex、DeepSeek Harness、Grok Build、OpenCode 和 WorkBuddy 的登录状态与 MCP 接入方式。轻量模式提供 7 个工具，用于创建协作任务、派发执行端、读取进度和处理审批。[版本说明](RELEASE_NOTES_v0.10.0.md)

- **原生 Harness**：执行端页面与 Worker 覆盖 Antigravity、Claude Code、Codex、DeepSeek Harness、Grok Build、OpenCode、WorkBuddy、ZCode。`ClaudeWorker` / `CodexWorker` / `ZCodeWorker` 是专用实现，其余走内置 Agent Profile 或 `GenericCliWorker`。`lightworker submit --harness <name>` 选择执行端。
- **可扩展的执行端配置。** 使用 `[agents.*]` 覆盖内置配置或注册自定义 CLI。系统默认将原工作区的只读任务派给具有只读约束的执行端，写任务进入审批和隔离 worktree。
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

### v0.9.0 引入的功能

- **通用 Agent CLI Harness**：`GenericCliWorker` 按声明式 profile 运行 Claude Code、Cursor、Gemini、OpenCode、WorkBuddy Code、Aider、Goose、Copilot 等 headless CLI；`[agents.*]` 可覆盖内置 profile 或注册自定义 CLI。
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

从 v0.10.0 Release 直接安装已验证的通用 Wheel 包：

```bash
python -m pip install https://github.com/ncepuee/LightWorker/releases/download/v0.10.0/lightworker-0.10.0-py3-none-any.whl
lightworker init
lightworker doctor
```

发行包的 SHA-256 可在 [v0.10.0 校验文件](https://github.com/ncepuee/LightWorker/releases/download/v0.10.0/SHA256SUMS-v0.10.0.txt) 中核对。

## 本地管理页

在项目目录运行：

```bash
lightworker web
```

默认监听 8766。[打开管理页](http://127.0.0.1:8766/)。执行端卡片在 [执行端页面](http://127.0.0.1:8766/#/agents)。

## 原生 Harness

LightWorker 先接入你正在用的客户端，再把任务派回这些 Harness。在管理页打开 **执行端**，可以看到登录状态和 MCP 接入。轻量模式提供 7 个工具，用于创建协作任务、派发执行端和处理审批。完整模式增加规划器、任务图，以及 Codex 上的原生子代理桥。

| | Harness | MCP 接入 | Worker |
|---|---|---|---|
| <img src="lightworker/web/antigravity-icon.svg" alt="" width="20" height="20"> | [Antigravity](https://lobehub.com/icons/antigravity) | `lightworker mcp-install --target antigravity` 写入 `~/.gemini/config/mcp_config.json` | `antigravity` |
| <img src="lightworker/web/claude-icon.svg" alt="" width="20" height="20"> | [Claude Code](https://lobehub.com/icons/claude) | `lightworker mcp-install --target claude` 调用 `claude mcp add-json --scope user`（用户级，存于 `~/.claude.json`） | `ClaudeWorker` |
| <img src="lightworker/web/codex-icon.svg" alt="" width="20" height="20"> | [Codex](https://lobehub.com/icons/codex) | `lightworker mcp-install --target codex` 写入 `$CODEX_HOME/config.toml` | `CodexWorker` |
| <img src="lightworker/web/deepseek-icon.svg" alt="" width="20" height="20"> | [DeepSeek Harness](https://lobehub.com/icons/deepseek) | `lightworker mcp-install --target dsh` 生成插件包，在「插件」页添加 | `dsh` |
| <img src="lightworker/web/cursor-icon.svg" alt="" width="20" height="20"> | [Grok Build](https://lobehub.com/icons/cursor) | `lightworker mcp-install --target grok` 写入 `~/.grok/config.toml`（可用 `GROK_HOME` 改目录） | `grok`、`cursor` |
| <img src="lightworker/web/opencode-icon.svg" alt="" width="20" height="20"> | [OpenCode](https://lobehub.com/icons/opencode) | `lightworker mcp-install --target opencode` 写入用户级 OpenCode 配置 | `opencode` |
| <img src="lightworker/web/workbuddy-icon.svg" alt="" width="20" height="20"> | [WorkBuddy](https://lobehub.com/icons/workbuddy) | `lightworker mcp-install --target workbuddy` 写入 `~/.workbuddy/mcp.json` | `workbuddy` |
| <img src="lightworker/web/zhipu-icon.svg" alt="" width="20" height="20"> | [ZCode](https://lobehub.com/icons/zhipu) | 作为 Worker 自动探测安装路径，没有单独的 MCP 安装器 | `ZCodeWorker` |

下面是各客户端的接入步骤。

## 接入 Claude Code

「执行端 → Claude Code 原生适配」显示检测到的 Claude Code CLI、本机登录状态和 LightWorker MCP 接入情况。点击 **接入 Claude Code** 会通过官方命令 `claude mcp add-json --scope user` / `claude mcp remove --scope user` 注册用户级 MCP。运行中的 Claude Code 会不断改写 `~/.claude.json`（设置了 `CLAUDE_CONFIG_DIR` 时为 `$CLAUDE_CONFIG_DIR/.claude.json`），所以 LightWorker 不直接改这个文件。如果已注册的条目失效（例如项目目录搬走或解释器不存在），卡片会提示原因，点 **更新 MCP 配置** 即可修复。

```bash
python -m lightworker mcp-install --target claude
claude mcp get lightworker
```

独立 CLI 的登录与 Claude 桌面版互不相通。派任务前先运行一次 `claude auth login`（或点卡片上的 **OAuth 登录**），也可以使用 `ANTHROPIC_API_KEY`。`--full` 切换完整工具集，`--remove` 移除接入。打开新的 Claude Code 会话即可加载工具。

Claude Code 同时也是 Worker 执行端：`harness = "claude"` 由 `ClaudeWorker` 执行，使用 `claude -p --output-format stream-json` 实时流，记录会话 ID 和实际服务的模型，映射 token、提示缓存与费用遥测；只读任务使用 plan 模式加工具黑名单。默认 `claude_isolation = "full"`，Worker 不加载你的 hooks、插件、MCP 和 CLAUDE.md。详见 [Dual-Worker-Harness](docs/wiki/Dual-Worker-Harness.md#5-native-claude-code-harness-claudeworker)。

## 接入 Codex MCP

运行 `python -m lightworker web`，进入 **执行端 → Codex 原生适配**，点击 **接入 Codex**。默认的轻量模式提供 7 个工具，用于创建协作任务、派发执行端、读取结果和处理审批。需要规划器、任务图或原生子代理桥接时，可以切换到完整模式。[打开执行端页面](http://127.0.0.1:8766/#/agents)。

也可以在运行控制台的 Python 环境中安装并检查接入。

```bash
python -m lightworker mcp-install --target codex
codex mcp get lightworker
```

安装器会在 `$CODEX_HOME/config.toml`（默认 `~/.codex/config.toml`）注册与控制台共用状态目录的 MCP。打开新的 Codex 对话后，可以说“用 LightWorker 派一个只读任务，检查当前项目的测试入口”。命令行也支持用 `--full` 切换完整模式，或用 `--remove` 移除接入。

## 接入 OpenCode MCP

「执行端 → OpenCode 原生适配」会把 LightWorker 写入 OpenCode 的用户级配置（`~/.config/opencode/opencode.json`，只存在 `opencode.jsonc` 时写 jsonc）。安装优先调用官方 `opencode mcp add --global`，以便保留 JSONC 注释；CLI 不可用时回退到对同一文件的保注释文本编辑。由于 `opencode mcp list` 只读项目配置，卡片状态直接解析全局配置文件。

```bash
python -m lightworker mcp-install --target opencode
```

接入结果可在「执行端 → OpenCode 原生适配」卡片上查看（检测到的 CLI、配置路径、是否已注册）。`--full` 切换完整工具集，`--remove` 移除接入；`python -m lightworker mcp-config --format opencode` 会输出同一段 JSON 片段，方便手动粘贴。打开新的 OpenCode 会话即可加载工具。

## 接入 WorkBuddy

「执行端 → WorkBuddy 原生适配」会把 LightWorker 写入 WorkBuddy 用户级配置 `~/.workbuddy/mcp.json`，只修改/删除 `mcpServers.lightworker`，其余 MCP（含 `disabled` 状态）保持原样，写入前自动备份。

```bash
python -m lightworker mcp-install --target workbuddy
python -m lightworker mcp-config --format workbuddy
```

WorkBuddy 对新增 stdio MCP 要求手动信任：接入后请在 WorkBuddy 的连接器/MCP 管理页信任 LightWorker 并重载 MCP，卡片状态才会显示「MCP 已接入」。`--full` 切换完整工具集，`--remove` 移除接入。

WorkBuddy 同时也是 Worker 执行端：内置 `workbuddy` Agent Profile 自动探测 PATH 上的 `workbuddy` / `codebuddy` / `cbc`，以及桌面版内置 CLI（`WORKBUDDY_RESOURCES_PATH` 或 `<install-dir>\versions\*\resources\app.asar.unpacked\cli\bin\codebuddy`），以 `codebuddy -p --output-format json` 一次性执行任务；只读任务使用 `--permission-mode plan`，写任务使用 `acceptEdits`。模型可走 LightWorker 既有的 `workbuddy/*` 网关路由（OpenCodex → WorkBuddy Bridge），CLI 侧无需额外密钥。

## 接入 DeepSeek Harness

「执行端 → DeepSeek Harness 原生适配」会生成一个 **configuration-only 的 DSH 插件包**（包内不执行代码，只插入 DSH 自带的 MCP client 行），默认位于 `%LOCALAPPDATA%\LightWorker\dsh\lightworker-dsh-mcp`，包含 LightWorker stdio MCP 的启动参数、DeepSeek 品牌图标、中英文 locale 与详情页。生成后打开 DeepSeek Harness 桌面版 →「插件 / Plugins」页 →「添加插件 / Add plugin」选择该目录，DSH 会热加载并启动 LightWorker MCP，新会话中出现 `mcp__lightworker__*` 工具。

```bash
python -m lightworker mcp-install --target dsh
```

`--full` 切换完整工具集并重新生成插件包；`--remove` 删除生成的插件包（插件已装入 DSH profile 时会拒绝，需先在 DSH「插件」页移除）。DSH 会从 MCP 子进程环境中剔除名称含 `KEY` / `PASSWORD` / `SECRET` / `TOKEN` 的变量以及 `DSH_*`，依赖环境变量取密钥的网关请在 LightWorker 配置文件中改用其他凭据来源。

DSH 同时可以作为 Worker 执行端：内置 `dsh` Agent Profile 通过 `dsh headless --json` 一次性执行任务（只读任务 → `--permission-mode read-only`，写任务 → `workspace-write`，审批固定 `never`），需要 `dsh` CLI 在 PATH 中，并让 headless profile 能取得模型凭据（`DEEPSEEK_API_KEY` 或 `.env`）。

## 接入 Antigravity

「执行端 → Antigravity 原生适配」把 LightWorker 写入 `~/.gemini/config/mcp_config.json`。卡片显示桌面版和 CLI 是否存在，以及 `lightworker` 条目是否已配置。

```bash
python -m lightworker mcp-install --target antigravity
python -m lightworker mcp-config --format antigravity
```

`--full` 切换完整工具集，`--remove` 移除接入。Antigravity 桌面版使用已登录的 Google 账号。内置 `antigravity` profile 通过 Antigravity CLI 执行任务。

## 接入 Grok Build

「执行端 → Grok Build 原生适配」会在 `PATH` 和 `~/.grok/bin` 中查找 CLI，并把 LightWorker 写入 `~/.grok/config.toml`，表结构与 Codex 的 `[mcp_servers.lightworker]` 相同。配置不在默认目录时设置 `GROK_HOME`。卡片只报告本机登录状态，不读取凭据内容。

```bash
python -m lightworker mcp-install --target grok
```

`--full` 切换完整工具集，`--remove` 移除接入。打开新的 Grok Build 会话即可加载工具。`grok` 和 `cursor` Worker 可以运行经过审批的单轮写任务。
