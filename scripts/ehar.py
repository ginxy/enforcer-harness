"""Choose an Enforcer Harness orchestrator, plan a task, or draft a configuration change."""
import argparse
import json
import hashlib
import os
import shutil
import subprocess
import sys
import time
import tempfile
import webbrowser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "src"))
from eh.session_files import PROTOCOL, bind_folder, read_binding
TOOLSET = "enforcer_harness"
DEFAULT_WORKSPACE = Path(os.environ["LOCALAPPDATA"]) / "EnforcerHarness/cockpit"
PROMPT = (
    "You are the Enforcer Harness operator assistant. Use enforcer_harness inspect to get the "
    "recorded run, current base pin and item. For a requested configuration change, use propose "
    "with only the fields that should change, then preview with the saved ID and base. "
    "Report the draft ID, run, impact and any validation problems. The operator can refresh "
    "Configuration and reopen the proposal in the cockpit. You can inspect and draft only. "
    "Only the gate worker can issue a verification pass."
)


def health(url):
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
    expected = {"service": "enforcer-harness", "workspace": str(workspace), "demo": str(demo),
                "project": str(project), "protocol": PROTOCOL, "checkout": str(ROOT), "run": run,
                "authority": os.environ.get("EHAR_PROJECT_AUTHORITY",""), "pin":os.environ.get("EHAR_PROJECT_PIN","")}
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
                stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        try:
            print("Starting cockpit and checking local evidence…", flush=True)
            deadline = time.monotonic() + 180
            while ready is None and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.2)
                ready = health(url)
            if ready is None:
                raise RuntimeError(f"Cockpit could not start on port {port}. See {workspace / 'launcher.log'}.")
        except BaseException:
            stop(process)
            raise
    if ready != expected:
        stop(process)
        raise RuntimeError(f"Port {port} serves another workspace. Use its launch options or choose --port.")
    print(f"Cockpit {address}", flush=True)
    if not no_browser:
        try:
            if not webbrowser.open(address):
                print("Open the cockpit URL above in your browser.", file=sys.stderr)
        except webbrowser.Error:
            print("Open the cockpit URL above in your browser.", file=sys.stderr)
    return process, url


def api(url, path, run, body=None):
    request = Request(url + path + "?" + urlencode({"run": run}),
                      data=None if body is None else json.dumps(body).encode(),
                      headers={"Content-Type": "application/json", "Origin": url.rstrip("/")})
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=1100) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ValueError(json.load(exc).get("error", str(exc))) from exc


def stop(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def prepare_hermes(profile, workspace, demo, *, project_host=False, run="intact"):
    hermes = shutil.which("hermes")
    if not hermes:
        raise RuntimeError("Hermes Agent is required for chat. Install Hermes or use ehar gui.")
    if not profile.isascii() or not profile.isalnum() or profile != profile.lower() or profile == "default":
        raise ValueError("Use a dedicated lowercase alphanumeric Hermes profile name.")
    command = [hermes, "-p", profile]
    probe = subprocess.run([*command, "config", "path"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if probe.returncode:
        if "does not exist" not in probe.stderr + probe.stdout:
            raise RuntimeError((probe.stderr or probe.stdout).strip())
        extra = ["--no-credentials"] if project_host else []
        subprocess.run([hermes, "profile", "create", profile, "--no-alias", "--no-skills",*extra], check=True,
                       stdout=subprocess.DEVNULL)
    common=["--workspace",str(workspace),"--demo",str(demo)]
    bridges={TOOLSET:[str(ROOT/"scripts/ehar_drafts.py"),*common]}
    if project_host:
        bridges["eh"]=[str(ROOT/"scripts/eh_mcp.py"),"--stdio",*common,"--run",run]
    for name,arguments in bridges.items():
        print(f"Checking Hermes connector · {name}", flush=True)
        config_key="mcp_servers."+name
        bridge=dict(command=sys.executable,args=arguments)
        configured = subprocess.run([*command, "config", "get", config_key, "--json", "--raw"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        if configured.returncode == 0:
            current = json.loads(configured.stdout)
            if current and current.get("command")==sys.executable and current.get("args")==arguments:
                continue
            if current:
                raise RuntimeError(f"Hermes profile {profile} is bound to a different workspace.")
        elif "not set" not in configured.stderr + configured.stdout:
            raise RuntimeError((configured.stderr or configured.stdout).strip())
        subprocess.run([*command, "config", "set", "--force", config_key, json.dumps(bridge)], check=True,
                       stdout=subprocess.DEVNULL)
    return command


def session_folders(args, parser):
    if args.action in ("start","gui") and not any((args.project,args.workspace,args.setup)):
        binding = read_binding(Path.cwd())
        if binding:
            project = Path(binding["project"]).resolve(strict=True)
            if not project.is_dir():
                parser.error("The editable folder recorded in enforcer-project.json is missing.")
            return project, Path.cwd(), args.demo.resolve() if args.demo else Path(binding["demo"])
    recent_file = DEFAULT_WORKSPACE.parent / "last-session.json"
    try:
        recent = json.loads(recent_file.read_text(encoding="utf-8"))
        if not isinstance(recent,dict):
            recent = {}
    except (OSError,ValueError):
        recent = {}
    project = args.project or Path.cwd()
    interactive = args.action in ("start","gui") and (args.setup or
        (args.project is None and project == Path.home() and sys.stdin.isatty()))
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
    reuse = args.action in ("start","gui") and recent.get("project") == str(project)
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


def remember_session(project, workspace, demo):
    folder = DEFAULT_WORKSPACE.parent
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder,mode="w",encoding="utf-8",delete=False) as f:
        json.dump(dict(project=str(project),workspace=str(workspace),demo=str(demo)),f)
    try:
        Path(f.name).replace(folder / "last-session.json")
    finally:
        Path(f.name).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(prog="ehar", description=__doc__)
    parser.add_argument("action", nargs="?", default=None,
                        choices=("start", "build", "chat", "gui", "inspect", "save", "reopen", "preview", "approve", "feature"))
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--demo", type=Path)
    parser.add_argument("--run", default="intact")
    parser.add_argument("--port", type=int)
    parser.add_argument("--project", type=Path, help="Editable project directory")
    parser.add_argument("--setup", action="store_true", help="Choose the project and planning folders interactively")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--profile", default="ehar", help="Dedicated Hermes profile for this workspace")
    parser.add_argument("--ask", help="Send one request to Hermes and exit")
    parser.add_argument("--input", type=Path, help="JSON request for a direct CLI action")
    parser.add_argument("--task", help="Requested change for a build")
    parser.add_argument("--orchestrator", default="neon", help="Planning lane for a build")
    parser.add_argument("--worker", default="neon-worker", help="Implementation lane for a build")
    parser.add_argument("--candidate", type=Path, help="Source tree to copy for a build")
    parser.add_argument("--authority", type=Path, help="Approved LiH authority directory for that candidate")
    parser.add_argument("--pin", help="Expected SHA-256 of the approved authority manifest")
    args = parser.parse_args()
    args.action = args.action or ("chat" if args.ask else "start")
    project, workspace, demo = session_folders(args,parser)
    if args.action in ("start","gui") and workspace != DEFAULT_WORKSPACE and not workspace.is_relative_to(project):
        bind_folder(workspace,project,demo)
    if args.action == "build":
        from cockpit import open_operator
        from eh.build_run import build
        from eh.task_desk import LANES, WORKERS, invoke
        if not args.task or not args.task.strip():
            parser.error("build requires --task with the requested change")
        if args.orchestrator not in LANES or args.worker not in WORKERS:
            parser.error(f"Choose an orchestrator from {list(LANES)} and worker from {list(WORKERS)}")
        for label in (LANES[args.orchestrator], WORKERS[args.worker]):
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
            print(f"Enforcer Harness · example {args.run}\nPlanner {LANES[args.orchestrator][2]}\nWorker {WORKERS[args.worker][2]}",
                  flush=True)
            desk = TaskDesk(operator, project)
            result = desk.submit(args.run, dict(mode="build", task=args.task, lane=args.orchestrator,
                                                worker=args.worker))["build"]
            print(json.dumps(result, indent=2))
            return 0 if result["phase"] == "DONE" else 2
        print(f"Enforcer Harness · {candidate}\nPlanner {LANES[args.orchestrator][2]}\nWorker {WORKERS[args.worker][2]}",
              flush=True)
        result = build(workspace / "builds", authority, pin, candidate, args.orchestrator,
                       args.worker, args.task.strip(), invoke)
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
        enforcer.load_authority(args.authority.resolve(),args.pin)
    command = [sys.executable, str(ROOT / "scripts/cockpit.py"),
               "--workspace", str(workspace), "--demo", str(demo), "--run", args.run, "--project", str(project)]
    if args.action not in ("start", "chat", "gui"):
        extra = ["--input", str(args.input)] if args.input else []
        return subprocess.call([*command, args.action, *extra])
    # The agents run in their own CLIs. Only the terminal view still uses the Hermes terminal shell.
    if args.action == "start" and shutil.which("hermes"):
        identity = json.dumps([str(ROOT), str(workspace), str(demo), args.run,str(project),args.port,
                               os.environ["EHAR_PROJECT_AUTHORITY"],args.pin]).encode()
        attached_profile = os.environ.pop("EHAR_ATTACH_PROFILE","")
        host_profile = attached_profile or "ehproject" + hashlib.sha256(identity).hexdigest()[:12]
        os.environ["EHAR_HERMES_PROFILE"] = host_profile
        print(f"Project folder · {project}\nRecords · {workspace}\nPreparing the terminal…",flush=True)
        if not attached_profile:
            prepare_hermes(host_profile, workspace, demo,project_host=True,run=args.run)
    server, url = start_cockpit(command, workspace, demo, args.port, no_browser=args.no_browser,
                                run=args.run, project=project)
    try:
        if args.action in ("start","gui"):
            try:
                remember_session(project,workspace,demo)
            except OSError as exc:
                print(f"Could not remember these folders for the next launch · {exc}",file=sys.stderr)
        if args.action == "gui":
            return server.wait() if server else 0
        if args.action == "start":
            hermes = shutil.which("hermes")
            if not hermes:
                raise RuntimeError("The terminal view needs the Hermes terminal shell. Run ehar gui for the browser view, "
                                   "which needs only the model CLIs.")
            tui = ROOT / "integrations/hermes/project-tui"
            if not (tui / "dist/entry.js").is_file():
                raise RuntimeError("The Enforcer Hermes terminal bundle is missing. Extract the complete release.")
            env = {**os.environ, "HERMES_NONINTERACTIVE":"1","HERMES_TUI_DIR": str(tui), "EHAR_URL": url,
                   "EHAR_PROMPT_NAME": (project.name or "project")[:24],
                   "EHAR_EVIDENCE_RUN": args.run}
            node = env.get("EHAR_NODE_HOME")
            if node:
                env["PATH"] = node + os.pathsep + env["PATH"]
            host=api(url,"host",args.run,{})
            model=dict(provider="custom",default="enforcer-project",api_mode="chat_completions",**host)
            configured=subprocess.run([hermes,"-p",host_profile,"config","set","--force","model",json.dumps(model)],
                                      stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            if configured.returncode:
                raise RuntimeError("Hermes could not bind the Enforcer project profile to its local model adapter.")
            env.update(OPENAI_BASE_URL=host["base_url"],OPENAI_API_KEY=host["api_key"])
            return subprocess.call([hermes, "-p", host_profile, "chat", "--tui", "--provider", "custom",
                                    "--model", "enforcer-project", "--in", str(project), "--toolsets", TOOLSET], env=env)
        hermes = prepare_hermes(args.profile, workspace, demo)
        configured = subprocess.run([*hermes, "config", "get", "model", "--json", "--raw"],
                                    capture_output=True, text=True, check=True)
        print(f"Hermes profile {args.profile} · model {configured.stdout.strip()} · project {project}", flush=True)
        prompt = f"{PROMPT} The launcher opened run {args.run}. Use it when the operator gives no run name."
        env = {**os.environ, "HERMES_EPHEMERAL_SYSTEM_PROMPT": prompt}
        chat = [*hermes, "chat", "--cli", "--in", str(project), "--toolsets", TOOLSET]
        if args.ask:
            chat += ["--oneshot", "--query", args.ask]
        return subprocess.call(chat, env=env)
    finally:
        stop(server)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
