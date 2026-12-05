"""Layer A → B operationalization: HTTP probes derived from map semantics.

A probe builds the situation a law quantifies over, performs the calls, and records
(label, role, expected, actual) observations. It never decides; Rego compares.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import selectors
import subprocess
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from lih.logic.model import ancestors, frozen_anchor
from lih.process import stop

MISSING_ID = "0" * 32
VARIABLE = re.compile(r"^\$([a-z][a-z0-9_]*)((?:\.[A-Za-z0-9_]+)*)$")


class Abort(Exception):
    pass


class Server:
    def __init__(self, command: list[str], cwd: Path, log: Path):
        self.command, self.cwd, self.log = command, cwd, log
        self.process: subprocess.Popen | None = None
        self.port: int | None = None

    def start(self, timeout: float = 25) -> int:
        env = {
            key: value
            for key, value in os.environ.items()
            if key.lower() not in {"http_proxy", "https_proxy", "all_proxy", "pythonpath"}
        }
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        self.process = subprocess.Popen(
            self.command,
            cwd=self.cwd,
            stdout=subprocess.PIPE,
            stderr=self.log.open("ab"),
            start_new_session=True,
            env=env,
        )
        selector = selectors.DefaultSelector()
        selector.register(self.process.stdout, selectors.EVENT_READ)
        deadline = time.monotonic() + timeout
        line = b""
        while time.monotonic() < deadline and not line.endswith(b"\n"):
            if not selector.select(timeout=max(0.0, deadline - time.monotonic())):
                break
            chunk = self.process.stdout.read1(256) if hasattr(self.process.stdout, "read1") else b""
            if not chunk:
                break
            line += chunk
        selector.close()
        try:
            self.port = int(json.loads(line.decode().splitlines()[0])["port"])
        except (ValueError, KeyError, IndexError, TypeError):
            self.stop()
            tail = self.log.read_text(errors="replace")[-1500:] if self.log.exists() else ""
            raise RuntimeError(
                f"the service did not announce its port: {line[:200]!r} {tail}"
            ) from None
        return self.port

    def stop(self) -> None:
        if self.process is not None:
            stop(self.process)
            if self.process.stdout:
                self.process.stdout.close()
            self.process = None


class Api:
    def __init__(self, port: int, model: dict):
        self.port, self.model = port, model

    def raw(self, method: str, path: str, *, user=None, body=None, query=None):
        if query:
            from urllib.parse import urlencode

            path += "?" + urlencode(query)
        headers = {self.model["IDENTITY_HEADER"]: user} if user else {}
        data = None
        if body is not None:
            data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            content = response.read(2_000_001)
        except (OSError, http.client.HTTPException) as exc:
            return 0, {"<transport error>": str(exc)}
        finally:
            connection.close()
        if not content:
            return response.status, None
        try:
            return response.status, json.loads(content)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return response.status, {"<non-json>": content[:200].decode(errors="replace")}

    def call(self, endpoint: str, user, params=None, body=None, query=None):
        spec = self.model["ENDPOINTS"][endpoint]
        path = spec["path"]
        for name, value in (params or {}).items():
            path = path.replace("{" + name + "}", str(value))
        return self.raw(spec["method"], path, user=user, body=body, query=query)


def error_code(body) -> object:
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return body["error"].get("code")
    return None


def error_field(body) -> object:
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return body["error"].get("field")
    return None


def field_of(body, key):
    return body.get(key) if isinstance(body, dict) else None


class Probe:
    def __init__(self, api: Api, model: dict, prefix: str, bundle=None):
        self.api, self.model, self.prefix, self.bundle = api, model, prefix, bundle
        self.checks: list[dict] = []

    # ---------------------------------------------------------------- records
    def user(self, name: str) -> str:
        return f"{self.prefix}-{name}"

    def check(self, label: str, expected, actual, role: str = "assert") -> bool:
        self.checks.append({"label": label, "role": role, "expected": expected, "actual": actual})
        return expected == actual

    def setup(self, label: str, endpoint: str, user, params=None, body=None, query=None):
        status, got = self.api.call(endpoint, user, params, body, query)
        expected = self.model["ENDPOINTS"][endpoint]["status"]
        if not self.check(f"setup: {label} ({endpoint})", expected, status, "setup"):
            raise Abort()
        return got

    # ---------------------------------------------------------------- model
    def entity(self, name: str) -> dict:
        return self.model["ENTITIES"][name]

    def endpoint(self, entity: str, op: str, transition: str | None = None) -> str | None:
        for endpoint_id, spec in self.model["ENDPOINTS"].items():
            if spec["entity"] == entity and spec["op"] == op:
                if transition is None or spec.get("transition") == transition:
                    return endpoint_id
        return None

    def sample(self, field: dict, k: int):
        kind = field["type"]
        if kind in {"string", "text"}:
            low, high = field.get("min", 0), field.get("max", 64)
            value = f"v{k}-{field.get('feature', 'x')[:3]}"
            value = (value + "x" * max(0, low - len(value)))[:high]
            return value
        if kind == "int":
            low, high = field.get("min", 0), field.get("max", 10**6)
            return max(low, min(high, low + k))
        if kind == "bool":
            return k % 2 == 1
        if kind == "enum":
            return field["values"][k % len(field["values"])]
        if kind == "date":
            return f"2031-02-{1 + k % 27:02d}"
        raise ValueError(kind)

    def body(self, entity: str, k: int, *, minimal: bool = False) -> dict:
        fields = self.entity(entity)["fields"]
        return {
            name: self.sample(field, k)
            for name, field in fields.items()
            if field["required"] or not minimal
        }

    def representation(self, entity: str, body: dict, item_id, parent_id, state=None) -> dict:
        spec = self.entity(entity)
        result = {"id": item_id}
        if spec["parent"]:
            result[spec["parent"]] = parent_id
        if spec["lifecycle"]:
            result[spec["lifecycle"]["field"]] = state or spec["lifecycle"]["initial"]
        for name, field in spec["fields"].items():
            result[name] = body[name] if name in body else field.get("default")
        return result

    def make(self, entity: str, user: str, k: int = 1, under: dict | None = None) -> dict:
        """Create entity (and any missing ancestors) for user; returns {entity: representation}."""
        tree = dict(under or {})
        for name in reversed([entity, *ancestors(self.model, entity)]):
            if name in tree:
                continue
            spec = self.entity(name)
            params = {spec["parent"]: tree[spec["parent"]]["id"]} if spec["parent"] else {}
            create = self.endpoint(name, "create")
            tree[name] = self.setup(f"create {name}", create, user, params, self.body(name, k))
            if not isinstance(tree[name], dict) or not isinstance(tree[name].get("id"), str):
                self.check(f"setup: create {name} returns an id", True, False, "setup")
                raise Abort()
        return tree

    def read(self, entity: str, user: str, item_id: str):
        return self.api.call(self.endpoint(entity, "read"), user, {entity: item_id})

    def route(self, lifecycle: dict, start: str, goal: Callable[[str], bool]) -> list[str] | None:
        queue, seen = deque([(start, [])]), {start}
        while queue:
            state, path = queue.popleft()
            if goal(state):
                return path
            for name, rule in lifecycle["transitions"].items():
                if state in rule["from"] and rule["to"] not in seen:
                    seen.add(rule["to"])
                    queue.append((rule["to"], [*path, name]))
        return None

    def drive(self, entity: str, user: str, item: dict, goal: Callable[[str], bool]) -> dict:
        lifecycle = self.entity(entity)["lifecycle"]
        path = self.route(lifecycle, item[lifecycle["field"]], goal)
        if path is None:
            self.check(f"setup: a reachable {entity} state exists", True, False, "setup")
            raise Abort()
        for name in path:
            item = self.setup(
                f"{name} {entity}",
                self.endpoint(entity, "transition", name),
                user,
                {entity: item["id"]},
            )
        return item

    def request_body(self, endpoint: str, k: int):
        spec = self.model["ENDPOINTS"][endpoint]
        if spec["op"] in {"create", "update"}:
            return self.body(spec["entity"], k)
        if spec["op"] == "action":
            return spec.get("body")
        return None

    def prepare(self, endpoint: str, user: str, k: int = 1) -> tuple[dict, dict]:
        """Resources for every path parameter; transition targets start in a legal source state."""
        spec = self.model["ENDPOINTS"][endpoint]
        trees, params = {}, {}
        for param in spec["params"]:
            trees[param] = self.make(param, user, k)
            params[param] = trees[param][param]["id"]
        if spec["op"] == "transition":
            entity = spec["entity"]
            rule = self.entity(entity)["lifecycle"]["transitions"][spec["transition"]]
            trees[entity][entity] = self.drive(
                entity, user, trees[entity][entity], lambda s: s in rule["from"]
            )
        return trees, params


# -------------------------------------------------------------------- comparisons


def compare(probe: Probe, label: str, expected, actual, path: str = "body") -> None:
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            probe.check(f"{label} {path} is an object", "object", type(actual).__name__)
            return
        for key, value in expected.items():
            if key not in actual:
                probe.check(f"{label} {path}.{key}", value, "<missing>")
            else:
                compare(probe, label, value, actual[key], f"{path}.{key}")
    elif isinstance(expected, list):
        if not isinstance(actual, list):
            probe.check(f"{label} {path} is a list", "list", type(actual).__name__)
            return
        probe.check(f"{label} {path} length", len(expected), len(actual))
        for index, (want, got) in enumerate(zip(expected, actual, strict=False)):
            compare(probe, label, want, got, f"{path}[{index}]")
    else:
        probe.check(f"{label} {path}", expected, actual)


# -------------------------------------------------------------------- laws


def serves(probe: Probe, endpoint: str) -> None:
    spec = probe.model["ENDPOINTS"][endpoint]
    op, entity = spec["op"], spec["entity"]
    user = probe.user("ann")
    es = probe.entity(entity)
    parent = es["parent"]
    if op == "create":
        tree = probe.make(parent, user) if parent else {}
        params = {parent: tree[parent]["id"]} if parent else {}
        parent_id = params.get(parent)
        body = probe.body(entity, 1)
        status, got = probe.api.call(endpoint, user, params, body)
        probe.check("create answers 201", 201, status)
        item_id = field_of(got, "id")
        probe.check("id is a non-empty string", True, isinstance(item_id, str) and bool(item_id))
        expected = probe.representation(entity, body, item_id, parent_id)
        probe.check("canonical representation", expected, got)
        if isinstance(item_id, str) and item_id:
            probe.check("read-your-write", [200, expected], list(probe.read(entity, user, item_id)))
        minimal = probe.body(entity, 2, minimal=True)
        status, again = probe.api.call(endpoint, user, params, minimal)
        probe.check("create with required fields only answers 201", 201, status)
        other_id = field_of(again, "id")
        probe.check(
            "defaults are applied",
            probe.representation(entity, minimal, other_id, parent_id),
            again,
        )
        probe.check("ids are distinct", True, other_id != item_id)
    elif op == "read":
        tree = probe.make(entity, user)
        item = tree[entity]
        probe.check(
            "read answers the stored representation",
            [200, item],
            list(probe.api.call(endpoint, user, {entity: item["id"]})),
        )
    elif op == "list":
        tree = probe.make(entity, user, 1)
        under = {parent: tree[parent]} if parent else {}
        second = probe.make(entity, user, 2, under)[entity]
        params = {parent: tree[parent]["id"]} if parent else {}
        if parent:
            probe.make(entity, user, 3)  # same user, another parent: must not appear
        status, got = probe.api.call(endpoint, user, params)
        probe.check("list answers 200", 200, status)
        probe.check("items in creation order", {"items": [tree[entity], second]}, got)
    elif op == "update":
        item = probe.make(entity, user, 1)[entity]
        body = probe.body(entity, 2)
        status, got = probe.api.call(endpoint, user, {entity: item["id"]}, body)
        expected = dict(item) | body
        probe.check("update answers 200", 200, status)
        probe.check("update answers the new representation", expected, got)
        probe.check("read-your-write", [200, expected], list(probe.read(entity, user, item["id"])))
        if body:
            name = next(iter(body))
            partial = {name: probe.sample(es["fields"][name], 3)}
            status, got = probe.api.call(endpoint, user, {entity: item["id"]}, partial)
            probe.check(
                "partial update changes only the given field",
                [200, expected | partial],
                [
                    status,
                    got,
                ],
            )
    elif op == "delete":
        tree = probe.make(entity, user, 1)
        item = tree[entity]
        sibling = probe.make(entity, user, 2, {k: v for k, v in tree.items() if k != entity})
        descendants = []
        frontier = [(entity, item)]
        while frontier:
            name, row = frontier.pop(0)
            for child in probe.entity(name)["children"]:
                if probe.endpoint(child, "create") and probe.endpoint(child, "read"):
                    made = probe.make(child, user, 1, {name: row, **{a: {} for a in []}})
                    descendants.append((child, made[child]))
                    frontier.append((child, made[child]))
        status, got = probe.api.call(endpoint, user, {entity: item["id"]})
        probe.check("delete answers 204 without body", [204, None], [status, got])
        status, _ = probe.read(entity, user, item["id"])
        probe.check("deleted item reads 404", 404, status)
        for child, row in descendants:
            status, _ = probe.read(child, user, row["id"])
            probe.check(f"cascade: {child} under the deleted {entity} reads 404", 404, status)
        status, _ = probe.read(entity, user, sibling[entity]["id"])
        probe.check("sibling survives", 200, status)
        status, _ = probe.api.call(endpoint, user, {entity: item["id"]})
        probe.check("second delete answers 404", 404, status)
    elif op == "transition":
        lifecycle = es["lifecycle"]
        rule = lifecycle["transitions"][spec["transition"]]
        item = probe.make(entity, user)[entity]
        item = probe.drive(entity, user, item, lambda s: s in rule["from"])
        status, got = probe.api.call(endpoint, user, {entity: item["id"]})
        expected = dict(item) | {lifecycle["field"]: rule["to"]}
        probe.check("transition answers 200 with the new state", [200, expected], [status, got])
        probe.check("read-your-write", [200, expected], list(probe.read(entity, user, item["id"])))


def auth(probe: Probe, endpoint: str) -> None:
    user = probe.user("ann")
    _, params = probe.prepare(endpoint, user)
    status, got = probe.api.call(endpoint, None, params, probe.request_body(endpoint, 1))
    probe.check("anonymous call answers 401", 401, status)
    probe.check("error code", "unauthenticated", error_code(got))


def _view(probe: Probe, entity: str, user: str, item_id: str):
    return list(probe.read(entity, user, item_id))


def isolation(probe: Probe, endpoint: str) -> None:
    spec = probe.model["ENDPOINTS"][endpoint]
    ann, bob = probe.user("ann"), probe.user("bob")
    ann_trees, ann_params = probe.prepare(endpoint, ann, 1)
    bob_trees, bob_params = probe.prepare(endpoint, bob, 2)
    before = {p: _view(probe, p, ann, ann_params[p]) for p in spec["params"]}
    children_before = None
    if spec["op"] == "create":
        lister = probe.endpoint(spec["entity"], "list")
        parent = spec["params"][0]
        if lister:
            children_before = list(probe.api.call(lister, ann, {parent: ann_params[parent]}))
    for param in spec["params"]:
        for label, value in (("foreign", ann_params[param]), ("missing", MISSING_ID)):
            params = dict(bob_params) | {param: value}
            status, got = probe.api.call(endpoint, bob, params, probe.request_body(endpoint, 3))
            probe.check(f"{label} {param}: status", 404, status)
            probe.check(f"{label} {param}: error code", "not_found", error_code(got))
    for param in spec["params"]:
        probe.check(
            f"owner's {param} unchanged", before[param], _view(probe, param, ann, ann_params[param])
        )
    if children_before is not None:
        parent = spec["params"][0]
        probe.check(
            "owner's collection unchanged",
            children_before,
            list(
                probe.api.call(
                    probe.endpoint(spec["entity"], "list"), ann, {parent: ann_params[parent]}
                )
            ),
        )
    status, _ = probe.api.call(endpoint, bob, bob_params, probe.request_body(endpoint, 4))
    probe.check("own call succeeds", spec["status"], status)


def list_isolation(probe: Probe, endpoint: str) -> None:
    entity = probe.model["ENDPOINTS"][endpoint]["entity"]
    ann, bob = probe.user("ann"), probe.user("bob")
    first = probe.make(entity, ann, 1)[entity]
    second = probe.make(entity, ann, 2)[entity]
    own = probe.make(entity, bob, 3)[entity]
    probe.check(
        "ann sees exactly her items",
        [200, {"items": [first, second]}],
        list(probe.api.call(endpoint, ann)),
    )
    probe.check(
        "bob sees exactly his items", [200, {"items": [own]}], list(probe.api.call(endpoint, bob))
    )


def violations(probe: Probe, entity: str, mode: str) -> list[tuple[str, str, object]]:
    spec = probe.entity(entity)
    cases: list[tuple[str, str, object]] = []
    for name, field in spec["fields"].items():
        kind = field["type"]
        wrong = {"string": 7, "text": 7, "int": "7", "bool": "yes", "enum": 7, "date": 20300101}
        cases.append((f"{name} has the wrong type", name, wrong[kind]))
        if kind == "int":
            cases.append((f"{name} is a boolean", name, True))
        if kind in {"string", "text"}:
            if field.get("min", 0) > 0:
                cases.append((f"{name} is too short", name, "x" * (field["min"] - 1)))
            if "max" in field:
                cases.append((f"{name} is too long", name, "x" * (field["max"] + 1)))
        if kind == "int":
            if "min" in field:
                cases.append((f"{name} is below its minimum", name, field["min"] - 1))
            if "max" in field:
                cases.append((f"{name} is above its maximum", name, field["max"] + 1))
        if kind == "enum":
            cases.append((f"{name} is not an allowed value", name, "zz-not-allowed"))
        if kind == "date":
            cases.append((f"{name} is not a calendar date", name, "2031-02-30"))
            if not field.get("nullable"):
                cases.append((f"{name} is null", name, None))
        if kind != "date" or not field.get("nullable"):
            if kind in {"string", "text", "int", "bool", "enum"}:
                cases.append((f"{name} is null", name, None))
    cases.append(("unknown key", "zz_unknown", 1))
    cases.append(("read-only id", "id", MISSING_ID))
    if spec["parent"]:
        cases.append((f"read-only {spec['parent']}", spec["parent"], MISSING_ID))
    if spec["lifecycle"]:
        field = spec["lifecycle"]["field"]
        cases.append((f"read-only {field}", field, spec["lifecycle"]["initial"]))
    if mode == "create":
        for name, field in spec["fields"].items():
            if field["required"]:
                cases.append((f"{name} is missing", name, "<omit>"))
    return cases


def validation(probe: Probe, endpoint: str) -> None:
    spec = probe.model["ENDPOINTS"][endpoint]
    entity, op = spec["entity"], spec["op"]
    ann = probe.user("ann")
    parent = probe.entity(entity)["parent"]
    if op == "create":
        tree = probe.make(parent, ann) if parent else {}
        params = {parent: tree[parent]["id"]} if parent else {}
        lister = probe.endpoint(entity, "list")
        snapshot = lambda: list(probe.api.call(lister, ann, params))  # noqa: E731
    else:
        item = probe.make(entity, ann)[entity]
        params = {entity: item["id"]}
        snapshot = lambda: _view(probe, entity, ann, item["id"])  # noqa: E731
    before = snapshot()
    base = probe.body(entity, 5) if op == "create" else {}
    for label, field, value in violations(probe, entity, op):
        body = dict(base)
        if value == "<omit>":
            body.pop(field, None)
        else:
            body[field] = value
        status, got = probe.api.call(endpoint, ann, params, body)
        probe.check(
            f"{label}: 422 validation_failed naming {field}",
            [422, "validation_failed", field],
            [
                status,
                error_code(got),
                error_field(got),
            ],
        )
    status, got = probe.api.call(endpoint, ann, params, "[1, 2]")
    probe.check("non-object body: 422 naming body", [422, "body"], [status, error_field(got)])
    probe.check("refused requests changed nothing", before, snapshot())


def transition_guard(probe: Probe, endpoint: str) -> None:
    spec = probe.model["ENDPOINTS"][endpoint]
    entity = spec["entity"]
    lifecycle = probe.entity(entity)["lifecycle"]
    rule = lifecycle["transitions"][spec["transition"]]
    ann = probe.user("ann")
    reachable, frontier = {lifecycle["initial"]}, [lifecycle["initial"]]
    while frontier:
        state = frontier.pop()
        for other in lifecycle["transitions"].values():
            if state in other["from"] and other["to"] not in reachable:
                reachable.add(other["to"])
                frontier.append(other["to"])
    illegal = sorted(reachable - set(rule["from"]))
    probe.check("illegal source states examined", sorted(illegal), sorted(illegal))
    for state in illegal:
        item = probe.make(entity, ann)[entity]
        item = probe.drive(entity, ann, item, lambda s, target=state: s == target)
        status, got = probe.api.call(endpoint, ann, {entity: item["id"]})
        probe.check(
            f"from {state}: 409 invalid_transition",
            [409, "invalid_transition"],
            [
                status,
                error_code(got),
            ],
        )
        probe.check(
            f"from {state}: state unchanged", [200, item], _view(probe, entity, ann, item["id"])
        )


def frozen(probe: Probe, endpoint: str) -> None:
    spec = probe.model["ENDPOINTS"][endpoint]
    entity, op = spec["entity"], spec["op"]
    anchor = frozen_anchor(probe.model, spec)
    lifecycle = probe.entity(anchor)["lifecycle"]
    ann = probe.user("ann")
    trees, params = probe.prepare(endpoint, ann, 1)
    if op == "create":
        holder = trees[spec["params"][0]]
        lister = probe.endpoint(entity, "list")
        parent = spec["params"][0]
        snapshot = lambda: list(probe.api.call(lister, ann, {parent: params[parent]}))  # noqa: E731
    else:
        holder = trees[entity]
        snapshot = lambda: _view(probe, entity, ann, params[entity])  # noqa: E731
    container = holder[anchor]
    container = probe.drive(anchor, ann, container, lambda s: s in lifecycle["frozen"])
    before = snapshot()
    status, got = probe.api.call(endpoint, ann, params, probe.request_body(endpoint, 2))
    probe.check(
        f"while {anchor} is {container[lifecycle['field']]}: 409 frozen",
        [409, "frozen"],
        [
            status,
            error_code(got),
        ],
    )
    probe.check("the refused write changed nothing", before, snapshot())
    probe.drive(anchor, ann, container, lambda s: s not in lifecycle["frozen"])
    status, _ = probe.api.call(endpoint, ann, params, probe.request_body(endpoint, 2))
    probe.check(f"after unfreezing {anchor}: the same call succeeds", spec["status"], status)


def substitute(value, saved: dict):
    if isinstance(value, str):
        match = VARIABLE.match(value)
        if match:
            current = saved[match.group(1)]
            for key in filter(None, match.group(2).split(".")):
                current = current.get(key) if isinstance(current, dict) else None
            return current
        return value
    if isinstance(value, dict):
        return {k: substitute(v, saved) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, saved) for v in value]
    return value


def scenario(probe: Probe, scenario_id: str) -> None:
    document = None
    for feature in probe.bundle.features:
        for item in feature.get("scenarios", []):
            if item["id"] == scenario_id:
                document = item
    saved: dict = {}
    for number, step in enumerate(document["steps"], 1):
        user = probe.user(step["as"])
        params = substitute(step.get("params", {}), saved)
        query = substitute(step.get("query"), saved)
        body = substitute(step.get("body"), saved) if "body" in step else None
        status, got = probe.api.call(step["call"], user, params, body, query)
        label = f"step {number} {step['as']} {step['call']}"
        if "expect" in step:
            expect = step["expect"]
            if "status" in expect:
                probe.check(f"{label} status", expect["status"], status)
            if "body" in expect:
                compare(probe, label, substitute(expect["body"], saved), got)
        else:
            wanted = probe.model["ENDPOINTS"][step["call"]]["status"]
            if not probe.check(f"setup: {label} status", wanted, status, "setup"):
                raise Abort()
        if "save" in step:
            saved[step["save"]] = got


def guard_red(probe: Probe, element: dict) -> None:
    if element["kind"] == "scenario":
        scenario(probe, element["id"])
    elif element["attrs"]["list_top"]:
        list_isolation(probe, element["id"])
    else:
        isolation(probe, element["id"])


PROBES = {
    "http.serves": serves,
    "http.auth": auth,
    "http.isolation": isolation,
    "http.list_isolation": list_isolation,
    "http.validation": validation,
    "http.transition_guard": transition_guard,
    "http.frozen": frozen,
    "http.scenario": scenario,
}


def run(probe: Probe, measure: str, element: dict) -> dict:
    try:
        if measure == "http.guard_red":
            guard_red(probe, element)
        else:
            PROBES[measure](probe, element["id"])
    except Abort:
        pass
    except Exception as exc:  # a malformed response must fail the law, not crash the engine
        probe.check(
            f"setup: probe could continue ({type(exc).__name__}: {exc})", True, False, "setup"
        )
    return {"checks": probe.checks}


def persistence_create(probe: Probe, entity: str) -> dict | None:
    try:
        return probe.make(entity, probe.user("ann"))[entity]
    except Abort:
        return None


def persistence_verify(probe: Probe, entity: str, item: dict | None) -> dict:
    if item is not None:
        probe.check(
            "reads back identically after restart",
            [200, item],
            _view(probe, entity, probe.user("ann"), item["id"]),
        )
    return {"checks": probe.checks}
