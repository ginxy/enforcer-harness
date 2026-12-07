"""One frozen forward pass on this CPU. No number is invented if the weights are absent."""

from __future__ import annotations

import json
import math
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.error import URLError

WEIGHTS = Path.home() / ".cache" / "eh" / "qwen3-0.6b-q4.gguf"
URL = "https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q4_K_M.gguf"
LLAMA_CLI = Path.home() / ".cache" / "eh" / "llama-b12977" / "llama-cli.exe"
RUNTIME = Path(__file__).resolve().parents[2] / "runtime"
if (RUNTIME / "models/qwen3-0.6b-q4.gguf").is_file():
    WEIGHTS = RUNTIME / "models/qwen3-0.6b-q4.gguf"
if (RUNTIME / "llama/llama-cli.exe").is_file():
    LLAMA_CLI = RUNTIME / "llama/llama-cli.exe"
OPTIONS = ("draft-stop", "wait", "schedule", "hold")


def distribution(situation, options):
    """Measure one next-token distribution, conditioned on the active option labels."""
    if not options or len(options) > 26:
        raise ValueError("The readout requires between one and 26 available choices.")
    server = LLAMA_CLI.with_name("llama-server.exe")
    if not server.is_file() or not WEIGHTS.is_file():
        raise ValueError("The CPU readout requires the bundled llama-server and Qwen weights.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    key = secrets.token_urlsafe(24)
    start = time.monotonic()
    process = subprocess.Popen([str(server), "--host", "127.0.0.1", "--port", str(port),
                                "--api-key", key, "-m", str(WEIGHTS), "-c", "1024", "--parallel", "1",
                                "-t", "4", "--no-warmup"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def post(path, payload):
        request = urllib.request.Request(f"http://127.0.0.1:{port}/{path}", data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        with opener.open(request, timeout=30) as response:
            return json.load(response)
    try:
        while True:
            try:
                post("tokenize", {"content": "A"})
                break
            except URLError:
                if process.poll() is not None or time.monotonic() - start > 30:
                    raise RuntimeError("The local CPU engine could not load the model.")
                time.sleep(.15)
        ids, choices = [], []
        for index, option in enumerate(options):
            label = chr(ord("A") + index)
            tokens = post("tokenize", {"content": label})["tokens"]
            if len(tokens) != 1:
                raise ValueError("Each configured option label must be a single token.")
            ids.extend(tokens)
            choices.append(f"{label}. {option}")
        prompt = situation + "\n" + "\n".join(choices) + "\nReply with the letter. Answer:"
        # Equal boosts preserve the odds between labels and put all labels in the returned top-k.
        output = post("completion", dict(prompt=prompt, n_predict=1, n_probs=len(ids), temperature=1,
                      top_k=0, top_p=1, min_p=0, repeat_penalty=1, post_sampling_probs=True,
                      logit_bias=[[token, 50] for token in ids]))
        top = {row["id"]: row["prob"] for row in output["completion_probabilities"][0]["top_probs"]}
        if not all(token in top and math.isfinite(top[token]) and top[token] > 0 for token in ids):
            raise ValueError("The model did not return a score for every active option.")
        total = sum(top[token] for token in ids)
        return dict(probabilities={option: top[token] / total for option, token in zip(options, ids)},
                    latency_s=round(time.monotonic() - start, 3), engine="llama.cpp · Qwen3-0.6B")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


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
    model = Llama(model_path=str(weights), n_ctx=512, n_threads=4, verbose=False)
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
            "4",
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
