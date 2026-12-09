"""One frozen forward pass on this CPU. No number is invented if the weights are absent."""

from __future__ import annotations

import atexit
import json
import math
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from urllib.error import URLError

MODEL_FILE = "qwen3-4b-instruct-2507-q4.gguf"
MODEL_LABEL = "Qwen3-4B-Instruct-2507"
URL = "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
RUNTIME = Path(__file__).resolve().parents[2] / "runtime"
WEIGHTS = Path(os.environ["EHAR_DECISION_WEIGHTS"]) if os.environ.get("EHAR_DECISION_WEIGHTS") else (
    RUNTIME / "models" / MODEL_FILE if (RUNTIME / "models" / MODEL_FILE).is_file()
    else Path.home() / ".cache" / "eh" / MODEL_FILE
)
LLAMA_CLI = (
    RUNTIME / "llama/llama-cli.exe" if (RUNTIME / "llama/llama-cli.exe").is_file()
    else Path.home() / ".cache" / "eh" / "llama-b12977" / "llama-cli.exe"
)
OPTIONS = ("draft-stop", "wait", "schedule", "hold")
CONTEXT_SIZE = 16384
IDLE_SECONDS = 90.0


def _threads() -> int:
    return min(16, max(4, (os.cpu_count() or 8) // 2))


def ready() -> bool:
    """True when llama-server and the configured decision model weights are both present."""
    return LLAMA_CLI.with_name("llama-server.exe").is_file() and WEIGHTS.is_file()


class _Server:
    """Thread-safe warm llama-server handle that shuts itself down after IDLE_SECONDS or on process exit."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._port = 0
        self._key = ""
        self._loaded: tuple[str, str] | None = None
        self._needs_think_close = False
        self._timer: threading.Timer | None = None
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _stop_unlocked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        proc = self._proc
        self._proc = None
        self._loaded = None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    def close(self) -> None:
        with self._lock:
            self._stop_unlocked()

    def _arm_idle_unlocked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        timer = threading.Timer(IDLE_SECONDS, self.close)
        timer.daemon = True
        timer.start()
        self._timer = timer

    def _post_unlocked(self, path: str, payload: dict, timeout: int = 60) -> dict:
        request = urllib.request.Request(
            f"http://127.0.0.1:{self._port}/{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + self._key},
        )
        with self._opener.open(request, timeout=timeout) as response:
            return json.load(response)

    def _ensure_unlocked(self) -> None:
        server = LLAMA_CLI.with_name("llama-server.exe")
        if not server.is_file() or not WEIGHTS.is_file():
            raise ValueError("The CPU readout requires the bundled llama-server and Qwen weights.")
        wanted = (str(server), str(WEIGHTS))
        if self._proc is not None and self._proc.poll() is None and self._loaded == wanted:
            return
        self._stop_unlocked()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        key = secrets.token_urlsafe(24)
        started = time.monotonic()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            [
                str(server),
                "--host", "127.0.0.1",
                "--port", str(port),
                "--api-key", key,
                "-m", str(WEIGHTS),
                "-c", str(CONTEXT_SIZE),
                "--parallel", "1",
                "-t", str(_threads()),
                "--no-warmup",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        self._proc, self._port, self._key, self._loaded = proc, port, key, wanted
        try:
            while True:
                try:
                    self._post_unlocked("tokenize", {"content": "A", "add_special": False}, timeout=15)
                    break
                except URLError:
                    if proc.poll() is not None or time.monotonic() - started > 60:
                        raise RuntimeError("The local CPU engine could not load the model.")
                    time.sleep(0.15)
            probe_tpl = self._post_unlocked(
                "apply-template", {"messages": [{"role": "user", "content": "Say OK."}]}, timeout=15
            )["prompt"]
            probe = self._post_unlocked(
                "completion", {"prompt": probe_tpl, "n_predict": 4, "temperature": 0}, timeout=30
            )
            self._needs_think_close = "<think>" in probe.get("content", "")
        except Exception:
            self._stop_unlocked()
            raise

    def distribution(self, situation: str, options) -> dict:
        if not options or len(options) > 26:
            raise ValueError("The readout requires between one and 26 available choices.")
        with self._lock:
            start = time.monotonic()
            self._ensure_unlocked()
            try:
                ids, choices = [], []
                for index, option in enumerate(options):
                    label = chr(ord("A") + index)
                    tokens = self._post_unlocked(
                        "tokenize", {"content": label, "add_special": False}, timeout=15
                    )["tokens"]
                    if len(tokens) != 1:
                        raise ValueError("Each configured option label must be a single token.")
                    ids.extend(tokens)
                    choices.append(f"{label}. {option}")
                user_text = situation + "\n" + "\n".join(choices) + "\nReply with only the letter."
                prompt = self._post_unlocked(
                    "apply-template", {"messages": [{"role": "user", "content": user_text}]}, timeout=15
                )["prompt"]
                if self._needs_think_close and "</think>" not in prompt:
                    prompt += "<think>\n\n</think>\n\n"
                # Equal boosts preserve the odds between labels and put all labels in the returned top-k.
                output = self._post_unlocked(
                    "completion",
                    dict(
                        prompt=prompt,
                        n_predict=1,
                        n_probs=len(ids),
                        temperature=1,
                        top_k=0,
                        top_p=1,
                        min_p=0,
                        repeat_penalty=1,
                        post_sampling_probs=True,
                        logit_bias=[[token, 50] for token in ids],
                    ),
                    timeout=90,
                )
            except Exception:
                self._stop_unlocked()
                raise
            self._arm_idle_unlocked()
            top = {row["id"]: row["prob"] for row in output["completion_probabilities"][0]["top_probs"]}
            if not all(token in top and math.isfinite(top[token]) and top[token] > 0 for token in ids):
                raise ValueError("The model did not return a score for every active option.")
            total = sum(top[token] for token in ids)
            return dict(
                probabilities={option: top[token] / total for option, token in zip(options, ids)},
                latency_s=round(time.monotonic() - start, 3),
                engine=f"llama.cpp · {MODEL_LABEL}",
            )


_SERVER = _Server()
atexit.register(_SERVER.close)


def close_server() -> None:
    """Stop the warm llama-server process if it is running."""
    _SERVER.close()


def distribution(situation, options):
    """Measure one next-token distribution, conditioned on the active option labels."""
    return _SERVER.distribution(situation, options)


def ensure_weights() -> Path:
    if WEIGHTS.is_file() and WEIGHTS.stat().st_size > 1_000_000:
        return WEIGHTS
    WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    temporary = WEIGHTS.with_suffix(".part")
    urllib.request.urlretrieve(URL, temporary)
    temporary.replace(WEIGHTS)
    return WEIGHTS


def _option(text: str, prompt: str) -> str:
    body = text.split(prompt, 1)[1] if prompt in text else text
    option = next((name for name in OPTIONS if name in body), None)
    if option is None:
        raise RuntimeError(f"frozen readout did not return a catalog id: {body!r}")
    return option


def binding_usable() -> bool:
    """The pip wheel's CPU dll raises WinError 0xc000001d on this Zen 2."""
    try:
        import llama_cpp.llama_cpp as lib

        lib.llama_backend_init()
    except (ImportError, OSError):
        return False
    return True


def _forward_binding(prompt: str) -> dict:
    from llama_cpp import Llama

    weights = ensure_weights()
    started = time.perf_counter()
    model = Llama(model_path=str(weights), n_ctx=512, n_threads=_threads(), verbose=False)
    result = model.create_completion(
        prompt,
        max_tokens=16,
        temperature=0.0,
        stop=["\n"],
    )
    elapsed = time.perf_counter() - started
    text = result["choices"][0]["text"].strip()
    return {
        "option": _option(text, prompt),
        "latency_s": round(elapsed, 4),
        "weights": str(weights),
        "engine": "llama_cpp",
    }


def _forward_cli(prompt: str) -> dict:
    if not LLAMA_CLI.is_file():
        raise FileNotFoundError(f"llama-completion is not at {LLAMA_CLI}")
    weights = ensure_weights()
    started = time.perf_counter()
    completed = subprocess.run(
        [
            str(LLAMA_CLI),
            "-m",
            str(weights),
            "-p",
            prompt,
            "-n",
            "24",
            "--temp",
            "0",
            "-c",
            "512",
            "-t",
            str(_threads()),
            "-s",
            "1",
            "--no-display-prompt",
            "--single-turn",
            "--no-warmup",
            "--reasoning",
            "off",
            "-lv",
            "0",
            "--simple-io",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    elapsed = time.perf_counter() - started
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"llama-completion exited {completed.returncode}: {detail[-800:]}")
    text = completed.stdout.strip()
    return {
        "option": _option(text, prompt),
        "latency_s": round(elapsed, 4),
        "weights": str(weights),
        "engine": "llama-cli",
        "readout": text.strip()[-400:],
    }


def forward(prompt: str, *, engine: str) -> dict:
    if engine == "llama_cpp":
        return _forward_binding(prompt)
    return _forward_cli(prompt)


PROMPT = (
    "Situation: the enforcer has no matching row. "
    "Reply with one option id and no other words. "
    "Options: [draft-stop] [wait] [schedule] [hold]\n"
    "Option:"
)


def main() -> int:
    prompt = PROMPT
    engine = "llama_cpp" if binding_usable() else "llama-completion"
    first = forward(prompt, engine=engine)
    second = forward(prompt, engine=engine)
    report = {
        "first": first,
        "second": second,
        "same_option": first["option"] == second["option"],
        "go": "no-go",
    }
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if report["same_option"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
