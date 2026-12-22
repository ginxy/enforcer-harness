"""Direct Rich Inline Streaming CLI & One-Shot Verbs (`ehar status|diff|teeth|accounts|login|audit|memory|--inline`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from enforcer import __version__
from enforcer.accounts import (
    PROVIDERS,
    SUGGESTED_MODELS,
    discover_models,
    load_model_prefs,
    login as accounts_login,
    save_model_prefs,
    status as accounts_status,
)
from enforcer.audit import AuditLedger
from enforcer.client import CockpitClient
from enforcer.diff_view import collect_diff
from enforcer.memory import HybridMemory, Keeper
from enforcer.model_pass import status as model_status
from enforcer.project_runs import ProjectRuns
from enforcer.teeth import evaluate_teeth


def render_status(project_dir: Path, workspace_dir: Path, console: Console | None = None) -> int:
    con = console or Console()
    runs = ProjectRuns(workspace_dir / "operator.sqlite3")
    task = runs.latest(str(project_dir))
    model = model_status()
    prefs = load_model_prefs(workspace_dir)
    body = (
        f"[bold]Version:[/bold] Enforcer Harness v{__version__} (Subscription-Only · Zero API Keys)\n"
        f"[bold]Project:[/bold] {project_dir.resolve()}\n"
        f"[bold]Workspace:[/bold] {workspace_dir.resolve()}\n"
        f"[bold]Default Lanes:[/bold] planner={prefs['planner']} · worker={prefs['worker']}\n"
        f"[bold]Local CPU Consultant:[/bold] {'READY' if model['available'] else 'NOT FOUND'} ({model['engine']})\n"
        f"[bold]Latest Task:[/bold] {task['task_id'] + ' · ' + task['phase'] if task else 'None'}"
    )
    con.print(Panel(body, title="Enforcer Harness Status", border_style="bright_magenta"))
    return 0


def render_teeth(console: Console | None = None) -> int:
    con = console or Console()
    rows = evaluate_teeth()
    table = Table(title="Teeth Table — Active Enforced Refusal Programs", show_lines=False)
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Rule")
    table.add_column("Program", style="dim")
    gaps = 0
    for r in rows:
        st = r["status"]
        if st != "pass":
            gaps += 1
        color = "green" if st == "pass" else "red"
        table.add_row(r["id"], f"[{color}]{st.upper()}[/{color}]", r["rule"], r.get("program") or "GAP")
    con.print(table)
    con.print(f"[bold]Summary:[/bold] {len(rows) - gaps}/{len(rows)} enforced, {gaps} gap(s).")
    return 0 if gaps == 0 else 1


def render_accounts(fresh: bool = True, console: Console | None = None) -> int:
    con = console or Console()
    accts = accounts_status(fresh=fresh)
    table = Table(title="Subscription CLI Accounts (Zero API Keys)")
    table.add_column("ID", style="cyan")
    table.add_column("Provider")
    table.add_column("Installed")
    table.add_column("Signed In")
    table.add_column("Detail / Limits")
    for a in accts:
        signed = "Yes" if a["signed_in"] is True else ("No" if a["signed_in"] is False else "On-Use")
        info = a.get("limits") or a.get("detail") or ""
        table.add_row(a["id"], a["name"], "Yes" if a["installed"] else "No", signed, info[:120])
    con.print(table)
    return 0


def render_diff(project_dir: Path, workspace_dir: Path | None = None, console: Console | None = None) -> int:
    con = console or Console()
    approved: list[str] = []
    undone = None
    if workspace_dir is not None:
        from enforcer.diff_view import latest_undone_dir

        db = workspace_dir / "operator.sqlite3"
        if db.is_file():
            task = ProjectRuns(db).latest(str(project_dir))
            if task:
                approved = list((task.get("spec") or {}).get("files") or [])
                undone = latest_undone_dir(workspace_dir, task["task_id"])
    data = collect_diff(project_dir, approved_files=approved, undone_dir=undone)
    con.print(Panel(json.dumps(data, indent=2), title="Working-Tree Diff & Undone", border_style="cyan"))
    return 0


def render_audit(workspace_dir: Path, console: Console | None = None) -> int:
    con = console or Console()
    ledger = AuditLedger(workspace_dir / "audit.sqlite3")
    ver = ledger.verify()
    con.print(Panel(json.dumps(ver, indent=2), title="Hash-Chained Audit Verification", border_style="green"))
    return 0


def run_login(provider: str, console: Console | None = None) -> int:
    con = console or Console()
    res = accounts_login(provider)
    con.print(f"[green]Launched vendor sign-in:[/green] {res['started']}")
    return 0


def run_remember(project_dir: Path, workspace_dir: Path, text: str, kind: str = "instruction", console: Console | None = None) -> int:
    con = console or Console()
    keeper = Keeper(workspace_dir / "memory.sqlite3")
    mem = HybridMemory(workspace_dir / "hybrid_memory.sqlite3")
    keeper.admit(text, {"acted": True, "selected_option": kind})
    did = mem.put(project=str(project_dir.resolve()), kind=kind, title=text[:80], body=text, operator_confirmed=True)
    con.print(f"[green]Stored ({kind}):[/green] {did}")
    return 0


def run_models(
    workspace_dir: Path,
    *,
    discover: bool = False,
    set_planner: str | None = None,
    set_worker: str | None = None,
    set_reviewer: str | None = None,
    console: Console | None = None,
) -> int:
    con = console or Console()
    patch: dict[str, str] = {}
    if set_planner is not None:
        patch["planner_model"] = set_planner
    if set_worker is not None:
        patch["worker_model"] = set_worker
    if set_reviewer is not None:
        patch["reviewer_model"] = set_reviewer
    prefs = save_model_prefs(workspace_dir, patch) if patch else load_model_prefs(workspace_dir)
    catalog = {
        cli: (discover_models(cli) if discover else list(SUGGESTED_MODELS.get(cli, [])))
        for cli in PROVIDERS
    }
    con.print(Panel(json.dumps({"prefs": prefs, "available": catalog}, indent=2), title="Selectable Subscription Models", border_style="cyan"))
    return 0


def run_recall(project_dir: Path, workspace_dir: Path, query: str, console: Console | None = None) -> int:
    con = console or Console()
    mem = HybridMemory(workspace_dir / "hybrid_memory.sqlite3")
    hits = mem.search(str(project_dir.resolve()), query, limit=5)
    con.print(Panel(json.dumps(hits, indent=2), title=f"Hybrid RRF Recall: {query}", border_style="blue"))
    return 0


def run_inline_repl(origin: str, token: str, project_dir: Path) -> int:
    """Lightweight Rich scrollback REPL connected to the live EnforcerDaemon over SSE."""
    con = Console()
    client = CockpitClient(origin, token=token)

    def on_event(ev: str, data: dict[str, Any]) -> None:
        if ev == "task.text":
            con.print(str(data.get("text") or ""), end="")
        elif ev == "task.event":
            con.print(f"\n[dim]· {data.get('message', '')}[/dim]")
        elif ev == "task.error":
            con.print(f"\n[bold red]! {data.get('message', '')}[/bold red]")

    con.print(Panel(
        f"Enforcer Harness v{__version__} · Inline REPL\nProject: {project_dir}\nDaemon: {origin}\n"
        "Type a task request, /auto, /goal, /approve, /revise, /steer, /stop, /gui, or /quit.",
        border_style="bright_magenta",
    ))
    client.start_sse(on_event)
    try:
        while True:
            try:
                line = input("ehar> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not line:
                continue
            if line.lower() in ("/quit", "/exit"):
                break
            if line.lower() == "/gui":
                try:
                    res = client.open_browser()
                    con.print(f"[green]Browser Cockpit open at {res.get('url', origin)}[/green]")
                except Exception as exc:
                    con.print(f"[red]{exc}[/red]")
                continue
            if line.lower() == "/status":
                snap = client.status()
                task = snap.get("task")
                con.print(f"[cyan]{task['task_id']} · {task['phase']}[/cyan]" if task else "[dim]No active task.[/dim]")
                continue
            try:
                res = client.post_prompt(line)
                con.print(f"[green]{res.get('message') or res.get('action')}[/green]")
            except Exception as exc:
                con.print(f"[red]{exc}[/red]")
    finally:
        client.stop_sse()
    return 0
