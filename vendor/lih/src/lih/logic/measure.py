"""Non-HTTP measures. They only observe and report facts; Rego judges them."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from lih.process import run_command
from lih.project import ContractError

IGNORED_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "node_modules",
}
IGNORED_SUFFIXES = {".pyc", ".sqlite3", ".sqlite3-journal", ".sqlite3-wal", ".sqlite3-shm", ".db"}
SQL = re.compile(
    r"\b(select\s+.+\s+from|insert\s+into|update\s+\w+\s+set|delete\s+from|create\s+table"
    r"|alter\s+table|drop\s+table|create\s+index)\b",
    re.IGNORECASE | re.DOTALL,
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_files(root: Path) -> tuple[dict[str, str], list[str]]:
    """Digest every source file (ignoring caches and databases); also list symlinks."""
    files, links = {}, []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part in IGNORED_DIRS for part in relative.parts):
            continue
        if path.is_symlink():
            links.append(str(relative))
            continue
        if not path.is_file() or path.suffix in IGNORED_SUFFIXES:
            continue
        files[relative.as_posix()] = sha(path.read_bytes())
    return files, links


def source_manifest(root: Path) -> dict[str, str]:
    files, links = source_files(root)
    if links:
        raise ContractError(f"Source symlinks are not supported: {', '.join(links)}")
    return files


def snapshot(source: Path, target: Path) -> dict[str, str]:
    files = source_manifest(source)
    if target.exists():
        shutil.rmtree(target)
    for name in files:
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, destination)
    target.mkdir(parents=True, exist_ok=True)
    if source_manifest(source) != files or source_manifest(target) != files:
        raise ContractError("The candidate changed while its snapshot was being created.")
    return files


def subject(candidate: Path, expected: dict[str, bytes], protected_dirs: list[str]) -> dict:
    files, links = source_files(candidate)
    mismatch, missing = [], []
    for name, content in sorted(expected.items()):
        if name not in files:
            missing.append(name)
        elif files[name] != sha(content):
            mismatch.append(name)
    for name in files:
        if name not in expected and any(name.startswith(d) for d in protected_dirs):
            mismatch.append(f"{name} (unexpected file in an engine-owned directory)")
    mismatch.extend(f"{name} (symlink)" for name in links)
    model_name = "app/generated/model.py"
    model_ok = model_name in files and files[model_name] == sha(expected.get(model_name, b""))
    return {"kernel_mismatch": sorted(mismatch), "missing": missing, "model_matches": model_ok}


def scope(candidate: Path, baseline: dict[str, str], engine_owned: set[str]) -> dict:
    files, _ = source_files(candidate)
    changed = {
        name
        for name in set(files) | set(baseline)
        if name not in engine_owned and files.get(name) != baseline.get(name)
    }
    return {"changed": sorted(changed)}


def _module_exists(root: Path, module: str) -> bool:
    path = root.joinpath(*module.split("."))
    return path.with_suffix(".py").is_file() or (path / "__init__.py").is_file()


def _docstrings(tree: ast.AST) -> set[int]:
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                ids.add(id(body[0].value))
    return ids


def python_facts(root: Path, relative: str, package: str) -> dict:
    text = (root / relative).read_text(errors="replace")
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return {"imports": [], "sql": 0, "calls": [f"<syntax error line {exc.lineno}>"]}
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = package.split(".")
                base = parts[: len(parts) - node.level + 1]
                module = ".".join(base + ([node.module] if node.module else []))
            else:
                module = node.module or ""
            for alias in node.names:
                candidate = f"{module}.{alias.name}"
                if module.startswith("app") and _module_exists(root, candidate):
                    imports.add(candidate)
                else:
                    imports.add(module)
    docs = _docstrings(tree)
    sql = sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docs
        and SQL.search(node.value)
    )
    calls = sorted(
        {
            node.func.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        | {
            node.func.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"__import__", "eval", "exec", "system", "popen"}
        }
    )
    stdlib = set(sys.stdlib_module_names)
    return {
        "imports": [
            {"module": name, "stdlib": name.split(".")[0] in stdlib} for name in sorted(imports)
        ],
        "sql": sql,
        "calls": calls,
    }


def layers(candidate: Path, profile: dict, features: list[str]) -> dict:
    slugs = {feature.replace("-", "_"): feature for feature in features}
    modules = profile["layout"]["modules"]
    files = []
    for path in sorted((candidate / "app/features").rglob("*")):
        relative = path.relative_to(candidate).as_posix()
        if path.is_dir() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        parts = path.relative_to(candidate / "app/features").parts
        if len(parts) == 1:
            continue
        slug, feature, layer = parts[0], slugs.get(parts[0]), "other"
        if feature is not None:
            for name, template in modules.items():
                if template.format(slug=slug) == relative:
                    layer = name
        record = {"path": relative, "layer": layer, "feature": feature or ""}
        if path.suffix == ".py":
            record |= python_facts(candidate, relative, f"app.features.{slug}")
        else:
            record |= {"imports": [], "sql": 0, "calls": []}
        files.append(record)
    for path in sorted((candidate / "tests").rglob("*.py")):
        relative = path.relative_to(candidate).as_posix()
        if path.name == "conftest.py" and path.parent == candidate / "tests":
            continue
        record = {"path": relative, "layer": "tests", "feature": ""}
        files.append(record | python_facts(candidate, relative, "tests"))
    return {"files": files}


def routes(candidate: Path, command: list[str], directory: Path) -> dict:
    log = directory / "routes.log"
    code = run_command(command, candidate, log, 60, stderr_log=directory / "routes.err.log")
    if code:
        tail = (directory / "routes.err.log").read_text(errors="replace")[-1500:]
        return {"error": f"route table command exited {code}: {tail}"}
    try:
        table = json.loads(log.read_text())
    except json.JSONDecodeError as exc:
        return {"error": f"route table is not JSON: {exc}"}
    return {"routes": [{"id": r.get("id"), "module": r.get("module")} for r in table]}


def junit(path: Path) -> list[dict]:
    tests = []
    root = ET.parse(path).getroot()
    for case in root.iter("testcase"):
        outcome = "passed"
        for child in case:
            if child.tag in {"failure", "error", "skipped"}:
                outcome = child.tag
                break
        tests.append(
            {
                "name": case.get("name", ""),
                "classname": case.get("classname", ""),
                "outcome": outcome,
            }
        )
    return tests


def tests(candidate: Path, command: list[str], directory: Path, timeout: int = 600) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    report = directory / "junit.xml"
    final = [part.replace("{junit}", str(report)) for part in command]
    try:
        code = run_command(final, candidate, directory / "pytest.log", timeout)
    except RuntimeError as exc:
        return {"error": str(exc)}
    if not report.is_file():
        tail = (directory / "pytest.log").read_text(errors="replace")[-1500:]
        return {"error": f"the suite produced no report (exit {code}): {tail}"}
    return {"exit_code": code, "tests": junit(report)}


def mutate(source: Path, target: Path, mutant: dict) -> None:
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    path = target / mutant["file"]
    text = path.read_text()
    if text.count(mutant["find"]) != 1:
        raise RuntimeError(f"mutant anchor not found exactly once in {mutant['file']}")
    path.write_text(text.replace(mutant["find"], mutant["replace"]))


def git_head(candidate: Path) -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=candidate,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
