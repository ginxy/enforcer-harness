# Step determinism: a log-driven enforcer

The longer a session runs, the less its next consequential action should depend on the
agent remembering the procedure. After a restart, the next worker should not have to
interpret a transcript to decide whether to test, retry or finish. Store that decision
in the harness instead.

LiH laws answer **what must be true**. The enforcer answers **given this state and
event, which job is permitted next?** This is the *condensation layer*: a small table
turns a reviewed procedure into executable transitions. It does not translate prose
into code automatically, and it does not duplicate the acceptance laws in a second
judge. The session can take as many internal steps as it needs to produce a candidate.

## One experiment: completion signal to verified receipt

From the checkout after the normal setup, use a **new output directory**:

```bash
./lih enforcer demo --output build/enforcer-step-demo
```

Both agents' example event streams assert `finished`, `tested` and `all_green`.
One candidate is intact; the other deliberately lacks the ownership check.
Each run receives a partial event, a complete event, a duplicate and another tick.
The controller invokes the real **v1** gate on the portable direct-chat contract:

| Candidate | Partial line | Complete line and verify job | Duplicate and next tick |
|---|---|---|---|
| Intact | BUILDING, no job | RECEIPT_PENDING | DONE, one local receipt |
| Defective, same green claim | BUILDING, no job | BLOCKED | Still BLOCKED, no receipt |

Inspect `experiment.json` in the output directory for the trace. Each variant contains
`agent.jsonl`, `state/controller.sqlite3` (consumed events, transitions, jobs and
attempt counts) and `state/evidence/` (fresh gate artifacts). Only the accepted
example ends with a matching `state/receipt.json`. A receipt records an observed
local result; it is not permission to merge or deploy.

## The step contract

| Current state | Event | Source | Next state | Job scheduled |
|---|---|---|---|---|
| BUILDING | `implementation.finished` | Agent event stream | VERIFY_PENDING | `verify` |
| VERIFY_PENDING | `verification.passed` | Gate worker | RECEIPT_PENDING | `receipt` |
| VERIFY_PENDING | `verification.blocked` | Gate worker | BLOCKED | None |
| VERIFY_PENDING | `verification.error` | Controller | ERROR | None |
| RECEIPT_PENDING | `receipt.recorded` | Receipt worker | DONE | None |
| RECEIPT_PENDING | `receipt.error` | Controller | ERROR | None |

The transition table in `src/lih/enforcer.py` is a pure lookup. For fixed state and
event it returns the same next state and job kind; the job ID is derived from run ID,
authority digest, candidate digest and kind. **The clock wakes the controller; it
does not decide the transition.** Verification runs outside the lookup. If observed
facts differ, the worker emits a different event and the path can legitimately differ.

The agent writes a dedicated append-only JSONL stream, not a free-text transcript.
One newline terminates one record. The reviewed
`schemas/enforcer-event.schema.json` specifies the admissible completion claim.
`init` supplies a valid one-line template, including the actual run and digests.
Only `implementation.finished` is accepted from that channel. There is no event field
for a command, callback or evidence path. A producer saying "all green" requests
work; only the gate worker can report a verification outcome.

## Driving ticks from an existing scheduler

Use one state directory per candidate revision, initialized **after the proposed
source is identified**. `PIN` must identify a reviewed authority that includes the
event schema. Below, `STATE`, `EVENTS`, `AUTHORITY`, `PIN` and `CANDIDATE` are paths
or values supplied by the operator; `EVENTS` is a dedicated log, initially empty.

```bash
./lih enforcer init --authority "$AUTHORITY" --pin "$PIN" --candidate "$CANDIDATE" \
  --run-id review-001 --state "$STATE"
touch "$EVENTS"
# In the demo, stand in for the agent at its completion checkpoint:
cat "$STATE/completion.example.jsonl" >> "$EVENTS"
# Invoke once per scheduled poll. No background service needs to stay alive.
./lih enforcer tick --state "$STATE" --events "$EVENTS"
```

A tick checks the bound inputs, consumes complete new records, and executes **at most
one pending job**. `phase` in its JSON output is the operational signal: schedule
another tick for BUILDING or a pending phase, stop on DONE, and route BLOCKED or
ERROR for investigation. Exit `0` from **tick** means DONE, `1` means pending *or*
policy-blocked (distinguish by `phase`), and `2` means error/refusal. A boundary
refusal, such as a rewritten log or changed candidate, may produce a diagnostic
instead of JSON and does not advance state. `demo` exits `0` when both expected
outcomes occur, including the refusal. No scheduler is installed by these commands.

## What survives a restart, and what does not

- **Input:** a cursor and hash bind the consumed prefix. An unfinished final line
  waits. An identical event ID and payload is a no-op; an illegal transition,
  conflicting ID, malformed complete record or modified consumed prefix is refused.
  The new complete batch is ingested transactionally, so a malformed second record
  cannot dispatch a job from a valid first record in that batch.
- **Dispatch:** the state transition and its pending job are committed in the same
  SQLite transaction. One local process lock covers a tick. If a worker dies before
  committing its result, the next tick finds the same logical job. Verification can
  physically run again and produce new evidence. Interrupted attempts are bounded;
  exhaustion is an error, not permission to advance.
- **Effect:** before recording a receipt, the controller rechecks source identity and
  checks the recorded gate decision's digest. The receipt is written by rename; a
  retry recognizes matching content rather than writing another receipt. Consumers
  must not infer DONE from an orphaned file alone. This is not distributed exactly-once
  execution. A remote or irreversible action needs a destination-side idempotency
  key, conditional revision check and reconciliation after ambiguous responses.

## How to extend it

Start with one checkpoint where delays or missed handoffs matter. Define the event
grammar, its allowed producer, the prerequisite evidence, the one allowed effect,
and what to do if the outcome is unknown. Exercise a successful trace, a false claim,
a duplicate and a worker interruption before adding a second checkpoint. For example,
a future v2 adapter could consume a feature-ready event and request `verify`; only
the trusted workspace submission path may create an accepted baseline. A release
adapter would additionally need independent, current approval for the exact artifact.

The prototype has **one run, one candidate digest, two local job kinds**, a 1 MB log
limit and no log rotation or hosted scheduler. It is not integrated into `lih drive`.
Tests and the controller share the local OS identity; digests identify inputs but do
not authenticate writers. Production needs protected controller state, authenticated
channels, an isolated runner, protected authority and revision-bound external effects.
Unchanged rules and history give repeatable *step selection*, not identical observations,
event arrival times, costs, or a guarantee that a session will finish.
