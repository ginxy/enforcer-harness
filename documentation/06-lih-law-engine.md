# Logic in Harness, as this tree uses it

`vendor/lih` is the unpacked `logic-in-harness-lih.zip`. The harness treats it as the law engine. `PROJECT.md` says not to change the gate so an agent can talk it into PASS, and not to redesign what that tree already fixed. Windows process stop and the file lock were ported in S2 (`vendor/lih/src/lih/process.py`, `enforcer.locked`). Meaning, policies, and the step table were not replaced.

LiH has two generations in one checkout. The harness build uses the v1 gate through the step enforcer. The cockpit's Contract map and feature selector also read the v2 taskboard map. `lih drive` (unattended Copilot sessions over that map) is present and not what `ehar build` calls.

## v1: judge one candidate

The portable project is `vendor/lih/project.json`:

```text
name:      LiH / portable chat isolation
contract:  contracts/chat.json
bindings:  bindings/local.json
```

Layer A, `contracts/chat.json`, is 13 mandatory rules. There is no score. `allow` is the conjunction.

| id | Category | Requires | Statement, compressed |
|---|---|---|---|
| `EVIDENCE-SUBJECT` | engineering | — | Observe the sealed candidate and contract. Reject a stale or changed subject. |
| `TEST-INVENTORY` | engineering | EVIDENCE-SUBJECT | Discover and run every approved required test. An empty suite is not green. |
| `TEST-NO-SKIPS` | engineering | TEST-INVENTORY | Required tests must not be skipped or aborted. |
| `TEST-GREEN` | engineering | TEST-NO-SKIPS | The real runner and every required test must pass. |
| `TEST-RED-PROOF` | engineering | EVIDENCE-SUBJECT | Removing ownership enforcement must fail the intended foreign-owner assertion, not setup. |
| `CHAT-OWNER` | product | EVIDENCE-SUBJECT | An authenticated owner can read their direct-chat messages. |
| `CHAT-FOREIGN` | product | EVIDENCE-SUBJECT | A non-owner receives public not-found, never transcript content. |
| `CHAT-MISSING` | product | EVIDENCE-SUBJECT | A missing chat receives public not-found. |
| `CHAT-NO-DISCLOSURE` | product | CHAT-FOREIGN, CHAT-MISSING | Foreign-owned and missing chats have the same public status and JSON body. |
| `CHAT-PERSISTENCE` | product | CHAT-OWNER | Reads reflect a committed change in the real store. |
| `CHAT-PORTABLE` | product | the five CHAT-* product rules above | Python and Node satisfy the same scenarios. |
| `FLOW-REVIEW` | workflow | EVIDENCE-SUBJECT | Merge only from Review after independent approval. Denied actions change nothing. |
| `FLOW-REVISION` | workflow | FLOW-REVIEW | An approval covers only its reviewed revision. |

Layer B, `bindings/local.json`, names the observers, the candidate file list, and the checks those facts must satisfy. Bindings can change when the stack changes. The product statements are not supposed to change just because the language did.

### Collection

`lih.engine.collect_and_gate`:

1. Load the authority. When `require_pin` is set, the pin is mandatory and the authority directory must sit outside the candidate.
2. Hash `candidate_files`. Write the manifest into the run as `subject.json`.
3. Copy those files to a temp directory and refuse if the copy hashes differently.
4. Run each observer in `lih.observers` / conformance helpers. The chat demo starts real Python and Node HTTP servers against SQLite, runs pytest, builds a mutant that drops the owner check, and replays approval traces. Child processes are stopped afterwards.
5. On Windows, `lih.process.stop` uses `taskkill /F /T /PID`. `spawn` uses `CREATE_NEW_PROCESS_GROUP` because `start_new_session` is not available. A command that exceeds its timeout raises, and `stop` still runs in `finally`.
6. Ask OPA for `data.lih.decision`.

OPA is the binary pinned in `vendor/lih/tools.json`. `engine.opa_path` requires `vendor/lih/.tools/opa.exe` (or `opa` on other systems) to exist and to match the asset SHA-256. S2 recorded OPA 1.21.4 windows-amd64. The file is local tooling. `WORK.md` says it is not committed. The Windows packager includes `.tools/opa.exe` when it builds the ZIP.

Capabilities passed to `opa eval` keep only the builtins LiH lists. Policies are every `policies/*.rego` except `*_test.rego`. Evaluation is `--strict-builtin-errors` with a 15 second timeout. The decision is rejected unless:

- there is exactly one result expression,
- `allow` is a bool,
- the rule id set equals the contract,
- every status is PASS, FAIL, UNKNOWN, or ERROR,
- `allow` is true exactly when every rule is PASS and `blocked_by` is empty.

A policy failure is a blocked decision (`allow: false`), not an exception. A malformed OPA result, a missing binary, or a changed snapshot is a contract error (exit 2 on the `lih` CLI).

### Commands the vendor README documents

From a LiH checkout, after setup:

```text
./lih check          structure only, not behavior
./lih context        small text for an agent, prerequisites included, character budget
./lih seal           immutable authority snapshot
./lih gate           fresh evidence, never a supplied JSON verdict
./lih report         offline HTML
./lih enforcer demo  intact DONE, false-green BLOCKED
```

`context --focus` does not shrink what `gate` checks. The harness build puts `lih.project.context(project, None)` into the worker prompt and still runs the full gate on the copy.

`seal` records a baseline. The vendor README says seal is not itself human approval. The harness adds a separate, narrower seal for a draft that only adds law prerequisites. That rule lives in `eh.consultant.auto_seal` and `eh.drafts.review`. It does not modify LiH.

## v2: derive obligations for a product map

v2 is the logic engine under `vendor/lih/src/lih/logic/` and `vendor/lih/logic/`. The harness uses it in three places:

- The cockpit feature view calls `gate.derive` and `feature_law_matrix`.
- Draft preview of a `feature` or `map-law` re-derives obligations, write globs, and required tests before and after the edit.
- The first open of a workspace seals `vendor/lih/maps/taskboard.json` into `<workspace>/map-<uuid>/` and stores that pin in `map_base`.

It does not use v2 to accept a build. `vendor/lih/docs/enforcer.md` says the step experiment uses the v1 gate and is not integrated into `lih drive`.

### What v2 decides, when it is used

| Rego | Question |
|---|---|
| `logic/rego/derive.rego` | Laws × map elements → obligations (`LAW@element`), requirement graph, required tests, write scope. |
| `logic/rego/decide.rego` | Facts → PASS / FAIL / ERROR / UNKNOWN, then BLOCKED through the requirement graph. |
| `logic/rego/work.rego` | Next feature in map order, one at a time. |
| `logic/rego/actions.rego` | Allow or deny an agent tool call. |

Laws live in `logic/laws/platform.json` (19 quantified laws in the engine doc). A law has a selector (`applies_to`), a collector (`measure`), a predicate, and `requires`. Adding an endpoint on the map adds SERVES, AUTH-REQUIRED, isolation, validation, and guard obligations without anyone listing them by hand. A non-PASS prerequisite turns a dependent PASS into BLOCKED.

Two laws exist so a green suite cannot be theater:

- **TESTS-RED.** A guard-off mutant must make every required isolation test fail. A test that stays green is rejected.
- **GUARD-RED.** The same mutant is probed over HTTP and isolation must visibly break. An ownership check written outside the sanctioned guard does not count, because the engine could not switch it off.

The chat contract's `TEST-RED-PROOF` is the v1 form of the same idea.

### Profiles and hooks

`profiles/python-stdlib/` is the language binding: layout, commands, mutants, scaffold. `logic/hooks.py` is the Copilot-style `pre_tool_use` / `agent_stop` / `session_start` path that asks `actions.rego` before a tool runs. That hook path is part of `lih drive`. The harness task desk does not install those hooks into `agy`, Claude, Codex, Grok, or Hermes. Hermes has its own `pre_tool_call` story, measured in S1 and then removed from the machine at the end of the spike. See [13-lanes-and-models.md](13-lanes-and-models.md).

## Determinism, stated narrowly

From `vendor/lih/docs/engine.md` and `docs/enforcer.md`, the guarantees this tree actually claims are:

| Same inputs | Same output |
|---|---|
| Sealed map, laws, profile, policies, feature state | Derived obligations and scope |
| Feature state | Next ready feature |
| Obligations plus normalized facts, pinned OPA | Verdicts |
| Phase plus event name | Next phase and job kind |
| Run id, authority digest, candidate digest, job kind | LiH job id |

Not guaranteed:

- Byte-identical generated code.
- Identical timings, pytest durations, or HTTP observation bytes across machines.
- That a session will finish.
- That a green claim is true.
- Protection from a writer who shares the OS account and edits OPA, the policy files, or the state database between checks.

The v2 gate also hashes sources before and after collection and refuses symlinks rather than skipping them. Those are before/after checks. They do not see a file that changes and changes back between the checks. The harness does not add an OS sandbox around observers.

## YORA

`./lih yora` imports a sibling cockpit's instructions and runs its hook checks on a private git snapshot. `vendor/lih/README.md` says an overall BLOCKED is expected until real observers are bound, and that a local script pass is not merge approval. The harness cockpit does not run this import. It is part of the vendor tree only.

## Java and Quint

`models/review.qnt` is an executable workflow model. `npm run model:verify` needs Java. `PROJECT.md` says Java and Quint stay optional. The Windows installer does not install Java. The chat demo and `ehar build` do not run Quint.
