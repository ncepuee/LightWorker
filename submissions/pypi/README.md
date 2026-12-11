# LightWorker → PyPI 可信发布配置

0.10.0 已通过 GitHub Actions **Trusted Publishing（OIDC）** 发布到 PyPI，发布时没有使用 API token。本目录是这次发布的归档。

- `publish.yml` 与 `main` 上已生效的 `.github/workflows/publish.yml` 内容相同。
- `artifacts/` 里的 wheel 和 sdist 是 GitHub Release [`v0.10.0`](https://github.com/ncepuee/LightWorker/releases/tag/v0.10.0) 的原始文件，校验和与该 Release 的 `SHA256SUMS-v0.10.0.txt` 一致。

## 已生效的 PyPI publisher

Trusted Publisher 配置在 <https://pypi.org/manage/project/lightworker/settings/publishing/>：

| 字段 | 值 |
|---|---|
| PyPI Project Name | `lightworker` |
| Owner | `ncepuee` |
| Repository name | `LightWorker` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

Environment name 必须是 `pypi`，与 workflow 里的 `environment: pypi` 一致；Workflow name 必须是文件名 `publish.yml`。不一致会导致 OIDC 校验失败。

## 下次发布

PyPI 不能覆盖已经发布的 `0.10.0`。下次发布前：

1. 同步提高 `pyproject.toml` 和 `lightworker/__init__.py` 的版本号。
2. 推送对应 tag，例如 `git tag v0.10.1 && git push origin v0.10.1`。tag 必须以 `v` 开头，并且等于 `v` 加包版本。也可以在 Actions 页手动运行 `Publish to PyPI`。
3. 发版前把 README 里的图片改成 `https://raw.githubusercontent.com/ncepuee/LightWorker/main/...` 绝对地址。PyPI 会去掉相对路径图片，所以项目页目前不显示 logo。
