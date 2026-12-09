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

## Command verbs

`scripts/ehar.py` defaults to `start` unless `--ask` is set, which defaults to `chat`.

| Invocation | Behavior |
|---|---|
| `ehar` | Start or reuse the cockpit. Print the URL. Open the browser. Open the Enforcer Hermes TUI. |
| `ehar --no-browser` | Same, without opening a browser. |
| `ehar --project <dir>` | Planning directory. Default is the current directory. Must be a directory. |
| `ehar --run false-green` | Evidence run bound into the UI and the terminal. Default `intact`. |
| `ehar --port N` | Fixed port. If omitted, the launcher scans `8765` through `8775`. |
| `ehar --workspace <dir>` | Operator store. Default `%LOCALAPPDATA%\EnforcerHarness\cockpit`, or `EHAR_WORKSPACE` when set. |
| `ehar --demo <dir>` | Existing enforcer demo. Default `<workspace>\demo`. Created by `lih.enforcer.demo` on first use. |
| `ehar gui` | Start the cockpit and wait. Browser-only session. |
| `ehar chat` | Start the cockpit, ensure Hermes profile, open `hermes chat`. |
| `ehar --ask "..."` | One Hermes request (`--oneshot`) and exit. |
| `ehar chat --profile <name> --workspace <dir>` | A different Hermes profile for a different workspace. |
| `ehar inspect\|save\|reopen\|preview\|approve\|feature` | Forwards to `scripts/cockpit.py` with `--input` when given. Does not start the long-running server. |
| `ehar build --run false-green --task "..."` | Build the selected example. Exit 0 when phase is DONE, else 2. |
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

If the port already serves that exact body, the CLI reuses it and does not spawn a second server. If it serves anything else, startup fails and tells the operator to pass `--port` or the other workspace's launch options. A server this CLI spawned is terminated on the way out (`terminate`, then `kill` after 5 seconds). A reused server is left running.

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
| GET | `/health` | Identity object above |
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
| POST | `/terminal` | Opens `ehar --no-browser` in a new console for this task |
| POST | `/login` | `{"provider": "agy"\|"grok"\|"codex"\|"claude"}` starts that vendor's sign-in |
| POST | `/memory` | Add, forget, or start the project-memory node |
| POST | `/host` | Returns the shell's local model endpoint. Planning and building do not use it |
| POST | `/browser` | Opens the cockpit URL |
| POST | `/task?run=` | Task-desk submit: `{lane, mode, task, worker?, kind?, key?}`. Used by `ehar build` and the older task form |
| POST | `/action?run=` | `{action, ...}` forwarded to `Operator.execute` |

The Task page polls `/project` about once a second while a phase is busy. The terminal client waits up to 1100 seconds for a request. A live vendor session can run up to three hours (`EHAR_TURN_LIMIT`).

After the server starts listening it starts two daemon threads. One calls `autopilot.tick` every 2 seconds. The other calls `memdb.boot` unless `EH_MEMDB` is `0`. A failure in either thread is printed and the server stays up. The cockpit also publishes `EHAR_MCP`, the `eh` stdio server each agent session is offered.

Errors the handler expects (`ValueError`, `KeyError`, `TypeError`, `OSError`, `RuntimeError`) become HTTP 400 `{"error": "<message>"}`. A browser that navigates away mid-response is ignored (`ConnectionError` on write).

There is no authentication beyond loopback, the Host check, and the POST Origin check. Any local process can call the API. The server does not talk to a cloud API of its own. Model calls are subprocesses of the cockpit process, so they run as the user who launched `ehar`.

## Project terminal

The Hermes terminal and the browser Task page submit project actions to `POST /project` and read `GET /project`. Each turn is a session in the selected vendor CLI. Hermes draws the screen and does not run the tools. See [Project sessions](19-hermes-project-sessions.md) and [Live turns](21-live-turns.md).

## Hermes chat process

`prepare_hermes`:

- Requires the `hermes` executable.
- Profile name must be lowercase alphanumeric and not `default`. Default profile is `ehar`.
- Creates the profile with `hermes profile create <name> --no-alias --no-skills` when `hermes -p <name> config path` says it does not exist.
- Sets `mcp_servers.enforcer_harness` to:

```text
command: <the python that is running ehar>
args:    scripts/ehar_drafts.py --workspace <workspace> --demo <demo>
```

- If that key is already set to a different command or args, startup refuses. The message says to pick another `--profile` for this checkout or workspace.
- Does not overwrite an identical registration.

Chat is then:

```text
hermes -p <profile> chat --cli --in <project> --toolsets enforcer_harness
```

`--ask` adds `--oneshot --query`. The environment gets `HERMES_EPHEMERAL_SYSTEM_PROMPT` telling the model to inspect, propose with only the fields that should change, preview with the saved id and base, and report the draft id. The prompt states that only the gate worker can issue a verification pass. The launched run name is included as the default.

`hermes -p ehar setup` is the documented way to pick the Hermes model or log in. The harness does not set that model. It prints whatever `hermes config get model` returns.

The dashboard plugin is not registered by the installer. `integrations/hermes/eh-cockpit/dashboard/manifest.json` names a tab "Enforcer Harness". `index.js` renders a link to `http://127.0.0.1:8765/`. The cockpit must already be running. The plugin does not proxy the API.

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
