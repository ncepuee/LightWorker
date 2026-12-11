# Changelog

## Unreleased

### Added

- 执行端页面新增 Claude Code 原生适配（LobeHub Claude 图标）：发现 Claude Code CLI（npm `claude.cmd` 优先解析为包内 `claude.exe`），显示版本与 `claude auth status` 登录状态，支持 OAuth 登录；通过官方 `claude mcp add-json/remove --scope user` 注册用户级 LightWorker MCP，轻量／完整切换。卡片会识别失效的已注册条目（解释器不存在、`PYTHONPATH` 不含 LightWorker）并提示一键更新。CLI 同步支持 `mcp-install --target claude` 与 `mcp-config --format claude`。
- **原生 Claude Code Harness（`ClaudeWorker`）**：`claude` 执行端从通用 profile 升级为专用 worker，使用 `--output-format stream-json --verbose` 实时流，提示词走 stdin。
  - 实时 `claude.*` 事件（init / assistant / user / result / permission_denied），超长字符串截断，init 只保留路由相关字段。
  - `session_id` 回写 `backend_session_id`；`claude_session_persistence = true` 时可用 `claude --resume <id>` 复盘 worker 会话。
  - 路由审计：记录实际服务的模型（`worker.route_observed`），按显式请求的 `--model`（完整 id 或 `sonnet` / `opus[1m]` 等别名）判定 `verified` / `mismatch`；未指定模型为 `unverified`。只有显式 `requested_model` 会转发给 `--model`。
  - 遥测：`result.usage` 映射到 `worker.usage`（总输入 = input + cache_read + cache_creation，命中 = cache_read），并记录 `total_cost_usd`、轮数、耗时。
- `[runner]` 新增 `claude_isolation`（`full` / `mcp` / `off`，默认 `full`）、`claude_max_budget_usd`（映射 `--max-budget-usd`，0 为不限）、`claude_session_persistence`。

### Fixed

- 修复 Claude Code 登录态探测：`claude auth status` 未登录时退出码为 1 但仍输出 JSON，之前一律显示「待检查」，现在正确显示「未登录」。
- Claude Code 以 `subtype: "success"` + `is_error: true` 报告的失败（如未登录 `api_error: "no_credential"`）、拒答、预算／轮数／结构化输出重试上限，现在都会让任务失败并给出原因，不再当作空结果。
- `--json-schema` 传给 Claude Code 前去掉 `$schema`（draft 2020-12）声明，Claude Code 的校验器不认这个声明。

### Security

- `claude_isolation = "full"`（默认）使用 `--safe-mode --strict-mcp-config`：worker 不加载用户／项目的 hooks、插件、skills、MCP 服务器与 CLAUDE.md，避免递归调用 LightWorker 自身 MCP。
- 只读任务在 `--permission-mode plan` 之外再加 `--disallowedTools Edit,Write,NotebookEdit`，且始终 `--permission-prompts none`。
- Worker、状态探测和 OAuth 登录都会去除把进程绑定到父 Claude Code 会话的环境变量（`CLAUDECODE`、`CLAUDE_CODE_SESSION_ID`、`CLAUDE_CODE_HOST_*`、`CLAUDE_CODE_SIMPLE` 等），`ANTHROPIC_*` 凭据与 `CLAUDE_CONFIG_DIR` 等用户配置照常透传。

## 0.10.0 - 2026-12-08

### Added

- 新增持久化 Run、Worker 收件箱与审批管理。轻量 MCP 使用 7 个工具，完整模式保留规划、任务图与原生子代理功能。
- 执行端页面支持 WorkBuddy 的 CLI、登录状态与用户级 MCP 接入。
- 编排模板新增 PaperOrchestra 写作流程。模型目录支持本机网关同步。
- 统一执行端页面中 Antigravity 和 Codex 原生适配卡片的布局，宽屏并排、窄屏堆叠，并使用 LobeHub 的彩色品牌图标。
- 执行端页面新增 Codex 原生 MCP 接入、本机登录检测和轻量／完整工具集切换。CLI 同步支持 `mcp-install --target codex`，可沿用早期轻量版注册名称。
- 执行端页面新增 Grok Build（Cursor）原生适配：发现 `~/.grok/bin` 的 Grok Build CLI，本机登录与设备码，并把 LightWorker MCP 写入 `~/.grok/config.toml`。`cursor` 和 `grok` 可运行经过审批的单轮写任务。
- 执行端页面新增 DeepSeek Harness 原生适配：生成 configuration-only DSH 插件包（含 LobeHub DeepSeek 品牌图标、中英文 locale 与详情页），在 DSH「插件」页添加本地目录后以 `mcp__lightworker__*` 工具接入；CLI 同步支持 `mcp-install --target dsh`，`--full` 切换完整工具集，`--remove` 删除生成的插件包（插件已装入 DSH profile 时拒绝删除）。执行端 CLI 列表显示 `dsh` 的凭据来源（`DEEPSEEK_API_KEY` / `$DSH_HOME/.env`），未配置时提示 headless 不继承桌面版登录态。
- 执行端页面新增 OpenCode 原生适配：发现 OpenCode CLI（npm shim 优先解析真实二进制），把 LightWorker MCP 写入 `~/.config/opencode/opencode.json`（只存在 `opencode.jsonc` 时写 jsonc）——优先官方 `opencode mcp add --global` 以保留 JSONC 注释，CLI 不可用或目标是 jsonc 时回退到保注释的文本编辑，状态直接解析该文件（`opencode mcp list` 只读项目配置）。CLI 同步支持 `mcp-install --target opencode` 与 `mcp-config --format opencode`。
- 新增内置 `dsh` Agent Profile：`harness = "dsh"` 的任务由 `dsh headless --json` 一次性执行，只读任务映射 `--permission-mode read-only`、写任务映射 `workspace-write`，审批策略固定 `never`，NDJSON 的 `session` / `final` 事件回写会话标识与最终结果。

### Fixed

- 修复 Windows 中文环境下通过管道启动 MCP 时的消息编码，轻量和完整模式均可收发 UTF-8。
- 修复 OpenCode 登录态探测：v2+ 把凭证从 `auth.json` 迁移到 `~/.local/share/opencode/opencode.db`，现以只读方式查询 SQLite 的凭证元数据（不读取 token），登录卡片不再误报「待检查」。
- 修复 OpenCode 卡片图标：SVG 补上 `fill-rule="evenodd"`，与 LobeHub 官方图标一致，不再显示为实心黑方块。
- 网关模型探测和代理会将认证信息限定在配置的源站。

## 0.9.0 - 2026-12-05

### Added

- **通用 Agent CLI Harness**：在保留 Codex / ZCode 深度集成的同时，通过声明式 `AgentProfile` 支持主流 headless agent CLI（`claude`、`cursor`、`gemini`、`opencode`、`aider`、`goose`、`amp`、`copilot`、`kimi`、`qwen`、`droid`、`antigravity`、`crush`、`pi`、`grok`、`continue`、`rovo` 等）。
- `GenericCliWorker`：按 profile 组装 argv、映射只读/写权限参数、解析 text / JSON document / NDJSON 输出，并回写 `{harness}-managed` 路由审计字段。
- `[agents.<name>]` 配置：可覆盖内置 profile，或注册自定义 CLI（command / prompt_mode / args / output_format / env_prefixes / allow_auto_permissions）。
- doctor / Web Console：列出全部 harness 可用性；新建任务下拉框动态填充；gateway-less harness 自动禁用网关与 native_subagent。
- **一键编排模板**：内置 Magentic / Google ADK Graph / Mass / Sequential / Maker–Checker / Iterative Refine / Supervisor / Debate / Blackboard 等拓扑；`lightworker template list|show|run`、`orchestrate --template`、MCP 与 Web Console「编排模板」页均可调用。详见 [ORCHESTRATION_PATTERNS.md](docs/ORCHESTRATION_PATTERNS.md)。
- **编排 UI**：Web Console 新增「编排」页（拓扑卡片 + 分类筛选 + 详情预览 + 一键派发）；新建任务对话框的编排模板页改为可视化卡片选择。

### Fixed

- Generic CLI 安全收紧：Cursor 只读用 `--mode ask`；OpenCode 只读用 `--agent plan`；Aider 默认禁自动/脏提交，且 `--yes-always` 仅在 `allow_auto_permissions` 开启时附加；布尔配置拒绝字符串 `"false"` 误开。
- Amp / Copilot / Antigravity / Continue 改为正确的 headless prompt 形态；非 JSON 文本回退不再记为 schema 校验成功；`config.example.toml` 的 `[agents.*]` 示例移到 `[runner]` 全部键之后。

### Security

- 只读任务（explore / review / plan）在原工作区运行，现改为默认拒绝：只有 `readonly_args` 能让 CLI 自身只读的 profile 才接受只读任务（内置：`claude`、`cursor`、`opencode`、`aider`、`pi`、`codex-cli`）。其余 CLI 只能跑隔离 worktree 中的 execute 任务，除非显式设置 `allow_unenforced_readonly = true`（仅靠提示词约束）。派发时（`delegate_task` / `delegate_batch`）与 `GenericCliWorker` 启动前双重校验；doctor 新增 `readonly_supported` / `readonly_enforced` 字段。
- `pi` 改为 `-p` 单次输出模式；只读任务用 `--tools read,grep,find,ls --no-mcp` 禁用 bash / edit / write 与 MCP 工具（pi 本身没有审批机制）。
- `cursor` profile 不再回退到编辑器启动命令 `cursor`。
- `config.example.toml` 明确说明 git worktree 不是沙箱：`allow_auto_permissions` 只应在容器或一次性机器中开启。

### Changed

- `worker_harness` 与任务 `harness` 校验改为「专用 harness ∪ 已启用 agent profiles」，不再写死 `codex|zcode`。
- gateway-less 路由从仅 ZCode 推广为 `resolve_native_cli_route()`；`plan.schema.json` / MCP 的 harness 字段改为可扩展字符串。
- 默认仍拒绝危险 bypass；仅当 profile 显式 `allow_auto_permissions = true` 时，才附加各 CLI 的 auto-permission 参数。
- Generic CLI 显式 `--model` 会转发 `requested_model`（不再被 `{harness}-managed` 审计标记吞掉）。
- 暂不支持 `gatewayless=false` 的通用 profile（需网关注入时请用 `codex`）；`copilot` 不再错误回退到 `gh`。

## 0.8.0 - 2026-10-24

### Added

- 任务保存后端真实会话标识 `backend_session_id`：Codex 从 `thread.started`/`thread_id` 事件、ZCode 从 `--json` 文档的 `sessionId` 提取；事件流中出现即回写，任务结束时兜底落库，详情页与 API 公开展示。
- 重启对账改为 pid 存活探测：scheduler 重启后，worker 进程仍存活的任务保持 running 并记录 `task.reconciled`（状态与后端一致），进程已死的任务才标记 orphaned。
- 无主死进程收割：调度循环周期性检查不属于当前 scheduler 的 running/starting 任务，其 pid 已退出且无结果回写时标记 orphaned，消除「任务一直显示运行」。

### Fixed

- **打包修复**：`schemas/` 与 `web/` 随包分发（移入 `lightworker` 包内并声明 package-data）——此前 wheel 安装缺少 Schema 与管理页资源，CLI 建任务与管理页均不可用；源码检出用户不受影响。

### Changed

- `RunResult` 新增 `session_id` 字段；两个 Worker 实现均回传后端会话标识。

## 0.7.1 - 2026-08-31

### Fixed

- `delegate_batch` 现在读取并校验每个任务的 `harness`（codex/zcode），未填写时回退 `[runner] worker_harness`；zcode 与 `native_subagent` 互斥，显式 gateway 与 zcode 组合直接拒绝。
- 自动规划的子任务支持 `harness` 字段：`plan.schema.json` 新增枚举，Scheduler 校验并传递到子任务；未填写时使用默认执行端，`native_subagent` 强制 codex。
- ZCode 任务完全脱离网关路由：不再调用 `resolve_route`/目录校验，CLIProxyAPI/OpenCodex 离线不影响入队；模型标记为 `zcode-managed`，`upstream_model` 恒为空，路由核验恒为 `unverified`，不伪造已验证路由。
- 调度器不再把无网关的 ZCode 任务误迁移到默认网关（遗留 route-migration 仅作用于旧版任务）。
- ZCode `--json` 输出为单个多行 JSON 文档而非 NDJSON：新增整文档兜底解析并识别 `response` 终态字段，修复 "ZCode produced no parsable result"。
- 已配置网关时 ZCode 任务的 cache cohort 不再查找 legacy 网关导致入队失败。
- `config.example.toml` 的 Windows 路径示例改用 TOML 字面量字符串（单引号），避免 "Unescaped backslash" 解析错误。

### Added

- 管理页 System 视图显示 ZCode CLI 可用性、默认执行端与 ZCode Provider 套餐连接状态（名称、Base URL、模型数、Key 是否已配置——永不返回密钥本身）；doctor API 新增 `zcode_provider`。
- 新建任务对话框按执行端动态校验：ZCode 任务只检查 `zcode_available`，Codex 任务检查 CLI 与网关，按钮禁用与错误提示随之切换。

## 0.7.0 - 2026-08-31

### Added

- 双 Worker 执行端（harness）：任务可指定 `codex` 或 `zcode`，调度器按任务分发到对应 Worker 实现；`[runner] worker_harness` 设置默认执行端，`submit --harness` / MCP `delegate_task` / 管理页新建任务均可按任务覆盖。
- ZCode 无头 Worker：`zcode -p --json --cwd --mode` 驱动，权限映射为 read-only→`--mode plan`、workspace-write→`--mode edit`，永不使用 yolo 模式；`zcode_command` / `zcode_cli_path` 配置 CLI 入口。
- ZCode 任务的路由字段仅作审计记录（模型来自 Z.AI 登录，不经网关路由），route_verification 恒为 `unverified`；`harness` 纳入审批权限范围与 digest；`zcode` 与 `native_subagent` 通道互斥并在提交时失败关闭。
- doctor 新增默认执行端与 ZCode CLI 可用性。

## 0.6.0 - 2026-08-30

### Added

- Codex 原生子代理桥接：`native_subagent` 任务经过 durable dispatch ticket 由当前 Codex 会话真实 `spawn_agent`，并通过 `native_subagent_started`、`native_subagent_event`、`native_subagent_completed` 回写 thread ID、进度和终态结果。
- 任务状态机新增 `awaiting_native_dispatch` / `native_dispatching`，SQLite 保存原生线程标识、主机、租约、调度次数与最近状态，避免重复拉起。
- 领用租约过期后任务可安全回到待分派；重复或过期回写被拒绝。
- 管理页显示 Codex 原生桥接的等待与创建状态。

### Changed

- 原生子代理任务不再走 `codex exec` 兼容路径；本地 Scheduler 仅负责校验、预算与任务票据，实际子线程始终由 Codex 主会话拥有。

## 0.5.1 - 2026-08-28

### Added

- System 视图新增「目录 / 白名单 / 显式路由」三层计数芯片，并解释只有白名单内且已声明路由的模型可委派，避免把路由表误读为上游目录全集。
- 网关表新增「目录」列：上游目录模型数（含 live 合并标记）、workbuddy 计数与 revision 提示。
- 概览网关健康卡片在元信息行追加目录模型数。

## 0.5.0 - 2026-08-28

### Added

- 全新 Web Console（Mission Control 设计语言，零依赖、CSP 自闭合，无外部字体/CDN）：
  - 哈希路由四视图：概览（KPI 卡片、网关健康、审批收件箱、最近任务）、任务（看板/列表双视图 + 状态筛选芯片 + 搜索）、Cache Lab（目标命中率进度条与 Cohort 明细）、系统（运行时、预算与缓存配置、网关、模型路由、Worker Profile 全量配置）。
  - `Ctrl+K` 命令面板：搜索并跳转任务、直达常用命令（新建任务、刷新、清空历史、视图切换）。
  - 任务详情抽屉改为四标签布局（概览 / 结果 / 治理 / 时间线），JSON 输出带语法高亮，事件时间线按结果类型着色。
  - 相对时间显示、运行中状态脉冲动画、调度器实时状态卡、任务侧栏计数徽章、中/英双语全覆盖。

### Changed

- `styles.css` / `app.js` 全量重写为设计令牌驱动的设计系统；静态文件名与 CSP 策略保持不变，服务端无需改动。
- 修正 0.3.0 / 0.4.0 条目中过时的「尚未同步」标注。

## 0.4.0 - 2026-08-08

### Added

- 管理页新增「清空历史」按钮：一键删除已结束（完成/失败/阻塞/孤立/取消）的任务及其事件与用量记录，活跃与待审批任务不受影响。
- 新增 `POST /api/tasks/purge` 接口与 `store.purge_terminal_tasks`，删除后自动清理孤立的 root budget 记录。
- 新增 `image` 任务类型与 `image_worker` profile（骨架），预留 WorkBuddy Bridge 0.9.0 生图模型路由（`workbuddy-image/hunyuan-image-v3.0-art`），为下一版生图委派做准备。

### Fixed

- worker profile 校验的合法任务类型改为引用 `KNOWN_KINDS`，新增任务类型时不再因硬编码列表导致启动失败。

## 0.3.0 - 2026-08-05

### Added

- 能力感知网关路由和兼容性回退过滤。
- `lightworker_worker` / `native_subagent` 执行通道。
- WorkBuddy 提供方与计费类别审计。
- 模型级 `required_capabilities`；Chat-only WorkBuddy Bridge 默认要求 `chat_to_responses`。
- OpenCodex 模型目录 revision、模型数和 WorkBuddy 模型数快照。
- 绑定权限范围的审批 ID 与 SHA-256 digest。
- Worker 环境变量显式 allowlist。

### Changed

- Prompt 协议升级到 `lightworker.prompt.v5`，缓存 cohort 纳入执行通道、能力和目录 revision。
- 本地管理页显示提供方、执行通道、网关能力和审批范围。
- 本地管理页侧栏与健康接口显示由服务端注入的当前版本号。
- 经真实生成验证后，为 OpenCodex 网关声明 `chat_to_responses`，开放 `workbuddy/hy3` 的 LightWorker 路由。
- 对齐 WorkBuddy Bridge 0.5.0，自适应开放 11 个显式 WorkBuddy 模型入口，并在目录缺失时失败关闭。
- 全局 Worker 与单根任务并发上限从 2 提升为 3。
- Worktree 创建前检查本地与远程 tracking ref，创建后验证 HEAD 和目录。

### Safety

- 需要 `web_search` 的任务不会回退到不兼容的 translated 网关。
- 目录中可见但协议不兼容的 WorkBuddy 模型会在提交时失败关闭。
- 模型目录更新后，旧的未执行任务失败关闭并要求按新 revision 重建。
- 审批后任务范围发生变化时拒绝执行。
- 新增 `lightworker release` 确定性发布管线：按发布 SOP 逐步执行 PR 合并 → 版本归一 → 推送等 CI → 构建 + SHA256SUMS → tag 等 CI → GitHub Release，逐步输出状态、首次失败即停。发布流程本质是确定性操作，原生管线比沙箱内 LLM 更可靠（Windows 上 codex 沙箱会拒绝网络命令，已由多轮二分实验确认）。
- 新增 `[runner] codex_sandbox_network_access` 配置（默认关闭）：开启后 Worker 沙箱在保留 workspace-write 文件限制的同时放行出站网络，使 gh / git push 类发布任务成为可能。开启该开关时 Worker 不再使用 `--ephemeral`（ephemeral 会话会丢弃 `-c` 沙箱覆盖，导致网络仍被拦截），隔离性由 `CODEX_HOME` 继续保证。
