from __future__ import annotations

import json
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from lih.process import stop
from lih.project import (
    ContractError,
    copy_candidate,
    digest,
    safe_path,
    source_manifest,
    write_json,
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        raise ContractError("The loopback observer refuses redirects.")


def request(port: int, path: str, actor: str) -> dict:
    if not path.startswith("/") or path.startswith("//"):
        raise ContractError("A scenario must target a relative loopback API path.")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    query = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        headers={"X-Demo-User": actor},
    )
    try:
        response = opener.open(query, timeout=3)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        content = response.read(1_000_001)
        if len(content) > 1_000_000:
            raise ContractError("API response exceeded the observation limit.")
        return {"status": response.code, "body": json.loads(content)}


def expand(command: list[str], candidate: Path, artifacts: Path, python: str) -> list[str]:
    values = {"python": python, "candidate": str(candidate), "artifacts": str(artifacts)}
    try:
        return [argument.format_map(values) for argument in command]
    except (KeyError, ValueError) as exc:
        raise ContractError(f"Invalid command placeholder: {exc}") from exc


def exercise(
    command: list[str], candidate: Path, directory: Path, scenarios: dict, python: str, timeout: int
) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    database = directory / "store.sqlite"
    with sqlite3.connect(database) as connection:
        for statement in scenarios["database"]:
            connection.execute(statement)
    stdout = directory / "server.stdout.log"
    stderr = directory / "server.stderr.log"
    argv = [*expand(command, candidate, directory, python), "--db", str(database)]
    with stdout.open("wb") as out, stderr.open("wb") as err:
        process = subprocess.Popen(
            argv,
            cwd=candidate,
            stdout=out,
            stderr=err,
            start_new_session=True,
        )
        try:
            deadline = time.monotonic() + timeout
            port = None
            while time.monotonic() < deadline:
                first = stdout.read_bytes()[:4096]
                if b"\n" in first:
                    port = json.loads(first.split(b"\n", 1)[0])["port"]
                    if type(port) is not int or not 1 <= port <= 65535:
                        raise ContractError("Invalid server readiness port.")
                    break
                if process.poll() is not None:
                    raise ContractError(f"Server exited before readiness; see {stderr.name}")
                time.sleep(0.02)
            if port is None:
                raise ContractError("Server did not become ready within the deadline.")
            observations, cases = {}, []
            for case in scenarios["cases"]:
                if time.monotonic() >= deadline:
                    raise ContractError("HTTP conformance run exceeded its deadline.")
                if "before" in case:
                    with sqlite3.connect(database) as connection:
                        connection.execute(case["before"])
                if "compare" in case:
                    left, right = case["compare"]
                    passed = observations[left] == observations[right]
                    actual = {"left": observations[left], "right": observations[right]}
                else:
                    actual = request(port, case["path"], case["actor"])
                    observations[case["id"]] = actual
                    passed = actual == case["expected"]
                cases.append(
                    {
                        "id": case["id"],
                        "passed": passed,
                        "actual": actual,
                        "details": "Observed the running API."
                        if passed
                        else f"Expected {case.get('expected', 'identical public errors')}",
                    }
                )
            result = {
                "cases": cases,
                "observations": observations,
                "setup_ok": True,
                "database_sha256": digest(database),
            }
            write_json(directory / "http.json", result)
            return result
        finally:
            stop(process)


def observe_http(
    config: dict, candidate: Path, artifacts: Path, scenarios: dict, files: list[str], python: str
) -> dict:
    cases, proofs, observations, subjects = [], [], [], []
    for implementation in config["implementations"]:
        name = implementation["id"]
        subjects.append(name)
        baseline = exercise(
            implementation["command"],
            candidate,
            artifacts / name / "baseline",
            scenarios,
            python,
            config["timeout"],
        )
        cases.extend({**case, "subject": name} for case in baseline["cases"])
        observations.append(baseline["observations"])
        for mutation in implementation["mutations"]:
            variant_root = artifacts / name / mutation["name"]
            snapshot = variant_root / "candidate"
            copy_candidate(candidate, snapshot, files)
            before = source_manifest(snapshot, files)[1]
            source = safe_path(snapshot, mutation["file"])
            content = source.read_text()
            if content.count(mutation["find"]) != 1:
                proofs.append(
                    {
                        "subject": name,
                        "name": mutation["name"],
                        "expected_case": "foreign-owner-hidden",
                        "source_changed": False,
                        "detected": False,
                        "setup_ok": False,
                        "error": "The controlled mutation no longer has exactly one source target.",
                    }
                )
                continue
            source.write_text(content.replace(mutation["find"], mutation["replace"], 1))
            after = source_manifest(snapshot, files)[1]
            proof = {
                "subject": name,
                "name": mutation["name"],
                "expected_case": "foreign-owner-hidden",
                "source_changed": before != after,
                "base_digest": before,
                "variant_digest": after,
                "detected": False,
                "setup_ok": False,
            }
            try:
                negative = exercise(
                    implementation["command"],
                    snapshot,
                    variant_root / "evidence",
                    scenarios,
                    python,
                    config["timeout"],
                )
                expected = next(
                    case for case in negative["cases"] if case["id"] == "foreign-owner-hidden"
                )
                positive = next(
                    case for case in negative["cases"] if case["id"] == "owner-can-read"
                )
                proof.update(
                    {
                        "setup_ok": negative["setup_ok"],
                        "detected": expected["passed"] is False and positive["passed"] is True,
                        "actual": expected["actual"],
                    }
                )
            except (OSError, ValueError, RuntimeError, StopIteration) as exc:
                proof["error"] = str(exc)
            proofs.append(proof)
    return {
        "subjects": subjects,
        "cases": cases,
        "red_proofs": proofs,
        "equivalent": len(observations) >= 2
        and all(value == observations[0] for value in observations),
    }
