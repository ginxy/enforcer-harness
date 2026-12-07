from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import uuid
from copy import deepcopy
from pathlib import Path

from lih.engine import collect_and_gate
from lih.project import (
    ROOT,
    ContractError,
    Project,
    authority_assets,
    context,
    copy_candidate,
    load_project,
    read_json,
    seal,
    write_json,
)
from lih.render import dashboard


def summary(result: dict) -> None:
    verdict = "ACCEPTED" if result["allow"] else "BLOCKED"
    print(f"{verdict}: {result.get('label', result['name'])}")
    for rule in result["rules"]:
        if rule["status"] != "PASS" or rule["blocked_by"]:
            state = rule["status"] if rule["status"] != "PASS" else "BLOCKED"
            print(f"  {state} {rule['id']}: {rule['reason']}")
    print(f"  evidence: {result['run']}")


def demo(project: Project, output: Path) -> int:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    authority = output / f"authority-{uuid.uuid4().hex[:8]}"
    seal(project, authority)
    runs = []
    with tempfile.TemporaryDirectory(prefix="lih-demo-") as directory:
        for variant, label in [
            ("intact", "Guard intact"),
            ("leak", "Ownership removed"),
            ("hidden", "Everything hidden"),
        ]:
            candidate = Path(directory) / variant
            copy_candidate(ROOT / "examples/chat", candidate, project.bindings["candidate_files"])
            if variant != "intact":
                for relative, old, new in (
                    [
                        ("python/server.py", "ENFORCE_OWNER = True", "ENFORCE_OWNER = False"),
                        (
                            "node/server.mjs",
                            "const ENFORCE_OWNER = true;",
                            "const ENFORCE_OWNER = false;",
                        ),
                    ]
                    if variant == "leak"
                    else [
                        ("python/server.py", "READS_ENABLED = True", "READS_ENABLED = False"),
                        (
                            "node/server.mjs",
                            "const READS_ENABLED = true;",
                            "const READS_ENABLED = false;",
                        ),
                    ]
                ):
                    path = candidate / relative
                    content = path.read_text()
                    if content.count(old) != 1:
                        raise ContractError("The demo source mutation no longer has one target.")
                    path.write_text(content.replace(old, new))
            result = collect_and_gate(authority, candidate, output / "runs")
            result["label"] = label
            runs.append(result)
            summary(result)
    if [run["allow"] for run in runs] != [True, False, False]:
        raise ContractError("The demonstration failed its positive/negative acceptance contract.")
    write_json(output / "report.json", runs)
    dashboard(project, runs, output / "index.html")
    (output / "agent-context.txt").write_text(context(project, None))
    print(f"\nOpen: {output / 'index.html'}")
    return 0


def scaffold(project: Project, destination: Path) -> None:
    if project.bindings["observers"].get("tests", {}).get("kind") != "junit":
        raise ContractError("init needs the bundled JUnit starter, not a captured YORA project.")
    if destination.exists():
        raise ContractError(
            "Scaffolding requires a new directory; existing work is never overwritten."
        )
    destination.mkdir(parents=True)
    for relative in authority_assets(project):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(project.root / relative, target)
    contract = {
        "version": 1,
        "name": destination.name,
        "description": "Bind your real source inventory and test cases before sealing.",
        "rules": project.contract["rules"][:4],
    }
    bindings = {
        "version": 1,
        "candidate_files": ["replace_with_your_source.py"],
        "observers": {"tests": deepcopy(project.bindings["observers"]["tests"])},
        "rules": {rule["id"]: project.bindings["rules"][rule["id"]] for rule in contract["rules"]},
    }
    bindings["observers"]["tests"]["required_cases"] = ["replace_with_your_required_test"]
    write_json(destination / project.config["contract"], contract)
    write_json(destination / project.config["bindings"], bindings)
    print(f"Created {destination}. This starter BLOCKS until real sources and tests are bound.")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="lih",
        description="Executable contracts. Fresh observations. No partial acceptance.",
    )
    commands = result.add_subparsers(dest="command", required=True)
    for name in ("check", "context", "seal", "demo", "init"):
        command = commands.add_parser(name)
        if name != "demo":
            command.add_argument("--project", type=Path, default=ROOT / "project.json")
        if name == "context":
            command.add_argument("--focus")
            command.add_argument("--max-chars", type=int, default=2800)
        if name == "seal":
            command.add_argument("--output", type=Path, required=True)
        if name == "demo":
            command.add_argument("--output", type=Path, default=ROOT / "build/demo")
        if name == "init":
            command.add_argument("destination", type=Path)
    gate = commands.add_parser("gate", help="Collect fresh evidence, then allow or refuse.")
    gate.add_argument("--authority", type=Path, required=True)
    gate.add_argument("--candidate", type=Path, required=True)
    gate.add_argument("--output", type=Path, default=ROOT / "build/runs")
    gate.add_argument("--pin", help="Externally approved manifest SHA-256.")
    gate.add_argument("--require-pin", action="store_true")
    report = commands.add_parser(
        "report", help="Render stored evidence; never authorize an action."
    )
    report.add_argument("run", type=Path)
    report.add_argument("--output", type=Path, required=True)
    yora = commands.add_parser(
        "yora", help="Capture real cockpit content and execute its canonical gate read-only."
    )
    yora.add_argument("--cockpit", type=Path, default=ROOT.parent / "cockpit")
    yora.add_argument("--output", type=Path, default=ROOT / "build/yora")
    from lih.logic.commands import register

    register(commands)
    from lih.enforcer import register as register_enforcer

    register_enforcer(commands)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "enforcer":
            from lih.enforcer import dispatch as dispatch_enforcer

            return dispatch_enforcer(args)
        from lih.logic.commands import V2, dispatch

        if args.command in V2:
            return dispatch(args)
        if args.command == "yora":
            from lih.yora import integrate

            project, result = integrate(args.cockpit, args.output)
            summary(result)
            print(f"\nProject: {project.path}\nOpen: {args.output.resolve() / 'index.html'}")
            print("Unknown product/live-review observations block; this is not merge approval.")
            return 0 if result["allow"] else 1
        if args.command == "gate":
            result = collect_and_gate(
                args.authority,
                args.candidate,
                args.output,
                args.pin,
                args.require_pin,
            )
            summary(result)
            return 0 if result["allow"] else 1
        if args.command == "report":
            result = read_json(args.run / "decision.json")
            result["run"] = str(args.run.resolve())
            evidence = read_json(args.run / "input.json")
            project = Project(
                args.run,
                args.run / "input.json",
                {"name": result["name"]},
                evidence["contract"],
                evidence["bindings"],
            )
            dashboard(project, [result], args.output)
            print(f"Historical report only: {args.output}")
            return 0
        project = load_project(getattr(args, "project", ROOT / "project.json"))
        if args.command == "check":
            print("Structurally valid: all rules are bound; dependencies are acyclic.")
            print("No evidence was collected. This is not acceptance.")
        elif args.command == "context":
            print(context(project, args.focus, args.max_chars), end="")
        elif args.command == "seal":
            pin = seal(project, args.output)
            print(f"Authority snapshot: {args.output}\nSHA-256: {pin}")
            print("Sealing records identity, not human approval or OS isolation.")
        elif args.command == "demo":
            return demo(project, args.output)
        elif args.command == "init":
            scaffold(project, args.destination)
        return 0
    except (ContractError, OSError, subprocess.SubprocessError) as exc:
        print(f"ERROR / BLOCKED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
