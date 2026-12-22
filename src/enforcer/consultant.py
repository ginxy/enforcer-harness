"""Jev-Style Categorical Decision Consultant (all 11 catalogs, zero free text, never PASS).

Invariants:
- Every catalog has at least one `enforce: true` option.
- Prior is added to `enforce` options; a non-enforce winner must beat best enforce by >= `margin`.
- Below `threshold`, the consultant holds (abstains).
- NEVER emits the substring 'PASS' anywhere in its output dict (`acceptance: None` always).
- Monotone `auto_seal` approves ONLY adding prerequisites to an otherwise identical law rule.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from enforcer.types import ContractError

CATALOGS: dict[str, list[dict[str, Any]]] = {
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


def _result(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    out["acceptance"] = None
    serialized = json.dumps(out, sort_keys=True)
    if "PASS" in serialized:
        raise ContractError("Consultant invariant violated: consultant emitted PASS.")
    return out


def auto_seal(situation: dict[str, Any]) -> dict[str, Any]:
    """Monotone tightening check: seal ONLY when adding law prerequisites to an identical rule."""
    kind = situation.get("kind")
    before = situation.get("before")
    after = situation.get("after")
    if (
        kind == "law"
        and isinstance(before, dict)
        and isinstance(after, dict)
        and isinstance(before.get("requires"), list)
        and isinstance(after.get("requires"), list)
    ):
        b_rest = {k: v for k, v in before.items() if k != "requires"}
        a_rest = {k: v for k, v in after.items() if k != "requires"}
        b_req = set(before["requires"])
        a_req = set(after["requires"])
        if b_rest == a_rest and b_req < a_req:
            return _result(
                {
                    "catalog": "draft-seal",
                    "option": "seal",
                    "selected_option": "seal",
                    "acted": True,
                    "sealed": True,
                    "held": False,
                    "reason": "Monotone tightening: only added prerequisite(s) to an otherwise identical law.",
                }
            )
    return _result(
        {
            "catalog": "draft-seal",
            "option": "hold",
            "selected_option": "hold",
            "acted": False,
            "sealed": False,
            "held": True,
            "reason": "Requires human operator review: not a pure prerequisite-addition tightening.",
        }
    )


def consult(
    catalog: str,
    situation: dict[str, Any] | None = None,
    scores: dict[str, float] | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate a catalog with short-circuits and log-space enforce bias."""
    if catalog not in CATALOGS:
        raise ContractError(f"Unknown consultant catalog: {catalog}")
    sit = dict(situation or {})
    cfg = dict(config or {})

    # Deterministic short-circuits that scores can never outvote.
    if catalog == "stuck" and sit.get("matched") is False:
        return _result(
            {
                "catalog": catalog,
                "option": "draft-stop",
                "selected_option": "draft-stop",
                "acted": True,
                "reason": "No matching enforcer row: draft missing transition and stop.",
            }
        )

    if catalog == "draft-seal":
        return auto_seal(sit)

    if catalog == "completion":
        path_val = sit.get("path")
        if isinstance(path_val, str) and path_val.strip() and Path(path_val).is_file():
            return _result(
                {
                    "catalog": catalog,
                    "option": "schedule-verify",
                    "selected_option": "schedule-verify",
                    "acted": True,
                    "accepted": True,
                    "reason": "Evidence path exists on disk; scheduling deterministic verify.",
                }
            )
        return _result(
            {
                "catalog": catalog,
                "option": "reject",
                "selected_option": "reject",
                "acted": False,
                "accepted": False,
                "reason": "Completion claim lacks an existing evidence file path.",
            }
        )

    # Build option list.
    if catalog == "lane":
        raw_lanes = sit.get("lanes") or []
        options = [
            ({"id": item, "enforce": False} if isinstance(item, str) else {"id": item["id"], "enforce": bool(item.get("enforce", False))})
            for item in raw_lanes
        ]
    else:
        options = list(CATALOGS[catalog])

    if not options:
        return _result(
            {
                "catalog": catalog,
                "option": "hold",
                "selected_option": None,
                "acted": False,
                "reason": "Empty active catalog.",
            }
        )

    option_ids = {o["id"] for o in options}
    clean_scores = {k: float(v) for k, v in (scores or {}).items() if not (k == "allow" and "allow" not in option_ids)}
    prior = float(cfg.get("prior", 0.0))
    margin = float(cfg.get("margin", 0.0))
    threshold = float(cfg.get("threshold", 0.0))

    adjusted: dict[str, float] = {}
    for opt in options:
        oid = opt["id"]
        base = clean_scores.get(oid, -math.inf)
        adjusted[oid] = base + prior if (opt["enforce"] and math.isfinite(base)) else base

    best_id = max(adjusted, key=lambda k: adjusted[k])
    best_score = adjusted[best_id]

    if not math.isfinite(best_score) or best_score < threshold:
        return _result(
            {
                "catalog": catalog,
                "option": "hold",
                "selected_option": None,
                "acted": False,
                "reason": "No eligible score meets the threshold.",
                "adjusted": {k: (v if math.isfinite(v) else None) for k, v in adjusted.items()},
            }
        )

    enforce_ids = [o["id"] for o in options if o["enforce"]]
    if enforce_ids and best_id not in enforce_ids:
        best_enf = max(enforce_ids, key=lambda k: adjusted[k])
        if math.isfinite(adjusted[best_enf]) and (best_score - adjusted[best_enf]) < margin:
            best_id = best_enf

    if best_id == "allow":
        return _result(
            {
                "catalog": catalog,
                "option": "hold",
                "selected_option": None,
                "acted": False,
                "reason": "Allow is unavailable.",
            }
        )

    return _result(
        {
            "catalog": catalog,
            "option": best_id,
            "selected_option": best_id,
            "acted": True,
            "reason": f"Selected '{best_id}' via biased categorical policy.",
            "adjusted": {k: (v if math.isfinite(v) else None) for k, v in adjusted.items()},
        }
    )


def dispatch_action(decision: dict[str, Any], *, keeper: Any = None, entry: Any = None, item_text: str = "") -> dict[str, Any]:
    """Active actuator dispatcher for consultant decisions (never executes tools or emits PASS)."""
    cat = decision.get("catalog")
    opt = decision.get("selected_option")
    if not decision.get("acted") or not opt:
        return {"dispatched": False, "action": "hold"}

    if cat == "memory" and keeper is not None:
        if opt in ("instruction", "decision", "lesson", "state") and item_text:
            stored = keeper.admit(item_text, decision)
            return {"dispatched": bool(stored), "action": f"memory.{opt}"}
        return {"dispatched": True, "action": "memory.drop"}

    if cat == "session":
        return {"dispatched": True, "action": "session.rotate" if opt == "rotate" else "session.continue"}

    if cat == "mcp-miss" and entry is not None:
        return {"dispatched": True, "action": f"mcp.{opt}"}

    return {"dispatched": True, "action": f"{cat}.{opt}"}
