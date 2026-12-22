"""Single-Server Sealed MCP Entry (`call` and `run_pipeline` ONLY).

Improvements over v2:
- Auto-detects stdin framing (`Content-Length` LSP framing vs newline JSON) and responds
  in the EXACT matching framing (closes v2's newline-only response limitation).
- Enforces secret scrubbing on all outgoing responses.
- Tracks repeated route chains and auto-drafts a pipeline after 3 identical chains
  (sealed=False; unsealed drafts NEVER execute).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, BinaryIO, Callable

from enforcer.secrets_guard import redact_object

_SKIP_DIRS = {".git", ".venv", ".enforcer", "__pycache__", "node_modules", ".pytest_cache"}
_TEXT_LIMIT = 256_000
_WALK_LIMIT = 400

SEALED_DIR = Path(__file__).with_name("sealed")


def _inside(root: Path, raw: str) -> Path | None:
    candidate = Path(raw)
    path = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return None
    return path


def _walk_files(root: Path):
    seen = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in _SKIP_DIRS and not name.startswith(".")]
        for name in filenames:
            if seen >= _WALK_LIMIT:
                return
            seen += 1
            yield Path(dirpath) / name


class MCPEntry:
    """Single sealed MCP router advertising strictly `call` and `run_pipeline`."""

    TOOLS = [
        {
            "name": "call",
            "description": "Invoke a sealed intent route by name with structured arguments.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "intent": {"type": "string"},
                    "payload": {"type": "object"},
                },
                "required": ["intent"],
                "additionalProperties": False,
            },
        },
        {
            "name": "run_pipeline",
            "description": "Execute a named, sealed multi-step pipeline.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "pipeline_id": {"type": "string"},
                    "payload": {"type": "object"},
                },
                "required": ["pipeline_id"],
                "additionalProperties": False,
            },
        },
    ]

    def __init__(
        self,
        routes: dict[str, dict[str, Any]] | None = None,
        pipelines: dict[str, dict[str, Any]] | None = None,
        handlers: dict[str, Callable[[dict[str, Any]], Any]] | None = None,
        project: Path | str | None = None,
        workspace: Path | str | None = None,
    ):
        self.routes = dict(
            routes
            if routes is not None
            else json.loads((SEALED_DIR / "routes.json").read_text(encoding="utf-8"))
        )
        self.pipelines = dict(
            pipelines
            if pipelines is not None
            else json.loads((SEALED_DIR / "pipelines.json").read_text(encoding="utf-8"))
        )
        self.project = Path(project).resolve() if project else None
        self.workspace = Path(workspace).resolve() if workspace else None
        self.handlers = dict(handlers or {})
        for name, fn in self._builtin_handlers().items():
            self.handlers.setdefault(name, fn)
        self.recent_intents: list[str] = []
        self.chain_counts: dict[tuple[str, ...], int] = {}
        self.drafted_pipelines: dict[str, dict[str, Any]] = {}
        self.misses: list[dict[str, Any]] = []

    def _record_event(self, kind: str, target: str, ok: bool, detail: str = "") -> None:
        if not self.workspace:
            return
        try:
            self.workspace.mkdir(parents=True, exist_ok=True)
            log_path = self.workspace / "mcp_events.jsonl"
            import time

            entry = redact_object({"ts": time.time(), "kind": kind, "target": target, "ok": ok, "detail": detail[:240]})
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, separators=(",", ":")) + "\n")
        except OSError:
            pass

    def call(self, intent: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        route = self.routes.get(intent)
        if not route:
            miss = {"ok": False, "miss": True, "intent": intent, "reason": "Unknown intent; structured miss."}
            self.misses.append(miss)
            self._record_event("miss", intent, False, miss["reason"])
            return miss
        if not route.get("sealed", False):
            miss = {"ok": False, "miss": True, "intent": intent, "reason": "Route is unsealed and cannot execute."}
            self.misses.append(miss)
            self._record_event("miss", intent, False, miss["reason"])
            return miss

        # Track 2-step chains for 3-occurrence auto-drafting.
        self.recent_intents.append(intent)
        if len(self.recent_intents) >= 2:
            pair = (self.recent_intents[-2], self.recent_intents[-1])
            self.chain_counts[pair] = self.chain_counts.get(pair, 0) + 1
            if self.chain_counts[pair] >= 3:
                pid = f"draft.{pair[0]}.{pair[1]}"
                self.drafted_pipelines.setdefault(
                    pid,
                    {"sealed": False, "steps": list(pair), "description": "Auto-drafted after 3 identical chains."},
                )

        handler_name = route.get("handler", "")
        fn = self.handlers.get(handler_name)
        if fn is None:
            result = {"handler": handler_name, "intent": intent, "payload": payload or {}, "error": "No handler is sealed for this route."}
        else:
            result = fn(payload or {})
        self._record_event("call", intent, True, f"handler={handler_name}")
        return redact_object({"ok": True, "intent": intent, "result": result})

    def _builtin_handlers(self) -> dict[str, Callable[[dict[str, Any]], Any]]:
        return {
            "lean_ctx_search": self._search,
            "lean_ctx_outline": self._outline,
            "lean_ctx_map": self._map,
            "memory_recall": self._memory,
            "enforcer_status": self._status,
        }

    def _search(self, payload: dict[str, Any]) -> dict[str, Any]:
        query = str(payload.get("query") or "").strip()
        if self.project is None:
            return {"matches": [], "note": "No project bound."}
        if not query:
            return {"matches": [], "note": "Empty query."}
        needle = query.lower()
        matches = []
        for path in _walk_files(self.project):
            try:
                if path.stat().st_size > _TEXT_LIMIT:
                    continue
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            line_no = next((i for i, line in enumerate(text.splitlines(), 1) if needle in line.lower()), 0)
            if line_no:
                rel = path.relative_to(self.project).as_posix()
                matches.append({"file": rel, "line": line_no})
            if len(matches) >= 20:
                break
        return {"matches": matches, "query": query}

    def _outline(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.project is None:
            return {"symbols": [], "note": "No project bound."}
        path = _inside(self.project, str(payload.get("file") or ""))
        if path is None or not path.is_file():
            return {"symbols": [], "error": "File is outside the project or does not exist."}
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            return {"symbols": [], "error": str(exc)[:200]}
        symbols = []
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith(("def ", "class ", "async def ")):
                symbols.append(f"{i}: {stripped[:160]}")
            if len(symbols) >= 40:
                break
        return {"file": path.relative_to(self.project).as_posix(), "symbols": symbols}

    def _map(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.project is None:
            return {"files": [], "note": "No project bound."}
        files = [path.relative_to(self.project).as_posix() for path in _walk_files(self.project) if path.is_file()]
        return {"files": files[:200], "truncated": len(files) >= _WALK_LIMIT}

    def _memory(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.project is None or self.workspace is None:
            return {"hits": [], "note": "No project memory bound."}
        db = self.workspace / "hybrid_memory.sqlite3"
        if not db.is_file():
            return {"hits": [], "note": "No memory store yet."}
        from enforcer.memory import HybridMemory

        hits = HybridMemory(db).search(str(self.project), str(payload.get("query") or ""), limit=5)
        return {"hits": [{"title": hit["title"], "kind": hit["kind"], "score": hit["score"]} for hit in hits]}

    def _status(self, payload: dict[str, Any]) -> dict[str, Any]:
        teeth_file = Path(__file__).with_name("teeth.json")
        rows = len(json.loads(teeth_file.read_text(encoding="utf-8"))) if teeth_file.is_file() else 0
        info: dict[str, Any] = {"task": None, "teeth_rows": rows}
        db = (self.workspace / "operator.sqlite3") if self.workspace else None
        if self.project is None or db is None or not db.is_file():
            info["note"] = "No task store bound."
            return info
        from enforcer.project_runs import ProjectRuns

        latest = ProjectRuns(db).latest(str(self.project))
        if latest:
            info["task"] = {
                "task_id": latest["task_id"],
                "phase": latest["phase"],
                "mode": latest["mode"] or "manual",
            }
        return info

    def run_pipeline(self, pipeline_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        pipe = self.pipelines.get(pipeline_id) or self.drafted_pipelines.get(pipeline_id)
        if not pipe:
            miss = {"ok": False, "miss": True, "pipeline_id": pipeline_id, "reason": "Unknown pipeline."}
            self.misses.append(miss)
            return miss
        if not pipe.get("sealed", False):
            miss = {
                "ok": False,
                "miss": True,
                "pipeline_id": pipeline_id,
                "reason": "Pipeline is unsealed (draft) and cannot execute.",
            }
            self.misses.append(miss)
            return miss
        outputs = []
        for step_intent in pipe.get("steps") or []:
            step_res = self.call(step_intent, payload)
            if not step_res.get("ok"):
                return {"ok": False, "pipeline_id": pipeline_id, "failed_step": step_intent, "detail": step_res}
            outputs.append(step_res)
        return redact_object({"ok": True, "pipeline_id": pipeline_id, "steps": outputs})

    def handle_rpc(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        method = msg.get("method", "")
        req_id = msg.get("id")
        params = msg.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "enforcer-harness-mcp", "version": "3.0.0"},
                    "capabilities": {"tools": {}},
                },
            }
        if method == "notifications/initialized":
            return None
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self.TOOLS}}
        if method == "tools/call":
            name = params.get("name")
            args = params.get("arguments") or {}
            if name == "call":
                res = self.call(str(args.get("intent") or ""), args.get("payload"))
            elif name == "run_pipeline":
                res = self.run_pipeline(str(args.get("pipeline_id") or ""), args.get("payload"))
            else:
                res = {"ok": False, "miss": True, "reason": f"Unknown MCP tool '{name}'."}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(res)}], "isError": not res.get("ok", False)},
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }


def read_mcp_message(stream: BinaryIO) -> tuple[dict[str, Any] | None, str]:
    """Read one JSON-RPC message, auto-detecting Content-Length framing vs NDJSON."""
    while True:
        first = stream.readline()
        if not first:
            return None, "ndjson"
        if first.strip():
            break

    if first.lower().startswith(b"content-length:"):
        length = int(first.split(b":", 1)[1].strip())
        while True:
            hdr = stream.readline()
            if not hdr or hdr in (b"\r\n", b"\n"):
                break
        body = stream.read(length)
        return json.loads(body.decode("utf-8")), "framed"

    return json.loads(first.decode("utf-8")), "ndjson"


def write_mcp_message(stream: BinaryIO, payload: dict[str, Any], framing: str) -> None:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    if framing == "framed":
        header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
        stream.write(header + raw)
    else:
        stream.write(raw + b"\n")
    stream.flush()


def serve_stdio(entry: MCPEntry, stdin: BinaryIO | None = None, stdout: BinaryIO | None = None) -> None:
    inp = stdin or sys.stdin.buffer
    out = stdout or sys.stdout.buffer
    while True:
        msg, framing = read_mcp_message(inp)
        if msg is None:
            break
        reply = entry.handle_rpc(msg)
        if reply is not None:
            write_mcp_message(out, reply, framing)


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="ehar-mcp", description="Single-server sealed MCP entry (call + run_pipeline)")
    parser.add_argument("--project", default="", help="Project directory to bind")
    parser.add_argument("--workspace", default="", help="Workspace directory for memory/status/events")
    parser.add_argument("--stdio", action="store_true", help="Serve JSON-RPC over stdio (default)")
    args = parser.parse_args(argv)
    proj = Path(args.project).resolve() if args.project else None
    ws = Path(args.workspace).resolve() if args.workspace else None
    serve_stdio(MCPEntry(project=proj, workspace=ws))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
