# Authoring LiH v2 maps, laws and profiles

The map is the only thing a product owner writes. Laws and profiles are written once per
platform type and language and then reused across every map.

## Map (`maps/<name>.json`)

```json
{
  "version": 2,
  "name": "taskboard",
  "vision": "One paragraph: what the finished product is and what must never happen.",
  "profile": "python-stdlib",
  "laws": ["platform"],
  "api": {"identity_header": "X-User"},
  "features": [ ... in build order ... ]
}
```

The **feature list order is the DAG order**: `depends_on` and `extends` may only name
earlier features. A feature has:
- `id`, `title`, `story`
- optional `notes` (precise behavioural rules the probes cannot infer)
- some of the following:

| Key | Meaning |
|---|---|
| `depends_on` | Must be accepted first. |
| `extends` | Must be accepted first, **and** this feature changes it, so its files enter the write scope. |
| `entities` | New resources: `name`, `access` (`owner` top-level / `inherit` child), `parent`, `fields`. |
| `fields` | New fields on existing entities (`entity`, `name`, `type`, …). Changes the entity's signature, so every feature exposing it is re-scoped. |
| `lifecycles` | `entity`, `field`, `initial`, `states`, `transitions {name: {from, to}}`, optional `frozen` states. |
| `endpoints` | `id`, `method`, `path`, `entity`, `op` (`create read list update delete transition action query`), plus `transition`/`status`/`summary`. |
| `scenarios` | Executable multi-step behaviour: steps `{as, call, params, query, body, save, expect}` with `$name.field` references. `"isolation": true` scenarios must also go red under the guard-off mutant. |

Field types: `string`, `text` (`min`/`max` length), `int` (`min`/`max`), `bool`, `enum`
(`values`) and `date` (`YYYY-MM-DD`, optionally `nullable`). Also `required` and `default`.

Use standard ops (`create read list update delete transition`) wherever possible: the laws
derive their probes automatically. `action` and `query` endpoints have no generic semantics,
so describe them with `notes` and pin them down with `scenarios`.

`./lih map check <map>` refuses an inconsistent map before it can ever be sealed. Among
other things it refuses:
- forward dependencies,
- duplicate ids,
- entities without create/read/list endpoints,
- child entities with `owner` access,
- transitions without exactly one endpoint,
- frozen states without an exit,
- colliding paths,
- endpoints whose path parameters do not fit their op (e.g. read needs exactly the entity).

`./lih map obligations <map> --feature <id>` shows what a feature will be held to before
anyone builds it.

### Writing good features

- One feature = one reviewable increment (a few endpoints). Prefer many small features.
- Say behaviour once, in the map. The engine prints the delta, notes and obligations in the
  work package; the agent never needs a prose spec.
- Put cross-cutting rules (frozen, cascade, filters, ordering) in `notes` **and** a scenario.
  Notes guide; scenarios bind.
- Use `extends` when a feature changes earlier code (e.g. a filter on an existing list).

## Laws (`logic/laws/<library>.json`)

A law is a universally quantified rule over elements:

```json
{
  "id": "OWNER-ISOLATION",
  "title": "Foreign resources are invisible",
  "statement": "{e} answers 404 not_found for a resource owned by another user ...",
  "formal": "∀ u≠v, r owned by v: call(e, u, r) = 404 ∧ body = not_found",
  "applies_to": [{"kind": "endpoint", "where": {"isolated": [true]}}],
  "measure": "http.isolation",
  "predicate": "checks_equal",
  "requires": [{"law": "BOOTS", "on": "project"}, {"law": "SERVES", "on": "creator"}],
  "test": true
}
```

- `applies_to` selects elements by `kind` and derived attributes (`op`, `isolated`,
  `list_top`, `guarded`, `validates`, `frozen_guarded`, `isolation`).
- `measure` names a Python measurement (`gate.py`, `probes.PROBES`).
- `predicate` names a Rego judgement in `decide.rego`.
- `model.lint` refuses unbound measures or predicates.
- `requires.on` is `project`, `self`, `creator` (the endpoint that creates the element's
  entity) or `calls` (every endpoint a scenario calls).
- `test: true` makes a test named `test_<law>__<element>` mandatory (snake case). For
  isolation laws it must also fail under the guard-off mutant (`TESTS-RED`).

Adding a law that reuses an existing measure and predicate is pure JSON. A new kind of
evidence needs one measure function (Python, measurement only) and, if necessary, one
predicate (Rego).

## Profiles (`profiles/<name>/`)

A profile binds the laws to a language and framework:
- `scaffold/`: the engine-owned kernel. It is rewritten on every claim and checked
  byte-exact by `SUBJECT`. It holds HTTP routing, the ownership guard, validation,
  lifecycle helpers, persistence and the test client. Its README is the agent's contract.
- `layout`: feature directory, test file, routes module, generated model path, and the
  `protected` globs.
- `commands`: `serve`, `routes`, `test` (with JUnit output).
- `layers`: allowed imports per layer, SQL layers, forbidden modules and calls.
- `mutants`: e.g. `guard-off` (file, exact anchor, replacement). The anchor must occur
  exactly once.

A new stack (e.g. Kotlin/Spring) needs:
- a scaffold with an equivalent single guard and a test client,
- commands that print the same facts (routes, JUnit),
- a static `layers` measure for that language.

The HTTP probes, laws, derivation and judgement are language-independent.
