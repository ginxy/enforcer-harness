import os
from pathlib import Path

import pytest

from lih.cockpit import GATE, gate_cases, git
from lih.engine import collect_and_gate
from lih.process import run_command
from lih.project import ContractError, load_authority, read_json, seal, write_json
from lih.render import dashboard
from lih.yora import STAGE_MEANINGS, create_pack


@pytest.fixture
def cockpit(tmp_path):
    root = tmp_path / "cockpit"
    root.mkdir()
    files = {
        ".gitignore": ".env\n",
        "AGENTS.md": (
            "# Test cockpit\nLanes: `Backlog \u2192 Sprint \u2192 Spec \u2192 Build "
            "\u2192 Review \u2192 Done`\n## Golden rules\n"
            "1. A human approves. *[no script]*\n"
        ),
        "README.md": "# Test repository\n",
        "docs/decisions/README.md": (
            "# Decisions\n| **0033** | [Private chats](0033-private-chats.md) |\n"
        ),
        "docs/decisions/0033-private-chats.md": "# Private chats\nStatus: accepted\n",
        "guardrails/README.md": "# Human owned\n",
        "guardrails/git-workflow.md": "# Workflow\n## The merge rules\nAuthorized review.\n",
        "docs/gitlab/outages.md": "# Outages\nFail closed.\n",
        "docs/gitlab.md": "# Claims\n",
        "targets/registry.yaml": (
            "targets:\n  ui:\n    verify: source scripts/use-node.sh\n"
            "  presentation:\n    verify: zero-skip-gate.java\n"
        ),
        "targets/presentation/decisions.md": "# Decisions\nDenied and nonexistent are identical.\n",
        "styleguide/README.md": "# Design\n",
        "styleguide/tokens.json": "{}\n",
        "specs/_template/AUTHORING.md": "# Authoring\n",
        "docs/engineering/verification-checks.md": (
            "# Verification\nA probe proves nothing until its subject is asserted.\n"
            "A gate ships with a construction that makes it red.\n"
        ),
        "scripts/ci/fixtures/live-work-claims.json": (
            '{"scenarios":[{"name":"first claim wins","notes":'
            '[{"id":1,"kind":"claim","token":"session-a"}],"expect":{"owner":"session-a"}}]}'
        ),
        "scripts/ci/live-work-claim-checks.py": (
            "from pathlib import Path\n"
            "FIXTURES = Path(__file__).parent / 'fixtures/live-work-claims.json'\n"
            "def check_note_bodies(data): return {}\n"
            "def scenario_notes(scenario, bodies): return scenario['notes']\n"
            "def active_claims(notes): return sorted(notes, key=lambda n: n['id'])\n"
            "def resolve(scenario): "
            "return {'owner': active_claims(scenario['notes'])[0]['token']}\n"
        ),
    }
    script = (
        "#!/usr/bin/env bash\nset -uo pipefail\n"
        "STEP_NAMES=(\n" + " ".join(STAGE_MEANINGS) + "\n)\n"
        'errors=0\nwant() { [ -z "${1:-}" ] || return 0; }\n'
        "_hc_record_error() { errors=$((errors + 1)); }\n"
        'fail() { echo "ERROR: $*"; _hc_record_error "$*"; }\n'
        "want_suites() { return 0; }\n"
        "mkdir -p .hook-checks-logs\n"
        'printf "%s" "${1:-unfiltered}" > .hook-checks-logs/01-fixture.log\n'
        'if [ -L "$HOME/.docker/cli-plugins/docker-compose" ]; then\n'
        'readlink "$HOME/.docker/cli-plugins/docker-compose" > .hook-checks-logs/plugin.log\n'
        "fi\n"
    )
    for stage in STAGE_MEANINGS:
        command = "want_suites" if stage == "suites" else f"want {stage}"
        script += f"if {command}; then\n"
        if stage == "claims":
            script += (
                """if ! bash -c 'test "$PS4" = "+ "'; then """
                'fail "collector trace prefix leaked into a child checker"; fi\n'
            )
        elif stage == "context-floor":
            script += (
                'if [ "$(wc -c < AGENTS.md)" -gt 1000 ]; then '
                'fail "instruction floor grew past its baseline"; fi\n'
            )
        elif stage == "conflicts":
            script += (
                "if grep -q '^<<<<<<<' README.md; then "
                'fail "unresolved merge-conflict marker(s) committed"; fi\n'
            )
        script += f"echo 'checked {stage}'\nfi\n"
    script += (
        'if [ "$errors" -gt 0 ]; then\n'
        'echo "\u2717 CI hook-checks failed ($errors error(s))."\nexit 1\nfi\n'
        "echo '\u2713 CI hook-checks passed.'\n"
    )
    files[GATE] = script
    for name, content in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "add", ".")
    git(
        root,
        "-c",
        "user.name=LiH test",
        "-c",
        "user.email=lih-test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--quiet",
        "-m",
        "test: seed isolated fixture",
    )
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    (root / ".env").write_text("UNTRACKED_PRIVATE_MARKER=not-to-be-exported\n")
    return root


def test_real_bash_trace_attributes_red_and_refuses_incomplete_measurement(cockpit, tmp_path):
    (cockpit / "README.md").write_text("<<<<<<< deliberate regression\n")
    trace, log = tmp_path / "trace.log", tmp_path / "gate.log"
    code = run_command(
        ["bash", "-x", str(cockpit / GATE)],
        cockpit,
        log,
        10,
        env={**os.environ, "PS4": "+LIH:${BASH_SOURCE[0]}:${FUNCNAME[0]:-main}:${LINENO}: "},
        stderr_log=trace,
    )
    cases = gate_cases(trace, log.read_text(), code, list(STAGE_MEANINGS), cockpit / GATE)
    states = {case["id"]: case["status"] for case in cases}
    assert states["conflicts"] == states["unfiltered"] == "FAIL"
    assert states["context-floor"] == "PASS"
    cases = gate_cases(trace, "", code, list(STAGE_MEANINGS), cockpit / GATE)
    assert cases[-1]["status"] == "ERROR"
    assert all(case["status"] == "UNKNOWN" for case in cases[:-1])


def test_capture_and_actual_subprocess_gate_keep_source_private_and_gaps_unknown(
    cockpit, tmp_path, monkeypatch
):
    compose = tmp_path / "compose-plugin"
    compose.write_text("#!/bin/sh\nexit 0\n")
    compose.chmod(0o755)
    monkeypatch.setattr("lih.cockpit.shutil.which", lambda name: str(compose))
    before = git(cockpit, "status", "--porcelain")
    project = create_pack(cockpit, tmp_path / "capture")
    assert git(cockpit, "status", "--porcelain") == before
    catalog = read_json(project.root / project.config["catalog"])
    assert len([source for source in catalog["sources"] if source["role"] == "rationale"]) == 1
    assert "UNTRACKED_PRIVATE_MARKER" not in str(catalog)
    authority = tmp_path / "authority"
    pin = seal(project, authority)
    result = collect_and_gate(
        authority, project.root.parent / "candidate", tmp_path / "runs", pin, True
    )
    assert result["allow"] is False
    measured = {
        case["id"]: case["status"] for case in result["observations"]["cockpit"]["facts"]["cases"]
    }
    assert set(measured.values()) == {"PASS"}
    assert all(
        proof["detected"] for proof in result["observations"]["cockpit"]["facts"]["red_proofs"]
    )
    assert (
        next(rule for rule in result["rules"] if rule["id"] == "YORA-REVIEW")["status"] == "UNKNOWN"
    )
    assert git(cockpit, "status", "--porcelain") == before
    assert (cockpit / ".env").read_text().startswith("UNTRACKED_PRIVATE_MARKER=")
    dashboard(project, [result], tmp_path / "index.html")
    assert "YORA" in (tmp_path / "index.html").read_text()
    assert len(result["observations"]["cockpit"]["facts"]["traces"]) == 1
    log = Path(result["run"]) / "observers/cockpit/canonical-suite-logs/01-fixture.log"
    assert log.read_text() == "unfiltered"
    assert (log.parent / "plugin.log").read_text().strip() == str(compose.resolve())
    from lih.cli import main

    report = tmp_path / "historical.html"
    assert main(["report", result["run"], "--output", str(report)]) == 0
    assert str(authority / "project.json") in report.read_text()
    catalog_path = authority / project.config["catalog"]
    catalog_path.write_text("{}")
    with pytest.raises(ContractError, match="changed"):
        load_authority(authority, pin)


def test_dirty_source_or_source_inside_output_is_refused(cockpit, tmp_path):
    with pytest.raises(ContractError, match="outside"):
        create_pack(cockpit, cockpit / "output")
    (cockpit / "README.md").write_text("changed source\n")
    with pytest.raises(ContractError, match="uncommitted"):
        create_pack(cockpit, tmp_path / "output")


def test_yora_capture_is_not_a_junit_starter(cockpit, tmp_path):
    from lih.cli import scaffold

    project = create_pack(cockpit, tmp_path / "capture")
    with pytest.raises(ContractError, match="JUnit starter"):
        scaffold(project, tmp_path / "starter")


@pytest.mark.parametrize("fault", ["missing-case", "duplicate-case", "invalid-status"])
def test_gate_policy_cannot_accept_missing_or_ambiguous_stage(cockpit, tmp_path, fault):
    from lih.engine import evaluate

    project = create_pack(cockpit, tmp_path / "capture")
    contract = {**project.contract, "rules": [project.contract["rules"][1]]}
    contract["rules"][0]["requires"] = []
    binding = project.bindings["rules"][contract["rules"][0]["id"]]
    project.contract = contract
    project.bindings = {
        **project.bindings,
        "rules": {contract["rules"][0]["id"]: binding},
    }
    cases = [{"id": binding["case"], "status": "PASS", "reason": "observed"}]
    if fault == "missing-case":
        cases = []
    elif fault == "duplicate-case":
        cases *= 2
    else:
        cases[0]["status"] = "probably"
    evidence = {
        "version": 1,
        "context": {
            "candidate_digest": "0" * 64,
            "authority_digest": "1" * 64,
            "mode": "local-demonstration",
            "source_files": ["repository.json"],
        },
        "contract": contract,
        "bindings": project.bindings,
        "observations": {
            "cockpit": {
                "state": "OBSERVED",
                "summary": "collected",
                "facts": {"cases": cases},
                "artifacts": [],
            }
        },
    }
    result = evaluate(project, evidence, tmp_path / "evaluation")
    assert result["allow"] is False
    assert result["rules"][0]["status"] == "ERROR"


def test_catalog_content_must_match_its_source_digest(cockpit, tmp_path):
    from lih.project import load_project

    project = create_pack(cockpit, tmp_path / "capture")
    path = project.root / project.config["catalog"]
    catalog = read_json(path)
    catalog["sources"][0]["content"] = "rewritten rationale"
    write_json(path, catalog)
    with pytest.raises(ContractError, match="digest mismatch"):
        load_project(project.path)
