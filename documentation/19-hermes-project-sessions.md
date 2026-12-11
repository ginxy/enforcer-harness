# 19 — Migration From v1 Hermes Shell to v2 Native Terminal Cockpit

> **Superseded in Enforcer Harness v2**: This chapter originally documented v1's patched Hermes Node/Ink terminal shell (`integrations/hermes/project-tui`) and `ehar chat` draft profile. Enforcer Harness v2 **completely removes the Hermes dependency**. Read [22-native-terminal-cockpit.md](22-native-terminal-cockpit.md) and [../docs/decisions/003-native-textual-harness.md](../docs/decisions/003-native-textual-harness.md) for the current terminal architecture.

## Why v2 Eliminated Hermes

1. **Zero double-hop detachment**: In v1, the operator typed into a patched Node/Ink Hermes CLI that proxied over a fake local `/host` OpenAI endpoint into `scripts/cockpit.py`, which then spawned real vendor CLIs (`agy`, `grok`, `codex`, `claude`). In v2, the native Python Textual Cockpit (`src/eh/tui/`) and Rich Inline CLI (`src/eh/inline_cli.py`) connect straight to `scripts/cockpit.py` over persistent Server-Sent Events (`GET /events`) at `< 80 ms` latency.
2. **Sub-second startup with zero Node/Hermes setup**: No `hermes profile create`, no `hermes config set`, no React/Ink bundle rebuild, and no forced browser pop-up on launch.
3. **Full feature parity with the Browser GUI**: Live working-tree Diff & `undone/` viewer (`Alt+2` / `ehar diff`), built-in Draft / OPA Preview / Monotone-Seal workbench (`Alt+4`), 11-catalog `Qwen3-4B-Instruct-2507` CPU Consultant probe (`Alt+5`), `@file` fuzzy picker, floating `/` autocomplete, and 10 live switchable themes (`obsidian-iris` default, `F6` / `/theme`).
4. **Native subscription operator assistant (`ehar ask`)**: Replaces `ehar chat` using `src/eh/draft_assist.py` (`POST /assist`) without Hermes.
5. **Smart background daemon retention**: Pressing `Ctrl+Q` while a turn or `/auto`/`/goal` loop is active keeps `cockpit.py` alive in the background so you can detach and reattach cleanly (`ehar stop-daemon` stops it explicitly).

## Command Migration Map (v1 → v2)

| v1 Command | v2 Replacement |
|---|---|
| `ehar` (Hermes TUI + browser pop-up) | `ehar` (Native Textual Cockpit TUI, `< 0.4 s`, add `--browser` if you also want the web tab) |
| *(none)* | `ehar --inline` (Direct Rich scrollback CLI right inside PowerShell) |
| `ehar chat` / `ehar --ask "..."` | `ehar ask "..." --run <name>` or Tab `[4] Rules, LiH & Drafts` |
| *(none)* | `ehar diff` / `Alt+2` (Live `in_scope` vs `unscoped` + `undone/` diff viewer) |
| *(none)* | `F6` / `/theme <name>` / `ehar --theme <name>` (10 curated themes, default `obsidian-iris`) |
| `ehar gui` | `ehar gui` (unchanged — synchronized Browser Cockpit) |
| `ehar build ...` | `ehar build ...` (unchanged — sealed-copy build & LiH verification runner) |
