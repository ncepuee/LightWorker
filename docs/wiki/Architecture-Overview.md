# Architecture Overview

LightWorker is designed around three principles: **local-first persistence**, **zero third-party dependencies**, and **strict execution sandboxing**.

## 1. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                       Control Surfaces                      │
│     CLI (lightworker)   │   MCP Server   │   Web Console    │
└───────────────────────────────┬─────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────┐
│                    LightWorker Core Engine                  │
│   • Task Graph Scheduler (DAG)                              │
│   • Approval & Scope Digest Engine (SHA-256)                │
│   • Cache Cohort v2 & Token Tracking                        │
│   • Dual Worker Harness (Codex / ZCode)                     │
│   • Process Tree Supervisor (Clean Process Group Cleanup)   │
└───────────────────────────────┬─────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────┐
│                    Persistence & Workspace                  │
│   • SQLite WAL (state.db)                                   │
│   • Isolated Git Worktrees (.lightworker-worktrees/)        │
└─────────────────────────────────────────────────────────────┘
```

## 2. Core Subsystems

### Task Graph & SQLite WAL
Every task submission creates an entry in the local SQLite database. Dependencies are tracked via a Directed Acyclic Graph (DAG), enabling parallel execution of independent read-only tasks while preserving strict ordering for dependent steps.

### Approval Gating & Scope Digest
To prevent execution drift, write tasks require explicit approval. Each approval binds the task ID to a SHA-256 digest of its execution scope (files, parameters, tools, worktree). Any change in scope invalidates the approval.

### Worktree Sandboxing
Write tasks execute within isolated Git worktrees, preventing untracked file contamination on your main working branch.
