"""Local CPU Jev Decision Model readout (`Qwen3-4B-Instruct-2507` Q4_K_M via warm `llama-server.exe`).

Reuses cached llama.cpp and GGUF weights from `EHAR_DECISION_WEIGHTS` or `~/.cache/eh/`.
Thread-safe singleton server stays warm for 90s of inactivity, then shuts down cleanly.
"""

from __future__ import annotations

import atexit
import json
import math
import os
import secrets
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CONTEXT_SIZE = 16384
IDLE_SECONDS = 90.0
DEFAULT_WEIGHTS_NAME = "qwen3-4b-instruct-2507-q4.gguf"


def find_weights() -> Path | None:
    env_w = os.environ.get("EHAR_DECISION_WEIGHTS")
    if env_w and Path(env_w).is_file():
        return Path(env_w)
    cache = Path.home() / ".cache" / "eh" / DEFAULT_WEIGHTS_NAME
    if cache.is_file() and cache.stat().st_size > 1_000_000:
        return cache
    return None


def find_llama_server() -> Path | None:
    env_s = os.environ.get("EHAR_LLAMA_SERVER")
    if env_s and Path(env_s).is_file():
        return Path(env_s)
    cache_dir = Path.home() / ".cache" / "eh"
    if cache_dir.is_dir():
        for candidate in sorted(cache_dir.glob("llama-*/llama-server.exe"), reverse=True):
            if candidate.is_file():
                return candidate
    return None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _WarmLlamaServer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None
        self._port = 0
        self._api_key = ""
        self._timer: threading.Timer | None = None
        atexit.register(self.stop)

    def _schedule_idle(self) -> None:
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(IDLE_SECONDS, self.stop)
        self._timer.daemon = True
        self._timer.start()

    def stop(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=3)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            self._proc = None

    def _post(self, path: str, payload: dict[str, Any], timeout: float = 60.0) -> dict[str, Any]:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self._port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def ensure_ready(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._schedule_idle()
            return
        server_bin = find_llama_server()
        weights = find_weights()
        if not server_bin or not weights:
            raise RuntimeError("Local CPU decision model binary or GGUF weights not found.")
        self._port = _free_port()
        self._api_key = secrets.token_urlsafe(24)
        threads = min(16, max(4, (os.cpu_count() or 8) // 2))
        cmd = [
            str(server_bin),
            "-m", str(weights),
            "--host", "127.0.0.1",
            "--port", str(self._port),
            "--api-key", self._api_key,
            "-c", str(CONTEXT_SIZE),
            "--parallel", "1",
            "-t", str(threads),
            "--no-warmup",
        ]
        kwargs: dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        self._proc = subprocess.Popen(cmd, **kwargs)
        deadline = time.time() + 30.0
        while time.time() < deadline:
            if self._proc.poll() is not None:
                raise RuntimeError("llama-server exited prematurely during startup.")
            try:
                self._post("/tokenize", {"content": "A"}, timeout=2.0)
                self._schedule_idle()
                return
            except Exception:
                time.sleep(0.25)
        self.stop()
        raise RuntimeError("llama-server did not become ready within 30 seconds.")

    def distribution(self, situation: str, options: list[str]) -> dict[str, Any]:
        if not (1 <= len(options) <= 26):
            raise ValueError("options must have between 1 and 26 items.")
        t0 = time.perf_counter()
        with self._lock:
            self.ensure_ready()
            labels = [chr(ord("A") + i) for i in range(len(options))]
            token_ids: dict[str, int] = {}
            for lbl in labels:
                toks = self._post("/tokenize", {"content": lbl, "add_special": False}).get("tokens") or []
                if len(toks) != 1:
                    raise ValueError(f"Label '{lbl}' did not tokenize to a single token.")
                token_ids[lbl] = int(toks[0])

            lines = [f"{lbl}. {opt}" for lbl, opt in zip(labels, options)]
            prompt = (
                "<|im_start|>system\nYou are a categorical decision consultant. Reply with a single option letter.<|im_end|>\n"
                f"<|im_start|>user\n{situation}\n\n" + "\n".join(lines) + "\n\nReply with the letter.<|im_end|>\n"
                "<|im_start|>assistant\nAnswer: "
            )
            logit_bias = [[tid, 50.0] for tid in token_ids.values()]
            comp = self._post(
                "/completion",
                {
                    "prompt": prompt,
                    "n_predict": 1,
                    "temperature": 1.0,
                    "top_k": 0,
                    "top_p": 1.0,
                    "min_p": 0.0,
                    "repeat_penalty": 1.0,
                    "n_probs": len(options),
                    "post_sampling_probs": True,
                    "logit_bias": logit_bias,
                },
            )
            self._schedule_idle()

        probs_raw: dict[int, float] = {}
        for item in (comp.get("completion_probabilities") or [{}])[0].get("top_probs") or []:
            tid = item.get("id")
            p = float(item.get("prob", 0.0))
            if tid is not None and math.isfinite(p) and p > 0:
                probs_raw[int(tid)] = p

        mapped: dict[str, float] = {}
        total = 0.0
        for lbl, opt in zip(labels, options):
            p = probs_raw.get(token_ids[lbl], 1e-9)
            mapped[opt] = p
            total += p
        if total <= 0:
            raise RuntimeError("Decision model returned non-positive probability mass.")
        normalized = {opt: p / total for opt, p in mapped.items()}
        return {
            "probabilities": normalized,
            "latency_s": round(time.perf_counter() - t0, 3),
            "engine": "llama.cpp · Qwen3-4B-Instruct-2507",
        }


_SERVER = _WarmLlamaServer()


def distribution(situation: str, options: list[str]) -> dict[str, Any]:
    return _SERVER.distribution(situation, options)


def status() -> dict[str, Any]:
    w = find_weights()
    s = find_llama_server()
    return {
        "available": bool(w and s),
        "weights": str(w) if w else "",
        "server": str(s) if s else "",
        "engine": "llama.cpp · Qwen3-4B-Instruct-2507",
    }
