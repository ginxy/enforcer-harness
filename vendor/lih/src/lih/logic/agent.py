"""Agent-facing commands (./lih …). Output is written for an agent to act on."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from lih.logic import gate
from lih.logic.workspace import EXIT_NOTHING, EXIT_REJECTED, Workspace
from lih.project import ContractError, read_json

ORDER = {"ERROR": 0, "FAIL": 1, "UNKNOWN": 2, "BLOCKED": 3, "PASS": 4}


def report(decision: dict, directory: Path, title: str, limit: int = 30) -> str:
    counts = decision["counts"]
    head = ", ".join(
        f"{counts.get(k, 0)} {k}" for k in ("PASS", "FAIL", "ERROR", "BLOCKED", "UNKNOWN")
    )
    lines = [f"{title}: {head}  (run {directory.name})"]
    if decision.get("drift"):
        lines.append(f"REFUSED: {decision['drift']}")
    roots = [r for r in decision["obligations"] if r["status"] != "PASS"]
    roots.sort(key=lambda r: (r["kind"] not in {"project"}, ORDER[r["status"]], r["id"]))
    if roots:
        lines.append("Root failures (fix these; BLOCKED obligations wait on them):")
    for result in roots[:limit]:
        lines.append(f"  {result['status']:<7} {result['id']}")
        for reason in result["reasons"][:4]:
            lines.append(f"          - {reason}")
        if len(result["reasons"]) > 4:
            lines.append(
                f"          … {len(result['reasons']) - 4} more: ./lih explain {result['id']}"
            )
    if len(roots) > limit:
        lines.append(f"  … {len(roots) - limit} more root failures")
    blocked = [r for r in decision["obligations"] if r["verdict"] == "BLOCKED"]
    if blocked:
        lines.append(
            f"{len(blocked)} obligations pass on their own but are BLOCKED"
            " by a failing prerequisite."
        )
    return "\n".join(lines)


def explain(ws: Workspace, obligation_id: str) -> str:
    directory = ws.last_run()
    if directory is None:
        return "No run yet. Run ./lih verify first."
    decision = read_json(directory / "decision.json")
    facts = read_json(directory / "facts.json")
    work = read_json(directory / "work.json")
    results = {r["id"]: r for r in decision["obligations"]}
    if obligation_id not in results:
        close = [i for i in results if obligation_id.lower() in i.lower()][:15]
        return f"Unknown obligation {obligation_id!r}. Similar: {', '.join(close) or 'none'}"
    result = results[obligation_id]
    obligation = next(o for o in work["obligations"] if o["id"] == obligation_id)
    law = ws.bundle.law(result["law"])
    lines = [
        f"{obligation_id}: {result['verdict']} (own status {result['status']})"
        f"  [run {directory.name}]",
        f"Law {law['id']}: {law['title']}",
        f"  {law['statement'].replace('{e}', result['element'])}",
        f"  formal: {law['formal'].replace('{e}', result['element'])}",
        f"Requires: {', '.join(obligation['requires']) or 'nothing'}",
    ]
    if result["blocked_by"]:
        lines.append(f"Blocked by: {', '.join(result['blocked_by'])}")
    if obligation.get("test"):
        lines.append(f"Required test: {obligation['test']}")
    fact = facts.get(obligation_id, {})
    if "checks" in fact:
        lines.append(f"Checks ({len(fact['checks'])}):")
        for check in fact["checks"]:
            mark = "ok " if check["expected"] == check["actual"] else "BAD"
            lines.append(f"  {mark} [{check['role']}] {check['label']}")
            if check["expected"] != check["actual"]:
                lines.append(f"        expected: {json.dumps(check['expected'])[:600]}")
                lines.append(f"        actual:   {json.dumps(check['actual'])[:600]}")
    elif result["reasons"]:
        lines.append("Reasons:")
        lines += [f"  - {r}" for r in result["reasons"]]
    if fact.get("error"):
        lines.append(f"Measurement error: {fact['error']}")
    return "\n".join(lines)


def status(ws: Workspace) -> str:
    state = ws.state()
    work = ws.work(state)
    lines = [
        f"{ws.bundle.map['name']}: state {work['state']}, active {state['active'] or '-'},"
        f" next {work['next'] or '-'}"
    ]
    for feature in ws.bundle.features:
        record = state["features"][feature["id"]]
        extra = f" attempts={record['attempts']}" if record["attempts"] else ""
        lines.append(f"  {record['status']:<10} {feature['id']}{extra}")
    directory = ws.last_run()
    if directory and (directory / "decision.json").is_file():
        decision = read_json(directory / "decision.json")
        lines.append(f"Last run {directory.name}: {decision['counts']}")
    return "\n".join(lines)


def main(ws: Workspace, command: str, rest: list[str]) -> int:
    if command == "next":
        feature, text = ws.claim()
        print(text)
        return 0 if feature else EXIT_NOTHING
    if command == "verify":
        if ws.state()["active"] is None:
            print("No feature is active. Run ./lih next first.")
            return EXIT_NOTHING
        decision, directory = ws.judge("verify")
        print(report(decision, directory, f"VERIFY {decision['feature']}"))
        print(
            "Verify is advisory. When nothing fails, run ./lih submit."
            if not decision["allow"]
            else "All obligations hold. Run ./lih submit now."
        )
        return 0 if decision["allow"] else EXIT_REJECTED
    if command == "submit":
        feature = ws.state()["active"]
        verdict, decision, directory = ws.submit()
        print(report(decision, directory, f"SUBMIT {feature}"))
        print(verdict)
        if verdict == "REJECTED":
            record = ws.state()["features"][feature]
            print(
                f"Attempt {record['attempts']} of {ws.config['max_attempts']} used."
                " Fix the root failures and submit again."
            )
        elif verdict == "ACCEPTED":
            print("Feature committed. Run ./lih next for the next feature.")
        else:
            print("The feature was escalated to a human and rolled back. Run ./lih next.")
        return 0 if verdict == "ACCEPTED" else EXIT_REJECTED
    if command == "explain":
        if not rest:
            print("usage: ./lih explain <OBLIGATION-ID>")
            return 2
        print(explain(ws, rest[0]))
        return 0
    if command == "status":
        print(status(ws))
        return 0
    if command == "scope":
        state = ws.state()
        print(f"Active: {state['active'] or '-'}")
        print("\n".join(state.get("scope_globs") or ["(nothing is writable: no active feature)"]))
        return 0
    if command == "guide":
        print((ws.candidate / ws.bundle.profile["layout"]["guide"]).read_text())
        return 0
    if command == "test":
        return subprocess.call(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *rest],
            cwd=ws.candidate,
        )
    raise ContractError(f"Unknown agent command {command!r}")


def summary_line(decision: dict) -> str:
    return json.dumps(gate.summary(decision))
