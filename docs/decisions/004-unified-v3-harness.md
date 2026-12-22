# 004 — Unified Enforcer Harness v3

## Context
Two parallel harness directories existed: `enforcer-harness` (v2, with vendored `vendor/lih`, `src/eh`, rich browser/TUI workflow, and git history) and `enforcer-harness-new-concept` (v3 prototype, with clean `src/enforcer` package, 12/12 zero-gap executable Teeth, embedded Zero-JVM SQLite FTS5 BM25 + Cosine RRF memory, tamper-evident hash-chained audit ledger, per-launch 256-bit bearer token daemon auth, lane quota circuit breaker, and API-key login refusal).

## Decision
1. Consolidate everything into the single `enforcer-harness` repository under `src/enforcer/`, installed globally as `ehar` (with `EnforcerHarnessV3` and `enforcer-harness-new-concept` removed).
2. Fix workflow instability root causes:
   - Auto-detect signed-in subscription CLIs (`default_lanes()` prefers signed-in `agy` `neon`/`neon-worker` instead of hardcoded `grok`).
   - Route the second-voice reviewer only to verified signed-in & healthy lanes, falling back to a cross-family model on the same CLI (`claude-opus-5-5-high` vs `gemini-pro-orchestrator-neon`) rather than hanging on an unverified CLI.
   - Synchronize the Browser Cockpit GUI, Native Textual 6-tab TUI, and Rich Inline REPL on one loopback `EnforcerDaemon` via authenticated REST + SSE (`/events`).
   - Fix `edit_file` path matching in `policy.py` so `Target` search text is never mistaken for a file path.
3. Relocate the pinned OPA binary from `vendor/lih/.tools/opa.exe` to `.tools/opa.exe` (gitignored) and remove superseded v2 directories and documents (`src/eh`, `vendor/`, `documentation/`, `PROJECT.md`, `harness.md`, `harness-diagram.html`, legacy scripts/tests).

## Consequences
- One repository, one Python `.venv`, one global `ehar` command, one sealed `eh` MCP server, and zero legacy corpses.
- Deterministic Rego evaluation via `.tools/opa.exe` works cleanly with zero vendored repository overhead.
