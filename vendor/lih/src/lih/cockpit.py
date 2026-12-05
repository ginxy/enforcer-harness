from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from lih.process import run_command
from lih.project import ContractError, digest, read_json, safe_path, write_json

GATE = "scripts/ci/hook-checks.sh"
TRACE = re.compile(r"^\++LIH:(.*):([^:]+):[0-9]+: (.*)$")


def git(root: Path, *args: str, env: dict | None = None, strip: bool = True) -> str:
    result = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(root), *args],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    if result.returncode:
        raise ContractError(f"Git snapshot operation failed ({args[0]}): {result.stderr.strip()}")
    return result.stdout.strip() if strip else result.stdout


def gate_cases(
    trace: Path, output: str, code: int | None, stages: list[str], gate: Path
) -> list[dict]:
    visited, errors, active = [], {stage: [] for stage in stages}, None
    valid = True
    with trace.open(errors="replace") as stream:
        for line in stream:
            match = TRACE.match(line.rstrip("\n"))
            if not match or match[1] != str(gate):
                continue
            function, command = match[2], match[3]
            if function == "main" and (command.startswith("want ") or command == "want_suites"):
                stage = "suites" if command == "want_suites" else command.removeprefix("want ")
                if stage not in errors or stage in visited:
                    valid = False
                    continue
                active = stage
                visited.append(stage)
            elif command.startswith("_hc_record_error "):
                if active is None:
                    valid = False
                else:
                    errors[active].append(command.removeprefix("_hc_record_error "))
    green = "\u2713 CI hook-checks passed." in output.splitlines()
    red = re.search(r"^\u2717 CI hook-checks failed \((\d+) error\(s\)\)\.$", output, re.M)
    recorded = sum(len(items) for items in errors.values())
    completed = (
        valid
        and visited == stages
        and (
            (code == 0 and green and recorded == 0)
            or (code == 1 and red is not None and int(red[1]) == recorded and recorded > 0)
        )
    )
    cases = []
    for stage in stages:
        if not completed:
            state, reason = "UNKNOWN", "No complete, attributable canonical gate verdict."
        elif errors[stage]:
            state, reason = "FAIL", "\n".join(errors[stage])
        else:
            state = "PASS"
            reason = "Canonical unfiltered stage completed; original scope and exclusions apply."
        cases.append({"id": stage, "status": state, "reason": reason})
    cases.append(
        {
            "id": "unfiltered",
            "status": ("PASS" if code == 0 else "FAIL") if completed else "ERROR",
            "reason": (
                f"Canonical unfiltered gate exit {code}; all {len(stages)} stages attributed."
                if completed
                else "Missing, interrupted, or inconsistent full-gate measurement; inspect logs."
            ),
        }
    )
    return cases


CLAIM_DRIVER = """
import json, runpy, sys
from pathlib import Path
root, destination = map(Path, sys.argv[1:])
module = runpy.run_path(str(root / 'scripts/ci/live-work-claim-checks.py'))
data = json.loads(module['FIXTURES'].read_text())
bodies = module['check_note_bodies'](data)
traces = []
for scenario in data['scenarios']:
    if scenario.get('resolve_live'):
        continue
    notes = sorted(module['scenario_notes'](scenario, bodies), key=lambda note: note['id'])
    steps = []
    for index, event in enumerate(notes):
        before = module['active_claims'](notes[:index])
        after = module['active_claims'](notes[:index + 1])
        holder = lambda claims: claims[0]['token'] if claims else 'none'
        steps.append({
            'actor': event['token'], 'action': event['kind'],
            'description': 'note ' + str(event['id']) + ': owner ' + holder(before)
                + ' -> ' + holder(after) + '; active tokens '
                + str([claim['token'] for claim in after]),
        })
    actual = module['resolve']({**scenario, 'notes': notes})
    passed = all(actual.get(key) == value for key, value in scenario['expect'].items())
    traces.append({'name': scenario['name'], 'steps': steps, 'passed': passed,
                   'observed': actual, 'expected': scenario['expect']})
destination.write_text(json.dumps({'traces': traces}))
"""


def observe_cockpit(config: dict, candidate: Path, directory: Path, expected: dict) -> dict:
    snapshot = read_json(candidate / "repository.json")
    if snapshot != expected["repository"]:
        raise ContractError("The Git snapshot does not match the reviewed YORA source identity.")
    with tempfile.TemporaryDirectory(prefix="lih-yora-run-") as temporary:
        scratch = Path(temporary)
        bundle = scratch / "repository.bundle"
        with bundle.open("wb") as stream:
            for name in snapshot["parts"]:
                stream.write(safe_path(candidate, name).read_bytes())
        if digest(bundle) != snapshot["sha256"]:
            raise ContractError("Git bundle digest mismatch.")
        home, repo = scratch / "home", scratch / "cockpit"
        home.mkdir()
        repo.mkdir()
        compose = shutil.which("docker-compose")
        if compose:
            plugin = home / ".docker/cli-plugins/docker-compose"
            plugin.parent.mkdir(parents=True)
            plugin.symlink_to(Path(compose).resolve())
        env = {
            "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}",
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "TMPDIR": str(scratch) + os.sep,
            "LANG": "en_US.UTF-8",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "file",
            "HOOK_CHECKS_JOBS": "4",
        }
        git(repo, "init", "--quiet", env=env)
        git(repo, "fetch", "--quiet", str(bundle), "HEAD", "refs/remotes/origin/main", env=env)
        git(repo, "update-ref", "refs/remotes/origin/main", snapshot["base_revision"], env=env)
        git(repo, "checkout", "--quiet", "--detach", snapshot["revision"], env=env)
        # A local bundle is not a freshness oracle. Never let it impersonate GitLab.
        git(repo, "remote", "add", "origin", "lih-offline://live-remote-not-observed", env=env)
        gate = safe_path(repo, GATE)
        if digest(gate) != expected["gate_sha256"]:
            raise ContractError("The candidate replaced the canonical YORA gate.")
        trace_setup = directory / "tracing-env.sh"
        trace_setup.write_text(
            "unset BASH_ENV\n"
            "PS4='+LIH:${BASH_SOURCE[0]}:${FUNCNAME[0]:-main}:${LINENO}: '\n"
            "export -n PS4\n"
        )
        write_json(
            directory / "command.json",
            {
                "argv": ["bash", "-x", str(gate)],
                "revision": git(repo, "rev-parse", "HEAD", env=env),
                "base_revision": snapshot["base_revision"],
                "network": "External Git transports disabled; no live freshness claim.",
                "environment": env,
                "trace_setup": str(trace_setup),
                "compose_plugin": str(Path(compose).resolve()) if compose else None,
            },
        )
        log, trace = directory / "gate.log", directory / "gate-trace.log"
        traced = {
            **env,
            "BASH_ENV": str(trace_setup),
        }
        try:
            code = run_command(
                ["bash", "-x", str(gate)],
                repo,
                log,
                config["timeout"],
                env=traced,
                stderr_log=trace,
            )
        except RuntimeError as exc:
            code = None
            with log.open("a") as output:
                output.write(f"\n{exc}\n")
        output = log.read_text(errors="replace")
        cases = gate_cases(trace, output, code, expected["stages"], gate)
        canonical_logs = safe_path(repo, ".hook-checks-logs")
        if canonical_logs.is_dir():
            saved = directory / "canonical-suite-logs"
            saved.mkdir()
            for path in sorted(canonical_logs.iterdir()):
                if path.is_file() and not path.is_symlink():
                    shutil.copyfile(path, saved / path.name)
        baseline = {case["id"]: case["status"] for case in cases}
        proofs = []
        for stage, relative, addition, needle in (
            (
                "context-floor",
                "AGENTS.md",
                "\n" + "LiH controlled instruction-floor growth.\n" * 8000,
                "instruction floor grew past its baseline",
            ),
            (
                "conflicts",
                "README.md",
                "\n<<<<<<< LIH-CONTROLLED-RED-PROOF\n",
                "unresolved merge-conflict marker(s) committed",
            ),
        ):
            target = safe_path(repo, relative)
            original = target.read_bytes()
            try:
                target.write_bytes(original + addition.encode())
                proof_log = directory / f"red-{stage}.log"
                proof_code = run_command(["bash", str(gate), stage], repo, proof_log, 120, env=env)
                setup_ok = baseline.get(stage) == "PASS"
                proofs.append(
                    {
                        "gate": stage,
                        "mutation": f"Append controlled defect to {relative}",
                        "original_sha256": hashlib.sha256(original).hexdigest(),
                        "mutated_sha256": digest(target),
                        "setup_ok": setup_ok,
                        "exit_code": proof_code,
                        "expected_signal": needle,
                        "detected": setup_ok
                        and proof_code == 1
                        and needle in proof_log.read_text(errors="replace"),
                    }
                )
            finally:
                target.write_bytes(original)
        cases.append(
            {
                "id": "red-proofs",
                "status": "PASS" if all(proof["detected"] for proof in proofs) else "FAIL",
                "reason": "Both real gates must detect intended defects on healthy baselines.",
            }
        )
        trace_report = directory / "claim-traces.json"
        trace_code = run_command(
            [sys.executable, "-c", CLAIM_DRIVER, str(repo), str(trace_report)],
            repo,
            directory / "claim-replay.log",
            30,
            env=env,
        )
        traces = read_json(trace_report)["traces"] if trace_code == 0 else []
        cases.append(
            {
                "id": "claim-replay",
                "status": "PASS"
                if traces and all(trace["passed"] for trace in traces)
                else "ERROR",
                "reason": "Canonical fixture histories replay through YORA's real claim resolver.",
            }
        )
        return {
            "revision": snapshot["revision"],
            "base_revision": snapshot["base_revision"],
            "exit_code": code,
            "failed_suites": re.findall(r"^ERROR: ([^ \n]+) failed:", output, re.M),
            "cases": cases,
            "red_proofs": proofs,
            "traces": traces,
            "scope_notices": [
                line
                for line in output.splitlines()
                if any(
                    word in line
                    for word in (
                        "DEMOTED",
                        "NOT RUN",
                        "SKIP",
                        "\u2298",
                        "unprovable",
                        "UNREAD",
                        "note:",
                    )
                )
            ],
        }
