"""Deterministic Law Engine: immutable SHA-256 pinned authorities + OPA Rego & contract evaluation.

The candidate, the authority, and the runner are strictly separated:
- Authority directory must sit outside the candidate directory.
- Authority digest pins the exact contract, bindings, and optional Rego policy files.
- `allow` is strictly the conjunction: every contract rule must be PASS and `blocked_by` empty.
- PASS, FAIL, UNKNOWN, ERROR, and BLOCKED stay strictly distinct. Missing evidence is never green.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from enforcer.secrets_guard import scan_text
from enforcer.types import (
    ContractError,
    GateVerdict,
    VerdictStatus,
    canonical_json,
    hash_tree,
    now_ts,
    sha256_file,
    sha256_json,
)

LEGAL_STATUSES = {
    VerdictStatus.PASS.value,
    VerdictStatus.FAIL.value,
    VerdictStatus.UNKNOWN.value,
    VerdictStatus.ERROR.value,
    VerdictStatus.BLOCKED.value,
}


def find_opa_binary() -> Path | None:
    """Locate a local OPA binary via env var, repo .tools/, or PATH."""
    env_bin = os.environ.get("EHAR_OPA_BIN")
    if env_bin and Path(env_bin).is_file():
        return Path(env_bin)
    local_win = Path(__file__).resolve().parents[2] / ".tools" / "opa.exe"
    if local_win.is_file():
        return local_win
    local_posix = Path(__file__).resolve().parents[2] / ".tools" / "opa"
    if local_posix.is_file():
        return local_posix
    on_path = shutil.which("opa")
    if on_path:
        return Path(on_path)
    return None


def assert_outside(authority_dir: Path, candidate_dir: Path) -> None:
    """Refuse if authority_dir is inside candidate_dir or vice versa."""
    auth = authority_dir.resolve()
    cand = candidate_dir.resolve()
    try:
        auth.relative_to(cand)
        raise ContractError("Authority directory must live outside the candidate directory.")
    except ValueError:
        pass
    try:
        cand.relative_to(auth)
        raise ContractError("Candidate directory must live outside the authority directory.")
    except ValueError:
        pass


def seal_authority(
    contract: dict[str, Any],
    dest_dir: Path,
    *,
    bindings: dict[str, Any] | None = None,
    rego_files: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Write an immutable authority snapshot and compute its SHA-256 pin."""
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    if "rules" not in contract or not isinstance(contract["rules"], list) or not contract["rules"]:
        raise ContractError("Contract must define a non-empty 'rules' list.")

    files_written: list[str] = []
    (dest / "contract.json").write_text(canonical_json(contract), encoding="utf-8")
    files_written.append("contract.json")

    if bindings is not None:
        (dest / "bindings.json").write_text(canonical_json(bindings), encoding="utf-8")
        files_written.append("bindings.json")

    if rego_files:
        pol_dir = dest / "policies"
        pol_dir.mkdir(exist_ok=True)
        for name, content in sorted(rego_files.items()):
            rel = f"policies/{Path(name).name}"
            (dest / rel).write_text(content, encoding="utf-8")
            files_written.append(rel)

    manifest = hash_tree(dest, files_written)
    pin = sha256_json(manifest)
    pin_record = {"authority_sha256": pin, "manifest": manifest, "sealed_at": now_ts()}
    (dest / "authority.pin.json").write_text(canonical_json(pin_record), encoding="utf-8")
    return pin_record


def load_authority(authority_dir: Path, expected_pin: str) -> dict[str, Any]:
    """Load and cryptographically verify a sealed authority against `expected_pin`."""
    dest = Path(authority_dir).resolve()
    pin_file = dest / "authority.pin.json"
    if not pin_file.is_file():
        raise ContractError(f"Authority pin file missing: {pin_file}")
    pin_record = json.loads(pin_file.read_text(encoding="utf-8"))
    recorded_pin = pin_record.get("authority_sha256", "")
    manifest = pin_record.get("manifest") or {}
    if recorded_pin != expected_pin:
        raise ContractError(f"Authority pin mismatch: expected {expected_pin}, found {recorded_pin}")
    recomputed_manifest = hash_tree(dest, list(manifest.keys()))
    if recomputed_manifest != manifest or sha256_json(recomputed_manifest) != expected_pin:
        raise ContractError("Sealed authority files were modified after sealing.")
    contract = json.loads((dest / "contract.json").read_text(encoding="utf-8"))
    bindings = (
        json.loads((dest / "bindings.json").read_text(encoding="utf-8"))
        if (dest / "bindings.json").is_file()
        else {}
    )
    return {
        "authority_sha256": expected_pin,
        "contract": contract,
        "bindings": bindings,
        "dir": str(dest),
    }


def evaluate_with_opa(
    authority_dir: Path,
    gate_input: dict[str, Any],
    contract_rule_ids: set[str],
    *,
    query: str = "data.lih.decision",
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Run pinned OPA with `--strict-builtin-errors` and validate the exact decision shape."""
    opa = find_opa_binary()
    if not opa:
        raise ContractError("OPA binary not found for Rego policy evaluation.")
    pol_dir = authority_dir / "policies"
    regos = sorted(p for p in pol_dir.glob("*.rego") if not p.name.endswith("_test.rego"))
    if not regos:
        raise ContractError("No Rego policy files found in sealed authority.")

    cmd = [str(opa), "eval", "--strict-builtin-errors", "--format", "json", "-I"]
    for rego in regos:
        cmd.extend(["-d", str(rego)])
    cmd.append(query)

    kwargs: dict[str, Any] = {
        "input": canonical_json(gate_input),
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "timeout": timeout,
    }
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    res = subprocess.run(cmd, **kwargs)
    if res.returncode != 0:
        raise ContractError(f"OPA eval failed (rc={res.returncode}): {res.stderr.strip()[:300]}")
    payload = json.loads(res.stdout)
    results = payload.get("result") or []
    if len(results) != 1 or len(results[0].get("expressions") or []) != 1:
        raise ContractError("OPA must return exactly one result expression.")
    decision = results[0]["expressions"][0].get("value")
    if not isinstance(decision, dict) or not isinstance(decision.get("allow"), bool):
        raise ContractError("OPA decision malformed: missing boolean 'allow'.")
    rules = decision.get("rules") or {}
    if set(rules.keys()) != contract_rule_ids:
        raise ContractError("OPA decision rule IDs do not match sealed contract.")
    for rid, rdata in rules.items():
        if not isinstance(rdata, dict) or rdata.get("status") not in LEGAL_STATUSES:
            raise ContractError(f"OPA returned illegal status for rule {rid}.")
    blocked_by = decision.get("blocked_by") or []
    expected_allow = all(r["status"] == VerdictStatus.PASS.value for r in rules.values()) and not blocked_by
    if decision["allow"] != expected_allow:
        raise ContractError("OPA 'allow' bit disagrees with rule conjunction.")
    return decision


def evaluate_contract(
    authority_dir: Path,
    authority_pin: str,
    candidate_dir: Path,
    candidate_files: list[str],
    observations: dict[str, dict[str, Any]],
) -> GateVerdict:
    """Deterministic contract evaluation with prerequisite propagation and secret scanning.

    If the sealed authority contains Rego policies AND OPA is installed, delegates to OPA;
    otherwise evaluates the exact same deterministic conjunction + prerequisite graph in Python.
    """
    assert_outside(authority_dir, candidate_dir)
    loaded = load_authority(authority_dir, authority_pin)
    contract = loaded["contract"]

    manifest = hash_tree(candidate_dir, candidate_files)
    candidate_sha = sha256_json(manifest)

    # Built-in deterministic secret check across all declared candidate files.
    secret_hits: list[str] = []
    for rel in manifest:
        text = (candidate_dir / rel).read_text(encoding="utf-8", errors="replace")
        for f in scan_text(text):
            secret_hits.append(f"{rel}:{f.rule}")

    enriched_obs = dict(observations)
    enriched_obs.setdefault(
        "EVIDENCE-SUBJECT",
        {"status": VerdictStatus.PASS.value, "reason": f"Sealed candidate verified ({candidate_sha[:12]})."},
    )
    enriched_obs.setdefault(
        "SECRETS-CLEAN",
        (
            {"status": VerdictStatus.PASS.value, "reason": "No secrets detected in declared files."}
            if not secret_hits
            else {"status": VerdictStatus.FAIL.value, "reason": "Secrets detected: " + ", ".join(secret_hits[:5])}
        ),
    )

    contract_rules = contract["rules"]
    rule_ids = {r["id"] for r in contract_rules}

    pol_dir = Path(authority_dir) / "policies"
    if pol_dir.is_dir() and any(pol_dir.glob("*.rego")) and find_opa_binary():
        gate_input = {
            "authority_sha256": authority_pin,
            "candidate_sha256": candidate_sha,
            "contract": contract,
            "observations": enriched_obs,
        }
        opa_dec = evaluate_with_opa(Path(authority_dir), gate_input, rule_ids)
        return GateVerdict(
            allow=bool(opa_dec["allow"]),
            authority_sha256=authority_pin,
            candidate_sha256=candidate_sha,
            rules=opa_dec["rules"],
            blocked_by=tuple(opa_dec.get("blocked_by") or ()),
            engine="opa-rego",
        )

    # Deterministic pure-Python evaluation: missing observation -> UNKNOWN (never PASS).
    raw_results: dict[str, dict[str, Any]] = {}
    for rule in contract_rules:
        rid = rule["id"]
        obs = enriched_obs.get(rid)
        if not isinstance(obs, dict) or obs.get("status") not in LEGAL_STATUSES:
            raw_results[rid] = {
                "status": VerdictStatus.UNKNOWN.value,
                "reason": "Missing or invalid observation; missing evidence is never green.",
                "requires": list(rule.get("requires") or ()),
                "statement": rule.get("statement", ""),
            }
        else:
            raw_results[rid] = {
                "status": obs["status"],
                "reason": str(obs.get("reason") or ""),
                "requires": list(rule.get("requires") or ()),
                "statement": rule.get("statement", ""),
            }

    # Propagate non-PASS prerequisites to BLOCKED.
    final_rules: dict[str, dict[str, Any]] = {}
    blocked_by: list[str] = []
    for rule in contract_rules:
        rid = rule["id"]
        entry = dict(raw_results[rid])
        reqs = list(rule.get("requires") or ())
        failed_reqs = [req for req in reqs if raw_results.get(req, {}).get("status") != VerdictStatus.PASS.value]
        if failed_reqs and entry["status"] == VerdictStatus.PASS.value:
            entry["status"] = VerdictStatus.BLOCKED.value
            entry["reason"] = f"Blocked by prerequisite(s): {', '.join(failed_reqs)}"
        if entry["status"] != VerdictStatus.PASS.value:
            blocked_by.append(rid)
        final_rules[rid] = entry

    allow = all(r["status"] == VerdictStatus.PASS.value for r in final_rules.values()) and not blocked_by
    return GateVerdict(
        allow=allow,
        authority_sha256=authority_pin,
        candidate_sha256=candidate_sha,
        rules=final_rules,
        blocked_by=tuple(blocked_by),
        engine="deterministic-python",
    )


def verify_decision_artifact(decision_path: Path, expected_sha256: str) -> dict[str, Any]:
    """Re-hash a stored decision file before receipt issuance or inspection."""
    if not decision_path.is_file():
        raise ContractError(f"Decision file missing: {decision_path}")
    actual = sha256_file(decision_path)
    if actual != expected_sha256:
        raise ContractError("Decision artifact digest changed after evaluation.")
    return json.loads(decision_path.read_text(encoding="utf-8"))
