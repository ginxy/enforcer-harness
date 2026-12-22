"""Loopback HTTP + SSE Daemon with Per-Launch 256-bit Bearer Token Authentication.

Single synchronized backend shared by:
- Browser Cockpit GUI (`/`, `/style.css`, `/flow.js`, `/app.js`)
- Native Textual 6-Tab Cockpit TUI (`CockpitClient`)
- Direct Rich Inline Streaming CLI (`ehar --inline`)

Security invariants:
- Generates an ephemeral 256-bit token per daemon launch.
- Writes daemon metadata (`url`, `port`, `pid`, `token`) to `<workspace>/daemon.json`.
- Requires `X-Enforcer-Token` (or `Authorization: Bearer <token>`) on ALL mutating POST endpoints.
- Enforces strict loopback `Origin` checks.
- Redacts secrets from every JSON response and SSE frame.
"""

from __future__ import annotations

import hmac
import json
import os
import queue
import re
import secrets
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from enforcer import PROTOCOL_VERSION, __version__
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
from enforcer.autopilot import BUSY_PHASES
from enforcer.consultant import CATALOGS, consult
from enforcer.diff_view import collect_diff, latest_undone_dir
from enforcer.drafts import DraftStore
from enforcer.lane_health import LaneHealthTracker
from enforcer.mcp_entry import MCPEntry
from enforcer.memory import HybridMemory, Keeper
from enforcer.model_pass import distribution as cpu_distribution, status as model_status
from enforcer.operator_prompt import apply_chrome, run_operator_prompt
from enforcer.project_runs import ProjectRuns, project_tests
from enforcer.runner import TaskRunner
from enforcer.scheduler import EnforcerScheduler
from enforcer.secrets_guard import redact_object
from enforcer.task_guide import task_guide
from enforcer.teeth import evaluate_teeth

UI_DIR = Path(__file__).with_name("ui")


def verify_bearer_token(provided: str, expected: str) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.strip(), expected.strip())


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = __import__("sys").exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


class EventBus:
    """Thread-safe pub/sub fan-out for SSE `/events` subscribers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[queue.Queue[str]] = []

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=256)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def publish(self, event_name: str, data: dict[str, Any]) -> None:
        safe = redact_object(data)
        frame = f"event: {event_name}\ndata: {json.dumps(safe, separators=(',', ':'))}\n\n"
        with self._lock:
            dead: list[queue.Queue[str]] = []
            for q in self._subs:
                try:
                    q.put_nowait(frame)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subs.remove(q)


class CockpitState:
    def __init__(self, project_dir: Path, workspace_dir: Path):
        self.project_dir = Path(project_dir).resolve()
        self.workspace_dir = Path(workspace_dir).resolve()
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.token = secrets.token_urlsafe(32)
        self.bus = EventBus()
        self.runs = ProjectRuns(self.workspace_dir / "operator.sqlite3")
        self.drafts = DraftStore(self.workspace_dir / "operator.sqlite3")
        self.keeper = Keeper(self.workspace_dir / "memory.sqlite3")
        self.memory = HybridMemory(self.workspace_dir / "hybrid_memory.sqlite3")
        self.audit = AuditLedger(self.workspace_dir / "audit.sqlite3")
        self.mcp = MCPEntry(project=self.project_dir, workspace=self.workspace_dir)
        self.health = LaneHealthTracker()
        self.runner = TaskRunner(
            self.runs,
            self.workspace_dir,
            publish=self.bus.publish,
            audit=self.audit,
            health=self.health,
        )
        self.scheduler = EnforcerScheduler(self._scheduled_sweep, interval_seconds=5.0)
        for task_id in self.runner.recover():
            self.audit.append("daemon", "task.recovered", {"task_id": task_id})
        self.audit.append("daemon", "boot", {"project": str(self.project_dir), "version": __version__})

    def start_task(self, task: dict[str, Any]) -> None:
        if task["mode"] in ("auto", "goal"):
            self.runner.background(task["task_id"], self.runner.drive)
        else:
            self.runner.background(task["task_id"], self.runner.plan)

    def _scheduled_sweep(self) -> None:
        now = time.time()
        try:
            for t in self.runs.list_tasks(20, project=str(self.project_dir)):
                tid = t["task_id"]
                mode = t.get("mode") or ""
                if mode not in ("auto", "goal") or t["phase"] in BUSY_PHASES or self.runner.is_running(tid):
                    continue
                auto = t.get("auto") or {}
                rev = t.get("revision")
                if (auto.get("halted") or {}).get("revision") == rev or auto.get("reached") == rev:
                    continue
                wait_until = float(auto.get("wait_until") or 0.0)
                if wait_until and wait_until <= now:
                    self.runner.background(tid, self.runner.drive)
        except Exception:
            pass
        self.bus.publish("heartbeat", {"ts": now, "ticks": self.scheduler.tick_count})

    def build_status(self, task_id: str | None = None) -> dict[str, Any]:
        proj = str(self.project_dir)
        task = self.runs.get(task_id) if task_id else self.runs.latest(proj)
        summaries = self.runs.list_summaries(30, project=proj)
        stream = self.runner.get_stream(task["task_id"]) if task else ""
        usage = self.runner.get_usage(task["task_id"]) if task else {}
        try:
            audit_ok = self.audit.verify()
        except Exception as exc:
            audit_ok = {"ok": False, "error": str(exc), "entries": 0, "head_sha256": ""}
        return {
            "version": __version__,
            "protocol": PROTOCOL_VERSION,
            "project": proj,
            "workspace": str(self.workspace_dir),
            "task": task,
            "tasks": summaries,
            "guide": task_guide(task),
            "tasks_count": len(summaries),
            "stream": stream,
            "usage": usage,
            "detected_tests": project_tests(self.project_dir),
            "prefs": load_model_prefs(self.workspace_dir),
            "model": model_status(),
            "lane_health": self.health.snapshot(),
            "scheduler_ticks": self.scheduler.tick_count,
            "audit_summary": audit_ok,
        }

    def read_mcp_events(self, limit: int = 40) -> list[dict[str, Any]]:
        path = self.workspace_dir / "mcp_events.jsonl"
        if not path.is_file():
            return []
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            out = []
            for line in lines[-limit:]:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
            return out
        except OSError:
            return []


class EnforcerDaemon:
    """Multi-threaded loopback HTTP + SSE daemon."""

    def __init__(self, project_dir: Path, workspace_dir: Path, *, host: str = "127.0.0.1", port: int = 0):
        self.state = CockpitState(project_dir, workspace_dir)
        self.stopped = threading.Event()
        self.host = host
        self.port = port
        self._httpd: _QuietThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        state = self.state
        daemon = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_json(self, code: int, payload: Any) -> None:
                body = json.dumps(redact_object(payload), separators=(",", ":")).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)

            def _send_static(self, rel: str, ctype: str) -> None:
                target = UI_DIR / rel
                if not target.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                    return
                raw = target.read_bytes()
                if rel == "index.html":
                    raw = raw.replace(b"__EHC_TOKEN__", state.token.encode("ascii"))
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(raw)

            def _check_origin(self) -> bool:
                origin = self.headers.get("Origin")
                if not origin:
                    return True
                parsed = urlparse(origin)
                return parsed.hostname in ("127.0.0.1", "localhost")

            def _check_auth(self) -> bool:
                tok = self.headers.get("X-Enforcer-Token", "")
                if not tok:
                    auth = self.headers.get("Authorization", "")
                    if auth.lower().startswith("bearer "):
                        tok = auth[7:].strip()
                return verify_bearer_token(tok, state.token)

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length") or "0")
                if length <= 0:
                    return {}
                raw = self.rfile.read(min(length, 2_000_000))
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                qs = parse_qs(parsed.query)

                static = {
                    "/": ("index.html", "text/html; charset=utf-8"),
                    "/style.css": ("style.css", "text/css; charset=utf-8"),
                    "/flow.js": ("flow.js", "application/javascript; charset=utf-8"),
                    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
                }
                if path in static:
                    rel, ctype = static[path]
                    return self._send_static(rel, ctype)
                if path == "/favicon.ico":
                    self.send_response(HTTPStatus.NO_CONTENT)
                    self.end_headers()
                    return

                if path == "/api/health":
                    return self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "pid": os.getpid(),
                            "version": __version__,
                            "protocol": PROTOCOL_VERSION,
                            "project": str(state.project_dir),
                            "workspace": str(state.workspace_dir),
                        },
                    )

                if path == "/api/status":
                    tid = qs.get("id", [""])[0] or None
                    try:
                        return self._send_json(HTTPStatus.OK, state.build_status(tid))
                    except Exception as exc:
                        return self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})

                m_task = re.fullmatch(r"/api/tasks/([\w-]+)", path)
                if m_task:
                    try:
                        return self._send_json(HTTPStatus.OK, {"task": state.runs.get(m_task.group(1))})
                    except Exception as exc:
                        return self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})

                m_turn = re.fullmatch(r"/api/tasks/([\w-]+)/turns/(\d+)", path)
                if m_turn:
                    try:
                        return self._send_json(
                            HTTPStatus.OK, {"turn": state.runs.get_turn(m_turn.group(1), int(m_turn.group(2)))}
                        )
                    except Exception as exc:
                        return self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})

                if path == "/api/teeth":
                    rows = evaluate_teeth()
                    gaps = sum(1 for r in rows if r["status"] != "pass")
                    return self._send_json(HTTPStatus.OK, {"teeth": rows, "total": len(rows), "gaps": gaps})

                if path == "/api/accounts":
                    fresh = qs.get("fresh", ["0"])[0] == "1"
                    return self._send_json(
                        HTTPStatus.OK,
                        {"accounts": accounts_status(fresh=fresh), "lane_health": state.health.snapshot()},
                    )

                if path == "/api/models":
                    discover = qs.get("discover", ["0"])[0] == "1"
                    catalog = {
                        cli: (discover_models(cli) if discover else list(SUGGESTED_MODELS.get(cli, [])))
                        for cli in PROVIDERS
                    }
                    return self._send_json(
                        HTTPStatus.OK,
                        {"prefs": load_model_prefs(state.workspace_dir), "models": catalog},
                    )

                if path == "/api/diff":
                    tid = qs.get("id", [""])[0] or None
                    task = state.runs.get(tid) if tid else state.runs.latest(str(state.project_dir))
                    files = (task.get("spec") or {}).get("files", []) if task else []
                    undone = latest_undone_dir(state.workspace_dir, task["task_id"]) if task else None
                    return self._send_json(
                        HTTPStatus.OK,
                        collect_diff(state.project_dir, approved_files=files, undone_dir=undone),
                    )

                if path == "/api/memory":
                    q = qs.get("q", [""])[0]
                    hits = state.memory.search(str(state.project_dir), q, limit=12) if q else []
                    return self._send_json(
                        HTTPStatus.OK,
                        {"standing": state.keeper.items(), "hits": hits, "model": model_status()},
                    )

                if path == "/api/audit":
                    try:
                        verified = state.audit.verify()
                    except Exception as exc:
                        verified = {"ok": False, "error": str(exc), "entries": 0, "head_sha256": ""}
                    return self._send_json(
                        HTTPStatus.OK,
                        {"verified": verified, "entries": state.audit.tail(60)},
                    )

                if path == "/api/drafts":
                    return self._send_json(
                        HTTPStatus.OK,
                        {"pin": state.drafts.get_pin(), "drafts": state.drafts.list_drafts()},
                    )

                if path == "/api/mcp":
                    return self._send_json(
                        HTTPStatus.OK,
                        {
                            "tools": state.mcp.TOOLS,
                            "routes": state.mcp.routes,
                            "pipelines": state.mcp.pipelines,
                            "drafted_pipelines": state.mcp.drafted_pipelines,
                            "misses": state.mcp.misses[-30:],
                            "events": state.read_mcp_events(40),
                        },
                    )

                if path == "/api/catalogs":
                    return self._send_json(HTTPStatus.OK, {"catalogs": list(CATALOGS.keys())})

                if path == "/events":
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    q_sub = state.bus.subscribe()
                    try:
                        hello = f"event: hello\ndata: {json.dumps({'version': __version__, 'protocol': PROTOCOL_VERSION})}\n\n"
                        self.wfile.write(hello.encode("utf-8"))
                        snap = redact_object(state.build_status())
                        self.wfile.write(f"event: state\ndata: {json.dumps(snap, separators=(',', ':'))}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        while True:
                            try:
                                frame = q_sub.get(timeout=15.0)
                                self.wfile.write(frame.encode("utf-8"))
                            except queue.Empty:
                                self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        pass
                    finally:
                        state.bus.unsubscribe(q_sub)
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})

            def do_POST(self) -> None:
                if not self._check_origin():
                    return self._send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-origin request refused."})
                if not self._check_auth():
                    return self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Missing or invalid X-Enforcer-Token."})

                parsed = urlparse(self.path)
                path = parsed.path
                try:
                    body = self._read_json()
                except Exception as exc:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"})

                try:
                    if path == "/api/prompt":
                        result = run_operator_prompt(
                            str(body.get("text") or ""),
                            project=state.project_dir,
                            workspace=state.workspace_dir,
                            runs=state.runs,
                            runner=state.runner,
                            sync=False,
                            selected_task=body.get("selected_task"),
                            max_rounds=int(body.get("max_rounds") or 8),
                            planner=str(body.get("planner") or ""),
                            planner_model=str(body.get("planner_model") or ""),
                            worker=str(body.get("worker") or ""),
                            worker_model=str(body.get("worker_model") or ""),
                            gate_required=bool(body.get("gate_required")),
                        )
                        action = result["action"]
                        if action == "gui":
                            url = f"http://{daemon.host}:{daemon.port}/"
                            webbrowser.open(url)
                            return self._send_json(
                                HTTPStatus.OK,
                                {"action": "gui", "url": url, "message": f"Browser Cockpit open at {url}"},
                            )
                        if action == "theme":
                            return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Theme applies in the TUI (F6 or /theme)."})
                        if action in ("remember", "model"):
                            message = apply_chrome(
                                result["command"],
                                workspace=state.workspace_dir,
                                project=state.project_dir,
                                keeper=state.keeper,
                                memory=state.memory,
                                audit=state.audit,
                            )
                            state.bus.publish("memory" if action == "remember" else "models", {"message": message})
                            return self._send_json(HTTPStatus.OK, {"action": action, "message": message})
                        state.audit.append("operator", f"prompt.{action}", {"task_id": result.get("task_id", "")})
                        state.bus.publish("task", {"task_id": result.get("task_id", ""), "action": action})
                        state.bus.publish("state", {"task_id": result.get("task_id", "")})
                        waiting = action == "new" and not result.get("mode")
                        message = "Planning. Approve the plan before anything is built." if waiting else f"{action} started."
                        return self._send_json(
                            HTTPStatus.ACCEPTED,
                            {"action": action, "task_id": result.get("task_id", ""), "message": message},
                        )

                    if path == "/api/tasks":
                        prefs = load_model_prefs(state.workspace_dir)
                        task = state.runs.create_task(
                            project=str(state.project_dir),
                            request=str(body.get("request") or ""),
                            mode=str(body.get("mode") or ""),
                            planner=str(body.get("planner") or prefs["planner"]),
                            planner_model=str(body.get("planner_model") if body.get("planner_model") is not None else prefs["planner_model"]),
                            worker=str(body.get("worker") or prefs["worker"]),
                            worker_model=str(body.get("worker_model") if body.get("worker_model") is not None else prefs["worker_model"]),
                            check_cmd=str(body.get("check_cmd") or ""),
                            max_rounds=int(body.get("max_rounds") or 8),
                            gate_required=bool(body.get("gate_required")),
                        )
                        state.audit.append("operator", "task.create", {"task_id": task["task_id"], "mode": task["mode"]})
                        state.bus.publish("task", task)
                        state.bus.publish("state", {"task_id": task["task_id"]})
                        state.scheduler.notify()
                        if body.get("start", True):
                            state.start_task(task)
                        return self._send_json(HTTPStatus.CREATED, {"task": task})

                    task_action = re.fullmatch(
                        r"/api/tasks/([\w-]+)/(plan|revise|approve|drive|stop|discuss|steer|check|allow-program|gate-prepare|gate-attach|mode)",
                        path,
                    )
                    if task_action:
                        task_id, action = task_action.group(1), task_action.group(2)
                        current = state.runs.get(task_id)
                        if action == "approve" and current["phase"] != "Plan ready":
                            return self._send_json(
                                HTTPStatus.CONFLICT,
                                {"error": f"Only a ready plan can be approved (phase is '{current['phase']}')."},
                            )
                        state.audit.append("operator", f"task.{action}", {"task_id": task_id})
                        if action == "stop":
                            state.runner.stop(task_id)
                            state.bus.publish("task.event", {"task_id": task_id, "message": "Stop requested by the operator."})
                            return self._send_json(HTTPStatus.OK, {"stopping": task_id})
                        if action == "mode":
                            updated = state.runs.set_mode(
                                task_id,
                                str(body.get("mode") or ""),
                                max_rounds=(int(body["max_rounds"]) if body.get("max_rounds") else None),
                            )
                            state.bus.publish("state", {"task_id": task_id})
                            return self._send_json(HTTPStatus.OK, {"task": updated})
                        if action == "gate-attach":
                            ok = state.runner.attach_gate(
                                task_id,
                                str(body.get("authority") or ""),
                                str(body.get("pin") or ""),
                                manual=bool(body.get("manual", True)),
                            )
                            return self._send_json(HTTPStatus.OK, {"attached": ok, "task_id": task_id})
                        if action in ("plan", "revise"):
                            state.runner.background(task_id, state.runner.plan, str(body.get("note") or ""))
                        elif action == "approve":
                            state.runner.background(task_id, state.runner.approve)
                        elif action == "discuss":
                            state.runner.background(task_id, state.runner.discuss, str(body.get("question") or body.get("note") or ""))
                        elif action == "steer":
                            state.runner.background(task_id, state.runner.steer, str(body.get("note") or ""))
                        elif action == "check":
                            chk = body.get("check_cmd")
                            state.runner.background(task_id, state.runner.recheck, str(chk) if chk is not None else None)
                        elif action == "allow-program":
                            state.runner.background(task_id, state.runner.allow_program, str(body.get("program") or ""))
                        elif action == "gate-prepare":
                            state.runner.background(task_id, state.runner.prepare_gate)
                        else:
                            state.runner.background(task_id, state.runner.drive)
                        return self._send_json(HTTPStatus.ACCEPTED, {"started": action, "task_id": task_id})

                    if path == "/api/models":
                        updated = save_model_prefs(state.workspace_dir, body)
                        state.audit.append("operator", "models.update", updated)
                        state.bus.publish("models", updated)
                        return self._send_json(HTTPStatus.OK, {"prefs": updated})

                    if path == "/api/memory/remember":
                        text = str(body.get("text") or "").strip()
                        kind = str(body.get("kind") or "instruction")
                        stored = state.keeper.admit(text, {"acted": True, "selected_option": kind})
                        did = state.memory.put(
                            project=str(state.project_dir),
                            kind=kind,
                            title=text[:80],
                            body=text,
                            operator_confirmed=True,
                        )
                        state.audit.append("operator", "memory.remember", {"doc_id": did, "kind": kind})
                        state.bus.publish("memory", {"doc_id": did, "kind": kind})
                        return self._send_json(HTTPStatus.OK, {"stored": stored, "doc_id": did})

                    if path == "/api/memory/forget":
                        target = str(body.get("target") or "hybrid")
                        item_id = str(body.get("id") or "")
                        removed = False
                        if target == "standing":
                            with state.keeper._connect() as conn:
                                cur = conn.execute("DELETE FROM standing_notes WHERE id = ?", (int(item_id),))
                                removed = cur.rowcount > 0
                        else:
                            removed = state.memory.forget(item_id)
                        state.audit.append("operator", "memory.forget", {"target": target, "id": item_id, "removed": removed})
                        state.bus.publish("memory", {"removed": removed})
                        return self._send_json(HTTPStatus.OK, {"removed": removed})

                    if path == "/api/drafts":
                        d = state.drafts.save(
                            kind=str(body.get("kind") or "law"),
                            key=str(body.get("key") or "unnamed"),
                            base_pin=str(body.get("base_pin") or state.drafts.get_pin() or "0" * 64),
                            before=body.get("before") or {},
                            after=body.get("after") or {},
                            author=str(body.get("author") or "operator"),
                        )
                        state.audit.append("operator", "draft.save", {"draft_id": d["draft_id"], "kind": d["kind"]})
                        state.bus.publish("drafts", {"draft_id": d["draft_id"]})
                        return self._send_json(HTTPStatus.CREATED, {"draft": d})

                    m_drev = re.fullmatch(r"/api/drafts/([\w-]+)/(preview|review)", path)
                    if m_drev:
                        did, op = m_drev.group(1), m_drev.group(2)
                        base = str(body.get("base") or state.drafts.get_pin() or state.drafts.get(did)["base_pin"])
                        if op == "preview":
                            return self._send_json(HTTPStatus.OK, state.drafts.preview(did, expected_base=base))
                        res = state.drafts.review(
                            did,
                            expected_base=base,
                            operator_override=bool(body.get("override")),
                            auto_seal_switch=bool(body.get("auto_seal_switch")),
                        )
                        state.audit.append("operator", "draft.review", {"draft_id": did, "status": res["status"]})
                        state.bus.publish("drafts", {"draft_id": did, "status": res["status"]})
                        return self._send_json(HTTPStatus.OK, {"draft": res})

                    if path == "/api/mcp/probe":
                        if body.get("pipeline_id"):
                            res = state.mcp.run_pipeline(str(body["pipeline_id"]), body.get("payload") or {})
                        else:
                            res = state.mcp.call(str(body.get("intent") or ""), body.get("payload") or {})
                        state.audit.append("operator", "mcp.probe", {"ok": bool(res.get("ok"))})
                        return self._send_json(HTTPStatus.OK, {"result": res})

                    if path == "/api/decision":
                        cat = str(body.get("catalog") or "stuck")
                        sit = body.get("situation") or {}
                        scores = body.get("scores") or {}
                        cfg = body.get("config") or {}
                        cpu_meta = None
                        if body.get("live_cpu"):
                            opts = [o["id"] for o in CATALOGS.get(cat, [])]
                            if cat == "lane":
                                opts = [
                                    (x["id"] if isinstance(x, dict) else str(x))
                                    for x in (sit.get("lanes") or [])
                                ]
                            if opts:
                                prompt_text = str(sit.get("text") or json.dumps(sit))
                                cpu_meta = cpu_distribution(prompt_text, opts)
                                import math

                                scores = {k: math.log(max(float(v), 1e-9)) for k, v in cpu_meta["probabilities"].items()}
                        res = consult(cat, situation=sit, scores=scores, config=cfg)
                        if cpu_meta:
                            res["cpu_probabilities"] = cpu_meta["probabilities"]
                            res["latency_s"] = cpu_meta["latency_s"]
                            res["engine"] = cpu_meta["engine"]
                        state.audit.append("consultant", "decision", {"catalog": cat, "option": res.get("selected_option")})
                        return self._send_json(HTTPStatus.OK, {"decision": res})

                    if path == "/api/login":
                        cli = str(body.get("provider") or "")
                        return self._send_json(HTTPStatus.OK, accounts_login(cli))

                    if path == "/api/browser":
                        url = f"http://{daemon.host}:{daemon.port}/"
                        return self._send_json(HTTPStatus.ACCEPTED, {"url": url, "opened": bool(webbrowser.open(url))})

                    if path == "/api/shutdown":
                        state.audit.append("operator", "daemon.shutdown", {})
                        self._send_json(HTTPStatus.OK, {"stopping": True})
                        threading.Thread(target=daemon.stop, daemon=True).start()
                        return

                    return self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown POST route: {path}"})
                except Exception as exc:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        return Handler

    def start(self) -> dict[str, Any]:
        self.stopped.clear()
        self._httpd = _QuietThreadingHTTPServer((self.host, self.port), self._make_handler())
        actual_port = int(self._httpd.server_address[1])
        self.port = actual_port
        self.state.scheduler.start()
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="enforcer-http", daemon=True)
        self._thread.start()

        info = {
            "url": f"http://{self.host}:{actual_port}",
            "host": self.host,
            "port": actual_port,
            "pid": os.getpid(),
            "token": self.state.token,
            "project": str(self.state.project_dir),
            "workspace": str(self.state.workspace_dir),
            "version": __version__,
        }
        meta_path = self.state.workspace_dir / "daemon.json"
        if launch_id := os.environ.pop("EHAR_DAEMON_LAUNCH_ID", ""):
            info["launch_id"] = launch_id
        meta_path.write_text(json.dumps(info, indent=2), encoding="utf-8")
        return info

    def stop(self) -> None:
        self.state.scheduler.stop()
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        meta_path = self.state.workspace_dir / "daemon.json"
        try:
            if json.loads(meta_path.read_text(encoding="utf-8")).get("token") == self.state.token:
                meta_path.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
        finally:
            self.stopped.set()
