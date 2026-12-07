"""Serve the selected subscription CLI as an inference transport for a Hermes agent turn."""

import json
import secrets
from pathlib import Path
import time
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class ToolRefused(ValueError):
    """The requested operation is outside the reviewed scope."""


def report_tool_result(messages, report):
    if not messages or messages[-1].get("role") != "tool":
        return
    reply = messages[-1]
    calls = next(
        (
            m.get("tool_calls", [])
            for m in reversed(messages[:-1])
            if m.get("tool_calls")
        ),
        [],
    )
    name = next(
        (
            c["function"]["name"]
            for c in calls
            if c.get("id") == reply.get("tool_call_id")
        ),
        "Hermes",
    )
    try:
        result = json.loads(reply.get("content", ""))
    except (TypeError, ValueError):
        result = None
    detail = "response received"
    if isinstance(result, dict):
        if result.get("error"):
            detail = "error · " + str(result["error"])[:240]
        elif isinstance(result.get("matches"), list):
            detail = f"{len(result['matches'])} matches returned"
        elif isinstance(result.get("content"), str):
            detail = f"{len(result['content'])} characters returned"
    report(f"Tool result · {name} · {detail}")


def tool_request(answer, names, project, files, read_roots):
    try:
        tool = json.loads(
            answer.strip().removeprefix("```json").removesuffix("```").strip()
        )
    except ValueError:
        return None
    if not isinstance(tool, dict) or "eh_tool" not in tool:
        return None
    name, arguments = tool["eh_tool"], tool.get("arguments")
    if name not in names or not isinstance(arguments, dict):
        raise ToolRefused("Use a listed Hermes tool with named arguments.")
    if name not in {"read_file", "search_files", "write_file", "patch"}:
        return tool
    if name == "patch" and (arguments.get("mode") == "patch" or arguments.get("patch")):
        raise ToolRefused("Use a single-file replace operation for this project.")
    if not isinstance(arguments.get("path", "."), str):
        raise ToolRefused("The path must be a string.")
    target = (Path(project) / arguments.get("path", ".")).resolve()
    reading = name in {"read_file", "search_files"}
    roots = (Path(project), *read_roots) if reading else (Path(project),)
    if not any(target.is_relative_to(root) for root in roots):
        raise ToolRefused(
            f"{name} requested {target} outside the allowed folders {', '.join(map(str, roots))}."
        )
    if not reading and files is not None and target not in files:
        raise ToolRefused(
            "This file is outside the reviewed plan. Revise the plan to change its scope."
        )
    arguments["path"] = str(target)
    return tool


@contextmanager
def model_transport(
    lane, model, invoke, project, writing, files, report, read_roots=(), authorization=None, files_only=False
):
    key = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if (
                self.path != "/v1/models"
                or self.headers.get("Authorization") != "Bearer " + key
            ):
                self.send_error(403)
                return
            payload = json.dumps(
                {
                    "object": "list",
                    "data": [{"object": "model", "id": model, "owned_by": "enforcer"}],
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self):
            if (
                self.path != "/v1/chat/completions"
                or self.headers.get("Authorization") != "Bearer " + key
            ):
                self.send_error(403)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 8_000_000:
                    raise ValueError("Invalid Hermes inference request")
                request = json.loads(self.rfile.read(size))
                report_tool_result(request["messages"], report)
                schemas = [
                    tool["function"]
                    for tool in request.get("tools", [])
                    if tool.get("type") == "function"
                ]
                allowed = {
                    "read_file",
                    "search_files",
                    "mcp_enforcer_harness_inspect",
                    "mcp_enforcer_harness_preview",
                    "mcp_enforcer_harness_propose",
                    "mcp_eh_call",
                    "mcp_eh_run_pipeline",
                }
                if writing:
                    allowed.update(("write_file", "patch"))
                if files_only:
                    allowed.intersection_update(("read_file", "search_files", "write_file", "patch"))
                schemas = [s for s in schemas if s["name"] in allowed]
                prompt = (
                    "You provide inference for Hermes. Hermes alone executes tools. Use no provider CLI tools. "
                    "Return the answer to the latest user message, or a single JSON object "
                    '{"eh_tool":"name","arguments":{...}} to ask Hermes for a listed tool. '
                    "Do not state that you will inspect or edit something without requesting the tool. "
                    "All file operations must stay inside the project. Project directory: "
                    + str(project)
                    + "\n"
                    "Available Hermes tools:\n"
                    + json.dumps(schemas, ensure_ascii=False)
                    + "\nConversation:\n"
                    + json.dumps(request["messages"], ensure_ascii=False)
                )
                names = {s["name"] for s in schemas}
                if read_roots:
                    prompt += "\nAdditional read-only planning folders: " + ", ".join(
                        map(str, read_roots)
                    )
                if writing and authorization:
                    prompt += (
                        "\nCurrent execution record supplied by the controller after operator approval: "
                        + json.dumps(authorization, ensure_ascii=False)
                        + "\nUse this record for current gate attachment and approval status on every tool call. "
                        "The plan and human review were written earlier. Honor their project constraints."
                    )
                for attempt in range(2):
                    report(f"Waiting for {model} to reply")
                    answer = invoke(lane, prompt)
                    try:
                        tool = tool_request(answer, names, project, files, read_roots)
                        break
                    except ToolRefused as exc:
                        if attempt:
                            raise
                        report(
                            "Tool refused · "
                            + str(exc)
                            + " Retrying with the allowed scope."
                        )
                        prompt += (
                            "\nHermes refused the last tool request: "
                            + str(exc)
                            + " Use an allowed path or answer from current evidence."
                        )
                message = {"role": "assistant", "content": answer}
                reason = "stop"
                if tool:
                    arguments = tool["arguments"]
                    pattern = (
                        arguments.get("pattern", "")
                        if tool["eh_tool"] == "search_files"
                        else ""
                    )
                    report(
                        "Hermes tool · "
                        + tool["eh_tool"]
                        + " "
                        + str(arguments.get("path", ""))
                        + (f" · pattern {str(pattern)[:120]}" if pattern else "")
                    )
                    message = {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_" + uuid.uuid4().hex,
                                "type": "function",
                                "function": {
                                    "name": tool["eh_tool"],
                                    "arguments": json.dumps(tool["arguments"]),
                                },
                            }
                        ],
                    }
                    reason = "tool_calls"
                base = {
                    "id": "chatcmpl-" + uuid.uuid4().hex,
                    "model": model,
                    "created": int(time.time()),
                }
                if request.get("stream"):
                    delta = dict(message)
                    for i, call in enumerate(delta.get("tool_calls", [])):
                        call["index"] = i
                    frames = [
                        dict(
                            base,
                            object="chat.completion.chunk",
                            choices=[dict(index=0, delta=d, finish_reason=r)],
                        )
                        for d, r in ((delta, None), ({}, reason))
                    ]
                    payload = (
                        "".join("data: " + json.dumps(f) + "\n\n" for f in frames)
                        + "data: [DONE]\n\n"
                    ).encode()
                    mime = "text/event-stream"
                else:
                    payload = json.dumps(
                        dict(
                            base,
                            object="chat.completion",
                            choices=[
                                dict(index=0, message=message, finish_reason=reason)
                            ],
                        )
                    ).encode()
                    mime = "application/json"
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except ToolRefused as exc:
                report("Tool refused · " + str(exc))
                self.send_error(
                    400,
                    " ".join(str(exc).split())
                    .encode("ascii", "replace")
                    .decode()[:300],
                )
            except Exception as exc:
                self.send_error(
                    502,
                    " ".join(str(exc).split())
                    .encode("ascii", "replace")
                    .decode()[:300],
                )

    class TransportServer(ThreadingHTTPServer):
        # A redirected turn must release every provider child before the next turn starts.
        daemon_threads = False

    with TransportServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", key
        finally:
            server.shutdown()
            thread.join()
