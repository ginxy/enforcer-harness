# Architecture

The screen you work in is the cockpit in `src/eh/ui`. Project is the live task. Enforcer is that task's gate plus older evidence. Logic, Configuration, Contract map, MCP, Memory, and Decision are the inspection tools in the header menu. The clickable tour is [html/index.html](html/index.html). Field-by-field prose is [20-gui-field-guide.md](20-gui-field-guide.md).

On a current `ehar` launch, Hermes is the agent that calls tools. The signed-in CLI (`agy`, `grok`, `claude`, or `codex`) is only the model behind a local adapter. A project turn edits the project folder directly, inside the plan's file list. The older copy-and-patch build (`ehar build`, 18 KB, JSON edits) is still there and is not what the Project page runs.

The product the operator starts is one local sidecar. Those CLIs do not own the rules. LiH, under `vendor/lih`, owns meaning and measurement. `src/eh` owns project runs, the job-life ticker, the teeth table, the MCP entry, memory policy, the consultant, drafts, and the task desk.

```text
user
  |
  +-- ehar.exe (C# launcher)
        |
        +-- python scripts/ehar.py
              |
              +-- python scripts/cockpit.py          loopback HTTP
              |     Operator   reads demo evidence, drafts, previews
              |     TaskDesk   plan / draft / build
              |
              +-- hermes -p ehar chat                optional
                    MCP server enforcer_harness
                    tools: inspect, propose, preview

TaskDesk.build
  |
  +-- MCP Entry.run_pipeline("build.context")
  |     contract.context  -> lih.project.context
  |     candidate.sources -> lean-ctx read of each declared file
  |
  +-- planner CLI (temp directory, plan/sandbox/read-only flags)
  +-- handoff packet (five required fields)
  +-- worker CLI  (temp directory; must return JSON edits, not write the candidate)
  +-- apply_edits on the copy
  +-- lih.enforcer.init + tick + maybe second tick
  +-- eh.ticker.open_run + one job-life tick when a decision file exists
  +-- if phase != DONE: consultant catalog "stuck" with matched=false
        and, when weights exist, one CPU letter distribution
```

## Packages and processes

| Piece | Path | Process |
|---|---|---|
| Launcher | `launcher/Program.cs`, installed as `%LOCALAPPDATA%\EnforcerHarness\bin\ehar.exe` | Starts the project Python with `scripts/ehar.py`. Quotes arguments the Windows way. |
| CLI | `scripts/ehar.py` | Terminal menu, cockpit lifecycle, Hermes profile, direct `build`. |
| HTTP cockpit | `scripts/cockpit.py` | One thread per request. Serves `src/eh/ui` and JSON. |
| Operator | `src/eh/cockpit_backend.py` | Binds a demo directory to actions: inspect, save, propose, preview, approve, memory, decision, mcp, feature. |
| Draft store | `src/eh/drafts.py` | SQLite proposals and sealed authority versions. |
| Task desk | `src/eh/task_desk.py` | Lane table, CLI invocation, plan/draft/build submit. |
| Build runner | `src/eh/build_run.py` | Copy, context pipeline, edits, LiH ticks, job-life tick. |
| LiH step enforcer | `vendor/lih/src/lih/enforcer.py` | The controller that runs the gate and writes the receipt. |
| Job-life ticker | `src/eh/ticker.py` | Second SQLite controller. Does not call the gate. |
| MCP entry | `src/eh/mcp_entry.py`, `scripts/eh_mcp.py` | One server. Advertises `call` and `run_pipeline`. |
| Hermes draft bridge | `scripts/ehar_drafts.py` | A second MCP server for the chat profile only: `inspect`, `propose`, `preview`. |
| Memory policy | `src/eh/memory.py` | Inject cap, handoff completeness, lean-ctx read. |
| Consultant | `src/eh/consultant.py` | Catalog selection. No free text. No PASS. |
| CPU readout | `src/eh/model_pass.py` | llama.cpp plus Qwen3-0.6B. |
| Teeth | `src/eh/teeth.py`, `src/eh/teeth.json` | Named programs. Empty cell is a gap. |
| UI | `src/eh/ui/` | Static HTML, CSS, JS. No CDN. No build step. |
| Hermes tab | `integrations/hermes/eh-cockpit/` | Dashboard plugin that links to `http://127.0.0.1:8765/`. |
| LiH | `vendor/lih` | Contract, Rego, observers, enforcer, v2 logic engine, examples. |

`src/eh/__init__.py` states the boundary in one line: laws stay in `vendor/lih`, and this package does not grant PASS.

## Who may write what

| Writer | May write | May not write |
|---|---|---|
| Planner CLI during a build | stdout text, captured as `plan.txt` | The candidate. Its working directory is a throwaway temp dir. The prompt says to use only the supplied source. |
| Planner CLI during "plan project work" | stdout text | The prompt says not to edit files or launch workers. The CLI is started with that vendor's plan or read-only flags. The harness does not apply a patch from this mode. |
| Worker CLI | stdout JSON | The candidate. The harness parses the JSON and applies edits itself. The prompt says not to use tools. |
| `apply_edits` | Declared candidate files, after every edit validates | Paths outside `candidate_files`, a second match, more than 40 edits, a missing `old`. Nothing is written until the whole list validates. |
| Agent event log | `implementation.finished` on the LiH channel | `verification.passed`, evidence paths, shell commands. The event schema has `additionalProperties: false` and a fixed `type`. |
| Gate worker | `verification.passed` or `verification.blocked`, plus evidence files under the state directory | The authority tree. Collection copies the candidate to a temp snapshot. |
| Receipt worker | `state/receipt.json` by rename, and only when the decision file still hashes to the recorded digest and `allow` is true | A second different receipt. A conflicting file is a contract error. |
| Draft tools | A row in `operator.sqlite3` | The sealed files of the historical demo. A new version is a new directory under `workspace/versions/` after a successful tightening seal. |
| Consultant | A Python dict with `option`, `acceptance: null` | The string PASS, anywhere in that dict. Tool calls. File writes. |

## Two clocks that do not decide

Both controllers are woken by a caller. Neither reads the wall clock to choose a transition.

- LiH `tick` is called by `enforcer.demo`, by `lih enforcer tick`, and by `eh.build_run.build`. A tick ingests newly completed JSONL lines and executes at most one pending job.
- Harness `ticker.tick` is called by the build runner (one tick), by draft preview simulations, and by tests. A tick commits at most one job-life job. A replay of the same prefix commits none.

`PROJECT.md` says an OS scheduler should wake the enforcer every five minutes, and an event should wake it immediately. No such scheduler is installed by `scripts/install.ps1` or by the cockpit. The build runner calls the ticks in-process before it returns. See [16-trust-and-limits.md](16-trust-and-limits.md).

## The demo the cockpit binds

On first launch, if `--demo` is omitted and `%LOCALAPPDATA%\EnforcerHarness\cockpit\demo` does not exist, `scripts/cockpit.py` calls `lih.enforcer.demo(demo)`. That function:

1. Seals `vendor/lih/project.json` (the portable chat contract plus `bindings/local.json`) into `demo/authority`.
2. Copies `vendor/lih/examples/chat` twice.
3. Leaves `intact` unchanged. Sets `false-green`'s Python `ENFORCE_OWNER = True` to `False` (exactly one occurrence required).
4. For each variant, writes a partial completion line, ticks, finishes the line, ticks through verify, appends a duplicate event, and ticks again.
5. Requires intact to end DONE with one receipt, false-green to end BLOCKED with no receipt, duplicate tick to be a no-op, and every job attempt count to be 1.

The operator then discovers runs by this glob:

```text
<demo>/*/state/evidence/run-*/decision.json
```

The run name is the variant directory (`intact`, `false-green`). Each run directory is the `run-*` folder that holds `decision.json`. A second decision for the same variant name is an error.

Historical evidence is checked on read. Every artifact SHA-256 in the decision must still match the file. The recorded gate input's contract and bindings must still match the authority loaded by the decision's authority digest. A mismatch raises before the page renders.

## Static fixture page versus live cockpit

`src/eh/cockpit_data.py` builds a single HTML file by inlining the LiH UI and a fixture payload. Tests use it to show the teeth gap and a refused weakening seal without a browser server. The operator cockpit is the other UI, `src/eh/ui`, served by `scripts/cockpit.py` and filled by `GET /api`.

## Development board versus product runtime

`scripts/board_watch.py` and `docs/board/` are how the building sessions woke the next review lane. A watcher prints one new `DONE` or `FAILED` line from `docs/board/inbox.log` and exits. That exit is the signal. The grok process exiting is not. The cursor lives at `%USERPROFILE%\.grok\long-running-background-tasks\eh-board.offset`. This watcher is not started by `ehar`.
