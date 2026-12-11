# Submissions

WorkBuddy 开放平台与 PyPI 的提交材料归档。本目录只存放发布/提交产物，**不是 LightWorker 源码**；源码改动、git 历史、`.github/workflows/` 均未在此目录内被修改。

## 目录结构

```
submissions/
├── workbuddy-skill/          # 当前方案：个人开发者可上传的独立 Skill
│   ├── SKILL.md              # 技能说明（含中英文字段、CLI 工作流、安全边界）
│   ├── references/commands.md  # CLI 命令速查
│   ├── icon.svg              # 矢量图标
│   ├── logo.png              # 512×512 透明 PNG 头像
│   ├── logo.jpg              # 512×512 白底 JPG 头像
│   └── lightworker-skill.zip # 可直接上传的成品包
├── workbuddy-connector/      # 历史方案：官方市场 Connector（个人开发者受限）
│   ├── connector-meta.json
│   ├── cli.json              # CLI 生命周期配置，init 为 pip install lightworker
│   ├── icon.svg
│   ├── README.md
│   ├── skills/lightworker/SKILL.md
│   └── lightworker-connector.zip
└── pypi/                     # PyPI Trusted Publishing 配置与发布产物
    ├── publish.yml           # GitHub Actions workflow，需放到 .github/workflows/
    ├── README.md             # PyPI publisher 配置字段说明
    └── artifacts/
        ├── lightworker-0.10.0-py3-none-any.whl
        └── lightworker-0.10.0.tar.gz
```

## 使用说明

### WorkBuddy Skill（当前方案）

`workbuddy-skill/lightworker-skill.zip` 是已通过结构校验与完整性检查的上传包。上传地址：<https://open.workbuddy.cn/dashboard>，在「技能 / Skill」页新建并上传。头像要求 512×512、≤500KB、JPG/PNG；`logo.png`（透明）与 `logo.jpg`（白底）均满足，透明不被接受时改用 JPG。

> 待改进：`SKILL.md` 当前以 CLI 命令为主，尚未写入 MCP 工具（`run_open` / `worker_spawn`）与 `agent` 字段的多 harness 调度工作流。补上后需重新打包上传。

### WorkBuddy Connector（历史方案）

个人开发者在开放平台无法公开上传 MCP/Connector，故保留为参考。`cli.json` 的 `init` 已改为 `python -m pip install lightworker`，无认证字段（LightWorker 无账号体系）。

### PyPI

`publish.yml` 通过 GitHub Actions Trusted Publishing 发布，PyPI publisher 字段：Project `lightworker`、Owner `ncepuee`、Repository `LightWorker`、Workflow `publish.yml`、Environment `pypi`。0.10.0 已首发成功。

> 待办：PyPI 项目页 logo 未显示，因 README 使用相对路径图片，PyPI 会剥离。下次发版（如 0.10.1）前将 README 图片改为 `https://raw.githubusercontent.com/ncepuee/LightWorker/main/lightworker/web/...` 绝对 URL，再打 tag 发布。

## 校验和

| 文件 | SHA256 |
| --- | --- |
| `workbuddy-skill/lightworker-skill.zip` | `5a86c3b302d235136f32aa369527daee18862b6accc74ce49dc0b98cbf74aa95` |
| `workbuddy-connector/lightworker-connector.zip` | `9bd1518836bad65a48da5fc2d27ee6525121b38423420d45192b5211b46ecb10` |
| `pypi/artifacts/lightworker-0.10.0-py3-none-any.whl` | `db0fabb0bbe7925a17644baaa8e8298b54a5d0397aa525f81459aeb4e1e7a09e` |
| `pypi/artifacts/lightworker-0.10.0.tar.gz` | `94e0d5841ed770ba59f2da613280002c3eb1a7881e05036df7c45abb75cd1c96` |
