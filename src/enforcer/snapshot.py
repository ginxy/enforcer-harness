"""Out-of-tree Git Snapshot: records watched project files before a turn and undoes
any out-of-scope changes afterwards while preserving the agent's version under `undone/`.

Never touches the project's own `.git` directory.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from enforcer.policy import HOOK_FILE

EXCLUDED_DIRS = {".git", ".enforcer", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".venv", "venv"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}


def snapshot_store_dir(project: Path | str) -> Path:
    """Out-of-tree directory for the project's snapshot bare git repo."""
    resolved = str(Path(project).resolve())
    digest = hashlib.sha256(os.path.normcase(resolved).encode("utf-8")).hexdigest()[:16]
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".local" / "share"))
    return base / "EnforcerHarness" / "snapshots" / digest


class SnapshotError(RuntimeError):
    pass


class Snapshot:
    """Manages an isolated git object store outside the project directory."""

    def __init__(self, project: Path | str, store_dir: Path | str):
        self.project = Path(project).resolve()
        self.git_dir = Path(store_dir).resolve() / "snapshot.git"
        self.git_bin = shutil.which("git")
        if not self.git_bin:
            raise SnapshotError("git is required for Snapshot safeguard.")
        self._base_tree: str = ""

    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        cmd = [self.git_bin, f"--git-dir={self.git_dir}", f"--work-tree={self.project}", *args]
        kwargs: dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        res = subprocess.run(cmd, **kwargs)
        if check and res.returncode != 0:
            raise SnapshotError(f"git {' '.join(args)} failed: {res.stderr.strip()}")
        return res

    def _init_repo(self) -> None:
        if not self.git_dir.exists():
            self.git_dir.mkdir(parents=True, exist_ok=True)
            kwargs: dict[str, Any] = {
                "capture_output": True,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
            }
            if hasattr(subprocess, "CREATE_NO_WINDOW"):
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            res = subprocess.run([self.git_bin, "init", "--bare", str(self.git_dir)], **kwargs)
            if res.returncode != 0:
                raise SnapshotError(f"git init --bare failed: {res.stderr.strip()}")
            self._git("config", "user.name", "Enforcer Snapshot")
            self._git("config", "user.email", "snapshot@enforcer.local")
        exclude_file = self.git_dir / "info" / "exclude"
        exclude_file.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            ".git/",
            ".enforcer/",
            "__pycache__/",
            "*.pyc",
            "*.pyo",
            ".pytest_cache/",
            ".mypy_cache/",
            ".ruff_cache/",
            "node_modules/",
            ".venv/",
            "venv/",
            HOOK_FILE,
        ]
        existing = exclude_file.read_text(encoding="utf-8") if exclude_file.exists() else ""
        if ".enforcer/" not in existing.splitlines():
            exclude_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def take(self) -> str:
        """Capture current watched working tree into an out-of-tree git tree object."""
        self._init_repo()
        self._git("add", "-A")
        tree = self._git("write-tree").stdout.strip()
        self._base_tree = tree
        return tree

    def changed_files(self) -> list[dict[str, str]]:
        """List watched files added, modified, or deleted since `take()`."""
        if not self._base_tree:
            return []
        self._git("add", "-A")
        out = self._git("diff-index", "--name-status", self._base_tree).stdout
        changes: list[dict[str, str]] = []
        for line in out.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t", 1)
            if len(parts) == 2:
                status, rel = parts[0].strip(), parts[1].strip().replace("\\", "/")
                changes.append({"status": status, "path": rel})
        return changes

    def restore_unscoped(self, approved_files: list[str] | tuple[str, ...], undone_dir: Path | str) -> list[str]:
        """Restore any changed file outside `approved_files`, saving the agent's copy under `undone_dir`."""
        if not self._base_tree:
            return []
        allowed = {os.path.normcase(Path(f).as_posix().lstrip("./")) for f in approved_files}
        hook_norm = os.path.normcase(HOOK_FILE)
        enforcer_norm = os.path.normcase(".enforcer")
        undone_root = Path(undone_dir)
        reverted: list[str] = []

        for change in self.changed_files():
            rel = change["path"]
            rel_norm = os.path.normcase(rel)
            if (
                rel_norm in allowed
                or rel_norm == hook_norm
                or rel_norm == enforcer_norm
                or rel_norm.startswith(enforcer_norm + "/")
            ):
                continue
            full = self.project / rel
            if full.is_file():
                backup = undone_root / rel
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(full, backup)
            if change["status"] == "A":
                if full.exists():
                    full.unlink()
            else:
                self._git("checkout", self._base_tree, "--", rel)
            reverted.append(rel)
        return sorted(reverted)
