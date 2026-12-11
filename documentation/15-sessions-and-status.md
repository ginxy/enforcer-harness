# Sessions and status

This document summarizes the Enforcer Harness v2 milestones and what is shipped versus still open. If anything here disagrees with the code, the code is the source of truth.

## Shipped in Enforcer Harness v2

- **Windows LiH Law Engine (`vendor/lih`)**: Windows file locking (`enforcer.locked`), process-group termination (`taskkill /T`), pinned OPA binary (`vendor/lih/.tools/opa.exe`), immutable SHA-256 authority pinning, and the intact/false-green verification demos.
- **Two Controllers & Teeth Table**: LiH step state machine (`controller.sqlite3`), Job-Life ticker (`src/eh/ticker.py`), and explicit teeth program table (`src/eh/teeth.py`, `src/eh/teeth.json`) where missing programs appear as honest gaps.
- **Single-Server Sealed MCP (`src/eh/mcp_entry.py`, `scripts/eh_mcp.py`)**: Exposes only `call` and `run_pipeline` over stdio. Unsealed routes and draft pipelines are refused.
- **Three-Tier Memory (`src/eh/memory.py`, `src/eh/memdb.py`)**: 5-line `Keeper` standing notes, OpenSearch 3.9.0 hybrid BM25 + neural RRF project memory with outbox queueing, `lean-ctx` handover verification, and a fast per-project scan circuit breaker + bounded native fallback for `project.search` and `project.map`.
- **Local CPU Decision Consultant (`src/eh/consultant.py`, `src/eh/model_pass.py`)**: Frozen `Qwen3-4B-Instruct-2507` (`Q4_K_M`) over warm `llama-server.exe` across all 11 Jev catalogs, dual-order unbiased program grants (`policy.fits`), and monotone prerequisite-only tightening auto-seal.
- **Live Vendor CLI Sessions & Three Safeguards (`src/eh/sessions.py`, `src/eh/policy.py`, `src/eh/agent_hook.py`, `src/eh/snapshot.py`, `src/eh/accounts.py`)**: Planners and builders run directly in `agy`, `grok`, `codex`, and `claude` under turn policy, fail-closed `PreToolUse` hooks, and post-turn out-of-tree Git snapshot undo.
- **Unattended Autopilot & Second-Voice Reviewer (`src/eh/autopilot.py`, `src/eh/reviewer.py`)**: `/auto` (one pass) and `/goal N` (bounded retries with check locking and failure-signature halting) paired with an independent reviewer comparing plans and builder reports against requests.
- **Zero-Hermes Native Terminal Cockpit & Inline CLI (`src/eh/tui/`, `src/eh/inline_cli.py`, `src/eh/diff_view.py`, `src/eh/draft_assist.py`)**: 6-tab Textual TUI (`obsidian-iris` + 10 themes), Rich inline scrollback CLI (`ehar --inline`, `status`, `diff`, `plan`, `auto`, `goal`, `ask`), real-time SSE `/events`, live working-tree `in_scope` / `unscoped` / `undone/` diff viewer, native Draft Workbench, and synchronized Browser Cockpit (`ehar gui`).

## Architecture Decisions

- [docs/decisions/001-host.md](../docs/decisions/001-host.md) — Original host split rationale (superseded by 002 & 003).
- [docs/decisions/002-provider-sessions.md](../docs/decisions/002-provider-sessions.md) — Live vendor sessions, three turn safeguards, and measured limits.
- [docs/decisions/003-native-textual-harness.md](../docs/decisions/003-native-textual-harness.md) — Why v2 eliminated Hermes in favor of Native Textual Cockpit + Rich Inline CLI + SSE.

## Honest Open Gaps

In `src/eh/teeth.json`, three rows intentionally remain marked as gaps (`program: ""`) until dedicated OS/runtime enforcers are wired for them:

- `os-guard`
- `one-orchestrator`
- `secrets-stay-out`
