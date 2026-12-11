"""Loopback HTTP & Server-Sent Events (SSE) client for Enforcer Harness cockpit."""
from __future__ import annotations

import http.client
import json
import threading
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class CockpitClient:
    """Thread-safe client for the local cockpit HTTP API + live SSE /events stream."""

    def __init__(self, origin: str, run: str = "intact"):
        self.origin = origin.rstrip("/")
        self.run = run
        parsed = urlsplit(self.origin)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 8765
        self._opener = build_opener(ProxyHandler({}))
        self._sse_stop = threading.Event()
        self._sse_thread: threading.Thread | None = None
        self._sse_conn: http.client.HTTPConnection | None = None
        self._sse_lock = threading.Lock()

    def get(self, path: str, params: dict | None = None, timeout: float = 30.0) -> dict:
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
            raise RuntimeError(f"Cockpit unreachable: {exc.reason}") from exc

    def post(self, path: str, body: dict, params: dict | None = None, timeout: float = 120.0) -> dict:
        qs = urlencode({k: v for k, v in (params or {}).items() if v is not None and v != ""})
        url = f"{self.origin}{path}" + (f"?{qs}" if qs else "")
        data = json.dumps(body).encode("utf-8")
        req = Request(
            url,
            data=data,
            method="POST",
            headers={
                "Host": f"{self.host}:{self.port}",
                "Origin": self.origin,
                "Content-Type": "application/json",
            },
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
            raise RuntimeError(f"Cockpit unreachable: {exc.reason}") from exc

    def get_project(self, task_id: str | None = None, *, rules: bool = False) -> dict:
        params = {}
        if task_id:
            params["id"] = task_id
        if rules:
            params["rules"] = "1"
        return self.get("/project", params)

    def post_project(self, payload: dict) -> dict:
        return self.post("/project", payload)

    def get_diff(self, task_id: str | None = None) -> dict:
        return self.get("/diff", {"id": task_id} if task_id else None)

    def get_inside(self, task_id: str | None = None) -> dict:
        return self.get("/inside", {"id": task_id} if task_id else None)

    def get_accounts(self, fresh: bool = False) -> dict:
        return self.get("/accounts", {"fresh": "1"} if fresh else None)

    def post_login(self, provider: str) -> dict:
        return self.post("/login", {"provider": provider})

    def get_memory(self, query: str = "") -> dict:
        return self.get("/memory", {"q": query} if query else None)

    def post_memory(self, payload: dict) -> dict:
        return self.post("/memory", payload)

    def get_round(self, task_id: str, round_num: int) -> dict:
        return self.get("/round", {"id": task_id, "round": str(round_num)})

    def get_turn(self, task_id: str, seq: int) -> dict:
        return self.get("/turn", {"id": task_id, "seq": str(seq)})

    def get_api(self, run: str | None = None) -> dict:
        return self.get("/api", {"run": run or self.run})

    def post_action(self, action: str, data: dict | None = None, run: str | None = None) -> dict:
        return self.post("/action", {"action": action, **(data or {})}, {"run": run or self.run})

    def open_browser(self) -> dict:
        return self.post("/browser", {})

    def shutdown_daemon(self) -> dict:
        return self.post("/shutdown", {})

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
        task_id: str | None,
        on_state: Callable[[dict], None],
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        """Start (or restart) a background SSE listener pushing live snapshots."""
        self.stop_sse()
        self._sse_stop = threading.Event()
        stop_ev = self._sse_stop
        query = urlencode({k: v for k, v in (("id", task_id), ("rules", "1")) if v})
        target = f"/events?{query}" if query else "/events"

        def worker() -> None:
            while not stop_ev.is_set():
                conn: http.client.HTTPConnection | None = None
                try:
                    conn = http.client.HTTPConnection(self.host, self.port, timeout=15)
                    with self._sse_lock:
                        if stop_ev.is_set():
                            conn.close()
                            return
                        self._sse_conn = conn
                    conn.request("GET", target, headers={"Host": f"{self.host}:{self.port}", "Accept": "text/event-stream"})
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
                                payload = "\n".join(data_lines)
                                data_lines.clear()
                                if event_name == "state":
                                    try:
                                        on_state(json.loads(payload))
                                    except ValueError:
                                        pass
                                elif event_name == "error" and on_error:
                                    try:
                                        on_error(json.loads(payload).get("error", payload))
                                    except ValueError:
                                        on_error(payload)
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

        self._sse_thread = threading.Thread(target=worker, daemon=True, name="eh-sse")
        self._sse_thread.start()
