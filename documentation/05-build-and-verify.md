# Build and verify

`src/eh/build_run.py` is the sealed-copy path. It turns model output into a candidate copy and then into a LiH verdict. The Task page does not call it. A task edits the project directory under the turn policy in [21-live-turns.md](21-live-turns.md), and LiH runs afterwards only when sealed rules are attached. Plan mode and draft mode on the task desk never call `build_run`.

## Inputs

```text
build(output, authority, pin, source, lane, worker, task, invoke, progress=None, startup=None)
```

| Argument | Meaning |
|---|---|
| `output` | Directory that will contain `build-<12 hex>/`. The cockpit uses `<workspace>/builds`. |
| `authority` | Sealed LiH authority directory. |
| `pin` | Expected manifest SHA-256. `load_authority` refuses a mismatch. |
| `source` | Candidate tree to copy. For the example button, this is the demo variant's `candidate` folder. |
| `lane` | Planner key in `LANES`. |
| `worker` | Worker key in `WORKERS`. |
| `task` | Operator text, already stripped, 1 to 6000 characters. |
| `invoke` | `task_desk.invoke`. Tests can pass a stub. |
| `startup` | Lines from the last accepted memory injection for this run, or empty. |

`load_authority` returns the project and the confirmed pin. Declared files are `project.bindings["candidate_files"]`. The sum of their sizes must be at most 18000 bytes. Larger trees raise "This build runner supports up to 18 KB of declared source per task." `lean-ctx` must resolve or the build refuses before copying.

The run id is `build-` plus 12 hex characters from `uuid4`. The directory is created with `mkdir(parents=True)` and is not emptied if a collision happened; the id is long enough that a collision is the operator's problem only in theory.

## Stages

`build.json` is rewritten at each stage. `progress(name)` updates the cockpit's `active.stage`.

1. **Reading candidate.** `copy_candidate` copies only declared files into `<build>/candidate`. The MCP entry is constructed with `bound_readers`: `contract` calls `lih.project.context(project, None)`, and `lean-ctx` calls `memory.recall` on each declared file via `safe_path` (rejects absolute paths and `..` escapes). `run_pipeline("build.context")` must succeed. The result is a two-element list: law text, then a dict of path to file text.
2. **Planning.** Startup lines pass `memory.inject` with budget 2800. Overflow raises and the build stops. The planner prompt is the task, the startup text, the contract text, and the source JSON. The instruction is to plan the smallest change using only the supplied source. `invoke` runs in a new temporary directory.
3. **Handoff.** A packet is built and checked before the worker starts:

```text
phase:          BUILDING
obligations:    every rule id in the contract
evidence_path:  <build>/plan.txt
next_job:       implement
digest:         the confirmed pin
```

`accept_handoff` requires all five fields non-empty. Failure raises "Worker handoff incomplete" and does not call the worker. The packet is written to `handoff.json`.

4. **Implementing.** The worker prompt contains the handoff JSON, the same instructions, and the plan. It asks for only a JSON array. Each item has `path`, `old`, and `new`. `old` must occur exactly once in the original source. `[]` means no edits. The prompt says not to use tools. The working directory is another temporary directory.
5. **Applying edits.** The answer is stripped of a leading ` ```json ` or ` ``` ` fence and a trailing fence, then `json.loads`. `apply_edits` validates the entire list before any write.
6. **Verifying.** LiH `enforcer.init` creates `<build>/state` outside the candidate, binds run id, authority pin, and candidate digest, and writes `completion.example.jsonl`. `ticker.open_run` creates `eh.sqlite3` in that same state directory and, because `controller.sqlite3` already exists and the run ids match, records the candidate and authority digests in `subject`.
7. **Agent line.** The harness writes one line to `agent.jsonl`: `enforcer.completion(config)`. That object claims `finished`, `tested`, and `all_green` are true. Those booleans are the schema of a verification request. They are not a gate result. The schema forbids any other event type on this channel.
8. **First LiH tick.** Ingests the line, moves BUILDING to VERIFY_PENDING, runs the `verify` job, which calls `collect_and_gate`. On allow, phase becomes RECEIPT_PENDING and a receipt job is pending. On block, phase becomes BLOCKED and no receipt job exists.
9. **Second LiH tick,** only when the phase is `RECEIPT_PENDING`. The log is unchanged, so ingest is a no-op. The pending receipt job runs. Phase becomes DONE and `receipt.json` appears. A second tick is not used to "retry until green".
10. **Job-life tick,** only when the verify job's result has a `decision` path. `life.jsonl` gets one event: `{id: evidence, type: claim, claim: done, path: <decision file>}`. `ticker.tick` moves life from ENDED to READING if that path is a file. It stops there. The build does not emit `advance` events, so life does not reach READ, STAMPED, MERGED, or CLOSED.
11. **Hold path.** When the LiH phase is not DONE, `consultant.consult({"catalog": "stuck", "matched": False}, {}, {})` runs. With `matched` false the function returns `draft-stop` before it looks at scores. If the Qwen weights file exists, `model_pass.distribution` measures the stuck catalog. A readout failure is stored as `cpu_error` and does not change the phase. There is no second implementation pass.

The stage name is then set to the LiH phase (`DONE`, `BLOCKED`, `ERROR`, …) and the record is returned.

Any exception sets stage to `Interrupted`, stores `error`, and raises `ValueError` naming the stage that failed and the build directory. Earlier files (plan, partial candidate, `build.json`) remain for inspection.

## Edit grammar

`apply_edits(candidate, files, edits)`:

- `edits` must be a list of length at most 40.
- Each item's key set must be exactly `path`, `old`, `new`.
- `path` must be a member of the declared file list.
- `old` must be a non-empty string. `new` must be a string.
- Within a file, edits apply to a working copy in order. Each `old` must occur once in that working copy.
- After the whole list succeeds, files are written. A failure on edit N leaves the candidate untouched.

The test `test_worker_edits_are_bound_and_validated_before_writing` checks that a sibling edit aimed at `../outside.py` fails the whole batch and does not flip `False` to `True`.

`safe_path` in LiH resolves the path under the candidate root and rejects escapes. That is a second fence behind the declared-file check.

## What the worker is not allowed to be

`invoke` never points the worker at the candidate directory. Flags by CLI:

| CLI | Flags |
|---|---|
| `agy` | `--model <model> --mode plan --sandbox --print-timeout 240s --output-format json -p <prompt>` |
| `grok` | `--model <model> --permission-mode plan --no-subagents -p <prompt>` |
| `claude` | `--model <model> --permission-mode plan --strict-mcp-config --tools Read,Grep,Glob --no-session-persistence -p <prompt>` |
| `codex` | `exec --model <model> --sandbox read-only --ephemeral --skip-git-repo-check --output-last-message <file> -` with the prompt on stdin |

Timeout is 300 seconds. Non-zero exit becomes a `ValueError` carrying the last three lines of stderr or stdout, capped at 700 characters. `agy` must return JSON whose `status` is `SUCCESS`; the harness keeps `response`. `codex` is read back from the last-message file. An empty answer is an error.

These flags are the vendor's plan or read-only modes. They are not a harness-written OS filter on `git push`. The worker's useful output is stdout (or the Codex last-message file), which has to parse as the edit list. A worker that chats in prose fails at `json.loads` and the candidate copy is left unchanged.

Planner and worker may be different models. `neon` is `gemini-pro-orchestrator-neon`. `neon-worker` is `gemini-4-neon-high`. The same provider can appear twice. The build record stores both ids.

## Verification is not a second prompt

`enforcer.verify` calls `collect_and_gate` with `require_pin=True`. That:

- Reloads the authority by pin.
- Refuses an authority directory inside the candidate.
- Hashes the declared candidate files.
- Writes `subject.json`, `environment.json` (Python version, platform, OPA digest, collector version `lih/0.1.0`).
- Copies the candidate to a temp snapshot and checks the copy's digest.
- Runs the bound observers (HTTP conformance against Python and Node, pytest, red-proof mutation, workflow replay).
- Evaluates OPA `data.lih.decision` with a reduced capability set.
- Rejects a decision whose rule ids, statuses, or `allow` flag do not match the contract.

After the gate returns, `check_context` hashes the candidate again. The decision's candidate digest and authority digest must equal the run config. `allow` must be a bool. The result stored on the job is the decision path, its SHA-256, and `allow`.

The receipt worker re-reads that file. The hash must still match and `allow` must still be true. The receipt body is:

```text
kind:                local-experiment-receipt
job_id:              sha256 of [run_id, authority_sha256, candidate_sha256, "receipt"]
run_id, authority_sha256, candidate_sha256, decision_sha256
```

It is written to `receipt.tmp.json` and renamed to `receipt.json`. A retry with the same bytes is accepted. Different bytes are a contract error.

## Record the operator sees

`build.json` and the returned dict include:

| Field | When |
|---|---|
| `id`, `directory`, `planner`, `worker`, `task`, `pin` | Always, once the directory exists |
| `stage` | Last stage name |
| `pipeline` | `build.context` after the pipeline succeeds |
| `phase` | LiH phase after ticks |
| `jobs` | LiH job rows, including the verify result |
| `job_life` | Life phase after the single claim tick, when a decision path existed |
| `recovery` | `{option: draft-stop, ...}` when phase is not DONE |
| `cpu` or `cpu_error` | Optional local-model measurement on the hold path |
| `error` | Only after an exception, inside the file, before the exception propagates |

The cockpit turns a DONE or BLOCKED record into a task answer:

```text
<phase> · <worker model id>
Candidate, plan, job results and evidence: <directory>
```

`ehar build` prints the JSON and exits 0 only for DONE.

## The repair that was run

`WORK.md` records one live pilot, not a unit test. The Neon planner and a separate Neon worker ran on an isolated copy of false-green. The worker restored the Python owner flag. LiH measured all 13 chat obligations as PASS and wrote a receipt for `build-849d4b5640c9` under `%LOCALAPPDATA%\EnforcerHarness\pilot-workspace\builds\build-849d4b5640c9`. The original false-green example stayed BLOCKED. That pilot is a bounded repair of the chat example. It is not S11 and it does not merge a map feature unattended.

## What a blocked build leaves behind

The candidate copy with the worker's edits, the plan, the edits JSON, the handoff, `agent.jsonl`, the LiH state database, the evidence run directory, and no `receipt.json`. Job-life may still be READING if the decision file exists, because the claim checks for a file, not for `allow`. The LiH phase is the verdict. The life phase is only "a file was named". Merging is not reachable from this runner, because nothing writes the `advance` events that would move past READING, and a red main is not part of this log.

## Local code execution

Observers start the candidate's Python and Node servers and run pytest as the same Windows user that launched the cockpit. `README.md` says to use a trusted project or an isolated account. The 18 KB limit and the declared-file copy reduce how much code is in the snapshot. They are not a sandbox around the observer processes.
