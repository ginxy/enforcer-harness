"""Decay, admission and the five startup lines of the memory keeper."""
import pytest

from eh import consultant
from eh.memory import InjectError, Keeper

HOUR, DAY = 3600.0, 86400.0


def chose(option):
    return {"option": option, "acted": True}


def test_only_a_named_class_is_stored_and_drop_or_hold_stores_nothing(tmp_path):
    keeper = Keeper(tmp_path / "m.sqlite3")
    assert keeper.admit("Never push to main.", chose("instruction"), admitted_by="operator", now=0)["stored"]
    assert keeper.admit("Maybe relevant.", chose("drop"), admitted_by="model", now=0) == {
        "stored": False, "class": None, "reason": "Dropped"}
    held = consultant.consult({"catalog": "memory"}, {}, {})
    assert held["option"] == "hold" and not keeper.admit("Unscored.", held, admitted_by="model", now=0)["stored"]
    assert not keeper.admit("PASS claim.", {"option": "PASS", "acted": True}, admitted_by="model", now=0)["stored"]
    assert [item["text"] for item in keeper.items(now=1)] == ["Never push to main."]
    with pytest.raises(ValueError, match="one line"):
        keeper.admit("two\nlines", chose("state"), admitted_by="operator")


def test_state_decays_in_hours_decisions_slowly_and_instructions_never(tmp_path):
    keeper = Keeper(tmp_path / "m.sqlite3")
    for text, kind in (("rule", "instruction"), ("chose sqlite", "decision"), ("tests flake on CI", "lesson"),
                       ("build 12 is running", "state")):
        keeper.admit(text, chose(kind), admitted_by="operator", now=0)
    assert len(keeper.items(now=7 * HOUR)) == 4
    assert [i["class"] for i in keeper.items(now=9 * HOUR)] == ["instruction", "decision", "lesson"]
    assert [i["class"] for i in keeper.items(now=31 * DAY)] == ["instruction"]
    assert [i["class"] for i in keeper.items(now=3000 * DAY)] == ["instruction"]
    keeper.set_lifetime("hours", 2 * HOUR)
    keeper.admit("short", chose("state"), admitted_by="operator", now=3000 * DAY)
    assert len(keeper.items(now=3000 * DAY + HOUR)) == 2 and len(keeper.items(now=3000 * DAY + 3 * HOUR)) == 1
    with pytest.raises(ValueError):
        keeper.set_lifetime("never", 60)


def test_startup_is_five_lines_in_class_order_and_never_trims_to_fit(tmp_path):
    keeper = Keeper(tmp_path / "m.sqlite3")
    for index in range(4):
        keeper.admit(f"state {index}", chose("state"), admitted_by="operator", now=index)
    keeper.admit("lesson", chose("lesson"), admitted_by="operator", now=5)
    keeper.admit("instruction", chose("instruction"), admitted_by="operator", now=6)
    start = keeper.startup(now=7)
    assert start == {"lines": ["instruction", "lesson", "state 3", "state 2", "state 1"], "omitted": 1}
    with pytest.raises(InjectError, match="budget"):
        keeper.startup(budget=10, now=7)
    assert keeper.forget(keeper.items(now=7)[0]["id"]) == {"removed": True}
