from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .codex_integration import codex_mcp_snippet, install_codex_mcp
from .config import (
    DEFAULT_OPENCODEX_CAPABILITIES,
    Config,
    GatewayConfig,
    load_config,
    write_default_config,
)
from .dsh_integration import prepare_dsh_bundle
from .mcp_server import run_mcp
from .scheduler import Scheduler
from .service import LightWorkerService
from .store import TaskStore


def _json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lightworker",
        description="Local-first task DAG runner for Codex and CLIProxyAPI models.",
    )
    parser.add_argument("--home", help="State directory (or set LIGHTWORKER_HOME)")
    parser.add_argument("--config", help="Explicit config.toml path")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="Create state directories and a default config")
    init.add_argument("--force", action="store_true", help="Overwrite an existing config")
    init.add_argument("--isolated-codex", action="store_true", help="Do not load user MCP/config in workers")
    init.add_argument("--codex-base-url", help="Gateway URL used with --isolated-codex")
    init.add_argument("--model-catalog", help="Codex model_catalog_json used with --isolated-codex")

    orchestrate = sub.add_parser("orchestrate", help="Queue a Lead Codex planning task")
    orchestrate.add_argument("objective")
    orchestrate.add_argument("--workspace", required=True)
    orchestrate.add_argument(
        "--mode", choices=["plan_only", "auto_readonly", "auto_execute"], default="auto_readonly"
    )
    orchestrate.add_argument("--model")
    orchestrate.add_argument("--profile", help="Configured worker profile")
    orchestrate.add_argument("--gateway", help="Configured gateway name")
    orchestrate.add_argument("--max-tasks", type=int)
    orchestrate.add_argument(
        "--template",
        help="Optional guided-plan orchestration template id (e.g. magentic_planner, mass_guided)",
    )
    orchestrate.add_argument("--context-pack-file", help="UTF-8 file containing reviewed shared context (max 32KiB)")
    orchestrate.add_argument("--run", action="store_true", help="Run until no queued/active work remains")

    template = sub.add_parser(
        "template",
        help="List/show/run researched multi-agent orchestration templates",
    )
    template_sub = template.add_subparsers(dest="template_command", required=True)
    template_sub.add_parser("list", help="List built-in orchestration templates")
    template_show = template_sub.add_parser("show", help="Show one template")
    template_show.add_argument("template_id")
    template_run = template_sub.add_parser(
        "run",
        help="One-click run a template (fixed DAG or guided planner)",
    )
    template_run.add_argument("template_id")
    template_run.add_argument("objective")
    template_run.add_argument("--workspace", required=True)
    template_run.add_argument(
        "--mode", choices=["plan_only", "auto_readonly", "auto_execute"]
    )
    template_run.add_argument("--harness", help="Default harness for template workers")
    template_run.add_argument("--model")
    template_run.add_argument("--profile")
    template_run.add_argument("--gateway")
    template_run.add_argument("--max-tasks", type=int)
    template_run.add_argument("--context-pack-file")
    template_run.add_argument("--run", action="store_true", help="Run until idle after queueing")

    submit = sub.add_parser("submit", help="Queue a single worker task")
    submit.add_argument("objective")
    submit.add_argument("--workspace", required=True)
    submit.add_argument("--kind", choices=["explore", "execute", "review"], default="explore")
    submit.add_argument("--model")
    submit.add_argument("--profile", help="Configured worker profile")
    submit.add_argument("--gateway", help="Configured gateway name")
    submit.add_argument(
        "--harness",
        help="Worker harness: codex, zcode, or any configured agent profile "
        "(claude, cursor, antigravity, opencode, …); defaults to [runner] worker_harness",
    )
    submit.add_argument(
        "--execution-channel",
        choices=["lightworker_worker", "native_subagent"],
        default="lightworker_worker",
    )
    submit.add_argument(
        "--require-capability",
        action="append",
        default=[],
        help="Repeatable gateway capability such as web_search",
    )
    submit.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"])
    submit.add_argument(
        "--mode", choices=["plan_only", "auto_readonly", "auto_execute"], default="auto_readonly"
    )
    submit.add_argument("--timeout", type=int)
    submit.add_argument("--allowed-paths", help="Comma-separated paths relative to workspace")
    submit.add_argument("--success", action="append", default=[], help="Repeatable success criterion")
    submit.add_argument("--context-pack-file", help="UTF-8 file containing reviewed shared context (max 32KiB)")
    submit.add_argument("--run", action="store_true")

    run = sub.add_parser("run", help="Run queued tasks")
    run.add_argument("--timeout", type=float, help="Overall scheduler timeout")

    tasks = sub.add_parser("tasks", help="List recent tasks")
    tasks.add_argument("--status")
    tasks.add_argument("--limit", type=int, default=100)

    status = sub.add_parser("status", help="Show one task")
    status.add_argument("task_id")

    tree = sub.add_parser("tree", help="Show an orchestration task tree")
    tree.add_argument("root_id")

    events = sub.add_parser("events", help="Show task events")
    events.add_argument("task_id")
    events.add_argument("--after", type=int, default=0)
    events.add_argument("--limit", type=int, default=200)

    cache_metrics = sub.add_parser("cache-metrics", help="Show cold/warm cache telemetry")
    cache_metrics.add_argument("--model", default=None, help="Filter by model (omit for all models)")
    cache_metrics.add_argument("--gateway")
    cache_metrics.add_argument("--window-seconds", type=int)

    approve = sub.add_parser("approve", help="Release an awaiting-approval task")
    approve.add_argument("task_id")

    cancel = sub.add_parser("cancel", help="Cancel a task")
    cancel.add_argument("task_id")

    retry = sub.add_parser("retry-fallback", help="Clone a failed read-only task onto its fallback gateway")
    retry.add_argument("task_id")
    escalate = sub.add_parser("escalate", help="Clone an eligible read-only task onto a deeper worker profile")
    escalate.add_argument("task_id")
    escalate.add_argument("--profile")

    sub.add_parser("doctor", help="Check Codex, proxy ports, state and model policy")
    web = sub.add_parser("web", help="Run the loopback-only local management console")
    web.add_argument("--host", default="127.0.0.1", help="Loopback host (default: 127.0.0.1)")
    web.add_argument("--port", type=int, default=8766, help="Listening port (default: 8766)")
    web.add_argument("--no-open", action="store_true", help="Do not open the browser automatically")
    mcp = sub.add_parser("mcp", help="Run the stdio MCP server and background scheduler")
    mcp.add_argument(
        "--lite",
        action="store_true",
        help="Expose only the 7 lightweight Run/Inbox/Gate coordination tools",
    )
    mcp_cfg = sub.add_parser("mcp-config", help="Print MCP server config snippet for Codex/Claude/Cursor/Antigravity")
    mcp_cfg.add_argument("--lite", action="store_true", help="Generate config for lightweight 7-tool mode")
    mcp_cfg.add_argument(
        "--format",
        choices=["toml", "codex", "json", "antigravity", "claude", "opencode", "workbuddy"],
        default="toml",
        help="Output format: codex (TOML), toml (legacy names), json (Cursor), claude, antigravity, opencode, or workbuddy",
    )
    mcp_install = sub.add_parser(
        "mcp-install",
        help="Install or remove LightWorker MCP integration for a local client (dsh only writes a plugin bundle)",
    )
    mcp_install.add_argument(
        "--target",
        choices=["antigravity", "claude", "codex", "dsh", "grok", "opencode", "workbuddy"],
        default="antigravity",
        help="Target client; claude runs `claude mcp add-json --scope user`, dsh writes a plugin bundle, grok edits ~/.grok/config.toml, opencode edits ~/.config/opencode/opencode.json, workbuddy edits ~/.workbuddy/mcp.json",
    )
    toolset = mcp_install.add_mutually_exclusive_group()
    toolset.add_argument("--lite", action="store_true", help="Use lightweight 7-tool mode (default)")
    toolset.add_argument("--full", action="store_true", help="Use full MCP toolset instead of --lite")
    mcp_install.add_argument("--remove", action="store_true", help="Remove the LightWorker integration (or DSH plugin bundle)")

    auth = sub.add_parser("auth", help="Inspect or launch OAuth login for local agent CLIs and OpenCodex")
    auth_sub = auth.add_subparsers(dest="auth_command", required=True)
    auth_sub.add_parser("status", help="Show unified OAuth and CLI authentication status")
    auth_login = auth_sub.add_parser("login", help="Launch official browser/device OAuth login")
    auth_login.add_argument("target", help="CLI harness (codex, claude, copilot, antigravity, ...) or OpenCodex provider")
    auth_login.add_argument("--source", choices=["cli", "ocx"], default="cli")
    auth_login.add_argument("--id", dest="account_id", help="Account ID for OpenCodex --reauth")
    auth_login.add_argument("--reauth", action="store_true", help="Reauthenticate an existing OpenCodex account")
    auth_login.add_argument("--device", action="store_true", help="Prefer device-code OAuth flow where supported")
    auth_login.add_argument("--dry-run", action="store_true", help="Print resolved login command without launching")
    auth_use = auth_sub.add_parser("use", help="Switch active OpenCodex OAuth account")
    auth_use.add_argument("provider")
    auth_use.add_argument("account_id")

    models_cmd = sub.add_parser("models", help="Inspect or sync live gateway models")
    models_sub = models_cmd.add_subparsers(dest="models_command", required=True)
    models_list = models_sub.add_parser("list", help="List allowlisted, synced, and live gateway models")
    models_list.add_argument("--live", action="store_true", help="Also probe live local gateways")
    models_sync = models_sub.add_parser("sync", help="Sync live models from local gateways into LightWorker")
    models_sync.add_argument("--clear", action="store_true", help="Clear synced live models and keep built-in/config allowlist")
    release = sub.add_parser("release", help="Run the deterministic release SOP for this repository")
    release.add_argument("version", help="Version to release, e.g. 0.5.1 (v prefix optional)")
    release.add_argument("--pr", type=int, help="Squash-merge this PR first (must be OPEN and mergeable)")
    release.add_argument("--notes-file", help="Markdown file used as the GitHub Release body")
    release.add_argument("--workspace", default=".", help="Repository path (defaults to current directory)")
    return parser


def _service(cfg: Config) -> tuple[LightWorkerService, Scheduler]:
    store = TaskStore(cfg.db_path)
    scheduler = Scheduler(cfg, store)
    return LightWorkerService(cfg, store, scheduler), scheduler


def _context_pack_file(path: str | None) -> str | None:
    return Path(path).expanduser().read_text(encoding="utf-8") if path else None


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "mcp":
        run_mcp(args.home, args.config, lite=bool(args.lite))
        return 0
    cfg = load_config(args.home, args.config)
    if args.command == "web":
        from .web_server import run_web

        run_web(cfg, host=args.host, port=args.port, open_browser=not args.no_open)
        return 0
    if args.command == "init":
        if args.isolated_codex:
            cfg.codex_ignore_user_config = True
            cfg.codex_base_url = args.codex_base_url
            cfg.codex_model_catalog = args.model_catalog
            if not cfg.codex_base_url or not cfg.codex_model_catalog:
                _json({"error": "--isolated-codex requires --codex-base-url and --model-catalog"})
                return 2
            cfg.default_gateway = "opencodex"
            cfg.gateways["opencodex"] = GatewayConfig(
                "opencodex",
                cfg.codex_base_url,
                "native",
                model_catalog=cfg.codex_model_catalog,
                capabilities=DEFAULT_OPENCODEX_CAPABILITIES,
            )
        path = write_default_config(cfg, overwrite=args.force)
        _json({"home": str(cfg.home), "config": str(path), "database": str(cfg.db_path)})
        return 0
    if args.command == "release":
        from .release import run_release

        return run_release(
            args.version,
            args.pr,
            Path(args.notes_file).expanduser() if args.notes_file else None,
            Path(args.workspace).expanduser().resolve(),
        )
    if args.command == "mcp-config":
        if args.format in {"toml", "codex"}:
            name = "lightworker_lite" if args.format == "toml" and args.lite else "lightworker"
            print(codex_mcp_snippet(cfg, lite=args.lite, name=name), end="")
            return 0
        if args.format == "antigravity":
            from .auth import antigravity_mcp_snippet

            _json(antigravity_mcp_snippet(cfg, lite=bool(args.lite)))
            return 0
        if args.format == "opencode":
            from .opencode_integration import opencode_mcp_snippet

            _json(opencode_mcp_snippet(cfg, lite=bool(args.lite)))
            return 0
        if args.format == "claude":
            from .claude_integration import claude_mcp_snippet

            _json(claude_mcp_snippet(cfg, lite=bool(args.lite)))
            return 0
        if args.format == "workbuddy":
            from .workbuddy_integration import workbuddy_mcp_snippet

            _json(workbuddy_mcp_snippet(cfg, lite=bool(args.lite)))
            return 0
        from .auth import mcp_cli_args

        package_root = Path(__file__).resolve().parent.parent
        mcp_args = ["-m", "lightworker", "--home", str(cfg.home), *mcp_cli_args(cfg, lite=args.lite)]
        server_name = "lightworker-lite" if args.lite else "lightworker"
        _json({
            "mcpServers": {
                server_name: {
                    "command": sys.executable,
                    "args": mcp_args,
                    "cwd": str(package_root),
                }
            }
        })
        return 0
    if args.command == "mcp-install":
        if args.target == "dsh":
            try:
                result = prepare_dsh_bundle(cfg, lite=not args.full, remove=args.remove)
            except (OSError, ValueError) as exc:
                _json({"error": str(exc)})
                return 2
            if result.get("action") == "blocked":
                status = result.get("status") if isinstance(result.get("status"), dict) else {}
                _json({
                    **result,
                    "hint": status.get("install_hint")
                    or "DSH bundle creation is blocked. Fix the DSH configuration issue and retry.",
                })
                return 1
            if args.remove:
                hint = "Removed the LightWorker DSH plugin bundle directory."
            else:
                hint = (
                    "Open DeepSeek Harness Desktop, go to the Plugins page, click \"Add Plugin\", "
                    f"and select this bundle directory: {result.get('bundle_path')}"
                )
            _json({**result, "hint": hint})
            return 0
        if args.target == "grok":
            from .grok_integration import install_grok_mcp

            try:
                _json(install_grok_mcp(cfg, lite=not args.full, remove=args.remove))
            except (OSError, ValueError) as exc:
                _json({"error": str(exc)})
                return 2
            return 0
        if args.target == "opencode":
            from .opencode_integration import install_opencode_mcp

            try:
                _json(install_opencode_mcp(cfg, lite=not args.full, remove=args.remove))
            except (OSError, ValueError) as exc:
                _json({"error": str(exc)})
                return 2
            return 0
        if args.target == "claude":
            from .claude_integration import install_claude_mcp

            try:
                _json(install_claude_mcp(cfg, lite=not args.full, remove=args.remove))
            except (OSError, ValueError) as exc:
                _json({"error": str(exc)})
                return 2
            return 0
        if args.target == "workbuddy":
            from .workbuddy_integration import install_workbuddy_mcp

            try:
                _json(install_workbuddy_mcp(cfg, lite=not args.full, remove=args.remove))
            except (OSError, ValueError) as exc:
                _json({"error": str(exc)})
                return 2
            return 0
        from .auth import install_antigravity_mcp

        install = install_codex_mcp if args.target == "codex" else install_antigravity_mcp
        try:
            _json(install(cfg, lite=not args.full, remove=args.remove))
        except (OSError, ValueError) as exc:
            _json({"error": str(exc)})
            return 2
        return 0

    service, scheduler = _service(cfg)
    try:
        if args.command == "template":
            if args.template_command == "list":
                _json(service.list_orchestration_templates())
                return 0
            if args.template_command == "show":
                _json(service.get_orchestration_template(args.template_id))
                return 0
            result = service.run_orchestration_template(
                args.template_id,
                args.objective,
                args.workspace,
                mode=args.mode,
                harness=args.harness,
                model=args.model,
                gateway=args.gateway,
                profile=args.profile,
                max_tasks=args.max_tasks,
                context_pack=_context_pack_file(args.context_pack_file),
            )
            _json(result)
            if args.run:
                ok = scheduler.run_until_idle()
                root = result.get("root_id") or result.get("root_task_id")
                if root:
                    _json(service.task_tree(root))
                return 0 if ok else 2
            return 0
        if args.command == "orchestrate":
            result = service.orchestrate(
                args.objective,
                args.workspace,
                mode=args.mode,
                model=args.model,
                max_tasks=args.max_tasks,
                gateway=args.gateway,
                profile=args.profile,
                context_pack=_context_pack_file(args.context_pack_file),
                template_id=args.template,
            )
            _json(result)
            if args.run:
                ok = scheduler.run_until_idle()
                _json(service.task_tree(result["root_task_id"]))
                return 0 if ok else 2
            return 0
        if args.command == "submit":
            result = service.delegate_task(
                {
                    "objective": args.objective,
                    "workspace": args.workspace,
                    "kind": args.kind,
                    "harness": args.harness,
                    "profile": args.profile,
                    "model": args.model,
                    "gateway": args.gateway,
                    "execution_channel": args.execution_channel,
                    "required_capabilities": args.require_capability,
                    "reasoning_effort": args.effort,
                    "mode": args.mode,
                    "timeout_seconds": args.timeout or cfg.default_timeout_seconds,
                    "allowed_paths": _csv(args.allowed_paths),
                    "success_criteria": args.success,
                    "context_pack": _context_pack_file(args.context_pack_file),
                }
            )
            _json(result)
            if args.run and result["status"] == "queued":
                ok = scheduler.run_until_idle()
                _json(service.task(result["task_id"]))
                return 0 if ok else 2
            return 0
        if args.command == "run":
            return 0 if scheduler.run_until_idle(timeout=args.timeout) else 2
        if args.command == "tasks":
            _json(service.list_tasks(args.status, args.limit))
            return 0
        if args.command == "status":
            _json(service.task(args.task_id))
            return 0
        if args.command == "tree":
            _json(service.task_tree(args.root_id))
            return 0
        if args.command == "events":
            _json(service.events(args.task_id, args.after, args.limit))
            return 0
        if args.command == "cache-metrics":
            _json(service.cache_metrics(args.model or None, args.gateway, args.window_seconds))
            return 0
        if args.command == "approve":
            task = service.task(args.task_id)
            _json(service.approve(
                args.task_id,
                task.get("approval_id"),
                task.get("approval_scope_digest"),
            ))
            return 0
        if args.command == "cancel":
            _json(service.cancel(args.task_id))
            return 0
        if args.command == "escalate":
            _json(service.escalate(args.task_id, args.profile))
            return 0
        if args.command == "retry-fallback":
            _json(service.retry_fallback(args.task_id))
            return 0
        if args.command == "doctor":
            _json(service.doctor())
            return 0
        if args.command == "auth":
            if args.auth_command == "status":
                _json(service.auth_status(force=True))
                return 0
            if args.auth_command == "login":
                _json(service.auth_login(
                    args.target,
                    source=args.source,
                    account_id=args.account_id,
                    reauth=bool(args.reauth),
                    device=bool(args.device),
                    dry_run=bool(args.dry_run),
                    interactive_current_tty=not bool(args.dry_run),
                ))
                return 0
            if args.auth_command == "use":
                _json(service.auth_use(args.provider, args.account_id))
                return 0
        if args.command == "models":
            if args.models_command == "list":
                _json(service.models_overview(discover_live=bool(args.live)))
                return 0
            if args.models_command == "sync":
                _json(service.sync_models(action="clear" if args.clear else "sync"))
                return 0
    except (KeyError, ValueError) as exc:
        _json({"error": str(exc)})
        return 2
    return 1
