"""The operator's independent check: what starts, and what a failure says."""
import os
import subprocess
import sys

import pytest

from eh.project_runs import check_argv, check_failure

windows = pytest.mark.skipif(os.name != "nt", reason="Windows command resolution")


@windows
def test_real_executable_starts_directly_with_its_arguments_untouched():
    command = subprocess.list2cmdline([sys.executable]) + ' -c "import sys; sys.exit(len(sys.argv[1]) - 9)" "two words"'
    assert check_argv(command) == command
    assert subprocess.run(check_argv(command), timeout=30).returncode == 0


@windows
@pytest.mark.parametrize("command,expected", [
    ("type note.txt", 0),
    ('findstr /c:"Hello from" note.txt', 0),
    ("type note.txt | findstr Hello", 0),
    ("type missing.txt", 1),
    ("no-such-check-command-eh arg", 1),
])
def test_builtins_pipelines_and_unknown_commands_run_through_the_shell(tmp_path, command, expected):
    (tmp_path / "note.txt").write_text("Hello from Enforcer", encoding="utf-8")
    result = subprocess.run(check_argv(command), cwd=tmp_path, capture_output=True, timeout=30)
    assert bool(result.returncode) == bool(expected)


def test_failure_line_names_the_unwritten_file_before_any_traceback():
    line = check_failure(1, "FileNotFoundError: [Errno 2] No such file", ["scene.json"])
    assert line.startswith("Check exited with code 1. The approved file scene.json does not exist yet.")
    assert "not found on this PC" in check_failure(9009, "", [])
    assert check_failure(3, "AssertionError: bonds", []) == "Check exited with code 3. AssertionError: bonds"


def _wait(store):
    import time
    for _ in range(300):
        job = store.state("test")["job"]
        if job["phase"] not in ("Checking", "Reviewing"):
            return job
        time.sleep(0.2)
    raise AssertionError(job["phase"])


@windows
def test_run_check_reports_the_unwritten_file_then_passes_once_it_exists(tmp_path):
    import json
    import time
    from test_project_sessions import workspace

    store, project = workspace(tmp_path)
    now = time.time()
    spec = dict(goal="Write a note", steps=["write"], files=["note.txt"], obligations=["exists"], memory=[], check="type note.txt")
    with store.db() as db:
        db.execute(
            """INSERT INTO project_runs(id,project,task,lane,phase,answer,started,updated,spec)
                      VALUES ('test',?,'Write a note','grok','Worker finished','Stopped early',?,?,?)""",
            (str(project), now, now, json.dumps(spec)),
        )
    with pytest.raises(ValueError, match="Enter a check command"):
        store.command(dict(action="check", id="test", revision=0, check=""))
    store.command(dict(action="check", id="test", revision=0, check="type note.txt"))
    job = _wait(store)
    assert job["phase"] == "Check failed", job["events"][-8:]
    assert "note.txt does not exist yet" in job["error"]
    (project / "note.txt").write_text("Hello", encoding="utf-8")
    store.command(dict(action="check", id="test", revision=job["revision"], check="type note.txt"))
    job = _wait(store)
    assert job["phase"] == "Check passed", (job["error"], job["events"][-8:])
    assert not job["error"]
