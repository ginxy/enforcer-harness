"""Enforcer Harness v2 — Native Textual Cockpit TUI, Inline Rich CLI & Browser Launcher.

Zero Hermes dependency. Connects directly to the local loopback cockpit server,
retaining all non-negotiable Enforcer components (subscription CLIs, 3 safeguards,
LiH/OPA sealed verification, 3-tier memory, single-server MCP, and Qwen3-4B consultant).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import webbrowser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eh.session_files import PROTOCOL, bind_folder, read_binding
from eh.tui.state import project_auto, project_busy

DEFAULT_WORKSPACE = Path(os.environ["LOCALAPPDATA"]) / "EnforcerHarness/cockpit"


def health(url: str) -> dict | None:
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(url + "health", timeout=0.5) as response:
            return json.load(response)
    except (HTTPError, ValueError):
        # Something else answers HTTP here. The port is taken, and it is not a cockpit.
        return {"service": "another program"}
    except (URLError, TimeoutError, ConnectionError):
        return None


def start_cockpit(command, workspace, demo, port, *, no_browser, run, project):
    expected = {
        "service": "enforcer-harness",
        "workspace": str(workspace),
        "demo": str(demo),
        "project": str(project),
        "protocol": PROTOCOL,
        "checkout": str(ROOT),
        "run": run,
        "authority": os.environ.get("EHAR_PROJECT_AUTHORITY", ""),
        "pin": os.environ.get("EHAR_PROJECT_PIN", ""),
    }
    if port is None:
        available = None
        for candidate in range(8765, 8776):
            existing = health(f"http://127.0.0.1:{candidate}/")
            if existing == expected:
                port = candidate
                break
            if existing is None and available is None:
                available = candidate
        else:
            port = available
        if port is None:
            raise RuntimeError("All default controller ports are occupied. Set --port to an unused port.")
    url = f"http://127.0.0.1:{port}/"
    address = url + "?" + urlencode({"run": run})
    process = None
    ready = health(url)
    if ready is None:
        workspace.mkdir(parents=True, exist_ok=True)
        with (workspace / "launcher.log").open("ab") as log:
            process = subprocess.Popen(
                [*command, "serve", "--port", str(port), "--no-browser"],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        try:
            deadline = time.monotonic() + 180
            while ready is None and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.1)
                ready = health(url)
            if ready is None:
                raise RuntimeError(f"Cockpit could not start on port {port}. See {workspace / 'launcher.log'}.")
        except BaseException:
            stop(process)
            raise
    if ready != expected:
        stop(process)
        raise RuntimeError(f"Port {port} serves another workspace. Use its launch options or choose --port.")
    if not no_browser:
        try:
            if not webbrowser.open(address):
                print(f"Open {address} in your browser.", file=sys.stderr)
        except webbrowser.Error:
            print(f"Open {address} in your browser.", file=sys.stderr)
    return process, url


def api(url: str, path: str, run: str, body=None) -> dict:
    request = Request(
        url + path + "?" + urlencode({"run": run}),
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Origin": url.rstrip("/")},
    )
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=1100) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ValueError(json.load(exc).get("error", str(exc))) from exc


def stop(process) -> None:
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def _has_active_work(url: str) -> bool:
    """Return True if any task in this project is busy or running unattended auto/goal mode."""
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(url + "project", timeout=1.5) as resp:
            snap = json.load(resp)
        for item in snap.get("history") or []:
            if project_busy(item.get("phase")):
                return True
        job = snap.get("job")
        if job:
            if project_busy(job.get("phase")):
                return True
            auto = project_auto(job)
            if auto["on"] and not auto["halted"] and not auto["reached"]:
                return True
    except Exception:
        return False
    return False


def session_folders(args, parser):
    interactive_actions = ("start", "gui", "status", "diff", "plan", "auto", "goal")
    if args.action in interactive_actions and not any((args.project, args.workspace, args.setup)):
        binding = read_binding(Path.cwd())
        if binding:
            project = Path(binding["project"]).resolve(strict=True)
            if not project.is_dir():
                parser.error("The editable folder recorded in enforcer-project.json is missing.")
            return project, Path.cwd(), args.demo.resolve() if args.demo else Path(binding["demo"])
    recent_file = DEFAULT_WORKSPACE.parent / "last-session.json"
    try:
        recent = json.loads(recent_file.read_text(encoding="utf-8"))
        if not isinstance(recent, dict):
            recent = {}
    except (OSError, ValueError):
        recent = {}
    project = args.project or Path.cwd()
    interactive = args.action in ("start", "gui") and (
        args.setup or (args.project is None and project == Path.home() and sys.stdin.isatty())
    )
    if interactive:
        if not sys.stdin.isatty():
            parser.error("--setup needs a terminal. Supply --project and --workspace for unattended launches.")
        default = args.project or (recent.get("project") if project == Path.home() else project)
        print("Enforcer project setup\nChoose the folder containing the files the worker may edit.", flush=True)
        while True:
            entry = input(f"Project folder [{default}]: " if default else "Project folder: ").strip().strip('"')
            if (entry or default) and Path(entry or default).expanduser().is_dir():
                project = Path(entry or default).expanduser()
                break
            print("Enter an existing project directory.")
    project = project.resolve(strict=True)
    if not project.is_dir():
        parser.error("--project must name a directory")
    reuse = args.action in interactive_actions and recent.get("project") == str(project)
    saved = recent.get("workspace") if reuse else None
    workspace = Path(args.workspace or os.environ.get("EHAR_WORKSPACE") or saved or DEFAULT_WORKSPACE)
    if interactive and not args.workspace:
        entry = input(f"Planning records and task history [{workspace}]: ").strip().strip('"')
        if entry:
            workspace = Path(entry).expanduser()
    workspace = workspace.resolve()
    reuse_demo = reuse and recent.get("workspace") == str(workspace) and recent.get("demo")
    demo = args.demo.resolve() if args.demo else Path(reuse_demo) if reuse_demo else workspace / "demo"
    return project, workspace, demo


def remember_session(project, workspace, demo, *, planner="", worker="", theme=""):
    folder = DEFAULT_WORKSPACE.parent
    folder.mkdir(parents=True, exist_ok=True)
    existing = {}
    try:
        existing = json.loads((folder / "last-session.json").read_text(encoding="utf-8"))
        if not isinstance(existing, dict):
            existing = {}
    except (OSError, ValueError):
        existing = {}
    payload = {
        **existing,
        "project": str(project),
        "workspace": str(workspace),
        "demo": str(demo),
    }
    if planner:
        payload["planner"] = planner
    if worker:
        payload["worker"] = worker
    if theme:
        payload["theme"] = theme
    with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8", delete=False) as f:
        json.dump(payload, f)
    try:
        Path(f.name).replace(folder / "last-session.json")
    finally:
        Path(f.name).unlink(missing_ok=True)


def _remembered_prefs() -> tuple[str, str, str]:
    try:
        data = json.loads((DEFAULT_WORKSPACE.parent / "last-session.json").read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return str(data.get("planner") or ""), str(data.get("worker") or ""), str(data.get("theme") or "")
    except (OSError, ValueError):
        pass
    return "", "", ""


def _utf8_stdio() -> None:
    """Status prints stage marks. A cp1252 pipe would exit before the text is shown."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def main(argv=None) -> int:
    _utf8_stdio()
    parser = argparse.ArgumentParser(prog="ehar", description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default=None,
        choices=(
            "start", "gui", "build", "status", "diff", "accounts", "login",
            "plan", "auto", "goal", "ask", "chat", "stop-daemon",
            "inspect", "save", "reopen", "preview", "approve", "feature",
        ),
    )
    parser.add_argument("prompt_args", nargs="*", help="Task prompt, provider id, or question for direct CLI verbs")
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--demo", type=Path)
    parser.add_argument("--run", default="intact")
    parser.add_argument("--port", type=int)
    parser.add_argument("--project", type=Path, help="Editable project directory")
    parser.add_argument("--setup", action="store_true", help="Choose the project and planning folders interactively")
    parser.add_argument("--browser", action="store_true", help="Also open the synchronized browser cockpit")
    parser.add_argument("--no-browser", action="store_true", help="Keep workflow in terminal only (default for TUI)")
    parser.add_argument("--inline", action="store_true", help="Use lightweight Rich scrollback REPL instead of fullscreen TUI")
    parser.add_argument("--theme", default="", help="Color theme for the TUI (e.g. obsidian-iris, tokyo-night, catppuccin-mocha)")
    parser.add_argument("--keep-daemon", action="store_true", help="Keep background cockpit daemon alive after terminal exits")
    parser.add_argument("--ask", help="Ask the native subscription operator assistant about a run and exit")
    parser.add_argument("--input", type=Path, help="JSON request for a direct CLI action")
    parser.add_argument("--task", help="Requested change for a build or task")
    parser.add_argument("--attempts", type=int, default=8, help="Maximum build attempts for goal mode")
    parser.add_argument("--check", default="", help="Optional fixed check command for plan/auto/goal")
    parser.add_argument("--orchestrator", default="", help="Planning lane id")
    parser.add_argument("--worker", default="", help="Implementation builder lane id")
    parser.add_argument("--candidate", type=Path, help="Source tree to copy for a build")
    parser.add_argument("--authority", type=Path, help="Approved LiH authority directory for that candidate")
    parser.add_argument("--pin", help="Expected SHA-256 of the approved authority manifest")
    parser.add_argument("--profile", default="ehar", help="Legacy unused flag retained for CLI compatibility")
    args = parser.parse_args(argv)
    args.action = args.action or ("ask" if args.ask else "start")

    # Handle `ehar accounts` and `ehar login` instantaneously without booting a server when possible
    if args.action == "accounts":
        from eh import accounts as acc_mod
        from rich.console import Console
        from rich.table import Table
        providers = acc_mod.status(fresh=True)
        tbl = Table(title="Subscription CLI Accounts (Zero API Keys)")
        tbl.add_column("ID", style="bold cyan")
        tbl.add_column("Provider")
        tbl.add_column("Status")
        tbl.add_column("Details")
        for p in providers:
            st = "[red]Not installed[/red]" if not p["installed"] else (
                "[green]Signed in[/green]" if p["signed_in"] is True else
                "[yellow]Not signed in[/yellow]" if p["signed_in"] is False else "[cyan]Installed[/cyan]"
            )
            tbl.add_row(str(p["id"]), str(p["name"]), st, str(p.get("detail") or ""))
        Console(highlight=False).print(tbl)
        return 0

    if args.action == "login":
        from eh import accounts as acc_mod
        provider = (args.prompt_args[0] if args.prompt_args else "").strip()
        if not provider:
            parser.error("Usage: ehar login <agy|grok|codex|claude>")
        started = acc_mod.login(provider)
        print(f"Opened sign-in window: {started.get('started')}. Finish in your browser, then run 'ehar accounts'.")
        return 0

    project, workspace, demo = session_folders(args, parser)
    if args.action in ("start", "gui") and workspace != DEFAULT_WORKSPACE and not workspace.is_relative_to(project):
        bind_folder(workspace, project, demo)

    if args.action == "build":
        from cockpit import open_operator
        from eh.build_run import build
        from eh.task_desk import LANES, WORKERS, invoke
        orch = args.orchestrator or "neon"
        wrk = args.worker or "neon-worker"
        if not args.task or not args.task.strip():
            parser.error("build requires --task with the requested change")
        if orch not in LANES or wrk not in WORKERS:
            parser.error(f"Choose an orchestrator from {list(LANES)} and worker from {list(WORKERS)}")
        for label in (LANES[orch], WORKERS[wrk]):
            if not shutil.which(label[1]):
                parser.error(f"{label[0]} requires {label[1]} on PATH")
        node = os.environ.get("EHAR_NODE_HOME") or str(Path(os.environ["LOCALAPPDATA"]) / "Programs/node-v22.23.5-win-x64")
        os.environ["PATH"] = node + os.pathsep + os.environ["PATH"]
        os.environ.setdefault("EHAR_USER_PYTHONPATH", os.environ.get("PYTHONPATH", ""))
        os.environ["PYTHONPATH"] = str(ROOT / "vendor/lih/src")
        if any((args.candidate, args.authority, args.pin)):
            if not all((args.candidate, args.authority, args.pin)):
                parser.error("Supply --candidate, --authority and --pin together")
            authority, pin, candidate = args.authority.resolve(), args.pin, args.candidate.resolve()
        else:
            operator = open_operator(workspace, demo)
            from eh.task_desk import TaskDesk
            print(f"Enforcer Harness · example {args.run}\nPlanner {LANES[orch][2]}\nWorker {WORKERS[wrk][2]}", flush=True)
            desk = TaskDesk(operator, project)
            result = desk.submit(args.run, dict(mode="build", task=args.task, lane=orch, worker=wrk))["build"]
            print(json.dumps(result, indent=2))
            return 0 if result["phase"] == "DONE" else 2
        print(f"Enforcer Harness · {candidate}\nPlanner {LANES[orch][2]}\nWorker {WORKERS[wrk][2]}", flush=True)
        result = build(workspace / "builds", authority, pin, candidate, orch, wrk, args.task.strip(), invoke)
        print(json.dumps(result, indent=2))
        return 0 if result["phase"] == "DONE" else 2

    if bool(args.authority) != bool(args.pin):
        parser.error("Use --authority and --pin together to bind the project verification gate.")
    os.environ["EHAR_PROJECT_AUTHORITY"] = str(args.authority.resolve(strict=True)) if args.authority else ""
    os.environ["EHAR_PROJECT_PIN"] = args.pin or ""
    if args.authority:
        from cockpit import enforcer
        if args.authority.resolve().is_relative_to(project) or workspace.is_relative_to(project):
            parser.error("Keep the sealed authority and the operator workspace outside the editable project directory.")
        enforcer.load_authority(args.authority.resolve(), args.pin)

    command = [
        sys.executable, str(ROOT / "scripts/cockpit.py"),
        "--workspace", str(workspace), "--demo", str(demo), "--run", args.run, "--project", str(project),
    ]
    if args.action in ("inspect", "save", "reopen", "preview", "approve", "feature"):
        extra = ["--input", str(args.input)] if args.input else []
        return subprocess.call([*command, args.action, *extra])

    if args.action == "stop-daemon":
        from eh.tui.client import CockpitClient
        ports = [args.port] if args.port else list(range(8765, 8776))
        stopped = 0
        for p in ports:
            h = health(f"http://127.0.0.1:{p}/")
            if h and h.get("service") == "enforcer-harness" and h.get("project") == str(project):
                CockpitClient(f"http://127.0.0.1:{p}/", run=args.run).shutdown_daemon()
                print(f"Stopped cockpit daemon on http://127.0.0.1:{p}/")
                stopped += 1
        if not stopped:
            print("No running cockpit daemon found for this project.")
        return 0

    if args.action in ("ask", "chat"):
        from cockpit import open_operator
        from eh.draft_assist import ask_assistant
        operator = open_operator(workspace, demo)
        question = args.ask or " ".join(args.prompt_args).strip()
        if question:
            res = ask_assistant(operator, args.run, question, lane=args.orchestrator or None)
            print(f"[{res['lane']} · run={res['run']} · phase={res['phase']}]\n{res['answer']}")
            return 0
        # Interactive native assistant loop replacing legacy `ehar chat`
        print(f"Enforcer Harness Operator Assistant (run={args.run}, type 'quit' to exit)")
        while True:
            try:
                q = input("ask> ").strip()
            except (EOFError, KeyboardInterrupt):
                return 0
            if not q or q.lower() in ("quit", "exit", "/quit"):
                return 0
            res = ask_assistant(operator, args.run, q, lane=args.orchestrator or None)
            print(f"\n{res['answer']}\n")

    # Open browser ONLY for `ehar gui` or explicit `--browser` (never force-pop on terminal `ehar`)
    open_browser = (args.action == "gui" and not args.no_browser) or bool(args.browser)
    server, url = start_cockpit(
        command, workspace, demo, args.port,
        no_browser=not open_browser, run=args.run, project=project,
    )
    keep_daemon = bool(args.keep_daemon)
    rem_planner, rem_worker, rem_theme = _remembered_prefs()
    chosen_planner = args.orchestrator or rem_planner
    chosen_worker = args.worker or rem_worker
    chosen_theme = args.theme or rem_theme
    try:
        if args.action in ("start", "gui"):
            try:
                remember_session(project, workspace, demo, planner=chosen_planner, worker=chosen_worker)
            except OSError as exc:
                print(f"Could not remember folders for next launch · {exc}", file=sys.stderr)
        if args.action == "gui":
            print(f"Cockpit {url}?{urlencode({'run': args.run})}", flush=True)
            return server.wait() if server else 0

        from eh.inline_cli import follow_until_idle, make_console, print_diff, print_plan_card, print_status, run_inline_repl
        from eh.tui.client import CockpitClient

        client = CockpitClient(url, run=args.run)
        if args.action == "status":
            print_status(client)
            return 0
        if args.action == "diff":
            print_diff(client)
            return 0
        if args.action in ("plan", "auto", "goal"):
            task_text = args.task or " ".join(args.prompt_args).strip()
            if not task_text:
                parser.error(f"Provide a task prompt: ehar {args.action} \"<request>\"")
            snap = client.get_project()
            lanes = [x["id"] for x in (snap.get("lanes") or []) if x.get("installed")]
            workers = [x["id"] for x in (snap.get("workers") or []) if x.get("installed")]
            lane = chosen_planner or (lanes[0] if lanes else "")
            wrk = chosen_worker or ("neon-worker" if lane == "neon" and "neon-worker" in workers else (lane if lane in workers else (workers[0] if workers else "")))
            if not lane:
                raise RuntimeError("No supported subscription CLI (agy, grok, codex, claude) is installed on PATH.")
            mode = "" if args.action == "plan" else args.action
            res = client.post_project({
                "action": "plan", "lane": lane, "worker": wrk, "task": task_text,
                "mode": mode, "max_rounds": args.attempts, "goal_check": args.check,
            })
            console = make_console()
            settled = follow_until_idle(client, res["id"], console)
            if settled.get("job") and settled["job"].get("phase") == "Plan ready":
                print_plan_card(settled["job"], console)
            else:
                print_status(client, res["id"], console)
            return 0

        # Default interactive terminal (`start`): Native Textual Cockpit TUI or `--inline` Rich REPL
        if args.inline:
            return run_inline_repl(
                url,
                run=args.run,
                open_task=os.environ.get("EHAR_OPEN_TASK", ""),
                initial_planner=chosen_planner,
                initial_worker=chosen_worker,
            )

        from eh.tui.app import EnforcerTuiApp
        app = EnforcerTuiApp(
            url,
            run=args.run,
            open_task=os.environ.get("EHAR_OPEN_TASK", ""),
            initial_planner=chosen_planner,
            initial_worker=chosen_worker,
            initial_theme=chosen_theme,
        )
        app.run()
        if app.planner or app.worker or app.theme:
            try:
                remember_session(project, workspace, demo, planner=app.planner, worker=app.worker, theme=app.theme)
            except OSError:
                pass
        if app._shutdown_requested:
            keep_daemon = False
        return 0
    finally:
        if server is not None:
            if keep_daemon or _has_active_work(url):
                print(f"Cockpit continues running in background at {url} · reopen ehar anytime or run 'ehar stop-daemon'.", flush=True)
            else:
                stop(server)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
