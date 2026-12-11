# Enforcer Harness

> **Enforcer Harness v2 Note**: This file is the original stable design document. As recorded in [docs/decisions/003-native-textual-harness.md](docs/decisions/003-native-textual-harness.md), Enforcer Harness v2 replaces all Hermes references below (`hermes` shell, `ehar chat`, Hermes dashboard plugin) with the **Zero-Hermes Native Textual 6-Tab Cockpit TUI (`src/eh/tui/`)**, **Direct Rich Inline Streaming CLI (`src/eh/inline_cli.py`)**, SSE `/events`, Live Diff (`GET /diff`), and native subscription draft assistant (`src/eh/draft_assist.py` / `ehar ask`). See [harness.md](harness.md) and [documentation/html/index.html](documentation/html/index.html) for the complete up-to-date v2 documentation.

A local CLI harness whose rules are programs. The agent can draft configuration. It cannot declare a rule satisfied, and it cannot turn a rule off. Orchestrator (Neon), `agy --model gemini-pro-orchestrator-neon`, plans. Gemini 4 Neon (`gemini-4-neon-high`) implements when the Google quota should pay. Opus and Codex work as workers. A small CPU decision model consults. It does not judge acceptance.

Read `WORK.md` for the session ledger. Read `docs/decisions/001-host.md` for why the host is split. The law engine is the unpacked Logic in Harness tree at `vendor/lih`. Do not redesign what the source reports and that tree already fixed.

## Principles

- A sentence in a skill is not a rule. A rule names the program that refuses, or the teeth table says the program does not exist yet.
- Laws say what must be true. The enforcer says which job is next. The agent does not pick the transition.
- An LLM never judges acceptance. PASS, FAIL, UNKNOWN, and ERROR stay distinct. Missing evidence is not green.
- Enforced rules steer the agents. When the enforcer has no row, the harness drafts a row and stops the free action. It does not let the agent improvise.
- One orchestrator per effort. Workers are short and widely equipped. Managers stay narrow. One writer per file.
- The candidate, the authority, and the runner are three different things. A digest pin lives outside the agent's write rights.
- Secrets stay in the OS credential store and the CLIs' own logins. Nothing in the repo, the GUI's saved state, or logs.

## Sources

- `Dreissig_Tage_Nachtschicht.md` and `ultra-long-running-project/BERICHT_3.md`: teeth, the job-life states, two-speed memory capped at five lines, one MCP entry with `call` and `run_pipeline`, few orchestrators.
- `vendor/lih`: Layer A meaning, Layer B observers, pinned Rego, fresh evidence, the step enforcer, the cockpit. An agent may draft a law. A human seals meaning. Windows process management is not implemented in that tree. Porting it is session S2.
- The world-state model in the Nacht report (a local model over a Markov scene) is a different machine. This project's decision model is the harness consultant below. Do not merge them.

## Host

Each planner and builder turn is a live session in the vendor CLI (`agy`, `grok`, `codex`, or `claude`). The CLI runs its own tools. The harness judges every tool request and undoes file changes outside the approved plan. The terminal shell is Enforcer's own native Python Textual Cockpit TUI and Rich Inline Streaming CLI (zero Hermes dependency). The decision record is `docs/decisions/003-native-textual-harness.md` (building on `docs/decisions/002-provider-sessions.md`).

The official Antigravity CLI (`agy`) is the Neon process. The Antigravity Python SDK is not the base: it wants `GEMINI_API_KEY`. Community plugins that drive `agy` from inside Hermes stay off.

## Architecture

One sidecar, `eh`, local, no cloud. Hermes, `agy`, `codex`, and `claude` are front ends. They do not own the rules.

```
user  --->  GUI cockpit  --->  drafts  --->  seal  --->  authority (read-only to agents)
                ^                              |
agent prompt ---+  (draft tools only)         v
                                          eh sidecar
                         +----------------+------------------+
                         |                |                  |
                    LiH gate         enforcer tick      decision model
                    laws + map       transition table   CPU, categorical
                         |                |                  |
                         +--------+-------+------------------+
                                  |
                    MCP entry (call, run_pipeline)
                                  |
                    lean-ctx engine (reads, recall, handoff bytes)
                                  |
                    lane sessions: agy | grok | claude | codex
```

## Components

### LiH

`vendor/lih` is the foundation, unchanged in meaning. Do not change the gate so an agent can talk it into PASS. First Windows milestone (S2): `lih check`, `lih context`, `lih gate` on the portable chat example, and `lih enforcer demo` with the intact candidate DONE and the defective candidate BLOCKED. Java and Quint stay optional.

### Enforcer

Two tables, one ticker, one SQLite state directory per run.

- Step table, from LiH: `BUILDING → VERIFY_PENDING → RECEIPT_PENDING → DONE`, plus `BLOCKED` and `ERROR`. Agent events may only say `implementation.finished`. That event has no evidence-path field. It only schedules verify. Only the gate worker may emit `verification.passed`. A false green claim schedules verify and stays BLOCKED when the gate fails. No receipt.
- Job-life table, from the reports: `ENDED → READING → READ → STAMPED → MERGED → CLOSED`. A red main line stops the train. A red car is uncoupled. A claim of done without a path to a file that exists does not enter READING. This path check is not a LiH step-event field.

A tick consumes an append-only JSONL prefix, commits at most one job, and is safe to rerun. The OS scheduler wakes it (five minutes) and an event wakes it immediately. The clock does not decide the transition.

When no row matches, the only legal outcomes are: wait, schedule a job the table already names, or draft a new row and stop.

The teeth table is a file the GUI shows. Every rule row has a program column. An empty program column is an honest gap, not a silent pass.

### MCP entry

Always on. The model sees one server, not a bag of MCP servers.

- `call` — intent in, result out. A sealed route runs. An unknown intent is a structured miss, not a guess.
- `run_pipeline` — a named, sealed pipeline id.

Routes are data, sealed like laws. After the same chain is requested 3 times, a maintainer may draft a pipeline. The draft is not callable until sealed. Downstream tool names stay inside the entry process. `agy mcp` and `hermes mcp` both point at this server only.

### Memory

The lean-ctx OSS engine (Apache-2.0, Windows via `lean-ctx-bin`) does compaction, the content-addressed read cache, and the transcript store. Do not reimplement those. Do not depend on the LeanCTX Cockpit binary (separate EULA). Install with onboarding disabled so it does not write hooks into other agents. That install is session S5, not before.

Policy this harness owns, and the GUI configures:

- Decay: `instruction` never, `decision` and `lesson` slowly, `state` in hours.
- Startup injection is at most five lines, and it must fit the LiH character budget when a contract is in force. Overflow fails the inject. It does not drop lines quietly.
- Recall returns candidates. The agent checks them against current source. A stale fact is not PASS.
- A handoff packet carries phase, open obligations, evidence paths, next permitted job id, and authority digest. An incomplete packet does not start the next worker. The enforcer stays in the previous phase.
- Admission (which decay class, or drop) is a decision-model question. A keeper job writes the store. The model does not write it.

Contract text comes from `lih context`, not from the compressor. Do not turn on a second memory product beside lean-ctx unless a session records a concrete gap. Recorded 2026-12-08: lean-ctx kept no project memory here (its hooks stay off), so the operator asked for an OpenSearch store with RRF recall. That store is `eh.memdb`, see `documentation/09-memory.md`.

### Decision model

A Jev-style model: one forward pass, a probability for each option in a list we wrote, no free text. It runs on CPU. It is a consultant the sidecar calls. It is not a personality in the agent's prompt.

Recipes to follow, and not to invent past:

- Frozen instruction models already answer this way. Read the choice from last-token probabilities over bracketed option ids (Li and Wagle, arXiv 2610.02076, LLM-as-Jev / LLM2Jev).
- Letter-logit readout, then supervised LoRA only if the frozen model fails (arXiv 2610.17205).
- Do not hand the model tool choice. Unthresholded tool delegation dropped success by 19 points (arXiv 2610.21412, JevAgentHarness). Tools stay with the worker. Authorization stays with Rego. Below the confidence threshold the harness does not act. It escalates to the Neon orchestrator or holds the current enforcer row.

Base weights: an open instruction model (initially Qwen3-0.6B; upgraded on 2026-12-09 to Qwen3-4B-Instruct-2507 Q4_K_M, Apache-2.0, after measuring 100%/0% separation on yes/no and program-grant decisions where 0.6B answered yes indiscriminately). Do not start from StartLux-Decision or AgentDecision-0.8B (CC BY-NC).

Bias is config, shown in the GUI:

- Every catalog has at least one option tagged `enforce`.
- A prior is added to the log-probability of `enforce` options.
- If the top option is not tagged `enforce`, it must beat the best `enforce` option by a configured margin. Otherwise the harness takes the `enforce` option.
- When the enforcer has no row, or the work is leaving the table, the preferred option is draft the missing row and stop.

The model never emits PASS. There is no acceptance catalog.

Catalogs for v1. Each option is a struct the sidecar can execute.

1. Stuck. Wait, schedule an existing job, draft a transition, stop. No matching row biases to draft-and-stop.
2. Off-table action. Refuse, draft a row, ask the orchestrator. Bias to refuse plus draft.
3. Handover packet. Complete, or incomplete with the missing field (phase, obligations, evidence path, next job, digest).
4. Memory admission. Instruction, decision, lesson, state, drop.
5. MCP miss. Refuse, bind a sealed route, draft a pipeline. A draft is not executed.
6. Rego UNKNOWN. Block and draft a law, or block and escalate. No allow option.
7. Completion claim ("done", "works", "fertig"). Reject until an evidence path exists, or accept the path and schedule verify. No accept without a path.
8. Session rotate. Continue, or rotate. Inputs are age, compaction count, and whether the five-line inject still matches the phase.
9. Split the orchestrator. Deny, or allow only because a sealed law names a second orchestrator. Bias to deny.
10. Lane pick. Configured lanes whose quota window is open. The only routing decision. Not a tool decision.
11. Draft seal. Seal when the draft only adds a check or a verifying transition. Hold for the user when it removes or weakens anything. Auto-seal exists only for the first. The user can override in the GUI. The model cannot. LiH has no auto-seal: a human approves meaning, and automatic adoption does not exist. Auto-seal of a tighten-only draft is this harness's rule on top of LiH, not a change to LiH.

Fine-tune only after the frozen readout is measured (S6 go/no-go, default no-go if the bias fixtures pass). Labels come from gate results, enforcer transitions, and user corrections in the GUI. An agent's "I finished" is not a label. Rows are structured state features plus option ids, not raw transcripts. Recipe if training happens: LoRA, listwise loss, KL anchor to the frozen model.

### GUI

One local cockpit. Extend `vendor/lih/src/lih/ui` and `cockpit.py`. A Hermes dashboard tab opens the same origin. No CDN.

The shipped cockpit leads with Task, Accounts, and Under the hood (rules of the turn, what the agents did, the connector, memory, and the rule checker). Recorded evidence still opens the teeth table. Draft, preview, and seal remain on the operator and on `ehar chat`.

Pages in this design: laws and map (draft beside sealed), enforcer (live phase, teeth table), MCP (routes, pipelines, misses), memory (decay, the exact five lines, handoff status), decision model (catalogs, prior, margin, threshold, last distribution, latency, auto-seal switch).

Draft tools only: `draft_law`, `draft_map_feature`, `draft_transition`, `draft_route`, `draft_pipeline`, `draft_memory_item`. The orchestrator may propose a map from the repo. Proposals land in the draft column. Removing a gate, widening a worker's rights, or emptying a teeth-table program cell requires the user.

## Out of scope

- The 3D scene, the Markov world model, and VaM.
- A general multi-agent platform, a new orchestrator hierarchy, or account rotation.
- Replacing Rego with the decision model.
- A model larger than the S6 CPU latency budget.
- Publishing, force-pushing, or sealing a weakening change without the user at the GUI.

## Risks

- A new failure gets a teeth-table row or a fixture. It does not get a new role.
- Until S2 passes, nothing claims the enforcer runs on Windows.
- If `agy` has no pre-tool hook, refusal for that lane is the OS guard (git push, rebase, reset --hard, archive writes) plus the single MCP entry and the sandbox.
- Nested `agy` inside Hermes stays off.
- Pin the Hermes version tested in S1. Do not fork Hermes unless a hook gap cannot be patched from a plugin.

## Local operator cockpit

See [README.md](README.md) for the portable Windows ZIP, installation, model selection, the guided repair exercise and custom-authority builds.

Bare `ehar` opens the Enforcer terminal built from Hermes and the browser Project page. Choose the orchestrator, describe a task, review its file scope and check, then enter `/execute`. Both clients show the same worker, messages and verification activity. See [Hermes project sessions](documentation/19-hermes-project-sessions.md).

`ehar chat` opens the dedicated Hermes draft assistant. The first chat launch creates the profile and registers its connector. Use `hermes -p ehar setup` for Hermes model selection or login. Give a second workspace its own profile with `ehar chat --workspace <directory> --profile <name>`. Check registration with `hermes -p ehar mcp test enforcer_harness`.

The default cockpit address is `http://127.0.0.1:8765/`. The first launch runs the intact and false-green LiH experiments if `%LOCALAPPDATA%\EnforcerHarness\cockpit\demo` is missing. Use `--demo <existing-enforcer-demo>` to use evidence produced by the compatible pinned collector. Keep the demo and its authority together.

Choose a run, then open **Logic** to inspect a failed obligation, its observer, predicate and measured artifacts. **Contract map** opens the same evidence through the dependency graph. The feature selector also offers a separately pinned taskboard design preview. Its matrix counts derived obligations. A measured chat verdict belongs to the chat contract. **Enforcer** reads the producing controller and its jobs. A colocated `state/eh.sqlite3` with the same run ID supplies the separate job-life track.

**Configuration** saves immutable proposals and displays the base item beside the proposed item. Preview a saved draft to validate the change and inspect affected obligations, jobs and rights. The preview rejudges recorded chat observations, derives taskboard work with pinned Rego, or exercises job-life transitions in temporary state. A new chat authority version requires a validated prerequisite addition with the rest of the rule preserved. Review holds and successful seals are recorded. The automatic tightening switch is off initially. Sealing advances the editing workspace pin. Historical evidence keeps its original digest.

The CLI reads the same workspace. For example, list the selected run and reopen or preview a saved draft using its exact ID and base from the listing.

```powershell
ehar inspect --run false-green
ehar reopen --run false-green --input draft-id.json
ehar preview --run false-green --input review.json
```

The reopen request contains `{"id":"<draft-id>"}`. Preview and approval use `{"id":"<draft-id>","base":"<base-pin>"}`. The `save` command accepts `kind`, `key`, `after` and `base`. Inspect returns the current authority path and pin for a subsequent LiH gate. Pass the same workspace and demo options to the CLI when the GUI uses custom paths.

**MCP** records operator probes for the selected run. To capture agent traffic for that same run, start `scripts/eh_mcp.py --stdio --workspace <workspace> --demo <demo> --run <run>` with the project Python. Its advertised tools are `call` and `run_pipeline`. Unbound stdio sessions have no run attribution. **Memory** preserves the last accepted startup injection and records rejected attempts. **Decision** can exercise an empty-score abstention or measure the local model's probabilities over the selected catalog.

The Hermes dashboard plugin is in `integrations/hermes/eh-cockpit`. It adds an **Enforcer Harness** tab linking to the local launcher on port 8765. To use a disposable test profile, copy this directory under that profile's `plugins` directory and include `eh-cockpit` in its enabled plugins. Start the cockpit separately. Existing LiH historical HTML reports remain viewable offline with their linked evidence tree.
