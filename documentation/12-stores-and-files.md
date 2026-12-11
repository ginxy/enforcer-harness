# Stores and files

State is files under the workspace, the demo, and each build directory. Project memory is a local OpenSearch node on `127.0.0.1`. It is not a remote service. `EH_MEMDB=0` leaves it unstarted.

## Locations

| Path | Who creates it | What it is |
|---|---|---|
| `%LOCALAPPDATA%\EnforcerHarness\cockpit` | First `ehar`, unless `--workspace` or `EHAR_WORKSPACE` | Default operator workspace. |
| `<workspace>\demo` | `lih.enforcer.demo` when missing | `authority/`, `intact/`, `false-green/`, `experiment.json`. |
| `<workspace>\operator.sqlite3` | `Drafts` and `Runs` | Versions, drafts, decisions, activity, policy, map pin, and the project tables (`project_runs`, `project_messages`, `project_rounds`, `project_turns`, `project_sessions`, `project_events`, `project_agents`). |
| `<workspace>\memory.sqlite3` | `memory.Keeper` | Standing notes and their classes. |
| `<workspace>\snapshots\.git` | `Snapshot` | File record used to undo a turn. The project's own git directory is never this store. |
| `<workspace>\project-jobs\<task>\` | `project_job` | `Task-<id>.md`, and `session-<lane>/` with `policy.json`, `grants.jsonl`, and `undone/`. |
| `<workspace>\enforcer-project.json` | `bind_folder` | Binds this workspace to a project directory and a demo. Format `enforcer-project-v1`. |
| `%LOCALAPPDATA%\EnforcerHarness\memdb` | `memdb` | OpenSearch data and logs for project memory. HTTP on `127.0.0.1:9210` unless `EH_MEMDB_URL` is set. |
| `<workspace>\map-<uuid>\` | First `Drafts` init | Sealed copy of `maps/taskboard.json` and the logic assets the sealer copies. |
| `<workspace>\versions\<uuid>\` | A sealed tightening | New chat authority. The versions table points at it. |
| `<workspace>\builds\build-<12 hex>\` | `build()` | One attempt. Not deleted on failure. |
| `<workspace>\launcher.log` | `ehar.py` when it spawns the server | Cockpit stdout and stderr. |
| `%LOCALAPPDATA%\EnforcerHarness\bin\ehar.exe` | `install.ps1` | User-level launcher. |
| `%USERPROFILE%\.cache\eh\` | `model_pass.ensure_weights`, or a manual llama.cpp drop | Weights and `llama-b12977` when not using `runtime/`. |
| `%USERPROFILE%\.grok\long-running-background-tasks\eh-board.offset` | `board_watch.py` | Development lane cursor. Not read by `ehar`. |

The pilot note in `WORK.md` used `%LOCALAPPDATA%\EnforcerHarness\pilot-workspace`, a separate workspace from the default cockpit store.

## Demo layout

```text
demo/
  experiment.json
  authority/                 sealed chat project (manifest.json is the pin)
  intact/
    candidate/               copy of examples/chat
    state/
      controller.sqlite3
      controller.lock
      completion.example.jsonl
      receipt.json           present only for intact
      evidence/run-<id>/
        decision.json
        input.json
        subject.json
        environment.json
        observations and artifacts
    agent.jsonl
  false-green/
    candidate/               same tree with ENFORCE_OWNER = False in python/server.py
    state/                   no receipt.json
    agent.jsonl
```

`Operator` binds a run name to `demo/<name>/state/evidence/run-*/decision.json`'s parent. The candidate used for an example build is `demo/<name>/candidate`.

## Build layout

```text
builds/build-<id>/
  build.json                 rewritten each stage
  plan.txt
  handoff.json
  edits.json
  agent.jsonl                one LiH completion request
  life.jsonl                 one job-life claim, if verify produced a decision path
  candidate/                 declared files only, after accepted edits
  state/
    controller.sqlite3       LiH
    controller.lock
    eh.sqlite3               job-life, with subject digests
    receipt.json             only after DONE
    evidence/run-<id>/       fresh gate output
```

`build.json` is the index. The HTTP session adds links only for files that exist inside this directory. Evidence hrefs are hashes. The server re-reads and re-hashes on every `GET /evidence/`. A file that changes after registration is refused.

## operator.sqlite3 activity identities

Two fingerprints are in use.

| Scope | Fingerprint of | Kinds |
|---|---|---|
| Run | `{run_id, authority_digest, candidate_digest, evidence_time}` | `memory`, `decision`, `mcp`, and the drafts' `identity` field |
| Project plus run | `[project path, that same identity object]` | `task` |

Switching the evidence-run dropdown changes which rows the pages show. Switching `--project` changes which task history `/session` returns. Drafts are filtered to the selected run identity, so a draft made on `intact` does not appear while `false-green` is selected.

## Digests the operator can confuse

| Digest | Computed from | Changes when |
|---|---|---|
| Authority pin / editing `base` | Sealed manifest of the latest `versions` row | A tightening is sealed |
| Run `authority_digest` | The manifest the gate loaded for that historical run | Never, for that run |
| Run `candidate_digest` | Declared files at measurement time | Never, for that run |
| LiH job id | `sha256(canonical([run_id, authority_sha256, candidate_sha256, kind]))` | Any of those four |
| Harness job id | `sha256("{run_id}\n{kind}")` | Run id or kind |
| Draft id | `sha256` of the canonical draft body | Any field in the body, including `before` |
| Evidence asset key | Fingerprint of `[path, sha256(file)]` | Path or bytes |
| Map pin | Sealed taskboard bundle | Not moved by current review code |

Canonical JSON for LiH is `sort_keys`, separators `(",", ":")`, `allow_nan=False`. Draft fingerprints use `sort_keys` and `allow_nan=False` with default spacing. They are not interchangeable hashes.

## Logs that are contracts

Both JSONL logs are append-only by rule, enforced by a prefix hash.

| Log | Writer in the build | Record |
|---|---|---|
| `agent.jsonl` | `build()` one line | LiH completion event. 1 MB cap. Schema-validated. |
| `life.jsonl` | `build()` one line when a decision file exists | `{id, type: claim, claim: done, path}` |

A partial last line (no newline) is not consumed. LiH reports `partial_line`. The harness ticker stops at the last newline and leaves `file_sha` equal to the full file only when it consumed through the end. Rewriting earlier bytes is a contract error on the next tick. The build does not retry a refused log. The operator has the directory.

## What is not stored

- API keys, OAuth tokens, or CLI session cookies. Those stay in the vendor CLIs and the OS credential store.
- Model weights inside git. They live in the user cache or in `runtime/models` inside a built ZIP.
- A transcript of the planner's tool calls. The harness stores the final stdout text in `plan.txt` and the task activity row.
- The worker's tool trace. Same reason. `edits.json` is the applied list, or it is absent if parsing failed before the write. On a parse failure the exception handler still writes `build.json` with `error` and stage `Interrupted`.
- Training rows. S6 wrote no artifact. S9 is pending.

## SQLite locking

LiH holds `controller.lock` for the whole tick, including the gate, which can take a long time because it runs servers and pytest. A second tick in that window fails fast. The harness ticker uses `BEGIN IMMEDIATE` on `eh.sqlite3` and does not take the LiH lock. Drafts use `BEGIN IMMEDIATE` with a 30 second SQLite timeout. The HTTP server is threaded, so two browser actions can queue on that lock. The task desk adds its own `threading.Lock` so two model calls do not run at once even though their database work is short compared to the CLI.

`open_run` reads `controller.sqlite3` with `mode=ro` before it creates `eh.sqlite3`. The build does this after `init` and before `tick`, so it does not race the gate.
