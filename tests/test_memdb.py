"""Project memory: index names, decay, the outbox while the node is down, and the prompt block.

No test reaches a real node: conftest points the module at a closed port.
"""

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "vendor" / "lih" / "src")]

from eh import memdb, memory  # noqa: E402


def test_each_project_has_its_own_three_indices(tmp_path):
    one, two = tmp_path / "Shop Site", tmp_path / "other" / "Shop Site"
    assert memdb.indices(one) == [memdb.project_key(one) + s for s in ("-memories", "-state", "-runs")]
    assert memdb.project_key(one).startswith("eh-shop-site-")
    assert memdb.project_key(one) != memdb.project_key(two)


def test_a_kind_goes_to_its_index_and_the_same_text_keeps_its_id(tmp_path):
    index, first, fields = memdb.document(tmp_path, "lesson", "Scene files use  CRLF", "detail")
    assert index.endswith("-memories") and fields["title"] == "Scene files use CRLF"
    assert memdb.document(tmp_path, "lesson", "scene files use crlf")[1] == first
    assert memdb.document(tmp_path, "state", "The server is down")[0].endswith("-state")
    assert memdb.document(tmp_path, "run", "Add a page", identifier="run-7")[:2] == (memdb.project_key(tmp_path) + "-runs", "run-7")
    assert memdb.document(None, "instruction", "Never push")[0] == memdb.SHARED


def test_instructions_never_fade_and_state_fades_in_days():
    now = dt.datetime(2026, 12, 8)
    old = (now - dt.timedelta(days=30)).isoformat()
    assert memdb.decay({"kind": "instruction", "created": old, "confidence": 1.0}, now) == 1.0
    assert memdb.decay({"kind": "state", "created": old, "confidence": 1.0}, now) == 0.05
    lesson = memdb.decay({"kind": "lesson", "updated": old, "confidence": 1.0}, now)
    assert 0.5 < lesson < 1.0
    assert memdb.decay({"kind": "lesson", "updated": old, "confidence": 1.0, "operator_confirmed": True}, now) > 1.0


def test_a_write_waits_in_the_outbox_while_the_node_is_down(tmp_path):
    before = memdb.status()["waiting"]
    out = memdb.put(tmp_path, "lesson", "The check must accept LF and CRLF")
    assert out == {"stored": False, "queued": True, "id": out["id"], "index": memdb.project_key(tmp_path) + "-memories"}
    assert memdb.status()["waiting"] == before + 1
    waiting = json.loads((memdb.home() / "outbox.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert waiting["fields"]["title"] == "The check must accept LF and CRLF"
    assert memdb.flush()["sent"] == 0  # Still down: nothing is lost.
    assert memdb.status()["waiting"] == before + 1


def test_recall_gives_nothing_and_does_not_raise_while_the_node_is_down(tmp_path):
    found = memdb.recall(tmp_path, "line endings")
    assert found == {"lines": [], "mode": "down", "ids": []}
    assert memdb.block(found) == ""
    text = memdb.block({"lines": ["[lesson] Scene files use CRLF"]})
    assert "- [lesson] Scene files use CRLF" in text and "not orders" in text


def test_a_recalled_line_names_kind_and_result():
    assert memdb.line({"kind": "run", "result": "failed", "title": "Add a page", "body": "Result: Check failed"}) == \
        "[run failed] Add a page - Result: Check failed"
    assert len(memdb.line({"kind": "lesson", "title": "x" * 500})) == 300


def _job():
    spec = importlib.util.spec_from_file_location("project_job", ROOT / "scripts" / "project_job.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_lesson_lines_are_read_from_a_builder_reply():
    job = _job()
    reply = "Done.\nLESSON: The scene files use CRLF line endings.\n- LESSON: Tests start with python -m pytest -q.\nlesson learned: none"
    assert job.LESSON.findall(reply) == ["The scene files use CRLF line endings.", "Tests start with python -m pytest -q."]


def test_search_hits_become_a_short_map_for_the_planner(tmp_path, monkeypatch):
    hits = [{"file": "calc.py", "line": 3, "symbol": "mean", "kind": "Function"},
            {"file": "README.md", "line": 1, "symbol": "README.md#chunk-0", "kind": "Module"}]
    monkeypatch.setattr(memory, "lean", lambda *a, **k: "[lean-ctx gateway: note]\n" + json.dumps(hits))
    text = memory.orientation(tmp_path, "add a median function")
    assert "- calc.py:3 · mean" in text and "- README.md:1\n" in text
    monkeypatch.setattr(memory, "lean", lambda *a, **k: "")
    assert memory.orientation(tmp_path, "add a median function") == ""


def test_an_outline_is_refused_outside_the_project(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        memory.outline(tmp_path, "../elsewhere.py")


def test_lean_scan_timeout_is_cached_and_uses_fast_fallback(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.delenv("EH_LEAN_SEARCH", raising=False)
    memory._SCAN_SKIP.clear()
    try:
        (tmp_path / "stats.py").write_text("def median(values):\n    return sorted(values)[len(values)//2]\n", encoding="utf-8")
        (tmp_path / "venv").mkdir()
        (tmp_path / "venv" / "ignored.py").write_text("def median(values):\n    pass\n", encoding="utf-8")

        calls = []

        def slow_run(*args, **kwargs):
            calls.append(args[0])
            raise subprocess.TimeoutExpired(args[0], kwargs.get("timeout", 1))

        monkeypatch.setattr(memory, "lean_ctx_binary", lambda: "fake-lean-ctx")
        monkeypatch.setattr(memory.subprocess, "run", slow_run)

        first = memory.places(tmp_path, "median")
        assert len(calls) == 1
        assert [h["file"] for h in first] == ["stats.py"]
        assert first[0]["line"] == 1

        # Second call hits circuit breaker and skips subprocess.run
        second = memory.places(tmp_path, "median")
        assert len(calls) == 1
        assert [h["file"] for h in second] == ["stats.py"]

        # repo_map also caches its timeout and returns fallback symbols
        rm1 = memory.repo_map(tmp_path)
        assert len(calls) == 2
        assert "stats.py: median" in rm1
        assert "venv" not in rm1
        rm2 = memory.repo_map(tmp_path)
        assert len(calls) == 2
        assert rm2 == rm1
    finally:
        memory._SCAN_SKIP.clear()
