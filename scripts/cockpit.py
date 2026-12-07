"""Launch the local operator cockpit or read its backend from the CLI."""
import argparse
import json
import os
import subprocess
import sys
import hashlib
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LIH = ROOT / "vendor/lih"
sys.path[:0] = [str(ROOT / "src"), str(LIH / "src")]
from eh.cockpit_backend import Operator
from eh.task_desk import TaskDesk, invoke
from eh.hermes_transport import model_transport
from eh import accounts, autopilot, memdb
from eh.inside import inside, signed_in_by_use
from eh.project_runs import Runs
from eh.session_files import PROTOCOL
from eh.project_gate import rule_graph
from lih import enforcer


UI = ROOT / "src/eh/ui"


def serve(workspace, demo, port, open_browser, run, project):
    class Handler(BaseHTTPRequestHandler):
        def send(self, data, mime="application/json", status=200):
            if not isinstance(data, bytes):
                data = json.dumps(data, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime+"; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            try:
                self.end_headers()
                self.wfile.write(data)
            except ConnectionError:
                # Browser navigation can cancel an in-flight local response.
                pass

        def handle_request(self, post):
            path = urlsplit(self.path)
            host = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get("Host") != host:
                return self.send({"error":"Invalid host"},status=403)
            name = parse_qs(path.query).get("run",["intact"])[0]
            try:
                if post:
                    if (self.headers.get("Origin") != "http://"+host or
                            self.headers.get_content_type() != "application/json"):
                        return self.send({"error":"Local cockpit origin required"},status=403)
                    size = int(self.headers.get("Content-Length",0))
                    if not 0 < size <= 100000:
                        raise ValueError("Invalid request size")
                    args = json.loads(self.rfile.read(size))
                    if not isinstance(args, dict):
                        raise ValueError("Expected a JSON object")
                    if path.path == "/host":
                        return self.send({"base_url":endpoint,"api_key":token})
                    if path.path == "/terminal":
                        identifier = args.get("id")
                        if identifier:
                            projects.state(identifier)  # Verify that this task belongs to this project.
                        command = [sys.executable,str(ROOT/"scripts/ehar.py"),"--no-browser",
                                   "--project",str(project),"--workspace",str(workspace),"--demo",str(demo),
                                   "--run",run,"--port",str(self.server.server_port)]
                        if os.environ.get("EHAR_PROJECT_AUTHORITY"):
                            command += ["--authority",os.environ["EHAR_PROJECT_AUTHORITY"],"--pin",os.environ["EHAR_PROJECT_PIN"]]
                        if os.name != "nt":
                            raise ValueError("Native terminal launch is available on Windows. Run ehar in the planning folder.")
                        proc = subprocess.Popen(command,cwd=workspace,creationflags=subprocess.CREATE_NEW_CONSOLE,
                                                env={**os.environ,"EHAR_OPEN_TASK":identifier or "",
                                                     "EHAR_ATTACH_PROFILE":os.environ.get("EHAR_HERMES_PROFILE","")})
                        return self.send({"pid":proc.pid},status=202)
                    if path.path == "/browser":
                        address = f"http://{host}/"
                        return self.send({"url":address,"opened":bool(webbrowser.open(address))},status=202)
                    if path.path == "/login":
                        return self.send(accounts.login(args.get("provider")),status=202)
                    if path.path == "/project":
                        return self.send(projects.command(args), status=202)
                    if path.path == "/memory":
                        return self.send(operator.project_memory(project, args))
                    if path.path == "/task":
                        return self.send(desk.submit(name, args))
                    if path.path != "/action":
                        raise ValueError("Unknown path")
                    return self.send(operator.execute(name,args.pop("action"),args))
                if path.path == "/health":
                    return self.send({"service": "enforcer-harness", "workspace": str(workspace), "demo": str(demo),
                                      "project": str(desk.project), "protocol": PROTOCOL,"checkout":str(ROOT),"run":run,
                                      "authority":os.environ.get("EHAR_PROJECT_AUTHORITY",""),"pin":os.environ.get("EHAR_PROJECT_PIN","")})
                if path.path == "/project":
                    snapshot=projects.state(parse_qs(path.query).get("id",[None])[0])
                    if snapshot["job"] and parse_qs(path.query).get("rules")==["1"]:
                        try:
                            snapshot["job"]["rules"]=rule_graph(snapshot["job"])
                        except (OSError,ValueError,KeyError) as exc:
                            snapshot["job"]["rule_error"]=str(exc)
                    gate=(snapshot["job"] or {}).get("gate")
                    if gate:
                        gate["links"]={name:operator.asset(Path(gate[key])) for name,key in
                                       (("Gate evidence","decision"),("Receipt","receipt")) if gate.get(key) and Path(gate[key]).is_file()}
                    return self.send(snapshot)
                if path.path == "/round":
                    query = parse_qs(path.query)
                    return self.send(projects.round_detail(query["id"][0], int(query["round"][0])))
                if path.path == "/turn":
                    query = parse_qs(path.query)
                    return self.send(projects.turn_text(query["id"][0], int(query["seq"][0])))
                if path.path == "/accounts":
                    found=[dict(p) for p in accounts.status(parse_qs(path.query).get("fresh")==["1"])]
                    return self.send({"providers":signed_in_by_use(projects,found)})
                if path.path == "/memory":
                    return self.send(operator.project_memory(project, {"q": parse_qs(path.query).get("q", [""])[0]}))
                if path.path == "/inside":
                    return self.send(inside(projects,operator.keeper,parse_qs(path.query).get("id",[None])[0]))
                if path.path == "/session":
                    return self.send(desk.session(name))
                if path.path == "/progress":
                    return self.send({"active": desk.active})
                if path.path == "/api":
                    return self.send(operator.execute(name,"inspect",{}))
                if path.path == "/report":
                    return self.send(operator.report(name),"text/html")
                if path.path.startswith("/evidence/"):
                    file,sha = operator.assets[path.path.split("/")[-1]]
                    content = file.read_bytes()

                    if hashlib.sha256(content).hexdigest()!=sha:
                        raise ValueError("Changed evidence")
                    return self.send(content,"text/plain")
                assets = {"/flow.js":("flow.js","text/javascript"),"/inside.js":("inside.js","text/javascript"),"/project.js":("project.js","text/javascript"),"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
                          "/style.css":("style.css","text/css"),"/guide.js":("guide.js","text/javascript")}
                if path.path in assets:
                    file,mime = assets[path.path]
                    return self.send((UI/file).read_bytes(),mime)
                if path.path == "/favicon.ico":
                    return self.send(b"",status=204)
                self.send({"error":"Unknown path"},status=404)
            except (ValueError,KeyError,TypeError,OSError,RuntimeError) as exc:
                self.send({"error":str(exc)},status=400)

        def do_GET(self):
            self.handle_request(False)

        def do_POST(self):
            self.handle_request(True)

    with ThreadingHTTPServer(("127.0.0.1",port),Handler) as server:
        operator = open_operator(workspace, demo)
        desk = TaskDesk(operator, project)
        projects = Runs(operator.store.database, project)
        projects.setup(desk)
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url,flush=True)
        if open_browser:
            webbrowser.open(url + "?" + urlencode({"run": run}))
        def drive():
            # Unattended tasks advance here, with or without an open browser or terminal.
            while True:
                time.sleep(2)
                try:
                    autopilot.tick(projects)
                except Exception as exc:  # The controller must outlive one bad step.
                    print("autopilot:", type(exc).__name__, exc, flush=True)
        threading.Thread(target=drive, daemon=True).start()
        def memory_node():
            # The project memory: start its node, set it up once, send what waited, mirror the standing notes.
            try:
                state = memdb.boot(operator.keeper.items())
                print("memory:", "up · " + memdb.status()["mode"] if state.get("up") else state.get("reason") or "not up yet", flush=True)
                if state.get("up"):
                    memdb.tidy(project)
            except Exception as exc:  # Memory never stops the server.
                print("memory:", type(exc).__name__, exc, flush=True)
        if os.environ.get("EH_MEMDB", "1") != "0":
            threading.Thread(target=memory_node, daemon=True).start()
        def selected_provider(_,prompt):
            job=projects.state()["job"]
            if not job:
                return "Choose an orchestrator in Enforcer Harness to begin a project."
            with TemporaryDirectory() as temp:
                return invoke(job["lane"],prompt,Path(temp))
        with model_transport(None,"enforcer-project",selected_provider,desk.project,False,None,print) as (endpoint,token):
            server.serve_forever()


def open_operator(workspace, demo):
    if demo == workspace / "demo" and not demo.exists():
        workspace.mkdir(parents=True, exist_ok=True)
        enforcer.demo(demo)
    return Operator(workspace, demo)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace",type=Path,default=Path(os.environ.get("EHAR_WORKSPACE") or
                                                             Path(os.environ["LOCALAPPDATA"])/"EnforcerHarness/cockpit"))
    parser.add_argument("--demo",type=Path,help="Existing LiH enforcer demo directory")
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="Directory the orchestrator plans against")
    parser.add_argument("--run",default="intact")
    parser.add_argument("--port",default=8765,type=int)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("action",nargs="?",default="serve",choices=("serve","inspect","save","reopen","preview","approve","feature",
                                 "memory-admit","memory-forget","memory-lifetime"))
    parser.add_argument("--input",type=Path,help="JSON request file")
    args = parser.parse_args()
    node = Path(os.environ.get("EHAR_NODE_HOME") or Path(os.environ["LOCALAPPDATA"])/"Programs/node-v22.23.5-win-x64")
    os.environ["PATH"] = str(node)+os.pathsep+os.environ["PATH"]
    # The verification worker imports LiH in a separate process.
    os.environ.setdefault("EHAR_USER_PYTHONPATH", os.environ.get("PYTHONPATH", ""))
    os.environ["PYTHONPATH"] = str(LIH/"src")
    workspace = args.workspace.resolve()
    demo = args.demo.resolve() if args.demo else workspace/"demo"
    if args.action=="serve":
        # The connector each agent session starts, so the agent reaches the harness routes and memory.
        os.environ["EHAR_MCP"] = json.dumps({"eh":[sys.executable,str(ROOT/"scripts/eh_mcp.py"),"--stdio",
                                                   "--workspace",str(workspace),"--demo",str(demo),"--run",args.run]})
        serve(workspace, demo, args.port, not args.no_browser, args.run, args.project)
    else:
        operator = open_operator(workspace, demo)
        data = json.loads(args.input.read_text(encoding="utf-8-sig")) if args.input else {}
        print(json.dumps(operator.execute(args.run,args.action,data),indent=2))


if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(str(exc))
