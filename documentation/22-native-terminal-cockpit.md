# 22 — Native Terminal Cockpit & Inline Streaming CLI (Zero Hermes)

Enforcer Harness v2 replaces the legacy Hermes Node/Ink terminal wrapper with two native Python terminal interfaces built on MIT-licensed **Textual 8.2.8** and **Rich 15.0.0**, backed by real-time Server-Sent Events (`GET /events`), a working-tree & `undone/` diff engine (`GET /diff`), and a Hermes-free subscription operator assistant (`POST /assist`).

## Modern Visual Design & 10 Live Themes (`src/eh/tui/themes.py` & `theme.tcss`)

The Textual Cockpit ships with a custom modern dark theme **`obsidian-iris`** by default — deep midnight slate surfaces (`#0d1017` / `#131722` / `#1b2130`), electric iris primary (`#7c8aff`), mint-cyan accent (`#5eead4`), emerald success (`#34d399`), amber warnings (`#f59e0b`), and rose errors (`#fb7185`) — with borderless elevated containers and a sleek left-accent Now Banner that eliminates visual box-in-box clutter.

Switch themes anytime without restarting:
- Press **`F6`** to open the interactive **Theme Picker Modal**,
- Run **`/theme <name>`** in the composer, or
- Launch with **`ehar --theme <name>`**.

All 10 curated themes (`obsidian-iris`, `tokyo-night`, `catppuccin-mocha`, `rose-pine`, `nord`, `dracula`, `flexoki`, `gruvbox`, `catppuccin-latte`, `rose-pine-dawn`) persist automatically in `last-session.json`.

## Why the Terminal Feels Directly Connected

1. **Sub-Second Native Boot (Zero Hermes)**: Launching `ehar` connects straight to `scripts/cockpit.py` without installing Hermes, creating `ehproject` profiles, or hosting a dummy `/host` server.
2. **Real-Time SSE Streaming (`GET /events`)**: Task phases, live planner/builder output tokens, and tool/safeguard events push over a persistent HTTP `text/event-stream` connection at `< 80 ms` latency.
3. **Zero Startup Blocker**: Your last-used Planner and Builder are remembered (or defaulted to the first installed subscription lane) and cursor focus lands immediately in the composer. Switch Planner (`F2`), Builder (`F3`), Mode (`F4`), or Theme (`F6`) anytime.
4. **Live Diff & Undone Viewer (`Alt+2` / `ehar diff`)**: Inspect syntax-highlighted (`monokai`) unified diffs of every modified file categorized as **`in_scope`** vs **`unscoped`**, plus any unauthorized writes Enforcer caught and restored into `undone/`. Works in both Git repos and non-Git folders watched by `Snapshot`.
5. **Full 6-Tab Parity With the Browser GUI (`Alt+1` .. `Alt+6`)**:
   - **Tab 1 (`Task & Stream`)**: Dynamic left-accent Now Banner with clickable/hotkeyed action buttons, structured Plan Card, voice filters (`All`, `You`, `Planner`, `Builder`, `Harness`), Round bar, Turn raw prompt/reply inspector, and toggleable right-hand Live Tool & Safeguard ticker (`Ctrl+\`).
   - **Tab 2 (`Diff & Scope`)**: Live working-tree unified diff + `undone/` reverted-edit diff viewer.
   - **Tab 3 (`Safeguards & Activity`)**: 3-layer safeguard status (`Policy`, `PreToolUse Hook`, `Out-of-Tree Snapshot`), `Allowed / Refused / Put Back / MCP` counters, and "Only Refused & Undone" filter.
   - **Tab 4 (`Rules, LiH & Drafts`)**: Live sealed-rules DAG verdicts, human-readable `gate_draft` checklist, one-key `[Prepare Gate]` / `[Attach Gate]`, receipt/decision viewer, 9-row **Teeth Table**, and native **Draft / OPA Preview / Monotone-Seal Workbench**.
   - **Tab 5 (`Memory & Consultant`)**: 5-line `Keeper` standing notes, `OpenSearch 3.9.0` hybrid RRF project memory search/add/node-start, and live **11-Catalog `Qwen3-4B-Instruct-2507` CPU Decision Model** probability probes.
   - **Tab 6 (`Accounts`)**: Live subscription cards (`agy`, `grok`, `codex`, `claude`) with one-click browser sign-in and fresh refresh.
6. **Flexible `--check` & Unattended Modes**: Both `/auto` and `/goal` accept `--check <command>` anywhere in the command line (e.g. `/goal 4 Fix failing tests --check python -m pytest -q` or `/goal 4 --check python -m pytest -q`). Operator-supplied checks stay locked across replans so an agent can never weaken verification.
7. **Concurrent Mid-Task Chat vs `/steer`**: Typing ordinary text while a build is `Executing` dispatches a read-only `ask` to the orchestrator so you get live progress answers without disrupting the running builder. Typing `/steer <text>` (or `Ctrl+S`) cleanly cancels the active turn and opens a steered Round `N+1`.
8. **Smart Daemon Lifecycle**: Exiting the TUI (`Ctrl+Q`) or inline CLI automatically keeps `cockpit.py` detached in the background whenever a turn is busy or `/auto`/`/goal` is active. Reopening `ehar` reattaches to the live stream; `ehar stop-daemon` or `/shutdown` stops the daemon explicitly.
9. **Inline Scrollback Mode (`ehar --inline`)**: Prefer staying in your regular PowerShell buffer with zero fullscreen takeover? Run `ehar --inline` or direct one-shot verbs (`ehar status`, `ehar diff`, `ehar accounts`, `ehar login <id>`, `ehar plan "..."`, `ehar auto "..."`, `ehar goal "..."`, `ehar ask "..."`).

## End-to-End Automated Verification (`tests/test_e2e_workflows.py`)

Five multi-process E2E tests drive the full live stack (`EnforcerTuiApp` -> `cockpit.py` SSE -> `Runs` SQLite -> `project_job.py` -> `autopilot.tick` -> `Policy` -> `Snapshot` -> `scripted_acp_provider.py`):

1. `test_e2e_plan_discuss_revise_approve_build_undo_and_diff`: Full cycle of Plan v1, natural discussion without losing the plan, `/revise` Plan v2, `/test` check override, `yes` approval, scoped write + rogue `sneaky.txt` rollback to `undone/`, independent check pass, and Tab `[2]` Diff verification.
2. `test_e2e_talk_to_orchestrator_during_active_task_without_disrupting_build`: Proves concurrent `ask` answers cleanly while the builder remains actively `Executing` and finishes cleanly.
3. `test_e2e_steer_interrupts_active_turn_and_replans`: Proves mid-turn `/steer` interrupts a running turn and produces a steered Round 2 plan.
4. `test_e2e_auto_mode_and_multi_round_goal_mode`: Proves unattended `/auto` single pass AND multi-round `/goal` failure recovery while preserving a locked `--check` against a planner attempting to weaken it.
5. `test_e2e_theme_switching_via_command_and_f6_modal`: Proves default `obsidian-iris` startup, `/theme tokyo-night`, and `F6` Theme Picker modal switching.
