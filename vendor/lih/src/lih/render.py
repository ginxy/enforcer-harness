from __future__ import annotations

import json
import os
from pathlib import Path

from lih.project import ContractError, Project, context, digest, safe_path


def dashboard(project: Project, runs: list[dict], output: Path) -> None:
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    records = []
    for run in runs:
        record = {**run, "observations": {}}
        root = Path(run["run"])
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
                        "href": os.path.relpath(path, output.parent).replace(os.sep, "/"),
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
    }
    ui = Path(__file__).parent / "ui"
    text = (ui / "index.html").read_text()
    text = text.replace("__STYLE__", (ui / "style.css").read_text())
    text = text.replace("__SCRIPT__", (ui / "app.js").read_text())
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    text = text.replace("__DATA__", payload)
    output.write_text(text)
