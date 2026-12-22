"""Thread-safe authenticated loopback HTTP + SSE client for Enforcer Harness."""

from __future__ import annotations

import http.client
import json
import threading
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class CockpitClient:
    """Connects TUI, Inline CLI, or scripts to the single loopback EnforcerDaemon."""

    def __init__(self, origin: str, token: str = ""):
        self.origin = origin.rstrip("/")
        self.token = token
        parsed = urlsplit(self.origin)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 8765
        self._opener = build_opener(ProxyHandler({}))
        self._sse_stop = threading.Event()
        self._sse_thread: threading.Thread | None = None
        self._sse_conn: http.client.HTTPConnection | None = None
        self._sse_lock = threading.Lock()

    def get(self, path: str, params: dict[str, Any] | None = None, timeout: float = 30.0) -> dict[str, Any]:
        qs = urlencode({k: v for k, v in (params or {}).items() if v is not None and v != ""})
        url = f"{self.origin}{path}" + (f"?{qs}" if qs else "")
        req = Request(url, headers={"Host": f"{self.host}:{self.port}"})
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            try:
                err = json.loads(exc.read().decode("utf-8")).get("error") or str(exc)
            except Exception:
                err = str(exc)
            raise RuntimeError(err) from exc
        except URLError as exc:
            raise RuntimeError(f"Daemon unreachable: {exc.reason}") from exc

    def post(self, path: str, body: dict[str, Any] | None = None, timeout: float = 120.0) -> dict[str, Any]:
        url = f"{self.origin}{path}"
        headers = {
            "Host": f"{self.host}:{self.port}",
            "Origin": self.origin,
            "Content-Type": "application/json",
        }
        if self.token:
            headers["X-Enforcer-Token"] = self.token
        req = Request(
            url,
            data=json.dumps(body or {}).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            try:
                err = json.loads(exc.read().decode("utf-8")).get("error") or str(exc)
            except Exception:
                err = str(exc)
            raise RuntimeError(err) from exc
        except URLError as exc:
            raise RuntimeError(f"Daemon unreachable: {exc.reason}") from exc

    # ---- GET helpers -------------------------------------------------------------------------

    def health(self) -> dict[str, Any]:
        return self.get("/api/health", timeout=2.0)

    def status(self, task_id: str | None = None) -> dict[str, Any]:
        return self.get("/api/status", {"id": task_id} if task_id else None)

    def get_task(self, task_id: str) -> dict[str, Any]:
        return self.get(f"/api/tasks/{task_id}")

    def get_turn(self, task_id: str, seq: int) -> dict[str, Any]:
        return self.get(f"/api/tasks/{task_id}/turns/{seq}")

    def diff(self, task_id: str | None = None) -> dict[str, Any]:
        return self.get("/api/diff", {"id": task_id} if task_id else None)

    def teeth(self) -> dict[str, Any]:
        return self.get("/api/teeth")

    def accounts(self, fresh: bool = False) -> dict[str, Any]:
        return self.get("/api/accounts", {"fresh": "1"} if fresh else None)

    def models(self, discover: bool = False) -> dict[str, Any]:
        return self.get("/api/models", {"discover": "1"} if discover else None)

    def memory(self, query: str = "") -> dict[str, Any]:
        return self.get("/api/memory", {"q": query} if query else None)

    def audit(self) -> dict[str, Any]:
        return self.get("/api/audit")

    def drafts(self) -> dict[str, Any]:
        return self.get("/api/drafts")

    def mcp(self) -> dict[str, Any]:
        return self.get("/api/mcp")

    def catalogs(self) -> dict[str, Any]:
        return self.get("/api/catalogs")

    # ---- POST helpers ------------------------------------------------------------------------

    def post_prompt(self, text: str, **overrides: Any) -> dict[str, Any]:
        return self.post("/api/prompt", {"text": text, **overrides})

    def create_task(self, **payload: Any) -> dict[str, Any]:
        return self.post("/api/tasks", payload)

    def task_action(self, task_id: str, action: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.post(f"/api/tasks/{task_id}/{action}", body or {})

    def set_models(self, patch: dict[str, str]) -> dict[str, Any]:
        return self.post("/api/models", patch)

    def remember(self, text: str, kind: str = "instruction") -> dict[str, Any]:
        return self.post("/api/memory/remember", {"text": text, "kind": kind})

    def forget_memory(self, target: str, item_id: str) -> dict[str, Any]:
        return self.post("/api/memory/forget", {"target": target, "id": item_id})

    def draft_save(self, *, kind: str, key: str, base_pin: str, before: dict, after: dict, author: str = "operator") -> dict[str, Any]:
        return self.post("/api/drafts", {"kind": kind, "key": key, "base_pin": base_pin, "before": before, "after": after, "author": author})

    def draft_preview(self, draft_id: str, expected_base: str) -> dict[str, Any]:
        return self.post(f"/api/drafts/{draft_id}/preview", {"base": expected_base})

    def draft_review(self, draft_id: str, expected_base: str, *, operator_override: bool = False) -> dict[str, Any]:
        return self.post(f"/api/drafts/{draft_id}/review", {"base": expected_base, "override": operator_override})

    def mcp_probe(self, *, intent: str = "", pipeline_id: str = "", payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.post("/api/mcp/probe", {"intent": intent, "pipeline_id": pipeline_id, "payload": payload or {}})

    def probe_decision(
        self,
        catalog: str,
        *,
        situation: dict[str, Any] | None = None,
        scores: dict[str, float] | None = None,
        config: dict[str, Any] | None = None,
        live_cpu: bool = False,
    ) -> dict[str, Any]:
        return self.post(
            "/api/decision",
            {
                "catalog": catalog,
                "situation": situation or {},
                "scores": scores or {},
                "config": config or {},
                "live_cpu": live_cpu,
            },
        )

    def login(self, provider: str) -> dict[str, Any]:
        return self.post("/api/login", {"provider": provider})

    def open_browser(self) -> dict[str, Any]:
        return self.post("/api/browser", {})

    def shutdown(self) -> dict[str, Any]:
        return self.post("/api/shutdown", {}, timeout=5.0)

    # ---- SSE Stream --------------------------------------------------------------------------

    def stop_sse(self) -> None:
        self._sse_stop.set()
        with self._sse_lock:
            conn = self._sse_conn
            self._sse_conn = None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        thread = self._sse_thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        self._sse_thread = None

    def start_sse(
        self,
        on_event: Callable[[str, dict[str, Any]], None],
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.stop_sse()
        self._sse_stop = threading.Event()
        stop_ev = self._sse_stop

        def worker() -> None:
            while not stop_ev.is_set():
                conn: http.client.HTTPConnection | None = None
                try:
                    conn = http.client.HTTPConnection(self.host, self.port, timeout=25)
                    with self._sse_lock:
                        if stop_ev.is_set():
                            conn.close()
                            return
                        self._sse_conn = conn
                    conn.request(
                        "GET",
                        "/events",
                        headers={"Host": f"{self.host}:{self.port}", "Accept": "text/event-stream"},
                    )
                    resp = conn.getresponse()
                    if resp.status != 200:
                        raise RuntimeError(f"SSE HTTP {resp.status}")
                    event_name = "message"
                    data_lines: list[str] = []
                    while not stop_ev.is_set():
                        raw = resp.fp.readline()
                        if not raw:
                            break
                        line = raw.decode("utf-8", "replace").rstrip("\r\n")
                        if not line:
                            if data_lines:
                                payload_str = "\n".join(data_lines)
                                data_lines.clear()
                                try:
                                    parsed = json.loads(payload_str)
                                    on_event(event_name, parsed if isinstance(parsed, dict) else {"value": parsed})
                                except ValueError:
                                    pass
                            event_name = "message"
                            continue
                        if line.startswith(":"):
                            continue
                        if line.startswith("event:"):
                            event_name = line[6:].strip()
                        elif line.startswith("data:"):
                            data_lines.append(line[5:].lstrip())
                except Exception as exc:
                    if not stop_ev.is_set() and on_error:
                        on_error(str(exc))
                    stop_ev.wait(0.8)
                finally:
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass
                    with self._sse_lock:
                        if self._sse_conn is conn:
                            self._sse_conn = None

        self._sse_thread = threading.Thread(target=worker, daemon=True, name="ehar-sse")
        self._sse_thread.start()
