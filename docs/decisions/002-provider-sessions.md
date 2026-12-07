# 002 · Agents run in their own CLI sessions (2026-12-07)

Replaces the tool path of 001. The paragraph in 001 that says `agy` has no pre-tool hook is out of date.

## Decision

Each planner and builder turn is a live session in the vendor's own CLI, under the operator's subscription login. The CLI runs its own tools. The harness streams the session, judges every tool request and undoes file changes outside the approved plan. Hermes no longer executes tools. It remains only as the terminal shell that hosts the `ehar` terminal view.

## How each CLI is driven

| CLI | Protocol | Start | Continue | Who asks before a tool |
|---|---|---|---|---|
| `agy` 1.5.25 | Agent Client Protocol on stdio | `agy acp --cli_dir_name enforcer-harness` | `session/resume` | Shell and connector tools ask. File tools do not, so a before-tool hook covers every tool |
| `grok` 1.0.104 | Agent Client Protocol on stdio | `grok --permission-mode default agent stdio` | `session/resume` | Every edit and command asks |
| `codex` 0.174.0 | app-server JSON-RPC | `codex app-server`, read-only sandbox, approval `untrusted` | `thread/resume` | Every file change and command asks |
| `claude` | stream-json with the stdio permission tool | `claude -p --input-format stream-json … --permission-prompt-tool stdio` | `--resume` | Every write and command asks, plus a before-tool hook |

## Three layers, so nothing depends on one

1. **Rules of the turn** (`src/eh/policy.py`). Read turn: no file changes, only look-only shell commands. Write turn: only the files of the approved plan, plus the approved check command. Unknown tools, writes that name no file and connectors other than `eh` are refused.
2. **Before-tool hook** (`src/eh/agent_hook.py`) for `agy` and `claude`. For `agy` it is registered in `<project>/.agents/hooks.json` for the length of the turn and removed afterwards. Other entries in that file are kept. It also gates `exit_plan_mode`, so Neon's own plan step cannot pass without the operator's approval, and it gates helper agents.
3. **Snapshot and undo** (`src/eh/snapshot.py`). Before each turn the project is recorded in a git store under the records folder. After the turn every change outside the approved files is put back, and the agent's version is kept under `project-jobs/<task>/<turn>/session-<model>/undone`.

## Measured on this machine

- All four CLIs: streamed text, remembered a code word across a resumed session, write refused in a read turn, shell workaround refused, only the approved file written in a write turn.
- `agy` hook: denies `write_file`, `run_command` and `exit_plan_mode`; covers helper agents; inherits the harness environment marker.
- `agy` hook weaknesses: a hook that crashes or times out lets the tool through, and a `hooks.json` outside the project does not fire. Countered by a hook that answers deny on any internal error, a self-test before every session that must be refused or the agent is not started, and layer 3.
- Grok ends its turn when a tool is refused. The harness sends the reason and lets it finish, up to five times.

## Limits

- A change made by an allowed program is not seen by layers 1 and 2. The approved check command runs project code. Layer 3 still undoes what it changes outside the approved files, except files matching the project's `.gitignore` and check byproducts (`__pycache__`, `.pytest_cache`, `node_modules`).
- Files the operator edits by hand during a turn count as outside changes and are put back. The edited version is kept in `undone`.
- A chat beside a running turn uses the rules and the hook, but no snapshot, because it shares the folder with that turn.
- Writes outside the project folder are refused by layers 1 and 2. Layer 3 does not watch outside the project.
- Grok has no headless sign-in status. It is checked when a task starts.
