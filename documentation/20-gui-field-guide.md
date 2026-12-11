# GUI field guide

Open [html/index.html](html/index.html) in a browser. It is a picture of the cockpit in `src/eh/ui`. The story buttons move that picture through a small task, a sealed-rules repair, and the Under the hood pages. The right-hand column explains the part you click. A click only jumps. Each control also carries a short line under it.

Nothing in that page starts a model, writes a file, or seals a rule folder. The mechanism behind a real turn is [21-live-turns.md](21-live-turns.md). The command list is [04-operator-surfaces.md](04-operator-surfaces.md).

## Words that are easy to mix up

| Word | Meaning on this cockpit | Where you meet it | Your part |
|---|---|---|---|
| Planner | The model that reads the project and writes the plan. A planning turn cannot change files. | Settings, the conversation label | You choose it before the task, and you can switch it between turns. |
| Builder | The model that changes files after you approve. It can write only the files the plan lists. | Settings, the Build stage | You approve one plan. A changed plan needs a new approval. |
| Check command | A command the harness runs itself after the build. The agent's report is not the result. | Settings, the Check stage | You read it before approval. You can replace it with `/test`. |
| Check passed | That command exited 0. | The now-box | A report of the command. A receipt is a separate file. |
| Sealed rules | A reviewed, fingerprinted folder of checks. The builder cannot edit it. | Settings, Rules in force, Rule checker | You prepare and attach, or you launch with `--authority` and `--pin`. |
| Verification failed | LiH measured the project and did not allow it. Phase `Gate BLOCKED`. No receipt. | Now-box, rule checker | You read the failed rules and ask for a new plan. |
| Verified | LiH allowed the run and wrote a receipt. Phase `Gate DONE`. | Now-box, rule checker links | You read the receipt. It is local evidence. |
| Refused | The agent asked for a tool outside the rules of the turn. The tool did not run. | What the agents did | A report. The turn continues, except Grok, which ends the turn and is sent the reason. |
| Put back | A watched file changed outside the approved list. The recorded bytes were restored. The agent's copy is under `undone`. | What the agents did | A report. Files you edit by hand during the turn are put back the same way. |
| Round | One pass from a plan to its outcome. | Left column | You read it. A new plan starts a new round. |
| Automatic | One pass. The harness approves, builds, and checks, then stops with the result. | How it runs | You choose it. You can switch back to step by step. |
| Goal | Automatic, repeated, until the check and the sealed rules pass or the attempt budget is used. | How it runs, `/goal` | You set the budget. The same failure four times stops and asks you. |
| Standing notes | Lines you want every agent to know, in every task of this project. | Memory and lean-ctx | You write them. The first five that fit are injected. |
| Project memory | The local search store. The harness writes task records and `LESSON:` lines and recalls matches. | Memory and lean-ctx, section 4 | You can search and add. Turns run when the node is down. |
| Pin | The 64-character fingerprint of a sealed rule folder. | Attach sealed rules | You approve it when you attach. |
| Receipt | Written only after the sealed measurement allows the run. | Rule checker links. The intact demo has one. false-green has none. | You read it. |
| Teeth gap | A rule row whose program cell is empty. Nothing refuses that row yet. | Inspect recorded evidence | You read the gap. An empty cell is not a pass. |

## How the header is organised

Three buttons stay visible: **Task**, **Accounts**, and **Help**.

**Under the hood** holds Rules in force, What the agents did, Connector (MCP), Memory and lean-ctx, and Rule checker.

The evidence-run selector is not in the header. Recorded demos open from the rule checker, under **Inspect recorded evidence**. `intact` ends DONE and has a receipt. `false-green` ends BLOCKED and has no receipt, because the Python flag `ENFORCE_OWNER` was left `False`.

The big phase banner of the older inspection pages is not on these screens. The now-box on Task is the live status.

## What belongs to the live task

A task lives in `operator.sqlite3`: phase, messages, rounds, turns, events, spec, approval, check command, mode, and sealed-rules binding. The editable folder is the project. The workspace holds the database, the snapshot git store, `project-jobs`, and standing notes. With a sealed folder attached, that folder and the workspace stay outside the editable project.

The builder may change only the files named in the approved plan. The policy refuses every other write. The snapshot restores watched files that changed anyway.

One task in a project may be in a busy phase. The heartbeat is stale after 10 seconds without a sign of life. A lost turn becomes Interrupted. Files already written stay, subject to the undo rules.

## Story: Create welcome.txt

The task sentence is: create `welcome.txt` containing `Hello from Enforcer`, and propose a command to check its contents. The project folder in the picture is `C:\work\notes`. Sealed rules stay off.

The plan the picture shows:

| Field | Example |
|---|---|
| Goal | Add a one-line welcome file at the project root. |
| Steps | Create `welcome.txt`. Write `Hello from Enforcer` as the only line. |
| Files the builder may change | `welcome.txt` |
| Acceptance | The file exists. Its contents are `Hello from Enforcer`. |
| Notes in the plan | The check command reads that file. |
| Check command | `Get-Content welcome.txt` |
| `requires_gate` | false |

### 1. Ready

The now-box says **What do you want done?** The message box holds the task. **How it runs** is Step by step. Sending posts `plan`. Nothing in the project changes during planning.

### 2. Planning

The phase is Planning. The stage rail marks Plan. The now-box says the planner is working and nothing can change yet. The reply streams into the conversation. **Stop** posts `stop`. Text you send during this phase posts `ask` and the planning continues. **Stop it and replan with this** posts `steer`: the turn stops and a new plan starts from your sentence.

### 3. Plan ready

The now-box says **Your turn: read the plan and approve it** and names `welcome.txt`. The plan card shows goal, steps, files, acceptance, and the check command. **Approve the plan and start building** posts `execute`. In the terminal, `yes` is the same action. Any other sentence posts `discuss` or `/revise`.

Approving records the revision. A later plan, even one that lists the same file, needs a new approval.

### 4. Building

The phase is Executing. The now-box says the builder can change only `welcome.txt`. The step-by-step log shows tool lines as they happen. A write to any other file is a Refused line. A watched file that changes anyway becomes a Put back line when the turn ends.

### 5. Check passed

The harness runs `Get-Content welcome.txt` itself. Exit 0 becomes **Done · the check passed**. There is no receipt, because this task has no sealed rules. The builder's report is in the conversation. Typing a new sentence asks the planner for a change, which is a new plan and a new approval.

### 6. Rules in force

Open Under the hood, Rules in force. The latest turn is a write turn. Files it may change: `welcome.txt`. Commands: the look-only list, plus the check command. The three safeguard rows show how many tools were allowed, whether the before-tool hook was installed for that CLI, and whether the snapshot ran. The sealed-rules row says none are attached.

### 7. What the agents did

The tiles count Allowed, Refused, Put back, and Connector calls. This picture has one allowed write and nothing put back. The filter **Only refused and put back** is empty on purpose.

## Story: Repair the owner check

The task sentence is: restore the Python chat service's owner check to match the Node implementation. The plan requires sealed rules. The picture uses the false-green demo as the recorded evidence beside the live task.

### 1. Sealed rules required

The plan is ready and names the Python file. The now-box says **This task needs sealed rules first**. **Let the planner prepare them** posts `prepare_gate`. The builder cannot start while the pin is missing. `/gate require` makes this true even when the plan itself did not ask.

### 2. Prepared, waiting for review

The planner's proposal lists checks (a content check on the owner flag, a JSON shape, a hash) and human review items. The now-box says **Your turn: review the sealed rules**. **Attach these rules** posts `bind_gate` with the folder and the pin the harness computed. Attaching does not approve the plan and does not start the builder.

### 3. Approve

With the pin attached, the now-box returns to **Your turn: read the plan and approve it**. Approval starts the builder for the files in the plan. The check runs first. LiH runs after a passing check.

### 4. Verification failed

The picture's result is **The result breaks a sealed rule**. That is phase Gate BLOCKED. The check may have exited 0. The receipt is absent. **Let the planner fix the plan** sends the failed rule ids and reasons to the planner. In goal mode the same handoff happens without a click, until the attempt budget or the repeated-failure stop.

### 5. Rule checker, live card

The top card follows this task. The diagram shows each sealed rule, its statement, its observer, and Passed, Not checked yet, or the failure. In this picture `CHAT-FOREIGN` failed because `ENFORCE_OWNER` is still false, and `CHAT-NO-DISCLOSURE` is blocked by that prerequisite. Links appear when `decision.json` and `receipt.json` exist on disk. This step has a decision and no receipt.

### 6. Recorded evidence

**Inspect recorded evidence** loads the historical run. false-green is BLOCKED, attempts 1, no receipt. intact, on the other story's evidence control, is DONE with one receipt. The teeth table lists nine rows. Six name a program. Three are gaps: `os-guard`, `one-orchestrator`, `secrets-stay-out`. A Draft button on a row opens the Configuration editor for that item. The editor is not in the header. Sealing rules are in [11-drafts-preview-seal.md](11-drafts-preview-seal.md).

### 7. Goal mode stopped

**How it runs** is Goal, attempt budget 8. The now-box says **Goal mode stopped · it needs you** and gives the reason, in this picture the same failure four times. **Continue automatically** posts the mode again, which is the order to go on. **Switch to step by step** returns approvals to you. The cockpit keeps taking steps while the process is alive, including when the browser and the terminal are closed.

## Accounts, connector, and memory

### Accounts

Four cards. Each names the vendor, whether the CLI is installed, whether it is signed in, and the model ids that use it. **Sign in** opens that vendor's own window. The harness does not see the password. **Check again** re-reads the CLIs. Grok's card stays at Installed until a session in this project has finished, because that CLI has no sign-in query.

### Memory and lean-ctx

The page is the order an agent meets context.

1. **Its own conversation.** The session id stored for this lane. The next turn resumes it.
2. **Notes in the plan.** Up to five lines the planner put in the approved plan.
3. **Standing notes.** Your lines. Kind is a standing rule (never expires), a decision or a lesson (slow), or state (hours). **Remember this** stores one line. The first five that fit 2800 characters are given to every turn. A sixth line remains stored and can be recalled.
4. **Project memory.** The local OpenSearch node. After a build the harness writes the task record. A builder reply may end with up to three `LESSON:` lines, which are stored as lessons. Search ranks the way a turn's recall ranks. **Start the memory node** is shown when the program is installed and the node is down. Turns run either way.
5. **lean-ctx.** Reads the approved plan back before each build, finds places for the first planning turn, and answers `project.search`, `project.outline`, and `project.map`. It does not hold the project memory.

### Connector

The server name is `eh`. Routes the agent can call include `project.plan`, `project.search`, `project.outline`, `project.map`, `project.memory`, `contract.context`, and `candidate.sources`. `chat.read` is a fixed sample. `draft.route` is unsealed and always refuses. The call list on this page records agent calls from 7 December 2026 on. The harness's own plan read-back is counted separately as handover checks.

## Terminal words for the same actions

| On the Task page | In the terminal |
|---|---|
| Send, on an empty task | Type the task and press Enter |
| Approve the plan and start building | `yes` or `/execute` |
| Stop | `/stop` |
| Stop it and replan with this | `/steer TEXT` |
| Let the planner prepare them | `/gate prepare` |
| Attach these rules | `/gate attach` |
| Run the check | `/check` |
| Let the planner fix the plan | `/resolve` or `/revise TEXT` |
| Allow a program and continue | `/allow` |
| How it runs, Automatic | `/auto` |
| How it runs, Goal | `/goal N` |
| Switch to step by step | `/manual` |
| Open this task in the terminal | You are already there. `/gui` opens the browser |

The full command list is the table in [04-operator-surfaces.md](04-operator-surfaces.md).
