"""Parse a shell command line into facts for the actions policy. It never decides.

Quote-aware: flags substitutions, background jobs, subshells and heredocs (all denied by
policy), splits pipelines/lists into segments, tracks `cd`, and resolves every path that a
write-capable command or a redirect would touch.
"""

from __future__ import annotations

import os
import shlex
from pathlib import Path

SEPARATORS = {"&&", "||", ";", "|", "|&", "&"}
REDIRECTS = {">", ">>", ">|", "<", "<<", "<<<", "&>", "&>>", ">&", "<&", "<>"}
WRITE_COMMANDS = {"mkdir", "touch", "rm", "mv", "cp", "rmdir"}


def classify(path: str, cwd: Path, root: Path) -> dict:
    expanded = os.path.expanduser(path) if path.startswith("~") else path
    target = Path(expanded) if os.path.isabs(expanded) else cwd / expanded
    resolved = Path(os.path.realpath(target))
    real_root = Path(os.path.realpath(root))
    try:
        rel = resolved.relative_to(real_root).as_posix()
        inside = True
    except ValueError:
        rel, inside = str(resolved), False
    return {"raw": path, "rel": "" if rel == "." else rel, "inside": inside}


def scan(command: str) -> tuple[str, dict, str | None]:
    """Quote-aware pass: newlines become ';', dangerous constructs are flagged."""
    flags = {"substitution": False, "background": False, "subshell": False, "heredoc": False}
    out, quote, i, n = [], None, 0, len(command)
    expect_command = True
    while i < n:
        c = command[i]
        nxt = command[i + 1] if i + 1 < n else ""
        if quote == "'":
            if c == "'":
                quote = None
            out.append(c)
            i += 1
            continue
        if c == "\\":
            if nxt == "\n":
                i += 2
                continue
            out.append(command[i : i + 2])
            i += 2
            continue
        if quote == '"':
            if c == '"':
                quote = None
            elif c == "`" or (
                c == "$" and (nxt == "(" or nxt == "{" or nxt.isalpha() or nxt == "_")
            ):
                flags["substitution"] = True
            out.append(c)
            i += 1
            continue
        if c in "'\"":
            quote = c
            expect_command = False
        elif c == "`" or (c == "$" and (nxt in "({" or nxt.isalpha() or nxt == "_")):
            flags["substitution"] = True
        elif c in "<>" and nxt == "(":
            flags["substitution"] = True
        elif c == "<" and nxt == "<":
            if command[i : i + 3] != "<<<":
                flags["heredoc"] = True
        elif c == "&":
            prev = command[i - 1] if i else ""
            if nxt != "&" and nxt != ">" and prev not in "&>|<":
                flags["background"] = True
        elif c in "(){}" and (c in "()" or expect_command):
            if c in "()":
                flags["subshell"] = True
            elif c == "{" and (nxt in " \t\n"):
                flags["subshell"] = True
        if c == "\n" and quote is None:
            out.append(";")
            expect_command = True
            i += 1
            continue
        if c in ";|&":
            expect_command = True
        elif not c.isspace():
            expect_command = False
        out.append(c)
        i += 1
    error = "unterminated quote" if quote else None
    return "".join(out), flags, error


def tokens(text: str) -> list[str]:
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|<>()")
    lexer.whitespace_split = True
    lexer.commenters = ""
    return list(lexer)


def parse(command: str, cwd: Path, root: Path) -> dict:
    text, flags, error = scan(command)
    result: dict = {"flags": flags, "segments": [], "redirects": []}
    if error:
        result["error"] = error
        return result
    try:
        parts = tokens(text)
    except ValueError as exc:
        result["error"] = str(exc)
        return result
    current = Path(cwd)
    argv: list[str] = []
    i = 0

    def flush() -> None:
        nonlocal current, argv
        if not argv:
            return
        cmd = os.path.basename(argv[0]) if argv[0] not in {"./lih", "lih"} else argv[0]
        segment = {"argv": argv, "cmd": cmd, "paths": []}
        if cmd in WRITE_COMMANDS:
            operands, literal = [], False
            for arg in argv[1:]:
                if literal or not arg.startswith("-"):
                    operands.append(arg)
                elif arg == "--":
                    literal = True
            segment["paths"] = [classify(p, current, root) for p in operands]
        elif cmd == "cd":
            target = argv[1] if len(argv) > 1 else "~"
            info = classify(target, current, root)
            segment["paths"] = [info]
            if info["inside"]:
                current = Path(os.path.realpath(root)) / info["rel"]
        result["segments"].append(segment)
        argv = []

    while i < len(parts):
        token = parts[i]
        if token in SEPARATORS:
            flush()
        elif token in REDIRECTS or (
            token.isdigit() and i + 1 < len(parts) and parts[i + 1] in REDIRECTS
        ):
            if token.isdigit():
                i += 1
                token = parts[i]
            target = parts[i + 1] if i + 1 < len(parts) else ""
            i += 1
            if token in {">&", "<&"} and (target.isdigit() or target == "-"):
                pass
            elif token in {"<", "<<<"}:
                pass
            else:
                result["redirects"].append({"op": token, "target": classify(target, current, root)})
        elif token in {"(", ")"}:
            flags["subshell"] = True
        else:
            argv.append(token)
        i += 1
    flush()
    return result
