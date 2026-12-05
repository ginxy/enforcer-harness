"""Layer A: load, normalize and lint the product map; derive the active model and elements."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from lih.project import ROOT, ContractError, read_json, validate

LOGIC = ROOT / "logic"
PROFILES = ROOT / "profiles"

OP_METHODS = {
    "create": {"POST"},
    "read": {"GET"},
    "list": {"GET"},
    "update": {"PATCH"},
    "delete": {"DELETE"},
    "transition": {"POST"},
    "action": {"POST", "PUT", "DELETE"},
    "query": {"GET"},
}
OP_STATUS = {
    "create": 201,
    "read": 200,
    "list": 200,
    "update": 200,
    "delete": 204,
    "transition": 200,
    "action": 204,
    "query": 200,
}
WRITES = {"create", "update", "delete", "transition", "action"}
MEASURES = {
    "subject",
    "scope",
    "layers",
    "boots",
    "surface",
    "tests",
    "tests_mutant",
    "http.persistence",
    "http.auth",
    "http.serves",
    "http.isolation",
    "http.list_isolation",
    "http.validation",
    "http.transition_guard",
    "http.frozen",
    "http.guard_red",
    "http.scenario",
}
PREDICATES = {
    "subject",
    "scope",
    "layers",
    "boots",
    "surface",
    "tests_inventory",
    "tests_no_skip",
    "tests_pass",
    "tests_red",
    "checks_equal",
    "checks_differ",
}
TYPE_DEFAULT = {"string": "", "text": "", "int": 0, "bool": False, "date": None}
PARAM = re.compile(r"\{([a-z][a-z0-9_]*)\}")


@dataclass
class Bundle:
    map: dict
    laws: list[dict]
    libraries: dict[str, dict]
    profile: dict
    root: Path
    map_path: Path

    @property
    def features(self) -> list[dict]:
        return self.map["features"]

    def feature(self, feature_id: str) -> dict:
        for feature in self.features:
            if feature["id"] == feature_id:
                return feature
        raise ContractError(f"Unknown feature: {feature_id}")

    def law(self, law_id: str) -> dict:
        for law in self.laws:
            if law["id"] == law_id:
                return law
        raise ContractError(f"Unknown law: {law_id}")


def slug(feature_id: str) -> str:
    return feature_id.replace("-", "_")


def params(path: str) -> list[str]:
    return PARAM.findall(path)


def load_bundle(map_path: Path, root: Path = ROOT) -> Bundle:
    document = read_json(map_path)
    validate(document, root / "logic/schemas/map.schema.json")
    libraries, laws = {}, []
    for name in document["laws"]:
        library = read_json(root / "logic/laws" / f"{name}.json")
        validate(library, root / "logic/schemas/laws.schema.json")
        libraries[name] = library
        laws.extend(library["laws"])
    profile_path = root / "profiles" / document["profile"] / "profile.json"
    if not profile_path.is_file():
        raise ContractError(f"Unknown profile: {document['profile']}")
    profile = read_json(profile_path)
    return Bundle(document, laws, libraries, profile, root, map_path)


def closure(bundle: Bundle, feature_id: str) -> list[str]:
    """Transitive prerequisites (depends_on ∪ extends), in map order, excluding the feature."""
    index = {feature["id"]: feature for feature in bundle.features}
    seen: set[str] = set()
    stack = [feature_id]
    while stack:
        current = index.get(stack.pop())
        if current is None:
            continue
        for item in current.get("depends_on", []) + current.get("extends", []):
            if item not in seen:
                seen.add(item)
                stack.append(item)
    return [feature["id"] for feature in bundle.features if feature["id"] in seen]


def _field(spec: dict, feature: str) -> dict:
    field = {"type": spec["type"], "feature": feature, "required": bool(spec.get("required"))}
    for key in ("min", "max", "values", "nullable"):
        if key in spec:
            field[key] = spec[key]
    if spec["type"] == "date":
        field["nullable"] = bool(spec.get("nullable", not field["required"]))
    if not field["required"]:
        if "default" in spec:
            field["default"] = spec["default"]
        elif spec["type"] == "enum":
            field["default"] = spec["values"][0]
        else:
            field["default"] = TYPE_DEFAULT[spec["type"]]
    return field


def build_model(bundle: Bundle, active: list[str]) -> dict:
    """The merged runtime model for an ordered list of active feature ids."""
    order = [feature["id"] for feature in bundle.features if feature["id"] in set(active)]
    entities: dict[str, dict] = {}
    endpoints: dict[str, dict] = {}
    for feature_id in order:
        feature = bundle.feature(feature_id)
        for entity in feature.get("entities", []):
            entities[entity["name"]] = {
                "feature": feature_id,
                "parent": entity.get("parent"),
                "access": entity["access"],
                "fields": {f["name"]: _field(f, feature_id) for f in entity["fields"]},
                "lifecycle": None,
                "children": [],
            }
        for extension in feature.get("fields", []):
            target = entities.get(extension["entity"])
            if target is not None:
                target["fields"][extension["name"]] = _field(extension, feature_id)
        for lifecycle in feature.get("lifecycles", []):
            target = entities.get(lifecycle["entity"])
            if target is not None:
                target["lifecycle"] = {
                    "feature": feature_id,
                    "field": lifecycle["field"],
                    "initial": lifecycle["initial"],
                    "states": lifecycle["states"],
                    "transitions": lifecycle["transitions"],
                    "frozen": lifecycle.get("frozen", []),
                }
        for endpoint in feature.get("endpoints", []):
            spec = {
                "feature": feature_id,
                "method": endpoint["method"],
                "path": endpoint["path"],
                "entity": endpoint.get("entity"),
                "op": endpoint["op"],
                "status": endpoint.get("status", OP_STATUS[endpoint["op"]]),
                "params": params(endpoint["path"]),
            }
            for key in ("transition", "body", "summary"):
                if key in endpoint:
                    spec[key] = endpoint[key]
            endpoints[endpoint["id"]] = spec
    for name, entity in entities.items():
        parent = entities.get(entity["parent"]) if entity["parent"] else None
        if parent is not None:
            parent["children"].append(name)
    return {
        "FEATURES": order,
        "IDENTITY_HEADER": bundle.map["api"]["identity_header"],
        "ENTITIES": entities,
        "ENDPOINTS": endpoints,
    }


def render_model(model: dict) -> str:
    import pprint

    lines = ['"""GENERATED by LiH from the approved map. Do not edit."""', ""]
    for key in ("FEATURES", "IDENTITY_HEADER", "ENTITIES", "ENDPOINTS"):
        lines.append(f"{key} = {pprint.pformat(model[key], width=96, sort_dicts=False)}")
        lines.append("")
    return "\n".join(lines)


def ancestors(model: dict, entity: str | None) -> list[str]:
    result = []
    current = model["ENTITIES"].get(entity, {}).get("parent") if entity else None
    while current:
        result.append(current)
        current = model["ENTITIES"].get(current, {}).get("parent")
    return result


def creators(model: dict, entity: str | None) -> list[str]:
    chain = ([entity] if entity else []) + ancestors(model, entity)
    return sorted(
        endpoint_id
        for endpoint_id, endpoint in model["ENDPOINTS"].items()
        if endpoint["op"] == "create" and endpoint["entity"] in chain
    )


def frozen_anchor(model: dict, endpoint: dict) -> str | None:
    op, entity = endpoint["op"], endpoint["entity"]
    if op not in WRITES or not entity:
        return None
    spec = model["ENTITIES"].get(entity)
    if spec is None:
        return None
    if op == "create":
        chain = ancestors(model, entity)
    elif op in {"update", "action"}:
        chain = [entity, *ancestors(model, entity)]
    else:
        chain = ancestors(model, entity)
    for name in chain:
        lifecycle = model["ENTITIES"][name]["lifecycle"]
        if lifecycle and lifecycle["frozen"]:
            return name
    return None


def elements(bundle: Bundle, active: list[str]) -> list[dict]:
    model = build_model(bundle, active)
    result = [{"id": bundle.map["name"], "kind": "project", "feature": None, "attrs": {}}]
    for index, feature_id in enumerate(model["FEATURES"]):
        feature = bundle.feature(feature_id)
        result.append(
            {
                "id": feature_id,
                "kind": "feature",
                "feature": feature_id,
                "attrs": {
                    "order": index,
                    "depends_on": feature.get("depends_on", []),
                    "extends": feature.get("extends", []),
                },
            }
        )
    for name, entity in model["ENTITIES"].items():
        result.append(
            {
                "id": name,
                "kind": "entity",
                "feature": entity["feature"],
                "attrs": {
                    "access": entity["access"],
                    "parent": entity["parent"],
                    "ancestors": ancestors(model, name),
                    "creators": creators(model, name),
                    "has_lifecycle": entity["lifecycle"] is not None,
                },
            }
        )
        for field_name, field in entity["fields"].items():
            result.append(
                {
                    "id": f"{name}.{field_name}",
                    "kind": "field",
                    "feature": field["feature"],
                    "attrs": {"type": field["type"], "required": field["required"]},
                }
            )
    for endpoint_id, endpoint in model["ENDPOINTS"].items():
        entity = model["ENTITIES"].get(endpoint["entity"]) if endpoint["entity"] else None
        anchor = frozen_anchor(model, endpoint)
        isolated = bool(endpoint["params"])
        list_top = endpoint["op"] == "list" and not endpoint["params"]
        result.append(
            {
                "id": endpoint_id,
                "kind": "endpoint",
                "feature": endpoint["feature"],
                "attrs": {
                    "method": endpoint["method"],
                    "path": endpoint["path"],
                    "op": endpoint["op"],
                    "entity": endpoint["entity"],
                    "params": endpoint["params"],
                    "status": endpoint["status"],
                    "isolated": isolated,
                    "list_top": list_top,
                    "guarded": isolated or list_top,
                    "validates": endpoint["op"] in {"create", "update"}
                    and bool(entity and entity["fields"]),
                    "write": endpoint["op"] in WRITES,
                    "frozen_guarded": anchor is not None,
                    "frozen_by": anchor,
                    "creators": [
                        item for item in creators(model, endpoint["entity"]) if item != endpoint_id
                    ],
                },
            }
        )
    for feature_id in model["FEATURES"]:
        for scenario in bundle.feature(feature_id).get("scenarios", []):
            calls = sorted({step["call"] for step in scenario["steps"]})
            result.append(
                {
                    "id": scenario["id"],
                    "kind": "scenario",
                    "feature": feature_id,
                    "attrs": {"isolation": bool(scenario.get("isolation")), "calls": calls},
                }
            )
    for element in result:
        element["sig"] = signature(model, element)
    return result


def _entity_view(model: dict, name: str | None) -> dict | None:
    entity = model["ENTITIES"].get(name) if name else None
    if entity is None:
        return None
    return {key: value for key, value in entity.items() if key != "children"}


def signature(model: dict, element: dict) -> str:
    """Digest of everything that defines an element's meaning; changes put its owner in scope."""
    import hashlib
    import json

    meaning: dict = {"attrs": element["attrs"]}
    if element["kind"] == "entity":
        meaning["entity"] = _entity_view(model, element["id"])
    elif element["kind"] == "endpoint":
        attrs = element["attrs"]
        meaning["entity"] = _entity_view(model, attrs["entity"])
        meaning["ancestors"] = [
            _entity_view(model, name)["lifecycle"] for name in ancestors(model, attrs["entity"])
        ]
    text = json.dumps(meaning, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _check_field(errors: list[str], where: str, spec: dict, reserved: set[str]) -> None:
    name, kind = spec["name"], spec["type"]
    if name in reserved:
        errors.append(f"{where}: field name {name!r} is reserved")
    if kind == "enum" and not spec.get("values"):
        errors.append(f"{where}: enum field {name!r} needs values")
    if kind != "enum" and "values" in spec:
        errors.append(f"{where}: only enum fields take values ({name!r})")
    if ("min" in spec or "max" in spec) and kind not in {"string", "text", "int"}:
        errors.append(f"{where}: min/max only apply to string, text and int ({name!r})")
    if spec.get("min", 0) > spec.get("max", 10**9):
        errors.append(f"{where}: min exceeds max for {name!r}")
    if spec.get("required") and "default" in spec:
        errors.append(f"{where}: required field {name!r} cannot have a default")
    if kind == "date" and not spec.get("required") and spec.get("nullable") is False:
        errors.append(f"{where}: optional date {name!r} must be nullable")
    if "default" in spec:
        default = spec["default"]
        valid = {
            "string": isinstance(default, str),
            "text": isinstance(default, str),
            "int": type(default) is int,
            "bool": type(default) is bool,
            "enum": default in spec.get("values", []),
            "date": default is None,
        }[kind]
        if valid and isinstance(default, str):
            valid = spec.get("min", 0) <= len(default) <= spec.get("max", 10**9)
        if not valid:
            errors.append(f"{where}: default of {name!r} violates its own rules")


def lint(bundle: Bundle) -> list[str]:
    """Structural rules that must hold before a map may be sealed as authority."""
    errors: list[str] = []
    law_ids = [law["id"] for law in bundle.laws]
    for law in bundle.laws:
        if law["measure"] not in MEASURES:
            errors.append(f"law {law['id']}: unbound measure {law['measure']!r}")
        if law["predicate"] not in PREDICATES:
            errors.append(f"law {law['id']}: unbound predicate {law['predicate']!r}")
        for requirement in law["requires"]:
            if requirement["law"] not in law_ids:
                errors.append(f"law {law['id']}: requires unknown law {requirement['law']}")
    if len(set(law_ids)) != len(law_ids):
        errors.append("law ids must be unique across imported libraries")

    seen_features: list[str] = []
    entity_owner: dict[str, str] = {}
    endpoint_owner: dict[str, str] = {}
    shapes: dict[tuple[str, str], str] = {}
    scenario_ids: set[str] = set()
    called: set[str] = set()
    for feature in bundle.features:
        fid = feature["id"]
        where = f"feature {fid}"
        if fid in seen_features:
            errors.append(f"{where}: duplicate feature id")
        for ref in feature.get("depends_on", []) + feature.get("extends", []):
            if ref not in seen_features:
                errors.append(f"{where}: {ref!r} must be an earlier feature (map order is the DAG)")
        reach = set(closure(bundle, fid)) | {fid}
        seen_features.append(fid)
        model = build_model(bundle, [f for f in seen_features if f in reach])
        visible = model["ENTITIES"]

        def known(entity: str | None, label: str, *, w: str = where, vis: dict = visible) -> bool:
            if entity is None or entity in vis:
                return True
            errors.append(f"{w}: {label} uses entity {entity!r} not introduced by a prerequisite")
            return False

        own_ops: dict[str, set[str]] = {}
        for endpoint in feature.get("endpoints", []):
            if endpoint.get("entity"):
                own_ops.setdefault(endpoint["entity"], set()).add(endpoint["op"])
        for entity in feature.get("entities", []):
            name = entity["name"]
            if name in entity_owner:
                errors.append(
                    f"{where}: entity {name!r} already introduced by {entity_owner[name]}"
                )
            entity_owner[name] = fid
            if entity["access"] == "owner" and entity.get("parent"):
                errors.append(f"{where}: child entity {name!r} must use access 'inherit'")
            if entity["access"] == "inherit" and not entity.get("parent"):
                errors.append(f"{where}: top-level entity {name!r} must use access 'owner'")
            known(entity.get("parent"), f"entity {name}")
            reserved = {"id", "owner"} | ({entity["parent"]} if entity.get("parent") else set())
            names = [f["name"] for f in entity["fields"]]
            if len(set(names)) != len(names):
                errors.append(f"{where}: entity {name!r} repeats a field")
            for spec in entity["fields"]:
                _check_field(errors, where, spec, reserved)
            missing = {"create", "read", "list"} - own_ops.get(name, set())
            if missing:
                errors.append(f"{where}: introduces {name!r} without endpoints {sorted(missing)}")
        for spec in feature.get("fields", []):
            target = visible.get(spec["entity"])
            if not known(spec["entity"], f"field {spec['name']}") or target is None:
                continue
            reserved = {"id", "owner"} | ({target["parent"]} if target["parent"] else set())
            if target["lifecycle"]:
                reserved.add(target["lifecycle"]["field"])
            if (
                spec["name"] in target["fields"]
                and target["fields"][spec["name"]]["feature"] != fid
            ):
                errors.append(f"{where}: field {spec['entity']}.{spec['name']} already exists")
            _check_field(errors, where, spec, reserved)
        for lifecycle in feature.get("lifecycles", []):
            target = visible.get(lifecycle["entity"])
            if not known(lifecycle["entity"], "lifecycle") or target is None:
                continue
            if target["lifecycle"] and target["lifecycle"]["feature"] != fid:
                errors.append(f"{where}: {lifecycle['entity']!r} already has a lifecycle")
            if lifecycle["field"] in target["fields"] or lifecycle["field"] in {"id", "owner"}:
                errors.append(f"{where}: lifecycle field {lifecycle['field']!r} clashes")
            states = set(lifecycle["states"])
            if lifecycle["initial"] not in states:
                errors.append(f"{where}: initial state is not a declared state")
            for name, rule in lifecycle["transitions"].items():
                if not set(rule["from"]) <= states or rule["to"] not in states:
                    errors.append(f"{where}: transition {name!r} uses undeclared states")
                bound = [
                    e
                    for e in feature.get("endpoints", [])
                    if e["op"] == "transition"
                    and e.get("transition") == name
                    and e.get("entity") == lifecycle["entity"]
                ]
                if len(bound) != 1:
                    errors.append(f"{where}: transition {name!r} needs exactly one endpoint")
            for state in lifecycle.get("frozen", []):
                if state not in states:
                    errors.append(f"{where}: frozen state {state!r} is not declared")
                if not any(state in r["from"] for r in lifecycle["transitions"].values()):
                    errors.append(f"{where}: frozen state {state!r} has no way out")
        for endpoint in feature.get("endpoints", []):
            eid, op = endpoint["id"], endpoint["op"]
            label = f"endpoint {eid}"
            if eid in endpoint_owner:
                errors.append(f"{where}: {label} already declared by {endpoint_owner[eid]}")
            endpoint_owner[eid] = fid
            if endpoint["method"] not in OP_METHODS[op]:
                errors.append(f"{where}: {label} method {endpoint['method']} does not fit op {op}")
            shape = (endpoint["method"], PARAM.sub("{}", endpoint["path"]))
            if shape in shapes:
                errors.append(f"{where}: {label} collides with {shapes[shape]} ({shape[1]})")
            shapes[shape] = eid
            path_params = params(endpoint["path"])
            if len(set(path_params)) != len(path_params):
                errors.append(f"{where}: {label} repeats a path parameter")
            for param in path_params:
                known(param, label)
            entity = endpoint.get("entity")
            if op not in {"action", "query"} and not entity:
                errors.append(f"{where}: {label} with op {op} needs an entity")
                continue
            if not known(entity, label):
                continue
            spec = visible.get(entity) if entity else None
            parent = spec["parent"] if spec else None
            expected = {
                "create": [parent] if parent else [],
                "list": [parent] if parent else [],
                "read": [entity],
                "update": [entity],
                "delete": [entity],
                "transition": [entity],
            }.get(op)
            if expected is not None and path_params != expected:
                errors.append(f"{where}: {label} path parameters must be {expected}")
            if op == "transition":
                lifecycle = spec["lifecycle"] if spec else None
                if not lifecycle or endpoint.get("transition") not in lifecycle["transitions"]:
                    errors.append(f"{where}: {label} names no declared transition")
            elif "transition" in endpoint:
                errors.append(f"{where}: only transition endpoints name a transition")
            if "status" in endpoint and op not in {"action", "query"}:
                errors.append(f"{where}: {label} status is fixed by op {op}")
        active_endpoints = build_model(bundle, [f for f in seen_features if f in reach])
        for scenario in feature.get("scenarios", []):
            label = f"scenario {scenario['id']}"
            if scenario["id"] in scenario_ids:
                errors.append(f"{where}: duplicate {label}")
            scenario_ids.add(scenario["id"])
            saved: set[str] = set()
            for number, step in enumerate(scenario["steps"], 1):
                if step["call"] not in active_endpoints["ENDPOINTS"]:
                    errors.append(f"{where}: {label} step {number} calls inactive {step['call']}")
                called.add(step["call"])
                for reference in re.findall(r"\$([a-z][a-z0-9_]*)", str(step)):
                    if reference not in saved:
                        errors.append(f"{where}: {label} step {number} uses unsaved ${reference}")
                if "save" in step:
                    saved.add(step["save"])
    every = elements(bundle, seen_features) if not errors else []
    counts: dict[str, int] = {}
    for element in every:
        counts[element["id"]] = counts.get(element["id"], 0) + 1
    for element_id, number in sorted(counts.items()):
        if number > 1:
            errors.append(f"element id {element_id!r} is used {number} times (ids are global)")
    for feature in bundle.features:
        for endpoint in feature.get("endpoints", []):
            if endpoint["op"] in {"action", "query"} and endpoint["id"] not in called:
                errors.append(f"endpoint {endpoint['id']}: {endpoint['op']} needs a scenario")
    return errors
