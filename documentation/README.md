# Enforcer Harness documentation

Open the GUI guide in a browser: [html/index.html](html/index.html). It is a clickable copy of the cockpit. Each control explains what it means, shows an example, and says what changes in the project. Nothing in that page starts a model or edits a real folder.

The written field guide is [20-gui-field-guide.md](20-gui-field-guide.md). The rest of this folder is the mechanism behind the screens.

The harness is a local Windows operator tool. An agent may plan, draft configuration, and edit files inside an approved scope. It may not declare a rule satisfied, turn a rule off, or seal a weakening. Acceptance is a fresh measurement judged by pinned OPA/Rego inside Logic in Harness (LiH). PASS, FAIL, UNKNOWN, and ERROR stay distinct. Missing evidence is not green.

## Read this first

| Document | What it covers |
|---|---|
| [html/index.html](html/index.html) | Interactive cockpit: Task, Accounts, Under the hood, and the two runthroughs |
| [20-gui-field-guide.md](20-gui-field-guide.md) | The same screens in prose, with the welcome.txt and owner-check examples |
| [21-live-turns.md](21-live-turns.md) | Vendor CLI sessions, the three safeguards, autopilot, accounts, records |
| [19-hermes-project-sessions.md](19-hermes-project-sessions.md) | Start, plan, approve, check, resume, and rebuild the terminal shell |
| [01-what-it-is.md](01-what-it-is.md) | Purpose, principles, what is in scope, what is not |
| [02-architecture.md](02-architecture.md) | Processes, trust split, and how a request moves |
| [03-startup-and-processes.md](03-startup-and-processes.md) | `ehar.exe`, the cockpit server, Hermes chat, ports, environment |
| [04-operator-surfaces.md](04-operator-surfaces.md) | Hermes project terminal, browser pages, CLI verbs, Hermes tools |
| [05-build-and-verify.md](05-build-and-verify.md) | Planner, worker, edit application, gate, receipt, hold |
| [06-lih-law-engine.md](06-lih-law-engine.md) | Vendored LiH: layers, gate, observers, v1 chat contract, v2 map |
| [07-two-controllers.md](07-two-controllers.md) | LiH step machine and the harness job-life ticker |
| [08-mcp-entry.md](08-mcp-entry.md) | The single MCP server, routes, pipelines, stdio protocol |
| [09-memory.md](09-memory.md) | Five-line inject, handoff packet, lean-ctx recall, decay labels |
| [10-decision-consultant.md](10-decision-consultant.md) | Catalogs, bias, CPU readout, what the model is forbidden to emit |
| [11-drafts-preview-seal.md](11-drafts-preview-seal.md) | Immutable proposals, preview, tightening seal, holds |
| [12-stores-and-files.md](12-stores-and-files.md) | SQLite databases, build directories, evidence, digests |
| [13-lanes-and-models.md](13-lanes-and-models.md) | Orchestrators, workers, CLI flags, local Qwen consultant |
| [14-windows-package.md](14-windows-package.md) | Installer, launcher, ZIP contents, versions pinned in this tree |
| [15-sessions-and-status.md](15-sessions-and-status.md) | S0–S11 ledger, what landed, what is still pending |
| [16-trust-and-limits.md](16-trust-and-limits.md) | What is enforced, what is only specified, honest gaps |
| [17-source-map.md](17-source-map.md) | File-by-file map of the tree |
| [18-glossary.md](18-glossary.md) | Terms used in the code and the documents |

## One picture

```text
operator
  ehar.exe  ->  scripts/ehar.py  ->  scripts/cockpit.py (127.0.0.1)
                      |                        |
                      |                        +-- browser UI (Task, Accounts, Under the hood)
                      |                        +-- autopilot tick every 2 seconds
                      |
                      +-- Hermes terminal (shell only) -> POST /project
                      +-- hermes chat (optional) -> inspect / propose / preview

Live task
  plan     -> vendor CLI session, read-only policy, plan text back
  approve  -> write policy for the files in that plan
  build    -> vendor CLI session in the project
                 -> tool requests judged; out-of-plan files undone
                 -> harness runs the check command
                 -> LiH enforcer, when sealed rules are attached
                 -> a receipt only after allow is true

Sealed-copy build (ehar build)
  planner and worker in a temp directory
  JSON edits applied by the harness on a copy
  LiH tick, then one job-life tick
```

## Where the older documents live

Those files are the project's own record. This folder restates them against the code and calls out where a design sentence is not yet a running program.

| Path | Role |
|---|---|
| `README.md` | Operator start, first task, build command |
| `PROJECT.md` | Stable design: principles, components, catalogs, out of scope |
| `WORK.md` | Session ledger S0–S11 and the 2026-12-06 operator release note |
| `docs/decisions/001-host.md` | Why Hermes and `agy` are split |
| `docs/spikes/` | Measured host and call-site notes |
| `docs/reviews/` | Review-lane writeups |
| `vendor/lih/` | Logic in Harness, unpacked from `logic-in-harness-lih.zip` |
| `vendor/lih/docs/enforcer.md` | LiH step contract |
| `vendor/lih/docs/engine.md` | LiH v2 map, laws, drive |
| `vendor/lih/README.md` | LiH operator commands and exit codes |
| `vendor/lih/CONCEPT.md` | Original proposal; not a claim that every item shipped |

## Status in one line

S0 through S7 are recorded done. The 2026-12-06 release added the task desk and one live false-green repair that reached a LiH receipt. On 2026-12-07, project turns moved into vendor CLI sessions. S8 through S11 are still pending. The frozen CPU consultant's fine-tune line is no-go.
