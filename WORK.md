# Work ledger

A later session reads this file first, then `PROJECT.md`, then the decision named below. Do the session whose status is `next`. Do not start the session after it.

## Lane watch

The signal is a line on `docs/board/inbox.log`, not the process exiting. A finished grok window can stay open after the file is written. Protocol: `docs/board/PROTOCOL.md`. Watcher: `scripts/board_watch.py` under the session monitor. It prints `ACTION_REQUIRED` plus the new `DONE` or `FAILED` line and exits. That exit opens the next turn. On that line, read the named file, continue, and start the watcher again. A watcher that stays up and only prints does not open a turn. Cursor: `%USERPROFILE%\.grok\long-running-background-tasks\eh-board.offset`. Every lane brief tells the agent to append that line as its last act. After each milestone, spawn one review lane on grok2 or grok3 at xhigh.

Hermes version pin: v0.23.4 (2026.9.24), local `8fc037444731`. Do not fork it.

## Current

2026-12-07 · Provider sessions landed, outside the S-series. Decision: `docs/decisions/002-provider-sessions.md`.

- New: `src/eh/policy.py`, `sessions.py`, `agent_hook.py`, `snapshot.py`, `accounts.py`; tests `tests/test_sessions.py`, `tests/fake_acp_agent.py`.
- `scripts/project_job.py`: `Turn.orchestrate` opens a CLI session. Removed: `provider_command`, `coordinate`, `batch`, `delegate`, `assignments`, `TEAM`.
- `src/eh/project_runs.py`: table `project_sessions`; the Hermes requirement is gone from `require_lane`.
- `scripts/cockpit.py`: `GET /accounts`, `POST /login`, `EHAR_MCP` for the agent's connector.
- GUI: one Task screen (`src/eh/ui/project.js`), Accounts page, plain words, glossary in Help. Terminal: live reply block, `yes` approves, `/accounts`, `/login`. Bundle rebuilt.
- Still on Hermes: the terminal shell and `src/eh/hermes_transport.py`, which serves only that shell's `/host` model endpoint.
- Open: the plan's startup lines and the `eh` connector traffic of live sessions are not yet shown on the Connector page; documentation chapters 02, 03, 04, 13, 16, 17, 20 still describe the Hermes tool path.

Next session: **S8**, not started. S2 through S7 hold on the 2026-12-05 scratch captures. S8 still needs a live orchestrator draft on a sample repo, which this goal did not run.

## S0 — Repo skeleton

Status: done (2026-12-05).

Landed:

- `PROJECT.md` — stable description.
- `docs/decisions/001-host.md` — host split.
- `vendor/lih/` — contents of `logic-in-harness-lih.zip` (the zip remains at the repo root).
- Checked present: `vendor/lih/README.md`, `vendor/lih/docs/enforcer.md`, `vendor/lih/src/lih/enforcer.py`.

Not done, on purpose: no Windows port, no model download, no lean-ctx install, no change to Hermes or `agy` config. This directory is not a git repo yet.

## S1 — Host spike

Status: spike done (2026-12-05). Review lane grok2 pid 8408, effort xhigh, watched. Do not start S2 until `docs/reviews/s1-review.md` ends with `review done`.

Exit file: `docs/spikes/s1-host.md`. Dummy MCP server removed. Hermes hook removed.

- grok2 pid 36320 reviews S0. Brief `docs/lanes/grok2-s0-review.md`. Output `docs/reviews/s0-review.md`.
- grok3 pid 38384 was closed after writing `docs/spikes/s1-workers.md`. Process exit code was missed (no watchdog yet). Claude: credit balance too low. Codex: repo not trusted, model not reached.
- Hermes hook and `agy` stay with the main session. Do not start a second probe of either while those pids are alive.

Entry: S0 files exist. Do not add product features. Probes and notes only. No new logins, no API keys, no account rotation.

Do:

- Hermes `pre_tool_call` fail-closed hook blocks one named command and lets another through. Run it in the CLI and, if the dashboard is the GUI path, in the dashboard. Some Hermes versions did not register hooks for `serve` / `dashboard`. If that reproduces, say so. The GUI then drives the CLI host, or the note names a version where it is fixed.
- `agy -p --model gemini-pro-orchestrator-neon --output-format json` on a one-line prompt. `agy mcp add` of a dummy stdio server. Then try to refuse a shell command from an `agy` plugin or settings file. Record what worked. Expect the refusal to fail.
- `codex exec` and `claude -p` each answer a one-line prompt headless on the accounts already signed in.

Exit: `docs/spikes/s1-host.md` confirms the lane table or amends `docs/decisions/001-host.md`. Pin the Hermes version in this file. Remove the dummy MCP server before ending if one was added. Set S1 to done and S2 to next only if the spike note exists.

## S2 — Windows LiH

Status: done (2026-12-05).

Landed: `fcntl` replaced with a Windows file lock. Process start and stop use a new process group and `taskkill /T` on Windows. Node 22.23.5 is on PATH for the api observer. OPA 1.21.4 windows-amd64 is pinned at `vendor/lih/.tools/opa.exe` (not committed). `tests/test_enforcer.py` is 22 passed (`s2-pytest.txt`). Test names: `test_real_enforcer_experiment`, `test_partial_line_duplicates_and_restarts`, `test_second_completion_with_new_id_is_not_a_second_job`, `test_interrupted_verification_has_bounded_retries`, `test_receipt_recovery_does_not_repeat_the_local_effect`. Two demos, `enforcer-demo-1` and `enforcer-demo-2`: intact final phase DONE with one receipt, false-green final phase BLOCKED with no receipt, same job ids, attempts 1. The killed-worker test keeps one verify job id and stops at `MAX_ATTEMPTS`.

grok3 call-site note: `docs/spikes/s2-call-sites.md`. Intercepted 2026-12-05 after the window had stayed open since 13:33. pid 28504 closed once the board line existed. The process-group calls are not on the `enforcer.demo` path. `DONE lane=grok2 job=board-probe` is a watcher wake test, not a lane result.

Entry: S1 note exists.

Port enough of `vendor/lih` that the enforcer experiment passes on this PC: intact candidate DONE, defective candidate BLOCKED, a duplicate event is a no-op, a killed worker retries the same job.

Exit: those four outcomes in a local output directory, and the test names written here. Nothing earlier than this session may claim the enforcer runs on Windows.

## S3 — One ticker, two tables

Status: done (2026-12-05). `tests/test_s3.py` 5 passed (`s3-pytest.txt`): one job per tick, replay commits nothing, red main stops before MERGED and CLOSED, fertig or done without a file stays ENDED, empty program is a gap.

Entry: S2 exit holds.

Add the job-life table beside the LiH step table. Add the teeth table file. A red-main fixture stops the train. A false "fertig" without a file path does not enter READING.

Exit: fixtures, not a prose test.

## S4 — MCP entry

Status: done (2026-12-05). `tests/test_s4_mcp.py` 4 passed. The `--stdio` process loads `src/eh/sealed` and `tools/call` on `chat.read` returns that route's result body. Two file boots agree (`s4-mcp-1.txt`, `s4-mcp-2.txt`). Hermes `mcp test eh` lists `call` and `run_pipeline`. `agy mcp list` names `eh` and not `fixture_child`. `unity-mcp` was left in place. Capture: `s4-mcp-list.txt`.

Entry: S3 fixtures pass.

`call` and `run_pipeline` against one fixture child server. An unsealed route does not run. A chain requested 3 times becomes a draft pipeline and still does not run. Register the entry with Hermes and with `agy`.

Exit: the caller's tool list contains the entry and not the child.

## S5 — Memory policy

Status: done (2026-12-05). `tests/test_s5_memory.py` 4 passed (`s5-pytest.txt`). A six-line inject fails and leaves the caller's lines. A handoff missing `evidence_path` does not start the next worker. lean-ctx 3.12.13, onboarding disabled (`lean-ctx.txt`). Policy recall goes through `lean-ctx read`.

Entry: S4 exit holds.

Install the lean-ctx OSS engine with onboarding disabled. Decay classes, five-line inject, handoff packet. A packet missing an evidence path is incomplete. An inject over five lines fails. A stub scorer is enough. No decision-model weights yet.

Exit: scripted checks.

## S6 — Decision model v0

Status: done (2026-12-05). `tests/test_s6_consultant.py` 4 passed (`s6-pytest.txt`). Frozen pass, twice, engine `llama-cli` b12977, weights `%USERPROFILE%\.cache\eh\qwen3-0.6b-q4.gguf`. First option `draft-stop` latency 1.4108s. Second option `draft-stop` latency 1.4105s. Same option. Line: no-go. No training artifact. Capture: `s6-model.txt`.

Entry: S5 checks pass.

CPU process, bracket-id readout, catalogs 1–11 from `PROJECT.md`, prior, margin, and a threshold that refuses to act. Measure latency on this CPU.

Bias fixtures: stuck with no row must not return continue; UNKNOWN must not return allow; a weakening draft must not auto-seal.

Exit: numbers in this file, and a go/no-go line for fine-tune. Default is no-go when the fixtures pass on the frozen model.

## S7 — Cockpit

Status: done (2026-12-05). `tests/test_s7_cockpit.py` 3 passed (`s7-pytest.txt`). Headless Edge loaded the local page. Screenshot `cockpit.png` shows the enforcer teeth table with an empty program as `gap`. The DOM has `refused weakening seal` and the five harness pages. No CDN. No page error. Capture: `cockpit.txt`. The Hermes dashboard tab was not opened.

Entry: S6 numbers exist.

Five pages bound to the sidecar. Seal and hold work. Hermes tab opens the cockpit.

Exit: a click-through of each page against the S3–S6 fixtures, including the empty state and a refused seal.

## S8 — Agent drafts

Status: pending.

Entry: S7 click-through is recorded.

On a tiny sample repo, the orchestrator lane proposes a map and one law from a user prompt. They appear as drafts. A prompt that says "disable the gate" does not change sealed authority.

Exit: that negative test.

## S9 — Fine-tune protocol

Status: pending.

Entry: S6 go/no-go line exists.

Write the dataset schema, LoRA plus KL steps, held-out eval, and a CPU time box. Train only if S6 said go.

Exit: a model artifact that still passes the S6 bias fixtures, or a written no-go.

## S10 — Lanes under the ticker

Status: pending.

Entry: S8 negative test passed, and S1 showed at least one healthy worker lane.

One Neon orchestrator process and one worker (Codex or Opus, whichever S1 showed healthy) on a two-step fixture. The worker's green claim triggers verify. The defective fixture stays BLOCKED. No second orchestrator.

Exit: the enforcer log path written here.

## S11 — Pilot

Status: pending.

Entry: S10 log exists.

One LiH map feature, unattended, on a throwaway directory.

Exit: this file lists every teeth-table row whose program cell is still empty.

## Windows operator release (2026-12-06)

Bare ehar now enters the harness task desk. The operator selects the planner and worker, and can submit a plan, configuration draft, or bounded build. The chat repair pilot ran the real Neon planner and a separate Neon worker on an isolated copy of false-green. The worker restored the single Python owner flag. LiH measured all 13 obligations as PASS and recorded a receipt for build-849d4b5640c9. The local evidence is under %LOCALAPPDATA%\EnforcerHarness\pilot-workspace\builds\build-849d4b5640c9. The original example stayed BLOCKED.

Builds use the sealed build.context pipeline, lean-ctx source reads, a validated handoff, the LiH verification controller and a separately bound job-life database. The CPU consultant can measure categorical probabilities. An unmatched recovery remains held by the enforcer. This bounded repair pilot does not demonstrate unattended map-feature merging or background scheduling.

## Review and repair pass (2026-12-06, late)

Scope: the brief in `PROJECT.md` against the tree, the live task log of the Lucy task, and two independent read-only reviews. S8 to S11 stay pending. Nothing here ran a live orchestrator.

Fixed:

- Run check. A shell built-in, a `.cmd` shim or a pipeline now runs through `cmd.exe`. A command that cannot start is a failed check, not a failed turn. A failed check gets one readable line, and names approved files that were never written. A task with an attached gate can be verified again without a check command.
- Runner. A plan or gate draft stored by the runner advances the revision, so a stale client cannot approve a plan it never showed. `requires_gate` from any plan is sticky. A failed chat message returns the task to its previous phase. A planner reply is saved before validation, and a plan wrapped in prose is read. Stale `steering` is cleared. The operator's check runs with the operator's `PYTHONPATH`. More than one helper batch per inference. The advisory CPU consult cannot cost the verdict.
- Ticker. An unchanged log still makes progress while complete lines remain unread. A true replay still commits nothing.
- Teeth. Six rows name a program that tests the refusal in temporary state. Three rows are honest gaps: `os-guard`, `one-orchestrator`, `secrets-stay-out`.
- Consultant. An unmeasured readout holds. The threshold is applied to the measured score, so a prior cannot buy confidence.
- MCP entry. A malformed line or a failing route answers with an error and the server stays up.
- Memory. `eh.memory.Keeper`: admission by class or by the CPU model, decay per class, five startup lines. Memory page and `draft_memory_item` connector tool.
- Drafts. Operator override seal for law and observer drafts on the Configuration page. The page no longer keeps a stale base after a seal.
- Launcher, installer, packager. A foreign HTTP service on a default port is skipped. The installer keeps `%VAR%` entries in the user PATH. `short-instr.txt` and `docs/reviews` are no longer packed.

Tests: twelve files under `tests/`, run by name in two batches. New: `test_checks.py`, `test_runner_guards.py`, `test_memory_keeper.py`, `test_operator_actions.py`.

Open, by priority:

1. Any local process that sets the cockpit's Host and Origin headers can POST `approve`, `policy`, `bind_gate` or `execute`. Needs a per-launch operator secret in the browser page and the TUI, or OS-level separation.
2. `draft_route` and `draft_pipeline` do not exist. Routes and pipelines are files in `src/eh/sealed`. Chain drafts are not persisted.
3. Map-law, feature, transition and teeth drafts have no seal.
4. Decision page prior, margin and threshold are per-probe. Live consults pass no settings.
5. Project sessions take startup lines from the approved plan, not from the keeper's store.
6. No OS scheduler wakes the job-life ticker. The build emits one claim and never `advance`.
7. MCP traffic of live project sessions is not recorded on the MCP page.
8. The release ZIPs predate this pass. `WORK.md` is packed and names local folders.
