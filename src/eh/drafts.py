"""Operator workspace. Sealed versions are immutable LiH bundles."""
import hashlib
import json
import shutil
import sqlite3
import uuid
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from lih.logic import authority as map_authority
from lih.logic import gate, model, opa
from lih.project import ROOT, digest, load_authority, load_project, read_json, seal, validate, write_json

from lih.render import controller_record

from eh import ticker
from eh.consultant import auto_seal
from eh.teeth import SHIPPED, judge, load_teeth


def recorded_input(root):
    record = read_json(root / "decision.json")
    record["run"] = str(root)
    controller = controller_record(record, root)
    inp = read_json(root / "input.json")
    if (not controller["jobs"] or inp["context"] != record["context"]
            or inp["observations"] != record["observations"]):
        raise ValueError("Recorded input does not match its producing verification job")
    return record, controller, inp


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()



def derive(bundle, feature):
    errors = model.lint(bundle)
    if errors:
        raise ValueError("\n".join(errors))
    context = gate.Context(bundle, bundle.root / "logic/rego", model.closure(bundle, feature), feature)
    return gate.derive(context)


def items(project, bundle):
    return {
        "law": {r["id"]: r for r in project.contract["rules"]},
        "observer": project.bindings["rules"],
        "feature": {f["id"]: f for f in bundle.features},
        "map-law": {law["id"]: law for law in bundle.laws},
        "transition": {s: {"from": s, "to": t} for s, t in ticker.LIFE_NEXT.items()},
        "teeth": {r["id"]: r for r in load_teeth()},
    }


def simulate(root, transitions, red, has_file):
    state, log = root / "state", root / "events"
    ticker.open_run(state, "preview")
    events = [{"type": "main", "status": "red"}] if red else []
    events += [{"type": "advance", "path": str(log) if has_file else ""}] * 5
    for i, event in enumerate(events):
        with log.open("a") as f:
            f.write(json.dumps({**event, "id": str(i)}) + "\n")
        result = ticker._tick(state, log, transitions)
    return {"phase": result["life_phase"], "jobs": [j["kind"] for j in result["jobs"]],
            "uncoupled": result["uncoupled"]}


class Drafts:
    def __init__(self, directory, authority):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.database = directory / "operator.sqlite3"
        with self.transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS map_base(pin TEXT, path TEXT)")
            row = db.execute("SELECT pin,path FROM map_base").fetchone()
            if row is None:
                path = directory / ("map-" + uuid.uuid4().hex)
                row = map_authority.seal(ROOT / "maps/taskboard.json", path), str(path)
                db.execute("INSERT INTO map_base VALUES (?,?)", row)
            self.map_pin, self.map_path = row
            db.execute("CREATE TABLE IF NOT EXISTS versions(pin TEXT PRIMARY KEY, path TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY, body TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS decisions(id TEXT, base TEXT, result TEXT, version TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS activity(identity TEXT, kind TEXT, body TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS policy(enabled INTEGER)")
            db.execute("INSERT INTO policy SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM policy)")
            original = db.execute("SELECT pin FROM versions ORDER BY rowid LIMIT 1").fetchone()
            if original and original[0] != digest(authority / "manifest.json"):
                raise ValueError("Workspace belongs to a different authority. Select its original demo or a new workspace.")
            if original is None:
                _, pin = load_authority(authority)
                db.execute("INSERT INTO versions VALUES (?,?)", (pin, str(authority)))

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.database, timeout=30)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def snapshot(self, db):
        pin, path = db.execute("SELECT * FROM versions ORDER BY rowid DESC LIMIT 1").fetchone()
        project, _ = load_authority(Path(path), pin)
        return project, pin

    def bundle(self):
        return map_authority.load(Path(self.map_path), self.map_pin)

    def list(self, db):
        return [dict(id=i, **json.loads(b)) for i,b in db.execute("SELECT * FROM drafts")]

    def save(self, db, identity, request, *, proposed_by_agent=False):
        project, pin = self.snapshot(db)
        if request["base"] != pin:
            raise ValueError("Stale base authority")
        kind, key = request["kind"], request["key"]
        before = items(project, self.bundle())[kind][key]
        after = {**before, **request["changes"]} if proposed_by_agent else request["after"]
        if not isinstance(after, dict):
            raise ValueError("Proposed item must be an object")
        body = dict(identity=identity, base=pin, map_pin=self.map_pin, kind=kind, key=key, before=before, after=after)
        if proposed_by_agent:
            body["proposed_by"] = "Hermes" if proposed_by_agent is True else proposed_by_agent
        identifier = fingerprint(body)
        db.execute("INSERT OR IGNORE INTO drafts VALUES (?,?)", (identifier, json.dumps(body)))
        return dict(id=identifier, **body)

    def review(self, db, identifier, base, runs, approve=False, override=False):
        row = db.execute("SELECT body FROM drafts WHERE id=?", (identifier,)).fetchone()
        if not row:
            raise ValueError("Unknown draft")
        draft = json.loads(row[0])
        project, pin = self.snapshot(db)
        kind, key, after = draft["kind"], draft["key"], draft["after"]
        if (base != pin or draft["base"] != pin or fingerprint(draft) != identifier
                or draft.get("map_pin", self.map_pin) != self.map_pin
                or items(project, self.bundle())[kind][key] != draft["before"]):
            raise ValueError("Stale approval or changed base item")
        result = {"decision": "Human review required", "base": pin, "version": pin,
                  "obligations": [], "jobs": [], "rights": [], "errors": [],
                  "reason": "The proposed contents do not establish a tightening.",
                  "changes": {k: {"before": draft["before"].get(k), "after": after.get(k)}
                              for k in sorted(draft["before"].keys() | after.keys())
                              if draft["before"].get(k) != after.get(k)}}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            if kind in ("law", "observer"):
                stage = root / "authority"
                shutil.copytree(project.root, stage)
                if kind == "law":
                    if after.get("id") != key:
                        raise ValueError("Rule identity must be preserved")
                    field = project.config["contract"]
                    doc = read_json(stage / field)
                    doc["rules"] = [after if r["id"] == key else r for r in doc["rules"]]
                else:
                    field = project.config["bindings"]
                    doc = read_json(stage / field)
                    doc["rules"][key] = after
                write_json(stage / field, doc)
                revised = load_project(stage / project.path.name)
                for name, record in runs.items():
                    _, _, data = recorded_input(record)
                    data.update(contract=project.contract, bindings=project.bindings)
                    baseline = opa.evaluate("data.lih.decision", data, project.root / "policies")
                    data.update(contract=revised.contract, bindings=revised.bindings)
                    verdict = opa.evaluate("data.lih.decision", data, stage / "policies")
                    result["jobs"].append({"run": name, "verify": verdict["allow"],
                                           "next": "receipt" if verdict["allow"] else "hold",
                                           "changed_verdicts": [
                                               dict(law=a["id"], before=b["status"], after=a["status"],
                                                    old_blockers=b["blocked_by"], new_blockers=a["blocked_by"])
                                               for b,a in zip(baseline["rules"], verdict["rules"])
                                               if (a["status"],a["blocked_by"]) != (b["status"],b["blocked_by"])]})
                    if baseline["allow"] != verdict["allow"]:
                        result["rights"].append({"run": name, "receipt_before": baseline["allow"],
                                                 "receipt_after": verdict["allow"]})
                affected = {key}
                for _ in revised.contract["rules"]:
                    affected.update(r["id"] for r in revised.contract["rules"] if affected.intersection(r["requires"]))
                result["obligations"] = sorted(affected)
                tightening = auto_seal(draft)["sealed"]
                if tightening:
                    result.update(decision="Eligible tightening", reason="Only prerequisites were added to the same mandatory law.")
                result["override_available"] = not tightening
                if approve and (tightening or override is True):
                    target = self.directory / "versions" / uuid.uuid4().hex
                    version = seal(revised, target)
                    load_authority(target, version)
                    db.execute("INSERT INTO versions VALUES (?,?)", (version, str(target)))
                    result.update(decision="Sealed tightening" if tightening else "Sealed by operator override",
                                  version=version)
            elif kind in ("map-law", "feature"):
                bundle = self.bundle()
                original = self.bundle()
                if after.get("id") != key:
                    raise ValueError("Item identity must be preserved")
                item = bundle.feature(key) if kind == "feature" else bundle.law(key)
                item.clear()
                item.update(after)
                validate(bundle.map, bundle.root / "logic/schemas/map.schema.json")
                for lib in bundle.libraries.values():
                    validate(lib, bundle.root / "logic/schemas/laws.schema.json")
                errors = model.lint(bundle)
                if errors:
                    raise ValueError("\n".join(errors))
                for feature in bundle.features:
                    selected = feature["id"]
                    if kind == "feature" and selected != key and key not in model.closure(bundle, selected):
                        continue
                    old, new = derive(original, selected), derive(bundle, selected)
                    for field, dest in [("obligations","obligations"),("scope_globs","rights"),("required_tests","jobs")]:
                        a = {json.dumps(v, sort_keys=True) for v in old[field]}
                        b = {json.dumps(v, sort_keys=True) for v in new[field]}
                        if a != b:
                            result[dest].append({"feature":selected, "added":list(map(json.loads,sorted(b-a))),
                                                 "removed":list(map(json.loads,sorted(a-b)))})
            elif kind == "transition":
                if after.get("from") != key or after.get("to") not in ticker.LIFE:
                    raise ValueError("Unknown transition endpoint")
                result["rights"] = [draft["before"], after]
                for label, red, file in [("green",False,True),("red main",True,True),("missing file",False,False)]:
                    result["jobs"].append({"scenario": label,
                                           "before": simulate(root / label / "base", ticker.LIFE_NEXT, red, file),
                                           "after": simulate(root / label / "draft", {**ticker.LIFE_NEXT, key:after["to"]}, red, file)})
            elif kind == "teeth":
                if after.get("id") != key:
                    raise ValueError("Teeth identity must be preserved")
                # Never import or invoke a proposed program.
                name = after.get("program")
                checked = judge(after) if name == "" or name in SHIPPED else {"program": name,"status":"gap"}
                result["obligations"] = [checked]
                if checked["status"] == "gap":
                    result["errors"].append("Missing or unresolved teeth program")
        if kind == "law" and set(draft["before"]["requires"]) - set(after["requires"]):
            result["reason"] = "Weakening: an existing mandatory prerequisite is removed."
        if kind == "teeth" and draft["before"].get("program") and not after.get("program"):
            result["reason"] = "Weakening: the enforcing program was removed."
        if kind == "transition" and draft["before"] != after:
            result["reason"] = "Changed transition grants a different next-phase right."
        if kind in ("feature","map-law"):
            if any(change["added"] for change in result["rights"]):
                result["reason"] = "Expanded write scope in one or more feature contexts."
            elif any(change["removed"] for change in result["obligations"]):
                result["reason"] = "Removed or replaced obligations require human review."
        if approve:
            db.execute("INSERT INTO decisions VALUES (?,?,?,?)", (identifier, pin, result["decision"], result["version"]))
        return result
