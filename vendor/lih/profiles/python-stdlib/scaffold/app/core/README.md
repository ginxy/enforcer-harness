# app/core — engine-owned kernel (read-only for you)

Everything under `app/core/`, `app/generated/`, `app/main.py` and `tests/conftest.py`
belongs to the engine. You build features on top of it. `app/generated/model.py` is
regenerated from the approved map whenever a feature is claimed: it lists the active
`FEATURES`, `ENTITIES` (fields, parent, lifecycle) and `ENDPOINTS` (method, path, op).

## Feature layout (one directory per feature, slug = id with `-` → `_`)

```
app/features/<slug>/__init__.py   empty
app/features/<slug>/schema.sql    DDL run once, in map order, on startup
app/features/<slug>/store.py      the ONLY place for SQL; imports app.core.db / access
app/features/<slug>/service.py    rules: ownership, lifecycle, frozen, cascade, queries
app/features/<slug>/routes.py     thin HTTP adapters: @endpoint("<id>") handlers
tests/test_<slug>.py              pytest tests; import only app.core.testing (+ stdlib)
```

Layers point one way: routes → service → store. A service may import the service or
store of features it depends on or extends. Feature code is standard-library Python only;
`sqlite3`, `http`, `urllib`, `socket`, `subprocess`, `importlib`, `os`, threads and
dynamic code (`eval`, `exec`, `__import__`) are forbidden in features.

## HTTP (`app.core.http`)

```python
from app.core.http import endpoint, ok, created, no_content, Request

@endpoint("projects.create")          # method/path come from the map; undeclared ids crash
def create(req: Request):
    return created(service.create(req.user, req.body))
```

`Request`: `user` (authenticated id; missing identity is already answered 401),
`params` (path parameters, named after entities), `query` (first value per key),
`body` (JSON object, parsed lazily — check existence before touching it).
Errors: raise `NotFound`, `ValidationFailed(field)`, `Frozen`, `InvalidTransition`,
`Conflict`. They render as `{"error": {"code", "message", "field"?}}`.

## Contract every feature must honour

* Representation: always `resources.represent(entity, row)` — `{id, <parent>, <state>,
  ...fields}`. Lists answer `{"items": [...]}` in creation order (`ORDER BY rowid`).
* Status: create 201, read/update/transition 200, delete 204, actions/queries as declared.
* Precedence: 401 → 404 → frozen 409 → 422 → invalid_transition 409.
* Ownership: every table has `owner TEXT NOT NULL`; children copy the owner of their
  parent. Use **only** `access.require_owner(row, user)` and `access.owner_clause()` for
  isolation. Foreign resources are indistinguishable from missing ones (404), in every
  path parameter, list, query and search. The engine disables the guard in a mutant and
  requires that your isolation then visibly breaks and your isolation tests fail.
* Validation: `resources.payload(entity, req.body, "create"|"update")` returns clean
  values or raises `ValidationFailed(field)`; unknown and read-only keys are rejected.
* Lifecycle: new rows start at `resources.initial_state(entity)`; transitions use
  `resources.next_state(entity, name, current)`; any write under (or update of) a row in
  a frozen state must call `resources.require_unfrozen(entity, row)` first.
* Delete cascades: deleting a parent makes all descendants read 404
  (`REFERENCES <parent table>(id) ON DELETE CASCADE`).
* Storage: SQLite through `app.core.db` (`query`, `one`, `execute`, `transaction`,
  `new_id`). Data must survive a restart.

## Tests (`app.core.testing`)

The `client` fixture starts the app on a private database:

```python
def test_owner_isolation__projects_get(client):
    made = client.call("projects.create", user="ann", body={"name": "A"})
    seen = client.call("projects.get", user="bob", params={"project": made.body["id"]})
    assert seen.status == 404
```

Required test names are printed by `./lih next`; they must exist, pass, never skip, and
isolation tests must fail when the guard is disabled.
