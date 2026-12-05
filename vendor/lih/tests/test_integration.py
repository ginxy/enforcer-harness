import os
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest

from lih.cli import main, scaffold
from lih.engine import collect_and_gate
from lih.project import ROOT, ContractError, copy_candidate, load_project, read_json, seal
from lih.render import dashboard


@pytest.fixture
def authority(project, tmp_path):
    directory = tmp_path / "authority"
    pin = seal(project, directory)
    return directory, pin


def test_real_observers_accept_portable_behavior_and_preserve_sources(authority, tmp_path, project):
    directory, pin = authority
    runs = tmp_path / "runs"
    completed = subprocess.run(
        ["bash", str(ROOT / "scripts/ci-gate.sh")],
        env={
            **os.environ,
            "LIH_TRUSTED_HOME": str(ROOT),
            "LIH_AUTHORITY_DIR": str(directory),
            "LIH_AUTHORITY_SHA256": pin,
            "LIH_CANDIDATE_DIR": str(ROOT / "examples/chat"),
            "LIH_OUTPUT_DIR": str(runs),
        },
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr.decode()
    result = read_json(next(runs.glob("run-*/decision.json")))
    assert result["allow"] is True
    assert result["context"]["mode"] == "externally-pinned"
    facts = result["observations"]["api"]["facts"]
    assert facts["equivalent"] is True
    assert len(facts["cases"]) == 10
    assert all(proof["detected"] for proof in facts["red_proofs"])
    assert result["observations"]["subject"]["facts"]["unchanged"] is True
    dashboard(project, [result], tmp_path / "index.html")
    assert "<svg" in (tmp_path / "index.html").read_text()


@pytest.mark.parametrize(
    "old,new,expected",
    [
        ("ENFORCE_OWNER = True", "ENFORCE_OWNER = False", "CHAT-FOREIGN"),
        ("READS_ENABLED = True", "READS_ENABLED = False", "CHAT-OWNER"),
    ],
)
def test_real_defective_candidate_cannot_cross_gate(
    authority, tmp_path, project, old, new, expected
):
    directory, _ = authority
    candidate = tmp_path / "candidate"
    copy_candidate(ROOT / "examples/chat", candidate, project.bindings["candidate_files"])
    path = candidate / "python/server.py"
    path.write_text(path.read_text().replace(old, new))
    runs = tmp_path / "runs"
    assert (
        main(
            [
                "gate",
                "--authority",
                str(directory),
                "--candidate",
                str(candidate),
                "--output",
                str(runs),
            ]
        )
        == 1
    )
    result = read_json(next(runs.glob("run-*/decision.json")))
    assert result["allow"] is False
    assert next(rule for rule in result["rules"] if rule["id"] == expected)["status"] == "FAIL"


def test_cli_and_ci_refuse_missing_external_pin(authority, tmp_path, capsys):
    directory, _ = authority
    assert (
        main(
            [
                "gate",
                "--authority",
                str(directory),
                "--candidate",
                str(ROOT / "examples/chat"),
                "--require-pin",
                "--output",
                str(tmp_path / "runs"),
            ]
        )
        == 2
    )
    assert "external authority pin" in capsys.readouterr().err
    completed = subprocess.run(
        ["bash", str(ROOT / "scripts/ci-gate.sh")],
        env={
            "PATH": "/usr/bin:/bin",
            "LIH_TRUSTED_HOME": str(ROOT),
            "LIH_AUTHORITY_DIR": str(directory),
            "LIH_CANDIDATE_DIR": str(ROOT / "examples/chat"),
            "LIH_OUTPUT_DIR": str(tmp_path / "runs"),
        },
        capture_output=True,
        check=False,
    )
    assert completed.returncode != 0
    assert b"LIH_AUTHORITY_SHA256" in completed.stderr


def test_starter_is_valid_but_cannot_accept_placeholder_sources(project, tmp_path):
    original = deepcopy(project.bindings)
    pack = tmp_path / "starter"
    scaffold(project, pack)
    assert project.bindings == original
    assert main(["check", "--project", str(pack / "project.json")]) == 0
    with pytest.raises(ContractError, match="never overwritten"):
        scaffold(project, pack)
    authority = tmp_path / "starter-authority"
    seal(load_project(pack / "project.json"), authority)
    candidate = tmp_path / "candidate"
    candidate.mkdir()
    with pytest.raises(ContractError, match="candidate source"):
        collect_and_gate(authority, candidate, tmp_path / "runs")


def test_stored_evidence_cannot_be_repainted_after_artifact_change(project, authority, tmp_path):
    directory, _ = authority
    result = collect_and_gate(directory, ROOT / "examples/chat", tmp_path / "runs")
    raw = result["observations"]["tests"]["artifacts"][0]["path"]
    (Path(result["run"]) / raw).write_text("changed")
    with pytest.raises(ContractError, match="changed"):
        dashboard(project, [result], tmp_path / "index.html")


def test_readonly_report_does_not_recollect_or_authorize(project, evidence, tmp_path):
    # Rendering escapes candidate-supplied strings rather than evaluating HTML.
    result = {
        "allow": False,
        "rules": [],
        "context": evidence["context"],
        "name": "</script><script>window.injected=true</script>",
        "run": str(tmp_path),
        "observations": {},
        "created_at": "2026-10-28T00:00:00+00:00",
    }
    dashboard(project, [result], tmp_path / "safe.html")
    text = (tmp_path / "safe.html").read_text()
    assert "</script><script>window.injected" not in text
    assert "\\u003c/script>" in text
