"""Sealed-Copy Build Runner (`ehar build`): pure `apply_edits` + StepEnforcer + LifeTicker.

Invariants:
- Max 40 edits per batch; every edit must match a declared candidate file and unique `old` string.
- Nothing is written to disk until the ENTIRE edit batch validates.
- Copies candidate to an isolated build directory, runs StepEnforcer (verify + receipt) and LifeTicker.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Callable

from enforcer.law_engine import evaluate_contract
from enforcer.life_ticker import LifeTicker
from enforcer.secrets_guard import assert_no_secrets
from enforcer.step_enforcer import StepEnforcer
from enforcer.types import ContractError, GateVerdict, StepPhase, canonical_json

MAX_EDITS = 40
MAX_DECLARED_BYTES = 18 * 1024
ALLOWED_EDIT_KEYS = {"path", "old", "new"}


def apply_edits(candidate_dir: Path, declared_files: list[str], edits: list[dict[str, Any]]) -> list[str]:
    """Validate every edit purely in memory before writing ANY file."""
    if not isinstance(edits, list):
        raise ContractError("Edits must be a list.")
    if len(edits) > MAX_EDITS:
        raise ContractError(f"Edit batch exceeds limit of {MAX_EDITS}.")

    root = Path(candidate_dir).resolve()
    declared = {Path(f).as_posix().lstrip("./") for f in declared_files}

    # Check declared source cap (18 KB).
    total_bytes = 0
    contents: dict[str, str] = {}
    for rel in sorted(declared):
        p = root / rel
        if not p.is_file():
            raise ContractError(f"Declared candidate file missing: {rel}")
        raw = p.read_bytes()
        total_bytes += len(raw)
        contents[rel] = raw.decode("utf-8")
    if total_bytes > MAX_DECLARED_BYTES:
        raise ContractError(f"Declared source exceeds 18 KB cap ({total_bytes} bytes).")

    touched: set[str] = set()
    for idx, edit in enumerate(edits):
        if not isinstance(edit, dict) or set(edit.keys()) != ALLOWED_EDIT_KEYS:
            raise ContractError(f"Edit #{idx} has invalid keys; expected {sorted(ALLOWED_EDIT_KEYS)}.")
        rel = Path(str(edit["path"])).as_posix().lstrip("./")
        if rel not in declared:
            raise ContractError(f"Edit #{idx} targets undeclared file '{rel}'.")
        old_s = str(edit["old"])
        new_s = str(edit["new"])
        assert_no_secrets(new_s, context=f"edit:{rel}")
        if not old_s:
            raise ContractError(f"Edit #{idx} has empty 'old' string.")
        count = contents[rel].count(old_s)
        if count == 0:
            raise ContractError(f"Edit #{idx} 'old' text not found in '{rel}'.")
        if count > 1:
            raise ContractError(f"Edit #{idx} 'old' text matched {count} times in '{rel}' (must be unique).")
        contents[rel] = contents[rel].replace(old_s, new_s, 1)
        touched.add(rel)

    # All edits validated — commit to disk.
    for rel in sorted(touched):
        (root / rel).write_text(contents[rel], encoding="utf-8")
    return sorted(touched)


def run_sealed_build(
    *,
    run_id: str,
    source_candidate_dir: Path,
    candidate_files: list[str],
    authority_dir: Path,
    authority_pin: str,
    build_root: Path,
    edits: list[dict[str, Any]],
    observer_fn: Callable[[Path], dict[str, dict[str, Any]]],
) -> dict[str, Any]:
    """Execute a full sealed-copy build through both StepEnforcer and LifeTicker."""
    broot = Path(build_root).resolve()
    cand_copy = broot / "candidate"
    state_dir = broot / "state"
    shutil.copytree(source_candidate_dir, cand_copy)

    modified = apply_edits(cand_copy, candidate_files, edits)

    step = StepEnforcer(state_dir)
    init_st = step.init_run(
        run_id=run_id,
        authority_dir=authority_dir,
        authority_sha256=authority_pin,
        candidate_dir=cand_copy,
        candidate_files=candidate_files,
    )
    life = LifeTicker(state_dir)
    life.open_run(run_id)

    agent_log = state_dir / "agent.jsonl"
    completion_ev = {
        "version": 1,
        "event_id": f"{run_id}-done",
        "run_id": run_id,
        "type": "implementation.finished",
        "authority_sha256": authority_pin,
        "candidate_sha256": init_st["candidate_sha256"],
        "claims": {"finished": True, "tested": True, "all_green": True},
    }
    agent_log.write_text(canonical_json(completion_ev) + "\n", encoding="utf-8")

    def _gate(_cfg: dict[str, Any]) -> GateVerdict:
        obs = observer_fn(cand_copy)
        return evaluate_contract(authority_dir, authority_pin, cand_copy, candidate_files, obs)

    st1 = step.tick(agent_log, gate_runner=_gate)
    st_final = step.tick(agent_log, gate_runner=_gate) if st1["phase"] == StepPhase.RECEIPT_PENDING.value else st1

    # Record life claim pointing to the decision file (READING != pass; StepEnforcer owns verdict).
    decision_path = state_dir / "evidence" / f"run-{run_id}" / "decision.json"
    life_log = state_dir / "life.jsonl"
    if decision_path.is_file():
        life_log.write_text(
            canonical_json({"id": f"{run_id}-claim", "type": "claim", "claim": "done", "path": str(decision_path)}) + "\n",
            encoding="utf-8",
        )
    life_st = life.tick(life_log)

    return {
        "run_id": run_id,
        "modified_files": modified,
        "step": st_final,
        "life": life_st,
        "decision_path": str(decision_path) if decision_path.is_file() else "",
    }
