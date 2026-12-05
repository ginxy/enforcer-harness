import pytest

from lih.engine import evaluate
from lih.project import ContractError


def test_complete_evidence_is_accepted_deterministically(project, evidence, tmp_path):
    first = evaluate(project, evidence, tmp_path / "first")
    second = evaluate(project, evidence, tmp_path / "second")
    assert first == second
    assert first["allow"] is True
    assert len(first["rules"]) == len(project.contract["rules"])


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "empty",
        "skip",
        "aborted",
        "stale",
        "changed",
        "untrusted",
        "unobservable",
        "ineffective",
        "wrong-red-cause",
        "always-hidden",
        "different-output",
        "missing-implementation",
        "runner-red",
    ],
)
def test_adversarial_evidence_blocks(project, evidence, tmp_path, fault):
    observations = evidence["observations"]
    tests = observations["tests"]["facts"]
    api = observations["api"]["facts"]
    if fault == "missing":
        del observations["tests"]
    elif fault == "empty":
        tests.update(discovered=[], executed=[], passed=[])
    elif fault == "skip":
        tests["skipped"] = [tests["passed"][0]]
    elif fault == "aborted":
        tests["aborted"] = [tests["passed"][0]]
    elif fault == "stale":
        observations["subject"]["facts"]["snapshot_matches"] = False
    elif fault == "changed":
        observations["subject"]["facts"]["unchanged"] = False
    elif fault in {"untrusted", "unobservable"}:
        observations["api"].update(state="UNKNOWN", summary=f"{fault} evidence")
    elif fault == "ineffective":
        api["red_proofs"][0]["detected"] = False
    elif fault == "wrong-red-cause":
        api["red_proofs"][0]["setup_ok"] = False
    elif fault == "always-hidden":
        api["cases"][0]["passed"] = False
    elif fault == "different-output":
        api["equivalent"] = False
    elif fault == "missing-implementation":
        api["subjects"] = ["python"]
    elif fault == "runner-red":
        tests["exit_code"] = 1
    result = evaluate(project, evidence, tmp_path)
    assert result["allow"] is False
    assert any(rule["status"] != "PASS" for rule in result["rules"])


def test_malformed_evidence_is_not_a_decision(project, evidence, tmp_path):
    evidence["context"]["candidate_digest"] = "unidentified"
    with pytest.raises(ContractError, match="schema"):
        evaluate(project, evidence, tmp_path)
