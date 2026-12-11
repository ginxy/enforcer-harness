import json
import os
import subprocess
import sys
import sqlite3
from pathlib import Path

import pytest

from eh import consultant, ticker
from eh.mcp_entry import Entry, load_sealed
from eh.memory import InjectError, inject


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("separator", ["\n", "\r\n", "\r"])
def test_inject_counts_physical_lines_without_mutation(separator):
    original = [separator.join(["one", "two", "", "four", "five", "six"])]
    entry = original.copy()
    with pytest.raises(InjectError, match="6 lines"):
        inject(entry)
    assert entry == original


def test_bare_advance_and_late_red(tmp_path):
    state = tmp_path / "state"
    ticker.open_run(state, "test")
    log = tmp_path / "events"
    def send(**event):
        with log.open("a") as f:
            f.write(json.dumps({"id": str(f.tell()), **event}) + "\n")
        return ticker.tick(state, log)
    assert send(type="advance")["life_phase"] == "ENDED"
    assert send(type="advance", path=str(log))["life_phase"] == "READING"
    for phase in ["READ", "STAMPED", "MERGED"]:
        assert send(type="advance")["life_phase"] == phase
    send(type="main",status="red")
    result = send(type="advance")
    assert (result["life_phase"],result["uncoupled"],result["committed"]) == ("MERGED",True,0)
    assert ticker.tick(state,log)["jobs"] == result["jobs"]


def test_dynamic_child_and_shared_abstention():
    entry = Entry(*load_sealed())
    assert entry.call("chat.read",{"echo":"varying test input"})["result"]["echo"] == "varying test input"
    hold = consultant.consult({"catalog":"rego-unknown"},{"allow":20}, {})
    assert hold["option"] == "hold" and hold["selected_option"] is None and hold["reason"]


def test_launcher_and_persisted_authority(tmp_path):
    env = {k:v for k,v in os.environ.items() if k not in ("PYTHONPATH","PYTEST_ADDOPTS")}
    command = [sys.executable,str(ROOT/"scripts/cockpit.py"),"--workspace",str(tmp_path)]
    def cli(action, request=None, fails=False):
        args = command + [action]
        if request:
            path = tmp_path/"request.json"
            path.write_text(json.dumps(request))
            args += ["--input",str(path)]
        proc = subprocess.run(args,env=env,capture_output=True,text=True,cwd=tmp_path)
        if fails:
            assert proc.returncode != 0 and "Stale approval" in proc.stderr
            return
        assert proc.returncode == 0,proc.stderr
        return json.loads(proc.stdout)
    base = cli("inspect")
    work = cli("feature", {"key": "projects-core"})
    assert work["obligations"] and work["matrix"]["projects-core"]
    feature = base["items"]["feature"]["projects-core"]
    invalid = cli("save",dict(base=base["base"],kind="feature",key="projects-core",
                              after={**feature,"depends_on":["missing-feature"]}))
    request = tmp_path / "invalid.json"
    request.write_text(json.dumps(dict(id=invalid["id"],base=base["base"])))
    invalid_result = subprocess.run(command+["preview","--input",str(request)],capture_output=True,text=True,env=env)
    assert invalid_result.returncode and "missing-feature" in invalid_result.stderr
    assert cli("inspect")["base"] == base["base"]
    pin = base["base"]
    assert base["controller"]["phase"] == "DONE" and base["controller"]["receipt_href"]
    rule = base["items"]["law"]["CHAT-OWNER"]

    # Agent proposals never auto-seal even when operator auto-seal is enabled.
    from eh.cockpit_backend import Operator

    with sqlite3.connect(tmp_path / "operator.sqlite3") as db:
        db.execute("UPDATE policy SET enabled = 1")
    operator = Operator(tmp_path, tmp_path / "demo")
    agent_draft = operator.execute("intact", "propose", {
        "kind": "law", "key": "CHAT-OWNER", "base": pin,
        "changes": {"requires": ["EVIDENCE-SUBJECT", "TEST-GREEN"]},
    })
    assert agent_draft["proposed_by"] == "agent"
    mem_draft = operator.execute("intact", "memory-draft", {"text": "Keep checks single-line."})
    assert mem_draft["stored"] is False and mem_draft["proposed_by"] == "agent"
    assert cli("reopen", {"id": agent_draft["id"]}) == agent_draft
    assert cli("inspect")["base"] == pin
    with sqlite3.connect(tmp_path / "operator.sqlite3") as db:
        db.execute("UPDATE policy SET enabled = 0")

    def propose(after,kind="law",key="CHAT-OWNER"):
        draft = cli("save",dict(base=pin,kind=kind,key=key,after=after,change="add-check"))
        assert cli("reopen",{"id":draft["id"]})==draft
        return dict(id=draft["id"],base=pin)
    weaker = propose({**rule,"requires":[]})
    assert cli("approve",weaker)["decision"]=="Human review required"
    transition = propose({"from":"ENDED","to":"MERGED"},"transition","ENDED")
    assert cli("preview",transition)["rights"][1]["to"] == "MERGED"
    teeth = propose({"id":"red-main-stops","program":"eh.teeth.unknown"},"teeth","red-main-stops")
    assert "unresolved" in cli("preview",teeth)["errors"][0]
    stronger = propose({**rule,"requires":[*rule["requires"],"TEST-GREEN"]})
    preview = cli("preview",stronger)
    assert preview["decision"]=="Eligible tightening" and cli("inspect")["base"]==pin
    assert {j["run"]:j["verify"] for j in preview["jobs"]}=={"intact":True,"false-green":False}
    assert cli("approve",stronger)["version"]!=pin
    cli("approve",weaker,fails=True)
    changed=cli("inspect")
    assert changed["identity"]["authority_digest"]==pin
    assert changed["items"]["law"]["CHAT-OWNER"]["requires"]==["EVIDENCE-SUBJECT","TEST-GREEN"]
    state = tmp_path / "demo/intact/state"
    ticker.open_run(state, "intact")
    log = state / "life.jsonl"
    log.write_text(json.dumps({"type":"advance","id":"read","path":str(log)})+"\n")
    assert ticker.tick(state,log)["committed"] == 1
    life = cli("inspect")["controller"]["life"]
    assert (life["life_phase"],life["next_job"]) == ("READING","READ")
    with sqlite3.connect(state / "eh.sqlite3") as db:
        db.execute("UPDATE subject SET candidate='different revision'")
    assert cli("inspect")["controller"]["life"] is None
    evidence, = (state/"evidence").glob("run-*/input.json")
    altered = json.loads(evidence.read_bytes())
    altered["observations"]["subject"]["facts"]["unchanged"] = False
    evidence.write_text(json.dumps(altered))
    refused = subprocess.run(command+["inspect"],env=env,capture_output=True,text=True)
    assert refused.returncode and "producing verification job" in refused.stderr
