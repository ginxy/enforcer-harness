"""Run one planner and one implementation worker against a pinned LiH contract."""
import json
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

from lih import enforcer
from lih.project import copy_candidate, load_authority, safe_path, write_json
from eh import consultant, memory, model_pass, ticker
from eh.mcp_entry import Entry, bound_readers, load_sealed


def apply_edits(candidate, files, edits):
    if not isinstance(edits, list) or len(edits) > 40:
        raise ValueError("The worker must return a list of at most 40 edits.")
    pending = {}
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {"path", "old", "new"}:
            raise ValueError("Each worker edit requires path, old and new.")
        path, old, new = edit["path"], edit["old"], edit["new"]
        if path not in files or not isinstance(old, str) or not old or not isinstance(new, str):
            raise ValueError("Worker proposed an invalid edit or a path outside the contract.")
        text = pending.get(path)
        if text is None:
            text = safe_path(candidate, path).read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise ValueError(f"The proposed edit for {path} needs one exact match.")
        pending[path] = text.replace(old, new)
    for path, text in pending.items():
        safe_path(candidate, path).write_text(text, encoding="utf-8")


def build(output, authority, pin, source, lane, worker, task, invoke, progress=None, startup=None):
    project, pin = load_authority(authority, pin)
    files = project.bindings["candidate_files"]
    if sum(safe_path(source, f).stat().st_size for f in files) > 18000:
        raise ValueError("This build runner supports up to 18 KB of declared source per task.")
    if not memory.lean_ctx_binary():
        raise ValueError("Install lean-ctx-bin to read candidate sources for the worker.")
    identifier = "build-" + uuid.uuid4().hex[:12]
    root = output / identifier
    root.mkdir(parents=True)
    candidate, state = root / "candidate", root / "state"
    record = dict(id=identifier, directory=str(root), planner=lane, worker=worker, task=task, pin=pin)
    def stage(name):
        record["stage"] = name
        write_json(root / "build.json", record)
        if progress:
            progress(name)
    try:
        stage("Reading candidate")
        copy_candidate(source, candidate, files)
        entry = Entry(*load_sealed(), readers=bound_readers(project, candidate))
        packet = entry.run_pipeline("build.context")
        if not packet["ok"]:
            raise ValueError("Cannot assemble the worker context: " + str(packet.get("reason")))
        law, sources = packet["result"]
        record["pipeline"] = "build.context"
        stage("Planning")
        startup_text = "\n".join(memory.inject(startup or [], budget=2800))
        instructions = (f"User task: {task}\nStartup context:\n{startup_text}\nContract:\n{law}\nCandidate source:\n"
                        + json.dumps(sources, ensure_ascii=False))
        with TemporaryDirectory() as tmp:
            plan = invoke(lane, "Plan the smallest change that meets the task. Return a short plan. "
                               "Use only the supplied source.\n" + instructions, Path(tmp))
        plan_path = root / "plan.txt"
        plan_path.write_text(plan, encoding="utf-8")
        handoff = dict(phase="BUILDING", obligations=[r["id"] for r in project.contract["rules"]],
                       evidence_path=str(plan_path), next_job="implement", digest=pin)
        if not memory.accept_handoff(handoff, "BUILDING")["started"]:
            raise ValueError("Worker handoff incomplete")
        write_json(root / "handoff.json", handoff)
        stage("Implementing")
        with TemporaryDirectory() as tmp:
            response = invoke(worker, "Worker handoff: " + json.dumps(handoff) + "\n" + instructions + "\nPlan:\n" + plan +
                              "\nReturn ONLY a JSON array of exact text replacements. Each item has path, old, "
                              "new. old must occur exactly once in the original source (without line numbers). "
                              "Use [] if no edits are needed. Do not use tools.", Path(tmp))
        edits = json.loads(response.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip())
        apply_edits(candidate, files, edits)
        write_json(root / "edits.json", edits)
        stage("Verifying")
        config = enforcer.init(authority, pin, candidate, state, identifier)
        ticker.open_run(state, identifier)
        log = root / "agent.jsonl"
        log.write_text(enforcer.canonical(enforcer.completion(config)) + "\n")
        result = enforcer.tick(state, log)
        if result["phase"] == "RECEIPT_PENDING":
            result = enforcer.tick(state, log)
        record.update(phase=result["phase"], jobs=result["jobs"])
        evidence = result["jobs"][0]["result"].get("decision")
        life_log = root / "life.jsonl"
        if evidence:
            life_log.write_text(json.dumps(dict(id="evidence", type="claim", claim="done", path=evidence)) + "\n")
            record["job_life"] = ticker.tick(state, life_log)["life_phase"]
        if result["phase"] != "DONE":
            # There is no autonomous repair row. Keep the gate verdict and consult on the hold.
            record["recovery"] = consultant.consult({"catalog": "stuck", "matched": False}, {}, {})
            if model_pass.WEIGHTS.is_file():
                try:
                    record["cpu"] = model_pass.distribution("Verification stopped and no recovery row matches.",
                                                           [o["id"] for o in consultant.CATALOGS["stuck"]])
                except (ValueError, RuntimeError, OSError) as exc:
                    record["cpu_error"] = str(exc)
        stage(result["phase"])
        return record
    except Exception as exc:
        previous = record["stage"]
        record["error"] = str(exc)
        stage("Interrupted")
        raise ValueError(f"{previous} failed. {exc} Details in {root}") from exc
