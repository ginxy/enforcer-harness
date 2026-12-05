import pytest

from lih.observers import parse_junit
from lih.project import ROOT, ContractError, read_json
from lih.workflow import State, replay, transition


def test_junit_distinguishes_skip_abort_and_assertion_failure(tmp_path):
    path = tmp_path / "junit.xml"
    path.write_text("""<testsuite tests="4">
      <testcase name="pass"/>
      <testcase name="skip"><skipped/></testcase>
      <testcase name="abort"><error message="setup"/></testcase>
      <testcase name="red"><failure message="ownership"/></testcase>
    </testsuite>""")
    result = parse_junit(path, 1)
    assert result["passed"] == ["pass"]
    assert result["executed"] == ["pass", "red"]
    assert result["skipped"] == ["skip"]
    assert result["aborted"] == ["abort"]


def test_missing_or_ambiguous_junit_is_not_a_pass(tmp_path):
    path = tmp_path / "junit.xml"
    with pytest.raises(FileNotFoundError):
        parse_junit(path, 0)
    path.write_text('<testsuite><testcase name="same"/><testcase name="same"/></testsuite>')
    with pytest.raises(ContractError, match="unique"):
        parse_junit(path, 0)


def test_concrete_workflow_replays_required_traces():
    result = replay(read_json(ROOT / "conformance/review.json"))
    assert all(case["passed"] for case in result["cases"])
    denied = [
        step for trace in result["traces"] for step in trace["steps"] if not step["actual_allowed"]
    ]
    assert denied and all(step["before"] == step["after"] for step in denied)
    state = State(lane="Review", revision=2, approved_revision=1, approved_by="reviewer")
    assert transition(state, "merge", "shipper") == (False, state)
