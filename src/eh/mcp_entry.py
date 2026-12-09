"""One MCP entry. Child tool names stay inside this process."""

from __future__ import annotations

import argparse
import json
import os
import sys
import subprocess
from pathlib import Path

CHILD = "fixture_child"
SEALED = Path(__file__).resolve().parent / "sealed"


class Entry:
    def __init__(self, routes: dict, pipelines: dict | None = None, *, readers=None) -> None:
        self.routes = routes
        self.pipelines = dict(pipelines or {})
        self.drafts: dict[str, dict] = {}
        self.counts: dict[tuple[str, ...], int] = {}
        self.child_runs: list[str] = []
        self.readers = readers or {}

    def tools(self) -> list[str]:
        return ["call", "run_pipeline"]

    def call(self, intent: str, payload: dict | None = None) -> dict:
        route = self.routes.get(intent)
        if route is None:
            return {"ok": False, "miss": True, "intent": intent, "ran": False, "result": None}
        if not route.get("sealed"):
            return {
                "ok": False,
                "miss": False,
                "refused": True,
                "reason": "unsealed",
                "intent": intent,
                "ran": False,
                "result": None,
            }
        result = route.get("result")
        if binding := route.get("reader"):
            if binding not in self.readers:
                return {"ok": False, "ran": False, "reason": "A bound candidate is required"}
            return {"ok": True, "ran": True, "intent": intent, "source": binding,
                    "result": self.readers[binding](payload or {})}
        child = route.get("child")
        if child:
            if child != CHILD:
                return {"ok": False, "ran": False, "reason": "unresolved child"}
            try:
                process = subprocess.run([sys.executable, str(Path(__file__).with_name("fixture_child.py"))],
                                         input=json.dumps({"intent": intent, "payload": payload or {}}),
                                         capture_output=True, text=True, timeout=10)
            except subprocess.TimeoutExpired:
                return {"ok": False, "ran": False, "intent": intent, "reason": "child timed out"}
            if process.returncode:
                return {"ok": False, "ran": False, "reason": "child refused intent"}
            result = json.loads(process.stdout)
            self.child_runs.append(child)
        return {
            "ok": True,
            "miss": False,
            "refused": False,
            "intent": intent,
            "ran": True,
            "result": result,
            "source": "local fixture process" if child else "configured fixture result",
        }

    def run_pipeline(self, pipeline_id: str) -> dict:
        pipe = self.pipelines.get(pipeline_id) or self.drafts.get(pipeline_id)
        if pipe is None or not pipe.get("sealed"):
            return {"ok": False, "refused": True, "reason": "unsealed", "id": pipeline_id, "ran": False}
        if "steps" in pipe:
            results = []
            for step in pipe["steps"]:
                result = self.call(step)
                if not result["ok"]:
                    return {**result, "id": pipeline_id}
                results.append(result["result"])
            return {"ok": True, "ran": True, "id": pipeline_id, "result": results}
        return {"ok": True, "refused": False, "id": pipeline_id, "ran": True, "result": pipe["result"]}

    def request_chain(self, steps: list[str]) -> dict:
        key = tuple(steps)
        self.counts[key] = self.counts.get(key, 0) + 1
        if self.counts[key] < 3:
            return {"count": self.counts[key], "draft": None, "callable": False}
        draft_id = "draft:" + "/".join(steps)
        self.drafts[draft_id] = {"sealed": False, "steps": list(steps)}
        return {
            "count": self.counts[key],
            "draft": draft_id,
            "callable": False,
            "run": self.run_pipeline(draft_id),
        }

    def handle(self, message: dict) -> dict:
        tool = message.get("tool")
        if tool == "tools":
            names = self.tools()
            return {"tools": names, "child_advertised": CHILD in names}
        if tool == "call":
            return self.call(str(message.get("intent", "")), message.get("payload"))
        if tool == "run_pipeline":
            return self.run_pipeline(str(message.get("id", "")))
        if tool == "request_chain":
            return self.request_chain([str(step) for step in message.get("steps") or []])
        return {"ok": False, "miss": True, "reason": "unknown-tool", "ran": False}


def serve(routes: dict, pipelines: dict, requests: list[dict]) -> list[dict]:
    entry = Entry(routes, pipelines)
    return [entry.handle(item) for item in requests]


def load_sealed() -> tuple[dict, dict]:
    routes = json.loads((SEALED / "routes.json").read_text(encoding="utf-8"))
    pipelines = json.loads((SEALED / "pipelines.json").read_text(encoding="utf-8"))
    return routes, pipelines


def bound_readers(project, candidate):
    from lih.project import context, safe_path
    from eh.memory import recall
    return {"contract": lambda _: context(project, None),
            "lean-ctx": lambda _: {f: recall(safe_path(candidate, f)) for f in project.bindings["candidate_files"]}}


def project_readers(project):
    """Cheap answers about the project for an agent: search, a file outline, a map and the project memory."""
    from eh import memory, memdb

    def remembered(payload):
        hits, mode = memdb.search(project, str(payload.get("query") or ""), 6) if memdb.up(0.7) else ([], "down")
        return {"mode": mode, "lines": [memdb.line(hit) for hit in hits]}
    return {"lean-search": lambda payload: memory.places(project, str(payload.get("query") or ""), 10),
            "lean-outline": lambda payload: memory.outline(project, str(payload.get("file") or "")),
            "lean-map": lambda _: memory.repo_map(project),
            "project-memory": remembered}


def _read_message(stream):
    while True:
        line = stream.readline()
        if line == b"":
            return None
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(b"{"):
            try:
                return json.loads(stripped)
            except ValueError:
                return {"malformed": True}
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                extra = stream.readline()
                if extra in (b"\r\n", b"\n", b""):
                    break
            return json.loads(stream.read(length))


_HANDSHAKE_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")


def _write_message(stream, payload: dict) -> None:
    # MCP stdio is one JSON object per line. Content-Length frames never parse.
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    stream.write(raw + b"\n")
    stream.flush()


def serve_stdio(routes: dict | None = None, pipelines: dict | None = None, record=None, readers=None) -> int:
    if routes is None or pipelines is None:
        loaded_routes, loaded_pipelines = load_sealed()
        routes = loaded_routes if routes is None else routes
        pipelines = loaded_pipelines if pipelines is None else pipelines
    entry = Entry(routes, pipelines, readers=readers)
    tools = [
        {
            "name": "call",
            "description": "Intent in, result out. An unknown or unsealed intent does not run.",
            "inputSchema": {
                "type": "object",
                "properties": {"intent": {"type": "string"}, "payload": {"type": "object"}},
                "required": ["intent"],
            },
        },
        {
            "name": "run_pipeline",
            "description": "Run one sealed pipeline id. A draft id does not run.",
            "inputSchema": {
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
            },
        },
    ]
    def dispatch(name, arguments):
        if name == "call":
            body = entry.call(str(arguments.get("intent", "")), arguments.get("payload"))
        elif name == "run_pipeline":
            body = entry.run_pipeline(str(arguments.get("id", "")))
        else:
            body = {"ok": False, "miss": True, "ran": False}
        if record:
            record({**arguments, "tool": name}, body)
        return body

    return serve_tools("eh", tools, dispatch)


def serve_tools(server_name, tools, dispatch):
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    while True:
        message = _read_message(stdin)
        if message is None:
            return 0
        if not isinstance(message, dict) or message.get("malformed"):
            _write_message(stdout, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32700, "message": "parse error"}})
            continue
        method = message.get("method")
        identifier = message.get("id")
        if identifier is None:
            continue
        if method == "initialize":
            params = message.get("params") or {}
            offered = str(params.get("protocolVersion") or "")
            version = offered if offered in _HANDSHAKE_VERSIONS else _HANDSHAKE_VERSIONS[-1]
            result = {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": server_name, "version": "0.1.0"},
            }
        elif method == "tools/list":
            result = {"tools": tools}
        elif method == "ping":
            result = {}
        elif method == "tools/call":
            params = message.get("params") or {}
            name = params.get("name")
            arguments = params.get("arguments")
            arguments = arguments if isinstance(arguments, dict) else {}
            try:
                body = dispatch(name, arguments)
                failed = False
            except Exception as exc:  # A route that fails must not take the entry down.
                body = {"error": f"{type(exc).__name__}: {exc}"}
                failed = True
            result = {"content": [{"type": "text", "text": json.dumps(body)}], "isError": failed}
        else:
            _write_message(
                stdout,
                {
                    "jsonrpc": "2.0",
                    "id": identifier,
                    "error": {"code": -32601, "message": f"unknown method: {method}"},
                },
            )
            continue
        _write_message(stdout, {"jsonrpc": "2.0", "id": identifier, "result": result})


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--stdio" in argv:
        parser = argparse.ArgumentParser()
        parser.add_argument("--stdio", action="store_true")
        parser.add_argument("--routes", type=Path)
        parser.add_argument("--pipelines", type=Path)
        parser.add_argument("--workspace", type=Path, help="Record activity for an operator workspace")
        parser.add_argument("--demo", type=Path)
        parser.add_argument("--run", default="intact")
        args = parser.parse_args(argv)
        routes = json.loads(args.routes.read_text(encoding="utf-8")) if args.routes else None
        pipelines = json.loads(args.pipelines.read_text(encoding="utf-8")) if args.pipelines else None
        record = None
        readers = None
        if args.workspace:
            if routes is not None or pipelines is not None:
                parser.error("A bound workspace uses its shipped routes and pipelines")
            from eh.cockpit_backend import Operator
            from eh.drafts import fingerprint
            operator = Operator(args.workspace.resolve(), (args.demo or args.workspace / "demo").resolve())
            if os.environ.get("EHAR_CURRENT_TASK"):
                from eh.project_runs import Runs
                store=Runs(operator.store.database,os.environ["EHAR_CURRENT_PROJECT"])
                task=os.environ["EHAR_CURRENT_TASK"]
                job=store.state(task)["job"]
                readers={"project-plan":lambda _: store.state(task)["job"]["approval"] or job["spec"]}
                readers.update(project_readers(store.project))
                if job["authority"]:
                    from lih.project import load_authority
                    contract,_=load_authority(Path(job["authority"]),job["pin"])
                    readers.update(bound_readers(contract,Path(store.project)))
                def note(request, response):
                    # Every connector call of a task session is written to the task's log.
                    import time
                    name = request.get("intent") or request.get("id") or "unnamed"
                    outcome = ("answered" if response.get("ok") else "unknown route" if response.get("miss")
                               else "refused · " + str(response.get("reason") or "not sealed"))
                    with store.db() as db:
                        db.execute("INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                                   (task, time.time(), f"Connector · {request.get('tool')} {name} · {outcome}"))
                return serve_stdio(routes,pipelines,note,readers=readers)
            identity, *_ = operator.read(args.run)
            from lih.project import load_authority
            project, _ = load_authority(operator.authority, identity["authority_digest"])
            readers = bound_readers(project, operator.runs[args.run].parents[2] / "candidate")
            def record(request, response):
                with operator.store.transaction() as db:
                    db.execute("INSERT INTO activity VALUES (?,?,?)",
                               (fingerprint(identity), "mcp", json.dumps({"request": request, "response": response})))
        return serve_stdio(routes, pipelines, record, readers)
    parser = argparse.ArgumentParser()
    parser.add_argument("--routes", type=Path, required=True)
    parser.add_argument("--pipelines", type=Path, required=True)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    responses = serve(
        json.loads(args.routes.read_text(encoding="utf-8")),
        json.loads(args.pipelines.read_text(encoding="utf-8")),
        json.loads(args.requests.read_text(encoding="utf-8")),
    )
    args.out.write_text(json.dumps(responses, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
