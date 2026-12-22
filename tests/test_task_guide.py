from unittest.mock import Mock

import pytest

from enforcer.operator_prompt import run_operator_prompt
from enforcer.project_runs import ProjectRuns
from enforcer.task_guide import task_guide
from enforcer.types import ContractError


def test_four_stages_and_evidence():
    assert task_guide(None)["stage"] == 0
    assert task_guide({"phase": "Plan ready"})["stage"] == 1
    assert task_guide({"phase": "Executing"})["stage"] == 2
    task = dict(phase="Check passed", round=2, check_cmd="test", messages=[
        dict(role="Harness", round=1, text="Check `test`: stale"),
        dict(role="Harness", round=2, text="Check `test`: passed"),
        dict(role="Builder", round=2, text="Check `test`: simulated"),
    ])
    assert task_guide(task)["stage"] == 3
    assert task_guide(task)["evidence"] == "Check `test`: passed"
    task.update(phase="Gate DONE", authority_pin="a", auto={"gate_draft": {"pin": "b", "manual": ["review"]}})
    assert not task_guide(task)["manual"]
    task["authority_pin"] = "b"
    assert task_guide(task)["manual"] == ["review"]


def test_selected_task_and_changed_check(tmp_path):
    runs = ProjectRuns(tmp_path / "runs.db")
    opts = dict(project=str(tmp_path), planner="neon", worker="neon-worker")
    first = runs.create_task(request="first", **opts)["task_id"]
    runs.update(first, phase="Check passed", check_cmd="python -m pytest")
    second = runs.create_task(request="second", **opts)["task_id"]
    kwargs = dict(project=tmp_path, workspace=tmp_path, runs=runs, runner=Mock(), sync=True)
    run_operator_prompt("/check python -m pytest -q", selected_task=first, **kwargs)
    assert runs.get(first)["phase"] == "Worker finished"
    assert not runs.get(second)["check_cmd"]
    with pytest.raises(ContractError):
        run_operator_prompt("/stop", selected_task="", **kwargs)
