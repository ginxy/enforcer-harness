"""Unified CLI Entry Point (`ehar`) for Enforcer Harness."""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

from enforcer import __version__
from enforcer.daemon_ctl import ensure_daemon, has_active_work, stop_daemon
from enforcer.inline_cli import (
    render_accounts,
    render_audit,
    render_diff,
    render_status,
    render_teeth,
    run_inline_repl,
    run_login,
    run_models,
    run_recall,
    run_remember,
)
from enforcer.mcp_entry import MCPEntry, serve_stdio
from enforcer.server import EnforcerDaemon


def _utf8_stdio() -> None:
    """Ensure Rich box-drawing characters never fail on Windows cp1252 pipes."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def default_workspace(project: Path) -> Path:
    return project.resolve() / ".enforcer"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ehar", description="Enforcer Harness — Unified Deterministic Subscription-Only Agent Harness")
    p.add_argument("--version", action="version", version=f"ehar {__version__}")
    p.add_argument("--project", default=".", help="Target project directory (default: current directory)")
    p.add_argument("--workspace", default="", help="Workspace state directory (default: <project>/.enforcer)")
    p.add_argument("--theme", default="", help="TUI theme name (e.g. obsidian-iris, tokyo-night)")
    p.add_argument("--inline", action="store_true", help="Launch lightweight Rich scrollback REPL instead of fullscreen TUI")
    p.add_argument("--browser", action="store_true", help="Also open the synchronized Browser Cockpit")
    p.add_argument("--port", type=int, default=None, help="Preferred daemon port")

    sub = p.add_subparsers(dest="command")
    sub.add_parser("tui", help="Launch Native Textual 6-tab Cockpit TUI (default)")
    sub.add_parser("status", help="Show workspace & task status")
    sub.add_parser("teeth", help="Execute and verify all 12/12 teeth refusal programs")
    sub.add_parser("accounts", help="Probe installed subscription CLIs (agy, grok, codex, claude)")
    sub.add_parser("diff", help="Show working-tree diff and undone files")
    sub.add_parser("audit", help="Verify tamper-evident hash-chained audit ledger")
    sub.add_parser("stop-daemon", help="Cleanly stop the background cockpit daemon for this workspace")

    p_mcp = sub.add_parser("mcp", help="Run single sealed MCP stdio server (call + run_pipeline)")
    p_mcp.add_argument("--stdio", action="store_true")

    p_daemon = sub.add_parser("daemon", help="Run foreground loopback HTTP+SSE daemon")
    p_daemon.add_argument("--port", type=int, default=8765)

    p_login = sub.add_parser("login", help="Launch vendor CLI subscription browser sign-in")
    p_login.add_argument("provider", choices=["agy", "grok", "codex", "claude"])

    p_models = sub.add_parser("models", help="Inspect or set selectable planner/worker/reviewer models")
    p_models.add_argument("--discover", action="store_true", help="Probe installed CLIs for available models")
    p_models.add_argument("--set-planner", default=None, help="Set custom planner model ID (empty string resets)")
    p_models.add_argument("--set-worker", default=None, help="Set custom worker model ID (empty string resets)")
    p_models.add_argument("--set-reviewer", default=None, help="Set custom reviewer model ID (empty string resets)")

    p_rem = sub.add_parser("remember", help="Store a confirmed standing note in Keeper + Hybrid RRF memory")
    p_rem.add_argument("text")
    p_rem.add_argument("--kind", default="instruction", choices=["instruction", "decision", "lesson", "state"])

    p_rec = sub.add_parser("recall", help="Search embedded Hybrid BM25+Vector RRF memory")
    p_rec.add_argument("query")

    for verb, help_text in (
        ("plan", "Create and run a read-only plan for a request"),
        ("auto", "Run one unattended pass (plan -> build -> check)"),
        ("goal", "Run bounded retries until check & gate pass"),
    ):
        pv = sub.add_parser(verb, help=help_text)
        pv.add_argument("request")
        pv.add_argument("--check", default="")
        pv.add_argument("--planner", default="")
        pv.add_argument("--worker", default="")
        pv.add_argument("--gate", action="store_true")
        pv.add_argument("--attempts", type=int, default=8)

    p_task = sub.add_parser("task", help="Plan, approve and build a task (step by step, or --auto / --goal)")
    tsub = p_task.add_subparsers(dest="task_action")
    p_new = tsub.add_parser("new", help="Create a task and plan it (manual) or drive it (--auto / --goal)")
    p_new.add_argument("request")
    p_new.add_argument("--auto", action="store_true", help="Automatic mode: autopilot drives plan, build and check")
    p_new.add_argument("--goal", action="store_true", help="Goal mode: like auto, but needs a check command")
    p_new.add_argument("--planner", default="", help="Planner lane, e.g. neon or agy:gemini-4-neon-high")
    p_new.add_argument("--planner-model", default="")
    p_new.add_argument("--worker", default="", help="Builder lane, e.g. neon-worker or codex")
    p_new.add_argument("--worker-model", default="")
    p_new.add_argument("--check", default="", help="Shell command that exits 0 only when the work is done")
    p_new.add_argument("--gate", action="store_true", help="Require a sealed-rule gate")
    p_new.add_argument("--max-rounds", type=int, default=8)
    for name, text in (
        ("plan", "Plan again (read-only planner turn)"),
        ("revise", "Plan again with a note"),
        ("approve", "Approve the ready plan and build it"),
        ("drive", "Drive an auto/goal task"),
        ("show", "Show one task"),
    ):
        p_act = tsub.add_parser(name, help=text)
        p_act.add_argument("task_id", nargs="?", default="")
        if name in ("plan", "revise"):
            p_act.add_argument("--note", default="", help="What the previous attempt got wrong")
    tsub.add_parser("list", help="List recent tasks")

    p_prompt = sub.add_parser("prompt", help="Run one operator prompt. Manual waits; /auto and /goal do not")
    p_prompt.add_argument("text", help='Prompt line, e.g.: /goal "Add a test" --check "pytest -q"')

    p_gui = sub.add_parser("gui", help="Start loopback HTTP+SSE daemon and open Browser Cockpit")
    p_gui.add_argument("--port", type=int, default=8765)
    p_gui.add_argument("--no-browser", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    project = Path(args.project).resolve()
    workspace = Path(args.workspace).resolve() if args.workspace else default_workspace(project)
    cmd = args.command or "tui"

    if cmd == "status":
        return render_status(project, workspace)
    if cmd == "teeth":
        return render_teeth()
    if cmd == "accounts":
        return render_accounts(fresh=True)
    if cmd == "diff":
        return render_diff(project, workspace)
    if cmd == "audit":
        return render_audit(workspace)
    if cmd == "stop-daemon":
        stopped = stop_daemon(workspace)
        print("Daemon stopped." if stopped else "No running daemon found for this workspace.")
        return 0
    if cmd == "login":
        return run_login(args.provider)
    if cmd == "models":
        return run_models(
            workspace,
            discover=args.discover,
            set_planner=args.set_planner,
            set_worker=args.set_worker,
            set_reviewer=args.set_reviewer,
        )
    if cmd == "remember":
        return run_remember(project, workspace, args.text, kind=args.kind)
    if cmd == "recall":
        return run_recall(project, workspace, args.query)
    if cmd == "mcp":
        serve_stdio(MCPEntry(project=project, workspace=workspace))
        return 0
    if cmd == "daemon":
        daemon = EnforcerDaemon(project, workspace, port=args.port)
        info = daemon.start()
        print(f"Enforcer Harness v{__version__} daemon listening at {info['url']}", flush=True)
        try:
            while not daemon.stopped.wait(0.5):
                pass
        except KeyboardInterrupt:
            daemon.stop()
        return 0
    if cmd in ("plan", "auto", "goal"):
        from enforcer.task_cli import run_task

        ns = argparse.Namespace(
            task_action="new",
            request=args.request,
            auto=(cmd == "auto"),
            goal=(cmd == "goal"),
            planner=args.planner,
            planner_model="",
            worker=args.worker,
            worker_model="",
            check=args.check,
            gate=args.gate,
            max_rounds=args.attempts,
        )
        return run_task(project, workspace, ns)
    if cmd == "prompt":
        from enforcer.operator_prompt import apply_chrome, run_operator_prompt
        from enforcer.project_runs import ProjectRuns
        from enforcer.runner import TaskRunner
        from enforcer.types import ContractError

        runs = ProjectRuns(workspace / "operator.sqlite3")
        runner = TaskRunner(runs, workspace)
        for task_id in runner.recover():
            print(f"Recovered an interrupted step of {task_id}.")
        try:
            result = run_operator_prompt(
                args.text, project=project, workspace=workspace, runs=runs, runner=runner, sync=True,
            )
        except ContractError as exc:
            print(f"Refused: {exc}")
            return 2
        if result["action"] == "gui":
            info = ensure_daemon(project, workspace, port=args.port)
            webbrowser.open(info["url"])
            print(f"Browser Cockpit open at {info['url']}  (stop with: ehar stop-daemon)")
            return 0
        if result["action"] == "theme":
            name = result["command"].theme or "the next theme"
            print(f"Theme {name} applies in the TUI (F6 or /theme).")
            return 0
        if result["action"] in ("remember", "model"):
            try:
                print(apply_chrome(result["command"], workspace=workspace, project=project))
            except ContractError as exc:
                print(f"Refused: {exc}")
                return 2
            return 0
        task = runs.get(result["task_id"])
        print(f"{task['task_id']} · {task['phase']} · {task['mode'] or 'manual'}")
        if task["phase"] == "Plan ready" and not task["mode"]:
            print('Next: ehar prompt "/approve"   (or /revise, /check, /stop)')
        return 0 if task["phase"] != "Failed" else 1
    if cmd == "task":
        from enforcer.task_cli import run_task

        return run_task(project, workspace, args)
    if cmd == "gui":
        daemon = EnforcerDaemon(project, workspace, port=args.port)
        info = daemon.start()
        print(f"Enforcer Harness v{__version__} cockpit listening at {info['url']} (Ctrl+C to stop)")
        if not args.no_browser:
            webbrowser.open(info["url"])
        try:
            while not daemon.stopped.wait(0.5):
                pass
        except KeyboardInterrupt:
            daemon.stop()
        return 0
    if cmd == "tui":
        info = ensure_daemon(project, workspace, port=args.port)
        if args.browser:
            webbrowser.open(info["url"])
        try:
            if args.inline:
                return run_inline_repl(info["url"], info["token"], project)
            from enforcer.tui.app import EnforcerCockpitApp

            app = EnforcerCockpitApp(
                project,
                workspace,
                initial_theme=args.theme,
                origin=info["url"],
                token=info["token"],
            )
            app.run()
            return 0
        finally:
            if info.get("started_by_us") and not has_active_work(info):
                stop_daemon(workspace)

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
