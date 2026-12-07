# Project sessions

> Changed 2026-12-07. Agents now run in their own CLI sessions, and Hermes no longer executes tools. `docs/decisions/002-provider-sessions.md` is the current description of how a turn runs, how tool requests are judged and how changes outside the plan are undone. Screen words changed too: orchestrator is **planner**, worker is **builder**, gate and authority are **sealed rules**, and the browser shows one **Task** screen. The helper batches (`eh_parallel`) are gone: an agent uses its own helper agents, under the same rules. Where the text below disagrees, 002 wins.

## Launch and execution

Run `ehar` in your project directory. The Windows launcher starts a loopback cockpit and opens a dedicated Hermes profile with the Enforcer terminal bundle. The profile registers the draft and sealed MCP connectors. A session-local provider adapter supplies headless subscription inference. The subscriptions use their own CLIs and credentials.

The terminal uses the Hermes gateway, Ink layout, transcript and composer. The picker binds the planner model. Each submitted turn starts a Hermes agent against the chosen project, and the chosen model supplies its responses through a local authenticated HTTP adapter. Hermes dispatches the tool calls. The worker gets the reviewed file allowlist and the approved handoff. Each turn starts a new provider process and receives the persisted project history. The activity feed shows process lifecycle and tool events as they arrive. Completed replies are added to the shared conversation.

The browser opens on **Project**. Start a task there or in the terminal. The planner populates the goal, steps, editable paths, acceptance criteria, independent check and worker startup memory. The worker can edit after you select **Approve plan and start worker** or enter `/execute`. A new plan revision requires fresh approval. Switch orchestrators between turns with `/orchestrator ID` or the browser selector and **Switch orchestrator**. Use `/stop` to end an active turn before switching. Open a saved task from the task selector or with `/history` and `/open NUMBER`. Earlier text-only plans need a revision to establish their file scope.

## Steering and setup

In the terminal, type `/` or a command prefix and use ↑ or ↓ to highlight a command. Press Enter to run it, or Tab to fill it in for editing. Selecting `/ask`, `/steer`, or `/revise` leaves the cursor after the command so you can type your message and press Enter.

Open **Workflow** to trace the brief, editable scope, required authority, worker approval, implementation, check and receipt. Select a node to inspect the data it uses. **Enforcer → Gate dependencies** draws the rules from the task’s prepared or attached authority. A rule acquires a verdict only when a recorded decision supplies one.

The terminal and Project view show the same phase, runner heartbeat, last activity and next action. Use `/status` for an instant update. During a run, ordinary messages and the browser’s **Send to orchestrator** button open a conversation about current progress. Use `/ask MESSAGE` to ask this way at any phase.

Neon and Grok display public reply text from their existing CLI output as it arrives. The primary Neon implementation worker also has a labeled preview. Use `/stream` for the current excerpt. A quiet interval can occur before the provider starts emitting answer text. The Activity panel and `/agents` show delegated assignments and their state.

Ask the orchestrator to split independent research or implementation work. It can dispatch up to four helpers in a batch using the selected provider account. Planning and concurrent chat can delegate read-only research. During implementation each helper can edit its assigned subset of approved files. Writable assignments in a batch must be disjoint. The coordinator receives the reports before the project check and gate run. Agents do their own model work and consume provider usage.

To change the running work, use `/steer MESSAGE` or **Interrupt and replan**. This stops the current turn and requires approval of the revised plan. Files already written are preserved. The browser keeps activity, plan review and conversation in separate panels. Earlier messages can be loaded in the conversation panel. The Enforcer tab shows the selected project gate above historical evidence.

If the plan needs a sealed gate, choose **Prepare verification with orchestrator** or type `/gate prepare`. The orchestrator proposes content conditions scoped to the editable files and lists outstanding human checks. The harness seals the JSON, text or hash conditions and writes `verification-review.json` in the planning workspace. Inspect those conditions and the digest in Project setup or with `/gate review`. **Review and attach gate** or `/gate attach` binds it to the task. An existing independently approved authority can also be attached by folder and SHA-256. Human review items, including in-game behavior, remain separate from the automated verdict. The current LiH collector accepts candidate files up to 5,000,000 bytes each.

## Verification and evidence

If the worker reports a blocker or a required gate input is missing after implementation, the harness records **Worker blocked** and skips automatic verification. Choose **Investigate blocker** or type `/resolve` for a read-only planning turn. The orchestrator can propose a revised plan for approval or ask for specific evidence under **Plan needs input**. Type your answer in the terminal or use **Answer planning question** in the browser. Older runs retain the result of any check that actually ran.

On execution, the harness records operator approval, validates the attached gate and its editable scope, and gives the worker that current record on every tool turn. The original plan and human review remain available with their planning-time wording. Live activity shows the authorization and the executable used for the independent check. On Windows, a bare `python3` check uses the harness Python when the command is missing or points to the WindowsApps alias.

After **Check failed**, inspect the worker report and the check output. If implementation still needs work, use **Review plan to retry worker** followed by **Approve plan and retry worker**, or type `/execute` after reviewing `/plan`. This grants a fresh worker turn with the existing gate. When the files are ready and only verification needs repeating, use **Run check** or `/check`.

A project check runs the command you reviewed in the project directory. Its output, exit code and worker report are saved. For sealed projects, launch with `--authority` and `--pin` before creating the task. Keep both the sealed authority and the operator workspace outside your candidate directory. The task retains its authority binding on resume. After a successful check (or after implementation when the check is empty), LiH independently verifies the candidate, records its controller jobs, and issues a receipt on success. The Project panel links the resulting evidence. Other cockpit pages expose the evidence run named in their header, including the supplied intact and false-green examples.

Project tasks, messages and process events live in the operator workspace SQLite database. Approved handoffs and gate artifacts live under `project-jobs`. Use the same `--workspace` and `--project` when reopening. Closing the terminal may close the cockpit it started. Detached project work can be reopened from the same workspace.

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
