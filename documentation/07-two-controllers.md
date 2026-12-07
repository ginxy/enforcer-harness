# Two controllers

A build has two SQLite databases in the same `state` directory. They answer different questions and they do not share a transaction.

| Database | Module | Question |
|---|---|---|
| `controller.sqlite3` | `lih.enforcer` | Did a fresh gate pass, and was a receipt written for this candidate digest? |
| `eh.sqlite3` | `eh.ticker` | Where is this run on the job-life train, and is the main line red? |

The LiH database is the one that can reach DONE. The harness database is the one that can refuse to enter READING, and the one that uncouples a red main before MERGED or CLOSED.

## LiH step machine

Table in `enforcer.TRANSITIONS`. The function `transition(phase, event)` is a pure lookup. Unknown pairs raise `ContractError`.

| Current | Event | Who may emit it | Next | Job |
|---|---|---|---|---|
| BUILDING | `implementation.finished` | Agent JSONL | VERIFY_PENDING | `verify` |
| VERIFY_PENDING | `verification.passed` | Gate worker | RECEIPT_PENDING | `receipt` |
| VERIFY_PENDING | `verification.blocked` | Gate worker | BLOCKED | none |
| VERIFY_PENDING | `verification.error` | Controller, after a worker failure or attempt exhaustion | ERROR | none |
| RECEIPT_PENDING | `receipt.recorded` | Receipt worker | DONE | none |
| RECEIPT_PENDING | `receipt.error` | Controller | ERROR | none |

There is no edge from BLOCKED or ERROR back to BUILDING. A corrected tree is a new `init` with a new candidate digest. The UI text says that.

### Agent event shape

`schemas/enforcer-event.schema.json` is sealed inside the authority. Required fields, no extras:

```text
version:            1
event_id:           1–100 chars, [A-Za-z0-9._-]
run_id:             same pattern
type:               implementation.finished
authority_sha256:   64 lowercase hex
candidate_sha256:   64 lowercase hex
claims:             finished, tested, all_green, each const true
```

`init` builds one valid example and writes it to `state/completion.example.jsonl`. The build runner writes that same object, canonical JSON, one line, to `agent.jsonl`. `ingest` checks run id, authority digest, and candidate digest against the controller config. Any other `type` is "The agent channel may only request verification." There is no field for a shell command, a callback, or an evidence path. A producer saying all green is asking for `verify`.

### Tick mechanics

`tick(state, log)`:

1. Takes an exclusive lock. On Windows that is `msvcrt.locking` of one byte in `controller.lock`. On other systems it is `fcntl.flock`. A busy lock raises "Another enforcer tick is active; retry later."
2. Reloads the config and re-hashes the candidate (`check_context`). A changed candidate refuses the tick. Start a new run.
3. Reads at most 1 MB plus one byte. Over that, "rotation is not implemented."
4. Checks the consumed prefix length and SHA-256. A shorter file or a different prefix is a refusal and does not advance.
5. Ingests only through the last newline. A partial trailing line waits (`partial_line: true` in the result).
6. The new complete batch commits in one SQLite transaction. A malformed second record rolls back a valid first record in that batch. Nothing is dispatched from a torn batch.
7. Duplicate event id with the same canonical payload is a no-op. The same id with different bytes is a contract error.
8. `execute_one` runs at most one pending job.

Job id is SHA-256 of the canonical JSON array `[run_id, authority_sha256, candidate_sha256, kind]`. Kind is unique in the jobs table. A second verify is the same id.

Attempts: the row's `attempts` increments before the worker runs. `MAX_ATTEMPTS` is 3. The check is `attempts >= 3` at the start of `execute_one`, so a job can be started three times. The fourth tick finds the budget exhausted and emits `verification.error` or `receipt.error` with "Interrupted-job attempt budget exhausted." Exhaustion is ERROR, not permission to skip the gate. S2's killed-worker test keeps one verify job id and stops at that cap.

The receipt effect rechecks the decision digest and `allow`. The file is renamed into place. Consumers are told not to treat an orphaned `receipt.json` as DONE. `controller_record` will not attach a receipt unless some job result equals that JSON.

### Demo sequence

For each of intact and false-green the demo:

1. Writes half of the completion line. Tick. Phase stays BUILDING, no jobs, because the line has no newline yet.
2. Writes the rest. Tick. Verify runs. Intact goes to RECEIPT_PENDING (the receipt job is pending, not done, after this single `execute_one`). The demo's `verified` snapshot is that mid-state. The following duplicate-and-final ticks continue.
3. Appends the same event again. Tick. Duplicate ingest, then the pending receipt job runs for the intact candidate.
4. Ticks once more. Must be identical to the previous result. Attempt counts must all be 1. Receipt file exists exactly when the expected phase is DONE.

False-green's verify emits `verification.blocked`. There is no receipt job. Later ticks stay BLOCKED.

The build runner is a shorter sequence: one complete line, one tick, and a second tick only if the phase is RECEIPT_PENDING. It does not append a duplicate.

### Exit codes of `lih enforcer tick`

| Phase | Process exit |
|---|---|
| DONE | 0 |
| ERROR | 2 |
| BUILDING, VERIFY_PENDING, RECEIPT_PENDING, BLOCKED | 1 |

A refusal (rewritten log, changed candidate) may print a diagnostic instead of JSON and does not advance. Exit handling of that path is the `ContractError` raised to the caller. The build runner wraps it as a failed stage.

## Harness job-life machine

`eh.ticker` is a second controller. It was added in S3. It does not import LiH and it does not run OPA.

Phases, in order: `ENDED`, `READING`, `READ`, `STAMPED`, `MERGED`, `CLOSED`.

`LIFE_NEXT` is the default edge. A draft of kind `transition` can preview a different map. The shipped table is one step forward from each phase except CLOSED, which has no next.

| Event `type` | Effect |
|---|---|
| `main` with `status: red` | Sets `main` to red and `uncoupled` to 1. Does not by itself change the life phase. Commits no job. |
| `claim` | From ENDED only, and only when `claim` is `done`, `fertig`, or `works` (trimmed, lowercased) and `path` is a non-empty string naming an existing file. Then life becomes READING and a READING job is inserted. Any miss is a consumed no-op, not an error. |
| `advance` | Moves to `LIFE_NEXT[current]` when that exists. Entering READING still requires `path` to be an existing file. If main is red and the next phase would be MERGED or CLOSED, the row is marked uncoupled and the phase does not change. No job is inserted in that case. |
| `step` | The handler accepts only `event: implementation.finished`. Any other name, including `verification.passed`, raises "The agent channel may only request verification." before the lookup. From BUILDING, `implementation.finished` sets `step_phase` to VERIFY_PENDING and inserts a job of kind `verify`. It does not run the gate. A second `implementation.finished` once the phase has left BUILDING raises `Illegal step transition`. `STEP_NEXT` does contain a `verification.passed` row, copied from the LiH shape, and the agent-channel check makes that row unreachable. |

`step_phase` starts at `BUILDING` and is independent of `life_phase`, which starts at `ENDED`. `main` starts as `green`. `uncoupled` starts 0.

### One job per tick, a replay commits none

The tick reads the whole log, checks the consumed prefix hash, and walks new lines until it inserts one job or runs out of complete lines. Lines that do not insert a job (blank, duplicate id, red main, a claim that fails the file check) are consumed and the walk continues, so several no-op events can be eaten before the one committing event. Once a job id is inserted, the walk stops. The rest of the file waits for the next tick.

The prefix hash covers exactly the bytes consumed, which may end in the middle of the file if a later line was not reached. `file_sha` is the hash of the entire file. If `file_sha` already matches and every complete line was consumed, the tick returns `committed: 0` immediately. If complete lines remain behind the last committed job, the next tick reads them even though the bytes did not change. A scheduled wake therefore always makes progress. Rewriting a consumed prefix, or truncating below `consumed`, raises "Previously consumed log prefix was changed or truncated."

Job id is SHA-256 of the UTF-8 string `"{run_id}\n{kind}"`. It does not include the authority digest. Insert uses `ON CONFLICT DO NOTHING`. A repeated kind does not create a second job and does not count as a commit, so the tick keeps scanning.

This id function is not the LiH job id. A harness job named `verify` is a row in `eh.sqlite3` meaning "verification was requested on the step track". It is not the row that runs pytest.

### Open and the subject binding

`open_run(directory, run_id)`:

- If `controller.sqlite3` exists, it reads LiH config read-only. The LiH `run_id` must equal this run id. The candidate and authority digests are stored in `subject`.
- If it does not exist, the directory is created with `exist_ok=False` (a leftover directory is an error) and `subject` stays empty.
- `eh.sqlite3` is created with `touch(exist_ok=False)`. A second open of the same directory fails.

Tables: `subject`, `controller` (single row, id must be 1), `events`, `jobs`.

The build calls `enforcer.init` first, so the binding is present. `controller_record` shows job-life in the UI only when `subject` matches the LiH digests and the life `run_id` matches. A standalone ticker directory still works for tests. It will not be joined onto a LiH decision.

### Fixtures the tests lock

From `tests/test_s3.py`:

- A `fertig` claim with a real file, plus an `advance` behind it, commits exactly one job. Life is READING. The second tick commits nothing and does not apply the advance.
- A red main, then a valid claim, then four advances, stops at STAMPED. `uncoupled` is true. MERGED and CLOSED never appear.
- `fertig` with no path, and `done` with a missing path, leave the phase ENDED and commit nothing.
- A step `implementation.finished` moves `step_phase` to VERIFY_PENDING while life stays ENDED, and inserts a `verify` job. A following step `verification.passed` raises ContractError.
- Empty teeth programs judge as gaps.

`tests/test_revision.py` also covers a bare advance and a late red. Those are the regression locks on this file.

## How the build uses both

Order inside `build()` after edits are on disk:

1. `enforcer.init` creates LiH state and the completion template.
2. `ticker.open_run` creates `eh.sqlite3` bound to that controller's digests.
3. Write `agent.jsonl` with the completion request.
4. `enforcer.tick`. Maybe a second `enforcer.tick` for the receipt.
5. If the verify result names a decision file, append a job-life `claim` and call `ticker.tick` once.

The life claim uses the decision file as `path` even when `allow` is false. READING means "a file was named and it exists". It does not mean the gate passed. The gate's opinion is `phase` on the LiH controller.

Nothing in the build writes `type: advance` or `type: main`. A successful repair therefore ends LiH DONE with a receipt, and job-life READING. That is the implemented split between "verified" and "merged". Merge is not a button on the build runner.

## Teeth versus the ticker

The red-main rule and the agent-cannot-pass rule are implemented in these two modules. Their teeth programs, `eh.teeth.red_main_stops` and `eh.teeth.agent_cannot_pass`, run the ticker in temporary state and report `pass` only while the refusal holds. Rules with no refusing program (`os-guard`, `one-orchestrator`, `secrets-stay-out`) keep an empty cell and show `gap`.

`eh.teeth.file_named` returns true when `row["path"]` is a string and `Path(path).is_file()`. The ticker does not call `judge` on the claim path. It inlines the same file check. `eh.teeth.claim_needs_file` checks that inlined behavior.
