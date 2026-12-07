"""What an agent may do in one turn. Every provider's tool request is judged here.

Two modes. "read": nothing in the project may change, and only look-only shell commands run.
"write": the files of the approved plan may change, and the approved check command may run.
"""

import json
import os
import re
from pathlib import Path

REFUSED = "Refused by Enforcer Harness: "
HOOK_FILE = ".agents/hooks.json"

# Shell programs that only look. A pipeline is allowed when every part starts with one of these.
LOOK = {
    "dir", "ls", "type", "cat", "more", "findstr", "rg", "grep", "where", "which", "tree", "wc", "head",
    "tail", "pwd", "echo", "stat", "file", "sort", "git",
    "get-childitem", "gci", "get-content", "gc", "select-string", "sls", "test-path", "get-item",
    "get-location", "get-command", "resolve-path", "get-filehash", "measure-object", "select-object", "sort-object",
    "format-table", "format-list", "out-string",
}
GIT_LOOK = {"status", "log", "diff", "show", "ls-files", "rev-parse", "blame", "grep", "describe",
            "shortlog", "ls-tree", "cat-file"}
# Arguments that turn a look-only program into one that writes or runs something.
WRITING_ARGUMENT = re.compile(r"^(--output\b|--ext-diff|--exec|--pre\b|-o$|/o$|-c$|--open-files-in-pager)", re.I)
SHELL_SYNTAX = re.compile(r"[;&<>`\n\r{}()$]")
VERSION = re.compile(r"^[\w.\-]+( -m [\w.]+)? (--version|-V)$")
WRAPPER = re.compile(
    r"""^"?[^"|]*?\b(?:powershell|pwsh|cmd|bash|sh)(?:\.exe)?"?\s+(?:-(?:NoProfile|NoLogo|NonInteractive)\s+)*"""
    r"""(?:-Command|-c|-lc|/c|/d /s /c)\s+(.+)$""", re.I | re.S)

AGY_LOOK = {
    "read_file", "view_file", "view_file_outline", "view_code_item", "view_content_chunk", "list_directory", "list_dir",
    "grep_search", "find", "find_by_name", "code_search", "find_all_references", "read_url_content",
    "search_web", "read_resource", "list_resources", "read_terminal", "command_status", "read_notebook",
    "retrieve_memory", "retrieve_content", "internal_search", "tool_search", "trajectory_search",
    "conversation_history", "wait",
}
AGY_NOTES = {
    "update_steps", "task_boundary", "notify_user", "planner_response", "ask_question",
    "suggested_responses", "checkpoint", "ephemeral_message", "system_message", "brain_update", "memory",
    "ki_insertion", "knowledge_generation", "critique", "findings", "finish", "define_subagent", "send_message",
}
AGY_SHELL = {"run_command", "shell_exec"}
AGY_WRITE = {
    "write_file", "write_to_file", "replace_file_content", "multi_replace_file_content", "edit_file",
    "file_change", "code_action", "propose_code", "edit_notebook", "write_blob", "move",
    "delete_directory", "generate_image",
}
CLAUDE_LOOK = {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "TodoWrite", "NotebookRead",
               "Task", "Agent", "BashOutput", "KillShell", "ToolSearch", "Skill"}
CLAUDE_WRITE = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
CLAUDE_SHELL = {"Bash", "PowerShell"}
PATH_KEY = re.compile(r"path|file|target|destination|source|directory|folder|uri", re.I)


def unwrap(command):
    """The command a shell wrapper would run. Codex sends powershell.exe -Command "..."."""
    if isinstance(command, (list, tuple)):
        command = " ".join(str(part) for part in command)
    command = str(command or "").strip()
    for _ in range(2):
        match = WRAPPER.match(command)
        if not match:
            break
        command = match[1].strip()
        if len(command) > 1 and command[0] == command[-1] and command[0] in "\"'":
            command = command[1:-1].strip()
    return command


class Policy:
    def __init__(self, project, mode="read", files=(), check="", servers=(), helpers=True):
        if mode not in ("read", "write"):
            raise ValueError("A policy is read or write.")
        self.project = str(Path(project).resolve())
        self.mode = mode
        self.files = sorted({Path(f).as_posix() for f in files})
        self.check = " ".join((check or "").split())
        self.servers = sorted(servers)
        self.helpers = helpers

    # Stored next to the turn's records so the before-tool hook process can read it.
    def save(self, path):
        Path(path).write_text(json.dumps(vars(self)), encoding="utf-8")
        return str(path)

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data["project"], data["mode"], data["files"], data["check"], data["servers"], data["helpers"])

    def _absolute(self, path):
        text = str(path).strip().strip("`\"'")
        if text.lower().startswith("file:///"):
            text = text[8:]
        if re.match(r"^/[A-Za-z]:[/\\]", text):
            text = text[1:]
        target = Path(text)
        if not target.is_absolute():
            target = Path(self.project) / target
        return os.path.abspath(target)

    def _key(self, path):
        return os.path.normcase(self._absolute(path))

    def relative(self, path):
        """The path as the operator reads it: inside the project without the folder in front."""
        target = self._absolute(path)
        if os.path.normcase(target).startswith(os.path.normcase(self.project) + os.sep):
            return Path(os.path.relpath(target, self.project)).as_posix()
        return target

    def write(self, path):
        key = self._key(path)
        name = self.relative(path)
        if key == self._key(HOOK_FILE):
            return False, REFUSED + "the harness control file cannot be edited."
        if self.mode == "read":
            return False, (REFUSED + "no plan is approved yet, so no file may change. "
                           "Present your plan and stop. The operator approves it in Enforcer Harness.")
        if key not in {self._key(f) for f in self.files}:
            return False, (REFUSED + f"{name} is not in the approved file list ("
                           + (", ".join(self.files) or "empty") + "). Stay inside the list or report "
                           "that the plan needs this file.")
        return True, ""

    def shell(self, command):
        inner = " ".join(unwrap(command).split())
        if not inner:
            return False, REFUSED + "an empty command."
        # PowerShell needs "& " in front of a quoted program path. An agent whose shell is PowerShell may also send
        # only the inside of a check that is written as powershell -Command "...". All are the same command.
        if self.mode == "write" and self.check:
            whole = " ".join((" ".join(str(part) for part in command) if isinstance(command, (list, tuple))
                              else str(command or "")).split())
            same = {self.check, "& " + self.check, " ".join(unwrap(self.check).split())}
            # Codex escapes the quotes and backslashes of a command it passes through its own shell call.
            plain = inner.replace('\\"', '"').replace("\\\\", "\\")
            if inner in same or whole in same or plain in same:
                return True, ""
        problem = self._look_only(inner)
        if not problem:
            return True, ""
        return False, (REFUSED + problem + " Only look-only commands run here"
                       + (", plus the approved check: " + self.check if self.mode == "write" and self.check else "")
                       + ". Use your file tools for reading and editing.")

    @staticmethod
    def _look_only(inner):
        if VERSION.match(inner):
            return ""
        if SHELL_SYNTAX.search(inner):
            return "the command chains, redirects or evaluates."
        for part in inner.split("|"):
            words = part.split()
            if not words:
                return "an empty pipeline part."
            program = words[0].strip("\"'").lower().removesuffix(".exe")
            if program not in LOOK:
                return f"{words[0]} can change things."
            if program == "git" and (len(words) < 2 or words[1].lower() not in GIT_LOOK):
                return "this git command can change the repository."
            if any(WRITING_ARGUMENT.match(word.strip("\"'")) for word in words[1:]):
                return "an argument writes a file or runs a program."
        return ""

    def server(self, name, separator="_"):
        """An MCP tool name such as mcp_eh_call (agy) or mcp__eh__call (claude)."""
        prefix = "mcp" + separator
        if any(name.startswith(prefix + s + separator) for s in self.servers):
            return True, ""
        return False, REFUSED + "this connector is not part of the task. The harness connectors are " + (
            ", ".join(self.servers) or "none") + "."

    def _paths(self, arguments):
        return [str(v) for k, v in arguments.items() if isinstance(v, str) and v and PATH_KEY.search(k)]

    def _writes(self, arguments):
        paths = self._paths(arguments)
        if not paths:
            return False, REFUSED + "the file this would change is not named."
        for path in paths:
            ok, reason = self.write(path)
            if not ok:
                return ok, reason
        return True, ""

    def agy(self, name, arguments):
        if name.startswith("mcp_"):
            return self.server(name)
        if name in AGY_LOOK or name in AGY_NOTES:
            return True, ""
        if name == "exit_plan_mode":
            if self.mode == "write":
                return True, ""
            return False, (REFUSED + "the operator has not approved a plan. Present the plan as your "
                           "answer and stop.")
        if name == "invoke_subagent":
            if self.helpers:
                return True, ""
            return False, REFUSED + "helper agents are off for this provider. Do the work yourself."
        if name in AGY_SHELL:
            return self.shell(arguments.get("CommandLine") or arguments.get("command") or "")
        if name in AGY_WRITE:
            return self._writes(arguments)
        return False, REFUSED + f"the tool {name} is not enabled in harness sessions."

    def claude(self, name, arguments):
        if name.startswith("mcp__"):
            return self.server(name, "__")
        if name in CLAUDE_LOOK:
            return True, ""
        if name == "ExitPlanMode":
            return (True, "") if self.mode == "write" else (
                False, REFUSED + "the operator has not approved a plan. Present the plan and stop.")
        if name in CLAUDE_SHELL:
            return self.shell(arguments.get("command") or "")
        if name in CLAUDE_WRITE:
            return self._writes(arguments)
        return False, REFUSED + f"the tool {name} is not enabled in harness sessions."

    def acp(self, call):
        """A permission request over the Agent Client Protocol (grok, agy)."""
        kind = call.get("kind") or ""
        raw = call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {}
        name = str(call.get("name") or (call.get("_meta") or {}).get("x.ai/tool", {}).get("name") or "")
        if kind in ("read", "search", "fetch", "think"):
            return True, ""
        if kind == "execute":
            return self.shell(raw.get("command") or raw.get("CommandLine") or call.get("title") or "")
        if kind in ("edit", "delete", "move"):
            paths = self._paths(raw) + [str(loc["path"]) for loc in call.get("locations") or [] if loc.get("path")]
            if not paths:
                return False, REFUSED + "the file this would change is not named."
            for path in paths:
                ok, reason = self.write(path)
                if not ok:
                    return ok, reason
            return True, ""
        if name.startswith("mcp__"):
            return self.server(name, "__")
        if name.startswith("mcp_"):
            return self.server(name)
        return False, REFUSED + f"the tool {name or call.get('title') or kind} is not enabled in harness sessions."

    def codex_change(self, changes):
        for change in changes or [{}]:
            ok, reason = self.write(change.get("path", "")) if change.get("path") else (
                False, REFUSED + "the file this would change is not named.")
            if not ok:
                return ok, reason
        return True, ""
