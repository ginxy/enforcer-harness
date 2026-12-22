from __future__ import annotations

from pathlib import Path

from enforcer.agent_hook import evaluate_hook
from enforcer.policy import Policy
from enforcer.sessions import self_test_hook
from enforcer.snapshot import Snapshot


def test_policy_read_write_and_hook_self_test(tmp_path: Path):
    (tmp_path / "allowed.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "other.py").write_text("y = 1\n", encoding="utf-8")

    read_pol = Policy(tmp_path, mode="read")
    assert not read_pol.allow_write_path("allowed.py").allowed
    assert read_pol.allow_shell("git status").allowed
    assert not read_pol.allow_shell("git push origin main").allowed

    write_pol = Policy(tmp_path, mode="write", files=["allowed.py"], check="pytest -q", programs=["python"])
    assert write_pol.allow_write_path("allowed.py").allowed
    assert not write_pol.allow_write_path("other.py").allowed
    assert write_pol.allow_shell("pytest -q").allowed
    assert write_pol.allow_shell("python -m unittest").allowed
    assert not write_pol.allow_shell("python -c 'x' && echo hi").allowed
    assert not read_pol.judge_tool("exit_plan_mode", {}, flavor="agy").allowed
    assert write_pol.judge_tool("exit_plan_mode", {}, flavor="agy").allowed

    pol_file = Path(write_pol.save(tmp_path / "policy.json"))
    # Self-test hook for both agy and claude flavors.
    self_test_hook("agy", pol_file)
    self_test_hook("claude", pol_file)

    # Missing policy fails closed.
    res = evaluate_hook("agy", {"toolCall": {"name": "read_file", "args": {}}}, str(tmp_path / "missing.json"))
    assert res["decision"] == "deny"


def test_snapshot_restores_unscoped_and_preserves_undone(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "in_scope.py").write_text("v1\n", encoding="utf-8")
    (proj / "out_scope.py").write_text("orig\n", encoding="utf-8")

    snap = Snapshot(proj, tmp_path / "snap_store")
    snap.take()

    # Simulate agent modifying both files and creating an unscoped new file.
    (proj / "in_scope.py").write_text("v2\n", encoding="utf-8")
    (proj / "out_scope.py").write_text("hacked\n", encoding="utf-8")
    (proj / "extra.txt").write_text("surprise\n", encoding="utf-8")

    undone_dir = tmp_path / "undone"
    reverted = snap.restore_unscoped(["in_scope.py"], undone_dir)
    assert reverted == ["extra.txt", "out_scope.py"]
    assert (proj / "in_scope.py").read_text(encoding="utf-8") == "v2\n"
    assert (proj / "out_scope.py").read_text(encoding="utf-8") == "orig\n"
    assert not (proj / "extra.txt").exists()
    assert (undone_dir / "out_scope.py").read_text(encoding="utf-8") == "hacked\n"
    assert (undone_dir / "extra.txt").read_text(encoding="utf-8") == "surprise\n"


def test_policy_security_hardening_and_mcp(tmp_path: Path):
    import os

    pol = Policy(
        tmp_path,
        mode="write",
        files=["src/app.py", ".agents/hooks.json"],
        check='python -c "print(1)"',
        servers=["eh"],
    )
    # Multi-path move must refuse if destination is outside scope.
    assert not pol.judge_tool(
        "move", {"source": "src/app.py", "destination": "secret.txt"}, flavor="agy"
    ).allowed
    # Case-insensitive hook protection on Windows (and exact on POSIX).
    hook_variant = ".AGENTS/HOOKS.JSON" if os.name == "nt" else ".agents/hooks.json"
    assert not pol.allow_write_path(hook_variant).allowed
    # A write turn may leave Claude's plan mode. The file scope still applies to later edits.
    assert pol.judge_tool("ExitPlanMode", {}, flavor="claude").allowed
    assert not Policy(tmp_path, mode="read").judge_tool("ExitPlanMode", {}, flavor="claude").allowed
    # MCP tools: agy mcp_<srv>_*, call_mcp_tool, and ACP use_tool.
    assert pol.judge_tool("mcp_eh_call", {}, flavor="agy").allowed
    assert not pol.judge_tool("mcp_evil_call", {}, flavor="agy").allowed
    assert pol.judge_tool("call_mcp_tool", {"ServerName": "eh", "ToolName": "call"}, flavor="agy").allowed
    assert not pol.judge_tool("call_mcp_tool", {"ServerName": "evil", "ToolName": "call"}, flavor="agy").allowed
    assert pol.acp({"kind": "other", "title": "use_tool", "rawInput": {"tool_name": "mcp__eh__call"}})[0]
    assert not pol.acp({"kind": "other", "title": "use_tool", "rawInput": {"tool_name": "mcp__evil__call"}})[0]
    # Escaped quotes / unwrapped check matching.
    assert pol.allow_shell('python -c \\"print(1)\\"').allowed
    # agy edit_file passes Target (search string) and Replacement alongside Path — Target is NOT a file path!
    assert pol.judge_tool(
        "edit_file",
        {"Path": str(tmp_path / "src/app.py"), "Target": 'print("old")', "Replacement": 'print("new")'},
        flavor="agy",
    ).allowed
    assert not pol.judge_tool(
        "edit_file",
        {"Path": str(tmp_path / "src/other.py"), "Target": 'print("old")', "Replacement": 'print("new")'},
        flavor="agy",
    ).allowed


def test_agy_hook_holder_refcounting_and_snapshot_excludes_enforcer(tmp_path: Path):
    from enforcer.sessions import install_agy_hook, remove_agy_hook

    proj = tmp_path / "proj"
    proj.mkdir()
    holders = tmp_path / "holders"

    target1, h1 = install_agy_hook(proj, holders_dir=holders)
    target2, h2 = install_agy_hook(proj, holders_dir=holders)
    assert target1 == target2 and target1.is_file()
    # Removing first holder must keep hook intact for second concurrent session.
    remove_agy_hook(proj, holder=h1)
    assert target1.is_file()
    # Removing last holder removes hook.
    remove_agy_hook(proj, holder=h2)
    assert not target1.exists()

    # Snapshot must not touch .enforcer/ state files inside the project.
    (proj / ".enforcer").mkdir()
    (proj / ".enforcer" / "operator.sqlite3").write_text("db-v1", encoding="utf-8")
    (proj / "ok.txt").write_text("v1", encoding="utf-8")
    snap = Snapshot(proj, tmp_path / "snap_store")
    snap.take()
    (proj / ".enforcer" / "operator.sqlite3").write_text("db-v2", encoding="utf-8")
    (proj / ".enforcer" / "new_state.json").write_text("{}", encoding="utf-8")
    reverted = snap.restore_unscoped([], tmp_path / "undone_enforcer")
    assert reverted == []
    assert (proj / ".enforcer" / "operator.sqlite3").read_text(encoding="utf-8") == "db-v2"
    assert (proj / ".enforcer" / "new_state.json").exists()
