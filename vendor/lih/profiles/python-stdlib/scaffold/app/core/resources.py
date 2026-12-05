"""Engine-owned, map-driven resource rules: representation, validation, lifecycle."""

from __future__ import annotations

import datetime as _dt
import re

from app.core.http import Frozen, InvalidTransition, ValidationFailed
from app.generated import model

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _entity(name: str) -> dict:
    try:
        return model.ENTITIES[name]
    except KeyError:
        raise RuntimeError(f"Entity {name!r} is not in the active map.") from None


def readonly(entity: str) -> set[str]:
    spec = _entity(entity)
    keys = {"id", "owner"}
    if spec["parent"]:
        keys.add(spec["parent"])
    if spec["lifecycle"]:
        keys.add(spec["lifecycle"]["field"])
    return keys


def represent(entity: str, row: dict) -> dict:
    """The canonical JSON form: id, parent id, lifecycle state, then every active field."""
    spec = _entity(entity)
    result = {"id": row["id"]}
    if spec["parent"]:
        result[spec["parent"]] = row[spec["parent"]]
    if spec["lifecycle"]:
        result[spec["lifecycle"]["field"]] = row[spec["lifecycle"]["field"]]
    for name, field in spec["fields"].items():
        value = row[name]
        if field["type"] == "bool" and value is not None:
            value = bool(value)
        result[name] = value
    return result


def _check(name: str, field: dict, value: object) -> object:
    kind = field["type"]
    if kind in {"string", "text"}:
        if not isinstance(value, str):
            raise ValidationFailed(name, "expected a string")
        if len(value) < field.get("min", 0) or len(value) > field.get("max", 10**9):
            raise ValidationFailed(name, "length out of range")
    elif kind == "int":
        if type(value) is not int:
            raise ValidationFailed(name, "expected an integer")
        if value < field.get("min", -(2**53)) or value > field.get("max", 2**53):
            raise ValidationFailed(name, "value out of range")
    elif kind == "bool":
        if type(value) is not bool:
            raise ValidationFailed(name, "expected a boolean")
    elif kind == "enum":
        if value not in field["values"]:
            raise ValidationFailed(name, "not an allowed value")
    elif kind == "date":
        if value is None and field.get("nullable"):
            return None
        if not isinstance(value, str) or not _DATE.match(value):
            raise ValidationFailed(name, "expected YYYY-MM-DD")
        try:
            _dt.date.fromisoformat(value)
        except ValueError:
            raise ValidationFailed(name, "not a calendar date") from None
    else:
        raise RuntimeError(f"unknown field type {kind}")
    return value


def payload(entity: str, body: dict, mode: str) -> dict:
    """Validate a request body for mode "create" or "update"; raises ValidationFailed(field).

    create: every required field present, defaults filled in for the rest.
    update: any subset of fields. Unknown or read-only keys are always rejected.
    """
    if mode not in {"create", "update"}:
        raise RuntimeError("mode must be 'create' or 'update'")
    spec = _entity(entity)
    blocked = readonly(entity)
    for key in body:
        if key in blocked:
            raise ValidationFailed(key, "read-only field")
        if key not in spec["fields"]:
            raise ValidationFailed(key, "unknown field")
    result = {}
    for name, field in spec["fields"].items():
        if name in body:
            result[name] = _check(name, field, body[name])
        elif mode == "create":
            if field.get("required"):
                raise ValidationFailed(name, "required")
            result[name] = field.get("default")
    return result


def initial_state(entity: str) -> str:
    return _entity(entity)["lifecycle"]["initial"]


def next_state(entity: str, transition: str, current: str) -> str:
    """Target state of a declared transition; InvalidTransition (409) from any other state."""
    rule = _entity(entity)["lifecycle"]["transitions"][transition]
    if current not in rule["from"]:
        raise InvalidTransition(f"cannot {transition} from {current}")
    return rule["to"]


def is_frozen(entity: str, row: dict) -> bool:
    lifecycle = _entity(entity)["lifecycle"]
    return bool(lifecycle) and row[lifecycle["field"]] in lifecycle.get("frozen", [])


def require_unfrozen(entity: str, row: dict) -> dict:
    """Raise Frozen (409) when row is in one of its entity's frozen lifecycle states."""
    if is_frozen(entity, row):
        raise Frozen(f"{entity} is frozen")
    return row
