# Project sessions

Each planner and builder turn is a live session in the vendor CLI. Hermes draws the terminal and does not run the tools. The mechanism, the three safeguards, and the limits are [21-live-turns.md](21-live-turns.md). The decision record is `docs/decisions/002-provider-sessions.md`.

Screen words: the model that plans is the **planner**, the model that edits is the **builder**, a fingerprinted rule folder is **sealed rules**, and the browser opens on **Task**. An agent may use its own helper agents. They work under the same turn policy.

## Launch and execution

Run `ehar` in the project directory, or `ehar --project <folder>`. The launcher starts the loopback cockpit, opens the browser on Task, and opens the Hermes terminal built from `integrations/hermes/project-tui`. The first terminal screen is **Choose your planner**. Enter a number or a model id.

Type the task and press Enter. The planner's reply streams while it works. When the plan is ready, type `yes` or press **Approve the plan and start building**. A new plan revision clears that approval. Switch planners between turns with `/planner ID` or **Switch planner** in Settings. `/stop` ends the active turn. `/history` and `/open NUMBER` reopen a task. `/new` starts another.

The builder can change only the files listed in the approved plan. The check command runs in the harness, after the builder stops. Sealed rules, when attached, run after a passing check.

## Steering and setup

In the terminal, type `/` and use ↑ or ↓. Enter runs the command. Tab fills it in. `/ask`, `/steer`, and `/revise` leave the cursor so you can type the rest.

The Task page shows where the task stands (Plan, Approve, Build, Check), the rounds, the conversation, and Settings. The rule checker draws the sealed rules for the open task. A rule shows a verdict when a recorded decision has one. Until then the status is Awaiting evidence.

`/status` prints the phase, the heartbeat, and the next action. During a busy phase, ordinary text asks a question and the work continues. The reply streams into the conversation. `/stream` prints the current excerpt. `/agents` lists helper agents and their state.

`/steer TEXT`, or **Stop it and replan with this**, stops the turn and asks for a new plan. Files already written stay until the snapshot's undo rules say otherwise. A file outside the approved list is put back at the end of the turn. The agent's copy is kept under that session's `undone` folder.

`/gate require` marks the task as needing sealed rules. `/gate prepare` asks the planner for checks scoped to the plan's files, plus human review items. The harness writes the sealed folder and `verification-review.json`. `/gate review` prints the proposal. `/gate attach` binds that digest. An existing folder is `/gate <64-hex digest> <folder>`. The builder cannot edit the sealed folder. Human review items stay outside the automated verdict.

## Verification and evidence

A builder that stops with a blocker is **Worker blocked**. The check is skipped. `/resolve`, or **Let the planner fix the plan**, starts a read-only planning turn. The planner may return a revised plan or ask a question (**Plan needs input**). Type the answer in the box.

Approving records the revision, the file list, the check command, and the sealed-rules pin. The builder's session receives that policy. On Windows a bare `python3` check uses the harness Python when the command is missing or points at the WindowsApps alias.

After **Check failed**, read the check output in the log. **Let the planner fix the plan** sends the failure to the planner. **Run the check again** repeats the command when the files are already in place. `/allow` permits a program the builder asked for and repeats the build.

For a task that must carry a sealed authority from the start:

```powershell
ehar --project <folder> --authority <sealed-folder> --pin <manifest-SHA256>
```

Keep the sealed folder and the operator workspace outside the editable project. The task keeps the pin across resume. After a passing check, or after the build when the check is empty, LiH verifies the project and writes a receipt only when the decision allows it. The rule checker links the decision and the receipt. **Inspect recorded evidence** on that page opens the historical `intact` and `false-green` demos.

Tasks, messages, rounds, and turns live in `<workspace>\operator.sqlite3`. Session files live under `project-jobs`. Reopen with the same `--workspace` and `--project`. Closing the terminal can close the cockpit it started. The cockpit keeps running when another client still holds it, and an automatic run continues while that process is alive.

`/auto` and `/goal` are the unattended modes. The table, the waits, and the stop conditions are in chapter 21. `/manual` returns to approving each step. `/rounds` prints one line per round.

## Rebuilding the terminal

The shipped bundle is compiled from [Hermes Agent revision 8fc0374](https://github.com/NousResearch/hermes-agent/tree/8fc0374447313e276f6b9a2764bfc750190c966a). The upstream checkout supplies its terminal source and dependencies. Enforcer's changes are in `integrations/hermes/project-tui/project.tsx` and `build.mjs`. The builder verifies the Git revision and the source integration points before bundling.

From the Enforcer root, run the following with a checkout of that revision and its installed ui-tui build dependencies. The release includes the compiled bundle and the upstream license.

```powershell
node integrations/hermes/project-tui/build.mjs C:\src\hermes-agent
vendor\lih\.venv\Scripts\python.exe scripts\package_windows.py
```

## Troubleshooting

- **No models listed**. Check that PowerShell can find the provider with `Get-Command agy,grok,claude,codex -ErrorAction SilentlyContinue`. Sign in with the provider's own CLI, then reopen the harness.
- **A task failed**. Read its error in Live activity or the terminal transcript. A failed worker may have edited files. Inspect the working tree before another execution.
- **An earlier plan is missing**. Reopen the same project directory and operator workspace. The browser task selector and terminal history are scoped to that folder.
- **Stock Hermes opens**. Launch `ehar` and check the installed command with `Get-Command ehar`. Re-run the installer from the current release folder if the path points to an older installation.
