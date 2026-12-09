"""Remember the project's files before a turn, and undo what the turn was not allowed to change.

The snapshot lives in a git store of its own outside the project. The project's own
repository, index and branches are never touched. Files the project's .gitignore
excludes are not watched.
"""

import shutil
import subprocess
from pathlib import Path

from eh.policy import HOOK_FILE


# Left behind by running a check, never by an edit. They are not watched.
BYPRODUCTS = ("__pycache__/", "*.pyc", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", "node_modules/", ".git/")


class SnapshotError(RuntimeError):
    pass


class Snapshot:
    def __init__(self, project, store):
        self.project = Path(project)
        self.store = Path(store)
        self.git = shutil.which("git")

    def _run(self, *arguments):
        if not self.git:
            raise SnapshotError("git is not installed, so file changes cannot be compared or undone.")
        result = subprocess.run(
            [self.git, "--git-dir", str(self.store / ".git"), "--work-tree", str(self.project),
             "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "-c", "core.fileMode=false",
             "-c", "core.longpaths=true", "-c", "core.quotepath=false", "-c", "advice.addEmbeddedRepo=false",
             *arguments],
            cwd=self.project, capture_output=True, timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise SnapshotError(result.stderr.decode("utf-8", "replace").strip()[-400:] or "git failed")
        return result.stdout

    def take(self):
        """Record every watched file. Returns the name of this record."""
        if not (self.store / ".git").is_dir():
            self.store.mkdir(parents=True, exist_ok=True)
            if not self.git:
                raise SnapshotError("git is not installed, so file changes cannot be compared or undone.")
            subprocess.run([self.git, "init", "--quiet", str(self.store)], check=True, capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            (self.store / ".git/info").mkdir(exist_ok=True)
            (self.store / ".git/info/exclude").write_text(
                "/" + HOOK_FILE + "\n" + "".join(name + "\n" for name in BYPRODUCTS), encoding="utf-8")
        self._run("add", "-A", ".")
        return self._run("write-tree").decode().strip()

    def changed(self, record):
        """(status, path) for each file that differs from the record. A added, M modified, D deleted."""
        self._run("add", "-A", ".")
        fields = self._run("diff-index", "--cached", "--name-status", "--no-renames", "-z", record).decode(
            "utf-8", "replace").split("\0")
        return [(fields[i], fields[i + 1]) for i in range(0, len(fields) - 1, 2)]

    def undo(self, record, changes, keep):
        """Put the listed files back. The turn's version of each is kept under `keep` first."""
        keep = Path(keep)
        undone = []
        for status, name in changes:
            current = self.project / name
            if status in ("A", "M") and current.is_file():
                saved = keep / name
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(current, saved)
            if status == "A":
                current.unlink(missing_ok=True)
            else:
                self._run("checkout", record, "--", name)
            undone.append(name)
        return undone
