"""Live Working-Tree Diff (`in_scope` vs `unscoped`) & Reverted `undone/` Inspector."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


def latest_undone_dir(workspace_dir: Path | str, task_id: str) -> Path | None:
    """Return the most recent non-empty `undone/` directory for `task_id`, if any."""
    if not task_id:
        return None
    runs_dir = Path(workspace_dir) / "runs" / task_id
    if not runs_dir.is_dir():
        return None
    candidates = [p / "undone" for p in runs_dir.iterdir() if p.is_dir() and (p / "undone").is_dir()]
    candidates.sort(key=lambda p: p.parent.name, reverse=True)
    for cand in candidates:
        if any(f.is_file() for f in cand.rglob("*")):
            return cand
    return None


def collect_diff(
    project: Path | str,
    *,
    approved_files: list[str] | tuple[str, ...] = (),
    undone_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Return structured working-tree diff categorized into `in_scope`, `unscoped`, and `undone`."""
    root = Path(project).resolve()
    allowed = {os.path.normcase(Path(f).as_posix().lstrip("./")) for f in approved_files}
    in_scope: list[dict[str, str]] = []
    unscoped: list[dict[str, str]] = []
    undone: list[dict[str, Any]] = []

    git_bin = shutil.which("git")
    if git_bin and (root / ".git").exists():
        kwargs: dict[str, Any] = {
            "cwd": str(root),
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        st = subprocess.run([git_bin, "status", "--porcelain"], **kwargs)
        for line in st.stdout.splitlines():
            if len(line) < 4:
                continue
            code = line[:2].strip() or "M"
            rel = line[3:].strip().replace("\\", "/")
            if rel == ".enforcer" or rel.startswith(".enforcer/"):
                continue
            diff_res = subprocess.run([git_bin, "diff", "--", rel], **kwargs)
            entry = {"path": rel, "status": code, "diff": diff_res.stdout[:8000]}
            if os.path.normcase(rel) in allowed:
                in_scope.append(entry)
            else:
                unscoped.append(entry)

    if undone_dir and Path(undone_dir).is_dir():
        u_root = Path(undone_dir)
        for p in sorted(u_root.rglob("*")):
            if p.is_file():
                rel = p.relative_to(u_root).as_posix()
                undone.append(
                    {
                        "path": rel,
                        "bytes": p.stat().st_size,
                        "preview": p.read_text(encoding="utf-8", errors="replace")[:2000],
                    }
                )

    return {
        "project": str(root),
        "in_scope": in_scope,
        "unscoped": unscoped,
        "undone": undone,
    }
