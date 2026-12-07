"""Materialize reviewable project-specific rules without executing model-supplied code."""

import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from functools import lru_cache
from hashlib import sha256

from lih.project import ROOT, load_authority, load_project, seal, write_json


@lru_cache(maxsize=32)
def sealed_rules(path, pin):
    project, _ = load_authority(Path(path), pin)
    return [
        dict(
            id=r["id"],
            statement=r["statement"],
            parents=r["requires"],
            observer=project.bindings["rules"][r["id"]]["observer"],
        )
        for r in project.contract["rules"]
    ]


@lru_cache(maxsize=32)
def recorded_rules(path, digest):
    content = Path(path).read_bytes()
    if sha256(content).hexdigest() != digest:
        raise ValueError(
            "The recorded decision no longer matches its verification digest."
        )
    return {r["id"]: r for r in json.loads(content)["rules"]}


def rule_graph(job):
    binding = job if job.get("authority") else job.get("gate_draft")
    if not binding:
        return []
    outcomes = {}
    for item in (job.get("gate") or {}).get("jobs", []):
        result = item.get("result") or {}
        if result.get("decision") and result.get("sha256"):
            outcomes = recorded_rules(result["decision"], result["sha256"])
    nodes = []
    for rule in sealed_rules(binding["authority"], binding["pin"]):
        verdict = outcomes.get(rule["id"], {})
        status = (
            "BLOCKED"
            if verdict.get("blocked_by")
            else verdict.get("status", "Awaiting evidence")
        )
        nodes.append(dict(**rule, status=status, reason=verdict.get("reason", "")))
    return nodes


FORMAT = """When asked to create or set up verification for a saved plan, return
{"eh_gate":{"checks":[...],"manual":["outcomes that need human or runtime verification"]}}.
The harness writes and seals the rules in the planning workspace. Only the operator can attach them.
Each check uses a unique descriptive name, a file from the plan, and one of these forms:
{"name":"...","file":"...","kind":"contains","value":"required text"},
{"name":"...","file":"...","kind":"json","path":["atoms","*"],"where":{"type":"Person"},"minimum":1},
or {"name":"...","file":"...","kind":"sha256","value":"known digest"}.
JSON checks traverse object keys and * expands arrays. Optional value tests exact equality and maximum bounds the count.
List any obligation these conditions cannot measure under manual. Do not invent a digest or claim interactive behavior has been tested.
Gate attachment and plan approval are recorded by the controller. Keep those lifecycle steps out of the proposal's manual review list.
Do not search for or write a seal. Return the proposal and let the harness create the artifacts."""


def prepare_gate(directory, spec, proposal):
    if not isinstance(proposal, dict):
        raise ValueError(
            "The gate proposal must contain checks and manual review items."
        )
    checks, manual = proposal.get("checks"), proposal.get("manual")
    if not isinstance(checks, list) or not 1 <= len(checks) <= 60:
        raise ValueError("Supply between 1 and 60 measurable gate checks.")
    if not isinstance(manual, list) or not all(
        isinstance(x, str) and x.strip() for x in manual
    ):
        raise ValueError("List any remaining human verification as text items.")
    names = []
    for check in checks:
        if not isinstance(check, dict) or check.get("file") not in spec["files"]:
            raise ValueError("Every gate check must use a file in the reviewed plan.")
        name = check.get("name")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("Give every gate check a unique name.")
        names.append(name)
        kind = check.get("kind")
        permitted = {"name", "file", "kind", "value"}
        if kind == "json":
            permitted.update(("path", "minimum", "maximum", "where"))
            path, where = check.get("path"), check.get("where", {})
            if (
                not isinstance(path, list)
                or not all(isinstance(k, str) for k in path)
                or not isinstance(where, dict)
            ):
                raise ValueError("A JSON check needs a key path and object filters.")
            low = check.setdefault("minimum", 1)
            high = check.get("maximum", low)
            if (
                type(low) is not int
                or type(high) is not int
                or low < 0
                or high < low
                or (low == 0 and "maximum" not in check)
            ):
                raise ValueError("Use a meaningful range for the JSON match count.")
        elif kind == "sha256":
            if not re.fullmatch("[a-f0-9]{64}", str(check.get("value", ""))):
                raise ValueError("A hash check requires a known lowercase SHA-256.")
        elif (
            kind != "contains"
            or not isinstance(check.get("value"), str)
            or not check["value"]
        ):
            raise ValueError(
                "Use a JSON condition, nonempty text match, or known SHA-256."
            )
        if set(check) - permitted:
            raise ValueError(
                "Unrecognized gate condition: " + str(set(check) - permitted)
            )
    encoded = json.dumps(checks)
    if len(encoded) > 16000:
        raise ValueError(
            "The gate definition is too large. Use more focused conditions."
        )
    program = Path(__file__).with_name("gate_observer.py").read_text(encoding="utf-8")

    def literal(value):
        return value.replace("{", "{{").replace("}", "}}")

    observer = dict(
        kind="junit",
        timeout=90,
        required_cases=names,
        command=[
            "{python}",
            "-I",
            "-c",
            literal(program),
            literal(encoded),
            "{artifacts}/junit.xml",
        ],
    )
    rules, bindings = [], {}
    for key, description, measurement in [
        (
            "SUBJECT",
            "Identify the candidate files before and after observation.",
            "subject",
        ),
        ("INVENTORY", "Observe all approved project checks.", "inventory"),
        ("NO-SKIPS", "Require every check to execute.", "no_skips"),
        (
            "PROJECT-CHECKS",
            "Require every approved content condition to pass.",
            "green",
        ),
    ]:
        rules.append(
            dict(
                id=key,
                category="engineering",
                statement=description,
                requires=[rules[-1]["id"]] if rules else [],
            )
        )
        bindings[key] = dict(
            observer="subject" if measurement == "subject" else "project",
            check=measurement,
        )
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / "sealed-authority"
    with TemporaryDirectory(dir=directory) as temp:
        root = Path(temp)
        for folder, pattern in (
            ("src/lih", "*.py"),
            ("schemas", "*.json"),
            ("policies", "*.rego"),
        ):
            (root / folder).mkdir(parents=True)
            for file in (ROOT / folder).glob(pattern):
                shutil.copyfile(file, root / folder / file.name)
        shutil.copyfile(ROOT / "tools.json", root / "tools.json")
        write_json(
            root / "project.json",
            dict(
                version=1,
                name="Project verification",
                contract="contract.json",
                bindings="bindings.json",
            ),
        )
        description = (
            "Automated content verification. Separate human review: "
            + json.dumps(manual, ensure_ascii=False)
        )
        write_json(
            root / "contract.json",
            dict(version=1, name=spec["goal"], description=description, rules=rules),
        )
        write_json(
            root / "bindings.json",
            dict(
                version=1,
                candidate_files=spec["files"],
                observers={"project": observer},
                rules=bindings,
            ),
        )
        pin = seal(load_project(root / "project.json"), dest)
    draft = dict(
        authority=str(dest), pin=pin, checks=checks, manual=manual, files=spec["files"]
    )
    write_json(directory / "verification-review.json", draft)
    return draft
