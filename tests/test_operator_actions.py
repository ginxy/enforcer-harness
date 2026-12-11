"""Operator-only actions: the override seal and the memory store."""
import pytest

from eh.cockpit_backend import Operator
from lih import enforcer


@pytest.fixture(scope="module")
def operator(tmp_path_factory):
    root = tmp_path_factory.mktemp("operator")
    enforcer.demo(root / "demo")
    return Operator(root, root / "demo")


def test_only_an_explicit_operator_override_seals_a_weakening(operator):
    view = operator.execute("intact", "inspect", {})
    pin, rule = view["base"], view["items"]["law"]["CHAT-OWNER"]
    assert rule["requires"]
    draft = operator.execute("intact", "save", dict(base=pin, kind="law", key="CHAT-OWNER", after={**rule, "requires": []}))
    review = dict(id=draft["id"], base=pin)
    preview = operator.execute("intact", "preview", review)
    assert preview["decision"] == "Human review required" and preview["override_available"]
    assert "Weakening" in preview["reason"]
    held = operator.execute("intact", "approve", review)
    assert held["version"] == pin and operator.execute("intact", "inspect", {})["base"] == pin
    # A truthy string is not the operator's switch.
    assert operator.execute("intact", "approve", {**review, "override": "true"})["version"] == pin
    sealed = operator.execute("intact", "approve", {**review, "override": True})
    assert sealed["decision"] == "Sealed by operator override" and sealed["version"] != pin
    after = operator.execute("intact", "inspect", {})
    assert after["base"] == sealed["version"] and after["items"]["law"]["CHAT-OWNER"]["requires"] == []
    # The recorded run keeps the authority it was judged under.
    assert after["identity"]["authority_digest"] == pin


def test_an_agent_offer_stores_nothing_and_the_operator_admits(operator):
    offered = operator.execute("intact", "memory-draft", {"text": "Scenes live in MyScenes.", "proposed_by": "assistant"})
    assert offered["stored"] is False
    assert operator.execute("intact", "inspect", {})["memory_items"] == []
    with pytest.raises(ValueError):
        operator.execute("intact", "memory-admit", {"text": "x", "class": "PASS"})
    stored = operator.execute("intact", "memory-admit", {"text": "Scenes live in MyScenes.", "class": "instruction"})
    assert stored["stored"] and stored["decay"] == "never"
    view = operator.execute("intact", "inspect", {})
    assert [i["text"] for i in view["memory_items"]] == ["Scenes live in MyScenes."]
    assert view["memory_startup"]["lines"] == ["Scenes live in MyScenes."]
    assert view["activity"]["memory-draft"][0]["proposed_by"] == "assistant"
    assert operator.execute("intact", "memory-forget", {"id": stored["id"]}) == {"removed": True}
