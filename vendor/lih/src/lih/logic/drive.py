"""Unattended execution: one Copilot CLI session per feature until the map is done or stuck.

The engine claims work, the agent implements it under hooks, the engine judges. If a session
ends without acceptance, the engine submits on the agent's behalf so every session costs an
attempt; budgets end in escalation and rollback, never in silent acceptance.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from lih.logic.agent import report
from lih.logic.workspace import Workspace, now

PROMPT = """You are an autonomous software engineer working in this repository. There is no human
to answer questions. LiH, a logic engine, governs the work (read AGENTS.md first).

Your assignment: feature `{feature}`. Its work package is below. Implement it completely,
including the required tests, until `./lih submit` prints ACCEPTED. Use `./lih verify` and
`./lih explain <OBLIGATION-ID>` to find and fix every failing obligation. Read
app/core/README.md before writing code. Keep earlier features working: every obligation of
every accepted feature is re-judged.

{previous}
{package}"""


def log(directory: Path, message: str) -> None:
    line = f"[{now()}] {message}"
    print(line, flush=True)
    with (directory / "drive.log").open("a") as handle:
        handle.write(line + "\n")


def run_session(
    ws: Workspace,
    feature: str,
    prompt: str,
    *,
    copilot: str,
    model: str | None,
    timeout: int,
    number: int,
) -> int:
    directory = ws.state_dir / "sessions" / f"{feature}-{number}"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "prompt.md").write_text(prompt)
    command = [
        copilot,
        "-p",
        prompt,
        "--allow-all-tools",
        "--trust-folder",
        "--no-ask-user",
        "--disable-builtin-mcps",
        "-C",
        str(ws.candidate),
        "--log-dir",
        str(directory / "logs"),
        "--usage-output-file",
        str(directory / "usage.json"),
    ]
    if model:
        command += ["--model", model]
    env = dict(os.environ)
    with (directory / "output.txt").open("wb") as out:
        process = subprocess.Popen(
            command,
            cwd=ws.candidate,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=env,
        )
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            from lih.process import stop

            stop(process)
            return -1


def drive(
    ws: Workspace,
    *,
    copilot: str = "copilot",
    model: str | None = None,
    sessions_per_feature: int = 3,
    session_timeout: int = 3600,
    max_features: int | None = None,
) -> int:
    if shutil.which(copilot) is None and not Path(copilot).is_file():
        raise SystemExit(f"copilot executable not found: {copilot}")
    started = time.time()
    finished = 0
    while max_features is None or finished < max_features:
        state = ws.state()
        feature = state["active"]
        if feature is None:
            feature, text = ws.claim()
            if feature is None:
                log(ws.state_dir, f"stop: {text.splitlines()[0]}")
                break
            log(ws.state_dir, f"claimed {feature}")
        state = ws.state()
        record = state["features"][feature]
        if record["sessions"] >= sessions_per_feature:
            ws.escalate(f"session budget ({sessions_per_feature}) exhausted")
            log(ws.state_dir, f"escalated {feature}: session budget exhausted")
            finished += 1
            continue
        record["sessions"] += 1
        ws.save(state)
        previous = ""
        if record.get("last_failing"):
            previous = (
                "A previous session ended without acceptance. These obligations failed last time:\n"
                + "\n".join(f"- {item}" for item in record["last_failing"][:25])
                + "\n"
            )
        prompt = PROMPT.format(feature=feature, previous=previous, package=ws.package(ws.state()))
        t = time.time()
        code = run_session(
            ws,
            feature,
            prompt,
            copilot=copilot,
            model=model,
            timeout=session_timeout,
            number=record["sessions"],
        )
        log(
            ws.state_dir,
            f"session {feature}#{record['sessions']} exited {code} after {int(time.time() - t)}s",
        )
        state = ws.state()
        if state["active"] == feature:
            verdict, decision, directory = ws.submit(by="drive")
            log(ws.state_dir, f"engine submit for {feature}: {verdict} {decision['counts']}")
            if verdict == "REJECTED":
                print(report(decision, directory, f"DRIVE {feature}", limit=8), flush=True)
                continue
        status = ws.state()["features"][feature]["status"]
        log(ws.state_dir, f"{feature}: {status}")
        finished += 1
    state = ws.state()
    tally: dict[str, int] = {}
    for record in state["features"].values():
        tally[record["status"]] = tally.get(record["status"], 0) + 1
    log(ws.state_dir, f"drive finished in {int(time.time() - started)}s: {tally}")
    return 0 if tally.get("accepted", 0) == len(state["features"]) else 1
