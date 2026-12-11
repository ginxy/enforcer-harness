# Architecture

The screens you work in are the **Native Textual Terminal Cockpit** (`src/eh/tui/`), the **Direct Rich Inline Streaming CLI** (`src/eh/inline_cli.py`), and the synchronized **Browser Cockpit** (`src/eh/ui/`). All three talk to one loopback HTTP + SSE server (`scripts/cockpit.py`, `PROTOCOL = 13`). The interactive web documentation portal is [html/index.html](html/index.html), the visual architecture blueprint is [../harness-diagram.html](../harness-diagram.html), the terminal guide is [22-native-terminal-cockpit.md](22-native-terminal-cockpit.md), and a turn's mechanism is [21-live-turns.md](21-live-turns.md).

On a current v2 `ehar` launch, each planner and builder turn is a live session in `agy`, `grok`, `claude`, or `codex`. The CLI runs its own tools. The harness judges every tool request and undoes file changes outside the approved plan. **Hermes is no longer required or used** (`docs/decisions/003-native-textual-harness.md`). The sealed-copy build (`ehar build`, 18 KB of declared source, JSON edits applied by the harness) remains intact.

The product the operator starts is one local sidecar. Those CLIs do not own the rules. LiH, under `vendor/lih`, owns meaning and measurement. `src/eh` owns project runs, the turn policy, the snapshot, the diff/undone engine, the job-life ticker, the teeth table, the MCP entry, memory, the consultant, drafts, the native draft assistant, the Textual TUI, the Rich Inline CLI, and the task desk.

```text
user
  |
  +-- ehar.exe (C# launcher)
        |
        +-- python scripts/ehar.py
              |
              +-- python scripts/cockpit.py          127.0.0.1 (HTTP + SSE /events)
              |     browser UI: Task, Accounts, Under the hood, Help
              |     autopilot tick every 2 seconds
              |     project memory boot (unless EH_MEMDB=0)
              |
              +-- Native Textual Cockpit TUI (default)  GET /events · GET /diff · POST /project · POST /assist
              |     6 tabs · obsidian-iris + 10 themes (F6 / /theme) · @file · /autocomplete
              |
              +-- Direct Rich Inline CLI (--inline / plan / auto / goal / diff / status / ask)

Live project turn (Turn._orchestrate)
  |
  +-- snapshot of the project (git store under the workspace)
  +-- Policy saved beside the session
  +-- vendor CLI session: agy | grok | codex | claude
  +-- every tool request judged; agy and claude also run agent_hook.py
  +-- undo of files outside the approved list
  +-- harness runs the check command
  +-- LiH enforcer, when sealed rules are attached

Sealed-copy build (TaskDesk / ehar build)
  |
  +-- MCP Entry.run_pipeline("build.context")
  +-- planner and worker via task_desk.invoke, in a temp directory
  +-- apply_edits on the copy
  +-- lih.enforcer ticks, then one job-life tick when a decision file exists
```

## Packages and processes

| Piece | Path | Process |
|---|---|---|
| Launcher | `launcher/Program.cs`, installed as `%LOCALAPPDATA%\EnforcerHarness\bin\ehar.exe` | Starts the project Python with `scripts/ehar.py`. Quotes arguments the Windows way. |
| CLI | `scripts/ehar.py` | Cockpit lifecycle, Native Textual TUI, Inline Rich CLI, native `ask`, smart daemon retention, direct `build`. |
| HTTP + SSE cockpit | `scripts/cockpit.py` | Multi-threaded (`daemon_threads=True`). Serves `src/eh/ui`, JSON API, SSE `/events`, `/diff`, `/assist`, `/shutdown`. Drives autopilot and OpenSearch boot. |
| Native Terminal TUI | `src/eh/tui/` | Textual 8.2.8 6-tab cockpit (`app.py`, `themes.py`, `theme.tcss`, `state.py`, `client.py`, `modals.py`) with `obsidian-iris` + 10 themes. |
| Direct Inline CLI | `src/eh/inline_cli.py` | Rich 15.0.0 streaming scrollback REPL & one-shot verbs (`status`, `diff`, `accounts`, `login`, `plan`, `auto`, `goal`, `ask`, `stop-daemon`). |
| Live Diff & Undone | `src/eh/diff_view.py` | Working-tree diff categorized `in_scope` vs `unscoped` plus `undone/` reverted-edit inspection (`GET /diff`). |
| Native Draft Assistant | `src/eh/draft_assist.py` | Hermes-free operator draft assistant (`POST /assist` / `ehar ask`) calling subscription lanes directly. |
| Project runs | `src/eh/project_runs.py`, `scripts/project_job.py` | Task phases, commands, and one live turn. |
| Turn policy | `src/eh/policy.py`, `src/eh/agent_hook.py`, `src/eh/snapshot.py` | Judge tool requests, hook `agy` and `claude`, undo out-of-plan files. |
| Sessions | `src/eh/sessions.py`, `src/eh/accounts.py` | Vendor CLI sessions and sign-in probes. |
| Operator | `src/eh/cockpit_backend.py` | Binds a demo directory to actions: inspect, save, propose, preview, approve, memory, decision, mcp, feature. |
| Draft store | `src/eh/drafts.py` | SQLite proposals and sealed authority versions. The same database holds the project tables. |
| Task desk | `src/eh/task_desk.py` | Lane table, headless `invoke`, plan/draft/build submit. |
| Build runner | `src/eh/build_run.py` | Copy, context pipeline, edits, LiH ticks, job-life tick. |
| LiH step enforcer | `vendor/lih/src/lih/enforcer.py` | The controller that runs the gate and writes the receipt. |
| Job-life ticker | `src/eh/ticker.py` | Second SQLite controller. Does not call the gate. |
| MCP entry | `src/eh/mcp_entry.py`, `scripts/eh_mcp.py` | Single sealed MCP server. Advertises `call` and `run_pipeline`. |
| Memory policy | `src/eh/memory.py` | Inject cap (5 lines / 2800 chars), handoff completeness, lean-ctx read. |
| Consultant | `src/eh/consultant.py` | 11 catalogs. No free text. No PASS. |
| CPU readout | `src/eh/model_pass.py` | Warm `llama-server.exe` (`CONTEXT_SIZE = 16384`, `IDLE_SECONDS = 90`) plus `Qwen3-4B-Instruct-2507` (`Q4_K_M`, Apache-2.0). |
| Second-voice reviewer | `src/eh/reviewer.py` | Independent second vendor CLI checking unattended plans and builder reports (`REVIEW CONCERN:` triggers replan). |
| Teeth | `src/eh/teeth.py`, `src/eh/teeth.json` | 9 named rules (6 enforced programs, 3 visible gap rows). Empty cell is a gap. |
| Browser UI | `src/eh/ui/` | Static HTML, CSS, JS. No CDN. No build step. `project.js` is the Task page. `inside.js` is Under the hood. |
| Autopilot | `src/eh/autopilot.py` | Fixed decision table for automatic (`/auto`) and goal (`/goal`) mode. |
| Project memory | `src/eh/memdb.py` | OpenSearch 3.9.0 node (`127.0.0.1:9210`), hybrid BM25 + neural RRF recall, lessons, outbox. |
| LiH | `vendor/lih` | Contract, Rego, observers, enforcer, v2 logic engine, examples. |

`src/eh/__init__.py` states the boundary in one line: laws stay in `vendor/lih`, and this package does not grant PASS.

## Who may write what

| Writer | May write | May not write |
|---|---|---|
| Planner session on the Task page | Files are refused. Look-only shell commands run. The reply is the plan text | Any project file. Connectors other than `eh`. A program that writes |
| Builder session on the Task page | The files named in the approved plan. The approved check command. Programs the plan listed and the operator or the consultant allowed | Every other path. Chained or redirected commands. An unsealed route |
| `apply_edits` on `ehar build` | Declared candidate files, after every edit validates | Paths outside `candidate_files`, a second match, more than 40 edits, a missing `old`. Nothing is written until the whole list validates. The worker on that path returns JSON from a temp directory |
| Snapshot undo | Restores watched files that were outside the approved list, after saving the agent's copy under `undone/` | The project's own git repository. Ignored files and check byproducts |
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
