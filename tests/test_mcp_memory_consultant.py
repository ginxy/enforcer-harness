from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from enforcer.consultant import CATALOGS, auto_seal, consult, dispatch_action
from enforcer.drafts import DraftStore
from enforcer.mcp_entry import MCPEntry, read_mcp_message, serve_stdio
from enforcer.memory import HybridMemory, InjectError, Keeper, accept_handoff, inject
from enforcer.types import ContractError


def test_mcp_entry_auto_framing_and_three_chain_draft():
    entry = MCPEntry()
    assert [t["name"] for t in entry.TOOLS] == ["call", "run_pipeline"]

    # 3 identical chains auto-drafts a pipeline that STILL refuses to execute.
    for _ in range(3):
        assert entry.call("project.search", {"query": "foo"})["ok"] is True
        assert entry.call("project.outline", {"file": "a.py"})["ok"] is True
    assert "draft.project.search.project.outline" in entry.drafted_pipelines
    assert entry.run_pipeline("draft.project.search.project.outline")["ok"] is False

    # Test Content-Length LSP framing round-trip.
    req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode("utf-8")
    framed_in = io.BytesIO(f"Content-Length: {len(req)}\r\n\r\n".encode("ascii") + req)
    framed_out = io.BytesIO()
    serve_stdio(entry, stdin=framed_in, stdout=framed_out)
    framed_out.seek(0)
    reply, framing = read_mcp_message(framed_out)
    assert framing == "framed"
    assert len(reply["result"]["tools"]) == 2

    # Test NDJSON framing round-trip.
    nd_in = io.BytesIO(req + b"\n")
    nd_out = io.BytesIO()
    serve_stdio(entry, stdin=nd_in, stdout=nd_out)
    nd_out.seek(0)
    reply2, framing2 = read_mcp_message(nd_out)
    assert framing2 == "ndjson"
    assert len(reply2["result"]["tools"]) == 2


def test_mcp_bound_routes_search_outline_memory_and_status(tmp_path: Path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "app.py").write_text("def hello():\n    return 'wallet'\n", encoding="utf-8")
    workspace = tmp_path / "ws"
    HybridMemory(workspace / "hybrid_memory.sqlite3").put(
        project=str(project.resolve()),
        kind="lesson",
        title="Wallet note",
        body="The wallet lives in app.py",
        operator_confirmed=True,
    )
    entry = MCPEntry(project=project, workspace=workspace)
    found = entry.call("project.search", {"query": "wallet"})
    assert found["ok"] is True
    assert found["result"]["matches"][0]["file"] == "app.py"
    outline = entry.call("project.outline", {"file": "app.py"})
    assert any("def hello" in line for line in outline["result"]["symbols"])
    mapped = entry.call("project.map", {})
    assert "app.py" in mapped["result"]["files"]
    remembered = entry.call("project.memory", {"query": "wallet"})
    assert remembered["result"]["hits"][0]["title"] == "Wallet note"
    status = entry.call("project.status", {})
    assert status["result"]["task"] is None
    assert status["result"]["teeth_rows"] == 12
    outside = entry.call("project.outline", {"file": "../secret.txt"})
    assert outside["result"]["error"]
    pipe = entry.run_pipeline("build.context", {"query": "wallet"})
    assert pipe["ok"] is True


def test_memory_keeper_hybrid_rrf_and_handoff(tmp_path: Path):
    keeper = Keeper(tmp_path / "mem.sqlite3")
    assert keeper.admit("Always run pytest", {"acted": True, "selected_option": "instruction"}) is True
    assert keeper.admit("Dropped note", {"acted": True, "selected_option": "drop"}) is False
    assert len(keeper.startup()["lines"]) == 1

    with pytest.raises(InjectError):
        inject(["1", "2", "3", "4", "5", "6"])
    with pytest.raises(InjectError):
        inject(["x" * 100], budget=50)

    ev = tmp_path / "ev.json"
    ev.write_text("{}", encoding="utf-8")
    ok = accept_handoff(
        {"phase": "VERIFY_PENDING", "obligations": ["R1"], "evidence_path": str(ev), "next_job": "verify", "digest": "a" * 64},
        "BUILDING",
        verify_paths=True,
    )
    assert ok["started"] is True
    bad = accept_handoff({"phase": "VERIFY_PENDING"}, "BUILDING")
    assert bad["started"] is False and bad["phase"] == "BUILDING"

    hm = HybridMemory(tmp_path / "hybrid.sqlite3")
    hm.put(project="/proj", kind="lesson", title="SQLite WAL mode", body="Always enable WAL for concurrent ticks", operator_confirmed=True)
    hm.put(project="/proj", kind="decision", title="Use Textual TUI", body="Replace legacy terminal wrapper with native Textual")
    hits = hm.search("/proj", "WAL concurrent sqlite", limit=5)
    assert hits and hits[0]["title"] == "SQLite WAL mode"


def test_consultant_all_catalogs_and_monotone_drafts(tmp_path: Path):
    assert len(CATALOGS) == 11
    # Unmatched stuck short-circuits to draft-stop even if continue has score 100.
    r = consult("stuck", {"matched": False}, {"continue": 100.0})
    assert r["selected_option"] == "draft-stop" and r["acceptance"] is None

    # Enforce bias with margin.
    r2 = consult("off-table", {}, {"refuse-draft": 1.0, "ask-orchestrator": 1.2}, {"prior": 0.6, "margin": 0.5, "threshold": 0.0})
    assert r2["selected_option"] == "refuse-draft"

    # Monotone auto-seal: adding a prerequisite seals; removing holds.
    tight = auto_seal({"kind": "law", "before": {"id": "L1", "requires": ["A"]}, "after": {"id": "L1", "requires": ["A", "B"]}})
    assert tight["sealed"] is True
    weak = auto_seal({"kind": "law", "before": {"id": "L1", "requires": ["A", "B"]}, "after": {"id": "L1", "requires": ["A"]}})
    assert weak["sealed"] is False and weak["held"] is True

    # DraftStore stale-base detection & monotone review.
    ds = DraftStore(tmp_path / "drafts.sqlite3")
    ds.set_pin("p" * 64)
    d = ds.save(
        kind="law",
        key="L1",
        base_pin="p" * 64,
        before={"id": "L1", "requires": ["A"]},
        after={"id": "L1", "requires": ["A", "B"]},
        author="operator",
    )
    reviewed = ds.review(d["draft_id"], expected_base="p" * 64, auto_seal_switch=True)
    assert reviewed["status"] == "sealed"
    with pytest.raises(ContractError):
        ds.preview(d["draft_id"], expected_base="q" * 64)

    # Actuator dispatch.
    keeper = Keeper(tmp_path / "k.sqlite3")
    act = dispatch_action(
        {"catalog": "memory", "acted": True, "selected_option": "lesson"},
        keeper=keeper,
        item_text="Pin OPA hashes.",
    )
    assert act["dispatched"] is True and act["action"] == "memory.lesson"
