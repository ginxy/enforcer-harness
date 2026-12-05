from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from lih.cockpit import observe_cockpit
from lih.conformance import expand, observe_http
from lih.process import run_command
from lih.project import ContractError, digest, read_json, safe_path, write_json
from lih.workflow import replay


def parse_junit(path: Path, exit_code: int) -> dict:
    if not path.exists():
        raise FileNotFoundError("Required JUnit report was not produced.")
    if path.stat().st_size > 8_000_000:
        raise ContractError("JUnit report exceeds the collection limit.")
    content = path.read_bytes()
    if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
        raise ContractError("JUnit entity declarations are not accepted.")
    root = ET.fromstring(content)
    if root.tag not in {"testsuite", "testsuites"}:
        raise ContractError("Not a JUnit testsuite/testsuites document.")
    cases = list(root.iter("testcase"))
    discovered, executed, passed, skipped, aborted = [], [], [], [], []
    for case in cases:
        name = case.get("name")
        if not name or name in discovered:
            raise ContractError("JUnit testcase names must be nonempty and unique in this suite.")
        discovered.append(name)
        if case.find("skipped") is not None:
            skipped.append(name)
        elif case.find("error") is not None:
            aborted.append(name)
        else:
            executed.append(name)
            if case.find("failure") is None:
                passed.append(name)
    return {
        "discovered": discovered,
        "executed": executed,
        "passed": passed,
        "skipped": skipped,
        "aborted": aborted,
        "exit_code": exit_code,
    }


def artifacts_in(directory: Path, run: Path) -> list[dict]:
    result = []
    for path in sorted(directory.rglob("*")):
        if (
            path.is_file()
            and not path.is_symlink()
            and "candidate" not in path.relative_to(directory).parts
            and "__pycache__" not in path.parts
        ):
            result.append({"path": str(path.relative_to(run)), "sha256": digest(path)})
    return result


def observe(
    name: str,
    config: dict,
    root: Path,
    candidate: Path,
    directory: Path,
    files: list[str],
    run: Path,
) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    state, summary, facts = "OBSERVED", "Collected by the sealed observer.", {}
    try:
        if config["kind"] == "junit":
            report = directory / "junit.xml"
            report.unlink(missing_ok=True)
            command = expand(config["command"], candidate, directory, sys.executable)
            write_json(directory / "command.json", {"argv": command})
            code = run_command(command, candidate, directory / "runner.log", config["timeout"])
            facts = parse_junit(report, code)
            summary = f"Runner exit {code}; {len(facts['passed'])} passed."
        elif config["kind"] == "http":
            facts = observe_http(
                config,
                candidate,
                directory,
                read_json(safe_path(root, config["scenarios"])),
                files,
                sys.executable,
            )
            summary = "Live loopback HTTP, real SQLite, and controlled source mutations."
        elif config["kind"] == "workflow":
            facts = replay(read_json(safe_path(root, config["scenarios"])))
            summary = "Live calls to the concrete revision-bound transition boundary."
        elif config["kind"] == "cockpit":
            facts = observe_cockpit(
                config, candidate, directory, read_json(safe_path(root, config["scenarios"]))
            )
            summary = "Unmodified YORA gate, unfiltered, on a private committed Git snapshot."
        elif config["kind"] == "unavailable":
            state, summary = "UNKNOWN", config["reason"]
        else:
            raise ContractError(f"No collector for observer kind: {config['kind']}")
    except FileNotFoundError as exc:
        state, summary = "UNKNOWN", f"{name}: {exc}"
    except (OSError, ValueError, RuntimeError, KeyError, ET.ParseError) as exc:
        state, summary = "ERROR", f"{name}: {exc}"
    write_json(
        directory / "observation.json",
        {
            "state": state,
            "summary": summary,
            "facts": facts,
        },
    )
    return {
        "state": state,
        "summary": summary,
        "facts": facts,
        "artifacts": artifacts_in(directory, run),
    }
