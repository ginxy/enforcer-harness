# Enforcer Harness v2 — Native Textual Cockpit & Direct Streaming CLI

Enforcer Harness v2 replaces the legacy Hermes terminal wrapper with a **zero-Hermes, sub-second Native Textual Cockpit TUI + Rich Inline Streaming CLI** backed by real-time Server-Sent Events (`GET /events`) and live diff/undone inspection (`GET /diff`), while preserving **100% of every non-negotiable Enforcer component**:

- **Subscription CLI Logins (Zero API Keys)**: `agy` (Antigravity), `grok`, `codex`, and `claude` run in their own live vendor sessions under your own subscriptions (`src/eh/accounts.py`, `src/eh/sessions.py`).
- **Three-Layer Safeguards**: Turn `Policy` (`read`/`write`), self-tested fail-closed `PreToolUse` hook (`agent_hook.py`), and out-of-tree Git `Snapshot` record & undo (`snapshot.py`).
- **Logic-in-Harness (`vendor/lih`) & Pinned OPA**: Immutable SHA-256 pinned authorities, sealed rules (`/gate require | prepare | review | attach`), deterministic Rego verdicts, receipts, job-life `ticker`, `teeth` table, `drafts` preview/seal, and `ehar build`.
- **Unattended Autopilot & Second-Voice Reviewer**: `/auto` (one pass) and `/goal N` (bounded retries with check locking and failure-signature halting) plus independent second-voice `reviewer.py`.
- **Local CPU Jev Decision Model**: `Qwen3-4B-Instruct-2507` via warm `llama-server.exe` across all 11 Jev catalogs (`consultant.py`), dual-order unbiased program grants (`policy.fits`), and monotone auto-seal.
- **Three-Tier Memory & Single-Server Sealed MCP**: 5-line `Keeper` standing notes, local OpenSearch 3.9.0 hybrid RRF project memory (`memdb.py`), `lean-ctx` handover byte-verification, and `eh_mcp.py` (`call`, `run_pipeline`).
- **Synchronized Browser Cockpit GUI**: Full `src/eh/ui/` web interface available anytime via `ehar gui`, `ehar --browser`, or `Ctrl+B` / `/gui`.

- **Interactive Documentation & Visual Diagrams**: Open [documentation/html/index.html](documentation/html/index.html) (clickable 6-Tab TUI + Browser simulator, theme previewer, 5 live stories, CLI/hotkey search) or [harness-diagram.html](harness-diagram.html) (offline architecture blueprint), plus the full technical handbook [harness.md](harness.md).
- **Modern Theme System (`obsidian-iris` + 10 Themes)**: Sleek dark midnight-slate & electric-iris design out of the box. Press `F6`, run `/theme <name>`, or launch with `ehar --theme <name>` to switch live across 10 curated themes (`obsidian-iris`, `tokyo-night`, `catppuccin-mocha`, `rose-pine`, `nord`, `dracula`, `flexoki`, `gruvbox`, `catppuccin-latte`, `rose-pine-dawn`), persisted automatically in `last-session.json`.

See [docs/decisions/003-native-textual-harness.md](docs/decisions/003-native-textual-harness.md) for the full comparison of Hermes, OpenCode, Pi, Goose, Toad, and Native Textual, and [documentation/22-native-terminal-cockpit.md](documentation/22-native-terminal-cockpit.md) for the complete terminal guide.

---

## Quick Start on Windows

### Install Global `ehar` Command
```powershell
.\scripts\install.ps1
```
Run `.\scripts\install.ps1` once from this repository to sync the Python environment (`textual`, `rich`, `jsonschema`, `pytest`), verify pinned OPA and Node, compile `ehar.exe` into `%LOCALAPPDATA%\EnforcerHarness\bin`, add it to your user `Path`, and set `EHAR_ROOT`.

Then open a new PowerShell in any project folder and run:
```powershell
ehar
```
- **Default (`ehar`)**: Launches the **Native Textual Cockpit TUI** immediately (`< 0.4 s`, zero Hermes dependency, no unwanted browser pop-up). Automatically selects your remembered/default installed Planner and Builder and places the cursor straight in the prompt box.
- **Inline Scrollback Mode (`ehar --inline`)**: Runs directly inside your normal PowerShell scrollback with Rich streaming Markdown, Plan Card panels, and inline diff summaries.
- **Browser Cockpit (`ehar gui` or `ehar --browser`)**: Opens the synchronized web GUI.
- **Explicit Project Folder (`ehar --project "C:\work\my-project"`)**: Targets a specific project directory without `cd`.

---

## Ergonomic Direct CLI Commands

| Command | What It Does |
|---|---|
| `ehar` | Opens the Native Textual Cockpit TUI (6 tabs + live SSE streaming + `@file` picker + `/` autocomplete) |
| `ehar --inline` | Opens the lightweight Rich scrollback REPL right in PowerShell |
| `ehar status` | Prints a formatted Rich summary of the active task, stage rail, check, and gate |
| `ehar diff` | Prints syntax-highlighted working-tree diffs (`in_scope` vs `unscoped`) and reverted `undone/` files |
| `ehar accounts` | Lists `agy`, `grok`, `codex`, and `claude` install & sign-in status |
| `ehar login <id>` | Opens the vendor CLI browser sign-in window (`agy`, `grok`, `codex`, `claude`) |
| `ehar plan "<request>"` | Starts a scoped read-only plan and streams progress inline |
| `ehar auto "<request>"` | Runs one unattended pass (plan -> gate -> build -> check) |
| `ehar goal "<request>" --attempts 8 --check "python -m pytest -q"` | Runs Goal mode until check & gate pass |
| `ehar ask "<question>" --run false-green` | Native subscription operator assistant for recorded LiH runs |
| `ehar gui` | Launches the synchronized browser cockpit |
| `ehar stop-daemon` | Cleanly stops a background cockpit daemon kept alive for unattended runs |
| `ehar build --run false-green --task "..."` | Runs the sealed-copy build & LiH verification runner |
| `ehar inspect --run false-green` | Prints the historical decision, rules, teeth, and authority pin |

---

## Keybindings Inside the Native Textual Cockpit (`ehar`)

| Shortcut | Action |
|---|---|
| `Enter` | Send prompt / type `yes` to approve a ready plan |
| `Tab` | Autocomplete `/` slash commands |
| `Ctrl+O` or `@` | Fuzzy `.gitignore`-aware project file picker |
| `Ctrl+Y` | Approve ready plan & start builder (or continue halted Goal mode) |
| `Ctrl+G` | Prepare or attach sealed LiH verification rules |
| `Ctrl+A` | Allow a requested program and retry build |
| `Ctrl+R` | Resolve blocker or revise plan |
| `Ctrl+S` | Steer (interrupt active turn and replan) |
| `Ctrl+X` | Stop active turn |
| `Ctrl+T` | Edit independent check command |
| `F2` / `F3` / `F4` / `F6` | Switch Planner / Switch Builder / Switch Mode (`Step-by-step`, `Auto`, `Goal`) / **Theme Picker Modal (10 themes)** |
| `F5` | Re-run independent check or refresh current tab |
| `Ctrl+\` | Toggle Live Tool & Safeguard right-hand split feed |
| `Alt+1` .. `Alt+6` | Jump tabs: `1 Task` · `2 Diff` · `3 Safeguards` · `4 Rules/LiH` · `5 Memory/CPU` · `6 Accounts` |
| `Ctrl+B` | Open synchronized Browser GUI |
| `Ctrl+Q` | Quit terminal (keeps background cockpit alive automatically if a turn or `/goal` is active!) |
