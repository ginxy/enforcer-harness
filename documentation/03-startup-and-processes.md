# Startup and processes

## What `ehar` actually starts

`scripts/install.ps1` compiles `launcher/Program.cs` with the .NET Framework C# compiler (`csc.exe`) into `%LOCALAPPDATA%\EnforcerHarness\bin\ehar.exe` and prepends that directory to the user `Path`. It sets user environment variables:

| Variable | Value |
|---|---|
| `EHAR_ROOT` | The checkout or extracted folder the installer was run from. |
| `EHAR_NODE_HOME` | Node's directory. The portable ZIP forces `runtime\bin`. Otherwise the installer uses `EHAR_NODE_HOME`, then `%LOCALAPPDATA%\Programs\node-v22.23.5-win-x64`, then `node.exe` on `PATH`. |

The launcher looks for `scripts\ehar.py` beside itself. If that file is absent, it uses `EHAR_ROOT`. Python is `runtime\python\python.exe` when the portable tree is present, otherwise `vendor\lih\.venv\Scripts\python.exe`. The portable tree also sets `PYTHONNOUSERSITE=1` and puts `runtime\bin` on `PATH` so the bundled Node and `lean-ctx.exe` win.

`ehar.exe` then runs:

```text
python scripts/ehar.py <quoted args>
```

Ctrl+C is swallowed by the launcher (`CancelKeyPress` sets `Cancel = true`) so the child Python sees the console interrupt. The launcher returns the child's exit code.

## Command verbs (v2 Zero-Hermes CLI)

`scripts/ehar.py` defaults to launching the **Native Textual Cockpit TUI** (`tui` / `start`). No Hermes installation is required.

| Invocation | Behavior |
|---|---|
| `ehar` (or `ehar tui`) | Start or reuse the cockpit server (`127.0.0.1:8765–8775`) and open the Native Textual Cockpit TUI immediately (`< 0.4 s`, no forced browser pop-up). |
| `ehar --browser` | Start cockpit, open the synchronized browser GUI, and launch the Native Textual TUI. |
| `ehar --inline` | Run the Direct Rich Streaming CLI directly inside your normal PowerShell scrollback buffer. |
| `ehar --theme <name>` | Launch the TUI with any of the 10 curated themes (`obsidian-iris`, `tokyo-night`, `catppuccin-mocha`, `rose-pine`, `nord`, `dracula`, `flexoki`, `gruvbox`, `catppuccin-latte`, `rose-pine-dawn`). Persisted in `last-session.json`. |
| `ehar --project <dir>` | Planning directory. Default is the current directory. Must be a directory. |
| `ehar --planner <id> --worker <id>` | Preselect planner and builder lanes (`neon`, `neon-worker`, `grok`, `codex`, `opus`, `opus-google`). |
| `ehar --run false-green` | Evidence run bound into the UI and Rules tab. Default `intact`. |
| `ehar --port N --workspace <dir> --demo <dir>` | Override loopback port, operator SQLite workspace, or LiH demo directory. |
| `ehar gui` | Start the cockpit and open the synchronized Browser GUI only. |
| `ehar status` / `ehar diff` | Print formatted Rich task summary or live `in_scope`/`unscoped`/`undone/` diffs and exit. |
| `ehar accounts` / `ehar login <provider>` | Print subscription CLI install/sign-in cards or launch a vendor sign-in window (`agy`, `grok`, `codex`, `claude`). |
| `ehar plan "<request>"` | Start a read-only planning turn and stream progress inline. |
| `ehar auto "<request>" [--check CMD]` | Run one unattended pass (`plan -> gate -> approve -> build -> check`) and stream inline. |
| `ehar goal "<request>" [--attempts N] [--check CMD]` | Run Goal mode with locked check until check & gate pass. |
| `ehar ask "<question>" [--run false-green]` | Native Hermes-free subscription operator assistant (`POST /assist` -> `src/eh/draft_assist.py`). |
| `ehar stop-daemon` | Cleanly shut down a background cockpit daemon via `POST /shutdown`. |
| `ehar inspect\|save\|reopen\|preview\|approve\|feature` | One-shot JSON operator actions forwarded to `scripts/cockpit.py`. |
| `ehar build --run false-green --task "..."` | Build the selected sealed-copy example. Exit 0 when phase is DONE, else 2. |
| `ehar build --authority <dir> --pin <sha256> --candidate <dir> --task "..."` | Build an operator-supplied sealed authority. All three flags are required together. |

Orchestrator default for `build` is `neon`. Worker default is `neon-worker`. Both must be keys of `LANES` and `WORKERS` in `src/eh/task_desk.py`, and their CLIs must be on `PATH`.

## Cockpit process

`scripts/cockpit.py`:

1. Inserts `src` and `vendor/lih/src` at the front of `sys.path`.
2. Prepends `EHAR_NODE_HOME` (or the pinned Node 22.23.5 directory) to `PATH`.
3. Sets `PYTHONPATH` to `vendor/lih/src` so a verification worker started as a separate Python process can import LiH.
4. Opens the operator, which may run the demo (this is the slow first start; the CLI waits up to 180 seconds).
5. Serves forever on `127.0.0.1` and the chosen port.
6. Prints the bare origin as the first stdout line, flushed.

The CLI captures that process with `CREATE_NO_WINDOW` on Windows. Stdout and stderr go to `<workspace>\launcher.log`. Readiness is `GET /health`.

Health JSON must equal:

```json
{
  "service": "enforcer-harness",
  "workspace": "<resolved workspace>",
  "demo": "<resolved demo>",
  "project": "<resolved project>",
  "checkout": "<release root>",
  "run": "intact",
  "authority": "",
  "pin": "",
  "protocol": 13
}
```

If the port already serves that exact body, the CLI reuses it and does not spawn a second server. If it serves anything else, startup fails and tells the operator to pass `--port` or the other workspace's launch options. **Smart Daemon Retention (v2)**: When exiting the TUI (`Ctrl+Q`) or inline CLI, if a live turn is busy or unattended `/auto` / `/goal` mode is active, `ehar.py` leaves the background cockpit server running so unattended work continues uninterrupted. Re-running `ehar` reattaches to the live SSE stream; `ehar stop-daemon` (or `/shutdown`) explicitly terminates the daemon.

## HTTP surface

Bound to loopback only. Every request must send `Host: 127.0.0.1:<port>`. Anything else is HTTP 403.

POST additionally requires:

- `Origin: http://127.0.0.1:<port>`
- `Content-Type: application/json`
- `Content-Length` from 1 to 100000 bytes
- a JSON object

| Method | Path | Body |
|---|---|---|
| GET | `/` | `src/eh/ui/index.html` |
| GET | `/app.js`, `/style.css`, `/guide.js`, `/flow.js`, `/project.js`, `/inside.js` | UI assets. `Cache-Control: no-store`. |
| GET | `/favicon.ico` | 204 empty |
| GET | `/health` | Identity object above (`protocol: 13`) |
| GET | `/events` | **Server-Sent Events (`text/event-stream`)** real-time push stream of task state, live output, and safeguard events (`< 80 ms` latency, heartbeat keepalives) |
| GET | `/diff` | Working-tree unified diffs categorized `in_scope` vs `unscoped` plus reverted `undone/` files (`src/eh/diff_view.py`). Query `id` |
| GET | `/project` | Live task snapshot. `id` selects a task. `rules=1` adds the sealed-rule graph |
| GET | `/round` | One round's messages. Query `id` and `round` |
| GET | `/turn` | One agent turn's prompt and reply. Query `id` and `seq` |
| GET | `/accounts` | Provider install and sign-in. `fresh=1` bypasses the 60 second cache |
| GET | `/memory` | Project-memory search. Query `q` |
| GET | `/inside` | Under-the-hood payload for the selected task |
| GET | `/session?run=` | Project, installed lanes, workers, last 10 task-desk rows for this project and run |
| GET | `/progress?run=` | `{active: {run, model, stage} \| null}` while a task-desk submit holds the lock |
| GET | `/api?run=` | Full inspect payload for the historical run |
| GET | `/report?run=` | LiH dashboard HTML for that run |
| GET | `/evidence/<key>` | A file previously registered by digest. Re-hashed on read. A change is HTTP 400 "Changed evidence". `text/plain`. |
| POST | `/project` | `{action, id, revision, ...}` forwarded to `Runs.command` |
| POST | `/assist` | Native Hermes-free subscription operator assistant (`src/eh/draft_assist.py`) for recorded LiH runs & draft guidance |
| POST | `/terminal` | Opens native v2 `ehar --no-browser` Textual TUI in a new console for this task |
| POST | `/shutdown` | Cleanly shuts down the loopback cockpit daemon (`ehar stop-daemon`) |
| POST | `/login` | `{"provider": "agy"\|"grok"\|"codex"\|"claude"}` starts that vendor's sign-in |
| POST | `/memory` | Add, forget, or start the project-memory node |
| POST | `/browser` | Opens the cockpit URL |
| POST | `/task?run=` | Task-desk submit: `{lane, mode, task, worker?, kind?, key?}`. Used by `ehar build` and the older task form |
| POST | `/action?run=` | `{action, ...}` forwarded to `Operator.execute` |

The Task page polls `/project` about once a second while a phase is busy. The terminal client waits up to 1100 seconds for a request. A live vendor session can run up to three hours (`EHAR_TURN_LIMIT`).

After the server starts listening it starts two daemon threads. One calls `autopilot.tick` every 2 seconds. The other calls `memdb.boot` unless `EH_MEMDB` is `0`. A failure in either thread is printed and the server stays up. The cockpit also publishes `EHAR_MCP`, the `eh` stdio server each agent session is offered.

Errors the handler expects (`ValueError`, `KeyError`, `TypeError`, `OSError`, `RuntimeError`) become HTTP 400 `{"error": "<message>"}`. A browser that navigates away mid-response is ignored (`ConnectionError` on write).

There is no authentication beyond loopback, the Host check, and the POST Origin check. Any local process can call the API. The server does not talk to a cloud API of its own. Model calls are subprocesses of the cockpit process, so they run as the user who launched `ehar`.

## Native Terminal Cockpit & Operator Assistant (Zero Hermes)

Both the Native Textual Cockpit TUI (`src/eh/tui/app.py`), the Direct Rich Inline CLI (`src/eh/inline_cli.py`), and the Browser Task page subscribe to the same cockpit server (`GET /events`, `GET /project`, `GET /diff`, `POST /project`). Each turn is a live session in the selected vendor CLI (`agy`, `grok`, `codex`, `claude`).

The legacy v1 `ehar chat` Hermes draft flow has been replaced by:
- **Native Draft / Preview / Monotone-Seal Workbench** directly inside Tab `[4] Rules, LiH & Drafts` of the Textual Cockpit TUI, and
- **`ehar ask "<question>" --run <name>`** (`POST /assist` -> `src/eh/draft_assist.py`), which reads the recorded run and invokes your chosen subscription CLI read-only without Hermes.

See [22-native-terminal-cockpit.md](22-native-terminal-cockpit.md) and [21-live-turns.md](21-live-turns.md).

## Direct CLI actions

These go through `cockpit.py`'s one-shot mode, which opens the operator and prints JSON.

```powershell
ehar inspect --run false-green
ehar reopen --run false-green --input draft-id.json
ehar preview --run false-green --input review.json
```

Shapes the operator expects:

- reopen: `{"id":"<draft-id>"}`
- preview and approve: `{"id":"<draft-id>","base":"<base-pin>"}`
- save: `kind`, `key`, `after`, `base` (the HTTP action is `save`; the CLI verb is `save`)

`inspect` returns `authority_path` and `base`. Those are the path and pin a later `lih gate` or `ehar build --authority --pin` would use for the current editing version, which starts equal to the demo seal and moves only when a tightening is sealed.

## Exit codes

| Code | Where |
|---|---|
| 0 | Menu finished, GUI left running until the reused server is not owned, or build phase DONE. |
| 2 | Build phase other than DONE. Also the frozen-readout script when two passes disagree. |
| 1 | Launcher failure (missing Python or script). LiH `tick` returns 1 for a pending or blocked phase. |
| 130 | Ctrl+C in `ehar.py` or `cockpit.py`. |
| other | A CLI lane's own code is wrapped into a `ValueError` and printed. It does not become the harness exit code unless `build` raises. |

`lih` gate codes, from the vendor README: 0 accepted, 1 policy blocked, 2 configuration, collection boundary, or evaluator error. `lih enforcer tick` uses 0 for DONE, 2 for ERROR, and 1 for everything else that still has a phase (including BLOCKED).

## First-start cost

The first `ehar` in a fresh workspace runs both chat candidates for real: Python and Node HTTP services, pytest, SQLite, the red-proof mutant, and OPA. That is why the CLI prints "Starting cockpit and checking local evidence…" and allows 180 seconds. Later starts only open SQLite and read the existing demo, unless `--demo` points somewhere new.
