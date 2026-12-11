"""Tests for Enforcer Harness v2 Direct Inline Rich CLI and Hermes-free launcher."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EHAR = ROOT / "scripts/ehar.py"


def _run_ehar(*args, cwd=None, env=None, timeout=90):
    child = {**os.environ, "EH_MEMDB": "0", **(env or {})}
    child.pop("PYTHONUTF8", None)
    child.pop("PYTHONIOENCODING", None)
    return subprocess.run(
        [sys.executable, str(EHAR), *args],
        cwd=cwd or ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        env=child,
    )


def test_ehar_help_and_accounts_need_no_hermes():
    # Strip PATH of any hermes binary by testing with empty mock PATH fallback? No, keep PATH for accounts,
    # verify ehar.py itself does not import or mention prepare_hermes.
    src = EHAR.read_text(encoding="utf-8")
    assert "prepare_hermes" not in src
    assert 'shutil.which("hermes")' not in src

    res_help = _run_ehar("--help")
    assert res_help.returncode == 0
    assert "--inline" in res_help.stdout
    assert "stop-daemon" in res_help.stdout

    res_acc = _run_ehar("accounts")
    assert res_acc.returncode == 0
    for vendor in ("agy", "grok", "codex", "claude"):
        assert vendor in res_acc.stdout


def test_ehar_inspect_intact_and_false_green(tmp_path):
    ws = tmp_path / "ws"
    res_fg = _run_ehar("inspect", "--workspace", str(ws), "--run", "false-green")
    assert res_fg.returncode == 0, res_fg.stderr
    fg = json.loads(res_fg.stdout)
    assert fg["controller"]["phase"] == "BLOCKED"

    res_ok = _run_ehar("inspect", "--workspace", str(ws), "--run", "intact")
    assert res_ok.returncode == 0, res_ok.stderr
    ok = json.loads(res_ok.stdout)
    assert ok["controller"]["phase"] == "DONE"


def test_ehar_status_and_diff_inline(tmp_path):
    proj = tmp_path / "proj"
    ws = tmp_path / "ws"
    proj.mkdir()
    (proj / "sample.txt").write_text("hello\n", encoding="utf-8")

    # start_cockpit waits up to 180s. A 90s kill during the suite hides that result.
    res_st = _run_ehar("status", "--project", str(proj), "--workspace", str(ws), timeout=240)
    assert res_st.returncode == 0, res_st.stderr
    assert "Enforcer Harness" in res_st.stdout

    res_df = _run_ehar("diff", "--project", str(proj), "--workspace", str(ws), timeout=240)
    assert res_df.returncode == 0, res_df.stderr
    assert "Diff" in res_df.stdout


def test_no_ehar_launcher_ahead_of_the_v2_bin():
    import winreg

    launch = Path(os.environ["LOCALAPPDATA"]) / "EnforcerHarness" / "bin"
    bin_dir = os.path.normcase(os.path.normpath(str(launch)))
    names = ("ehar.exe", "ehar.cmd", "ehar.bat")
    user_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment")
    try:
        user, _ = winreg.QueryValueEx(user_key, "Path")
    finally:
        user_key.Close()
    sep = chr(92)
    machine_key = winreg.OpenKey(
        winreg.HKEY_LOCAL_MACHINE,
        "SYSTEM" + sep + "CurrentControlSet" + sep + "Control" + sep + "Session Manager" + sep + "Environment",
    )
    try:
        machine, _ = winreg.QueryValueEx(machine_key, "Path")
    finally:
        machine_key.Close()

    def collect(raw):
        has = False
        before = []
        for entry in str(raw).split(";"):
            if not str(entry).strip():
                continue
            expanded = os.path.normcase(os.path.normpath(os.path.expandvars(entry)))
            if expanded == bin_dir:
                has = True
                break
            before.append(expanded)
        return has, before

    user_has, user_before = collect(user)
    _machine_has, machine_before = collect(machine)
    assert user_has, "user Path does not list the v2 launcher directory"
    conflicts = []
    for directory in user_before + machine_before:
        folder = Path(directory)
        if folder.is_dir() and any((folder / name).is_file() for name in names):
            conflicts.append(directory)
    assert not conflicts, "ehar is ahead of the v2 launcher: " + ", ".join(conflicts)
