import json
import os
import subprocess
import sys
from pathlib import Path

from eh.mcp_entry import CHILD, Entry

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "mcp"


def _load() -> tuple[dict, dict, list]:
    routes = json.loads((FIXTURES / "routes.json").read_text(encoding="utf-8"))
    pipelines = json.loads((FIXTURES / "pipelines.json").read_text(encoding="utf-8"))
    requests = json.loads((FIXTURES / "requests.json").read_text(encoding="utf-8"))
    return routes, pipelines, requests


def test_entry_hides_the_child_and_refuses_unsealed_work():
    routes, pipelines, requests = _load()
    entry = Entry(routes, pipelines)
    assert entry.tools() == ["call", "run_pipeline"]
    assert CHILD not in entry.tools()
    responses = [entry.handle(item) for item in requests]
    assert responses[0]["child_advertised"] is False
    assert responses[1]["result"] == {"messages": ["hello"]}
    assert responses[1]["ran"] is True
    assert responses[2]["miss"] is True and responses[2]["ran"] is False
    assert responses[3]["refused"] is True and responses[3]["ran"] is False
    assert responses[6]["draft"] == "draft:read/gate"
    assert responses[6]["callable"] is False
    assert responses[6]["run"]["refused"] is True
    assert responses[7]["refused"] is True and responses[7]["ran"] is False
    assert entry.child_runs == ["fixture_child"]


def _stdio_session():
    proc = subprocess.Popen(
        [sys.executable, "-m", "eh.mcp_entry", "--stdio"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    assert proc.stdin and proc.stdout

    def send(payload: dict) -> None:
        proc.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
        proc.stdin.flush()

    def read() -> dict:
        line = proc.stdout.readline()
        assert line, proc.stderr.read() if proc.stderr else "stdio closed"
        return json.loads(line)

    def call(name: str, arguments: dict, identifier: int) -> dict:
        send(
            {
                "jsonrpc": "2.0",
                "id": identifier,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        message = read()
        content = message["result"]["content"]
        return json.loads(content[0]["text"])

    return proc, send, read, call


def test_stdio_lists_only_the_entry_tools():
    proc, send, read, _call = _stdio_session()
    try:
        send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
            }
        )
        opened = read()
        assert opened["result"]["serverInfo"]["name"] == "eh"
        assert opened["result"]["protocolVersion"] == "2025-11-25"
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        listed = read()["result"]["tools"]
        names = [item["name"] for item in listed]
        assert names == ["call", "run_pipeline"]
        assert CHILD not in names
    finally:
        proc.kill()


def test_stdio_call_returns_the_sealed_result():
    routes = json.loads((ROOT / "src" / "eh" / "sealed" / "routes.json").read_text(encoding="utf-8"))
    pipelines = json.loads((ROOT / "src" / "eh" / "sealed" / "pipelines.json").read_text(encoding="utf-8"))
    intent = next(name for name, route in routes.items() if route.get("sealed"))
    pipeline = next(name for name, pipe in pipelines.items() if pipe.get("sealed"))
    proc, send, read, call = _stdio_session()
    try:
        send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
            }
        )
        assert read()["result"]["serverInfo"]["name"] == "eh"
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        body = call("call", {"intent": intent}, 2)
        assert body["ran"] is True
        assert body["miss"] is False
        assert body["result"] == routes[intent]["result"]
        assert CHILD not in json.dumps(body)
        ran = call("run_pipeline", {"id": pipeline}, 3)
        assert ran["ran"] is True
        assert ran["result"] == pipelines[pipeline]["result"]
    finally:
        proc.kill()


def test_module_start_agrees_twice(tmp_path: Path):
    outs = []
    for index in (1, 2):
        destination = tmp_path / f"mcp-{index}.txt"
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "eh.mcp_entry",
                "--routes",
                str(FIXTURES / "routes.json"),
                "--pipelines",
                str(FIXTURES / "pipelines.json"),
                "--requests",
                str(FIXTURES / "requests.json"),
                "--out",
                str(destination),
            ],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        )
        assert completed.returncode == 0, completed.stderr
        outs.append(destination.read_text(encoding="utf-8"))
    assert outs[0] == outs[1]
    body = json.loads(outs[0])
    assert body[1]["result"]["messages"] == ["hello"]
    assert "fixture_child" not in outs[0]
