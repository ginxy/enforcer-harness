#!/usr/bin/env python3
"""Install only the checksum-pinned OPA executable inside this checkout."""

import hashlib
import json
import os
import platform
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
spec = json.loads((root / "tools.json").read_text())["opa"]
machine = platform.machine().lower()
machine = {"aarch64": "arm64", "x86_64": "amd64", "amd64": "amd64"}.get(machine, machine)
asset = spec["assets"].get(f"{platform.system().lower()}-{machine}")
if asset is None:
    raise SystemExit("Unsupported platform; supply a reviewed OPA asset in tools.json.")
target = root / ".tools" / ("opa.exe" if os.name == "nt" else "opa")
target.parent.mkdir(exist_ok=True)
if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != asset["sha256"]:
    partial = target.with_suffix(".download")
    try:
        subprocess.run(
            [
                "curl",
                "--fail",
                "--location",
                "--silent",
                "--show-error",
                "--max-time",
                "180",
                "--output",
                str(partial),
                f"https://github.com/open-policy-agent/opa/releases/download/v{spec['version']}/{asset['name']}",
            ],
            check=True,
        )
        if hashlib.sha256(partial.read_bytes()).hexdigest() != asset["sha256"]:
            raise SystemExit("OPA checksum mismatch; refusing installation.")
        partial.chmod(0o755)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
subprocess.run([str(target), "version"], check=True)
