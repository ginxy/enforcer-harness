"""What the harness is doing for one task, gathered for the Under the hood pages. Read-only."""
import json
import os
import re
import time
from pathlib import Path

from eh import memdb, memory, policy, snapshot
from eh.mcp_entry import load_sealed
from eh.project_gate import rule_graph
from eh.task_desk import LANES, WORKERS

ROUTES = {
    "project.plan": "The plan you approved, exactly as recorded. The builder can read it back at any time.",
    "contract.context": "The sealed rules of this task, as text the agent can read.",
    "candidate.sources": "The files the sealed rules cover, read through lean-ctx.",
    "project.search": "Where a question lands in the project: files and lines from the lean-ctx index. Payload: query.",
    "project.outline": "One file's structure without its body, from lean-ctx. Payload: file.",
    "project.map": "The project's most connected files and their symbols, from lean-ctx.",
    "project.memory": "Lines from this project's memory that match a question. Payload: query.",
    "chat.read": "A built-in test route. It returns a fixed sample and touches nothing.",
    "draft.route": "A built-in test route that is not sealed. It always refuses, to prove unsealed routes do not run.",
}
DECISION = re.compile(r"^(Tool refused|Tool|Undone|Connector) · (.*)$", re.S)


def turns(directory):
    """Every agent session of the task, oldest first, with the rules it ran under."""
    found = []
    for file in directory.glob("*/session-*/policy.json"):
        try:
            rules = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        lane = file.parent.name.removeprefix("session-")
        name, cli, model = (LANES | WORKERS).get(lane, (lane, "", ""))
        log = Path(str(file) + ".log")
        found.append(dict(started=file.stat().st_mtime, agent=name, cli=cli, model=model,
                          writing=rules.get("mode") == "write", files=rules.get("files") or [],
                          check=rules.get("check") or "", connectors=rules.get("servers") or [],
                          helpers=bool(rules.get("helpers")), records=str(file.parent),
                          undone=sorted(p.relative_to(file.parent / "undone").as_posix()
                                        for p in (file.parent / "undone").rglob("*") if p.is_file())
                          if (file.parent / "undone").is_dir() else [],
                          hook_log=str(log) if log.is_file() else ""))
    return sorted(found, key=lambda item: item["started"])


def inside(store, keeper, identifier=None):
    state = store.state(identifier)
    job = state["job"]
    workspace = store.database.parent
    result = dict(project=state["project"], workspace=str(workspace), history=state["history"], job=None)
    binary = memory.lean_ctx_binary()
    try:
        startup = keeper.startup(budget=2800)
    except memory.InjectError as exc:
        startup = {"lines": [], "omitted": 0, "error": str(exc)}
    result["memory"] = dict(items=keeper.items(), startup=startup, classes=memory.DECAY)
    try:
        node = memdb.status(store.project)
        node["recent"] = [{k: h.get(k) for k in ("id", "kind", "title", "body", "who", "result", "updated", "access_count")}
                          for h in memdb.recent(store.project, 40)] if node["up"] else []
    except Exception as exc:  # The page still shows the rest when the node misbehaves.
        node = {"up": False, "installed": True, "mode": "down", "counts": {}, "waiting": 0, "recent": [], "error": str(exc)}
    result["store"] = node
    result["fixed"] = dict(look=sorted(policy.LOOK), git=sorted(policy.GIT_LOOK), byproducts=list(snapshot.BYPRODUCTS))
    routes, _ = load_sealed()
    if not job:
        return result
    sessions = turns(workspace / "project-jobs" / job["id"])
    with store.db() as db:
        rows = [dict(r) for r in db.execute(
            "SELECT stamp,message FROM project_events WHERE id=? ORDER BY seq", (job["id"],))]
        resumable = {r["lane"]: r["session"] for r in db.execute(
            "SELECT lane,session FROM project_sessions WHERE id=?", (job["id"],))}
    automatic = []
    decisions, counts, handovers, openings = [], {"Tool": 0, "Tool refused": 0, "Undone": 0, "Connector": 0}, 0, []
    for row in rows:
        match = DECISION.match(row["message"])
        if match:
            counts[match[1]] += 1
            decisions.append(dict(stamp=row["stamp"], kind=match[1], text=match[2][:400]))
        elif row["message"].startswith("Handover integrity verified"):
            handovers += 1
        elif row["message"].startswith(("Automatic ", "Mode · ")):
            automatic.append(dict(stamp=row["stamp"], text=row["message"]))
        elif " session · " in row["message"]:
            openings.append(dict(stamp=row["stamp"], text=row["message"]))
    sealed = []
    if job.get("authority") or job.get("gate_draft"):
        try:
            sealed = rule_graph(job)
        except (OSError, ValueError, KeyError) as exc:
            result["sealed_error"] = str(exc)
    spec = job.get("spec") or {}
    available = {"project-plan": True, "contract": bool(job.get("authority")), "lean-ctx": bool(job.get("authority")),
                 "lean-search": bool(binary), "lean-outline": bool(binary), "lean-map": bool(binary),
                 "project-memory": True}
    result.update(
        job=dict(id=job["id"], task=job["task"], phase=job["phase"], planner=LANES.get(job["lane"], (job["lane"],))[0],
                 builder=WORKERS.get(job["worker"], (job["worker"],))[0] if job["worker"] else "",
                 files=spec.get("files") or [], check=job.get("check_cmd") or "", approved=bool(job.get("approval")),
                 authority=job.get("authority") or "", pin=job.get("pin") or "", gate=(job.get("gate") or {}).get("phase", ""),
                 memory=spec.get("memory") or [], busy=job["phase"] in ("Planning", "Discussing", "Executing", "Checking", "Reviewing")),
        turns=sessions, current=sessions[-1] if sessions else None, sealed=sealed,
        decisions=decisions[-300:], counts=counts, automatic=automatic[-200:],
        mode=dict(mode=job.get("mode") or "", auto=job.get("auto") or {}, round=job.get("round") or 0), openings=openings[-20:],
        sessions=[dict(agent=(LANES | WORKERS).get(lane, (lane,))[0], session=session) for lane, session in resumable.items()],
        connector=dict(
            offered=bool(os.environ.get("EHAR_MCP")),
            routes=[dict(intent=intent, sealed=bool(route.get("sealed")), about=ROUTES.get(intent, ""),
                         works=bool(route.get("sealed")) and available.get(route.get("reader"), True))
                    for intent, route in routes.items()],
            calls=[d for d in decisions if d["kind"] == "Connector"][-50:], handovers=handovers),
        lean=dict(installed=bool(binary), binary=binary or "", handovers=handovers,
                  sources=bool(job.get("authority"))),
        snapshots=(workspace / "snapshots").is_dir(), now=time.time(),
    )
    return result


def signed_in_by_use(store, providers):
    """A CLI without a sign-in query counts as signed in when one of its sessions finished in this project."""
    with store.db() as db:
        lanes = {r["lane"] for r in db.execute("SELECT DISTINCT lane FROM project_sessions")}
    used = {(LANES | WORKERS)[lane][1] for lane in lanes if lane in (LANES | WORKERS)}
    for provider in providers:
        if provider.get("installed") and provider.get("signed_in") is None and provider.get("id") in used:
            provider.update(signed_in=True, detail="Signed in · a session of this program finished in this project. "
                                                   + str(provider.get("detail") or ""))
    return providers
