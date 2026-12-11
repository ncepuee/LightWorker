# LightWorker Connector（WorkBuddy 开放平台提交包）

按 WorkBuddy 开放平台 Connector 规范准备的提交包，采用 **CLI + Skill** 方案。这样 WorkBuddy 可以托管 Python 运行时，避免 MCP stdio 只能自动准备 Node.js 的限制。

## 包内容

- `connector-meta.json`：元信息，`source=lightworker`、`type=cli`、`minWorkbuddyVersion=5.0.0`、无认证字段。
- `cli.json`：各平台生命周期命令。
  - `runtime`：Python `>=3.11`，由 WorkBuddy 托管虚拟环境。
  - `init`：通过 `python -m pip install "git+https://github.com/ncepuee/LightWorker.git"` 安装。
  - `status`：一行 Python 输出 `{"ready": true, "version": ...}`，配合 `statusMatchJson` 判定已连接；未安装时非零退出。
  - `unAuth`：幂等 no-op（LightWorker 不保存任何账号凭证）。
  - 省略 `auth`：本连接器无账号、无 token、无 OAuth。
- `icon.svg`：64×64 原生 SVG 图标。
- `skills/lightworker/SKILL.md`：教 WorkBuddy 使用 CLI 命令完成编排、审批与结果判读。

## 用户前置条件

- 无需预装 Python 或 LightWorker；WorkBuddy 托管运行时并安装 CLI。
- 任务目录是用户本机绝对路径；写任务需要干净的 Git 仓库。

## 提交前必须处理

1. **`init` 当前从 GitHub 仓库安装**。这是临时方案：先把 `lightworker` 包名注册到 PyPI 并发布 wheel，再把三处 `init` 命令改成 `python -m pip install lightworker`，公开审核会更稳。
2. GitHub 仓库默认分支必须包含可运行的 `lightworker` CLI（`pyproject.toml` 已有 `project.scripts` 入口）；确认 `pip install git+...` 在干净虚拟环境中成功。
3. `statusMatchJson` 需要 WorkBuddy 4.24.0+；包内已声明 `minWorkbuddyVersion=5.0.0`。
4. 在 Windows / macOS / Linux 各跑一遍 `init → status → unAuth`，确认 `status` 10 秒内返回且无副作用。

## 未改动的部分

- 未修改 LightWorker 源码、`config.toml`、DSH 插件包或现有 MCP 配置。
