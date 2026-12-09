# Enforcer Harness

## Start on Windows

1. Extract the entire `logic-in-harness-lih.zip` into a permanent folder. Install and sign in to at least one supported subscription CLI (`agy`, `grok`, `codex`, `claude`). Each model works in its vendor's own CLI under your subscription, and the harness never sees a password or key. The **Accounts** page and `/accounts` show what is installed and signed in, and start the vendor's browser sign-in. `git` must be installed: the harness uses it to record the project before each turn and to undo changes outside the approved plan. The browser view (`ehar gui`) needs nothing else. The terminal view (`ehar`) also needs Hermes Agent on PATH, which now serves only as the terminal shell.
2. Open PowerShell in the extracted folder and run `.\scripts\install.ps1`. Open a new PowerShell in the project you want the worker to edit and run `ehar`. You can also launch directly without installing the command:

   ```powershell
   .\ehar.exe --project "C:\work\my-project"
   ```

3. The **Enforcer Harness** terminal and browser open on the same project. In the terminal, enter a number or model ID from **Choose your planner**. The planner's reply streams while it works. When the plan is ready, type `yes` to approve it, or say what to change. Type your task in the prompt and press Enter. For a small first task, try ?Create welcome.txt containing Hello from Enforcer. Propose a command to check its contents.?
4. Watch **Planning** in the now-box and the streaming reply. When the plan is ready, read the file scope, steps, acceptance, and proposed check in the plan card. The browser's **Task** page and the terminal show the same plan. Type a question to discuss it, or `/revise <change>` to request edits.
5. Type **`yes`** or **`/execute`** to approve the displayed plan and check, and start the builder in the project folder. In the browser, select **Approve the plan and start building**. The builder can change the files in the reviewed scope. The independent check runs as your local account. Read the command in the plan before approving.
6. Follow the conversation or the **Step-by-step log** for tool calls, refusals, files put back, the check output, and the exit code. **Check passed** means the approved command exited successfully. For a sealed LiH project, start with `ehar --project <folder> --authority <sealed-folder> --pin <manifest-SHA256>`. **Verified** includes the independent decision and receipt. A blocked verification links its evidence.

Run `ehar --setup` to choose separate editable and planning folders. A dedicated planning folder contains `enforcer-project.json` and a readable `Task-<id>.md` with the brief and plan. Launching `ehar` there reopens the same work. **Open this task in the terminal** in the browser opens the Hermes shell on the selected task.

### During a project

| Action | In the terminal |
|---|---|
| See which models are available or change the orchestrator between turns | `/orchestrator` or `/orchestrator neon` |
| Choose a different implementation worker | `/worker` then `/worker grok` |
| Read the plan or change the independent check | `/plan`, `/test COMMAND` |
| See current activity, quiet time, missing setup or the next action | `/status`, `/setup`, `/activity` |
| Correct an active turn | Type your correction. The runner saves it, interrupts the turn and starts a revised plan. |
| Prepare a required gate | `/gate require`, then `/gate prepare` after the plan exists. Inspect the conditions and human review items with `/gate review`. Use `/gate attach` to bind that digest. Worker execution needs separate approval. |
| See active agents and their process history | `/agents` |
| Search, add to or remove from the project memory | `/memory [QUERY]`, `/remember TEXT`, `/forget ID` |
| Permit a program the builder asked to start | `/allow` |
| Inspect acceptance criteria, verification or recovery | `/laws`, `/enforcer`, `/decision` |
| Stop an active turn | `/stop`. Files already written remain in the project. |
| Reopen a task | The most recent task reopens automatically. Use `/history` and `/open NUMBER` for another task. |
| Open another task, see commands or exit | `/new`, `/help`, `/quit` |
| Open the browser view of the same task | `/gui` |
| Run one pass without approvals | `/auto`. The harness approves the plan, prepares and attaches required sealed rules, runs the build and the check, then stops with the result. |
| Run until the check passes | `/goal N REQUEST`, for example `/goal 10 add a second scene in the same style`. A request starts a new task at once. Your own check command goes after `--check`, for example `/goal 5 --check python -m pytest -q`. After a failed check the planner gets the check output and plans again, at most N build attempts (default 8). The check command is fixed after the first plan. The same failure four times stops the run. `/manual` returns to approving each step. `/rounds` lists the rounds. |

### Running without you

The browser offers the same choice under **How it runs**, above the message box. In automatic and goal mode the cockpit process drives the task from a fixed decision table (`src/eh/autopilot.py`). The browser and the terminal may both be closed. A failed provider turn is retried after 20 s, 1 min, 3 min, 10 min and then every 30 min. One agent turn is given up after three hours (`EHAR_TURN_LIMIT` seconds). The run stops and waits for you when the build attempts are used, when the same failure returns four times, when the planner cannot prepare required sealed rules, or when you press Stop. Every agent turn is stored with the text the harness sent and the reply, and the conversation folds by round.

The supported lanes are Neon on Antigravity (`agy`), Grok (`grok`), Opus (`claude` or `agy`) and Codex (`codex`). A visible CLI still needs a working account and model entitlement. The archive includes the modified Hermes terminal, Python, Node, OPA, lean-ctx, llama.cpp and Qwen CPU weights. The Hermes runtime and subscription CLIs are installed separately. The clickable cockpit picture is [documentation/html/index.html](documentation/html/index.html). How a turn is judged is [documentation/21-live-turns.md](documentation/21-live-turns.md). The terminal guide is [documentation/19-hermes-project-sessions.md](documentation/19-hermes-project-sessions.md).

## Build a separate candidate copy with your own contract

Use the CLI with an already sealed LiH authority, its independently approved manifest digest, and the candidate tree governed by that authority. The build runner handles small text candidates up to 18 KB of declared source. It copies the candidate files, sends their contents and contract to the selected planner and worker, checks proposed replacements, then runs the contract’s observers on the copy. Local observers can execute candidate code with the launcher account’s permissions. Use trusted local projects or an isolated account. A successful copy is available for you to review and merge.

```powershell
ehar build --authority "C:\approved\chat" --pin "<manifest SHA-256>" --candidate "C:\work\chat" --orchestrator neon --worker codex --task "Restore ownership checks"
```

For the bundled exercise use `ehar build --run false-green --task "Restore the Python owner check"`. Each build writes the plan, handoff, edits, candidate, controller database and evidence to its printed output directory. A blocked or errored build exits with code 2. The default operator workspace is `%LOCALAPPDATA%\EnforcerHarness\cockpit`. Pass `--workspace` for a separate store.

## Other entry points

- `ehar gui` opens the browser cockpit. `ehar --no-browser` keeps the workflow in the terminal.
- `ehar chat` opens the dedicated Hermes profile with its inspect, propose and preview connector. `ehar --ask "Explain the blockers in false-green"` sends one Hermes request.
- `ehar inspect --run false-green` reads the historical decision and current editing configuration.
- The Memory, MCP, Decision, Logic and Enforcer views let you inspect and exercise each component. Only the independent gate issues the build verdict.

For a source installation use 64-bit Windows, uv, Python 3.12 or newer, Node 22.13 or newer, and run `.\scripts\install.ps1`. Source builds also need lean-ctx for candidate reads. Install the npm package `lean-ctx-bin@3.12.13` with `LEAN_CTX_NO_ONBOARD=1`. The Windows release builder uses the project's tested Python environment and local CPU runtime assets. Run `vendor\lih\.venv\Scripts\python.exe scripts\package_windows.py` to update the ZIP in the project folder.
