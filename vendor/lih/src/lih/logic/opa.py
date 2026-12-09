"""Pinned OPA evaluation for the v2 logic policies (pure builtins only)."""

from __future__ import annotations

import json
import os
import platform
import subprocess
from pathlib import Path

from lih.project import ROOT, ContractError, digest, read_json

IMPURE = {
    "http.send",
    "net.lookup_ip_addr",
    "opa.runtime",
    "time.now_ns",
    "rand.intn",
    "uuid.rfc4122",
    "uuid.parse",
    "trace",
    "print",
    "internal.print",
    "io.jwt.decode_verify",
    "providers.aws.sign_req",
}


def binary() -> Path:
    path = ROOT / ".tools" / ("opa.exe" if os.name == "nt" else "opa")
    spec = read_json(ROOT / "tools.json")["opa"]
    machine = platform.machine().lower()
    machine = {"aarch64": "arm64", "x86_64": "amd64", "amd64": "amd64"}.get(machine, machine)
    asset = spec["assets"].get(f"{platform.system().lower()}-{machine}")
    if not path.is_file() or asset is None or digest(path) != asset["sha256"]:
        raise ContractError("Missing or untrusted OPA binary. Run bash scripts/setup.sh.")
    return path


def capabilities() -> Path:
    opa = binary()
    cache = ROOT / "build/.cache" / f"opa-capabilities-{digest(opa)[:12]}.json"
    if cache.is_file():
        return cache
    document = json.loads(
        subprocess.check_output([str(opa), "capabilities", "--current"], timeout=20)
    )
    document["builtins"] = [item for item in document["builtins"] if item["name"] not in IMPURE]
    cache.parent.mkdir(parents=True, exist_ok=True)
    temporary = cache.with_suffix(f".{id(document)}.tmp")
    temporary.write_text(json.dumps(document))
    temporary.replace(cache)
    return cache


def policies(rego_dir: Path) -> list[str]:
    files = sorted(p for p in rego_dir.glob("*.rego") if not p.name.endswith("_test.rego"))
    if not files:
        raise ContractError(f"No policies in {rego_dir}")
    return [argument for path in files for argument in ("--data", str(path))]


def evaluate(query: str, document: dict, rego_dir: Path, *, timeout: int = 60) -> object:
    """Evaluate one query; exactly one defined result is required (fail closed)."""
    result = subprocess.run(
        [
            str(binary()),
            "eval",
            "--format=json",
            "--strict-builtin-errors",
            "--capabilities",
            str(capabilities()),
            *policies(rego_dir),
            "--stdin-input",
            query,
        ],
        input=json.dumps(document, allow_nan=False),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        raise ContractError(f"OPA refused {query}: {(result.stderr or result.stdout)[:2000]}")
    try:
        values = json.loads(result.stdout).get("result", [])
        if len(values) != 1 or len(values[0]["expressions"]) != 1:
            raise ValueError("expected exactly one defined result")
        return values[0]["expressions"][0]["value"]
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise ContractError(f"Undefined or malformed result for {query}: {exc}") from exc
