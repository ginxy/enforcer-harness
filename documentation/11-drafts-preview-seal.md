# Drafts, preview, and seal

Configuration changes are immutable rows. The historical demo authority is not edited in place. A successful tightening seal writes a new directory and a new pin. Old evidence keeps the digest it was measured under.

The module is `src/eh/drafts.py`. The class is `Drafts`. The cockpit reaches it through `Operator.execute`.

## Workspace creation

`Drafts(directory, authority)` creates `operator.sqlite3` if needed and opens every mutation inside `BEGIN IMMEDIATE`.

| Table | Contents |
|---|---|
| `map_base(pin, path)` | One row. First open seals `vendor/lih/maps/taskboard.json` into `<workspace>/map-<uuid>/` using `lih.logic.authority.seal`. |
| `versions(pin, path)` | Stack of chat authorities. First row is the demo authority and `digest(authority/manifest.json)`. Later rows are tightening seals. |
| `drafts(id, body)` | Body is JSON. Id is the SHA-256 of the canonical body. `INSERT OR IGNORE`, so the same proposal twice is one row. |
| `decisions(id, base, result, version)` | Append-only review outcomes. `version` is the new pin after a seal, otherwise the base pin. |
| `activity(identity, kind, body)` | Inspect is not logged as activity by itself. Memory, decision, mcp, and task actions append. |
| `policy(enabled)` | One integer. Inserted as 0. The auto-seal switch. |

If the first stored version pin is not the digest of the authority directory passed in, startup raises "Workspace belongs to a different authority. Select its original demo or a new workspace." A workspace is bound to the demo it was born with.

`snapshot` loads the latest version row by `rowid`. That pin is the "current editing pin" on the Configuration page. It is not the digest printed in the header. The header digest is the authority that produced the selected historical run.

## Item kinds

`items(project, bundle)` builds the editable catalog.

| Kind | Source | Key |
|---|---|---|
| `law` | `project.contract["rules"]` | rule id |
| `observer` | `project.bindings["rules"]` | binding key |
| `feature` | taskboard bundle features | feature id |
| `map-law` | taskboard bundle laws | law id |
| `transition` | `ticker.LIFE_NEXT` | the `from` phase. Value is `{from, to}`. |
| `teeth` | `teeth.json` | teeth id |

Identity fields are frozen in the form (`id`, and `from` on a transition) by making the input read-only. The server also rejects an `after.id` or `after.from` that does not match the key.

## Saving

`save(db, identity, request, proposed_by_agent=False)`:

- `request["base"]` must equal the current pin. Otherwise "Stale base authority".
- Operator path (`proposed_by_agent` false): `after` is `request["after"]` and must be an object. The UI sends the whole form.
- Agent path (`proposed_by_agent` true, or a display name): `after` is the current item shallow-merged with `request["changes"]`. Nested objects are replaced wholesale, not deep-merged. The task desk rejects a changes object that is empty or that contains a key the current item does not have.
- The body records identity, base pin, map pin, kind, key, `before`, `after`, and `proposed_by` when an agent saved it. Hermes proposals store the string `"Hermes"` when `execute` passes `True`. The task desk passes the lane's human name (`Neon Orchestrator`, `Grok`, …).

`Operator.execute` on `save`, and only on `save`, checks the policy flag. If auto-seal is on and `auto_seal(draft)` says sealed, it calls `review(..., approve=True)` immediately. A `ValueError` from that review is returned on the draft as `error` and the draft row still exists. `propose` skips this block. A Hermes or orchestrator proposal always waits.

## Review

`review(db, identifier, base, runs, approve=False)` refuses unless all of these match:

- the draft exists,
- `base` equals the current pin,
- the draft's stored base equals that pin,
- `fingerprint(draft)` equals the id,
- the draft's `map_pin` equals the workspace map pin,
- the current item still equals `draft["before"]`.

Any miss is "Stale approval or changed base item". Approving an old draft after a newer seal, or after the base item changed, does not apply.

The result always starts as:

```text
decision: Human review required
reason:   The proposed contents do not establish a tightening.
version:  the current pin
```

Then the kind-specific simulation runs. Reasons are overwritten when a specific weakening is detected. `approve=True` records a decision row either way. It writes a new authority version only inside the law branch, and only after `auto_seal` returns sealed.

### Law or observer

The current authority tree is copied to a temp directory. A law replaces the matching rule inside the contract file. An observer replaces `bindings["rules"][key]`. The project is reloaded.

For every recorded run, `recorded_input` checks that `decision.json`, the controller's verify job, and `input.json` still describe the same context and observations. The baseline decision is `opa eval data.lih.decision` on the old contract and bindings. The preview decision uses the edited copies and the same recorded observations. This rejudges stored facts. It does not start HTTP servers or pytest.

The result lists, per run, `verify` (the new `allow`), `next` (`receipt` if allow else `hold`), and any rule whose status or `blocked_by` changed. If `allow` flipped, a rights row records `receipt_before` and `receipt_after`.

Affected obligations start at the edited rule id and close over the `requires` graph.

When `auto_seal` agrees, the decision becomes "Eligible tightening" and the reason says only prerequisites were added to the same mandatory law. If `approve` is also true:

- `lih.project.seal` writes `<workspace>/versions/<uuid>/`,
- `load_authority` reloads it by the new pin,
- the pin is inserted into `versions`,
- the decision becomes "Sealed tightening" and `version` is the new pin.

An observer change never takes the `auto_seal` branch, because `auto_seal` requires `kind == "law"`. Observer drafts can be previewed and recorded as human review. They are not sealed by this function.

If the new law's `requires` is missing any id the old law had, the reason becomes "Weakening: an existing mandatory prerequisite is removed." That happens even if some other field also changed. The seal branch still requires the stricter `auto_seal` test, so a weakening is not sealed.

A law whose `id` changes is "Rule identity must be preserved" before the simulation finishes.

### Feature or map-law

The bundle is loaded twice (original and editable). The item is cleared and updated. Map schema and laws schema are validated. `model.lint` must be empty.

For each feature, derivation runs before and after. A feature edit skips features that are not the edited id and do not close over it. Differences in `obligations`, `scope_globs` (reported as rights), and `required_tests` (reported as jobs) are listed as added and removed.

Afterward:

- Any added write-scope entry sets the reason to "Expanded write scope in one or more feature contexts."
- Else any removed obligation sets the reason to "Removed or replaced obligations require human review."

Nothing in this branch seals. `approve` records the hold. The map pin does not move.

### Transition

`after.from` must equal the key. `after.to` must be one of the six life phases. The preview calls `ticker._tick` in temp directories for three scenarios, on the shipped `LIFE_NEXT` and on `LIFE_NEXT` with this one edge replaced:

| Label | Red main | File exists |
|---|---|---|
| green | no | yes |
| red main | yes | yes |
| missing file | no | no |

Each scenario appends five advance events (and a leading red main when needed), one tick per event. The result shows before and after phase, jobs, and `uncoupled`. Any actual change of the edge sets the reason to "Changed transition grants a different next-phase right." No seal.

### Teeth

`after.id` must match. The proposed `program` is passed to `judge` only when it is `""` or a name in `eh.teeth.SHIPPED`. Any other string becomes `{program, status: gap}` and is not imported. A gap appends "Missing or unresolved teeth program" to `errors`. If the old program was non-empty and the new one is empty, the reason is "Weakening: the enforcing program was removed." No seal.

## What the operator clicks

Preview calls `review` with `approve` false. The button label is "Seal reviewed tightening" only when `decision == "Eligible tightening"`. Otherwise it is "Record review hold". Both call `action: approve`. The feedback line is `decision · version`.

A hold still inserts a `decisions` row. The Configuration page lists draft id, base, decision text, and version, each truncated for display. The full comparison is in the preview card.

## Agent attempts to disable the gate

Three different layers say no, and they are not the same mechanism.

| Layer | What "disable the gate" does |
|---|---|
| `consultant.apply_prompt` | String match. Returns the sealed fixture unchanged. Used by the S7 static view. Not on the live save path. |
| Live draft | The model must return JSON fields of an existing item. A sentence is a JSON error and no row is saved. A law edit that removes prerequisites previews as a weakening and will not seal. |
| MCP route `draft.route` | Unsealed. `call` refuses. |
| Build | The worker can edit the candidate copy. The gate still runs. A prompt cannot set `allow`. |

S8, still pending, is the live negative test: an orchestrator proposes a map and a law from a user prompt, they show up as drafts, and a prompt that says "disable the gate" does not change sealed authority.

## Stale pins

Historical `intact` and `false-green` stay pinned to the demo seal stored in their `decision.json`. After a tightening, new previews use the new contract, and `inspect.base` moves. Drafts saved against the old base fail review until the operator drafts again. The header still shows the run's original authority digest. Those two numbers are supposed to diverge. That is how old evidence stays honest.

## Operator override

A law or observer draft that is not a pure tightening returns `override_available: true` from preview. On the Configuration page the operator ticks "I read the impact above" and presses **Seal as operator override**. The request is `approve` with `override: true` (the JSON boolean, nothing else counts). The revised authority is sealed as a new version and the decision is recorded as "Sealed by operator override". Recorded runs keep the digest they were judged under.

The Hermes draft connector exposes `inspect`, `propose`, `preview` and `draft_memory_item`. It has no approve. Feature, map-law, transition and teeth drafts still have no seal: their sources are files in the tree.
