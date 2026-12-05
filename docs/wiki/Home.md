# LightWorker Wiki

Welcome to the **LightWorker** Knowledge Base and Documentation Center.

LightWorker is a lightweight, local-first multi-agent task runner and delegation framework with native dual-harness execution support for both **OpenAI Codex** and **ZCode / GLM CLI**.

---

## 📚 Documentation Navigation

### Architecture & Core Concepts
- [Architecture Overview](Architecture-Overview.md) — Internal execution pipeline, Task DAG, SQLite WAL, and multi-agent topology.
- [Dual Worker Harness](Dual-Worker-Harness.md) — Deep dive into `CodexWorker` and `ZCodeWorker` mechanics, execution sandboxing, and zero-config discovery.
- [Codex Native Bridge](Codex-Native-Bridge.md) — Durable dispatch tickets, ticket leasing, native `spawn_agent`, and thread callbacks.

### Security & Isolation
- [Security & Isolation](Security-and-Isolation.md) — Worktree sandboxing, scope digests, approval models, and safe default policies.

---

## 🚀 Quick Links
- **GitHub Repository**: [ncepuee/LightWorker](https://github.com/ncepuee/LightWorker)
- **Releases & Changelog**: [v0.8.0 Release Notes](https://github.com/ncepuee/LightWorker/releases/tag/v0.8.0)
- **Issue Tracker**: [GitHub Issues](https://github.com/ncepuee/LightWorker/issues)
