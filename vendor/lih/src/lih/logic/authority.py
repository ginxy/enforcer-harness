"""Seal and load the v2 authority: map, laws, profile, policies, schemas and engine code."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from lih.logic.model import Bundle, lint, load_bundle
from lih.project import ROOT, ContractError, digest, read_json, write_json

ENGINE_CODE = ["src/lih/project.py", "src/lih/process.py"]


def engine_files() -> list[str]:
    files = sorted(str(path.relative_to(ROOT)) for path in (ROOT / "src/lih/logic").glob("*.py"))
    return [*ENGINE_CODE, *files]


def _tree(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    )


def seal(map_path: Path, output: Path) -> str:
    """Copy every approved input into output/, write a digest manifest, return its pin."""
    bundle = load_bundle(map_path)
    errors = lint(bundle)
    if errors:
        raise ContractError("The map does not lint:\n  " + "\n  ".join(errors))
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    shutil.copy2(map_path, output / "map.json")
    for name in bundle.libraries:
        target = output / "logic/laws" / f"{name}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "logic/laws" / f"{name}.json", target)
    for source in [*(ROOT / "logic/rego").glob("*.rego"), *(ROOT / "logic/schemas").glob("*.json")]:
        if source.name.endswith("_test.rego"):
            continue
        target = output / source.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    profile = ROOT / "profiles" / bundle.map["profile"]
    shutil.copytree(
        profile,
        output / "profiles" / bundle.map["profile"],
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    files = {str(path.relative_to(output)): digest(path) for path in _tree(output)}
    manifest = {
        "kind": "lih-v2-authority",
        "files": files,
        "engine": {name: digest(ROOT / name) for name in engine_files()},
    }
    write_json(output / "manifest.json", manifest)
    return pin_of(output)


def pin_of(directory: Path) -> str:
    return hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest()


def load(directory: Path, pin: str) -> Bundle:
    """Load the sealed authority, refusing any drift in inputs or engine code."""
    if pin_of(directory) != pin:
        raise ContractError("Authority manifest does not match the pinned digest.")
    manifest = read_json(directory / "manifest.json")
    present = {
        str(path.relative_to(directory))
        for path in _tree(directory)
        if path.name != "manifest.json"
    }
    if present != set(manifest["files"]):
        raise ContractError("Authority contains unexpected or missing files.")
    for name, expected in manifest["files"].items():
        if digest(directory / name) != expected:
            raise ContractError(f"Authority file changed after sealing: {name}")
    for name, expected in manifest["engine"].items():
        if not (ROOT / name).is_file() or digest(ROOT / name) != expected:
            raise ContractError(f"Engine code changed after sealing: {name} (re-seal deliberately)")
    if set(manifest["engine"]) != set(engine_files()):
        raise ContractError("Engine module set changed after sealing.")
    return load_bundle(directory / "map.json", directory)
