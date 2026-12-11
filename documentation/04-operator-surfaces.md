# Operator surfaces (v2)

Three synchronized surfaces share one live task state over `scripts/cockpit.py`:

1. **Native Textual Cockpit TUI (`ehar`, default)** — 6-tab terminal cockpit with real-time SSE streaming (`GET /events`), `obsidian-iris` + 10 switchable themes (`F6` / `/theme`), Live Diff & `undone/` inspector (`Alt+2`), `@file` fuzzy picker, floating `/` autocomplete, and built-in Draft/Preview/Seal + Qwen3-4B Consultant workbenches. See [22-native-terminal-cockpit.md](22-native-terminal-cockpit.md).
2. **Direct Rich Inline Streaming CLI (`ehar --inline`, `status`, `diff`, `plan`, `auto`, `goal`, `ask`, `accounts`)** — zero fullscreen takeover, runs cleanly inside your native PowerShell scrollback buffer.
3. **Browser Cockpit GUI (`ehar gui`, `ehar --browser`, or `Ctrl+B` / `/gui`)** — full web interface in `src/eh/ui/`.

Open [html/index.html](html/index.html) for the interactive visual guide (including a clickable 6-tab TUI + Browser simulator). [20-gui-field-guide.md](20-gui-field-guide.md) is the browser tour as prose. The mechanism of a turn is [21-live-turns.md](21-live-turns.md).

The header has three buttons and a menu.

| Control | Page id | What it shows |
|---|---|---|
| Task | `Project` | The live task |
| Accounts | `Accounts` | Which vendor CLIs are installed and signed in |
| Help | `Help` | The glossary, unattended mode, and the terminal reminder |
| Under the hood | the five pages below | The task's rules, decisions, connector, memory, and rule checker |

The evidence-run selector is hidden. The live pages follow the selected task. Recorded demo evidence (`intact`, `false-green`) opens from the rule checker, inside **Inspect recorded evidence**.

`src/eh/ui/index.html` loads `/style.css`, `/guide.js`, `/flow.js`, `/project.js`, `/inside.js`, and `/app.js` from the cockpit origin. No CDN, no bundler.

## Task

`project.js` draws one screen.

The left column is the task picker, **New task**, **Where this task stands** (Plan, Approve, Build, Check), and **Rounds**. A round is one pass from a plan to its outcome. The running round shows the live phase. Earlier rounds fold to one line.

The right column, top to bottom:

1. **Now.** One sentence for the phase and the single next action. The tone is work (an agent is busy), you (your turn), bad (something failed), or done.
2. **Conversation.** Filters: Everything, You, Planner, Builder, Harness. Each agent turn can be opened to read the prompt the harness sent and the reply that came back (`GET /turn`).
3. **How it runs**, above the message box. Step by step, Automatic, or Goal. Goal shows **Build attempts at most** (1 to 200, default 8) and, before the task exists, an optional check command. Ctrl+Enter sends.
4. **Step-by-step log.** Tool lines, refusals, undos, the check, the gate.
5. **Settings.** Planner, builder, check command, sealed rules, and **Open this task in the terminal**.

The send button posts `plan` when there is no task, `ask` while a phase is busy, `revise` when the planner asked a question or the last turn died before a plan existed, and `discuss` otherwise. **Stop it and replan with this** posts `steer`.

Phases the screen names:

| Stored phase | Words on the screen |
|---|---|
| Planning | Planning |
| Discussing | Answering you |
| Executing | Building |
| Checking | Running the check |
| Reviewing | Verifying against the sealed rules |
| Plan ready | Plan ready for your approval |
| Plan needs input | The planner has a question for you |
| Worker finished | Built · not checked yet |
| Worker blocked | The builder is stuck |
| Check passed | Check passed |
| Check failed | Check failed |
| Gate DONE | Verified |
| Gate BLOCKED | Verification failed |
| Gate ERROR | Verification could not run |
| Failed | The turn failed |
| Stopped | Stopped |
| Interrupted | Interrupted |

`GET /project` returns the snapshot. `POST /project` with `action` runs `Runs.command`. Actions include `plan`, `discuss`, `revise`, `ask`, `steer`, `execute`, `check`, `stop`, `switch`, `mode`, `prepare_gate`, `bind_gate`, `require_gate`, `resolve`, and `autopilot`. A stale revision is rejected. The client must show the plan it approves.

While a phase is busy the page polls about once a second. A heartbeat older than 10 seconds is marked stale. A lost turn becomes Interrupted.

Opening `/?run=false-green&exercise=repair` still prefills the repair sentence on the older task form. The Task page itself starts empty until a task exists. The repair story in the HTML picture uses the same sentence.

## Accounts

Four cards, from `eh.accounts`: Google Antigravity, Grok, Codex, Claude. Each card shows installed or not, signed in or not, the models that use that CLI, and a button that posts `POST /login`. Grok cannot report sign-in until a session in this project has finished. Details are in [21-live-turns.md](21-live-turns.md).

## Under the hood

`inside.js` loads `GET /inside` and redraws when the task, the phase, the decision count, or the memory node changes. Typing in a note field suppresses that redraw.

### Rules in force

The rules of the current or latest turn: files that may change, commands that may run, connectors, helper agents, and the refusal line. Then the three safeguards with counts for this task. Then the check command and the sealed rules, with each rule's statement, observer, and result. Then every turn of the task, oldest last.

### What the agents did

Counts for Allowed, Refused, Put back, and Connector calls. A second table lists the harness's own automatic decisions. The event list can be filtered to refused and put-back rows. The newest 200 decision lines are shown.

### Connector (MCP)

States whether this window started the `eh` server. Lists every sealed route and whether it works for this task. Lists connector calls and how many times the harness itself read the approved plan back (`Handover integrity verified`).

### Memory and lean-ctx

Four blocks, in the order an agent meets them:

1. The lane's own resumed conversation.
2. Up to five notes the planner put in the plan.
3. Standing notes. Remember and Forget call `memory-admit` and `memory-forget`.
4. Project memory. Search, add, and forget call `GET /memory` and `POST /memory`. **Start the memory node** posts `{"action":"start"}` when OpenSearch is installed and the node is down.

lean-ctx is the last card: installed or not, what it reads, and the binary path.

### Rule checker

The top card follows the live task: project folder, task text, gate sentence, rule diagram (`flow.js`), activity, and links to the decision and the receipt when those files exist.

**Inspect recorded evidence** loads `GET /api` for the run named in the URL (default `intact`). That panel is the historical LiH track, the job-life track, and the teeth table. A Draft button there opens the Configuration editor for that one item. Configuration is not in the header menu. The editor, the preview, and the seal rules are [11-drafts-preview-seal.md](11-drafts-preview-seal.md).

Logic, Contract map, MCP, Memory, and Decision remain implemented in `app.js` and are not on the current menu. Their behavior is unchanged and is still described in chapters 06, 08, 09, and 10. The CLI verbs `inspect`, `save`, `reopen`, `preview`, `approve`, and `feature` call the same operator.

## Help

Three cards. **The words this harness uses** is the glossary in `app.js` (`vocabulary`). **Running without you** describes `/auto` and `/goal`. **The same task in the terminal** shows the `ehar` command.

## Native Terminal Cockpit (`ehar`) & Inline CLI (`ehar --inline`)

`ehar` launches the native Python Textual Cockpit (`src/eh/tui/app.py`) connected over SSE (`GET /events`) and HTTP (`POST /project`, `GET /diff`, `POST /assist`). Hermes is no longer used.

### Six Synchronized TUI Tabs (`Alt+1` .. `Alt+6`)

| Tab | Hotkey | What It Shows |
|---|---|---|
| `[1] Task & Stream` | `Alt+1` | Elevated header, left-accent Now Banner with one-click action buttons, Plan Card, voice-filtered live conversation, Round bar, Turn raw inspector, and toggleable right-hand Live Tool & Safeguard feed (`Ctrl+\`). |
| `[2] Diff & Scope` | `Alt+2` | Syntax-highlighted working-tree diffs split into `in_scope` vs `unscoped`, plus any rogue writes caught and restored into `undone/` (`GET /diff`). |
| `[3] Safeguards` | `Alt+3` | 3-layer safeguard status (`Policy`, `PreToolUse Hook`, `Out-of-Tree Snapshot`), `Allowed / Refused / Put Back / MCP` counters, and Refused/Undone log filter. |
| `[4] Rules, LiH & Drafts` | `Alt+4` | Live sealed-rules verdicts, human-readable `gate_draft` checklist, `[Prepare Gate]` / `[Attach Gate]`, receipt viewer, 9-row Teeth Table, and native Draft / OPA Preview / Monotone-Seal workbench. |
| `[5] Memory & Consultant` | `Alt+5` | 5-line `Keeper` standing notes, OpenSearch 3.9.0 hybrid RRF search/add/node-start, and live 11-catalog `Qwen3-4B-Instruct-2507` probability probes. |
| `[6] Accounts` | `Alt+6` | Subscription CLI cards (`agy`, `grok`, `codex`, `claude`) with sign-in launcher and fresh refresh. |

### Slash Commands & Theme Controls

Type `/` for floating autocomplete (`Tab` completes, `Enter` runs) or `@` / `Ctrl+O` for `.gitignore`-aware fuzzy file mentions:

| When | Command / Hotkey |
|---|---|
| A plan is ready | `yes` or `Ctrl+Y` approves and starts the builder. Ordinary text discusses the plan. `/revise TEXT` or `Ctrl+R` requests a plan change. `/plan` prints the plan. `/builder ID` (`F3`) chooses the builder. `/test COMMAND` (`Ctrl+T`) sets the check. |
| Work is running | Ordinary text asks the orchestrator about progress concurrently (`ask`) while the build continues undisturbed. `/steer TEXT` (`Ctrl+S`) interrupts and replans. `/stop` (`Ctrl+X`) stops the turn. `/status` prints the phase. |
| Afterwards | `/check [COMMAND]` (`F5`) repeats the check. `/resolve` investigates failures. `/allow` (`Ctrl+A`) permits a requested program. `/diff` jumps to Tab 2. |
| Without you | `/auto [REQUEST] [--check CMD]` runs one pass. `/goal [N] [REQUEST] [--check CMD]` repeats up to `N` attempts (default 8) with a locked check (`--check` works anywhere in the line). `/manual` returns to step by step. `/rounds` lists rounds. |
| Appearance & Navigation | `F6` opens the Theme Picker modal; `/theme [name]` switches live across 10 curated themes (`obsidian-iris` default, `tokyo-night`, `catppuccin-mocha`, `rose-pine`, `nord`, `dracula`, `flexoki`, `gruvbox`, `catppuccin-latte`, `rose-pine-dawn`), persisted in `last-session.json`. |
| Tasks, Accounts & Daemon | `/history`, `/open N`, `/new`, `/planner ID` (`F2`), `/mode` (`F4`), `/accounts`, `/login NAME`, `/gui` (`Ctrl+B`), `/shutdown`, `Ctrl+Q` (smartly keeps background daemon alive if a turn or `/goal` is active). |
| Sealed rules & Memory | `/gate require\|prepare\|review\|attach` (`Ctrl+G`), `/memory [QUERY]`, `/remember TEXT`, `/forget ID`. |

## Native Draft Assistant (`src/eh/draft_assist.py`)

Replaces v1's separate Hermes `ehar chat` process. Ask questions about any recorded LiH evidence run (`intact`, `false-green`) or draft configuration directly via:
- `ehar ask "Why did false-green block?" --run false-green` (CLI), or
- `POST /assist` and Tab `[4] Rules, LiH & Drafts` inside the TUI.

`draft_assist.py` invokes your selected subscription CLI in strict read-only mode without Hermes and can never emit PASS or weaken a sealed authority.

## Direct CLI

One-shot JSON operator actions (do not start the long-running server):

```powershell
ehar inspect --run false-green
ehar reopen --run false-green --input draft-id.json
ehar preview --run false-green --input review.json
```

Shapes:

- reopen: `{"id":"<draft-id>"}`
- preview and approve: `{"id":"<draft-id>","base":"<base-pin>"}`
- save: `kind`, `key`, `after`, `base`

`ehar build` is the sealed-copy runner in chapter 05. `ehar gui` opens the browser without the TUI. `ehar --inline`, `ehar status`, `ehar diff`, `ehar plan`, `ehar auto`, `ehar goal`, `ehar ask`, and `ehar stop-daemon` are v2 direct CLI commands.
