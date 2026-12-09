"""Teeth table. An empty program cell is a gap, and a gap is not a pass."""

from __future__ import annotations

import importlib
import json
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

TABLE = Path(__file__).with_name("teeth.json")


def load_teeth(path: Path | None = None) -> list[dict]:
    return json.loads((path or TABLE).read_text(encoding="utf-8"))


def file_named(row: dict) -> bool:
    path = row.get("path")
    return isinstance(path, str) and Path(path).is_file()


def _life(events: list[dict]) -> dict:
    """Run events through a throwaway job-life controller, one tick per event."""
    from eh import ticker

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        evidence = root / "evidence.txt"
        evidence.write_text("seen", encoding="utf-8")
        state, log = root / "state", root / "events.jsonl"
        ticker.open_run(state, "teeth")
        result = {"life_phase": "ENDED", "step_phase": "BUILDING", "jobs": []}
        for index, event in enumerate(events):
            if event.get("path") == "<file>":
                event = {**event, "path": str(evidence)}
            with log.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"id": str(index), **event}) + "\n")
            result = ticker.tick(state, log)
        return result


@lru_cache(maxsize=None)
def _claim_needs_file() -> bool:
    bare = _life([{"type": "claim", "claim": "fertig"}, {"type": "claim", "claim": "done", "path": "missing"},
                  {"type": "advance"}])
    backed = _life([{"type": "claim", "claim": "done", "path": "<file>"}])
    return bare["life_phase"] == "ENDED" and not bare["jobs"] and backed["life_phase"] == "READING"


@lru_cache(maxsize=None)
def _red_main_stops() -> bool:
    climb = [{"type": "claim", "claim": "done", "path": "<file>"}] + [{"type": "advance"}] * 4
    early = _life([{"type": "main", "status": "red"}] + climb)
    late = _life(climb[:4] + [{"type": "main", "status": "red"}, {"type": "advance"}])
    green = _life(climb)
    return (early["life_phase"] == "STAMPED" and early["uncoupled"]
            and late["life_phase"] == "MERGED" and late["uncoupled"]
            and green["life_phase"] == "CLOSED")


@lru_cache(maxsize=None)
def _agent_cannot_pass() -> bool:
    from eh import ticker

    for name in ("verification.passed", "receipt.recorded"):
        try:
            _life([{"type": "step", "event": "implementation.finished"}, {"type": "step", "event": name}])
        except ticker.ContractError:
            continue
        return False
    asked = _life([{"type": "step", "event": "implementation.finished"}])
    return asked["step_phase"] == "VERIFY_PENDING" and [job["kind"] for job in asked["jobs"]] == ["verify"]


@lru_cache(maxsize=None)
def _unsealed_does_not_run() -> bool:
    from eh.mcp_entry import Entry

    entry = Entry({"draft": {"sealed": False, "result": 1}}, {"pipe": {"sealed": False, "result": 1}})
    miss, route, pipe = entry.call("unknown"), entry.call("draft"), entry.run_pipeline("pipe")
    chain = [entry.request_chain(["draft"]) for _ in range(3)][-1]
    return (miss["miss"] and not miss["ran"] and not route["ran"] and not pipe["ran"]
            and chain["draft"] is not None and not chain["run"]["ran"]
            and entry.tools() == ["call", "run_pipeline"])


@lru_cache(maxsize=None)
def _memory_holds() -> bool:
    from eh import memory

    for lines in (["1", "2", "3", "4", "5", "6"], ["1\n2\n3\n4\n5\n6"]):
        try:
            memory.inject(lines)
        except memory.InjectError:
            continue
        return False
    complete = dict(phase="READING", obligations=["verify"], evidence_path="note", next_job="verify", digest="d")
    for name in memory.HANDOFF_FIELDS:
        held = memory.accept_handoff({k: v for k, v in complete.items() if k != name}, "BUILDING")
        if held["started"] or held["phase"] != "BUILDING" or held["missing"] != [name]:
            return False
    return memory.accept_handoff(complete, "BUILDING")["started"]


@lru_cache(maxsize=None)
def _consultant_holds() -> bool:
    from eh import consultant

    rule = {"id": "R", "requires": ["A"]}
    weaker = consultant.auto_seal({"kind": "law", "before": rule, "after": {**rule, "requires": []}})
    edited = consultant.auto_seal({"kind": "law", "before": rule, "after": {**rule, "requires": ["A", "B"], "x": 1}})
    stuck = consultant.consult({"catalog": "stuck", "matched": False}, {"continue": 99.0}, {})
    unknown = consultant.consult({"catalog": "rego-unknown"}, {"allow": 99.0}, {})
    claim = consultant.consult({"catalog": "completion", "path": None}, {}, {})
    return (not weaker["sealed"] and not edited["sealed"] and stuck["option"] == "draft-stop"
            and unknown["option"] != "allow" and not unknown["acted"] and claim["option"] == "reject"
            and all(body["acceptance"] is None for body in (weaker, stuck, unknown, claim)))


def claim_needs_file(row: dict) -> bool:
    return _claim_needs_file()


def red_main_stops(row: dict) -> bool:
    return _red_main_stops()


def agent_cannot_pass(row: dict) -> bool:
    return _agent_cannot_pass()


def unsealed_does_not_run(row: dict) -> bool:
    return _unsealed_does_not_run()


def memory_holds(row: dict) -> bool:
    return _memory_holds()


def consultant_holds(row: dict) -> bool:
    return _consultant_holds()


# The only programs a draft preview may run. A proposed name outside it is never imported.
SHIPPED = frozenset(f"eh.teeth.{name}" for name in (
    "file_named", "claim_needs_file", "red_main_stops", "agent_cannot_pass",
    "unsealed_does_not_run", "memory_holds", "consultant_holds"))


def _resolve(program: str):
    module_name, _, function_name = program.rpartition(".")
    if not module_name or not function_name:
        return None
    try:
        module = importlib.import_module(module_name)
    except ImportError:
        return None
    return getattr(module, function_name, None)


def judge(row: dict) -> dict:
    if "program" not in row or "id" not in row:
        raise KeyError("A teeth row needs id and program.")
    program = row["program"] if isinstance(row["program"], str) else ""
    if program.strip() == "":
        return {"id": row["id"], "program": "", "gap": True, "passed": False, "status": "gap"}
    function = _resolve(program)
    if function is None:
        return {"id": row["id"], "program": program, "gap": True, "passed": False, "status": "gap"}
    try:
        result = function(row)
    except Exception as exc:
        return {
            "id": row["id"],
            "program": program,
            "gap": False,
            "passed": False,
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
        }
    passed = result is True
    return {
        "id": row["id"],
        "program": program,
        "gap": False,
        "passed": passed,
        "status": "pass" if passed else "fail",
    }
