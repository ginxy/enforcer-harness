# LiH v2: the logic engine

> New here? Open [`atlas.html`](atlas.html) in a browser first. It starts with a plain-words
> introduction (no code, a glossary, one feature told as a story), a section on what the user
> writes and what comes back (with a two-minute presenter script), then a diagrammed tour of
> the loop, the gate, the construction, the laws, the map and the pilot evidence. This file is
> the reference text behind it.

v1 is a post-hoc gate: it judges one candidate against a small contract. v2 governs how an
agent builds a whole product. It decides what may be built next and what every feature must
satisfy. It authorizes each agent action and judges every submission. Nobody steers the
agent during the run.

The determinism is in the abstract layer. A typed **product map** and a library of
**quantified laws** derive a complete set of obligations (`LAW@element`) for every feature.
Those obligations are then made concrete through real measurements: HTTP probes, pytest,
static analysis, and a guard-off mutant. An LLM never judges acceptance.

## What is deterministic

LiH separates **variable implementation** from **repeatable decisions**:

| Surface | Guarantee and limit |
|---|---|
| Obligation derivation | The same sealed map, laws, profile, policies and active feature state derive the same obligations and scope. Quantification covers the declared map elements, not every possible runtime input. |
| Work selection | The same feature state selects the same next ready feature in map order, with one active feature. |
| Policy judgement | The same obligations and normalized facts produce the same verdicts with the pinned evaluator. Missing facts cannot be replaced by an agent's assurance. |
| Fresh collection | Repeated tests can differ because of timing, dependencies or environment. Deterministic judgement does not make observations reproducible. |
| Code generation | Different models or runs may produce different implementations. They must meet the same contract; byte-identical code is not required or promised. |

**Step selection between jobs** is a separate, runnable [enforcer experiment](enforcer.md).
An append-only event stream, durable transition table execution and a fixed set of jobs
move a run from a completion claim to independent verification and then, only on success,
to a local receipt. It exercises the v1 gate; it does not alter v2 `drive` or its pilot history.

Acceptance requires every derived obligation to be present and PASS, including its
prerequisites. There is no score or majority vote. FAIL is observed nonconformance,
UNKNOWN is missing evidence, and ERROR is a failed measurement. BLOCKED explains an
unsatisfied prerequisite; it is not an exemption.

The trusted boundary must also bind that evidence to the exact source being accepted.
The local v2 gate records `sources.json` (source paths and SHA-256 digests), refuses source
symlinks rather than silently dropping them, checks the copy against the original manifest,
and rechecks the snapshot after collection. A changed snapshot raises a collection-boundary
error, not a green decision. Submission compares the live candidate with the original
manifest and persists any drift rejection in `decision.json`.

These are before/after checks, not OS isolation or an atomic transaction. They do not
detect a temporary change restored between checks or prevent a concurrent writer between
the final comparison and commit. Production adoption must isolate execution and promote
the exact verified artifact/revision through a protected, concurrency-safe transition.
Ignored caches and database files are not part of this source manifest.

## Layers

| Layer | File(s) | Role |
|---|---|---|
| A: product map | `maps/<name>.json` (schema `logic/schemas/map.schema.json`) | Vision, ordered feature DAG, entities, fields, lifecycles, endpoints, scenarios |
| A: law library | `logic/laws/platform.json` (schema `logic/schemas/laws.schema.json`) | 19 quantified laws: `applies_to` (element selector), `measure`, `predicate`, `requires` |
| B: profile | `profiles/python-stdlib/profile.json` + `scaffold/` | Language binding: engine-owned kernel, layout, layer import rules, commands, mutants |
| Derivation | `logic/rego/derive.rego` | Laws × elements → obligations, requirement graph, required tests, write scope |
| Judgement | `logic/rego/decide.rego` | Facts → PASS / FAIL / ERROR / UNKNOWN, then BLOCKED through the requirement graph |
| Work | `logic/rego/work.rego` | Next feature (map order over the DAG, WIP = 1), stuck/done, and whether an agent may stop |
| Actions | `logic/rego/actions.rego` | Allow or deny every agent tool call (files, shell segments, redirects, tools) |
| Measurement | `src/lih/logic/{measure,probes,gate}.py` | Python collects facts and rejects invalid collection boundaries; Rego decides law verdicts |
| Orchestration | `src/lih/logic/{workspace,hooks,agent,drive,board}.py` | State machine, Copilot CLI hooks, agent CLI, unattended loop, board |

## Elements and laws

`model.elements()` turns the active map into typed elements, each with a signature digest:
- one `project` element (named after the map),
- `feature`, `entity`, `field`, `endpoint` and `scenario` elements.

Derived attributes come from the map, not from code:
- `isolated`
- `list_top`
- `guarded`
- `validates`
- `frozen_guarded`
- `creators`

A law applies to every element its selector matches, so a new endpoint automatically
receives `SERVES`, `AUTH-REQUIRED`, isolation, validation, frozen and guard-red obligations
where they apply. Nobody has to list them.

Laws require other obligations (`requires`), e.g. every behavioural law requires `BOOTS`,
`SURFACE` and `TESTS-PASS`. A non-PASS prerequisite turns a passing dependent into BLOCKED,
and unmeasurable dependents (service did not start) into BLOCKED as well. The agent
therefore sees root causes first.

The platform laws are:
- **Project-level:** `SUBJECT` (kernel byte-exact), `SCOPE`, `LAYERS`, `BOOTS`, `SURFACE`, `TESTS-INVENTORY`, `TESTS-NO-SKIP`, `TESTS-PASS`, `TESTS-RED`.
- **Entity:** `PERSISTENCE`.
- **Endpoint:** `AUTH-REQUIRED`, `SERVES`, `OWNER-ISOLATION`, `LIST-ISOLATION`, `VALIDATION`, `TRANSITION-GUARD`, `FROZEN`, `GUARD-RED`.
- **Scenario:** `SCENARIO` (map-declared multi-step behaviour) and `GUARD-RED` for isolation scenarios.

Two laws make tests and isolation trustworthy:

- **TESTS-RED**: the profile's guard-off mutant flips the engine-owned ownership guard. Every required isolation test must then *fail*. A test that stays green proves nothing and is rejected.
- **GUARD-RED**: the same mutant is probed over HTTP and isolation must visibly break. Isolation implemented outside the sanctioned guard (hand-rolled `owner == user` checks) therefore fails, because the engine could not switch it off.

## Scope and incremental work

Each claim derives scope from the map change:
- the elements whose signature changed against the accepted baseline,
- their owners and `extends` targets,
- `tests/test_*.py`.

For example, adding `due-dates` puts the task features in scope (new field on `task`), and `archive` puts 13 features in scope (frozen rules on everything under a project). All obligations of all accepted features are re-judged on every submit, so regressions cannot be accepted.

## Lifecycle

```
lih workspace init  → seal map+laws+profile+rego+engine digests (pin), scaffold candidate, git baseline 0
./lih next          → work.rego picks the feature; kernel + app/generated/model.py rewritten; package printed
(agent implements)  → every tool call passes hooks → actions.rego (scope, kernel, shell allowlist)
./lih verify        → snapshot → derive → measure → decide; report root failures; nothing changes
./lih submit        → same judgement; ACCEPTED commits + new baseline; REJECTED costs an attempt
                       max attempts → ESCALATED: archived, candidate reset to the last baseline
agentStop hook      → a session may not end while its feature is unaccepted (capped per session)
lih drive           → loop: claim, one `copilot -p` session, engine submit if needed, budgets, log
```

## Commands

```bash
./lih map check maps/taskboard.json                    # lint the map (refuses inconsistent maps)
./lih map obligations maps/taskboard.json --feature archive
./lih workspace init --map maps/taskboard.json --candidate pilot/taskboard --state build/pilot/taskboard
./lih drive --state build/pilot/taskboard [--model M] [--sessions-per-feature 3] [--max-features N]
./lih workspace status --state build/pilot/taskboard
./lih board --state build/pilot/taskboard               # build/pilot/taskboard/board.html (history only)
./lih workspace reseal --state build/pilot/taskboard    # human approval act after engine/map edits
```

Inside the candidate, the agent uses `./lih next|verify|submit|explain <ID>|status|scope|guide|test`.

## State on disk

The candidate (`pilot/taskboard/`) is its own git repository, with one commit per accepted feature. The state directory (`build/pilot/taskboard/`) holds:
- `workspace.json`, `state.json`
- `authority/` (sealed, pinned)
- `baselines/NNN/`
- `runs/<stamp>-<feature>-<kind>/`: snapshot, `work.json`, `facts.json`, `decision.json`, test reports, service logs
- Each new run records `sources.json`; a collection-boundary error can leave diagnostic artifacts without a `decision.json`. Absence is never acceptance.
- `sessions/<feature>-<n>/`: prompt, output, Copilot logs, usage
- `escalations/`
- `events.jsonl`, `actions.jsonl`, `drive.log`, `board.html`

## Evidence that the engine discriminates

`tests/test_logic_gate.py` runs the real gate on the `projects-core` reference implementation (`tests/fixtures/taskboard/projects_core`). It requires ACCEPTED (21/21 PASS), then 17 single-defect variants that must each be rejected with the named obligation FAILing:

| Defect | Caught by |
|---|---|
| no owner guard | `OWNER-ISOLATION`, `TESTS-PASS` |
| hand-rolled guard / list filter | `GUARD-RED`, `TESTS-RED` |
| unfiltered list | `LIST-ISOLATION` |
| no validation | `VALIDATION` |
| wrong status code | `SERVES` |
| in-memory store | `PERSISTENCE` |
| missing route | `SURFACE` |
| undeclared endpoint (crash at boot) | `BOOTS` |
| SQL in service, `import os`, test importing the guard | `LAYERS` |
| missing / skipped / vacuous isolation test | `TESTS-INVENTORY` / `TESTS-NO-SKIP` / `TESTS-RED` |
| kernel edit | `SUBJECT` |
| file outside the feature scope | `SCOPE` |

`tests/test_logic_engine.py` covers:
- map lint refusals,
- derivation and scope,
- work order and stop control,
- 28 action-authorization cases through the real hook,
- source symlink refusal and changes during snapshot creation.

`tests/test_logic_gate.py` also checks source mutation during collection, successful
submission of an unchanged candidate, and durable rejection when candidate files change
or a source symlink appears after judgement.

`logic/rego/work_test.rego` covers work selection.

## Pilot: 17 features built unattended (2026-10-29)

`./lih drive --state build/pilot/taskboard --sessions-per-feature 3` built the whole
taskboard map (`pilot/taskboard`) with Copilot CLI and no human input.

| Measure | Result |
|---|---|
| Features accepted | **17/17**, each in its **first** session, none escalated |
| Wall time | 67 min (sessions 78–571 s; `archive` was the longest) |
| Cost | about 690 AI credits in total (24–100 per feature) |
| Final judgement | 186/186 obligations PASS across all 19 laws, 137 agent-written tests |
| Engine catches mid-session | 2 `LAYERS` FAILs in `verify` (a service imported `app.generated.model`); the agent fixed both before submitting |
| Tool calls | 442 authorized, 19 denied: 16 shell `for … do` loops (the denial now explains the alternative), 3 `mkdir` of the feature directory (since fixed with `creates_scope_directory`) |

The evidence is behavioural, not self-reported:
- `TRANSITION-GUARD` drives every illegal source state over HTTP and gets `409 invalid_transition`, with the state unchanged.
- `FROZEN` (14 obligations across earlier features) does three things: it archives the project, sees the write refused with `409 frozen`, verifies nothing changed, then restores and sees the same call succeed.
- `PERSISTENCE` reads back after a restart.
- Earlier tests that broke when `due-dates` added a field were updated by the agent within the `extends` scope.

Scaling finding:
- The gate re-runs the whole regression suite twice (real, then guard-off mutant). Its time grew from 9 s to 161 s per submit.
- The cause was the scaffold test client: `serve_forever()` used its default 0.5 s poll, so every test's `shutdown()` waited.
- With `poll_interval=0.01` the same 137 tests take 6 s instead of 77 s, so the 17-feature gate takes about 20 s.
- The pilot keeps its sealed old kernel. New workspaces get the fix.

## Trust boundary (honest)

- The hooks bind Copilot CLI tool calls. An agent with the same OS user can still affect the machine through code that pytest executes (tests are agent-written). Production use needs the judge on a trusted runner outside the agent's permissions, as in v1.
- Hook timeouts fail open (a Copilot CLI property); crashes and non-zero exits fail closed.
- Reads are allowed anywhere. The shell allowlist is best effort (quote-aware parsing; substitutions, subshells, heredocs, `sed -i`, interpreters and write commands outside the scope are denied).
- SQL detection in `LAYERS` is a heuristic over string literals.
- Any engine edit invalidates the pin of existing workspaces. That is intentional; `lih workspace reseal` is an explicit approval act.
- Only the `python-stdlib` profile and the `platform` law library exist. Other stacks need a profile (kernel, guard mutant, commands) and possibly new measures.

## Next implementation priorities

1. **Trusted execution and promotion:** protected authority/runtime, isolated candidate
   processes, pinned execution environment and exact-revision/artifact promotion. Local
   hooks are feedback, not the production enforcement boundary.
2. **Portable observer contracts:** a second profile (for example Kotlin/Spring), with
   shared positive and negative conformance cases. Portability is an acceptance contract,
   not a claim that architecture constraints translate unchanged.
3. **Independent contract validation:** a map authored by another team, missing-rule and
   over-restriction exercises, and explicit coverage of capabilities as well as prohibitions.
4. **Scale with preserved evidence:** measure larger maps before introducing incremental
   verification. Any future cache must bind authority, source, dependencies and environment;
   changed inputs invalidate it. The current gate reruns the complete active obligation set.
