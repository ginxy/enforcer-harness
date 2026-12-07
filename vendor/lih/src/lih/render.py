from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from lih.project import ContractError, Project, context, digest, safe_path


def controller_record(run: dict, root: Path) -> dict:
    """Join a decision to its producing job, including the exact decision digest."""
    state = root.parent.parent
    database = state / "controller.sqlite3"
    info = {"run_id": root.name, "source": "Historical report", "phase": None,
            "jobs": [], "events": [], "receipt": None, "life": None}
    if root.parent.name != "evidence" or not database.is_file():
        return info
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        row = db.execute("SELECT config, phase FROM controller").fetchone()
        config = json.loads(row["config"])
        jobs = [dict(job) for job in db.execute("SELECT * FROM jobs ORDER BY rowid")]
        for job in jobs:
            job["result"] = json.loads(job["result"]) if job["result"] else {}
        verified = next((j["result"] for j in jobs if j["kind"] == "verify"), {})
        if (verified.get("sha256") != digest(root / "decision.json")
                or config["authority_sha256"] != run["context"]["authority_digest"]
                or config["candidate_sha256"] != run["context"]["candidate_digest"]):
            return info
        events = [dict(e) for e in db.execute("SELECT * FROM events ORDER BY rowid")]
        for event in events:
            event["payload"] = json.loads(event["payload"])
        info.update(run_id=config["run_id"], phase=row["phase"], jobs=jobs, events=events)
        receipt = state / "receipt.json"
        if receipt.is_file():
            value = json.loads(receipt.read_bytes())
            if (value.get("decision_sha256") == verified["sha256"]
                    and any(j["kind"] == "receipt" and j["result"] == value for j in jobs)):
                info["receipt"] = str(receipt)
    life_db = state / "eh.sqlite3"
    if life_db.is_file():
        with closing(sqlite3.connect(life_db.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='subject' AND type='table'").fetchone():
                bound = db.execute("SELECT 1 FROM subject WHERE candidate=? AND authority=?",
                                   (config["candidate_sha256"], config["authority_sha256"])).fetchone()
                life = db.execute("SELECT * FROM controller WHERE run_id=?", (info["run_id"],)).fetchone()
                if bound and life:
                    last = db.execute("SELECT payload FROM events ORDER BY rowid DESC LIMIT 1").fetchone()
                    info["life"] = {**dict(life), "event": json.loads(last[0]) if last else None}
    return info


def dashboard(project: Project, runs: list[dict], output: Path, url_for=None) -> None:
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    href = url_for or (lambda path: os.path.relpath(path, output.parent).replace(os.sep, "/"))
    records = []
    for run in runs:
        record = {**run, "observations": {}}
        root = Path(run["run"]).resolve()
        record["controller"] = controller_record(run, root)
        record["decision_href"] = href(root / "decision.json")
        receipt = record["controller"]["receipt"]
        record["receipt_href"] = href(Path(receipt)) if receipt else None
        for name, observation in run["observations"].items():
            assets = []
            for artifact in observation["artifacts"]:
                path = safe_path(root, artifact["path"])
                if not path.is_file() or digest(path) != artifact["sha256"]:
                    raise ContractError(
                        f"Stored evidence is missing or changed: {artifact['path']}"
                    )
                assets.append(
                    {
                        **artifact,
                        "href": href(path),
                    }
                )
            record["observations"][name] = {**observation, "artifacts": assets}
        records.append(record)
    data = {
        "project": project.config["name"],
        "contract": project.contract,
        "bindings": project.bindings,
        "runs": records,
        "context": context(project, None, 100_000),
        "project_config": project.config,
        "project_path": runs[0].get("project_path", str(project.path))
        if runs
        else str(project.path),
        "catalog": runs[0].get("catalog") if runs else None,
        "harness": None,
    }
    ui = Path(__file__).parent / "ui"
    text = (ui / "index.html").read_text(encoding="utf-8")
    text = text.replace("__STYLE__", (ui / "style.css").read_text(encoding="utf-8"))
    text = text.replace("__SCRIPT__", (ui / "app.js").read_text(encoding="utf-8"))
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    text = text.replace("__DATA__", payload)
    output.write_text(text, encoding="utf-8")
