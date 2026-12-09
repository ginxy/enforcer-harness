# Live turns

A task on the Task page is a series of live sessions in the vendor CLIs. This chapter is the mechanism. The screens are in [20-gui-field-guide.md](20-gui-field-guide.md) and [html/index.html](html/index.html). The decision record is `docs/decisions/002-provider-sessions.md`.

`ehar build` is a different machine. It copies a candidate, asks for a JSON edit list, and applies the edits itself. That path is [05-build-and-verify.md](05-build-and-verify.md). The Task page does not call it.

## What starts a turn

`scripts/project_job.py` `Turn.orchestrate` records the prompt and the reply in `project_turns`, then `_orchestrate` opens one session.

| Piece | Where |
|---|---|
| Lane table | `src/eh/task_desk.py` `LANES` and `WORKERS` |
| Session adapters | `src/eh/sessions.py` `open_session` |
| Rules of the turn | `src/eh/policy.py` `Policy` |
| Before-tool hook | `src/eh/agent_hook.py` |
| Record and undo | `src/eh/snapshot.py` `Snapshot` |
| Unattended next step | `src/eh/autopilot.py` |
| Durable task | `src/eh/project_runs.py` `Runs`, inside `operator.sqlite3` |

The cockpit calls `autopilot.tick` every 2 seconds from a daemon thread in `scripts/cockpit.py`. The browser and the terminal can both be closed. The cockpit process is what keeps an automatic run moving.

One project may have one busy phase at a time. The busy phases are Planning, Discussing, Executing, Checking, and Reviewing. The unique index `project_active` enforces that.

## Who runs the tools

Each planner and builder turn is a session in that vendor's own CLI, under the operator's subscription login. The CLI runs its own tools. The harness streams the session and answers every permission question from the turn's policy.

Hermes is the terminal shell. Typed commands and the browser both post to `POST /project`. Hermes does not execute the project tools. `src/eh/hermes_transport.py` only serves the shell's `/host` model endpoint. A call on that endpoint runs `task_desk.invoke` in a throwaway directory and returns text. Planning and building do not use it.

| CLI | How the harness drives it | Continue | Who asks before a tool |
|---|---|---|---|
| `agy` | Agent Client Protocol on stdio, `agy acp` | `session/resume` | Shell and connector tools ask. File tools do not, so the before-tool hook covers every tool |
| `grok` | Agent Client Protocol, `grok agent stdio` | `session/resume` | Every edit and command asks. A refusal ends the turn. The harness sends the reason and lets the agent finish, up to five times |
| `codex` | app-server JSON-RPC, read-only sandbox, approval `untrusted` | `thread/resume` | Every file change and command asks |
| `claude` | stream-json with the stdio permission tool | `--resume` | Every write and command asks, plus the before-tool hook |

Versions named in the decision: `agy` 1.5.25, `grok` 1.0.104, `codex` 0.174.0. The lane table in [13-lanes-and-models.md](13-lanes-and-models.md) is the model id each key passes.

A session that sends nothing for 15 minutes is given up (`QUIET_LIMIT`). A turn that runs longer than three hours is given up. `EHAR_TURN_LIMIT` is that cap in seconds.

The session id is stored in `project_sessions` per task and lane. The next turn of the same lane resumes that conversation. A new task starts a new conversation. Goal mode drops the stored sessions when the same failure returns three times, or every tenth build attempt, and tells the planner to rely on the files and the evidence.

## Three safeguards

They are applied in this order. The Inside rules page shows the same three rows for the current task.

### 1. Rules of the turn

`Policy` is `read` or `write`.

A read turn is planning, answering, or discussing. No file in the project may change. The shell may run only look-only commands: the names in `policy.LOOK`, and `git` only with a verb in `policy.GIT_LOOK`. A writing argument (`--output`, `--exec`, `-o`, `-c`, and the others in `WRITING_ARGUMENT`) is refused. A shell wrapper such as `powershell -Command` is unwrapped before the judgment, up to two layers.

A write turn is the build. The files of the approved plan may change. The approved check command may run. Unknown tools, writes that name no file, and connectors other than the ones in `EHAR_MCP` are refused. Helper agents are allowed and inherit the same rules. The `agy` hook also gates `exit_plan_mode`, so Neon's own plan step cannot pass without the operator's approval.

The policy is written to `project-jobs/<task>/<generation>/session-<lane>/policy.json` before the CLI starts. The hook process reads that file. The environment variable is `EHAR_POLICY`.

### 2. Before-tool hook

`agy` and `claude` do not ask before every edit, so `agent_hook.py` is a second gate inside the vendor program.

For `agy` the harness registers it in `<project>/.agents/hooks.json` for the length of the turn and removes that entry afterwards. Other entries in the file are kept. The file is excluded from the snapshot.

Before every session the harness runs the hook once with a write it must refuse. A hook that does not answer deny means the agent is not started. The hook answers deny on its own internal error. A hook that crashes or times out would otherwise let the tool through, and a `hooks.json` outside the project does not fire. The self-test and the snapshot are the counters for those two holes.

`grok` and `codex` ask before every edit and command, so the hook is not installed for them. The policy still judges the request.

### 3. Record and undo

`Snapshot` keeps a git repository under `<workspace>/snapshots`. The project's own repository, index, and branches are never used. `git` must be installed. If the record cannot be taken, the agent is not started.

Before the turn, `take` records every watched file. After the turn, every change outside the approved files is put back. The agent's version of each undone file is copied first to `project-jobs/<task>/<generation>/session-<lane>/undone`.

Files matching the project's `.gitignore` are not watched. Check byproducts are not watched either: `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `node_modules/`, `.git/`.

A chat beside a running turn uses the policy and the hook and does not take a snapshot, because it shares the folder with that turn. Writes outside the project folder are refused by the policy and the hook. The snapshot does not watch outside the project. Files the operator edits by hand during a turn count as outside changes and are put back, with the edited version kept under `undone`.

A change made by an allowed program is not seen by the first two safeguards. The approved check command runs project code. The snapshot still undoes what that program changes outside the approved files, except ignored files and check byproducts.

## Programs the builder may start

Look-only commands and the approved check are the default shell. Anything else is a program start.

The plan has a `programs` field. Approving the plan in step-by-step mode approves the programs listed there. A program the task or the plan names, and the list lacks, is refused. The build ends as Worker blocked, and the operator is asked. `/allow`, or the button on the Task page, permits it and repeats the build. A program that neither the task nor the plan names is refused without a question.

In automatic and goal mode the planner's listing is one voice and the local CPU decision model (`Qwen3-4B-Instruct-2507` via `eh.model_pass`, averaged across both option orders in ChatML format) is the second. `policy.fits` asks the local model whether the task or the plan steps require that command. Both must agree. A model that cannot run allows nothing. The threshold is one half of the probability on `allow`. An approved program runs alone. A command that chains or redirects is refused.

For unattended plans and builder reports, an independent second voice (`src/eh/reviewer.py`) compares the plan against the operator's request (before any build starts) and the builder's report against the approved plan (after the build). Local CPU models tested on 2026-12-09 (`Qwen3-0.6B`, `Qwen3-4B-Instruct-2507`, `Qwen3-8B`, and `Qwen3-30B-A3B-Instruct-2507`) did not pass the free-form plan/report review benchmark, so the reviewer runs a one-shot, read-only vendor CLI in an empty temporary folder (`EHAR_REVIEWER` overrides or `"off"` disables it).

Each decision is appended to `grants.jsonl` beside the policy file and to the task event log (`Program approved`, `Program refused`). After the build the conversation lists what was refused. A builder that could not carry a step reports `STEP NOT DONE:`, and any plan steps the reviewer flags as undone are added to the same list. While any such item exists the task is not finished, even when the check exits 0; when the check also fails, the skipped steps stay attached to the failure evidence for the next goal-mode plan.

## What the prompt contains

A planner turn starts with the role text, the plan format, the read-only limits, and, when the mode is automatic or goal, the unattended instructions. Then, when each source has something to give:

1. Standing notes from `memory.Keeper`, at most five lines, budget 2800 characters.
2. Recalled lines from the OpenSearch project memory (`memdb.recall`), at most five lines and 1500 characters. The task's own record is left out. A node that does not answer contributes no lines and the turn still starts. The event is `Memory · N recalled line(s)` or `Memory · the memory node does not answer`.
3. On a first planning turn only, places from lean-ctx (`memory.orientation`), up to 1500 characters of `file:line · symbol`.
4. The task, the current plan, the worker report, and the recent conversation.
5. When sealed rules are attached, the contract text from the verified authority. The prompt tells the planner to keep pins, paths, and approvals out of the plan text.

A builder reply may end with up to three `LESSON:` lines. The harness stores each as a lesson with confidence 0.6. The agent names the lesson. The harness is the writer. See [09-memory.md](09-memory.md).

## After the agent stops

The harness runs the check command itself, in the project directory, as the operator's account. On Windows a bare `python3` uses the harness Python when the command is missing or points at the WindowsApps alias. The agent's report of success is not the check result.

When sealed rules are attached, a passing check (or a finished build with an empty check) is followed by a LiH verification of the project. The phase becomes Reviewing, then Gate DONE, Gate BLOCKED, or Gate ERROR. A receipt is written only when the gate allows the run. The rule checker page links the decision and the receipt.

`requires_gate` on any plan is sticky for that task. A new plan revision clears worker approval. Execution is refused while a gate is required and no authority is attached.

## How it runs

The mode is stored on the task. The browser control is **How it runs**. The terminal commands are `/auto`, `/goal`, and `/manual`.

| Mode | What the harness does |
|---|---|
| Step by step | The operator approves the plan, attaches sealed rules when they are required, and starts the builder. |
| Automatic | One pass. Plan, prepare and attach sealed rules when required, approve, build, check. Then stop with the result. |
| Goal | The same pass, repeated. After a failed check or a blocked gate the planner receives the evidence and plans again, until the check and the sealed rules pass, or the attempt budget is used. Default budget is 8. The field allows 1 to 200. |

`autopilot.decide` is a fixed table. It returns the next command, or nothing when the table has no row. It does not judge the work. The check command and the rule checker do.

Waits after a failed provider turn, in order: 20 seconds, 1 minute, 3 minutes, 10 minutes, then 30 minutes. Automatic mode gives up after four failures in a row. Goal mode gives up after twelve, which spans about five hours of subscription-limit waits.

The run stops and waits for the operator when:

- the build attempts are used
- the same failure returns four times (numbers in the text are ignored when the signatures are compared)
- the planner cannot prepare required sealed rules in two tries
- goal mode has no check command after two asks, and no sealed rules are attached
- the rule checker cannot run, twice
- the planner asks a question that an assumption cannot settle (automatic mode stops on the first question; goal mode answers one question by telling the planner to fill in an open detail without dropping or weakening anything the request asks for, and stops on the same question again or on a third question)
- the planner cannot deliver a usable plan after three tries twice in a row (retrying once with fresh sessions rather than waiting through the 5-hour outage backoff)
- the operator presses Stop

Choosing the mode again after a stop is the order to continue. A manual `/revise` or `/steer` from the operator resets the unattended attempt budget and unlocks a planner-chosen check (while keeping a `--check` explicitly fixed by the operator). Otherwise the check command is kept after the first plan. A check that cannot even start (`was not found`, `could not start`, `is not recognized`) may be cleared once so the planner can name a different command. A second command that cannot start stops the run.

Every autopilot step is an event beginning `Automatic decision`, `Automatic retry`, `Automatic mode finished`, or `Automatic mode stopped`, and a Harness line in the conversation. The Inside decisions page lists those lines under **Decisions the harness took for you**.

## Accounts

`src/eh/accounts.py` reports four providers. The harness never reads a password or a token. **Sign in** opens the vendor CLI in its own console. That CLI opens the browser and keeps the login in its own store.

| Id | Program | Sign-in status | Sign-in command |
|---|---|---|---|
| `agy` | Google Antigravity | `agy usage` | `agy acp --login` |
| `grok` | Grok | No headless query. Checked when a task starts. A finished session in this project is shown as signed in | `grok login --oauth` |
| `codex` | Codex | `codex login status` | `codex login` |
| `claude` | Claude | `claude auth status` | `claude auth login` |

`GET /accounts` caches the probe for 60 seconds. `?fresh=1` and the **Check again** button bypass the cache. `POST /login` with `{"provider": "<id>"}` starts the vendor window.

## Under the hood

`GET /inside` is read-only. `src/eh/inside.py` builds it from the task, the session policy files, the event log, the keeper, and `memdb.status`. The four pages are described in [04-operator-surfaces.md](04-operator-surfaces.md).

The connector offered to every session is the `eh` server from `EHAR_MCP`, which the cockpit sets to `scripts/eh_mcp.py --stdio` for this workspace, demo, and run. The sealed routes an agent can call are in `src/eh/sealed/routes.json`. The sentences on the Inside connector page are the `ROUTES` table in `inside.py`. `draft.route` is sealed false and always refuses. Agent calls are recorded from 7 December 2026 on.

## Records on disk

| Path under the workspace | Contents |
|---|---|
| `operator.sqlite3` | Drafts and the project tables: `project_runs`, `project_messages`, `project_rounds`, `project_turns`, `project_sessions`, `project_events`, `project_agents` |
| `memory.sqlite3` | Standing notes |
| `snapshots/.git` | The file record used to undo a turn |
| `project-jobs/<task>/<generation>/session-<lane>/` | `policy.json`, `grants.jsonl`, hook log, `undone/` |
| `project-jobs/<task>/Task-<id>.md` | Readable brief and plan, from `session_files.write_task_record` |
| `enforcer-project.json` | Binding of project, workspace, and demo. Format `enforcer-project-v1`. Protocol constant `13` |

Launching `ehar` in a folder that already contains `enforcer-project.json` reopens that project. A dedicated planning folder can hold the binding while the editable project stays separate. Sealed authority stays outside the editable project.
