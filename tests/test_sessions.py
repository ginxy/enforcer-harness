import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from eh import sessions
from eh.policy import Policy
from eh.snapshot import Snapshot

HOOK = Path(sessions.__file__).with_name("agent_hook.py")


def test_read_turn_refuses_every_change(tmp_path):
    policy = Policy(tmp_path, "read")
    assert not policy.write("a.txt")[0]
    assert not policy.agy("write_file", {"Path": str(tmp_path / "a.txt")})[0]
    assert not policy.agy("exit_plan_mode", {"plan": "x"})[0]
    assert not policy.claude("Write", {"file_path": "a.txt"})[0]
    assert not policy.codex_change([{"path": str(tmp_path / "a.txt")}])[0]
    assert policy.agy("view_file", {"AbsolutePath": "C:/anything"})[0]
    assert policy.claude("Read", {"file_path": "a.txt"})[0]


def test_write_turn_allows_only_the_approved_files(tmp_path):
    policy = Policy(tmp_path, "write", ["src/a.txt"], check="python -m pytest -q", servers=["eh"])
    assert policy.write("src/a.txt")[0]
    assert policy.write(str(tmp_path / "src" / "A.TXT"))[0] == (os.name == "nt")
    assert policy.write("file:///" + (tmp_path / "src/a.txt").as_posix())[0]
    for outside in ("src/b.txt", "../a.txt", "src/../../a.txt", ".agents/hooks.json", "C:/Windows/a.txt"):
        assert not policy.write(outside)[0], outside
    assert not policy.agy("write_file", {})[0]  # A write that names no file is refused.
    assert not policy.agy("some_new_tool", {})[0]  # So is a tool the harness does not know.
    assert policy.agy("mcp_eh_call", {})[0] and not policy.agy("mcp_other_call", {})[0]
    assert policy.agy("call_mcp_tool", {"ServerName": "eh", "ToolName": "call", "Arguments": {}})[0]
    assert not policy.agy("call_mcp_tool", {"ServerName": "other", "ToolName": "call", "Arguments": {}})[0]
    assert not policy.agy("call_mcp_tool", {})[0]
    assert policy.claude("mcp__eh__call", {})[0] and not policy.claude("mcp__other__call", {})[0]
    assert policy.agy("exit_plan_mode", {"plan": "x"})[0]


@pytest.mark.parametrize("command,allowed", [
    ("git status", True), ("Get-ChildItem -Force", True), ("git log --oneline | findstr fix", True),
    ("python --version", True), ("python -m pytest --version", True), ("python -m pip install x", False), ("python -m pytest -q", True),
    ('"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -Command "Get-Content -Raw .\\a.txt"', True),
    ("Set-Content a.txt hi", False), ("git status; del a.txt", False), ("dir > out.txt", False),
    ("git commit -m x", False), ("git diff --output=x", False), ("python -c \"open('a','w')\"", False),
    ("echo $(del a.txt)", False), ("type a.txt && del a.txt", False), ("rg --pre cmd x", False), ("", False),
    ('powershell -Command "Remove-Item a.txt"', False), ("python -m pytest -q; del a.txt", False),
])
def test_shell_runs_only_look_only_commands_and_the_approved_check(tmp_path, command, allowed):
    assert Policy(tmp_path, "write", [], check="python -m pytest -q").shell(command)[0] is allowed


def test_the_check_runs_with_the_powershell_call_operator_in_front(tmp_path):
    check = '"C:/tools/python.exe" "C:/checks/check.py"'
    policy = Policy(tmp_path, "write", [], check=check)
    assert policy.shell("& " + check)[0] and policy.shell(check)[0]
    assert not policy.shell("& " + check + "; del a.txt")[0]
    # Codex sends the inside of a check that is itself a powershell -Command call, wrapped in its own shell call.
    inside = "if ([IO.File]::Exists('a.txt')) { exit 0 } else { exit 1 }"
    wrapped = Policy(tmp_path, "write", [], check='powershell.exe -NoProfile -Command "' + inside + '"')
    assert wrapped.shell(wrapped.check)[0] and wrapped.shell(inside)[0]
    assert wrapped.shell(["powershell.exe", "-Command", inside])[0]
    assert not wrapped.shell(inside + "; del a.txt")[0]
    quoted = Policy(tmp_path, "write", [], check='python -c "print(b\'a\\r\\n\')"')
    assert quoted.shell('python -c \\"print(b\'a\\\\r\\\\n\')\\"')[0]
    assert not quoted.shell('python -c \\"print(b\'b\')\\"')[0]


def test_the_check_command_does_not_run_in_a_read_turn(tmp_path):
    assert not Policy(tmp_path, "read", check="python -m pytest -q").shell("python -m pytest -q")[0]


def hook(policy_file, flavor, payload, raw=None):
    env = {**os.environ, "EHAR_POLICY": str(policy_file)} if policy_file else {
        k: v for k, v in os.environ.items() if k != "EHAR_POLICY"}
    done = subprocess.run([sys.executable, "-I", str(HOOK), flavor], capture_output=True, env=env,
                          input=raw if raw is not None else json.dumps(payload).encode())
    return json.loads(done.stdout)


def test_hook_denies_whatever_it_cannot_evaluate(tmp_path):
    saved = Policy(tmp_path, "write", ["a.txt"]).save(tmp_path / "policy.json")
    call = lambda name, args: {"toolCall": {"name": name, "args": args}}
    assert hook(saved, "agy", call("write_file", {"Path": str(tmp_path / "a.txt")}))["decision"] == "allow"
    assert hook(saved, "agy", call("write_file", {"Path": str(tmp_path / "b.txt")}))["decision"] == "deny"
    assert hook(saved, "agy", call("run_command", {"CommandLine": "del a.txt"}))["decision"] == "deny"
    assert hook(saved, "agy", None, raw=b"not json")["decision"] == "deny"
    assert hook(saved, "agy", {"unexpected": 1})["decision"] == "deny"
    assert hook(tmp_path / "missing.json", "agy", call("view_file", {}))["decision"] == "deny"
    claude = hook(saved, "claude", {"tool_name": "Write", "tool_input": {"file_path": "b.txt"}})
    assert claude["hookSpecificOutput"]["permissionDecision"] == "deny"
    # Outside a harness session the hook decides nothing.
    assert hook(None, "agy", call("write_file", {"Path": "b.txt"}))["decision"] == "ask"
    assert [json.loads(line)["ok"] for line in open(saved + ".log", encoding="utf-8")] == [True] + [False] * 5


def test_hook_self_test_stops_the_session_when_the_hook_cannot_refuse(tmp_path, monkeypatch):
    saved = Policy(tmp_path, "read").save(tmp_path / "policy.json")
    sessions.check_hook("agy", saved)
    sessions.check_hook("claude", saved)
    broken = tmp_path / "broken_hook.py"
    broken.write_text("raise SystemExit(3)\n", encoding="utf-8")
    monkeypatch.setattr(sessions, "HOOK", broken)
    with pytest.raises(sessions.SessionError):
        sessions.check_hook("agy", saved)


def test_hook_entry_keeps_the_projects_own_hooks_and_waits_for_other_sessions(tmp_path):
    project, holders = tmp_path / "project", tmp_path / "holders"
    (project / ".agents").mkdir(parents=True)
    target = project / ".agents/hooks.json"
    target.write_text(json.dumps({"mine": {"Stop": []}}), encoding="utf-8")
    first = sessions.install_agy_hook(project, holders)
    second = sessions.install_agy_hook(project, holders)
    assert set(json.loads(target.read_text())) == {"mine", sessions.HOOK_NAME}
    sessions.remove_agy_hook(first)
    assert sessions.HOOK_NAME in json.loads(target.read_text())
    sessions.remove_agy_hook(second)
    assert json.loads(target.read_text()) == {"mine": {"Stop": []}}
    target.unlink()
    (project / ".agents").rmdir()
    sessions.remove_agy_hook(sessions.install_agy_hook(project, holders))
    assert not (project / ".agents").exists()


@pytest.mark.skipif(not shutil.which("git"), reason="git is needed for snapshots")
def test_changes_outside_the_approved_files_are_undone_and_kept(tmp_path):
    project = tmp_path / "project"
    (project / "sub").mkdir(parents=True)
    (project / "keep.txt").write_bytes(b"one\r\n")
    (project / "sub/gone.txt").write_text("stay", encoding="utf-8")
    (project / "a.txt").write_text("old", encoding="utf-8")
    snapshot = Snapshot(project, tmp_path / "store")
    record = snapshot.take()
    assert snapshot.changed(record) == []
    (project / "keep.txt").write_bytes(b"changed\r\n")
    (project / "sub/gone.txt").unlink()
    (project / "new.txt").write_text("extra", encoding="utf-8")
    (project / "a.txt").write_text("new", encoding="utf-8")
    changes = snapshot.changed(record)
    assert sorted(changes) == [("A", "new.txt"), ("D", "sub/gone.txt"), ("M", "a.txt"), ("M", "keep.txt")]
    snapshot.undo(record, [c for c in changes if c[1] != "a.txt"], tmp_path / "undone")
    assert (project / "keep.txt").read_bytes() == b"one\r\n"
    assert (project / "sub/gone.txt").read_text() == "stay"
    assert not (project / "new.txt").exists()
    assert (project / "a.txt").read_text() == "new"
    assert (tmp_path / "undone/new.txt").read_text() == "extra"
    assert (tmp_path / "undone/keep.txt").read_bytes() == b"changed\r\n"
    assert not (project / ".git").exists()
    assert snapshot.changed(snapshot.take()) == []


class FakeAgent(sessions.AcpSession):
    cli = "fake"

    def argv(self):
        return [sys.executable, str(Path(__file__).with_name("fake_acp_agent.py"))]


def run_fake(tmp_path, policy, resume=""):
    seen = []
    session = FakeAgent("model", tmp_path, policy, lambda kind, text: seen.append((kind, text)), lambda: None,
                        tmp_path / "records", resume=resume)
    return session, session.run("go", "short"), seen


def test_session_streams_and_answers_each_permission_request_from_the_policy(tmp_path):
    session, answer, seen = run_fake(tmp_path, Policy(tmp_path, "write", ["a.txt"]))
    assert answer == "Working. edit=yes other=no shell=no look=yes"
    assert [text for kind, text in seen if kind == "text"][0] == "Working. "
    assert len([1 for kind, _ in seen if kind == "refused"]) == 2
    assert session.session_id == "fresh" and not session.resumed
    _, answer, _ = run_fake(tmp_path, Policy(tmp_path, "read"))
    assert answer.endswith("edit=no other=no shell=no look=yes")


def test_session_continues_a_stored_conversation_or_starts_a_new_one(tmp_path):
    session, _, _ = run_fake(tmp_path, Policy(tmp_path, "read"), resume="earlier")
    assert session.resumed and session.session_id == "earlier"
    session, _, _ = run_fake(tmp_path, Policy(tmp_path, "read"), resume="gone")
    assert not session.resumed and session.session_id == "fresh"


def test_stopping_the_turn_ends_the_session(tmp_path):
    def stopped():
        raise InterruptedError("Stopped by operator")
    session = FakeAgent("model", tmp_path, Policy(tmp_path, "read"), lambda *a: None, stopped, tmp_path / "records")
    with pytest.raises(InterruptedError):
        session.run("go")
    assert session.wire.proc.poll() is not None
