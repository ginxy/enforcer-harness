# Source map

Paths are relative to the repository root. Generated caches (`__pycache__`, `.pytest_cache`) and the virtualenv are omitted. `vendor/lih` is summarized by responsibility rather than every file.

## Product entry

| Path | Responsibility |
|---|---|
| `launcher/Program.cs` | Find the checkout and Python. Quote argv. Set portable `PATH` and `PYTHONNOUSERSITE`. Wait and return the child exit code. |
| `scripts/project_job.py`, `src/eh/project_runs.py` | Live project turns, approved file scope, independent checks, and durable task history in `operator.sqlite3`. |
| `scripts/ehar.py` | Zero-Hermes CLI entry: Native Textual TUI (default), `--inline` Rich REPL, `status`, `diff`, `accounts`, `login`, `plan`, `auto`, `goal`, `ask`, `gui`, `stop-daemon`, `build`, `inspect`, `save`, `reopen`, `preview`, `approve`, `feature`. |
| `scripts/cockpit.py` | Loopback HTTP + SSE `/events` server (`daemon_threads=True`). Serves Browser UI, `/project`, `/diff`, `/assist`, `/shutdown`, `/task`, `/action`. |
| `scripts/eh_mcp.py` | Path bootstrap then `eh.mcp_entry.main`. |
| `scripts/install.ps1` | venv (`textual`, `rich`, `jsonschema`, `pytest`), OPA, Node, compile `ehar2.exe` (or `-ReplaceGlobalEhar`), user Path, `EHAR_ROOT`, `EHAR_NODE_HOME`. |
| `scripts/package_windows.py` | Build portable Windows ZIP with runtime Python (`textual`+`rich`), Node, lean-ctx, llama.cpp, and `Qwen3-4B-Instruct-2507` weights. |
| `scripts/board_watch.py` | Development wake: print one new board line and exit. |
| `pytest.ini` | `tests` on `sys.path` entries `src` and `vendor/lih/src`. |
| `short-instr.txt` | Pocket start instructions. |
| `README.md` | Operator start, first task, build command. |
| `PROJECT.md` | Design that this documentation is checked against. |
| `WORK.md` | Session ledger. |

## Sidecar `src/eh`

| Path | Responsibility |
|---|---|
| `__init__.py` | Package marker. States that this package does not grant PASS. |
| `task_desk.py` | `LANES`, `WORKERS`, headless `invoke`, `TaskDesk` lock, plan/draft/build submit. |
| `sessions.py` | Vendor session adapters: `agy` and `grok` over ACP, `codex` app-server, `claude` stream-json. |
| `policy.py` | Read and write rules for one turn. Look-only shell list. Program grants. |
| `agent_hook.py` | Before-tool hook for `agy` and `claude`. Deny on internal error. |
| `snapshot.py` | Git record outside the project. Undo of files outside the approved list. |
| `accounts.py` | Install and sign-in probes. Vendor login windows. |
| `autopilot.py` | Next command for automatic and goal mode. |
| `reviewer.py` | Independent second voice comparing unattended plans and builder reports against requests and plans. |
| `inside.py` | Read-only payload for the Under the hood pages. |
| `memdb.py` | OpenSearch project memory: boot, recall, lessons, outbox. |
| `session_files.py` | `enforcer-project.json` binding. Protocol `13`. Readable `Task-<id>.md`. |
| `project_gate.py` | Seal a gate proposal. Rule graph for the task. |
| `hermes_transport.py` | Local `/host` model endpoint for the terminal shell. |
| `gate_observer.py` | Match a proposed check (`contains`, `json`, `sha256`) when a gate is prepared. |
| `build_run.py` | Copy, pipeline, handoff, edits, LiH ticks, job-life tick, hold consultation. |
| `cockpit_backend.py` | `Operator`: bind runs, re-hash evidence, inspect payload, memory/decision/mcp actions, feature derive, HTML report. |
| `cockpit_data.py` | Static fixture payload and a single-file render used by tests. Not the live server. |
| `drafts.py` | SQLite workspace, save, preview, seal. |
| `ticker.py` | Job-life and the side step phase. Prefix hashes. One committing job per tick. |
| `teeth.py`, `teeth.json` | Program lookup. Gap is not a pass. |
| `mcp_entry.py` | `Entry`, sealed load, stdio MCP, batch mode. |
| `fixture_child.py` | The only child the entry will spawn. Intent `chat.read`. |
| `sealed/routes.json` | Shipped routes. |
| `sealed/pipelines.json` | `chat.pipeline`, `build.context`. |
| `memory.py` | Inject, handoff, lean-ctx binary resolution, `recall`. |
| `consultant.py` | Catalogs, bias, `auto_seal`, `apply_prompt`, completion rule. |
| `model_pass.py` | Local CPU decision model (`Qwen3-4B-Instruct-2507`), warm llama-server ChatML distribution readout, llama-cli id readout. |
| `tui/app.py`, `tui/themes.py`, `tui/theme.tcss`, `tui/state.py`, `tui/client.py`, `tui/modals.py` | Zero-Hermes Native Textual 6-tab Terminal Cockpit, SSE `/events` client, `obsidian-iris` + 10 switchable themes (`F6` / `/theme`), `@file` picker, `/` autocomplete, Draft & Consultant workbenches. |
| `inline_cli.py` | Direct Rich streaming scrollback REPL (`ehar --inline`) and ergonomic one-shot subcommands (`status`, `diff`, `accounts`, `login`, `plan`, `auto`, `goal`, `ask`, `stop-daemon`). |
| `diff_view.py` | Working-tree unified diff (`in_scope` vs `unscoped`) and reverted `undone/` inspector (`GET /diff`). |
| `draft_assist.py` | Native Hermes-free subscription operator assistant (`POST /assist` / `ehar ask`). |
| `ui/index.html` | Browser cockpit shell: header, summary, tabs, guide, view. |
| `ui/app.js` | Header, Accounts, Help, rule-checker, and the older inspection pages. |
| `ui/project.js` | Task page: now-box, rounds, conversation, how it runs, settings. |
| `ui/inside.js` | Rules, decisions, connector, memory. |
| `ui/flow.js` | Rule diagram on the rule checker. |
| `ui/guide.js` | Field glossary for the older inspection pages. |
| `ui/style.css` | Local stylesheet. |

## Integrations

| Path | Responsibility |
|---|---|
| `integrations/hermes/eh-cockpit/dashboard/manifest.json` | Hermes plugin metadata. Tab label "Enforcer Harness". |
| `integrations/hermes/eh-cockpit/dashboard/index.js` | A link to `http://127.0.0.1:8765/`. |
| `integrations/hermes/project-tui/` | Terminal source (`project.tsx`), builder (`build.mjs`), and compiled `dist/entry.js`. Hermes revision `8fc0374`. |

## Harness tests

| Path | Responsibility |
|---|---|
| `tests/test_s3.py` | Ticker and teeth. |
| `tests/test_s4_mcp.py` | Entry and stdio. |
| `tests/test_s5_memory.py` | Inject, handoff, recall. |
| `tests/test_s6_consultant.py` | Bias fixtures and the disable-gate prompt fixture. |
| `tests/test_s7_cockpit.py` | Static UI strings, no CDN, gap, refused seal. |
| `tests/test_task_desk.py` | Edit application and lane table. |
| `tests/test_sessions.py`, `tests/fake_acp_agent.py` | Session policy, hook, and snapshot behavior. |
| `tests/test_autopilot.py` | Unattended decision table. |
| `tests/test_project_sessions.py` | Project task commands and phases. |
| `tests/test_checks.py` | Check command execution. |
| `tests/test_runner_guards.py` | Revision, sticky gate, failed-turn recovery. |
| `tests/test_memory_keeper.py` | Standing-note admission and lifetimes. |
| `tests/test_operator_actions.py` | Operator seal and override. |
| `tests/test_memdb.py` | Project-memory ranking and decay. |
| `tests/test_revision.py` | Later locks: physical lines, advance/red, abstention, launcher, persisted authority. |
| `tests/test_sse_and_diff.py` | SSE `/events`, `GET /diff` (`in_scope`/`unscoped`/`undone/`), and native `draft_assist.py` (`POST /assist`). |
| `tests/test_tui_cockpit.py` | Headless Textual Pilot verification of 6-tab TUI, `Alt+1..6`, `@file` picker, `/` autocomplete, `obsidian-iris` theme. |
| `tests/test_inline_cli.py` | Direct Rich Inline CLI subcommands and streaming output. |
| `tests/test_e2e_workflows.py`, `tests/scripted_acp_provider.py` | 5 full multi-process live E2E workflows: plan/discuss/revise/undo/diff, concurrent mid-build `ask`, mid-turn `/steer`, `/auto` + multi-round `/goal --check`, `/theme` + `F6` modal. |
| `tests/fixtures/mcp/` | JSON routes, pipelines, and requests for the file-boot tests. |

## Project documents outside this folder

| Path | Responsibility |
|---|---|
| `docs/decisions/001-host.md` | Original v1 host split (superseded by 002 & 003). |
| `docs/decisions/002-provider-sessions.md` | Live vendor sessions, the three safeguards, and measured limits. |
| `docs/decisions/003-native-textual-harness.md` | Why v2 eliminated Hermes in favor of Native Textual Cockpit + Rich Inline CLI + SSE. |
| `docs/board/PROTOCOL.md` | Lane board line format. |
| `docs/board/inbox.log` | Append-only lane signals. |
| `docs/spikes/` | Host, worker, and call-site measurements. Includes the removed dummy hook and dummy MCP server sources. |
| `docs/lanes/` | Briefs and `.cmd` launchers for review windows. |
| `docs/reviews/` | Review outputs, including an external audit and an independent review. |

## Vendor LiH, by job

| Path | Responsibility |
|---|---|
| `vendor/lih/README.md` | What LiH is, commands, exit codes, honest boundary. |
| `vendor/lih/CONCEPT.md` | Original proposal. Marked as not the implementation claim. |
| `vendor/lih/RESEARCH.md` | Prior art. |
| `vendor/lih/docs/enforcer.md` | Step contract, restart behavior, extension rules. |
| `vendor/lih/docs/engine.md` | v2 determinism, laws, lifecycle. |
| `vendor/lih/docs/authoring.md` | How to write maps, laws, profiles. |
| `vendor/lih/docs/adoption.md` | Trust model and CI shape. |
| `vendor/lih/docs/yora.md` | The YORA import. Not used by `ehar`. |
| `vendor/lih/docs/atlas.html` | Diagram tour of v2. |
| `vendor/lih/project.json` | Portable chat project pointer. |
| `vendor/lih/contracts/chat.json` | The 13 rules. |
| `vendor/lih/bindings/local.json` | Observers and candidate file list. |
| `vendor/lih/policies/` | v1 Rego, including `checks.rego` and `gate.rego`. |
| `vendor/lih/schemas/enforcer-event.schema.json` | The only legal agent event. |
| `vendor/lih/schemas/evidence.schema.json` | What `evaluate` validates before OPA. |
| `vendor/lih/examples/chat/` | Python and Node servers the demo copies. |
| `vendor/lih/conformance/` | Shared HTTP scenarios and workflow traces. |
| `vendor/lih/maps/taskboard.json` | v2 product map sealed into each new workspace. |
| `vendor/lih/logic/laws/platform.json` | Quantified platform laws. |
| `vendor/lih/logic/rego/` | derive, decide, work, actions. |
| `vendor/lih/profiles/python-stdlib/` | Language binding and scaffold. |
| `vendor/lih/src/lih/enforcer.py` | Step controller, demo, receipt. |
| `vendor/lih/src/lih/engine.py` | OPA invocation and `collect_and_gate`. |
| `vendor/lih/src/lih/observers.py` | Normalize observer results. |
| `vendor/lih/src/lih/conformance.py` | HTTP exercise of the chat servers. |
| `vendor/lih/src/lih/process.py` | Windows process group and `taskkill`. |
| `vendor/lih/src/lih/project.py` | Load, seal, pin, `safe_path`, `context`, copy candidate. |
| `vendor/lih/src/lih/render.py` | Dashboard HTML and `controller_record`, including the join to `eh.sqlite3`. |
| `vendor/lih/src/lih/cockpit.py` | LiH's own cockpit observer (git-based checks), not the harness HTTP server. |
| `vendor/lih/src/lih/cli.py` | `lih` command parser. |
| `vendor/lih/src/lih/logic/` | v2 model, gate, OPA, probes, workspace, hooks, drive, board. |
| `vendor/lih/src/lih/ui/` | Vendor dashboard assets. The harness report iframes a render of these. The live harness pages are `src/eh/ui`. |
| `vendor/lih/src/lih/yora.py` | YORA pack import. |
| `vendor/lih/models/review.qnt` | Optional Quint model. |
| `vendor/lih/tests/test_enforcer.py` | The Windows experiment tests. |
| `vendor/lih/tools.json` | Pinned OPA assets and hashes. |
| `vendor/lih/pyproject.toml`, `uv.lock` | The locked Python environment `install.ps1` syncs. |
| `vendor/lih/.tools/opa.exe` | Present after bootstrap or S2. Not part of the design docs' committed set. The packager includes it when building a ZIP. |

## Archives

| Path | Responsibility |
|---|---|
| `logic-in-harness-lih.zip` | Original LiH archive and the packager's output name. The unpacked tree is `vendor/lih`. Re-running the packager replaces this zip with a full harness bundle. |
| `dist/enforcer-harness-0.2.0-windows-x64.zip` | A named Windows dist archive already in the tree. |

## How to find a behavior

| Question | Start here |
|---|---|
| Why did a build pass or block? | `<build>/state/evidence/run-*/decision.json`, then `policies/checks.rego` for that rule id. |
| Why was a receipt written? | `enforcer.receipt` and `state/receipt.json`. |
| Why did job-life not reach MERGED? | `build_run.py` writes one claim. `ticker._apply` needs `advance` events, and refuses MERGED when `main` is red. |
| Why did the worker's prose fail? | `apply_edits` and the JSON parse in `build()`. |
| Why are only two MCP tools listed? | `Entry.tools` and `serve_stdio`. |
| Why did a route not run? | `routes.json` `sealed` flag, then `Entry.call`. |
| Why did startup text get rejected? | `memory.inject`. |
| Why did the consultant abstain? | `consult`: empty scores sit at `-inf`, or the best score is below threshold. |
| Why did a draft not seal? | `auto_seal` conditions, then the kind branch in `Drafts.review`. |
| Which model id was sent? | `LANES` and `WORKERS` in `task_desk.py`. The build record stores the keys. |
| What does the page mean by a field? | `src/eh/ui/guide.js` for the live UI. This folder for the mechanism behind it. |
