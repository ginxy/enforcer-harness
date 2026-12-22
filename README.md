# Enforcer Harness

One unified, subscription-only agent harness combining deterministic enforcement (`12/12` zero-gap executable Teeth), OPA/LiH SHA-256 sealed verification, embedded Zero-JVM Hybrid RRF memory, a local CPU Jev decision consultant (`Qwen3-4B-Instruct-2507`), and a single synchronized loopback daemon shared by the Native Textual Cockpit TUI, Rich Inline REPL, and Browser Cockpit GUI.

## Subscription-Only Principle
- Runs strictly through local vendor subscription CLIs (`agy`, `grok`, `codex`, `claude`) — zero API keys are read, stored, or sent.
- Automatically detects signed-in CLIs and defaults to verified signed-in `agy` lanes (`neon` planner / `neon-worker` builder) instead of guessing an unauthenticated CLI.
- When only one CLI is signed in (such as `agy`), the second-voice reviewer automatically picks a cross-family model on that CLI (`claude-opus-5-5-high` vs `gemini-pro-orchestrator-neon`).
- Refuses API-key-authenticated `claude` logins explicitly.

## Install Globally on Windows
```powershell
.\scripts\install.ps1
```
This syncs `.venv`, verifies pinned `.tools\opa.exe`, compiles `ehar.exe` into `%LOCALAPPDATA%\EnforcerHarness\bin`, sets `EHAR_ROOT`, configures the single sealed `eh` MCP server in `~/.gemini/config/mcp_config.json`, and cleans up any legacy `EnforcerHarnessV3` install.

## Quick Start
```powershell
ehar                  # Native Textual 6-Tab Cockpit TUI (auto-starts/reuses daemon)
ehar --inline         # Lightweight Rich streaming scrollback REPL
ehar gui              # Synchronized Browser Cockpit GUI (interactive SVG flow DAG)
ehar status           # Workspace, default lanes, CPU consultant, and latest task status
ehar teeth            # Execute and verify all 12/12 refusal programs (0 gaps)
ehar accounts         # Probe installed subscription CLIs and live quota windows
ehar diff             # Working-tree diff (in-scope vs unscoped) and reverted undone/ files
ehar audit            # Verify tamper-evident SQLite hash-chained audit ledger
ehar models --discover # Discover available models from installed CLIs
ehar stop-daemon      # Cleanly stop a background daemon kept alive for active runs
```

## Task Flow
One prompt line works across the CLI, TUI, and Browser Cockpit:
1. A plain request plans read-only and waits. Nothing edits files until `/approve` (or clicking **Approve & Build**).
2. `/auto <request> [--check <cmd>]` and `/goal <request> --check <cmd>` run unattended via the deterministic autopilot. The independent check command (or SHA-256 sealed gate) — never the model — decides acceptance.
3. Interventions: `/approve`, `/revise <note>`, `/steer <correction>`, `/ask <question>`, `/allow <program>`, `/check <cmd>`, `/gate [require|prepare|attach]`, `/planner <lane>`, `/worker <lane>`, `/manual`, `/stop`, `/remember <note>`, `/theme <name>`, `/gui`.

## 6 Synchronized Cockpit Views (Browser GUI & Textual TUI)
1. **Task & Flow**: Interactive SVG workflow DAG, rounds timeline, safeguard mini-tiles, Now banner with contextual actions, plan card, voice-filtered conversation, live SSE stream, and turn inspector.
2. **Diff & Scope**: Color-coded in-scope vs unscoped diffs plus reverted `undone/` snapshots.
3. **Safeguards & Teeth**: Turn Policy, fail-closed PreToolUse Hook, Git Snapshot Undo, live refusal feed, and executable `12/12` Teeth table.
4. **Rules, Drafts & MCP**: SHA-256 sealed gate management, Draft / Preview / Monotone-Seal workbench, and single-server sealed MCP (`eh`) route table + probe.
5. **Memory & Consultant**: 5-line Keeper standing notes, Zero-JVM SQLite FTS5 BM25 + Cosine RRF project memory, and local `Qwen3-4B-Instruct-2507` CPU Jev consultant (11 catalogs, `acceptance: null`).
6. **Accounts & Audit**: Subscription CLI status, quota limits, lane circuit breakers, model discovery, and tamper-evident hash-chained audit ledger.
