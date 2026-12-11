"""Read-only live working-tree and undone-file diff collector for Enforcer Harness.

Never mutates the project's git repository or the out-of-tree snapshot index.
Works both in git-tracked projects and in non-git folders watched by Snapshot.
"""
from __future__ import annotations

import difflib
import shutil
import subprocess
from pathlib import Path

from eh.policy import HOOK_FILE
from eh.snapshot import BYPRODUCTS

MAX_FILE_BYTES = 128_000
MAX_TOTAL_DIFF_BYTES = 120_000


def _norm_rel(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def _is_ignored(rel: str) -> bool:
    norm = _norm_rel(rel)
    if norm == HOOK_FILE:
        return True
    parts = norm.split("/")
    for item in BYPRODUCTS:
        clean = item.rstrip("/")
        if clean.startswith("*."):
            if norm.endswith(clean[1:]):
                return True
        elif clean in parts:
            return True
    return False


def _count_diff_lines(diff_text: str) -> tuple[int, int]:
    added = 0
    removed = 0
    for line in diff_text.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def _safe_read_lines(path: Path) -> list[str] | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) > MAX_FILE_BYTES or b"\x00" in raw[:4096]:
        return None
    return raw.decode("utf-8", "replace").splitlines(keepends=True)


def _git(args: list[str], cwd: Path) -> tuple[int, str]:
    git = shutil.which("git")
    if not git:
        return 127, ""
    try:
        res = subprocess.run(
            [
                git,
                "-c", "core.autocrlf=false",
                "-c", "core.quotepath=false",
                "-c", "core.fileMode=false",
                *args,
            ],
            cwd=cwd,
            capture_output=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode, res.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _split_git_diff(raw_diff: str) -> dict[str, str]:
    by_path: dict[str, list[str]] = {}
    current_path: str | None = None
    for line in raw_diff.splitlines(keepends=True):
        if line.startswith("diff --git "):
            # Parse "diff --git a/<path> b/<path>"
            parts = line.strip().split(" b/", 1)
            current_path = _norm_rel(parts[1]) if len(parts) == 2 else None
            if current_path:
                by_path[current_path] = [line]
        elif current_path is not None:
            by_path[current_path].append(line)
    return {k: "".join(v) for k, v in by_path.items()}


def _collect_project_git(project: Path) -> tuple[str, list[dict]]:
    rc_head, _ = _git(["rev-parse", "--verify", "HEAD"], project)
    diff_args = ["diff", "--no-color", "-U3", "HEAD"] if rc_head == 0 else ["diff", "--no-color", "-U3"]
    _, raw_diff = _git(diff_args, project)
    diff_map = _split_git_diff(raw_diff)

    rc_st, raw_st = _git(["status", "--porcelain", "-uall"], project)
    if rc_st != 0:
        return "project-git", []

    entries: list[dict] = []
    seen: set[str] = set()
    for line in raw_st.splitlines():
        if len(line) < 4:
            continue
        code = line[:2]
        rel = line[3:].strip()
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1].strip()
        rel = _norm_rel(rel.strip('"'))
        if not rel or rel in seen or _is_ignored(rel):
            continue
        seen.add(rel)

        status = "A" if "?" in code or "A" in code else "D" if "D" in code else "M"
        diff_text = diff_map.get(rel, "")
        if not diff_text and status == "A":
            target = project / rel
            lines = _safe_read_lines(target)
            if lines is not None:
                diff_text = "".join(
                    difflib.unified_diff(
                        [],
                        lines,
                        fromfile="/dev/null",
                        tofile=f"b/{rel}",
                        n=3,
                    )
                )
            elif target.is_file():
                diff_text = f"Binary or large new file: {rel} ({target.stat().st_size} bytes)\n"
        entries.append({"path": rel, "status": status, "diff": diff_text})
    return "project-git", entries


def _collect_snapshot_git(project: Path, workspace: Path) -> tuple[str, list[dict]]:
    snap_git = workspace / "snapshots/.git"
    if not snap_git.is_dir():
        return "none", []
    base = ["--git-dir", str(snap_git), "--work-tree", str(project)]
    rc, raw_diff = _git([*base, "diff", "--no-color", "-U3"], project)
    if rc != 0:
        return "snapshot", []
    diff_map = _split_git_diff(raw_diff)
    _, raw_names = _git([*base, "diff", "--name-status", "--no-renames"], project)
    entries: list[dict] = []
    for line in raw_names.splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        status = parts[0].strip()[:1] or "M"
        rel = _norm_rel(parts[1].strip())
        if _is_ignored(rel):
            continue
        entries.append({"path": rel, "status": status, "diff": diff_map.get(rel, "")})
    return "snapshot", entries


def _collect_undone(project: Path, workspace: Path, job_id: str | None) -> list[dict]:
    if not job_id:
        return []
    job_root = workspace / "project-jobs" / job_id
    if not job_root.is_dir():
        return []
    undone_dirs = sorted(
        (p for p in job_root.glob("*/session-*/undone") if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    items: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for udir in undone_dirs[:4]:
        gen = udir.parent.parent.name
        lane = udir.parent.name.removeprefix("session-")
        for saved in sorted(p for p in udir.rglob("*") if p.is_file()):
            rel = _norm_rel(saved.relative_to(udir).as_posix())
            key = (gen, rel)
            if key in seen:
                continue
            seen.add(key)
            current = project / rel
            cur_lines = _safe_read_lines(current) if current.is_file() else []
            saved_lines = _safe_read_lines(saved)
            if cur_lines is not None and saved_lines is not None:
                diff_text = "".join(
                    difflib.unified_diff(
                        cur_lines,
                        saved_lines,
                        fromfile=f"restored/{rel}",
                        tofile=f"blocked-agent/{rel}",
                        n=3,
                    )
                )
            else:
                diff_text = f"Blocked binary or large file kept at {saved}\n"
            added, removed = _count_diff_lines(diff_text)
            items.append(
                {
                    "path": rel,
                    "generation": gen,
                    "lane": lane,
                    "saved_path": str(saved),
                    "added": added,
                    "removed": removed,
                    "diff": diff_text,
                }
            )
    return items


def collect_diff(
    project: Path,
    workspace: Path,
    job: dict | None = None,
    *,
    max_bytes: int = MAX_TOTAL_DIFF_BYTES,
) -> dict:
    """Return read-only working-tree diffs categorized by plan scope plus undone files."""
    project = Path(project).resolve()
    workspace = Path(workspace).resolve()
    approved = [_norm_rel(f) for f in ((job or {}).get("spec") or {}).get("files", [])]
    approved_set = set(approved)

    if (project / ".git").exists():
        source, raw_entries = _collect_project_git(project)
    else:
        source, raw_entries = _collect_snapshot_git(project, workspace)

    files: list[dict] = []
    used_bytes = 0
    truncated = False
    added_total = 0
    removed_total = 0

    for entry in raw_entries:
        rel = entry["path"]
        diff_text = entry["diff"]
        added, removed = _count_diff_lines(diff_text)
        added_total += added
        removed_total += removed

        encoded_len = len(diff_text.encode("utf-8", "replace"))
        if used_bytes + encoded_len > max_bytes:
            remaining = max(0, max_bytes - used_bytes)
            if remaining > 200:
                diff_text = diff_text[:remaining] + "\n... [diff truncated for terminal responsiveness] ...\n"
            else:
                diff_text = "... [diff truncated; inspect file directly] ...\n"
            truncated = True
        used_bytes += len(diff_text.encode("utf-8", "replace"))

        files.append(
            {
                "path": rel,
                "status": entry["status"],
                "scope": "in_scope" if rel in approved_set else "unscoped",
                "added": added,
                "removed": removed,
                "diff": diff_text,
            }
        )

    undone = _collect_undone(project, workspace, (job or {}).get("id"))
    for item in undone:
        raw_d = item["diff"]
        if used_bytes + len(raw_d.encode("utf-8", "replace")) > max_bytes * 2:
            item["diff"] = raw_d[:4000] + "\n... [undone diff truncated] ...\n"
            truncated = True
        used_bytes += len(item["diff"].encode("utf-8", "replace"))

    return {
        "project": str(project),
        "task_id": (job or {}).get("id") or "",
        "source": source,
        "approved_files": approved,
        "files": files,
        "undone": undone,
        "summary": {
            "changed_count": len(files),
            "in_scope_count": sum(1 for f in files if f["scope"] == "in_scope"),
            "unscoped_count": sum(1 for f in files if f["scope"] == "unscoped"),
            "undone_count": len(undone),
            "added_total": added_total,
            "removed_total": removed_total,
            "truncated": truncated,
        },
    }
