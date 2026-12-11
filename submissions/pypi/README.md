# LightWorker → PyPI 可信发布配置

本目录提供 GitHub Actions 的 PyPI 发布 workflow，采用 **Trusted Publishing（OIDC）**，无需任何 API token。

## 文件

- `publish.yml`：放到仓库 `.github/workflows/publish.yml`

## PyPI 端必须填写的字段（核对）

在 https://pypi.org/manage/account/publishing/ 的 pending publisher 里：

| 字段 | 值 |
|---|---|
| PyPI Project Name | `lightworker` |
| Owner | `ncepuee` |
| Repository name | `LightWorker` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

**关键**：Environment name 必须填 `pypi`，与 `publish.yml` 里的 `environment: pypi` 一致；Workflow name 必须填文件名 `publish.yml`。任何不一致都会导致 OIDC 校验失败。

注意：pending publisher 不占用项目名。`lightworker` 目前未被注册，首次发布成功后才真正占名，所以请尽快完成首次发布。

## GitHub 端步骤

1. 把 `publish.yml` 复制到仓库的 `.github/workflows/publish.yml`。
2. 在仓库 Settings → Environments → 新建名为 `pypi` 的 environment（名字必须与上面一致；可加Required reviewers 做审批保护）。
3. 提交并推送到 `main`。
4. 触发发布（二选一）：
   - 推新 tag：`git tag v0.11.0 && git push origin v0.11.0`（需先同步 `pyproject.toml` 与 `lightworker/__init__.py` 的版本号）。
   - 或在 Actions 页手动运行 `Publish to PyPI`（workflow_dispatch）。
5. 首次发布建议先用手动运行验证：确认 Actions 日志里 PyPI 发布步骤通过，再打正式 tag。

## 版本对应

- 当前远端 `main` 版本为 `0.10.0`，tag `v0.10.0` 已存在。
- 若直接对现有 `v0.10.0` 重新运行 workflow（手动 dispatch 到该 ref），PyPI 会创建 `0.10.0` 项目页。
- PyPI 不允许覆盖同名同版本文件；后续发布必须升版本。

## 发布后

回到 WorkBuddy Connector 包，把 `cli.json` 三处 `init` 命令从 GitHub 安装改为：

```
python -m pip install lightworker
```

然后重新跑一遍包校验。
