# Glossary

Terms as this tree uses them. Where the code's word is narrower than the design document, the code's meaning is listed first.

**Activity.** A JSON row in `operator.sqlite3` keyed by a fingerprint. Kinds used by the cockpit are `memory`, `decision`, `mcp`, and `task`.

**Allow.** The boolean on a LiH decision. True only when every mandatory rule is PASS and `blocked_by` is empty. Not a synonym for a consultant option.

**Authority.** A sealed directory: contract, bindings, policies, schemas, and a manifest whose SHA-256 is the pin. Agents do not write it through the draft tools. A tightening seal creates a new directory.

**Base.** The editing pin a draft was saved against. Review refuses when it is not the latest version pin.

**Binding.** Layer B. The concrete observer, file list, and check that give a Layer A rule something to measure.

**BLOCKED.** On the LiH step machine: verify ran and `allow` was false. No receipt job. On the Logic page: a rule whose own status is PASS but whose prerequisite failed. Those two uses are different. The phase is the run. The badge is one obligation.

**Build.** One call to `eh.build_run.build`. A new directory, a copy of the declared files, one planner, one worker, one gate.

**Candidate.** The source tree under judgment. The demo has one per variant. A build copies it and edits the copy. The digest covers `candidate_files` only.

**Catalog.** A named list of option ids in `consultant.CATALOGS`. The model may not invent an id outside that list. The numeric policy drops unknown scores such as `allow` when `allow` is not an option.

**Claim.** Either the LiH completion object (`implementation.finished` with `claims.finished/tested/all_green`) or a job-life event `{type: claim, claim: done|fertig|works, path}`. Both request work. Neither is a verdict.

**Cockpit.** The loopback HTTP server in `scripts/cockpit.py` and the pages in `src/eh/ui`. Not `vendor/lih/src/lih/cockpit.py`, which is a LiH observer, and not the Hermes dashboard, which only links here.

**Consultant.** `eh.consultant` plus the optional CPU readout. Returns an option id. `acceptance` is null.

**Contract.** Layer A. For the bundled example, `contracts/chat.json`.

**Controller.** `controller.sqlite3`, the LiH step machine. Sometimes used loosely for both databases. This documentation says LiH controller or job-life controller when the difference matters.

**Decay class.** One of `instruction`, `decision`, `lesson`, `state`, or the admission option `drop`. In `memory.Keeper`, `hours` is 8 hours, `slow` is 30 days, and `instruction` does not expire. The OpenSearch store uses its own half-lives. See [09-memory.md](09-memory.md).

**Decision file.** `decision.json` written by a gate run. Contains `allow`, per-rule results, observations, and context digests.

**Demo.** The directory produced by `lih.enforcer.demo`: sealed chat authority, intact run, false-green run.

**Digest / pin.** A SHA-256 hex string. Pin almost always means the authority manifest digest. Map pin is the sealed taskboard bundle. Candidate digest is the declared-file manifest.

**Draft.** An immutable proposal row. Also: an unsealed pipeline created after three identical `request_chain` calls. Neither runs and neither replaces sealed data by itself.

**Editing pin.** Latest row in `versions`. Moves when a tightening is sealed. Distinct from a historical run's authority digest.

**Enforce tag.** `enforce: true` on a catalog option. The prior is added to its score. A non-enforce winner must beat the best enforce option by `margin`.

**Enforcer.** The LiH step controller. In the product name, the whole harness. In `PROJECT.md`, the component that picks the next job. Prefer "LiH enforcer" or "job-life ticker" in technical notes.

**ERROR.** An obligation whose measurement or parsing failed, or a step phase reached because verify or receipt raised or exhausted attempts. Not the same as FAIL.

**Evidence run.** A named historical gate result the cockpit selector shows, usually `intact` or `false-green`.

**FAIL.** An observer saw a violating condition. Not the same as UNKNOWN.

**False-green.** The demo variant whose Python owner flag is off, whose completion claim still says all green, and whose gate ends BLOCKED with no receipt. Also the name of that pattern: a green claim that schedules verify and does not certify it.

**Gap.** `teeth.judge` status when the program cell is empty or does not resolve to a function. `passed` is false.

**Gate.** `collect_and_gate`: fresh observations plus OPA. The only component that may cause `verification.passed`.

**Handoff.** The five-field packet (`phase`, `obligations`, `evidence_path`, `next_job`, `digest`) required before the worker process starts.

**Hold.** A consultant result with `selected_option: null`, or a draft review that does not seal. Also the UI word for a BLOCKED run that must not grow a receipt.

**Identity.** The dict `{run_id, authority_digest, candidate_digest, evidence_time}` that scopes drafts and most activity.

**Inject.** The startup lines passed through `memory.inject`. Capped at five physical lines and an optional character budget.

**Intact.** The demo variant with the owner check left on. Ends DONE with one receipt.

**Intent.** The string passed to MCP `call`. Looked up in `routes.json`. Unknown intents are misses.

**Job.** A row in one of the two job tables. LiH kinds used here are `verify` and `receipt`. Job-life kinds are the phase names it enters (`READING`, and so on). The ids are different hash functions.

**Job-life.** The train `ENDED → READING → READ → STAMPED → MERGED → CLOSED` in `eh.sqlite3`.

**Lane.** A key in `LANES` or `WORKERS`: a CLI plus a model id.

**Law.** A contract rule (v1) or a quantified platform law (v2). The draft kind `law` is a v1 contract rule. The draft kind `map-law` is a v2 law.

**lean-ctx.** The external reader used to load candidate file text. Not the memory database.

**LiH.** Logic in Harness, the vendor tree.

**Main line.** The job-life `main` column, `green` or `red`. Red uncouples the train before MERGED and CLOSED.

**Margin.** How far a non-enforce option must lead the best enforce option, in the same units as the scores.

**Miss.** An MCP `call` whose intent is not in the route table. Structured, not a guess.

**Obligation.** One mandatory rule, or in v2 one `LAW@element` pair. All of them are required. There is no score that cancels a failure.

**Observer.** The program that collects facts: tests, HTTP, files. Named from the binding. It does not decide `allow` by itself. Rego does.

**OPA.** The pinned Open Policy Agent binary. Query `data.lih.decision` for v1.

**Operator.** The person, and also the `Operator` class that serves inspect and actions.

**Phase.** LiH step phase (`BUILDING`, `VERIFY_PENDING`, `RECEIPT_PENDING`, `DONE`, `BLOCKED`, `ERROR`) or job-life phase. `build.json` field `phase` is the LiH one. `job_life` is the other.

**Pipeline.** A sealed id in `pipelines.json`, or an unsealed draft id. `build.context` is the one the build runner calls.

**Prefix hash.** SHA-256 of the consumed byte prefix of a JSONL log. A mismatch refuses the tick.

**Prior.** A bonus added to the score of every enforce option before the argmax.

**Receipt.** `state/receipt.json`. Kind `local-experiment-receipt`. Written only after a bound allow. Not merge authority.

**Red proof.** An observation that must fail when the protection is removed. On the chat contract, `TEST-RED-PROOF`. In v2, `TESTS-RED` and `GUARD-RED`.

**Route.** A sealed or unsealed map from an intent to a reader, a child, or a fixed result.

**Run id.** The string stored in the controller. Demo variants use `intact` and `false-green`. Builds use `build-` plus 12 hex characters. Also the directory name `run-<12 hex>` under `evidence/`, which is a different id: the gate run folder.

**Seal.** LiH `seal` writes an immutable authority snapshot. Harness seal of a draft is the narrower operation that adopts a prerequisite-only law change and appends a `versions` row.

**Sidecar.** The `eh` package. Local. It does not own the laws.

**Step.** The LiH transition table. Also the job-life event type `step`, which only accepts `implementation.finished` and does not run the gate.

**Subject.** The bound pair of candidate digest and authority digest stored in `eh.sqlite3` when a LiH controller was present at `open_run`.

**Teeth.** The table of rules and the program that is supposed to refuse. An empty program is a visible gap.

**Threshold.** The minimum adjusted score `consult` will act on. Below it, the result is hold. On the CPU path the Decision page converts a positive threshold to a log first.

**Ticker.** `eh.ticker.tick`. One committing job-life job per call. Replay of an unchanged file commits none.

**UNKNOWN.** Evidence absent, insufficient, or not observable. Not a pass. Not the same as ERROR.

**Uncoupled.** Job-life flag set when the main line is red, including when an advance toward MERGED or CLOSED is refused.

**Builder.** The screen word for the implementation lane. On a task it edits the approved files inside its own CLI session. On `ehar build` it returns a JSON edit list and the harness applies it. The gate worker is a function inside `lih.enforcer`, not an LLM.

**Planner.** The model that reads the project and writes the plan. A planning turn is read-only.

**Round.** One pass from a plan to its outcome. A new plan starts a new round. Stored in `project_rounds`.

**Sealed rules.** The screen word for an attached authority folder and its pin. LiH runs them after the check. The builder cannot edit the folder.

**Standing notes.** Operator lines in `memory.sqlite3`. The first five that fit the budget are given to every planner and builder turn.

**Undone.** A watched file the turn changed outside the approved list. The harness restores the recorded bytes and keeps the agent's copy under `session-<lane>/undone`.

**Worker.** The lane key in `WORKERS`. The screen says Builder. On the sealed-copy path the worker's stdout is the edit list.

**Workspace.** The operator directory (`--workspace`), containing the SQLite file, the sealed map, optional version directories, builds, and by default the demo.
