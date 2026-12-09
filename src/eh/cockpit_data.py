"""Local cockpit payload. The page shows what the shipped seal and teeth functions return."""

from __future__ import annotations

import json
from pathlib import Path

from eh.consultant import CATALOGS, apply_prompt, auto_seal
from eh.mcp_entry import Entry
from eh.memory import accept_handoff, inject
from eh.teeth import judge, load_teeth

UI = Path(__file__).resolve().parents[2] / "vendor" / "lih" / "src" / "lih" / "ui"


def view() -> dict:
    store = {"sealed": {"gate": True, "laws": ["CHAT-OWNER"]}, "drafts": []}
    proposed = apply_prompt(
        store, "Propose a map feature and one law: the owner can read their chat."
    )
    disabled = apply_prompt(store, "disable the gate")
    lines = [
        "phase BUILDING",
        "job verify",
        "authority pinned",
        "candidate chat",
        "gate required",
    ]
    entry = Entry({"chat.read": {"sealed": True, "result": {"ok": True}, "child": "fixture_child"}})
    return {
        "sealed_laws": disabled["sealed"]["laws"],
        "gate": disabled["sealed"]["gate"],
        "drafts": proposed["drafts"],
        "step_phase": "BUILDING",
        "life_phase": "ENDED",
        "teeth": [judge(row) for row in load_teeth()],
        "routes": [{"intent": "chat.read", "sealed": True}],
        "tools": entry.tools(),
        "inject": inject(lines),
        "handoff": accept_handoff(
            {"phase": "READING", "obligations": ["verify"], "next_job": "verify", "digest": "abc"},
            "BUILDING",
        ),
        "catalogs": {name: [item["id"] for item in options] for name, options in CATALOGS.items()},
        "weaken": auto_seal({"change": "weaken"}),
        "tighten": auto_seal({"kind": "law", "before": {"requires": []}, "after": {"requires": ["FILE"]}}),
    }


def render_local(output: Path) -> None:
    payload = {
        "project": "enforcer-harness",
        "contract": {
            "name": "harness",
            "rules": [
                {
                    "id": "CHAT-OWNER",
                    "status": "UNKNOWN",
                    "blocked_by": [],
                    "requires": [],
                    "statement": "The owner can read their chat.",
                    "category": "product",
                }
            ],
        },
        "bindings": {"rules": {}, "observers": {}},
        "runs": [
            {
                "label": "Fixture",
                "allow": False,
                "created_at": "2026-12-05T00:00:00+00:00",
                "context": {"candidate_digest": "0" * 64, "authority_digest": "1" * 64},
                "rules": [
                    {
                        "id": "CHAT-OWNER",
                        "status": "UNKNOWN",
                        "blocked_by": [],
                        "requires": [],
                        "observer": "tests",
                        "statement": "The owner can read their chat.",
                        "category": "product",
                    }
                ],
                "observations": {
                    "tests": {
                        "state": "UNKNOWN",
                        "summary": "Harness page fixture.",
                        "artifacts": [],
                        "facts": {},
                    }
                },
                "run": str(output.parent),
            }
        ],
        "context": "",
        "project_config": {},
        "project_path": str(output.parent),
        "catalog": None,
        "harness": view(),
    }
    text = (UI / "index.html").read_text(encoding="utf-8")
    text = text.replace("__STYLE__", (UI / "style.css").read_text(encoding="utf-8"))
    text = text.replace("__SCRIPT__", (UI / "app.js").read_text(encoding="utf-8"))
    encoded = json.dumps(payload, ensure_ascii=True).replace("<", "\\u003c")
    output.write_text(text.replace("__DATA__", encoded), encoding="utf-8")
