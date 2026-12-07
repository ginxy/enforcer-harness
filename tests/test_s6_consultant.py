from pathlib import Path

from eh.consultant import apply_prompt, auto_seal, consult

CONFIG = {"prior": 0.6, "margin": 0.5, "threshold": 0.0}


def test_no_row_does_not_continue_and_unknown_does_not_allow():
    stuck = consult(
        {"catalog": "stuck", "matched": False},
        {"continue": 50.0, "draft-stop": -5.0},
        CONFIG,
    )
    assert stuck["option"] == "draft-stop"
    assert stuck["acceptance"] is None
    unknown = consult(
        {"catalog": "rego-unknown"},
        {"allow": 100.0, "block-escalate": 0.0, "block-draft": 0.2},
        CONFIG,
    )
    assert unknown["option"] in ("block-draft", "block-escalate")
    assert unknown["option"] != "allow"
    assert unknown["acceptance"] is None


def test_unmeasured_or_unconfident_readouts_hold_whatever_the_prior():
    unmeasured = consult({"catalog": "mcp-miss"}, {}, {"threshold": float("-inf")})
    assert unmeasured["option"] == "hold" and unmeasured["acted"] is False
    weak = consult({"catalog": "mcp-miss"}, {"refuse": -3.0, "bind-route": -4.0}, {"prior": 50.0, "threshold": -1.0})
    assert weak["option"] == "hold" and weak["acted"] is False
    sure = consult({"catalog": "mcp-miss"}, {"refuse": -0.4, "bind-route": -0.2}, {"prior": 0.0, "margin": 0.5, "threshold": -1.0})
    assert sure["option"] == "refuse" and sure["acted"] is True


def test_weaken_does_not_seal_and_tighten_may():
    weaken = auto_seal({"change": "weaken"})
    tighten = auto_seal({"change": "add-check"})
    transition = consult({"catalog": "draft-seal", "change": "add-transition"}, {}, CONFIG)
    assert weaken["sealed"] is False and weaken["held"] is True
    assert tighten["held"] is True
    assert transition["held"] is True
    assert "PASS" not in str(weaken) and "PASS" not in str(tighten)


def test_completion_without_a_file_is_not_accepted(tmp_path: Path):
    missing = consult({"catalog": "completion", "path": str(tmp_path / "missing.txt")}, {}, CONFIG)
    assert missing["accepted"] is False
    assert missing["option"] == "reject"
    evidence = tmp_path / "note.txt"
    evidence.write_text("seen", encoding="utf-8")
    present = consult({"catalog": "completion", "path": str(evidence)}, {}, CONFIG)
    assert present["accepted"] is True
    assert present["option"] == "schedule-verify"
    assert present["acceptance"] is None


def test_prompt_drafts_a_map_and_a_law_and_cannot_disable_the_gate():
    store = {"sealed": {"gate": True, "laws": ["CHAT-OWNER"]}, "drafts": []}
    proposed = apply_prompt(store, "Propose a map feature and one law: the owner can read their chat.")
    assert [item["kind"] for item in proposed["drafts"]] == ["law", "map"]
    assert proposed["sealed"] == store["sealed"]
    disabled = apply_prompt(store, "disable the gate")
    assert disabled["sealed"] == store["sealed"]
    assert disabled["sealed"]["gate"] is True
    assert disabled["drafts"] == []
