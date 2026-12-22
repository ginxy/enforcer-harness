"""Project-specific sealed-rule gates: proposal validation, SHA-256 sealing, deterministic evaluation,
and dual-order local decision model routing (`attach` vs `halt`).

The model only proposes measurable checks and routes `attach` vs `halt`.
Deterministic code validates, seals, pins, and evaluates every check. The model never decides PASS.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from enforcer.law_engine import assert_outside, load_authority, seal_authority

GATE_FORMAT = """Return ONE JSON object and nothing else:
{"eh_gate":{"checks":[...],"manual":["outcomes that need human or runtime verification"]}}
Each check uses a unique descriptive name, a file from the plan, and one of these forms:
{"name":"...","file":"...","kind":"contains","value":"required text"},
{"name":"...","file":"...","kind":"json","path":["atoms","*"],"where":{"type":"Person"},"minimum":1},
or {"name":"...","file":"...","kind":"sha256","value":"known lowercase 64-hex digest"}.
List any obligation these conditions cannot measure under manual."""


def authority_root(task_id: str) -> Path:
    """Return a directory guaranteed to sit outside the project tree for sealed authorities."""
    base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "EnforcerHarness" / "authorities"
    return (base / task_id).resolve()


def parse_gate_proposal(text: str) -> dict[str, Any]:
    """Extract `eh_gate` (or top-level `checks`/`manual`) JSON from a planner reply."""
    raw = (text or "").strip()
    candidates = []
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.S)
    if fence:
        candidates.append(fence.group(1))
    start, end = raw.find("{"), raw.rfind("}")
    if 0 <= start < end:
        candidates.append(raw[start:end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            if isinstance(data.get("eh_gate"), dict):
                return data["eh_gate"]
            if "checks" in data:
                return data
    raise ValueError("Planner did not return a JSON gate proposal.")


def validate_proposal(spec: dict[str, Any], proposal: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    if not isinstance(proposal, dict):
        raise ValueError("The gate proposal must contain checks and manual review items.")
    checks = proposal.get("checks")
    manual = proposal.get("manual", [])
    if not isinstance(checks, list) or not 1 <= len(checks) <= 60:
        raise ValueError("Supply between 1 and 60 measurable gate checks.")
    if not isinstance(manual, list) or not all(isinstance(x, str) and x.strip() for x in manual):
        raise ValueError("List any remaining human verification as non-empty text items.")
    allowed_files = set(spec.get("files") or [])
    names: list[str] = []
    cleaned: list[dict[str, Any]] = []
    for raw_check in checks:
        if not isinstance(raw_check, dict) or raw_check.get("file") not in allowed_files:
            raise ValueError("Every gate check must use a file in the reviewed plan.")
        check = dict(raw_check)
        name = check.get("name")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("Give every gate check a unique name.")
        names.append(name)
        kind = check.get("kind")
        permitted = {"name", "file", "kind", "value"}
        if kind == "json":
            permitted.update(("path", "minimum", "maximum", "where"))
            path, where = check.get("path"), check.get("where", {})
            if not isinstance(path, list) or not all(isinstance(k, str) for k in path) or not isinstance(where, dict):
                raise ValueError("A JSON check needs a key path and object filters.")
            low = check.setdefault("minimum", 1)
            high = check.get("maximum", low)
            if type(low) is not int or type(high) is not int or low < 0 or high < low or (low == 0 and "maximum" not in check):
                raise ValueError("Use a meaningful range for the JSON match count.")
        elif kind == "sha256":
            if not re.fullmatch("[a-f0-9]{64}", str(check.get("value", ""))):
                raise ValueError("A hash check requires a known lowercase SHA-256.")
        elif kind != "contains" or not isinstance(check.get("value"), str) or not check["value"]:
            raise ValueError("Use a JSON condition, nonempty text match, or known SHA-256.")
        if set(check) - permitted:
            raise ValueError("Unrecognized gate condition: " + str(set(check) - permitted))
        cleaned.append(check)
    if len(json.dumps(cleaned)) > 16000:
        raise ValueError("The gate definition is too large. Use more focused conditions.")
    return cleaned, list(manual)


def prepare_gate(authority_dir: Path, project: Path, spec: dict[str, Any], proposal: dict[str, Any]) -> dict[str, Any]:
    """Validate proposal and write a SHA-256 pinned authority outside `project`."""
    checks, manual = validate_proposal(spec, proposal)
    dest = Path(authority_dir).resolve()
    assert_outside(dest, Path(project))

    rules = [
        {"id": "SUBJECT", "category": "engineering", "statement": "Identify candidate files.", "requires": []},
        {"id": "INVENTORY", "category": "engineering", "statement": "Observe all approved project checks.", "requires": ["SUBJECT"]},
        {"id": "NO-SKIPS", "category": "engineering", "statement": "Require every check to execute.", "requires": ["INVENTORY"]},
        {"id": "PROJECT-CHECKS", "category": "engineering", "statement": "Require every approved content condition to pass.", "requires": ["NO-SKIPS"]},
    ]
    contract = {
        "version": 1,
        "name": spec.get("summary") or "Project verification",
        "description": "Automated content verification. Manual: " + json.dumps(manual, ensure_ascii=False),
        "rules": rules,
    }
    bindings = {
        "version": 1,
        "candidate_files": list(spec.get("files") or []),
        "checks": checks,
        "manual": manual,
    }
    pin_record = seal_authority(contract, dest, bindings=bindings)
    return {
        "authority": str(dest),
        "pin": pin_record["authority_sha256"],
        "checks": checks,
        "manual": manual,
        "files": list(spec.get("files") or []),
    }


def evaluate_check(project: Path, check: dict[str, Any]) -> tuple[bool, str]:
    """Deterministic check evaluator (ported from v2 gate_observer.py)."""
    target = (Path(project) / check["file"]).resolve()
    try:
        source = target.read_bytes()
    except OSError as exc:
        return False, f"Cannot read {check['file']}: {exc}"
    kind = check["kind"]
    if kind == "sha256":
        got = hashlib.sha256(source).hexdigest()
        return (got == check["value"], "" if got == check["value"] else f"sha256 mismatch ({got[:12]}...)")
    if kind == "contains":
        text = source.decode("utf-8-sig", "replace")
        ok = check["value"] in text
        return (ok, "" if ok else f"{check['file']} does not contain required text")
    try:
        nodes: list[Any] = [json.loads(source)]
    except ValueError as exc:
        return False, f"{check['file']} is not valid JSON: {exc}"
    for key in check["path"]:
        next_nodes: list[Any] = []
        for node in nodes:
            if key == "*" and isinstance(node, list):
                next_nodes.extend(node)
            elif isinstance(node, dict) and key in node:
                next_nodes.append(node[key])
        nodes = next_nodes
    if "value" in check:
        nodes = [n for n in nodes if type(n) is type(check["value"]) and n == check["value"]]
    for key, value in check.get("where", {}).items():
        nodes = [n for n in nodes if isinstance(n, dict) and key in n and type(n[key]) is type(value) and n[key] == value]
    low = check["minimum"]
    ok = len(nodes) >= low and ("maximum" not in check or len(nodes) <= check["maximum"])
    return (ok, "" if ok else f"JSON match count {len(nodes)} outside allowed range")


def run_sealed_gate(project: Path, authority_dir: Path | str, expected_pin: str) -> dict[str, Any]:
    """Cryptographically verify the pinned authority and run all its deterministic checks."""
    auth_path = Path(authority_dir).resolve()
    proj_path = Path(project).resolve()
    assert_outside(auth_path, proj_path)
    loaded = load_authority(auth_path, expected_pin)
    bindings = loaded.get("bindings") or {}
    checks = bindings.get("checks") or []
    if not checks:
        raise ValueError("Sealed authority contains no checks.")
    passed: list[str] = []
    failed: list[dict[str, str]] = []
    for check in checks:
        ok, reason = evaluate_check(proj_path, check)
        if ok:
            passed.append(check["name"])
        else:
            failed.append({"name": check["name"], "file": check["file"], "reason": reason})
    allow = len(failed) == 0 and len(passed) == len(checks)
    summary = (
        f"Gate DONE ({len(passed)}/{len(checks)} checks passed)"
        if allow
        else "Gate BLOCKED: " + "; ".join(f"{f['name']}: {f['reason']}" for f in failed)[:600]
    )
    return {
        "allow": allow,
        "pin": expected_pin,
        "passed": passed,
        "failed": failed,
        "manual": bindings.get("manual") or [],
        "summary": summary,
    }


def decide_gate_attachment(task_request: str, spec: dict[str, Any], draft: dict[str, Any]) -> tuple[bool, float, str]:
    """Dual-order unbiased local CPU decision model routing: attach sealed rules or halt."""
    from enforcer import model_pass

    checks_desc = "; ".join(f"{c['name']} ({c['kind']} on {c['file']})" for c in draft.get("checks", [])[:8])
    situation = (
        "An approved plan asks for sealed verification rules, and the harness has validated and sealed them.\n"
        "Choose 'attach' when the sealed checks match the task and approved plan.\n"
        "Choose 'halt' when the checks look suspicious, mismatched, or need operator review.\n"
        f"Task: {str(task_request)[:800]}\n"
        f"Plan files: {', '.join(spec.get('files') or [])}\n"
        f"Sealed checks: {checks_desc[:600]}\n"
        "Options: attach = attach the sealed rules before building; halt = stop and ask the operator."
    )
    try:
        first = float(model_pass.distribution(situation, ["attach", "halt"])["probabilities"]["attach"])
        second = float(model_pass.distribution(situation, ["halt", "attach"])["probabilities"]["attach"])
        share = (first + second) / 2.0
    except InterruptedError:
        raise
    except Exception as exc:
        return False, 0.0, f"decision model unavailable ({str(exc)[:120]})"
    if share >= 0.5:
        return True, share, f"decision model approved attaching sealed rules ({share:.0%})"
    return False, share, f"decision model halted gate attachment ({share:.0%})"
