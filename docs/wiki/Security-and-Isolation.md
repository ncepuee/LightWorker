# Security & Isolation

LightWorker is local-first: it never automatically commits, merges, pushes, publishes, or grants `danger-full-access`. This page summarizes the safe defaults and the local threat model. The canonical policy lives in [SECURITY.md](https://github.com/ncepuee/LightWorker/blob/main/SECURITY.md) on the main repository.

## Secure defaults

| Boundary | Default behavior |
|---|---|
| Web Console | Only the literal loopback addresses `127.0.0.1` / `::1` are allowed |
| Mutating API calls | Require a per-process session token (protects against browser cross-site writes; not an authentication boundary against same-user processes) |
| Read-only tasks | Can run automatically under `auto_readonly` |
| Write tasks | Manual approval, executed in an isolated Git worktree |
| Approval scope | Each approval binds `approval_id` plus a SHA-256 scope digest; a task spec that changes after approval is refused |
| User Codex configuration | Ignored by Workers by default, avoiding inheritance of MCP servers with external write access |
| Git and external systems | Never automatically commit, merge, push, or publish |

## Task isolation

- **Read-only kinds** (`plan`, `explore`, `review`, `image`) are forced to a read-only sandbox; the ZCode harness maps them to `--mode plan` and never emits the unconstrained `yolo` mode.
- **Write tasks** (`execute`) run in an isolated Git worktree created per task; the worktree creation checks the full local and `origin` ref namespace before creating, and verifies branch and directory ownership after.
- **Process cleanup**: cancelling or timing out a task terminates the full worker process tree; since v0.8.0 a scheduler restart probes pid liveness instead of blanket-orphaning, and a reaper clears tasks whose unowned worker process exited without reporting a result.

## Least-privilege worker environment

Workers inherit a minimal environment allowlist (system paths, proxy variables, CA bundles) plus the `worker_env_allowlist` from config. The ZCode harness additionally passes through `ZCODE_*` runtime hints injected by the ZCode desktop app — these carry paths and build metadata, never credentials. Gateway credentials are passed only to the CLI that needs them and never appear in task results, events, or the web console (the doctor API reports a boolean `api_key_configured`, not key material).

## Context Packs

Context Packs are explicit, size-bounded, credential-screened, JSON-encoded untrusted reference data attached to a task. Their content is excluded from public task responses and cache telemetry, and never read implicitly from repository files, logs, environment files, or arbitrary paths.

## Reporting a vulnerability

Use the repository Security tab's **Report a vulnerability** action to open a private GitHub Security Advisory. Include the affected version, reproduction steps, expected impact, and any suggested mitigation. Do not open a public issue for an active vulnerability.
