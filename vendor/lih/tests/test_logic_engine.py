"""LiH v2 engine: map lint, derivation, work selection, stop control and action authorization."""

from __future__ import annotations

import copy
import json

import pytest

from lih.logic import gate, hooks, measure, model
from lih.logic.workspace import Workspace
from lih.project import ROOT, ContractError

pytestmark = pytest.mark.skipif(not (ROOT / ".tools/opa").is_file(), reason="needs .tools/opa")

MAP = ROOT / "maps/taskboard.json"
REGO = ROOT / "logic/rego"


@pytest.mark.parametrize("kind", ["file", "directory", "dangling"])
def test_snapshot_refuses_source_symlinks(tmp_path, kind):
    source = tmp_path / "source"
    source.mkdir()
    target = tmp_path / "target"
    if kind == "file":
        target.write_text("content")
    elif kind == "directory":
        target.mkdir()
    (source / "linked").symlink_to(target, target_is_directory=kind == "directory")
    snapshot = tmp_path / "snapshot"
    with pytest.raises(ContractError, match="Source symlinks.*linked"):
        measure.snapshot(source, snapshot)
    assert not snapshot.exists()


def test_snapshot_refuses_changes_during_copy(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    path = source / "module.py"
    path.write_text("before")
    copy = measure.shutil.copy2

    def changing_copy(src, dst):
        src.write_text("after")
        return copy(src, dst)

    monkeypatch.setattr(measure.shutil, "copy2", changing_copy)
    with pytest.raises(ContractError, match="changed while its snapshot"):
        measure.snapshot(source, tmp_path / "snapshot")


def lint_after(tmp_path, change) -> list[str]:
    document = json.loads(MAP.read_text())
    change({f["id"]: f for f in document["features"]}, document)
    path = tmp_path / "map.json"
    path.write_text(json.dumps(document))
    return model.lint(model.load_bundle(path))


def test_taskboard_map_lints_clean():
    assert model.lint(model.load_bundle(MAP)) == []


@pytest.mark.parametrize(
    ("name", "change", "message"),
    [
        (
            "dependency after dependent",
            lambda f, d: d["features"].insert(0, d["features"].pop(3)),
            "must be an earlier feature",
        ),
        (
            "entity without list endpoint",
            lambda f, d: f["tasks-core"]["endpoints"].pop(2),
            "without endpoints ['list']",
        ),
        (
            "transition without endpoint",
            lambda f, d: f["task-workflow"]["endpoints"].pop(0),
            "transition 'start' needs exactly one endpoint",
        ),
        (
            "frozen state without exit",
            lambda f, d: f["archive"]["lifecycles"][0]["transitions"].pop("restore"),
            "has no way out",
        ),
        (
            "colliding paths",
            lambda f, d: f["projects-delete"]["endpoints"][0].update(
                method="GET", op="read", id="projects.again"
            ),
            "collides with projects.get",
        ),
        (
            "child entity with owner access",
            lambda f, d: f["tasks-core"]["entities"][0].update(access="owner"),
            "must use access 'inherit'",
        ),
    ],
)
def test_lint_refuses_inconsistent_maps(tmp_path, name, change, message):
    errors = lint_after(tmp_path, change)
    assert any(message in error for error in errors), errors


def derive_for(feature: str | None) -> dict:
    bundle = model.load_bundle(MAP)
    ids = [f["id"] for f in bundle.features]
    if feature is None:
        return gate.derive(gate.Context(bundle, REGO, ids, None))
    accepted = ids[: ids.index(feature)]
    baseline = {e["id"]: e["sig"] for e in model.elements(bundle, accepted)}
    return gate.derive(gate.Context(bundle, REGO, accepted, feature, baseline))


def test_full_map_derives_satisfiable_obligations():
    work = derive_for(None)
    ids = {o["id"] for o in work["obligations"]}
    assert not any(work["missing"].values())
    assert {"OWNER-ISOLATION@tasks.list", "LIST-ISOLATION@labels.list", "PERSISTENCE@task"} <= ids
    assert "FROZEN@comments.create" in ids
    assert set(work["isolation_tests"]) <= set(work["required_tests"])


def test_scope_follows_the_map_change():
    due = derive_for("due-dates")
    assert set(due["scope_features"]) >= {"tasks-core", "task-workflow", "due-dates"}
    assert "projects-core" not in due["scope_features"]
    archive = derive_for("archive")
    assert {"comments", "checklists", "tasks-edit"} <= set(archive["scope_features"])
    assert any(o.startswith("FROZEN@") for o in archive["new_obligations"])


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    base = tmp_path_factory.mktemp("lih-engine")
    return Workspace.init(MAP, base / "candidate", base / "state")


def test_work_follows_dependencies_and_stop_is_controlled(workspace):
    ws = workspace
    assert ws.work()["next"] == "projects-core"
    assert hooks.agent_stop(ws, {"sessionId": "s0"}) == {}
    feature, package = ws.claim()
    assert feature == "projects-core"
    assert "test_owner_isolation__projects_get" in package
    blocked = [hooks.agent_stop(ws, {"sessionId": "s1"}) for _ in range(hooks.MAX_STOP_BLOCKS)]
    assert all(r.get("decision") == "block" for r in blocked)
    assert hooks.agent_stop(ws, {"sessionId": "s1"}) == {}
    assert hooks.agent_stop(ws, {"sessionId": "s2"})["decision"] == "block"
    state = ws.state()
    state["features"]["projects-core"]["status"] = "accepted"
    state["active"] = None
    ready = ws.work(state)
    assert ready["next"] == "projects-edit"
    assert {"projects-delete", "tasks-core"} <= set(ready["ready"])


CASES = [
    ("view", {"path": "app/core/access.py"}, None),
    ("create", {"path": "app/features/projects_core/service.py", "file_text": ""}, None),
    ("create", {"path": "tests/test_extra.py", "file_text": ""}, None),
    ("edit", {"path": "app/core/access.py", "old_str": "a", "new_str": "b"}, "engine-owned"),
    ("edit", {"path": "app/generated/model.py"}, "engine-owned"),
    ("create", {"path": "app/features/tasks_core/x.py"}, "outside the write scope"),
    ("create", {"path": "../../elsewhere.py"}, "outside the candidate"),
    ("create", {"file_text": "x"}, "names no file path"),
    ("apply_patch", {"input": "*** Update File: app/core/http.py\n"}, "engine-owned"),
    ("web_fetch", {"url": "https://example.com"}, "not permitted"),
    ("bash", {"command": "cat app/core/README.md | head -5"}, None),
    ("bash", {"command": "./lih verify && ./lih submit"}, None),
    ("bash", {"command": "python -m pytest -q tests"}, None),
    ("bash", {"command": "mkdir -p app/features/projects_core/"}, None),
    ("bash", {"command": "mkdir -p app/features/tasks_core"}, "outside the write scope"),
    ("bash", {"command": "mkdir app/core/extra"}, "engine-owned"),
    ("bash", {"command": "echo x > app/core/access.py"}, "engine-owned"),
    ("bash", {"command": "sed -i '' s/a/b/ app/features/projects_core/service.py"}, "sed -i"),
    ("bash", {"command": "python -c 'print(1)'"}, "python is allowed only as"),
    ("bash", {"command": "bash -c 'rm app/core/http.py'"}, "command not allowed: bash"),
    ("bash", {"command": "cd .. && rm -rf candidate"}, "cd may not leave"),
    ("bash", {"command": "find . -name '*.py' -delete"}, "find -delete"),
    ("bash", {"command": "git commit -am x"}, "read-only git"),
    ("bash", {"command": "git diff --output=app/core/http.py"}, "writes a file"),
    ("bash", {"command": "$(echo rm) app/core/http.py"}, "subshell"),
    ("bash", {"command": "cat <<EOF > tests/test_x.py"}, "heredoc"),
    ("bash", {"command": "curl https://example.com"}, "command not allowed: curl"),
    (
        "bash",
        {"command": "for f in app/core/*.py; do cat $f; done"},
        "shell control flow",
    ),
]


@pytest.mark.parametrize(("tool", "args", "denial"), CASES)
def test_actions_are_authorized_by_policy(workspace, tool, args, denial):
    ws = workspace
    if ws.state()["active"] is None:
        ws.claim()
    args = copy.deepcopy(args)
    if "path" in args and not args["path"].startswith("/"):
        args["path"] = str(ws.candidate / args["path"])
    payload = {"cwd": str(ws.candidate), "toolName": tool, "toolArgs": args}
    result = hooks.pre_tool_use(ws, payload)
    if denial is None:
        assert result == {}
    else:
        assert result["permissionDecision"] == "deny"
        assert denial in result["permissionDecisionReason"]


def test_hook_payload_with_string_arguments(workspace):
    ws = workspace
    if ws.state()["active"] is None:
        ws.claim()
    args = json.dumps({"path": str(ws.candidate / "app/core/db.py"), "file_text": "x"})
    result = hooks.pre_tool_use(
        ws, {"cwd": str(ws.candidate), "toolName": "create", "toolArgs": args}
    )
    assert result["permissionDecision"] == "deny"
