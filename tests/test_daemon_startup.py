"""Exercise the real CLI subprocess, including the Windows virtualenv launcher."""
import subprocess

from enforcer import daemon_ctl


def test_daemon_launch_through_wrapper_and_shutdown(tmp_path, monkeypatch):
    workspace = tmp_path / ".enforcer"
    popen = subprocess.Popen
    children = []

    def launch(*args, **kwargs):
        child = popen(*args, **kwargs)
        children.append(child)

        class Wrapper:
            pid = -1
            poll = child.poll

        return Wrapper()

    monkeypatch.setattr(daemon_ctl.subprocess, "Popen", launch)
    try:
        info = daemon_ctl.ensure_daemon(tmp_path, workspace, port=0)
        assert info["started_by_us"]
        assert info["pid"] > 0
        reused = daemon_ctl.ensure_daemon(tmp_path, workspace)
        assert not reused["started_by_us"]
        assert reused["pid"] == info["pid"]
        assert len(children) == 1
    finally:
        daemon_ctl.stop_daemon(workspace)
        for child in children:
            assert child.wait(timeout=8) == 0
    assert not (workspace / "daemon.json").exists()
