# Trust boundaries and limits

The harness is strict about a few boundaries and explicit about the ones it does not close. This file lists both, so a green receipt is not read as a production merge approval.

## Boundaries the code enforces

**The agent channel cannot pass.** LiH schema allows only `implementation.finished`. Ingest rejects any other type. The harness step channel raises on `verification.passed`. The consultant raises if its JSON contains `PASS`.

**Allow is the conjunction of measured obligations.** OPA must return every contract id, a legal status, and an `allow` bit that matches "all PASS and none blocked". The build does not have a flag to skip an obligation.

**A receipt checks the decision again.** The file hash and `allow is true` are re-read before rename. A conflicting receipt is an error. An orphaned file is not treated as DONE by `controller_record`.

**The candidate digest is sticky.** `check_context` runs at the start of every LiH tick and after the gate. A changed declared file refuses the run. The fix is a new bound run, which is what `ehar build` allocates.

**Authority and state sit outside the candidate.** `enforcer.init` checks relative paths. `collect_and_gate` with `require_pin` does it again.

**Edits are a pure function of declared text.** Paths outside the contract, a non-unique `old`, extra keys, or more than 40 edits fail the batch before any write.

**Unsealed routes and pipelines do not run.** A draft created after three identical chains is refused when called.

**Draft seal is monotone and narrow.** Only an added law prerequisite on an otherwise identical rule, and only when a human approves or the operator switch is on for a local save. Agent proposals skip the switch. Weakenings get a reason string and no new version directory.

**Injection overflow fails closed.** More than five physical lines, or more than the character budget, raises. Lines are not dropped.

**Historical evidence is re-hashed on read.** A changed artifact or a decision that no longer matches its authority aborts the inspect.

**The cockpit is loopback, with Host and Origin checks.** It is not an authenticated remote API. It is also not exposed by the launcher on `0.0.0.0`.

**One busy project turn at a time.** `project_active` allows one of Planning, Discussing, Executing, Checking, or Reviewing per project. The task-desk lock is separate and covers `ehar build` and configuration drafts.

**A live turn is judged before the tool runs.** `Policy` refuses writes outside the approved files, unknown tools, and shell commands that are not look-only, the approved check, or an approved program. `agy` and `claude` also pass `agent_hook.py`, which is self-tested and answers deny on its own error. After the turn, `Snapshot` restores watched files outside the approved list and keeps the agent's copy under `undone/`. The three layers and their holes are [21-live-turns.md](21-live-turns.md).

**Programs need two voices in unattended mode, and plans/reports get an independent review.** Step by step, the approved plan's `programs` list is the grant. Automatic and goal mode also ask the local CPU decision model (`Qwen3-4B-Instruct-2507`, dual-order unbiased `policy.fits`). A model that cannot run allows nothing. A chained or redirected command is refused. `STEP NOT DONE:` keeps the task unfinished even when the check exits 0. In addition, `src/eh/reviewer.py` runs an independent second vendor CLI against unattended plans and builder reports; `REVIEW CONCERN:` forces a replan.

### Programs a builder may start

A builder's shell runs look-only commands, the approved check and approved programs. Nothing else.

- The plan has a field `programs`. The planner lists every program a step needs.
- Step by step: approving the plan approves the listed programs. A program the task or the plan names but the list lacks is refused, the build ends as blocked, and the operator is asked: `/allow` or the button permits it and repeats the build.
- Automatic and goal mode: the planner's listing is one voice, the decision model is the second. `policy.fits` asks the CPU model whether the task or plan requires the program. Both must agree. A program the builder tries during the build without a listing is judged the same way, and only when the task or the plan names it. A model that cannot run allows nothing.
- An approved program runs alone. A command that chains or redirects is refused.
- Every decision is in the log with its reason (`Program approved · …`, `Program refused · …`). After a build the conversation lists what the harness refused.
- A builder reports a step it could not carry out as `STEP NOT DONE: …`. While such a line exists the task is not finished, even when the check passes. In goal mode the planner gets that as the failure evidence.

## Boundaries the code does not enforce

These are stated because `PROJECT.md`, the host decision, or the LiH adoption doc mention them, and a reader can otherwise assume they are running.

**No five-minute scheduler.** Ticks run when `build()`, `enforcer.demo`, the preview simulator, or a person runs them. A crashed build does not resume. There is no service that wakes `eh.sqlite3` every five minutes.

**No machine-wide filter on git verbs.** Live turns refuse `git` verbs outside `policy.GIT_LOOK` when the command is judged as a shell tool. The teeth row `os-guard` is still an empty cell. A program the policy allowed is not inspected command by command. The snapshot does not watch files outside the project, files matching `.gitignore`, or check byproducts. `task_desk.invoke` still relies on the vendor sandbox flags and a temp directory. `logic/hooks.py` is not wrapped around the CLIs.

**Observers run as the launching user.** Pytest and the chat servers are real processes. A candidate that is not the tiny chat example can do what that user can do, within the 18 KB declared-source cap of this runner. The cap limits how much source is copied. It does not filter imports of the standard library. Use a trusted tree or a separate Windows account, as `README.md` says.

**Digests are not authentication.** LiH's enforcer doc says digests identify inputs and do not authenticate writers. Anyone who can write `controller.sqlite3` can confuse a later reader. The cockpit's re-hash catches changed evidence files. It does not catch a writer who replaces the database and the files together with a consistent lie, because that writer is the same OS user.

**Job-life READING is not a pass.** The build records a claim whenever the decision file exists, including a blocked decision. The LiH phase is the verdict.

**The life train does not reach MERGED.** The build never emits `advance`. Red-main protection is real in the ticker and unused by the build log. There is no merge function in `src/eh`.

**Teeth gaps are honest and incomplete.** Six rules name a program that tests the refusal in temporary state. Three rules (`os-guard`, `one-orchestrator`, `secrets-stay-out`) have an empty cell because no program refuses yet. A rule nobody has written is not covered.

**Decay applies to the stores that implement it.** `eh.memory.Keeper` deletes a `state` item after 8 hours and a `decision` or `lesson` after 30 days. `instruction` never expires. Every planner and builder turn receives those standing lines when they fit the five-line budget. The OpenSearch project memory fades by its own half-lives and is recalled separately. Notes inside an approved plan travel with that plan. See [09-memory.md](09-memory.md).

**The consultant's option ids are not actuators.** `rotate`, `schedule`, `bind-route`, and `drop` are returned and stored. No module performs them, except `draft-stop` being written onto the build record and `seal` inside draft review.

**`apply_prompt` is not the live model.** Disabling the gate in that fixture is a substring check used by the static view.

**Auto-seal does not cover observers, map laws, features, transitions, or teeth.** Preview simulates them. An observer or a weakened law can be sealed only by the operator override on the Configuration page. Map laws, features, transitions and teeth have no seal.

**v2 drive is not the build.** Unattended feature sessions, `actions.rego` on every tool call, and TESTS-RED at map scale are in the vendor tree. S11 has not run. The chat `TEST-RED-PROOF` observer does run inside a chat-contract build, because that is v1.

**MCP registration is partial.** Live turns offer the single sealed `eh` MCP server (`scripts/eh_mcp.py`). The installer does not remove other MCP servers from `agy`. S4 left `unity-mcp` in place on the development machine. A model on that CLI can still see whatever else the user configured.

**Headless `invoke` still uses the old flags.** A task-desk plan or draft for Claude passes `--tools Read,Grep,Glob`. The sealed-copy worker is told to return JSON and is pointed at a temp directory. A live Task-page session is judged by `Policy` in the project directory instead. Codex `invoke` still passes `--skip-git-repo-check` and `--sandbox read-only`. A live Codex session uses the app-server with approval `untrusted`.

**No account rotation, no quota client.** A failed login is an error string.

**The prefix hash does not sign the log.** It detects a changed prefix on the next tick in the same database. It does not stop a process that truncates the database first.

**Content-Length and newline JSON are both accepted on MCP stdin.** Writes are newline JSON only. A client that only speaks framed responses will not parse this server. That was a measured choice, noted in the source comment.

**First-launch demo mutates a copy, not the vendor example.** `false-green` is created under the workspace demo. `vendor/lih/examples/chat` stays as shipped. Re-running the demo requires a new output directory because `demo()` uses `mkdir(exist_ok=False)`.

**Sealing a tightening rejudges recorded observations.** It does not re-run the servers. A law change that would have failed a fresh HTTP probe can still look eligible if the stored facts happen to satisfy the new prerequisite structure. The only eligible shape is "same rule, more prerequisites", so the new gate is stricter on paper. A prerequisite that the old facts do not mention becomes a Rego question against those facts. If that makes `allow` flip, the preview shows the flip. It still will not have executed the candidate.

**Any local program can talk to the cockpit.** POST requests are accepted from the cockpit's own origin, which stops other web pages. A local process that sets the same Host and Origin headers is not stopped. There is no per-launch operator secret. An agent that can open a socket to `127.0.0.1` can post `execute`, `approve`, `bind_gate`, or `policy`. The protection on the project folder is the turn policy, the hook, and the snapshot.

**Human review of a weakening is a recorded hold, not a lockout of the filesystem.** The operator can edit `teeth.json` or the vendor policies with a text editor. The harness does not run as a mandatory file-system filter. The protection is on the paths the cockpit and the build use.

## LiH's own adoption limits

`vendor/lih/README.md` and `docs/adoption.md` say production needs a reviewed read-only runtime and authority, an external digest, isolated candidate execution, and a protected CI job. `scripts/ci-gate.sh` and `ci/gitlab.yml` show the invocation shape. They are not installed in a remote project by `ehar`. No production merge protection is claimed.

A receipt's `kind` is `local-experiment-receipt`. The enforcer doc says it is not permission to merge or deploy.

## Failure modes worth recognizing

| Symptom | Likely cause |
|---|---|
| Cockpit still starting after a minute | First demo is running both chat stacks. Read `launcher.log`. |
| Port in use by another workspace | Health body did not match. Pass `--port` or the same `--workspace` and `--demo`. |
| `agy` status is not SUCCESS | Login, quota, or a model id the account cannot see. |
| Worker stage fails at JSON | The model returned prose. The candidate copy has no edits if parsing failed first. If `apply_edits` failed, it also has no edits. |
| Phase BLOCKED, directory kept | The gate ran. Open the decision under `state/evidence`. `recovery.option` should be `draft-stop`. |
| Phase ERROR | Observer crash, attempt budget, or receipt conflict. The job result's `error` field has the exception type. |
| Inject refused | Six physical lines or the character budget. The previous accepted text is unchanged. |
| Draft preview says stale | The editing pin moved, or the base item changed, or the draft id does not match the body. |
| Teeth row shows gap | Program cell empty or not importable. Not a silent pass. |
| Memory page and build disagree about startup text | The build uses the last accepted row for that run identity. A rejection in between does not replace it. |
| `lean-ctx is not installed` | `lean-ctx` or `lean-ctx.cmd` not on `PATH`, and `runtime\bin` not prepended. Portable mode depends on the launcher. |
| CPU readout refuses | `llama-server.exe` or the GGUF is missing, a label tokenized to more than one token, or the server did not become ready in 30 seconds. |

## Out of scope, restated from PROJECT.md

The 3D scene, the Markov world model, and VaM. A general multi-agent platform. Replacing Rego with the decision model. A model larger than the S6 budget. Publishing, force-pushing, or sealing a weakening without the user at the GUI.

A new failure is supposed to become a teeth row or a fixture, not a new agent role. That is a process rule for later sessions. The current `teeth.json` file has nine rows (six with active refusing test programs and three explicit gap rows: `os-guard`, `one-orchestrator`, `secrets-stay-out`).
