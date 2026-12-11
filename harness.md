# Enforcer Harness v2 — Complete Technical Handbook

> **Interactive Web Documentation**: Open [documentation/html/index.html](documentation/html/index.html) (clickable 6-Tab TUI & Browser simulator, theme previewer, 5 live stories, CLI/hotkey search, Teeth matrix) or [harness-diagram.html](harness-diagram.html) (interactive architecture & dataflow blueprint). Both work **100% offline with zero external CDNs**.

---

## 1. What Enforcer Harness v2 Is

Enforcer Harness v2 is a **local-first Windows AI coding governance harness** built around one strict engineering invariant:

> **Agents can plan, discuss, draft configuration, and edit files inside an approved scope — they can never declare a rule satisfied, weaken a sealed authority, or self-certify PASS.**

The operator works in a **sub-second Python Textual 6-Tab Terminal Cockpit** (`src/eh/tui/`, default theme **`obsidian-iris`**, 10 live switchable themes via `F6` / `/theme`) or a **Rich Inline Streaming CLI** (`src/eh/inline_cli.py`). Both talk to the same loopback control plane. The harness is:

1. **Subscription CLI Logins (Zero API Keys in Repo)**: Live sessions in `agy` (Antigravity ACP), `grok` (Grok ACP), `codex` (Codex app-server), and `claude` (Claude stream-json) via `src/eh/sessions.py` and `src/eh/accounts.py`.
2. **Three-Layer Live Turn Safeguards**: Wire-level `Policy` (`src/eh/policy.py`), self-tested fail-closed `PreToolUse` hook (`src/eh/agent_hook.py` for `agy` & `claude`), and out-of-tree Git `Snapshot` + `undone/` rollback (`src/eh/snapshot.py`).
3. **Real-Time SSE Streaming & Live Diff (`GET /events`, `GET /diff`)**: Sub-80 ms push streaming to TUI and Inline CLI, plus working-tree diffs categorized `in_scope` vs `unscoped` and reverted `undone/` diffs (`src/eh/diff_view.py`).
4. **Logic in Harness (`vendor/lih`) & Pinned OPA (`opa.exe`)**: Immutable SHA-256 pinned authorities, fresh observers, deterministic Rego verdicts (`PASS`, `FAIL`, `UNKNOWN`, `ERROR` strictly distinct), atomic `state/receipt.json` written only when `allow == true`, and monotone prerequisite-only draft sealing (`src/eh/drafts.py`).
5. **Dual SQLite Controllers & 9-Row Teeth Table**: LiH Step Enforcer (`controller.sqlite3`) + prefix-hashed Job-Life Ticker (`eh.sqlite3`, `src/eh/ticker.py`) + 9-row `src/eh/teeth.json` (6 active refusing test programs + 3 explicit visible gaps: `os-guard`, `one-orchestrator`, `secrets-stay-out`).
6. **Unattended Autopilot (`/auto` & `/goal`) + Second-Voice Reviewer**: Fixed decision table (`src/eh/autopilot.py`) ticked every 2 seconds, locked operator `--check`, repeat failure halting, plus independent second-voice vendor CLI review (`src/eh/reviewer.py`, `REVIEW CONCERN:` triggers replan).
7. **Local CPU Jev Decision Consultant (`Qwen3-4B-Instruct-2507`)**: Warm `llama-server.exe` (`CONTEXT_SIZE = 16384`, `IDLE_SECONDS = 90.0`, dynamic threads `min(16, max(4, cpu_count // 2))`) in `src/eh/model_pass.py` powering 11 Jev catalogs (`src/eh/consultant.py`) and dual-order unbiased program authorization (`policy.fits`). Never emits `PASS`.
8. **Three-Tier Memory & Single Sealed `eh` MCP**: 5-line/2800-char fail-closed `Keeper` standing notes (`memory.sqlite3`), local OpenSearch 3.9.0 hybrid BM25 + neural RRF (`src/eh/memdb.py`, `127.0.0.1:9210`, `all-MiniLM-L6-v2`), `lean-ctx` exact read-back & code navigation, and single sealed `eh` MCP server (`scripts/eh_mcp.py`: `call`, `run_pipeline`).
9. **Synchronized Browser Cockpit (`src/eh/ui/`) & Draft Assistant (`src/eh/draft_assist.py`)**: Full web UI on `127.0.0.1:8765–8775` (`PROTOCOL = 13`) plus `ehar ask` / `POST /assist`.

---

## 2. Architecture & Process Map

```text
Operator
  +-- ehar.exe (launcher/Program.cs) -> scripts/ehar.py
        |
        +-- scripts/cockpit.py (127.0.0.1:8765..8775, ThreadingHTTPServer daemon_threads=True, PROTOCOL = 13)
        |     |-- GET /events    -> Real-time SSE stream (< 80 ms push, heartbeat keepalives)
        |     |-- GET /diff      -> Working-tree in_scope/unscoped + undone/ reverted diffs (diff_view.py)
        |     |-- POST /project  -> Runs.command (plan, discuss, revise, ask, steer, execute, check, stop, gate, mode)
        |     |-- POST /assist   -> Subscription draft assistant (draft_assist.py)
        |     |-- POST /shutdown -> Graceful daemon shutdown (ehar stop-daemon)
        |     |-- Browser GUI    -> src/eh/ui/ (Task, Accounts, Under the hood, Help)
        |     |-- Daemon Thread 1: autopilot.tick() every 2 seconds
        |     +-- Daemon Thread 2: memdb.boot() (OpenSearch 3.9.0 on 127.0.0.1:9210 unless EH_MEMDB=0)
        |
        |-- Textual Cockpit TUI (default · src/eh/tui/)
        |     6 Tabs: [1] Task  [2] Diff & Scope  [3] Safeguards  [4] Rules/LiH/Drafts  [5] Memory/CPU  [6] Accounts
        |     Themes: obsidian-iris (default) + 9 curated presets (F6 / /theme / --theme)
        |
        +-- Direct Rich Inline CLI (src/eh/inline_cli.py)
              ehar --inline | status | diff | accounts | login | plan | auto | goal | ask | stop-daemon
```

---

## 3. Live Turn Lifecycle & Concurrent Interaction

1. **Read-Only Planning (`plan` / `/revise`)**: Runs the planner CLI with write tools refused. Returns structured JSON (`goal`, `steps`, `files`, `obligations`, `check`, `programs`, `requires_gate`).
2. **Interactive Discussion & Plan Changes**:
   - While `Plan ready`, ordinary text posts `discuss` (answers questions without losing the plan).
   - `/revise <text>` (or `Ctrl+R`) updates the plan and bumps `revision` (preventing stale approvals).
   - `/test <cmd>` (or `Ctrl+T`) overrides the independent check command.
3. **Scoped Build (`yes` / `Ctrl+Y`)**: Locks a write `Policy` strictly to `files[]`, installs and self-tests `agent_hook.py` (for `agy`/`claude`), captures an out-of-tree Git `Snapshot`, runs the builder, restores any unauthorized disk writes into `undone/`, and executes the check command independently.
4. **Talking During an Active Build (`ask`) vs Interrupting (`/steer`)**:
   - Typing ordinary text while `Executing` dispatches a **concurrent read-only `ask`** to the orchestrator — you get live answers while the builder keeps running undisturbed.
   - Typing `/steer <text>` (or `Ctrl+S`) cancels the active turn cleanly and starts Round `N+1` with your new direction.
5. **Unattended `/auto` and `/goal` Modes**:
   - `/auto [REQUEST] [--check CMD]` runs one complete pass without manual clicks.
   - `/goal [N] [REQUEST] [--check CMD]` loops up to `N` build attempts (default 8, max 200), feeding failure evidence to the planner, preserving any operator `--check` (even if the planner tries to weaken it), gating extra programs through dual-order `Qwen3-4B-Instruct-2507` `policy.fits`, reviewing plans/reports via `reviewer.py`, and halting after 4 identical failure signatures.
   - Exiting the TUI (`Ctrl+Q`) while a turn or `/auto`/`/goal` is active automatically retains the background cockpit daemon so unattended runs keep progressing.

---

## 4. Verification Suite (21 Test Files + 22 LiH Enforcer Tests)

Run all automated suites offline with zero API calls:

```powershell
# 1. Vendored LiH Windows Step Enforcer proof (22 tests)
.\vendor\lih\.venv\Scripts\python.exe -m pytest vendor\lih\tests\test_enforcer.py -q

# 2. Full Enforcer Harness v2 test suite (21 files, 181+ tests including 5 live multi-process E2E workflows)
.\vendor\lih\.venv\Scripts\python.exe -m pytest tests -q
```

Key v2 E2E coverage (`tests/test_e2e_workflows.py` + `tests/scripted_acp_provider.py`):
- Full Plan v1 → discuss → `/revise` Plan v2 → `/test` → `yes` → Snapshot `undone/` catch → Check pass → Tab `[2]` Diff verification.
- Concurrent mid-build `ask` to orchestrator while builder remains actively `Executing`.
- Mid-turn `/steer` interrupt & Round 2 replan.
- Unattended `/auto` single pass + multi-round `/goal` failure recovery with locked `--check` enforcement.
- Default `obsidian-iris` theme boot, `/theme` command switch, and `F6` Theme Picker modal.
