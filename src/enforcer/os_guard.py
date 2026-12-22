"""Active OS-level Command & Git-Verb Guard (closes v2's `os-guard` teeth gap).

Inspects any command (including wrapped powershell/cmd/bash invocations) and refuses
dangerous git verbs (`push`, `rebase`, `reset --hard`, `clean -fd`, `branch -D`),
archive overwrites, and destructive OS commands even for lanes without a pre-tool hook.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from enforcer.types import SecurityViolation

DANGEROUS_GIT_VERBS = {
    "push",
    "rebase",
    "cherry-pick",
    "filter-branch",
    "filter-repo",
    "gc",
    "prune",
    "reflog",
    "update-ref",
    "force-push",
}

DANGEROUS_GIT_PATTERNS = (
    re.compile(r"\bgit\b.*\breset\b.*--hard\b", re.I),
    re.compile(r"\bgit\b.*\bclean\b.*-[a-z]*f", re.I),
    re.compile(r"\bgit\b.*\bcheckout\b.*--force\b", re.I),
    re.compile(r"\bgit\b.*\bbranch\b.*-D\b"),
    re.compile(r"\bgit\b.*\bpush\b", re.I),
    re.compile(r"\bgit\b.*\brebase\b", re.I),
)

ARCHIVE_WRITE_PATTERNS = (
    re.compile(r"\b(?:7z|7za|tar|zip|rar|compress-archive)\b.*\.(?:zip|7z|tar|gz|tgz|rar)\b", re.I),
    re.compile(r"\btar\b\s+-[a-z]*[cru]", re.I),
)

DESTRUCTIVE_OS_PATTERNS = (
    # `format` must stand alone: Format-Table and format-list are look-only PowerShell cmdlets.
    re.compile(r"(?:(?<![\w-])format(?![\w-])|\b(?:format-volume|clear-disk|diskpart|bcdedit|reg\s+delete|shutdown|restart-computer)\b)", re.I),
    re.compile(r"\brm\s+-[a-z]*r[a-z]*f\s+/(?:\s|$)", re.I),
    re.compile(r"\bremove-item\b.*-recurse.*-force.*(?:c:\\|\\$)", re.I),
)

WRAPPER_RE = re.compile(
    r"""^"?[^"|]*?\b(?:powershell|pwsh|cmd|bash|sh)(?:\.exe)?"?\s+(?:-(?:NoProfile|NoLogo|NonInteractive)\s+)*"""
    r"""(?:-Command|-c|-lc|/c|/d\s+/s\s+/c)\s+(.+)$""",
    re.I | re.S,
)


@dataclass(frozen=True)
class GuardVerdict:
    allowed: bool
    reason: str
    rule: str = ""


def unwrap_command(command: str | list[str] | tuple[str, ...]) -> str:
    if isinstance(command, (list, tuple)):
        text = " ".join(str(p) for p in command)
    else:
        text = str(command or "")
    text = text.strip()
    for _ in range(3):
        m = WRAPPER_RE.match(text)
        if not m:
            break
        text = m.group(1).strip()
        if len(text) > 1 and text[0] == text[-1] and text[0] in ("'", '"'):
            text = text[1:-1].strip()
    return text


def _split_tokens(text: str) -> list[str]:
    try:
        return shlex.split(text, posix=False)
    except ValueError:
        return text.split()


def check_command(command: str | list[str] | tuple[str, ...]) -> GuardVerdict:
    """Evaluate a command against OS-level guard rules. Fail-closed on forbidden operations."""
    unwrapped = unwrap_command(command)
    if not unwrapped:
        return GuardVerdict(False, "Empty command refused by OS guard.", "empty")

    for pat in DANGEROUS_GIT_PATTERNS:
        if pat.search(unwrapped):
            return GuardVerdict(False, f"OS guard refused forbidden git operation: {unwrapped[:120]}", "git-verb")

    tokens = [t.strip("\"'").lower() for t in _split_tokens(unwrapped)]
    for idx, tok in enumerate(tokens):
        base = re.sub(r"\.exe$", "", re.split(r"[\\/]", tok)[-1])
        if base == "git":
            # Find first non-flag token after git (skipping -C <dir> / -c k=v).
            j = idx + 1
            while j < len(tokens):
                arg = tokens[j]
                if arg in ("-c", "-C", "--git-dir", "--work-tree"):
                    j += 2
                    continue
                if arg.startswith("-"):
                    j += 1
                    continue
                if arg in DANGEROUS_GIT_VERBS:
                    return GuardVerdict(False, f"OS guard refused git verb '{arg}'.", "git-verb")
                break

    for pat in ARCHIVE_WRITE_PATTERNS:
        if pat.search(unwrapped):
            return GuardVerdict(False, f"OS guard refused archive write: {unwrapped[:120]}", "archive-write")

    for pat in DESTRUCTIVE_OS_PATTERNS:
        if pat.search(unwrapped):
            return GuardVerdict(False, f"OS guard refused destructive OS command: {unwrapped[:120]}", "destructive-os")

    return GuardVerdict(True, "Allowed by OS guard.")


def guarded_run(
    argv: list[str] | str,
    *,
    cwd: Path | str | None = None,
    timeout: float = 120.0,
    env: dict[str, str] | None = None,
    shell: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run a subprocess only after passing OS guard verification."""
    verdict = check_command(argv)
    if not verdict.allowed:
        raise SecurityViolation(verdict.reason)
    kwargs: dict[str, Any] = {
        "cwd": str(cwd) if cwd else None,
        "timeout": timeout,
        "env": env,
        "shell": shell,
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.run(argv, **kwargs)
