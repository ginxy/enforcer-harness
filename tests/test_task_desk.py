import pytest

from eh.build_run import apply_edits
from eh.task_desk import LANES, WORKERS, lanes


def test_worker_edits_are_bound_and_validated_before_writing(tmp_path):
    path = tmp_path / "main.py"
    path.write_text("flag = False\n")
    edit = dict(path="main.py", old="False", new="True")
    with pytest.raises(ValueError, match="outside the contract"):
        apply_edits(tmp_path, ["main.py"], [edit, {**edit, "path": "../outside.py"}])
    assert path.read_text() == "flag = False\n"
    apply_edits(tmp_path, ["main.py"], [edit])
    assert path.read_text() == "flag = True\n"


def test_nonexistent_planner_is_visible_and_neon_roles_are_distinct(monkeypatch):
    monkeypatch.setattr("eh.task_desk.shutil.which", lambda exe: exe if exe == "codex" else None)
    assert [row["id"] for row in lanes() if row["installed"]] == ["codex"]
    assert LANES["neon"][2] == "gemini-pro-orchestrator-neon"
    assert WORKERS["neon-worker"][2] == "gemini-4-neon-high"
