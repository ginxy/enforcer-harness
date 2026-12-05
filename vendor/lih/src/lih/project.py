from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
CHECKS = {"subject", "inventory", "no_skips", "green", "red_proof", "case", "equivalent", "gate"}


class ContractError(ValueError):
    pass


def _unique_pairs(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path: Path) -> dict:
    try:
        if path.stat().st_size > 8_000_000:
            raise ContractError(f"JSON is too large: {path}")
        return json.loads(
            path.read_text(),
            object_pairs_hook=_unique_pairs,
            parse_constant=lambda value: (_ for _ in ()).throw(
                ContractError(f"Non-finite JSON value: {value}")
            ),
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContractError(f"Cannot read {path}: {exc}") from exc


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_path(root: Path, relative: str) -> Path:
    path = Path(relative)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise ContractError(f"Expected a relative, contained path: {relative}")
    resolved = root
    for part in path.parts:
        resolved /= part
        if resolved.is_symlink():
            raise ContractError(f"Symlinks are not accepted in authority/source files: {relative}")
    if not resolved.resolve().is_relative_to(root.resolve()):
        raise ContractError(f"Path escapes root: {relative}")
    return resolved


def validate(value: object, schema: Path) -> None:
    validator = Draft202012Validator(read_json(schema))
    errors = sorted(validator.iter_errors(value), key=lambda error: str(error.path))
    if errors:
        error = errors[0]
        raise ContractError(f"{schema.name} at {list(error.path)}: {error.message}")


@dataclass
class Project:
    root: Path
    path: Path
    config: dict
    contract: dict
    bindings: dict


def load_project(path: Path) -> Project:
    path = path.resolve()
    root = path.parent
    config = read_json(path)
    validate(config, root / "schemas/project.schema.json")
    contract = read_json(safe_path(root, config["contract"]))
    bindings = read_json(safe_path(root, config["bindings"]))
    validate(contract, root / "schemas/contract.schema.json")
    validate(bindings, root / "schemas/bindings.schema.json")
    if "catalog" in config:
        catalog = read_json(safe_path(root, config["catalog"]))
        validate(catalog, root / "schemas/catalog.schema.json")
        paths = [source["path"] for source in catalog["sources"]]
        if len(set(paths)) != len(paths):
            raise ContractError("Catalog source paths must be unique.")
        for source in catalog["sources"]:
            safe_path(root, source["path"])
            if hashlib.sha256(source["content"].encode()).hexdigest() != source["sha256"]:
                raise ContractError(f"Catalog source digest mismatch: {source['path']}")
    rules = {rule["id"]: rule for rule in contract["rules"]}
    if len(rules) != len(contract["rules"]):
        raise ContractError("Rule IDs must be unique.")
    if set(rules) != set(bindings["rules"]):
        raise ContractError("Every rule needs exactly one binding; no orphan bindings are allowed.")
    if "subject" in bindings["observers"]:
        raise ContractError("subject is a reserved, automatically collected observer.")
    visited, visiting = set(), set()

    def visit(identifier: str) -> None:
        if identifier not in rules:
            raise ContractError(f"Unknown dependency: {identifier}")
        if identifier in visiting:
            raise ContractError(f"Cyclic gate dependency at {identifier}")
        if identifier in visited:
            return
        visiting.add(identifier)
        for dependency in rules[identifier]["requires"]:
            visit(dependency)
        visiting.remove(identifier)
        visited.add(identifier)

    for identifier, binding in bindings["rules"].items():
        visit(identifier)
        if "catalog" in config:
            for source in rules[identifier].get("sources", []):
                if source["path"] not in paths:
                    raise ContractError(f"{identifier} cites a source absent from its catalog.")
        if binding["observer"] not in {"subject", *bindings["observers"]}:
            raise ContractError(f"{identifier} has no real observer: {binding['observer']}")
        if binding["check"] in {"case", "gate"} and not binding.get("case"):
            raise ContractError(f"{identifier}: a case check must name its case.")
    for relative in bindings["candidate_files"]:
        safe_path(root, relative)
    for name, observer in bindings["observers"].items():
        if not name or "/" in name or name in {".", ".."}:
            raise ContractError(f"Invalid observer ID: {name}")
        if observer["kind"] in {"workflow", "http", "cockpit"}:
            read_json(safe_path(root, observer["scenarios"]))
        if observer["kind"] == "http":
            ids = [item["id"] for item in observer["implementations"]]
            if len(set(ids)) != len(ids):
                raise ContractError("Implementation IDs must be unique.")
            for implementation in observer["implementations"]:
                for mutation in implementation["mutations"]:
                    if mutation["file"] not in bindings["candidate_files"]:
                        raise ContractError("A mutation must target an identified candidate file.")
                    if mutation["find"] == mutation["replace"]:
                        raise ContractError("A red-proof mutation must change the source.")
    return Project(root, path, config, contract, bindings)


def authority_assets(project: Project) -> list[str]:
    assets = {
        project.path.name,
        project.config["contract"],
        project.config["bindings"],
        "tools.json",
    }
    if "catalog" in project.config:
        assets.add(project.config["catalog"])
    for folder, pattern in (
        ("schemas", "*.json"),
        ("policies", "*.rego"),
        ("src/lih", "*.py"),
    ):
        assets.update(
            str(path.relative_to(project.root))
            for path in (project.root / folder).glob(pattern)
            if "_test." not in path.name
        )
    for observer in project.bindings["observers"].values():
        if "scenarios" in observer:
            assets.add(observer["scenarios"])
    return sorted(assets)


def seal(project: Project, output: Path) -> str:
    if output.exists():
        raise ContractError("An authority snapshot is immutable; choose a new output directory.")
    assets = authority_assets(project)
    files = {name: digest(safe_path(project.root, name)) for name in assets}
    output.mkdir(parents=True)
    for name in assets:
        destination = safe_path(output, name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(safe_path(project.root, name), destination)
    write_json(
        output / "manifest.json",
        {
            "version": 1,
            "project": project.path.name,
            "files": files,
        },
    )
    return digest(output / "manifest.json")


def load_authority(directory: Path, pin: str | None = None) -> tuple[Project, str]:
    directory = directory.resolve()
    manifest_path = directory / "manifest.json"
    actual = digest(manifest_path)
    if pin is not None and actual != pin:
        raise ContractError("Authority pin mismatch. Re-sealing cannot change the approved pin.")
    manifest = read_json(manifest_path)
    if manifest.get("version") != 1 or not isinstance(manifest.get("files"), dict):
        raise ContractError("Invalid authority manifest.")
    for name, expected in manifest["files"].items():
        if digest(safe_path(directory, name)) != expected:
            raise ContractError(f"Sealed authority file changed: {name}")
    project = load_project(safe_path(directory, manifest["project"]))
    if set(authority_assets(project)) != set(manifest["files"]):
        raise ContractError("Authority manifest omits required assets or adds unrecognized assets.")
    for path in (ROOT / "src/lih").glob("*.py"):
        relative = str(path.relative_to(ROOT))
        if manifest["files"].get(relative) != digest(path):
            raise ContractError(f"Collector runtime differs from sealed authority: {relative}")
    return project, actual


def source_manifest(candidate: Path, files: list[str]) -> tuple[dict[str, str], str]:
    entries = {}
    for name in sorted(files):
        source = safe_path(candidate, name)
        if not source.is_file() or source.stat().st_size > 5_000_000:
            raise ContractError(f"Missing, non-file, or oversized candidate source: {name}")
        entries[name] = digest(source)
    encoded = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    return entries, hashlib.sha256(encoded).hexdigest()


def copy_candidate(candidate: Path, target: Path, files: list[str]) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name in files:
        destination = safe_path(target, name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(safe_path(candidate, name), destination)


def context(project: Project, focus: str | None, max_chars: int = 2800) -> str:
    rules = {rule["id"]: rule for rule in project.contract["rules"]}
    if focus and focus not in rules:
        raise ContractError(f"Unknown rule: {focus}")
    selected = set(rules) if focus is None else {focus}
    pending = list(selected)
    while pending:
        for dependency in rules[pending.pop()]["requires"]:
            if dependency not in selected:
                selected.add(dependency)
                pending.append(dependency)
    lines = [
        f"LiH contract: {project.contract['name']}",
        "All project rules gate acceptance. This view does not waive omitted rules.",
    ]
    for rule in project.contract["rules"]:
        if rule["id"] in selected:
            dependencies = ",".join(rule["requires"]) or "-"
            lines.append(f"{rule['id']} <- {dependencies}: {rule['statement']}")
    lines.append(
        "Run lih gate for fresh evidence. A report, promise, or narrow green is not acceptance."
    )
    text = "\n".join(lines) + "\n"
    if len(text) > max_chars:
        raise ContractError(
            "Context exceeds the character budget. Select --focus; nothing was cut."
        )
    return text
