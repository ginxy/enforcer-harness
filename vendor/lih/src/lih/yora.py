from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from lih.cockpit import GATE, git
from lih.engine import collect_and_gate
from lih.project import (
    ROOT,
    ContractError,
    Project,
    authority_assets,
    context,
    load_project,
    seal,
    write_json,
)
from lih.render import dashboard

STAGE_MEANINGS = {
    "secret": "No tracked credential files or recognized secret-token content.",
    "skills": "Every skill has valid naming and loadable frontmatter.",
    "claims": "The canonical claim protocol and its consumers conform.",
    "symlinks": "Every Claude skill link resolves to its canonical GitHub skill.",
    "guardrails": "Human-owned guardrails remain unchanged against the branch base.",
    "commits": "Branch commits satisfy the canonical commit convention.",
    "conflicts": "No unresolved merge-conflict marker is tracked.",
    "xref": "Live control-plane cross-references resolve.",
    "adr": "ADR identities, status and catalogue satisfy the canonical hygiene check.",
    "portability": "Tracked shell code obeys bash 3.2 and pipefail portability rules.",
    "legacy": "Live files use registry-derived clone names, not retired names.",
    "suites": "The canonical discovered blocking suites pass, with exclusions disclosed.",
    "binding": "New branch specs have resolvable design bindings in the canonical scope.",
    "tokens": "Generated token tiers match owned data and the committed upstream snapshot.",
    "yaml": "Live control-plane YAML parses under the checker's stated engine.",
    "packs": "Target packs match the reviewed bidirectional count and byte ratchets.",
    "context-floor": "Root instructions are not duplicated or above their pinned byte floor.",
    "model": "Lanes, step map, target packs and outage instructions remain coherent.",
    "guide-bytes": "Engineering guides do not exceed their reviewed size baselines.",
    "spec-preflight": "New branch specs pass the canonical pre-flight; narrowed scope is reported.",
    "read-floor": "Per-step skill and agent reads stay within their reviewed byte floor.",
}


def build_catalog(cockpit: Path, revision: str, base: str) -> dict:
    names = git(cockpit, "ls-tree", "-r", "--name-only", revision).splitlines()
    index = git(cockpit, "show", f"{revision}:docs/decisions/README.md", strip=False)
    records = re.findall(r"\|\s*\*\*\d{4}\*\*\s*\|\s*(.*?)\s*\|", index)
    adr_rows = {}
    for row in records:
        match = re.search(r"\]\((\d{4}-[^)]+\.md)\)", row)
        if match is None:
            raise ContractError("An in-force ADR row cannot be resolved.")
        adr_rows[f"docs/decisions/{match[1]}"] = row
    selected = {
        "AGENTS.md",
        "docs/decisions/README.md",
        "guardrails/README.md",
        "guardrails/git-workflow.md",
        "docs/gitlab/outages.md",
        "docs/gitlab.md",
        "targets/registry.yaml",
        "styleguide/README.md",
        "styleguide/tokens.json",
        "specs/_template/AUTHORING.md",
        GATE,
        "scripts/ci/live-work-claim-checks.py",
        "scripts/ci/fixtures/live-work-claims.json",
        *adr_rows,
        *(name for name in names if re.fullmatch(r"(targets|docs/engineering)/.*\.md", name)),
    }
    sources = []
    for name in sorted(selected):
        if name not in names:
            raise ContractError(f"The current YORA source is missing: {name}")
        content = git(cockpit, "show", f"{revision}:{name}", strip=False)
        heading = re.search(r"^#\s+(.+)$", content, re.M)
        role = (
            "rationale"
            if name in adr_rows
            else "executable"
            if name.startswith("scripts/")
            else "authority index"
            if name == "docs/decisions/README.md"
            else "operative"
        )
        sources.append(
            {
                "path": name,
                "title": heading[1] if heading else name,
                "role": role,
                "status": adr_rows.get(name, "Current at the captured revision."),
                "content": content,
                "sha256": hashlib.sha256(content.encode()).hexdigest(),
            }
        )
    by_path = {source["path"]: source for source in sources}
    golden = by_path["AGENTS.md"]["content"].split("## Golden rules\n", 1)[1]
    rules = []
    for match in re.finditer(r"^(\d+)\. (.*?)(?=^\d+\. |\Z)", golden, re.M | re.S):
        text = match[2].strip()
        coverage = (
            "human gate"
            if "[no script" in text
            else "script-backed"
            if "[check:" in text or "[claim protocol:" in text
            else "advisory"
        )
        rules.append({"number": int(match[1]), "text": text, "coverage": coverage})
    if not rules:
        raise ContractError("The canonical YORA golden-rule section could not be read.")
    registry = by_path["targets/registry.yaml"]["content"]
    lanes = re.search(r"^Lanes: `([^`]+)`", by_path["AGENTS.md"]["content"], re.M)
    if lanes is None:
        raise ContractError("The canonical YORA lane declaration could not be read.")
    return {
        "system": "YORA",
        "revision": revision,
        "base_revision": base,
        "scope": (
            "Committed cockpit control plane and selected product/workflow obligations. "
            "Canonical scripts are executed, not translated into substitute greps. "
            "ADRs retain rationale and supersession notes; they are not automatically binding. "
            "No target application, live GitLab approval or remote freshness is inferred."
        ),
        "sources": sources,
        "golden_rules": rules,
        "targets": re.findall(r"^  ([a-z][a-z0-9-]*):\s*$", registry, re.M),
        "lanes": [lane.strip() for lane in lanes[1].split("\u2192")],
    }


def create_pack(cockpit: Path, destination: Path) -> Project:
    cockpit = cockpit.resolve()
    if destination.exists():
        raise ContractError("YORA capture requires a new destination; existing snapshots are kept.")
    if destination.resolve().is_relative_to(cockpit):
        raise ContractError("YORA output must be outside the read-only cockpit.")
    if Path(git(cockpit, "rev-parse", "--show-toplevel")).resolve() != cockpit:
        raise ContractError("--cockpit must identify the repository root.")
    if git(cockpit, "status", "--porcelain"):
        raise ContractError("Cockpit has uncommitted changes. Capture a clean committed source.")
    revision = git(cockpit, "rev-parse", "HEAD")
    base = git(cockpit, "rev-parse", "refs/remotes/origin/main")
    catalog = build_catalog(cockpit, revision, base)
    gate_source = next(source for source in catalog["sources"] if source["path"] == GATE)
    match = re.search(r"^STEP_NAMES=\(\s*(.*?)^\)", gate_source["content"], re.M | re.S)
    if match is None:
        raise ContractError("The canonical YORA stage inventory cannot be read.")
    stages = match[1].split()
    if len(set(stages)) != len(stages) or set(stages) != set(STAGE_MEANINGS):
        raise ContractError("YORA's stages changed; review their meaning before integration.")
    destination.mkdir(parents=True)
    project_dir, candidate = destination / "project", destination / "candidate"
    project_dir.mkdir()
    candidate.mkdir()
    template = load_project(ROOT / "project.json")
    for relative in authority_assets(template):
        if relative in {
            template.path.name,
            template.config["contract"],
            template.config["bindings"],
        }:
            continue
        target = project_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    parts, hasher = [], hashlib.sha256()
    with tempfile.TemporaryDirectory(prefix="lih-yora-capture-") as temporary:
        bundle = Path(temporary) / "cockpit.bundle"
        git(cockpit, "bundle", "create", str(bundle), "HEAD", "refs/remotes/origin/main")
        with bundle.open("rb") as stream:
            while chunk := stream.read(3_000_000):
                name = f"repository.bundle.{len(parts):03d}"
                (candidate / name).write_bytes(chunk)
                hasher.update(chunk)
                parts.append(name)
    if git(cockpit, "rev-parse", "HEAD") != revision or git(cockpit, "status", "--porcelain"):
        raise ContractError("Cockpit changed during capture; no gate may use this snapshot.")
    repository = {
        "revision": revision,
        "base_revision": base,
        "sha256": hasher.hexdigest(),
        "parts": parts,
    }
    write_json(candidate / "repository.json", repository)
    expected = {"repository": repository, "stages": stages, "gate_sha256": gate_source["sha256"]}
    write_json(project_dir / "conformance/yora.json", expected)
    write_json(project_dir / "sources/yora.json", catalog)
    contract = {
        "version": 1,
        "name": "YORA / real rules and gates",
        "description": catalog["scope"],
        "rules": [],
    }
    bindings = {
        "version": 1,
        "candidate_files": ["repository.json", *parts],
        "observers": {
            "cockpit": {"kind": "cockpit", "timeout": 900, "scenarios": "conformance/yora.json"}
        },
        "rules": {},
    }
    source_by_path = {source["path"]: source for source in catalog["sources"]}

    def add(
        identifier: str,
        category: str,
        statement: str,
        requires: list[str],
        observer: str,
        check: str,
        case: str | None,
        source: str,
        needle: str = "",
    ) -> None:
        content = source_by_path[source]["content"]
        if needle and needle not in content:
            raise ContractError(f"Required source anchor is missing: {source}: {needle}")
        line = content[: content.index(needle)].count("\n") + 1 if needle else 1
        contract["rules"].append(
            {
                "id": identifier,
                "category": category,
                "statement": statement,
                "requires": requires,
                "sources": [{"path": source, "line": line}],
            }
        )
        bindings["rules"][identifier] = {
            "observer": observer,
            "check": check,
            **({"case": case} if case else {}),
        }

    add(
        "EVIDENCE-SUBJECT",
        "engineering",
        "The captured Git subject remains identified and unchanged.",
        [],
        "subject",
        "subject",
        None,
        "docs/engineering/verification-checks.md",
        "A probe proves nothing",
    )
    for stage in stages:
        add(
            f"YORA-{stage.upper()}",
            "workflow" if stage == "claims" else "engineering",
            STAGE_MEANINGS[stage],
            ["EVIDENCE-SUBJECT"],
            "cockpit",
            "gate",
            stage,
            GATE,
            f"if want {stage};" if stage != "suites" else "if want_suites;",
        )
    add(
        "YORA-GATES",
        "engineering",
        "The real unfiltered cockpit gate completes successfully.",
        [f"YORA-{stage.upper()}" for stage in stages],
        "cockpit",
        "gate",
        "unfiltered",
        GATE,
    )
    add(
        "YORA-RED-PROOF",
        "engineering",
        "Real context-floor and conflict gates detect intended defects.",
        ["YORA-CONTEXT-FLOOR", "YORA-CONFLICTS"],
        "cockpit",
        "gate",
        "red-proofs",
        "docs/engineering/verification-checks.md",
        "A gate ships with a construction",
    )
    add(
        "YORA-CLAIM-REPLAY",
        "workflow",
        "Canonical claim histories resolve to their expected ownership.",
        ["YORA-CLAIMS"],
        "cockpit",
        "gate",
        "claim-replay",
        "scripts/ci/live-work-claim-checks.py",
    )
    for identifier, category, statement, source, needle, reason in (
        (
            "YORA-CHAT-PRIVATE",
            "product",
            "Direct chats stay owner-private; foreign and missing reads are indistinguishable.",
            "targets/presentation/decisions.md",
            "Denied and nonexistent",
            "No real authenticated presentation-service ownership/persistence probe is bound. "
            "The portable toy API is not evidence about YORA.",
        ),
        (
            "YORA-UI-CONFORMANCE",
            "product",
            "Real-browser design contracts and full blocking journeys pass; no screenshot gates.",
            "targets/registry.yaml",
            "source scripts/use-node.sh",
            "Real chat-ui browser, design-contract and full journey jobs were not executed here.",
        ),
        (
            "YORA-SERVICE-TESTS",
            "engineering",
            "Presentation meets zero-skip inventory; durability claims observe real MySQL.",
            "targets/registry.yaml",
            "zero-skip-gate.java",
            "No presentation zero-skip inventory or real agent MySQL evidence was collected.",
        ),
        (
            "YORA-REVIEW",
            "workflow",
            "Authorized Review precedes every merge; shipping follows dependencies, cockpit last.",
            "guardrails/git-workflow.md",
            "## The merge rules",
            "No live GitLab approvals, reviewed revisions or linked merge order were read.",
        ),
        (
            "YORA-LIVE-FRESHNESS",
            "workflow",
            "Outages or unproved remote freshness freeze admission; snapshots cannot authorize it.",
            "docs/gitlab/outages.md",
            "",
            "External Git transports are deliberately disabled. Remote freshness and live GitLab "
            "availability are not observations this local snapshot can establish.",
        ),
    ):
        observer = identifier.lower()
        bindings["observers"][observer] = {"kind": "unavailable", "timeout": 1, "reason": reason}
        add(
            identifier,
            category,
            statement,
            ["EVIDENCE-SUBJECT"],
            observer,
            "case",
            identifier,
            source,
            needle,
        )
    write_json(project_dir / "contracts/yora.json", contract)
    write_json(project_dir / "bindings/yora.json", bindings)
    write_json(
        project_dir / "project.json",
        {
            "version": 1,
            "name": contract["name"],
            "contract": "contracts/yora.json",
            "bindings": "bindings/yora.json",
            "catalog": "sources/yora.json",
        },
    )
    return load_project(project_dir / "project.json")


def integrate(cockpit: Path, output: Path) -> tuple[Project, dict]:
    output = output.resolve()
    project = create_pack(cockpit, output / f"snapshot-{uuid.uuid4().hex[:8]}")
    candidate = project.root.parent / "candidate"
    authority = project.root.parent / "authority"
    seal(project, authority)
    result = collect_and_gate(authority, candidate, output / "runs")
    result["label"] = "Real YORA snapshot / full gate"
    write_json(output / "report.json", [result])
    write_json(output / "project-location.json", {"project": str(project.path)})
    dashboard(project, [result], output / "index.html")
    (output / "agent-context.txt").write_text(context(project, "YORA-CONTEXT-FLOOR", 1000))
    return project, result
