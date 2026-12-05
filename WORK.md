# Work ledger

A later session reads this file first, then `PROJECT.md`, then the decision named below. Do the session whose status is `next`. Do not start the session after it.

## Lane watch

Every detached lane gets a watchdog before the launcher returns. Script: `%USERPROFILE%\.grok\long-running-background-tasks\watch_lane.ps1`. It stays silent until the process exits, then prints one flushed line. The exit code is a number or the word `unknown`, never blank. `DONE` means the output file contains the done line, including when the window was closed. `FAILED` means the process exited and that line is absent. On that line, read the lane's output and continue. Do not spawn a second copy of a lane whose pid is still alive. After each milestone, spawn one review lane on grok2 or grok3 at xhigh, with this watchdog.

Hermes version pin: v0.23.4 (2026.9.24), local `8fc037444731`. Do not fork it.

## Current

Next session: **S2**, after `docs/reviews/s1-review.md` ends with `review done`. S1 spike is written. The S1 review lane is the gate.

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

Status: pending.

Entry: S1 note exists.

Port enough of `vendor/lih` that the enforcer experiment passes on this PC: intact candidate DONE, defective candidate BLOCKED, a duplicate event is a no-op, a killed worker retries the same job.

Exit: those four outcomes in a local output directory, and the test names written here. Nothing earlier than this session may claim the enforcer runs on Windows.

## S3 — One ticker, two tables

Status: pending.

Entry: S2 exit holds.

Add the job-life table beside the LiH step table. Add the teeth table file. A red-main fixture stops the train. A false "fertig" without a file path does not enter READING.

Exit: fixtures, not a prose test.

## S4 — MCP entry

Status: pending.

Entry: S3 fixtures pass.

`call` and `run_pipeline` against one fixture child server. An unsealed route does not run. A chain requested 3 times becomes a draft pipeline and still does not run. Register the entry with Hermes and with `agy`.

Exit: the caller's tool list contains the entry and not the child.

## S5 — Memory policy

Status: pending.

Entry: S4 exit holds.

Install the lean-ctx OSS engine with onboarding disabled. Decay classes, five-line inject, handoff packet. A packet missing an evidence path is incomplete. An inject over five lines fails. A stub scorer is enough. No decision-model weights yet.

Exit: scripted checks.

## S6 — Decision model v0

Status: pending.

Entry: S5 checks pass.

CPU process, bracket-id readout, catalogs 1–11 from `PROJECT.md`, prior, margin, and a threshold that refuses to act. Measure latency on this CPU.

Bias fixtures: stuck with no row must not return continue; UNKNOWN must not return allow; a weakening draft must not auto-seal.

Exit: numbers in this file, and a go/no-go line for fine-tune. Default is no-go when the fixtures pass on the frozen model.

## S7 — Cockpit

Status: pending.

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
