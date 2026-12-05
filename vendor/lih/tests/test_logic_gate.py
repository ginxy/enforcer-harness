"""End-to-end gate evidence: a correct feature is accepted, each typical defect is rejected.

One workspace claims projects-core; every case restores the reference implementation,
applies one defect and judges the candidate with the real engine (OPA, pytest, HTTP probes,
guard-off mutant). The asserted obligation must FAIL, not merely be BLOCKED.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from lih.logic import gate, measure
from lih.logic.workspace import Workspace
from lih.project import ROOT, ContractError, read_json

pytestmark = pytest.mark.skipif(not (ROOT / ".tools/opa").is_file(), reason="needs .tools/opa")

FIXTURE = ROOT / "tests/fixtures/taskboard/projects_core"
SERVICE = "app/features/projects_core/service.py"
STORE = "app/features/projects_core/store.py"
ROUTES = "app/features/projects_core/routes.py"
TESTS = "tests/test_projects_core.py"

OWNED = "    return access.require_owner(store.get(project_id), user)\n"
LIST_SQL = 'f"SELECT * FROM project WHERE {access.owner_clause()} ORDER BY rowid", (user,)'
CREATE_VALUES = 'values = resources.payload("project", body, "create")'
HAND = (
    "    row = store.get(project_id)\n"
    "    if row is None or row['owner'] != user:\n"
    "        raise NotFound('not found')\n"
    "    return row\n"
)
COUNT_SQL = '\n\ndef count() -> int:\n    return db.one("SELECT COUNT(*) AS n FROM project")["n"]\n'
TEST_GET_404 = (
    '    result = client.call("projects.get", user="bob", params={"project": made["id"]})\n'
)

MEMORY_STORE = """from app.core import db

_ROWS: dict[str, dict] = {}


def insert(owner: str, values: dict) -> dict:
    row = {"id": db.new_id(), "owner": owner, **values}
    _ROWS[row["id"]] = row
    return row


def get(item_id: str) -> dict | None:
    return _ROWS.get(item_id)


def list_for(user: str) -> list[dict]:
    return [row for row in _ROWS.values() if row["owner"] == user]
"""


def replace(old: str, new: str):
    def edit(text: str) -> str:
        assert text.count(old) == 1, old
        return text.replace(old, new)

    return edit


DEFECTS = {
    "no-owner-guard": (
        {
            SERVICE: replace(
                OWNED, "    return store.get(project_id) or access.require_owner(None, user)\n"
            )
        },
        ["OWNER-ISOLATION@projects.get", "TESTS-PASS@taskboard"],
    ),
    "hand-rolled-guard": (
        {SERVICE: lambda text: "from app.core.http import NotFound\n" + replace(OWNED, HAND)(text)},
        ["GUARD-RED@projects.get", "TESTS-RED@taskboard"],
    ),
    "list-unfiltered": (
        {STORE: replace(LIST_SQL, '"SELECT * FROM project ORDER BY rowid"')},
        ["LIST-ISOLATION@projects.list"],
    ),
    "list-hand-filtered": (
        {
            STORE: replace(
                LIST_SQL, '"SELECT * FROM project WHERE owner = ? ORDER BY rowid", (user,)'
            )
        },
        ["GUARD-RED@projects.list", "TESTS-RED@taskboard"],
    ),
    "no-validation": (
        {
            SERVICE: replace(
                CREATE_VALUES,
                'values = {"name": body.get("name"), "description": body.get("description", "")}',
            )
        },
        ["VALIDATION@projects.create"],
    ),
    "wrong-status": (
        {ROUTES: replace("return created(", "return ok(")},
        ["SERVES@projects.create"],
    ),
    "memory-store": ({STORE: MEMORY_STORE}, ["PERSISTENCE@project"]),
    "missing-route": (
        {ROUTES: replace('@endpoint("projects.list")\n', "")},
        ["SURFACE@taskboard"],
    ),
    "boot-crash": (
        {
            ROUTES: lambda text: text
            + '\n\n@endpoint("projects.delete")\ndef delete(req):\n    pass\n'
        },
        ["BOOTS@taskboard"],
    ),
    "sql-in-service": (
        {
            SERVICE: lambda text: text.replace(
                "from app.core import access, resources",
                "from app.core import access, db, resources",
            )
            + COUNT_SQL
        },
        ["LAYERS@taskboard"],
    ),
    "forbidden-import": (
        {SERVICE: lambda text: "import os\n" + text},
        ["LAYERS@taskboard"],
    ),
    "test-imports-guard": (
        {TESTS: lambda text: "from app.core import access  # noqa: F401\n" + text},
        ["LAYERS@taskboard"],
    ),
    "missing-test": (
        {TESTS: lambda text: text.split("def test_list_isolation__projects_list")[0]},
        ["TESTS-INVENTORY@taskboard"],
    ),
    "skipped-test": (
        {
            TESTS: lambda text: "import pytest\n\n"
            + text.replace(
                "def test_serves__projects_get",
                '@pytest.mark.skip(reason="later")\ndef test_serves__projects_get',
            )
        },
        ["TESTS-NO-SKIP@taskboard"],
    ),
    "vacuous-isolation-test": (
        {
            TESTS: replace(
                TEST_GET_404 + "    assert result.status == 404\n",
                TEST_GET_404 + "    assert result.status in (200, 404)\n",
            )
        },
        ["TESTS-RED@taskboard"],
    ),
    "kernel-edit": (
        {"app/core/access.py": lambda text: text + "\n# tweak\n"},
        ["SUBJECT@taskboard"],
    ),
    "out-of-scope-file": (
        {"app/features/tasks_core/helper.py": lambda text: "VALUE = 1\n"},
        ["SCOPE@taskboard"],
    ),
}


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    base = tmp_path_factory.mktemp("lih-gate")
    ws = Workspace.init(ROOT / "maps/taskboard.json", base / "candidate", base / "state")
    feature, _ = ws.claim()
    assert feature == "projects-core"
    return ws


def restore(ws: Workspace) -> None:
    subprocess.run(["git", "reset", "-q", "--hard"], cwd=ws.candidate, check=True)
    subprocess.run(["git", "clean", "-q", "-fd"], cwd=ws.candidate, check=True)
    ws.write_kernel(ws.context().active)
    shutil.copytree(FIXTURE, ws.candidate, dirs_exist_ok=True)


def apply(ws: Workspace, edits: dict) -> None:
    for name, edit in edits.items():
        path = ws.candidate / name
        if isinstance(edit, str):
            path.write_text(edit)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(edit(path.read_text() if path.is_file() else ""))


def statuses(decision: dict) -> dict[str, str]:
    return {item["id"]: item["status"] for item in decision["obligations"]}


def test_reference_feature_is_accepted(workspace):
    restore(workspace)
    decision, _ = workspace.judge("verify")
    failing = {k: v for k, v in statuses(decision).items() if v != "PASS"}
    assert decision["allow"], failing
    assert decision["counts"]["PASS"] == len(decision["obligations"]) >= 20


@pytest.mark.parametrize("name", sorted(DEFECTS))
def test_defect_is_rejected(workspace, name):
    edits, expected = DEFECTS[name]
    restore(workspace)
    apply(workspace, edits)
    decision, _ = workspace.judge("verify")
    found = statuses(decision)
    assert not decision["allow"]
    assert {obligation: found.get(obligation) for obligation in expected} == {
        obligation: "FAIL" for obligation in expected
    }


def test_gate_refuses_snapshot_changes_during_collection(workspace, monkeypatch):
    restore(workspace)
    collect = measure.tests

    def changing_tests(candidate, *args, **kwargs):
        facts = collect(candidate, *args, **kwargs)
        if candidate.name == "snapshot":
            path = candidate / SERVICE
            path.write_text(path.read_text() + "\n# changed during collection\n")
        return facts

    monkeypatch.setattr(measure, "tests", changing_tests)
    directory = workspace.run_dir("projects-core", "drift")
    with pytest.raises(ContractError, match="Snapshot source changed"):
        gate.run(workspace.context(), workspace.candidate, directory)
    assert (directory / "facts.json").is_file()
    assert (directory / "sources.json").is_file()
    assert not (directory / "decision.json").exists()


@pytest.mark.parametrize("change", ["unchanged", "edit", "symlink"])
def test_submit_binds_acceptance_to_measured_sources(tmp_path, monkeypatch, change):
    ws = Workspace.init(ROOT / "maps/taskboard.json", tmp_path / "candidate", tmp_path / "state")
    ws.claim()
    shutil.copytree(FIXTURE, ws.candidate, dirs_exist_ok=True)
    judge = ws.judge

    def changing_judge(kind):
        decision, directory = judge(kind)
        assert decision["allow"]
        if change == "edit":
            path = ws.candidate / SERVICE
            path.write_text(path.read_text() + "\n# edited after collection\n")
        elif change == "symlink":
            (ws.candidate / "linked.py").symlink_to(ws.candidate / SERVICE)
        return decision, directory

    monkeypatch.setattr(ws, "judge", changing_judge)
    verdict, decision, directory = ws.submit()
    assert read_json(directory / "decision.json") == decision
    state = ws.state()
    if change == "unchanged":
        assert verdict == "ACCEPTED"
        assert decision["allow"]
        assert state["baseline"] == 1
        assert state["features"]["projects-core"]["status"] == "accepted"
        return
    assert verdict == "REJECTED"
    assert not decision["allow"]
    assert decision["drift"]
    assert state["baseline"] == 0
    assert state["features"]["projects-core"]["status"] == "active"
    assert state["features"]["projects-core"]["attempts"] == 1
