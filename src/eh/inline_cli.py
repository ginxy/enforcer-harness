"""Direct inline Rich streaming CLI & scrollback REPL for Enforcer Harness v2.

Provides a lightweight, zero-alt-screen terminal workflow for operators who prefer
normal terminal scrollback (`ehar --inline`, `ehar status`, `ehar diff`, `ehar accounts`,
`ehar plan`, `ehar auto`, `ehar goal`, `ehar ask`).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from rich import box
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from eh.tui.client import CockpitClient
from eh.tui.themes import PALETTE
from eh.tui.state import (
    MODE_NAMES,
    SLASH_COMMANDS,
    clock_str,
    gate_missing,
    plain_error,
    project_auto,
    project_busy,
    project_gate,
    project_label,
    project_now,
    project_progress,
    project_rounds,
    project_stages,
    project_streams,
)


def make_console() -> Console:
    return Console(highlight=False)


def print_status(client: CockpitClient, task_id: str | None = None, console: Console | None = None) -> dict:
    console = console or make_console()
    snap = client.get_project(task_id, rules=True)
    job = snap.get("job")
    progress = project_progress(job)
    stages = " ── ".join(
        f"{'✓' if s == 'done' else '▶' if s == 'active' else '×' if s == 'blocked' else '○'} {lbl}"
        for lbl, s in project_stages(job)
    )
    tbl = Table(title=f"Enforcer Harness · {snap.get('project')}", show_header=False, box=None)
    tbl.add_column("Field", style="bold cyan", width=16)
    tbl.add_column("Value")
    tbl.add_row("Stages", stages)
    tbl.add_row("Task", (job.get("task") or "")[:120] if job else "(no active task)")
    tbl.add_row("Phase", project_label((job or {}).get("phase")))
    if job:
        auto = project_auto(job)
        tbl.add_row("Mode", auto["label"] if auto["on"] else "Step by step")
        tbl.add_row("Planner / Build", f"{job.get('lane')} / {job.get('worker') or 'unassigned'}")
        tbl.add_row("Check", job.get("check_cmd") or "None")
        tbl.add_row("Sealed rules", project_gate(job))
        if progress["live"]:
            tbl.add_row("Live", progress["live"])
        if progress["operation"]:
            tbl.add_row("Right now", progress["operation"])
        if job.get("blocker"):
            tbl.add_row("Blocker", f"[yellow]{job['blocker']}[/yellow]")
        if job.get("error"):
            tbl.add_row("Error", f"[red]{plain_error(job['error'])}[/red]")
    what = project_now(job, progress)
    console.print(Panel(tbl, title=what["title"], subtitle=what["text"][:100], border_style=PALETTE["primary"], box=box.ROUNDED))
    return snap


def print_diff(client: CockpitClient, task_id: str | None = None, console: Console | None = None) -> dict:
    console = console or make_console()
    data = client.get_diff(task_id)
    s = data.get("summary") or {}
    console.print(
        f"[bold {PALETTE['primary']}]Diff[/bold {PALETTE['primary']}] ({data.get('source')}) · "
        f"Changed: {s.get('changed_count', 0)} "
        f"(in scope: [{PALETTE['success']}]{s.get('in_scope_count', 0)}[/{PALETTE['success']}], unscoped: [{PALETTE['warning']}]{s.get('unscoped_count', 0)}[/{PALETTE['warning']}]) · "
        f"Undone: [{PALETTE['error']}]{s.get('undone_count', 0)}[/{PALETTE['error']}] · "
        f"[{PALETTE['success']}]+{s.get('added_total', 0)}[/{PALETTE['success']}] / [{PALETTE['error']}]-{s.get('removed_total', 0)}[/{PALETTE['error']}]"
    )
    for f in data.get("files") or []:
        border = PALETTE["success"] if f["scope"] == "in_scope" else PALETTE["warning"]
        if f.get("diff"):
            console.print(
                Panel(
                    Syntax(f["diff"], "diff", theme=PALETTE["syntax_theme"], word_wrap=True),
                    title=f"{f['status']} · {f['path']} ({f['scope']})",
                    border_style=border,
                    box=box.ROUNDED,
                )
            )
    for u in data.get("undone") or []:
        console.print(
            Panel(
                Syntax(u.get("diff") or "(binary)", "diff", theme=PALETTE["syntax_theme"], word_wrap=True),
                title=f"UNDONE · {u['path']} · {u['lane']} ({u['generation']})",
                border_style=PALETTE["error"],
                box=box.ROUNDED,
            )
        )
    if not data.get("files") and not data.get("undone"):
        console.print("[dim]Working tree is clean and no files were put back.[/dim]")
    return data


def print_accounts(client: CockpitClient, fresh: bool = True, console: Console | None = None) -> dict:
    console = console or make_console()
    res = client.get_accounts(fresh=fresh)
    tbl = Table(title="Subscription CLI Accounts (Zero API Keys)")
    tbl.add_column("ID", style="bold cyan")
    tbl.add_column("Provider")
    tbl.add_column("Status")
    tbl.add_column("Details")
    for p in res.get("providers") or []:
        if not p.get("installed"):
            st = "[red]Not installed[/red]"
        elif p.get("signed_in") is True:
            st = "[green]Signed in[/green]"
        elif p.get("signed_in") is False:
            st = "[yellow]Not signed in[/yellow]"
        else:
            st = "[cyan]Installed[/cyan]"
        tbl.add_row(str(p.get("id")), str(p.get("name")), st, str(p.get("detail") or ""))
    console.print(tbl)
    return res


def print_plan_card(job: dict | None, console: Console) -> None:
    if not job or not job.get("spec"):
        return
    spec = job["spec"]
    lines = [f"**Goal:** {spec.get('goal') or ''}", ""]
    for i, step in enumerate(spec.get("steps") or [], 1):
        lines.append(f"{i}. {step}")
    files = spec.get("files") or []
    lines.append("")
    lines.append("**Files the builder may change:** " + (", ".join(f"`{f}`" for f in files) if files else "_None_"))
    if spec.get("obligations"):
        lines.append("**Done when:** " + " · ".join(spec["obligations"]))
    lines.append(f"**Check command:** `{job.get('check_cmd') or 'None'}`")
    lines.append(f"**Sealed rules:** {project_gate(job)}")
    console.print(Panel(Markdown("\n".join(lines)), title=f"Plan · {project_label(job.get('phase'))}", border_style="yellow"))


def follow_until_idle(
    client: CockpitClient,
    task_id: str,
    console: Console,
    *,
    poll_interval: float = 0.25,
) -> dict:
    """Stream live events and output inline until the current phase settles."""
    seen_event_seq = 0
    last_stream_len = 0
    last_phase = ""
    try:
        while True:
            snap = client.get_project(task_id, rules=True)
            job = snap.get("job")
            if not job:
                return snap
            phase = job.get("phase") or ""
            if phase != last_phase:
                console.print(f"[bold cyan]▶ {project_label(phase)}[/bold cyan]")
                last_phase = phase
            for ev in job.get("events") or []:
                seq = int(ev.get("seq") or 0)
                if seq > seen_event_seq:
                    seen_event_seq = seq
                    msg = ev.get("message") or ""
                    if not msg.startswith("Assistant · {"):
                        style = "red" if msg.startswith(("Tool refused", "Undone", "Program refused")) else "dim"
                        console.print(f"  [dim]{clock_str(ev.get('stamp'))}[/dim] [{style}]{msg}[/{style}]")
            streams = project_streams(job)
            if streams:
                cur_text = streams[0][1]
                if len(cur_text) > last_stream_len:
                    delta = cur_text[last_stream_len:]
                    last_stream_len = len(cur_text)
                    console.print(delta, end="")
            if not project_busy(phase) and not job.get("reply_pending"):
                if last_stream_len:
                    console.print("")
                return snap
            time.sleep(poll_interval)
    except KeyboardInterrupt:
        console.print("\n[yellow]Detached from live view (task continues in background; use 'ehar status' or 'ehar' to reconnect).[/yellow]")
        return client.get_project(task_id, rules=True)


def run_inline_repl(
    origin: str,
    *,
    run: str = "intact",
    open_task: str = "",
    initial_planner: str = "",
    initial_worker: str = "",
    console: Console | None = None,
) -> int:
    """Interactive scrollback REPL using Rich (no alternate screen buffer)."""
    console = console or make_console()
    client = CockpitClient(origin, run=run)
    snap = client.get_project(open_task or None, rules=True)
    installed_lanes = [x["id"] for x in (snap.get("lanes") or []) if x.get("installed")]
    installed_workers = [x["id"] for x in (snap.get("workers") or []) if x.get("installed")]
    planner = initial_planner or (snap.get("job") or {}).get("lane") or (installed_lanes[0] if installed_lanes else "")
    worker = initial_worker or (snap.get("job") or {}).get("worker") or (
        "neon-worker" if planner == "neon" and "neon-worker" in installed_workers
        else (planner if planner in installed_workers else (installed_workers[0] if installed_workers else ""))
    )
    selected = (snap.get("job") or {}).get("id") or ""
    check_cmd = (snap.get("job") or {}).get("check_cmd") or ""
    fresh = False

    console.print(
        Panel(
            f"Project: [bold]{snap.get('project')}[/bold]\n"
            f"Planner: [cyan]{planner or 'none'}[/cyan]   Builder: [green]{worker or 'none'}[/green]\n"
            f"Type a task, 'yes' to approve, /diff, /status, /accounts, /gui, /help, or /quit.",
            title="Enforcer Harness v2 · Inline Mode",
            border_style="cyan",
        )
    )
    if snap.get("job"):
        print_status(client, selected, console)
        if snap["job"].get("phase") == "Plan ready":
            print_plan_card(snap["job"], console)

    while True:
        try:
            raw = input("ehar> ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("")
            return 0
        if not raw:
            continue
        parts = raw.split(None, 1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        snap = client.get_project(None if fresh else (selected or None), rules=True)
        job = None if fresh else snap.get("job")

        if cmd in ("/quit", "/exit", "quit", "exit"):
            return 0
        if cmd == "/shutdown":
            client.shutdown_daemon()
            console.print("[yellow]Cockpit daemon stopped.[/yellow]")
            return 0
        if cmd == "/help":
            for c, a, d in SLASH_COMMANDS:
                console.print(f"  [cyan]{c:<14}[/cyan] [yellow]{a:<26}[/yellow] {d}")
            continue
        if cmd == "/status":
            print_status(client, None if fresh else (selected or None), console)
            continue
        if cmd == "/diff":
            print_diff(client, None if fresh else (selected or None), console)
            continue
        if cmd == "/accounts":
            print_accounts(client, fresh=True, console=console)
            continue
        if cmd == "/login" and arg:
            res = client.post_login(arg)
            console.print(f"Opened sign-in console: {res.get('started')}")
            continue
        if cmd == "/gui":
            res = client.open_browser()
            console.print(f"Browser cockpit: {res.get('url')}")
            continue
        if cmd == "/new":
            fresh, selected, check_cmd = True, "", ""
            console.print("[cyan]Started fresh task context. Describe what you want done.[/cyan]")
            continue
        if cmd == "/test":
            check_cmd = arg
            console.print(f"Check command set to: {check_cmd or '(cleared)'}")
            continue
        if cmd in ("/planner", "/orchestrator") and arg:
            planner = arg
            if job:
                client.post_project({"action": "switch", "id": job["id"], "revision": job["revision"], "lane": planner})
            console.print(f"Planner set to {planner}")
            continue
        if cmd in ("/worker", "/builder") and arg:
            worker = arg
            console.print(f"Builder set to {worker}")
            continue

        try:
            can_approve = bool(job and job.get("spec") and job.get("phase") == "Plan ready" and not gate_missing(job))
            if cmd in ("/approve", "/execute") or (can_approve and re.match(r"^(y|yes|approve|go)$", raw, re.I)):
                res = client.post_project({"action": "execute", "id": job["id"], "revision": job["revision"], "lane": planner, "worker": worker, "check": check_cmd})
            elif cmd == "/allow" and job:
                res = client.post_project({"action": "execute", "id": job["id"], "revision": job["revision"], "lane": planner, "worker": job.get("worker") or worker, "check": job.get("check_cmd") or check_cmd, "allow": True})
            elif cmd == "/check" and job:
                if arg:
                    check_cmd = arg
                res = client.post_project({"action": "check", "id": job["id"], "revision": job["revision"], "lane": planner, "check": check_cmd})
            elif cmd == "/stop" and job:
                res = client.post_project({"action": "stop", "id": job["id"], "revision": job["revision"], "lane": planner})
            elif cmd == "/resolve" and job:
                res = client.post_project({"action": "resolve", "id": job["id"], "revision": job["revision"], "lane": planner})
            elif cmd in ("/revise", "/steer") and job:
                act = "steer" if project_busy(job.get("phase")) else "revise"
                res = client.post_project({"action": act, "id": job["id"], "revision": job["revision"], "lane": planner, "note": arg})
            elif cmd == "/gate":
                if arg == "prepare" and job:
                    res = client.post_project({"action": "prepare_gate", "id": job["id"], "revision": job["revision"], "lane": planner})
                elif arg == "attach" and job and job.get("gate_draft"):
                    gd = job["gate_draft"]
                    res = client.post_project({"action": "bind_gate", "id": job["id"], "revision": job["revision"], "lane": planner, "pin": gd["pin"], "authority": gd["authority"]})
                elif arg == "require" and job:
                    res = client.post_project({"action": "require_gate", "id": job["id"], "revision": job["revision"], "lane": planner})
                else:
                    console.print(project_gate(job))
                    continue
            elif cmd in ("/auto", "/goal") and arg:
                mode = cmd[1:]
                m = re.match(r"^(\d+)?\s*([\s\S]*)$", arg)
                attempts = int(m.group(1)) if (m and m.group(1)) else 8
                rest = (m.group(2) or "").strip() if m else arg
                goal_chk = ""
                split_chk = re.split(r"\s+--check\s+", rest, maxsplit=1)
                if len(split_chk) == 2:
                    rest, goal_chk = split_chk[0].strip(), split_chk[1].strip()
                res = client.post_project({"action": "plan", "lane": planner, "worker": worker, "task": rest, "mode": mode, "max_rounds": attempts, "goal_check": goal_chk})
            elif cmd.startswith("/"):
                console.print(f"[yellow]Unknown or unsupported inline command '{cmd}'. Type /help.[/yellow]")
                continue
            elif not job:
                res = client.post_project({"action": "plan", "lane": planner, "worker": worker, "task": raw})
            else:
                act = "ask" if project_busy(job.get("phase")) else ("revise" if job.get("phase") == "Plan needs input" else "discuss")
                res = client.post_project({"action": act, "id": job["id"], "revision": job["revision"], "lane": planner, "note": raw})

            selected = res.get("id") or selected
            fresh = False
            settled = follow_until_idle(client, selected, console)
            s_job = settled.get("job")
            if s_job:
                if s_job.get("plan"):
                    check_cmd = s_job.get("check_cmd") or check_cmd
                if s_job.get("phase") == "Plan ready":
                    print_plan_card(s_job, console)
                elif s_job.get("phase") in ("Check passed", "Check failed", "Worker finished", "Gate DONE", "Gate BLOCKED"):
                    print_status(client, selected, console)
                    print_diff(client, selected, console)
        except Exception as exc:
            console.print(f"[red]{plain_error(str(exc))}[/red]")
