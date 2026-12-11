# 003 · Replace Hermes Terminal Shell with Native Textual Cockpit & Inline Rich CLI (2026-12-10)

Supersedes the Hermes terminal-shell portion of `001-host.md` and `002-provider-sessions.md`. All provider-session safeguards, subscription logins, LiH/OPA verification, three-tier memory, single-server MCP, and local CPU Jev consultant architecture remain unchanged and non-negotiable.

## Context & Problem Statement

In Decision 001 (2026-12-05), Hermes Agent (`NousResearch/hermes-agent`) was selected as a portable tool-executing host because `agy` did not yet have a confirmed pre-tool refusal hook.

In Decision 002 (2026-12-07), live provider CLI sessions (`agy acp`, `grok agent stdio`, `codex app-server`, `claude stream-json`) plus three-layer enforcement (`policy.py`, `agent_hook.py`, `snapshot.py`) replaced Hermes's tool loop completely. Hermes remained solely as a monkey-patched React/Ink terminal shell (`integrations/hermes/project-tui/project.tsx`), creating severe friction and detachment between the operator and the CLI:

1. **Heavy external dependency & slow startup**: Launching `ehar` required a separate external `hermes` installation, spawned 5+ slow `hermes profile/config` subprocesses on every launch, created orphaned `ehproject<hash>` profiles, and ran a dummy OpenAI loopback server (`hermes_transport.py`) solely so Hermes would boot without an API key.
2. **Polling detachment & cramped UI**: `project.tsx` polled `GET /project` every 300–1000 ms, truncated live streams into a 14-line gray box inside a static `<ProjectBar>` header that consumed half the terminal, dumped raw `JSON.stringify` outputs into a linear chat transcript, and forced a numeric `1/2/3` modal roadblock before typing.
3. **Missing operator visibility**: Unlike the Browser GUI (`src/eh/ui/`), the terminal lacked structured Plan Cards, live working-tree and `undone/` code diffs, interactive keyboard action buttons, safeguard telemetry dashboards, human-readable LiH gate review / draft-preview-seal controls, memory search/editing, and CPU Jev probability probes.
4. **Lifecycle hazard**: Closing the terminal terminated `cockpit.py` even when unattended `/goal` mode was actively running, contradicting the unattended-run design.

## Evaluation of Alternative Open-Source Harnesses Beyond Hermes

| Candidate Harness | Stack / License | Why Adopted or Rejected for Enforcer Harness |
|---|---|---|
| **Hermes Agent** (`NousResearch/hermes-agent`) | Python + Node/Ink (patched) | **Retired**. Designed as a standalone personal agent with its own profiles, skills, and API loop. Hollowing it out as a shell produced high latency, profile sprawl, and brittle `esbuild` source patches pinned to a single upstream commit. |
| **OpenCode** (`anomalyco/opencode`) | TypeScript / Bun / Go + OpenTUI (MIT) | **Not suitable as drop-in**. Requires Bun/Go toolchains (not installed on target Windows host) and owns its own direct LLM API loop and file/bash tool execution, clashing with Enforcer's core invariant that every model runs inside its vendor's own subscription CLI (`agy`, `grok`, `codex`, `claude`) under Enforcer's three safeguards. |
| **Pi** (`badlogic/pi-mono`) | TypeScript minimalist agent kernel (MIT) | **Not suitable as drop-in**. Built around a 4-tool (`read/write/edit/bash`) direct LLM loop; would require hollowing out its agent core just like Hermes to reconnect to Enforcer's Python backend and vendor CLIs. |
| **Goose** (`block/goose`) | Rust agent workbench (Apache-2.0) | **Not suitable as drop-in**. Requires Rust (`cargo`/`rustc`), owns its own LLM API execution loop, and lacks Enforcer's dual Planner/Builder scoped approval and LiH/OPA verification model. |
| **Toad** (`batrachianai/toad`) | Python + Textual ACP client (AGPL-3.0) | **Validates the exact TUI technology stack** (Python **Textual + Rich** provides flicker-free reactive terminal layouts, `@file` fuzzy pickers, and Markdown streaming on Windows), **but** Toad itself carries an AGPL-3.0 copyleft license and is a single-agent chat client lacking dual Planner/Builder plans, out-of-tree snapshot diffs, LiH rule graphs, 3-tier memory, and CPU Jev consultant controls. |
| **Native Textual 1.0 + Rich 15 Cockpit & Inline CLI** (`Textualize/textual`, `Textualize/rich`) | Python 3.13 (MIT), runs in `vendor/lih/.venv` | **Selected**. Zero external runtime dependencies (Textual 1.0 and Rich 15 are MIT-licensed Python packages), `<0.4s` cold start, full mouse + keyboard split-pane TUI + Rich inline scrollback mode, native SSE push streaming (`GET /events`), live diff & `undone/` viewer (`GET /diff`), native Draft/Preview/Seal workbench replacing `ehar chat`, and 100% preservation of every non-negotiable Enforcer component. |

## Decision

1. **Eliminate Hermes completely** from the `enforcer-harness-v2` launch path (`scripts/ehar.py`, `scripts/cockpit.py`, `scripts/package_windows.py`).
2. **Upgrade `scripts/cockpit.py`** with:
   - `GET /events?id=<task>`: Server-Sent Events (SSE) push stream delivering `<80ms` live task, stream, and safeguard updates.
   - `GET /diff?id=<task>`: Live working-tree unified diff (`in_scope`, `unscoped`, and `undone/` reverted files) via `src/eh/diff_view.py`.
   - `POST /shutdown`: Clean explicit daemon shutdown, paired with smart lifecycle retention so quitting the terminal **keeps `cockpit.py` alive** whenever a turn is busy or unattended `auto`/`goal` mode is active.
3. **Provide two tightly connected native terminal surfaces**:
   - **Native Textual 1.0 Cockpit TUI (`ehar`, `src/eh/tui/`)**: Instant zero-blocker startup (auto-selects remembered/default installed planner & builder), top pipeline rail, dynamic plain-English Now Banner with one-key action buttons (`Ctrl+Y`, `Ctrl+G`, `Ctrl+A`, `Ctrl+R`, `Ctrl+S`, `Ctrl+X`, `F5`), 6-tab split workbench (`Task & Stream`, `Diff & Scope`, `Safeguards & Activity`, `Rules/LiH & Drafts`, `Memory & Consultant`, `Accounts`), floating `/` slash-command suggestions, `@file` fuzzy picker, and Turn prompt/reply inspector.
   - **Direct Rich Inline Streaming CLI (`ehar --inline`, `ehar status`, `ehar diff`, `ehar accounts`, `ehar plan`, `ehar auto`, `ehar goal`, `ehar ask`, `src/eh/inline_cli.py`)**: Zero-alt-screen inline terminal scrollback mode for quick scriptable or REPL usage, plus `src/eh/draft_assist.py` replacing Hermes `ehar chat` / `ehar --ask`.
4. **Preserve 100% of non-negotiable Enforcer components** unchanged in semantics: subscription CLIs (`agy`, `grok`, `codex`, `claude`), 3 safeguards, autopilot/goal loop, second-voice reviewer, `Qwen3-4B` CPU Jev consultant, `vendor/lih` + pinned `opa.exe` + receipts, `Keeper` + `OpenSearch RRF` + `lean-ctx` memory, single-server sealed `eh` MCP, `ehar build`, and the Browser GUI (`src/eh/ui/`).
