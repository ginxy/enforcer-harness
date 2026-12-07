"""One live conversation with a subscription CLI: agy, grok, codex or claude.

Each CLI keeps its own login and runs its own tools. The harness streams what the agent
says and does, and answers every permission question from the turn's Policy. agy and
claude also get a before-tool hook, because they do not ask about every tool.
"""

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from eh.policy import HOOK_FILE, unwrap

HOOK = Path(__file__).with_name("agent_hook.py")
HOOK_NAME = "enforcer-harness"
QUIET_LIMIT = 900  # Seconds without any message from the CLI before the turn is given up.
# One turn that never ends would hold an unattended run forever. Past this many seconds the turn is given up.
TURN_LIMIT = int(os.environ.get("EHAR_TURN_LIMIT") or 3 * 3600)
VERBS = {"read": "Reading", "edit": "Changing", "execute": "Running", "search": "Searching",
         "fetch": "Fetching", "delete": "Deleting", "move": "Moving"}


class SessionError(RuntimeError):
    pass


def hook_command(flavor):
    return f'"{Path(sys.executable).as_posix()}" -I "{HOOK.as_posix()}" {flavor}'


def check_hook(flavor, policy_file):
    """Run the hook once with a write it must refuse. A hook that cannot answer would let tools through."""
    probe = ({"tool_name": "Write", "tool_input": {"file_path": "C:/outside-enforcer-harness-probe.txt"}}
             if flavor == "claude" else
             {"toolCall": {"name": "write_file", "args": {"Path": "C:/outside-enforcer-harness-probe.txt"}}})
    try:
        result = subprocess.run([sys.executable, "-I", str(HOOK), flavor], input=json.dumps(probe).encode(),
                                capture_output=True, timeout=30, env={**os.environ, "EHAR_POLICY": str(policy_file)},
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        reply = json.loads(result.stdout)
        decision = reply.get("decision") or reply.get("hookSpecificOutput", {}).get("permissionDecision")
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        decision = f"no answer ({type(exc).__name__})"
    if decision != "deny":
        raise SessionError("The before-tool safety hook did not refuse a test write (" + str(decision)
                           + "). The agent was not started.")


def _hook_config(target):
    try:
        config = json.loads(target.read_text(encoding="utf-8"))
        return config if isinstance(config, dict) else {}
    except (OSError, ValueError):
        return {}


def install_agy_hook(project, holders):
    """Register the hook in the project's .agents/hooks.json. Other entries in that file are kept."""
    target = Path(project) / HOOK_FILE
    holders = Path(holders)
    holders.mkdir(parents=True, exist_ok=True)
    holder = holders / f"{os.getpid()}-{time.time_ns()}"
    holder.write_text("", encoding="utf-8")
    config = _hook_config(target)
    config[HOOK_NAME] = {"PreToolUse": [{"matcher": "*", "hooks": [
        {"type": "command", "command": hook_command("agy"), "timeout": 60}]}]}
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return target, holder


def remove_agy_hook(installed):
    """Take the entry out again, unless another harness session in this project still needs it."""
    target, holder = installed
    try:
        holder.unlink(missing_ok=True)
        if any(time.time() - other.stat().st_mtime < 6 * 3600 for other in holder.parent.iterdir()):
            return
        config = _hook_config(target)
        config.pop(HOOK_NAME, None)
        if config:
            target.write_text(json.dumps(config, indent=2), encoding="utf-8")
        else:
            target.unlink(missing_ok=True)
            if not any(target.parent.iterdir()):
                target.parent.rmdir()
    except OSError:
        pass


class Wire:
    """A child process that speaks one JSON object per line on stdin and stdout."""

    def __init__(self, argv, cwd, env):
        self.proc = subprocess.Popen(argv, cwd=str(cwd), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.inbox = queue.Queue()
        self.errors = []
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._err, daemon=True).start()

    def _read(self):
        for raw in self.proc.stdout:
            try:
                message = json.loads(raw)
            except ValueError:
                continue
            if isinstance(message, dict):
                self.inbox.put(message)
        self.inbox.put(None)

    def _err(self):
        for raw in self.proc.stderr:
            line = raw.decode("utf-8", "replace").strip()
            if line:
                self.errors = (self.errors + [line])[-6:]

    def send(self, message):
        try:
            self.proc.stdin.write((json.dumps(message) + "\n").encode())
            self.proc.stdin.flush()
        except OSError as exc:
            raise SessionError("The CLI closed its input. " + " ".join(self.errors)[-500:]) from exc

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                self.proc.kill()


class Session:
    """Shared by the four adapters. emit(kind, text) publishes; tick() raises when the operator stops the turn."""

    cli = ""

    def __init__(self, model, project, policy, emit, tick, records, resume="", servers=None):
        self.model, self.project, self.policy = model, Path(project), policy
        self.emit, self.tick = emit, tick
        self.records = Path(records)
        self.resume, self.servers = resume, servers or {}
        self.records.mkdir(parents=True, exist_ok=True)
        self.policy_file = policy.save(self.records / "policy.json")
        self.wire = None
        self.session_id = ""
        self.resumed = False
        self.text = ""
        self.gap = False
        self.next_id = 0
        self.pid = None

    def binary(self):
        found = shutil.which(self.cli)
        if not found:
            raise SessionError(f"{self.cli} is not installed or not on PATH.")
        return found

    def environment(self):
        return {**os.environ, "EHAR_POLICY": self.policy_file}

    def say(self, delta):
        if not delta:
            return
        if self.gap and self.text and not self.text.endswith("\n"):
            delta = "\n\n" + delta
        self.gap = False
        self.text += delta
        self.emit("text", delta)

    def refuse(self, what, reason):
        self.emit("refused", f"{what} · {reason}")

    def receive(self, handle, done, quiet=QUIET_LIMIT):
        """Feed every message to handle() until done() is true. Raises if the CLI stops or goes silent."""
        last = begun = time.monotonic()
        while not done():
            self.tick()
            if time.monotonic() - begun > TURN_LIMIT:
                raise SessionError(f"{self.cli} worked for more than {TURN_LIMIT // 60} minutes without finishing the turn.")
            try:
                message = self.wire.inbox.get(timeout=0.25)
            except queue.Empty:
                if time.monotonic() - last > quiet:
                    raise SessionError(f"{self.cli} sent nothing for {quiet // 60} minutes.")
                continue
            if message is None:
                raise SessionError(f"{self.cli} stopped before finishing. " + " ".join(self.wire.errors)[-600:])
            last = time.monotonic()
            handle(message)

    def call(self, method, params, handle=lambda message: None, quiet=120, envelope=True):
        """A request and its reply. Other messages that arrive meanwhile go to handle()."""
        self.next_id += 1
        ident, reply = self.next_id, []
        self.wire.send({**({"jsonrpc": "2.0"} if envelope else {}), "id": ident, "method": method, "params": params})

        def route(message):
            if message.get("id") == ident and "method" not in message:
                reply.append(message)
            else:
                handle(message)

        self.receive(route, lambda: reply, quiet)
        if "error" in reply[0]:
            error = reply[0]["error"]
            raise SessionError(f"{self.cli} refused {method}: " + str(error.get("message") or error)[:500])
        return reply[0].get("result") or {}

    def run(self, prompt, follow=None):
        """Start or resume the conversation, send one message, return the agent's whole answer.

        follow is the shorter message for a conversation that was resumed and still holds the earlier turns.
        """
        try:
            self.open()
            self.emit("pid", str(self.pid))
            self.ask(follow if follow and self.resumed else prompt)
            return self.text.strip()
        except InterruptedError:
            self.interrupt()
            raise
        finally:
            self.shut()

    def interrupt(self):
        pass

    def shut(self):
        if self.wire:
            self.wire.close()


class AcpSession(Session):
    """Agent Client Protocol over stdio. agy and grok both speak it."""

    stops_on_refusal = False

    def argv(self):
        raise NotImplementedError

    def open(self):
        self.wire = Wire(self.argv(), self.project, self.environment())
        self.pid = self.wire.proc.pid
        self.call("initialize", {"protocolVersion": 1, "clientCapabilities": {
            "fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
            "clientInfo": {"name": "enforcer-harness", "version": "1"}})
        servers = [{"name": name, "command": command[0], "args": command[1:], "env": []}
                   for name, command in self.servers.items()]
        if self.resume:
            try:
                self.call("session/resume", {"sessionId": self.resume, "cwd": str(self.project), "mcpServers": servers})
                self.session_id, self.resumed = self.resume, True
            except SessionError:
                self.resume = ""
        if not self.session_id:
            self.session_id = self.call("session/new", {"cwd": str(self.project), "mcpServers": servers})["sessionId"]
        self.call("session/set_model", {"sessionId": self.session_id, "modelId": self.model})

    def ask(self, prompt):
        self.tools = {}
        for _ in range(6):
            self.refusals = []
            self.call("session/prompt", {"sessionId": self.session_id, "prompt": [{"type": "text", "text": prompt}]},
                      self.handle, QUIET_LIMIT)
            if not (self.stops_on_refusal and self.refusals):
                break
            # This CLI ends its turn when a tool is refused. Tell it why, so it can finish its answer.
            prompt = ("Enforcer Harness refused: " + " ".join(self.refusals)
                      + " Do not attempt that again. Continue with what is allowed and give your final answer.")

    def interrupt(self):
        try:
            self.wire.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self.session_id}})
        except SessionError:
            pass

    def handle(self, message):
        method, params = message.get("method"), message.get("params") or {}
        if method == "session/update":
            update = params.get("update") or {}
            kind = update.get("sessionUpdate")
            if kind == "agent_message_chunk":
                self.say((update.get("content") or {}).get("text", ""))
            elif kind == "agent_thought_chunk":
                self.emit("thinking", "")
            elif kind in ("tool_call", "tool_call_update"):
                self.tool(update)
        elif method == "session/request_permission" and "id" in message:
            call = params.get("toolCall") or {}
            ok, reason = self.policy.acp(call)
            wanted = "allow_once" if ok else "reject_once"
            options = params.get("options") or []
            choice = next((o for o in options if o.get("kind") == wanted), None)
            if not ok:
                self.refuse(self.title(call), reason)
                self.refusals.append(reason)
            if choice is None:
                # No matching answer is offered. Cancelling refuses the tool.
                self.wire.send({"jsonrpc": "2.0", "id": message["id"], "result": {"outcome": {"outcome": "cancelled"}}})
            else:
                self.wire.send({"jsonrpc": "2.0", "id": message["id"], "result": {
                    "outcome": {"outcome": "selected", "optionId": choice["optionId"]}}})
        elif "id" in message and method:
            self.wire.send({"jsonrpc": "2.0", "id": message["id"],
                            "error": {"code": -32601, "message": "Not offered by Enforcer Harness"}})

    def title(self, call):
        raw = call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {}
        target = raw.get("command") or raw.get("CommandLine") or raw.get("file_path") or raw.get("Path") or ""
        if not target:
            target = re.sub(r"^(File|Run|Write|Edit|Read|Execute)\s+", "", str(call.get("title") or "")).strip("`")
        if call.get("kind") != "execute" and target:
            target = self.policy.relative(target)
        verb = VERBS.get(call.get("kind"), "Using")
        return f"{verb} {target or call.get('title') or 'a tool'}"[:300]

    def tool(self, update):
        ident = update.get("toolCallId")
        known = self.tools.setdefault(ident, {"shown": False})
        known.update({k: v for k, v in update.items() if v is not None})
        self.gap = True
        if not known["shown"] and known.get("kind") and known.get("title"):
            known["shown"] = True
            # The agent's own step list changes constantly and says nothing about the project.
            if "update_steps" not in str(known.get("title")):
                self.emit("tool", self.title(known))


class AgySession(AcpSession):
    cli = "agy"

    def argv(self):
        return [self.binary(), "acp", "--cli_dir_name", "enforcer-harness"]

    def open(self):
        check_hook("agy", self.policy_file)
        self.installed = install_agy_hook(self.project, self.records.parent.parent.parent / "agy-hook-holders")
        try:
            self.log_offset = os.path.getsize(self.policy_file + ".log")  # Skip the entry of the test write.
        except OSError:
            self.log_offset = 0
        super().open()

    def handle(self, message):
        super().handle(message)
        self.read_hook_log()

    def read_hook_log(self):
        """Publish what the before-tool hook refused."""
        try:
            with open(self.policy_file + ".log", encoding="utf-8") as log:
                log.seek(self.log_offset)
                lines = log.readlines()
                self.log_offset = log.tell()
        except OSError:
            return
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not entry["ok"]:
                target = entry["target"]
                if target and entry["tool"] not in ("run_command", "shell_exec"):
                    target = self.policy.relative(target)
                self.refuse((entry["tool"] + " " + target).strip()[:300], entry["reason"])

    def shut(self):
        super().shut()
        if getattr(self, "installed", None):
            self.read_hook_log()
            remove_agy_hook(self.installed)


class GrokSession(AcpSession):
    cli = "grok"
    stops_on_refusal = True

    def argv(self):
        # The operator's own grok settings may approve everything. This session always asks.
        return [self.binary(), "--permission-mode", "default", "agent", "stdio"]


class CodexSession(Session):
    cli = "codex"

    def open(self):
        argv = [self.binary(), "app-server"]
        for name, command in self.servers.items():
            argv += ["-c", f"mcp_servers.{name}.command={json.dumps(command[0])}",
                     "-c", f"mcp_servers.{name}.args={json.dumps(command[1:])}"]
        self.wire = Wire(argv, self.project, self.environment())
        self.pid = self.wire.proc.pid
        self.call("initialize", {"clientInfo": {"name": "enforcer-harness", "title": "Enforcer Harness",
                                                "version": "1"}}, envelope=False)
        self.wire.send({"method": "initialized"})
        # Read-only sandbox and ask-first approval: every write and every command comes here first.
        settings = {"cwd": str(self.project), "sandbox": "read-only", "approvalPolicy": "untrusted", "model": self.model}
        if self.resume:
            try:
                self.call("thread/resume", {"threadId": self.resume, **settings}, envelope=False)
                self.session_id, self.resumed = self.resume, True
            except SessionError:
                self.resume = ""
        if not self.session_id:
            self.session_id = self.call("thread/start", settings, envelope=False)["thread"]["id"]

    def ask(self, prompt):
        self.items, self.finished, self.failure = {}, False, ""
        self.next_id += 1
        if self.policy.mode == "write":
            # Codex reads "read-only sandbox" as "cannot write" and gives up without trying.
            prompt += ("\n\nYour sandbox reports read-only on purpose: every change is sent to the harness for approval. "
                       "Changes to the approved files (" + ", ".join(self.policy.files) + ") are approved. "
                       "Write them with apply_patch now. Do not report a read-only workspace as a blocker.")
        self.wire.send({"id": self.next_id, "method": "turn/start", "params": {
            "threadId": self.session_id, "input": [{"type": "text", "text": prompt}]}})
        self.receive(self.handle, lambda: self.finished)
        if self.failure:
            raise SessionError("codex: " + self.failure)

    def interrupt(self):
        try:
            self.wire.send({"id": 9_000_000, "method": "turn/interrupt", "params": {"threadId": self.session_id}})
        except SessionError:
            pass

    def handle(self, message):
        method, params = message.get("method"), message.get("params") or {}
        if "id" in message and not method and "error" in message:
            self.failure = str(message["error"].get("message") or message["error"])[:500]
            self.finished = True
        elif method == "item/agentMessage/delta":
            self.say(params.get("delta", ""))
        elif method == "item/started":
            item = params.get("item") or {}
            self.items[item.get("id")] = item
            self.gap = True
            if item.get("type") == "commandExecution":
                self.emit("tool", "Running " + unwrap(item.get("command"))[:280])
            elif item.get("type") == "fileChange":
                self.emit("tool", "Changing " + ", ".join(
                    self.policy.relative(c.get("path", "")) for c in item.get("changes") or [])[:280])
            elif item.get("type") == "mcpToolCall":
                self.emit("tool", "Using connector " + str(item.get("server", "")) + " · " + str(item.get("tool", "")))
            elif item.get("type") == "reasoning":
                self.emit("thinking", "")
        elif method == "item/commandExecution/requestApproval" and "id" in message:
            command = params.get("command") or (self.items.get(params.get("itemId")) or {}).get("command")
            ok, reason = self.policy.shell(command)
            if not ok:
                self.refuse("Running " + unwrap(command)[:280], reason)
            self.wire.send({"id": message["id"], "result": {"decision": "accept" if ok else "decline"}})
        elif method == "item/fileChange/requestApproval" and "id" in message:
            changes = (self.items.get(params.get("itemId")) or {}).get("changes")
            ok, reason = self.policy.codex_change(changes)
            if not ok:
                self.refuse("Changing " + ", ".join(
                    self.policy.relative(c.get("path", "")) for c in changes or [])[:280], reason)
            self.wire.send({"id": message["id"], "result": {"decision": "accept" if ok else "decline"}})
        elif method in ("execCommandApproval", "applyPatchApproval") and "id" in message:
            self.refuse("An older approval request", "it cannot be checked against the plan.")
            self.wire.send({"id": message["id"], "result": {"decision": "denied"}})
        elif method == "turn/completed":
            turn = params.get("turn") or {}
            if turn.get("status") == "failed":
                self.failure = str((turn.get("error") or {}).get("message") or "the turn failed")[:500]
            self.finished = True
        elif method == "error":
            if not params.get("willRetry"):
                self.failure = str((params.get("error") or {}).get("message") or params)[:500]
        elif "id" in message and method:
            self.wire.send({"id": message["id"], "error": {"code": -32601, "message": "Not offered by Enforcer Harness"}})


class ClaudeSession(Session):
    cli = "claude"

    def open(self):
        check_hook("claude", self.policy_file)
        settings = {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [
            {"type": "command", "command": hook_command("claude"), "timeout": 60}]}]}}
        argv = [self.binary(), "-p", "--model", self.model, "--input-format", "stream-json",
                "--output-format", "stream-json", "--verbose", "--include-partial-messages",
                "--permission-prompt-tool", "stdio", "--permission-mode", "default", "--strict-mcp-config",
                "--setting-sources", "", "--settings", json.dumps(settings)]
        if self.servers:
            argv += ["--mcp-config", json.dumps({"mcpServers": {
                name: {"command": command[0], "args": command[1:]} for name, command in self.servers.items()}})]
        if self.resume:
            argv += ["--resume", self.resume]
            self.resumed = True
        environment = {k: v for k, v in self.environment().items()
                       if k != "CLAUDECODE" and not k.startswith("CLAUDE_CODE_")}
        self.wire = Wire(argv, self.project, environment)
        self.pid = self.wire.proc.pid

    def ask(self, prompt):
        self.finished, self.failure = False, ""
        self.wire.send({"type": "user", "message": {"role": "user", "content": prompt}})
        self.receive(self.handle, lambda: self.finished)
        if self.failure:
            raise SessionError("claude: " + self.failure)

    def handle(self, message):
        kind = message.get("type")
        if kind == "stream_event":
            delta = (message.get("event") or {}).get("delta") or {}
            if delta.get("type") == "text_delta":
                self.say(delta.get("text", ""))
            elif delta.get("type") == "thinking_delta":
                self.emit("thinking", "")
        elif kind == "assistant":
            for block in (message.get("message") or {}).get("content") or []:
                if block.get("type") == "tool_use":
                    self.gap = True
                    data = block.get("input") or {}
                    target = data.get("command") or data.get("file_path") or data.get("pattern") or data.get("path") or ""
                    if target and not data.get("command"):
                        target = self.policy.relative(target)
                    self.emit("tool", f"{block.get('name')} {target}"[:300])
        elif kind == "control_request":
            request = message.get("request") or {}
            body = {}
            if request.get("subtype") == "can_use_tool":
                ok, reason = self.policy.claude(request.get("tool_name", ""), request.get("input") or {})
                if not ok:
                    self.refuse(str(request.get("tool_name")), reason)
                body = ({"behavior": "allow", "updatedInput": request.get("input") or {}} if ok
                        else {"behavior": "deny", "message": reason})
            self.wire.send({"type": "control_response", "response": {
                "subtype": "success", "request_id": message.get("request_id"), "response": body}})
        elif kind == "result":
            self.session_id = message.get("session_id") or self.session_id
            if message.get("is_error"):
                self.failure = str(message.get("result") or message.get("subtype"))[:600]
            elif isinstance(message.get("result"), str) and not self.text.strip():
                self.text = message["result"]
            self.finished = True


ADAPTERS = {"agy": AgySession, "grok": GrokSession, "codex": CodexSession, "claude": ClaudeSession}


def open_session(cli, *args, **kwargs):
    return ADAPTERS[cli](*args, **kwargs)
