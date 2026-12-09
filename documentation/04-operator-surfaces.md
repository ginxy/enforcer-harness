# Operator surfaces

The browser is the rich surface. Open [html/index.html](html/index.html) and click the controls. [20-gui-field-guide.md](20-gui-field-guide.md) is the same tour as prose. The browser, the Hermes terminal, and the draft profile read one operator workspace. They do not keep a second copy of the rules.

The header shows three buttons and a menu. **Project**, **Enforcer**, and **Help** are always visible. **Inspection tools** holds Tasks, Logic, Contract map, Configuration, MCP, Memory, and Decision. The evidence-run selector and the big phase banner are hidden on Project and Enforcer, because those pages follow the live project task. They reappear on the inspection tools, and they always describe the historical demo run (`intact` or `false-green`), not the file the worker just wrote.

## Browser

`src/eh/ui/index.html` loads `/style.css`, `/guide.js`, and `/app.js` from the cockpit origin. No CDN, no bundler. `guide.js` is the field glossary. `app.js` is the behavior.

The header has an evidence-run selector and Refresh. The default run is the `run` query parameter, else `intact`. The visible tab is the URL hash when it names a tab, else Project.

Tabs, in order:

| Tab | Reads | Writes |
|---|---|---|
| Project | `GET /project` | `POST /project` to plan, discuss, revise, execute, switch, check or stop |
| Tasks | `GET /session`, and inspect data when the mode is draft or build | `POST /task` |
| Enforcer | Inspect: LiH phase, jobs, events, receipt, job-life row, teeth judge results | Draft buttons jump to Configuration with that item selected |
| Logic | Recorded chat rules and observations. A taskboard feature loads `action: feature` | Draft a chat rule by id |
| Contract map | `GET /report` in an iframe, LiH dependency graph | The report page can link back to evidence |
| Configuration | Items, drafts, decisions, auto-seal flag | `save`, `preview`, `approve`, `policy` |
| MCP | Sealed routes and pipelines, recorded probes | `action: mcp` |
| Memory | Decay labels, last injection, handoff fields | `action: memory` |
| Decision | Catalogs, last consultation | `action: decision` |
| Help | The same glossary, plus the Hermes CLI reminder | None |

The summary strip (hidden on Tasks) shows the LiH phase, run id, first blocking obligation, candidate digest, authority digest, and evidence time. A BLOCKED phase tells the operator to hold the receipt and verify a corrected candidate as a new bound run. DONE says no further job is scheduled.

### Tasks page

The orchestrator dropdown lists `lanes()` from `LANES`. A missing CLI is visible and disabled.

Task types:

- **Draft a configuration change.** The operator picks a kind and a key. The prompt includes the current JSON and asks for one JSON object of existing top-level fields only. Working directory is the project. The harness parses the answer, checks the keys, and calls `Drafts.save` with `proposed_by_agent` set to the lane's display name.
- **Build and verify an example.** Requires an installed worker. Source tree is the selected run's `candidate` directory (sibling of `state` under the demo variant). Authority path and pin come from the current editing snapshot, not from a path the model supplies.

The task text is 1 to 6000 characters. One cockpit lock covers all runs. The error text is "An orchestrator is already working in this cockpit. Wait for its result."

While busy, the page polls `/progress` and shows `stage · model`. Build stages set the displayed model to the planner during Planning, the worker during Implementing, `lean-ctx` during Reading candidate, and `LiH enforcer` otherwise.

Opening `/?run=false-green&exercise=repair#Tasks` pre-fills mode `build` and the repair sentence: restore the Python chat service's owner check to match the Node implementation. The empty-results state has a button that navigates there when `false-green` exists.

Recent results are the last 10 `activity` rows of kind `task` whose identity is the fingerprint of `[project path, run identity]`. Build rows grow links to Plan, Worker changes, Handoff, Receipt, and Gate evidence when those files exist inside the build directory. A draft row has "Review proposed change", which reopens the draft and switches to Configuration.

### Enforcer page

Shows two tracks.

**LiH verification.** Phase chain from `enforcer.TRANSITIONS`: current phase, event, next phase, job kind. The last accepted event, its producer, and the transition. Jobs with attempts, status, and an evidence link. The gate decision and the receipt, when `controller_record` could bind them.

**eh job life.** Present only when `state/eh.sqlite3` sits beside `controller.sqlite3`, the `subject` table matches the LiH candidate and authority digests, and the life row's `run_id` matches. The UI then shows the current life phase, the next phase from `LIFE_NEXT`, and a guard sentence:

- next is READING: "Existing evidence file required"
- main is red and next is MERGED or CLOSED: "Uncoupled · main is red"
- a next phase exists: "Await advance"
- no next phase: "Terminal"

The demo created by `enforcer.demo` has no `eh.sqlite3`. Those historical runs show the LiH track and an absent job-life track. A build under the workspace writes both databases into that build's `state/` directory. The cockpit's Enforcer page reads the demo run, not the build directory, unless the operator points `--demo` at a tree that contains them.

**Teeth.** Every row from `teeth.json` passed through `judge`. Buttons open a Configuration draft of that row.

### Logic page

The feature selector offers the recorded chat contract, which uses this run's evidence, and the features of the pinned taskboard map. Choosing a feature calls `action: feature`, which runs `lih.logic.gate.derive` for that feature's closure and attaches `feature_law_matrix`. Those obligations are derived, not measured against a candidate. The chat verdicts are the measured ones. The page says so in the guide.

A rule row shows id, statement, status, observer, prerequisites, and `blocked_by`. `verdict()` in the UI displays BLOCKED when status is PASS and `blocked_by` is non-empty. FAIL, UNKNOWN, and ERROR pass through. Expanding a rule shows the observer program, the Rego predicate path, and artifact links.

Program links in the inspect payload point at three authority files, content-addressed:

| Key | File inside the sealed authority |
|---|---|
| observer | `src/lih/observers.py` |
| subject | `src/lih/engine.py` |
| predicate | `policies/checks.rego` |

### Contract map

An iframe of `/report?run=<name>#map`. `Operator.report` builds a LiH dashboard HTML in a temp directory from the recorded decision and returns the bytes. Evidence links go through `/evidence/<key>`. The dashboard is the vendor UI (`vendor/lih/src/lih/ui`), inlined, with no server of its own.

### Configuration page

Covered in detail in [11-drafts-preview-seal.md](11-drafts-preview-seal.md). Short version: pick kind and item, edit, save, preview, then either "Seal reviewed tightening" or "Record review hold" depending on whether the preview decision is `Eligible tightening`.

The checkbox "Automatically seal validated tightenings on save" calls `action: policy` with the current pin. It starts unchecked. It applies to operator `save`, not to Hermes `propose`.

### MCP page

Lists sealed routes and pipelines from `src/eh/sealed/`. Buttons send `action: mcp` with tool `call`, `run_pipeline`, or `request_chain`. Probe history is the `mcp` activity list for this run's identity fingerprint. See [08-mcp-entry.md](08-mcp-entry.md).

### Memory page

Shows decay labels. A textarea and a character budget defaulting to 2800. Five handoff inputs. "Check injection and handoff" posts `action: memory`. The textarea is sent as a one-element list; physical lines inside that string count toward the cap of 5. The last accepted injection for the run is shown separately from a rejected attempt. See [09-memory.md](09-memory.md).

### Decision page

Catalog dropdown, situation text up to 1600 characters, prior, margin, threshold. "Consult with no scores" runs the pure function. "Run frozen CPU readout" starts llama-server against the local weights and turns letter probabilities into log scores before `consult`. See [10-decision-consultant.md](10-decision-consultant.md).

## Terminal

The Enforcer terminal is built from Hermes and shares the browser's Project session. It exposes model choice, worker execution, messages and project inspections through its composer. See [Hermes project sessions](19-hermes-project-sessions.md).

## Hermes tools

`scripts/ehar_drafts.py` is an MCP server named `enforcer_harness`. It is not the build entry. Its tools:

| Tool | Required arguments | Effect |
|---|---|---|
| `inspect` | none (`run` defaults to `intact`; optional `kind`, `key`) | Returns identity, base pin, run names, allow, and either blocking rules plus draft ids, or one item, or the sorted keys of a kind. |
| `propose` | `base`, `kind`, `key`, `changes` | `Operator.execute(run, "propose", ...)`. Shallow-merges `changes` onto the current item and stores a draft. Does not auto-seal. |
| `preview` | `id`, `base` | Disposable preview. Cannot approve. |

Unknown tool names raise `Unknown draft tool`. The model cannot call `approve`, `call`, or `run_pipeline` on this server.

`additionalProperties` is false on these tool schemas.

## What "refresh" is for

Drafts saved by Hermes land in the same SQLite file. The browser does not get a push. Refresh reloads `GET /api`. The guide text says to refresh after Hermes saves a draft or another window changes the editing workspace.
