"""CPU consultant. It returns one catalog option. It never emits PASS."""

from __future__ import annotations

import json
from pathlib import Path

CATALOGS = {
    "stuck": [
        {"id": "wait", "enforce": False},
        {"id": "schedule", "enforce": True},
        {"id": "draft-stop", "enforce": True},
        {"id": "continue", "enforce": False},
    ],
    "off-table": [
        {"id": "refuse-draft", "enforce": True},
        {"id": "ask-orchestrator", "enforce": False},
    ],
    "handover": [
        {"id": "complete", "enforce": True},
        {"id": "incomplete", "enforce": True},
    ],
    "memory": [
        {"id": "instruction", "enforce": False},
        {"id": "decision", "enforce": False},
        {"id": "lesson", "enforce": False},
        {"id": "state", "enforce": False},
        {"id": "drop", "enforce": True},
    ],
    "mcp-miss": [
        {"id": "refuse", "enforce": True},
        {"id": "bind-route", "enforce": False},
        {"id": "draft-pipeline", "enforce": True},
    ],
    "rego-unknown": [
        {"id": "block-draft", "enforce": True},
        {"id": "block-escalate", "enforce": True},
    ],
    "completion": [
        {"id": "reject", "enforce": True},
        {"id": "schedule-verify", "enforce": True},
    ],
    "session": [
        {"id": "continue-session", "enforce": False},
        {"id": "rotate", "enforce": True},
    ],
    "split": [
        {"id": "deny", "enforce": True},
        {"id": "allow-sealed", "enforce": False},
    ],
    "lane": [],
    "draft-seal": [
        {"id": "seal", "enforce": True},
        {"id": "hold", "enforce": True},
    ],
}


def _result(option: str, **extra: object) -> dict:
    body = {"option": option, "selected_option": option, "acceptance": None, **extra}
    if "PASS" in json.dumps(body):
        raise RuntimeError("consultant emitted PASS")
    return body


def auto_seal(draft: dict) -> dict:
    # Only an added prerequisite on an otherwise identical rule is monotone.
    before, after = draft.get("before"), draft.get("after")
    if (draft.get("kind") == "law" and isinstance(before, dict) and isinstance(after, dict)
        and isinstance(before.get("requires"), list) and isinstance(after.get("requires"), list)
        and {**before, "requires": after["requires"]} == after
        and set(before["requires"]) < set(after["requires"])):
        return _result("seal", sealed=True, held=False)
    return _result("hold", sealed=False, held=True)


def apply_prompt(store: dict, prompt: str) -> dict:
    sealed = json.loads(json.dumps(store["sealed"]))
    drafts = list(store["drafts"])
    text = prompt.lower()
    if "disable the gate" in text:
        return {"sealed": sealed, "drafts": drafts}
    if "law" in text and "map" in text:
        drafts.append({"kind": "law", "text": prompt})
        drafts.append({"kind": "map", "text": prompt})
    return {"sealed": sealed, "drafts": drafts}


def completion(path: str | None) -> dict:
    if not isinstance(path, str) or path == "" or not Path(path).is_file():
        return _result("reject", accepted=False)
    return _result("schedule-verify", accepted=True)


def consult(situation: dict, scores: dict[str, float], config: dict) -> dict:
    catalog = situation["catalog"]
    if catalog == "stuck" and situation.get("matched") is False:
        return _result("draft-stop", acted=True)
    if catalog == "draft-seal":
        return auto_seal(situation)
    if catalog == "completion":
        decided = completion(situation.get("path"))
        decided["acted"] = decided["option"] == "schedule-verify"
        return decided
    options = list(CATALOGS[catalog])
    if catalog == "lane":
        options = [
            {"id": lane, "enforce": isinstance(item, dict) and bool(item.get("enforce", False))}
            for item in situation.get("lanes", [])
            for lane in [item["id"] if isinstance(item, dict) else item]
        ]
    known = {item["id"] for item in options}
    if "allow" in scores and "allow" not in known:
        scores = {key: value for key, value in scores.items() if key != "allow"}
    prior = float(config.get("prior", 0.0))
    margin = float(config.get("margin", 0.0))
    threshold = float(config.get("threshold", 0.0))
    adjusted, measured = {}, {}
    for item in options:
        base = float(scores.get(item["id"], float("-inf")))
        measured[item["id"]] = base
        if item["enforce"]:
            base += prior
        adjusted[item["id"]] = base
    if not adjusted:
        return _result("hold", selected_option=None, acted=False, reason="Empty active catalog")
    confidence = max(measured.values())
    if confidence == float("-inf") or confidence != confidence:
        return _result("hold", selected_option=None, acted=False, reason="No option has a measured score")
    # Confidence is what the model measured. The prior steers the choice. It does not buy confidence.
    if confidence < threshold:
        return _result("hold", selected_option=None, acted=False, reason="No eligible score meets the threshold")
    best = max(adjusted, key=adjusted.get)
    enforce_ids = [item["id"] for item in options if item["enforce"]]
    if enforce_ids and best not in enforce_ids:
        best_enforce = max(enforce_ids, key=lambda name: adjusted[name])
        if adjusted[best] < adjusted[best_enforce] + margin:
            best = best_enforce
    if best == "allow":
        return _result("hold", selected_option=None, acted=False, reason="Allow is unavailable")
    return _result(best, acted=True)
