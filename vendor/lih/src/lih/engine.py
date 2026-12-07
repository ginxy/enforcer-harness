from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from lih.observers import observe
from lih.project import (
    ROOT,
    ContractError,
    Project,
    copy_candidate,
    digest,
    load_authority,
    read_json,
    source_manifest,
    validate,
    write_json,
)

BUILTINS = {
    "count",
    "eq",
    "equal",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
    "object.get",
    "object.keys",
    "object.union",
    "sort",
    "sprintf",
    "graph.reachable",
    "internal.member_2",
    "internal.member_3",
    "is_array",
    "is_object",
    "is_number",
    "is_boolean",
    "is_string",
}


def opa_path(project: Project) -> Path:
    path = ROOT / ".tools" / ("opa.exe" if os.name == "nt" else "opa")
    spec = read_json(project.root / "tools.json")["opa"]
    machine = platform.machine().lower()
    machine = {"aarch64": "arm64", "x86_64": "amd64", "amd64": "amd64"}.get(machine, machine)
    asset = spec["assets"].get(f"{platform.system().lower()}-{machine}")
    if not path.is_file() or asset is None or digest(path) != asset["sha256"]:
        raise ContractError("Missing or untrusted OPA binary. Run bash scripts/setup.sh.")
    return path


def evaluate(project: Project, evidence: dict, directory: Path) -> dict:
    validate(evidence, project.root / "schemas/evidence.schema.json")
    binary = opa_path(project)
    directory.mkdir(parents=True, exist_ok=True)
    input_path = directory / "input.json"
    write_json(input_path, evidence)
    capabilities = json.loads(
        subprocess.check_output(
            [str(binary), "capabilities", "--current"],
            timeout=10,
        )
    )
    capabilities["builtins"] = [
        item for item in capabilities["builtins"] if item["name"] in BUILTINS
    ]
    capabilities_path = directory / "capabilities.json"
    write_json(capabilities_path, capabilities)
    policies = [
        argument
        for path in sorted((project.root / "policies").glob("*.rego"))
        if not path.name.endswith("_test.rego")
        for argument in ("--data", str(path))
    ]
    result = subprocess.run(
        [
            str(binary),
            "eval",
            "--format=json",
            "--strict-builtin-errors",
            "--capabilities",
            str(capabilities_path),
            *policies,
            "--input",
            str(input_path),
            "data.lih.decision",
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    (directory / "opa.stdout.json").write_text(result.stdout)
    (directory / "opa.stderr.log").write_text(result.stderr)
    if result.returncode:
        raise ContractError(f"OPA refused evaluation: {result.stderr or result.stdout}")
    try:
        values = json.loads(result.stdout)["result"]
        if len(values) != 1 or len(values[0]["expressions"]) != 1:
            raise ValueError("Expected exactly one policy decision.")
        decision = values[0]["expressions"][0]["value"]
        expected = {rule["id"] for rule in project.contract["rules"]}
        if type(decision["allow"]) is not bool:
            raise ValueError("allow must be Boolean.")
        if len(decision["rules"]) != len(expected):
            raise ValueError("The decision omitted a required obligation.")
        if {rule["id"] for rule in decision["rules"]} != expected:
            raise ValueError("Decision obligation IDs do not match the approved contract.")
        if any(
            rule["status"] not in {"PASS", "FAIL", "UNKNOWN", "ERROR"} for rule in decision["rules"]
        ):
            raise ValueError("Invalid obligation status.")
        all_passed = all(
            rule["status"] == "PASS" and not rule["blocked_by"] for rule in decision["rules"]
        )
        if decision["allow"] is not all_passed:
            raise ValueError("Policy allow result is inconsistent with its required obligations.")
        return decision
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise ContractError(f"Undefined, malformed, or incomplete OPA decision: {exc}") from exc


def collect_and_gate(
    authority: Path,
    candidate: Path,
    output: Path,
    pin: str | None = None,
    require_pin: bool = False,
) -> dict:
    if require_pin and not pin:
        raise ContractError("An external authority pin is required at this enforcement boundary.")
    project, authority_digest = load_authority(authority, pin)
    candidate = candidate.resolve()
    if require_pin and authority.resolve().is_relative_to(candidate):
        raise ContractError("Strict enforcement requires authority outside the candidate tree.")
    files = project.bindings["candidate_files"]
    manifest, candidate_digest = source_manifest(candidate, files)
    run = output.resolve() / f"run-{uuid.uuid4().hex[:12]}"
    run.mkdir(parents=True)
    write_json(run / "subject.json", {"files": manifest, "digest": candidate_digest})
    write_json(
        run / "environment.json",
        {
            "python": sys.version,
            "platform": platform.platform(),
            "opa_sha256": digest(opa_path(project)),
            "collector": "lih/0.1.0",
        },
    )
    with tempfile.TemporaryDirectory(prefix="lih-candidate-") as temporary:
        snapshot = Path(temporary)
        copy_candidate(candidate, snapshot, files)
        snapshot_matches = source_manifest(snapshot, files)[1] == candidate_digest
        observations = {
            name: observe(
                name,
                config,
                project.root,
                snapshot,
                run / "observers" / name,
                files,
                run,
            )
            for name, config in project.bindings["observers"].items()
        }
        try:
            unchanged = (
                source_manifest(candidate, files)[1] == candidate_digest
                and source_manifest(snapshot, files)[1] == candidate_digest
            )
        except (ContractError, OSError):
            unchanged = False
    observations["subject"] = {
        "state": "OBSERVED",
        "summary": "Identified source before and after fresh observation.",
        "facts": {"unchanged": unchanged, "snapshot_matches": snapshot_matches},
        "artifacts": [
            {"path": "subject.json", "sha256": digest(run / "subject.json")},
            {"path": "environment.json", "sha256": digest(run / "environment.json")},
        ],
    }
    evidence = {
        "version": 1,
        "context": {
            "candidate_digest": candidate_digest,
            "authority_digest": authority_digest,
            "mode": "externally-pinned" if pin else "local-demonstration",
            "source_files": sorted(files),
        },
        "contract": project.contract,
        "bindings": project.bindings,
        "observations": observations,
    }
    if "catalog" in project.config:
        evidence["catalog"] = read_json(project.root / project.config["catalog"])
    decision = evaluate(project, evidence, run)
    decision.update(
        {
            "context": evidence["context"],
            "run": str(run),
            "created_at": datetime.now(UTC).isoformat(),
            "name": project.config["name"],
            "project_path": str(project.path),
            "observations": observations,
        }
    )
    if "catalog" in evidence:
        decision["catalog"] = evidence["catalog"]
    write_json(run / "decision.json", decision)
    return decision
