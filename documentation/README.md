# Enforcer Harness v2 Documentation

Open the interactive web documentation portal in a browser: **[html/index.html](html/index.html)** — styled in v2's **Obsidian Iris** palette (with 1-click Light Mode toggle), featuring an interactive 6-Tab Native Textual Cockpit simulator, theme previewer, 5 live workflow walkthroughs, searchable CLI/hotkey/slash-command table, 9-row Teeth matrix, and full chapter index. Also see the interactive architecture blueprint **[../harness-diagram.html](../harness-diagram.html)** and the single-file handbook **[../harness.md](../harness.md)**. Both webpages work **100% offline with zero external CDNs**.

Enforcer Harness v2 is a zero-Hermes local Windows operator harness combining a **Native Textual 6-Tab Terminal Cockpit (`ehar`)**, **Direct Rich Inline Streaming CLI (`ehar --inline`)**, and synchronized **Browser Cockpit (`ehar gui`)** over live subscription vendor CLIs (`agy`, `grok`, `codex`, `claude`), 3-layer turn safeguards, pinned LiH/OPA verification, local `Qwen3-4B-Instruct-2507` decision consultation, independent second-voice review, 3-tier memory, and single-server sealed `eh` MCP.

## Read This First

| Document | What It Covers |
|---|---|
| [html/index.html](html/index.html) | **Interactive v2 Web Portal**: 6-tab TUI + Browser simulator, theme previewer, 5 stories, CLI/hotkey search |
| [../harness-diagram.html](../harness-diagram.html) | **Interactive Architecture Blueprint**: Topology, Safeguards, Concurrent `ask` vs `/steer`, `/goal` loop, LiH, Memory |
| [../harness.md](../harness.md) | Complete single-file technical handbook of Enforcer Harness v2 |
| [22-native-terminal-cockpit.md](22-native-terminal-cockpit.md) | **v2 Native Terminal Cockpit & Inline CLI**: Obsidian Iris + 10 themes, SSE `/events`, Live Diff & `undone/`, E2E suite |
| [../docs/decisions/003-native-textual-harness.md](../docs/decisions/003-native-textual-harness.md) | Architecture Decision Record: Why v2 replaced Hermes with Native Textual + Rich + SSE |
| [21-live-turns.md](21-live-turns.md) | Live vendor CLI sessions (`agy`, `grok`, `codex`, `claude`), 3 safeguards, autopilot, reviewer, accounts |
| [20-gui-field-guide.md](20-gui-field-guide.md) | Written tour of every Browser Cockpit screen |
| [01-what-it-is.md](01-what-it-is.md) | Purpose, core principles, 9-row teeth model, and explicit out-of-scope boundaries |
| [02-architecture.md](02-architecture.md) | Zero-Hermes process topology, module map, trust split, write boundaries |
| [03-startup-and-processes.md](03-startup-and-processes.md) | `ehar.exe`, v2 CLI verbs/flags, HTTP + SSE `/events` + `/diff` + `/assist` + `/shutdown` (`PROTOCOL = 13`), smart daemon |
| [04-operator-surfaces.md](04-operator-surfaces.md) | 6-tab Textual TUI, Inline Rich CLI, Browser GUI, hotkeys, slash commands, native `draft_assist.py` |
| [05-build-and-verify.md](05-build-and-verify.md) | Sealed-copy `ehar build`: planner, worker, atomic `apply_edits`, LiH gate, receipt, hold |
| [06-lih-law-engine.md](06-lih-law-engine.md) | Vendored LiH: Layer A contracts, Layer B observers, pinned OPA Rego, v2 map |
| [07-two-controllers.md](07-two-controllers.md) | LiH step state machine (`controller.sqlite3`) and Job-Life ticker (`eh.sqlite3`) |
| [08-mcp-entry.md](08-mcp-entry.md) | Single sealed `eh` MCP server (`call`, `run_pipeline`), routes, pipelines, stdio protocol |
| [09-memory.md](09-memory.md) | 5-line `Keeper` standing notes, OpenSearch 3.9.0 hybrid RRF (`memdb.py`), `lean-ctx`, handoff packet |
| [10-decision-consultant.md](10-decision-consultant.md) | 11 catalogs, bias policy, warm `Qwen3-4B-Instruct-2507` CPU readout, dual-order `policy.fits` |
| [11-drafts-preview-seal.md](11-drafts-preview-seal.md) | Immutable proposals, disposable OPA preview, monotone prerequisite-only tightening seal |
| [12-stores-and-files.md](12-stores-and-files.md) | SQLite stores, build directories, evidence digests, `undone/` snapshots |
| [13-lanes-and-models.md](13-lanes-and-models.md) | Orchestrators, workers, CLI flags, `Qwen3-4B-Instruct-2507` consultant, `reviewer.py` |
| [14-windows-package.md](14-windows-package.md) | `install.ps1` (`ehar2` / `-ReplaceGlobalEhar`), portable ZIP (`textual` + `rich`), 21 pytest suites |
| [15-sessions-and-status.md](15-sessions-and-status.md) | S0–S11 ledger, live sessions, Qwen3-4B upgrade, and v2 Native Terminal Cockpit release |
| [16-trust-and-limits.md](16-trust-and-limits.md) | Enforced invariants, dual-voice grants, reviewer, and honest unclosed gaps |
| [17-source-map.md](17-source-map.md) | Complete file-by-file map of v2 |
| [18-glossary.md](18-glossary.md) | Exact definitions of every harness term |
| [19-hermes-project-sessions.md](19-hermes-project-sessions.md) | Migration map from v1 Hermes shell to v2 Native Terminal Cockpit |

## Architecture At A Glance (v2)

```text
operator
  ehar.exe  ->  scripts/ehar.py  ->  scripts/cockpit.py (127.0.0.1 · PROTOCOL 13)
                      |                        |-- GET /events (SSE real-time push < 80 ms)
                      |                        |-- GET /diff   (in_scope / unscoped / undone/)
                      |                        |-- POST /assist (Hermes-free subscription assistant)
                      |                        |-- Browser GUI (src/eh/ui/)
                      |                        |-- Autopilot tick (every 2 s) + OpenSearch RRF boot
                      |
                      |-- Native Textual Cockpit TUI (default · 6 tabs · obsidian-iris + 10 themes)
                      +-- Direct Rich Inline CLI (--inline | status | diff | plan | auto | goal | ask)
```
