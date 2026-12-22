"""Turn Policy: judges every tool call, file write, and shell command in a live turn.

Two modes:
- `read`: nothing in the project may change; only look-only shell commands run.
- `write`: only approved plan files may change; only look-only commands, the approved check,
  and explicitly authorized programs (with dual-order unbiased CPU model check in unattended mode) may run.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from enforcer.os_guard import check_command as os_guard_check, unwrap_command

REFUSED = "Refused by Enforcer Harness: "
HOOK_FILE = ".agents/hooks.json"

LOOK = {
    "dir", "ls", "type", "cat", "more", "findstr", "rg", "grep", "where", "which", "tree", "wc",
    "head", "tail", "pwd", "echo", "stat", "file", "sort", "git",
    "get-childitem", "gci", "get-content", "gc", "select-string", "sls", "test-path", "get-item",
    "get-location", "get-command", "resolve-path", "get-filehash", "measure-object",
    "select-object", "sort-object", "format-table", "format-list", "out-string",
    "get-process", "tasklist", "where-object", "foreach-object", "get-date", "hostname", "whoami",
}
GIT_LOOK = {
    "status", "log", "diff", "show", "ls-files", "rev-parse", "blame", "grep",
    "describe", "shortlog", "ls-tree", "cat-file",
}
WRITING_ARGUMENT = re.compile(
    r"^(--output\b|--ext-diff|--exec|--pre\b|-o$|/o$|-c$|--open-files-in-pager|--in-place|-i$)", re.I
)
SHELL_SYNTAX = re.compile(r"[;&<>`\n\r{}()$]")
CHAINS = re.compile(r"[;|<>`\n\r]|&&|\s&\s")
VERSION_RE = re.compile(r"^[\w.\-]+( -m [\w.]+)? (--version|-V)$")
LAUNCH_RE = re.compile(
    r"""^(?:&\s*|start-process\s+(?:-(?:filepath|nonewwindow|passthru|wait)\s+)*|start\s+(?:""\s+)?(?:/\w+\s+)*)""",
    re.I,
)

AGY_LOOK = {
    "read_file", "view_file", "view_file_outline", "view_code_item", "view_content_chunk",
    "list_directory", "list_dir", "grep_search", "find", "find_by_name", "code_search",
    "find_all_references", "read_url_content", "search_web", "read_resource", "list_resources",
    "read_terminal", "command_status", "read_notebook", "retrieve_memory", "retrieve_content",
    "internal_search", "tool_search", "trajectory_search", "conversation_history", "wait",
    "manage_task",
}
AGY_NOTES = {
    "update_steps", "task_boundary", "notify_user", "planner_response", "ask_question",
    "suggested_responses", "checkpoint", "ephemeral_message", "system_message", "brain_update",
    "memory", "ki_insertion", "knowledge_generation", "critique", "findings", "finish",
    "define_subagent", "send_message",
}
AGY_SHELL = {"run_command", "shell_exec"}
AGY_WRITE = {
    "write_file", "write_to_file", "replace_file_content", "multi_replace_file_content",
    "edit_file", "file_change", "code_action", "propose_code", "edit_notebook",
    "write_blob", "move", "delete_directory", "generate_image",
}

CLAUDE_LOOK = {
    "Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "TodoWrite", "NotebookRead",
    "Task", "Agent", "BashOutput", "KillShell", "ToolSearch", "Skill",
}
CLAUDE_WRITE = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
CLAUDE_SHELL = {"Bash", "PowerShell"}
PATH_KEY = re.compile(r"path|file|target[_-]?(?:path|file|dir)|destination|source|directory|folder|uri", re.I)


@dataclass(frozen=True)
class PolicyVerdict:
    allowed: bool
    reason: str


def program_key(text: str) -> str:
    text = LAUNCH_RE.sub("", str(text or "").strip())
    match = re.match(r"""\s*(?:"([^"]+)"|'([^']+)'|(\S+))""", text)
    if not match:
        return ""
    word = next(part for part in match.groups() if part)
    return re.sub(r"\.(exe|cmd|bat|com)$", "", re.split(r"[\\/]", word)[-1].lower())


def named(program: str, text: str) -> bool:
    return bool(program) and bool(
        re.search(r"(?<![\w-])" + re.escape(program) + r"(?![\w-])", str(text or ""), re.I)
    )


def fits(command: str, task: str, plan: str) -> tuple[bool, float, str]:
    """Dual-order unbiased local CPU decision model check for unattended program authorization."""
    from enforcer import model_pass

    program = program_key(command)
    steps = [
        line
        for line in str(plan or "").splitlines()
        if named(program, line) and not line.lstrip().startswith(("Check:", "Programs:"))
    ][:4]
    situation = (
        "An agent is building an approved plan and asks to start a program.\n"
        "Allow when the operator's task or the approved plan steps ask to run this program.\n"
        "Refuse when neither the task nor the plan steps ask to run it, or when it is destructive.\n"
        f"Task:\n{str(task)[:1500]}\n"
        f"Plan steps naming the program:\n{(' | '.join(steps)[:800] or 'none')}\n"
        f"Command:\n{str(command)[:200]}\n"
        "Should the harness allow or refuse this command?"
    )
    try:
        first = float(model_pass.distribution(situation, ["allow", "refuse"])["probabilities"]["allow"])
        second = float(model_pass.distribution(situation, ["refuse", "allow"])["probabilities"]["allow"])
        share = (first + second) / 2.0
    except InterruptedError:
        raise
    except Exception as exc:
        return False, 0.0, f"decision model unavailable ({str(exc)[:120]})"
    if share >= 0.5:
        return True, share, f"plan names it and decision model agreed ({share:.0%})"
    return False, share, f"decision model declined ({share:.0%})"


class Policy:
    def __init__(
        self,
        project: str | Path,
        mode: str = "read",
        files: tuple[str, ...] | list[str] = (),
        check: str = "",
        servers: tuple[str, ...] | list[str] = ("eh",),
        helpers: bool = True,
        programs: tuple[str, ...] | list[str] = (),
        grant: dict[str, Any] | None = None,
    ):
        if mode not in ("read", "write"):
            raise ValueError("Policy mode must be 'read' or 'write'.")
        self.project = str(Path(project).resolve())
        self.mode = mode
        self.files = sorted({re.sub(r"^(\.?/)+", "", Path(f).as_posix()) for f in files if str(f).strip()})
        self.check = " ".join((check or "").split())
        self.servers = sorted(set(servers))
        self.helpers = bool(helpers)
        self.programs = sorted({program_key(p) for p in programs if program_key(p)})
        self.grant = dict(grant or {})
        self.saved = ""

    def add_program(self, program: str) -> str:
        key = program_key(program)
        if key and key not in self.programs:
            self.programs = sorted({*self.programs, key})
        return key

    def save(self, path: Path | str) -> str:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.saved = str(p)
        p.write_text(
            json.dumps(
                {
                    "project": self.project,
                    "mode": self.mode,
                    "files": self.files,
                    "check": self.check,
                    "servers": self.servers,
                    "helpers": self.helpers,
                    "programs": self.programs,
                    "grant": self.grant,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return self.saved

    @classmethod
    def load(cls, path: Path | str) -> Policy:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        pol = cls(
            project=data["project"],
            mode=data["mode"],
            files=data.get("files") or (),
            check=data.get("check") or "",
            servers=data.get("servers") or (),
            helpers=data.get("helpers", True),
            programs=data.get("programs") or (),
            grant=data.get("grant"),
        )
        pol.saved = str(path)
        return pol

    def _record_grant(self, entry: dict[str, Any]) -> None:
        log_path = self.grant.get("log")
        if not log_path:
            return
        p = Path(log_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")

    def allow_write_path(self, raw_path: str) -> PolicyVerdict:
        if self.mode != "write":
            return PolicyVerdict(False, REFUSED + "read-only turn cannot modify files.")
        if not raw_path:
            return PolicyVerdict(False, REFUSED + "write tool did not name a file.")
        root = Path(self.project).resolve()
        candidate = Path(raw_path)
        resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
        try:
            rel = resolved.relative_to(root).as_posix()
        except ValueError:
            return PolicyVerdict(False, REFUSED + f"write outside project refused: {raw_path}")
        rel_norm = os.path.normcase(rel)
        if rel_norm == os.path.normcase(HOOK_FILE):
            return PolicyVerdict(False, REFUSED + "cannot modify harness hook configuration.")
        allowed_files = {os.path.normcase(f) for f in self.files}
        if rel_norm not in allowed_files:
            return PolicyVerdict(False, REFUSED + f"file '{rel}' is not in approved plan scope.")
        return PolicyVerdict(True, f"Approved write: {rel}")

    def allow_shell(self, command: str) -> PolicyVerdict:
        unwrapped = unwrap_command(command)
        if not unwrapped:
            return PolicyVerdict(False, REFUSED + "empty shell command.")

        # Always run OS guard first regardless of mode.
        os_verdict = os_guard_check(unwrapped)
        if not os_verdict.allowed:
            return PolicyVerdict(False, REFUSED + os_verdict.reason)

        norm = " ".join(unwrapped.split())
        if VERSION_RE.match(norm):
            return PolicyVerdict(True, "Version probe allowed.")

        if self.mode == "write" and self.check:
            plain = norm.replace('\\"', '"').replace("\\\\", "\\")
            full_norm = " ".join(str(command or "").split())
            allowed_checks = {
                self.check,
                "& " + self.check,
                " ".join(unwrap_command(self.check).split()),
            }
            if {norm, plain, full_norm} & allowed_checks:
                return PolicyVerdict(True, "Approved check command.")

        # Check look-only pipeline (no chaining/redirection outside pipes).
        if not SHELL_SYNTAX.search(unwrapped):
            parts = [p.strip() for p in unwrapped.split("|") if p.strip()]
            if parts and all(self._is_look_only_part(p) for p in parts):
                return PolicyVerdict(True, "Look-only shell command.")

        if self.mode != "write":
            return PolicyVerdict(False, REFUSED + f"command '{norm[:80]}' is not look-only in read mode.")

        # Write mode: program grants must run alone (no chains or redirections).
        if CHAINS.search(unwrapped):
            return PolicyVerdict(False, REFUSED + "chained or redirected program commands are refused.")

        prog = program_key(unwrapped)
        if not prog:
            return PolicyVerdict(False, REFUSED + "could not parse program name.")

        mode = str(self.grant.get("mode") or "")
        if prog in self.programs:
            if mode in ("auto", "goal"):
                ok, share, why = fits(unwrapped, self.grant.get("task", ""), self.grant.get("plan", ""))
                self._record_grant({"program": prog, "command": norm, "allowed": ok, "share": share, "reason": why})
                if ok:
                    return PolicyVerdict(True, f"Program approved · {why}")
                return PolicyVerdict(False, REFUSED + f"Program refused · {why}")
            self._record_grant({"program": prog, "command": norm, "allowed": True, "reason": "operator plan grant"})
            return PolicyVerdict(True, f"Program approved · '{prog}' in approved plan.")

        # Unlisted program: only ask decision model in unattended mode if task/plan names it.
        if mode in ("auto", "goal") and (
            named(prog, self.grant.get("task", "")) or named(prog, self.grant.get("plan", ""))
        ):
            ok, share, why = fits(unwrapped, self.grant.get("task", ""), self.grant.get("plan", ""))
            self._record_grant({"program": prog, "command": norm, "allowed": ok, "share": share, "reason": why})
            if ok:
                return PolicyVerdict(True, f"Program approved · {why}")
            return PolicyVerdict(False, REFUSED + f"Program refused · {why}")

        self._record_grant({"program": prog, "command": norm, "allowed": False, "reason": "not in approved programs"})
        return PolicyVerdict(False, REFUSED + f"program '{prog}' is not in the approved programs list.")

    def _is_look_only_part(self, part: str) -> bool:
        tokens = part.split()
        if not tokens:
            return False
        cmd = program_key(tokens[0])
        if cmd not in LOOK:
            return False
        for tok in tokens[1:]:
            if WRITING_ARGUMENT.match(tok):
                return False
        if cmd == "git":
            for tok in tokens[1:]:
                if tok.startswith("-"):
                    continue
                return tok.lower() in GIT_LOOK
            return False
        return True

    # ---- Adapter surface used by the live CLI sessions (live.py). Each returns (allowed, reason). ----

    def _absolute(self, path: str) -> str:
        text = str(path).strip().strip("`\"'")
        if text.lower().startswith("file:///"):
            text = text[8:]
        if re.match(r"^/[A-Za-z]:[/\\]", text):
            text = text[1:]
        target = Path(text)
        if not target.is_absolute():
            target = Path(self.project) / target
        return os.path.abspath(target)

    def relative(self, path: str) -> str:
        """The path as the operator reads it: inside the project without the folder in front."""
        target = self._absolute(path)
        if os.path.normcase(target).startswith(os.path.normcase(self.project) + os.sep):
            return Path(os.path.relpath(target, self.project)).as_posix()
        return target

    def write(self, path: str) -> tuple[bool, str]:
        verdict = self.allow_write_path(str(path or ""))
        return verdict.allowed, ("" if verdict.allowed else verdict.reason)

    def shell(self, command: str | list[str] | tuple[str, ...]) -> tuple[bool, str]:
        text = " ".join(str(p) for p in command) if isinstance(command, (list, tuple)) else str(command or "")
        verdict = self.allow_shell(text)
        return verdict.allowed, ("" if verdict.allowed else verdict.reason)

    def _check_mcp_tool(self, tool_name: str, args: dict[str, Any] | None = None) -> PolicyVerdict | None:
        args = args or {}
        if tool_name == "call_mcp_tool":
            server = str(args.get("ServerName") or args.get("server_name") or "").strip()
            if server and server in self.servers:
                return PolicyVerdict(True, f"Sealed MCP server '{server}' allowed.")
            return PolicyVerdict(False, REFUSED + f"unapproved MCP server '{server}'.")
        if tool_name.startswith("mcp__") or ("__" in tool_name and tool_name.split("__", 1)[0] == "mcp"):
            parts = tool_name.split("__")
            server = parts[1] if len(parts) > 1 else ""
            if server and server in self.servers:
                return PolicyVerdict(True, f"Sealed MCP server '{server}' allowed.")
            return PolicyVerdict(False, REFUSED + f"unapproved MCP server '{server}'.")
        if tool_name.startswith("mcp_"):
            parts = tool_name.split("_")
            server = parts[1] if len(parts) > 1 else ""
            if server and server in self.servers:
                return PolicyVerdict(True, f"Sealed MCP server '{server}' allowed.")
            return PolicyVerdict(False, REFUSED + f"unapproved MCP server '{server}'.")
        return None

    def acp(self, call: dict[str, Any]) -> tuple[bool, str]:
        """A permission request over the Agent Client Protocol (grok, agy)."""
        kind = call.get("kind") or ""
        raw = call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {}
        name = str(call.get("title") or call.get("name") or "")
        if kind in ("read", "search", "fetch", "think"):
            return True, ""
        if kind == "execute":
            return self.shell(raw.get("command") or raw.get("CommandLine") or call.get("title") or "")
        if kind in ("edit", "delete", "move"):
            paths = [str(v) for k, v in raw.items() if isinstance(v, str) and v and PATH_KEY.search(k)]
            paths += [str(loc["path"]) for loc in call.get("locations") or [] if loc.get("path")]
            if not paths:
                return False, REFUSED + "the file this would change is not named."
            for path in paths:
                ok, reason = self.write(path)
                if not ok:
                    return ok, reason
            return True, ""
        if name == "use_tool":
            sub_tool = str(raw.get("tool_name") or raw.get("name") or raw.get("tool") or "")
            verdict = self._check_mcp_tool(sub_tool, raw)
            if verdict is not None:
                return verdict.allowed, ("" if verdict.allowed else verdict.reason)
        verdict = self._check_mcp_tool(name, raw)
        if verdict is not None:
            return verdict.allowed, ("" if verdict.allowed else verdict.reason)
        return False, REFUSED + f"the tool {name or kind or 'unknown'} is not enabled in harness sessions."

    def claude(self, name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
        verdict = self.judge_tool(name, arguments, flavor="claude")
        return verdict.allowed, ("" if verdict.allowed else verdict.reason)

    def codex_change(self, changes: list[dict[str, Any]] | None) -> tuple[bool, str]:
        for change in changes or [{}]:
            path = change.get("path", "")
            if not path:
                return False, REFUSED + "the file this would change is not named."
            ok, reason = self.write(path)
            if not ok:
                return ok, reason
        return True, ""

    def judge_tool(self, tool_name: str, args: dict[str, Any] | None = None, flavor: str = "agy") -> PolicyVerdict:
        """Unified tool judge across agy, claude, grok, and codex."""
        args = args or {}
        if not tool_name:
            return PolicyVerdict(False, REFUSED + "missing tool name.")

        # agy and claude use this tool to leave their own read-only plan mode.
        # A planner turn stays read-only, so the tool is refused there.
        # A builder turn is already approved, so the tool may run; later writes stay inside the plan.
        if tool_name in ("exit_plan_mode", "ExitPlanMode"):
            if self.mode == "write":
                return PolicyVerdict(True, "")
            return PolicyVerdict(False, REFUSED + "plan approval belongs to the operator or autopilot.")

        # MCP connector check (Claude mcp__<srv>__*, agy mcp_<srv>_* and call_mcp_tool).
        mcp_verdict = self._check_mcp_tool(tool_name, args)
        if mcp_verdict is not None:
            return mcp_verdict

        if flavor == "claude":
            if tool_name in CLAUDE_LOOK:
                return PolicyVerdict(True, "Read-only tool.")
            if tool_name in CLAUDE_SHELL:
                return self.allow_shell(str(args.get("command") or ""))
            if tool_name in CLAUDE_WRITE:
                paths: list[str] = []
                for key in ("file_path", "path", "notebook_path"):
                    val = args.get(key)
                    if isinstance(val, str) and val.strip():
                        paths.append(val.strip())
                for k, v in args.items():
                    if k not in ("file_path", "path", "notebook_path") and PATH_KEY.search(k):
                        if isinstance(v, str) and v.strip():
                            paths.append(v.strip())
                if not paths:
                    return self.allow_write_path("")
                last_verdict = PolicyVerdict(True, "Approved write.")
                for p in paths:
                    verdict = self.allow_write_path(p)
                    if not verdict.allowed:
                        return verdict
                    last_verdict = verdict
                return last_verdict
            return PolicyVerdict(False, REFUSED + f"unknown Claude tool '{tool_name}'.")

        # Default: agy / grok / codex naming.
        if tool_name in AGY_LOOK or tool_name in AGY_NOTES:
            return PolicyVerdict(True, "Read-only or note tool.")
        if tool_name in AGY_SHELL:
            cmd = args.get("command") or args.get("CommandLine") or args.get("cmd") or ""
            return self.allow_shell(str(cmd))
        if tool_name in AGY_WRITE:
            paths: list[str] = []
            for k, v in args.items():
                if PATH_KEY.search(k):
                    if isinstance(v, str) and v.strip():
                        paths.append(v.strip())
                    elif isinstance(v, list):
                        for item in v:
                            if isinstance(item, str) and item.strip():
                                paths.append(item.strip())
            if not paths:
                return self.allow_write_path("")
            last_verdict = PolicyVerdict(True, "Approved write.")
            for p in paths:
                verdict = self.allow_write_path(p)
                if not verdict.allowed:
                    return verdict
                last_verdict = verdict
            return last_verdict
        return PolicyVerdict(False, REFUSED + f"unknown tool '{tool_name}'.")
