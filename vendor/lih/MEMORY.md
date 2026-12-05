# LiH project memory

Updated: 2026-10-29. Last full implementation verification and YORA observation:
2026-10-28.

This is an agent handoff, not acceptance authority or fresh evidence. Read the
sections relevant to the task; do not preload the entire document at startup.
Executable contracts, reviewed authority, current source files, and actual
evidence take precedence over this historical summary.

## 1. Fast resume

- Project: **Logic in Harness (LiH)**, a working local executable-contract framework.
- Goal: **deterministic acceptance, not deterministic generation**.
- Implementation and real YORA integration are delivered. The YORA contract is
  intentionally **BLOCKED**, not unfinished because its dashboard is red.
- Latest observed YORA result: 20/21 canonical stages PASS; the suites stage
  fails on `repo-cleanup.test.sh`. Five additional mandatory obligations are
  UNKNOWN because real product/live-workflow observers are not implemented.
- The sibling cockpit was inspected and captured read-only. No production CI,
  merge protection, tracker state, application service, or policy was changed.
- This directory was not a Git repository during implementation. No real
  repository commits were made; tests create isolated fixture commits.
- No services or background tasks were intentionally left running.

```bash
# Inspect the delivered artifacts without recollecting evidence.
open build/yora/index.html
open build/demo/index.html

# Validate the framework, not the live YORA application.
bash scripts/verify.sh

# Recollect genuine YORA evidence; allow roughly 10 minutes.
# Exit 1 is expected while mandatory observations remain UNKNOWN or FAIL.
./lih yora
```

Default `./lih check` and `./lih context` use the portable demo's `project.json`,
not the captured YORA project. For YORA, obtain the companion project path from
`build/yora/project-location.json` or the output of `./lih yora`, then use:

```text
./lih context --project <companion-project.json> --focus YORA-CONTEXT-FLOOR --max-chars 1000
```

**v2 (2026-10-29):** the user judged v1 "too slim": a post-hoc gate, not an
engine that can drive an agent through 100 features. v2 is the logic engine
that governs the whole build. It is described in section 13. Sections 2–12 are v1.

## 2. User intent and non-negotiable design

The user wants a compact logic map that reduces reliance on long prose
instructions and constrains agent drift. It must cover product behavior,
engineering/test validity, and ordered workflows. They also need substantial
visualization and real YORA examples to explain the idea to their team.

Keep these decisions:

- Layer A defines required meaning and dependencies; Layer B binds requirements
  to concrete observers and implemented predicates.
- A rule without an effective observer is not green. Missing capabilities stay
  visible as mandatory UNKNOWN obligations, not silent omissions.
- Every required obligation must PASS, and its prerequisites must pass.
  Passing unrelated gates never compensates for a failure.
- Tests must establish a nonempty expected inventory, real execution, no
  required skips, and meaningful intended-defect detection.
- Include reachable success cases. An implementation denying everything, or a
  gate that always refuses, is not a valid solution.
- The implementation agent must not weaken authority, invent measurements, or
  certify its own success.
- Language replacement means observational equivalence over the declared
  contract and scenarios, not identical generated code or arbitrary programs.
- Formulas alone do not guarantee better LLM reasoning. The machine checker
  and real enforcement boundary are the useful mechanism.
- Generate small task-scoped context. Do not copy all ADRs or this memory into
  every agent's initial prompt.

The runtime uses PASS, FAIL, UNKNOWN, and ERROR. A rule can additionally be
prerequisite-blocked; the explorer displays BLOCKED. None of these non-passing
conditions authorizes acceptance.

## 3. Architecture and canonical files

```text
reviewed Layer A + reviewed Layer B
  -> sealed authority + externally approved digest where required
  -> identified candidate snapshot
  -> real observers + raw artifacts
  -> schema-validated facts
  -> checksum-pinned OPA/Rego decision
  -> exit 0 only when every mandatory obligation passes
```

| Location | Responsibility |
|---|---|
| `AGENTS.md` | Tiny agent entry point and trust-boundary reminders |
| `project.json` | Default portable-demo project, not the YORA companion |
| `contracts/chat.json` | Portable Layer A: IDs, requirements, dependencies |
| `bindings/local.json` | Portable Layer B: exact candidate inventory, observers, required cases |
| `schemas/` | Project, contract, binding, evidence, and source-catalogue validation |
| `policies/checks.rego` | Explicit predicates, including fail-closed measured gate results |
| `policies/` | Dependency-aware acceptance policy and Rego tests |
| `src/lih/project.py` | Loading, validation, paths, source identity, sealing, focused context |
| `src/lih/engine.py` | Fresh collection, subject stability, OPA pin/capabilities, decision validation |
| `src/lih/observers.py` | Observer dispatch and normalized measurement boundaries |
| `src/lih/conformance.py` | Real HTTP/SQLite conformance and intended-defect observations |
| `src/lih/workflow.py` | Concrete generic review/revision transition boundary |
| `src/lih/process.py` | Bounded subprocesses, separate logs, process-group cleanup |
| `src/lih/yora.py` | Real source catalogue, snapshot/companion generation, integration command |
| `src/lih/cockpit.py` | Canonical YORA execution, stage attribution, red proofs, claim replay |
| `src/lih/render.py` | Historical HTML rendering with artifact digest verification |
| `src/lih/cli.py` | CLI orchestration, demo scenarios, starter generation |
| `src/lih/ui/` | Offline HTML/CSS/JavaScript explorer; no frontend dependencies or server |
| `conformance/` | Shared API scenarios and concrete workflow histories |
| `models/review.qnt` | Executable abstract approval/revision model |
| `examples/chat/` | Minimal Python and Node implementations plus real test source |
| `scripts/ci-gate.sh`, `ci/gitlab.yml` | Protected-runner invocation examples, not installed branch protection |
| `tests/` | Python validation, policy integration, observation, and YORA regression tests |

OPA runs with a restricted side-effect-free builtin allowlist. Evaluation does
not obtain ambient time, random values, or network results. Collection supplies
facts explicitly. The engine rejects undefined, malformed, incomplete, or
internally inconsistent decisions, not merely nonzero evaluator exits.

Authority snapshots include the relevant reviewed configuration and assets.
Sealing identifies a baseline; it does not mean a human approved that baseline.
Candidate files are explicitly inventoried and hashed before/after observation.
Generic candidate copying rejects symlinks. YORA preserves tracked symlinks by
reconstructing a verified Git bundle inside its dedicated observer instead.

## 4. Setup, commands, and validation

Supported local environment: macOS or Linux, Git, curl, uv, and Node >=22.13.
Use `.venv`, not system Python. The implementation was verified on macOS ARM64
with Python 3.12.12, Node 25.8.1, and Java 21.0.9.

Pinned tooling:

- Python project requires >=3.12; setup selects Python 3.12.
- Runtime dependency: `jsonschema==4.25.1`.
- Development dependencies: `pytest==8.4.2`, `ruff==0.14.2`.
- OPA 1.21.4: `.tools/opa`, per-platform SHA-256 values in `tools.json`.
- Quint 0.33.1: local npm dependency, pinned by `package-lock.json`.
- Java >=17 is needed only for optional bounded model verification.

```bash
# Bootstrap when dependencies are absent or need restoring.
bash scripts/setup.sh

./lih check
./lih context --focus CHAT-NO-DISCLOSURE --max-chars 1000
./lih seal --output build/authority-v1
./lih gate --authority build/authority-v1 --candidate examples/chat
./lih report build/runs/<run-id> --output build/report.html
./lih init build/my-project-contract

bash scripts/verify.sh
npm run model:verify
```

`setup.sh` uses frozen uv dependencies, checksum-verifies the OPA bootstrap, and
runs `npm ci --ignore-scripts`. Do not reinstall dependencies just to inspect
files or make documentation changes.

Command semantics:

- `check`: schema/binding/dependency validation only; no behavioral acceptance.
- `context`: includes prerequisite closure; a hard character budget, not an
  estimated token budget. It fails instead of dropping requirements.
- `seal`: creates a non-overwriting authority snapshot.
- `gate`: always collects fresh evidence; never consumes an agent-supplied JSON
  verdict as proof.
- `gate --pin <digest> --require-pin`: requires an external authority digest and
  authority outside the candidate tree; still not proof of OS isolation.
- `report`: explains stored evidence and verifies referenced artifact digests;
  it never authorizes an action.
- `init`: creates an intentionally incomplete starter. It must block until
  placeholders are replaced. A captured YORA/non-JUnit pack is not a generic
  JUnit starter template.

Exit codes: 0 = accepted; 1 = policy blocked; 2 = configuration, collection
boundary, or evaluator error. `demo` deliberately contains blocked scenarios;
inspect each recorded verdict rather than interpreting its command as a claim
that every demonstration candidate is accepted.

`scripts/verify.sh` runs Ruff lint/format checks, OPA format/tests with
`--fail-on-empty`, pytest, Quint typechecking/tests, and `./lih check`.

Last completed verification:

| Check | Historical result |
|---|---|
| Python tests | 38 PASS |
| Rego tests | 7 PASS |
| Quint executable tests | 2 PASS |
| Ruff, formatting, model typecheck, structural validation | PASS |
| Optional original bounded model check | No counterexample through 10 transitions |
| Documentation checks | 7 documents, 40 local links, fences and JSON blocks valid |
| Browser checks | Desktop interactions, all seven YORA mobile views, portable regression PASS |

These are historical results, not permission to skip validation after a change.
Documentation-only edits do not require rerunning the expensive YORA gate.

## 5. Real observations already implemented

**JUnit:** executes a no-shell argv command against the candidate snapshot,
parses real JUnit XML, and checks approved nonempty required-case inventory.
Missing reports, malformed XML, duplicate case names, skips, runner failures,
assertion failures, and setup errors are not interchangeable successes.

**HTTP/SQLite:** starts actual Python and Node loopback HTTP services against
real SQLite, runs shared scenarios, independently changes persistent data, and
compares observable responses. The `X-Demo-User` header represents fixture
identities only; it is not real authentication or YORA authorization evidence.

**Intended-defect detection:** creates defective source variants and requires
the intended assertion to fail. Setup/import failures do not count as a
successful negative proof.

**Generic workflow:** replays valid and invalid revision/approval transitions.
Rejected transitions must preserve state. Identities are fixture roles, not
authenticated GitLab actors.

**Subject:** records source identity, snapshot correspondence, and before/after
stability independently of the candidate's success claims.

**Cockpit and unavailable:** execute the real YORA integration or record a
specific mandatory UNKNOWN. See the following sections.

The portable demo has 13 obligations and three real runs:

- `Guard intact`: ACCEPTED.
- `Ownership removed`: BLOCKED by actual test/privacy observations.
- `Everything hidden`: BLOCKED because valid owner access/persistence fails.

Its scenarios cover owner access, foreign-owner hiding, missing-resource hiding,
matching public errors, persistence, implementation equivalence, and revision-
bound independent review. This is a bounded direct-chat read example, not an
entire application or a complete privacy-channel proof.

## 6. Authentic YORA integration

Source project: sibling `../cockpit`, originally
`/Users/kai/Projects/AIVS/cockpit`. LiH lives in
`/Users/kai/Projects/AIVS/logic-in-harness-lih`; use relative paths on other
machines.

Captured revision:

```text
e385be84e84fe67defd3df22c0e41919b03b88bc
```

The imported catalogue has 95 selected real source records, including 46
current ADR records, actual operative rules, engineering guides, executable
checks, Golden rules, source line references, SHA-256 digests, and supersession
annotations. It is not an exhaustive formalization of every cockpit document.

Authority distinctions matter: ADRs preserve rationale; operative target packs,
guides, skills, and adopted checks have their own authority and scope. Some
registry/presentation descriptions are not perfectly synchronized. Conflicts
remain visible; the importer does not silently resolve them.

`create_pack` refuses a dirty tracked cockpit, output inside the cockpit,
non-root source paths, existing destinations, and an unreviewed canonical stage
inventory. It reads committed content, not local `.env` or other untracked files.
The CLI chooses a new `snapshot-<id>` each time; an existing `build/yora` is normal.

Capture and execution:

1. Bundle committed HEAD and the existing `origin/main` base/history.
2. Split the bundle into 3,000,000-byte parts, below the generic 5,000,000-byte
   candidate-file limit; pin metadata and bundle/gate digests.
3. Generate a companion Layer A, Layer B, catalogue, and sealed authority.
4. Reconstruct a private Git checkout, including tracked skill symlinks.
5. Execute the captured, unchanged `scripts/ci/hook-checks.sh` with no selector
   and no skip-list override.
6. Attribute its own errors to stages through separate shell tracing and check
   attribution against its actual final verdict.
7. Preserve full baseline suite logs, then run controlled red constructions and
   canonical claim-history replay.
8. Write normalized evidence, the decision, compact context, and offline HTML.

The 21 reviewed stages, in canonical order:

```text
secret skills claims symlinks guardrails commits conflicts xref adr
portability legacy suites binding tokens yaml packs context-floor model
guide-bytes spec-preflight read-floor
```

The companion contract has 30 mandatory obligations: subject identity, these 21
stage obligations, full-gate completion, genuine red proof, canonical claim
replay, and five unavailable product/live observations.

The original stage's exclusions and limitations are preserved. Stage PASS means
the canonical stage passed within its own scope, not that every nearby product
claim was tested. Missing/interrupted/inconsistent attribution is never PASS.
A measured `gate` predicate needs exactly one well-formed matching case; absent,
duplicate, or malformed cases cannot produce green.

Execution uses a temporary HOME/XDG directory/TMPDIR, installed Python on PATH,
four suite workers, scrubbed override variables, and a 900-second full-gate
limit. System/global Git configuration and prompts are disabled.
`GIT_ALLOW_PROTOCOL=file` permits local fixture remotes but blocks external Git
transports. `origin` deliberately points to an unavailable offline URI, not a
bundle pretending to be a fresh server.

This is not general network containment, an OS sandbox, or the GitLab CI image.
Long local suite execution is normal; do not add selectors, bypass checks, or
reduce scope merely to finish faster.

## 7. Exact delivered YORA evidence

Latest delivered snapshot and run, as recorded on 2026-10-28:

```text
build/yora/snapshot-d0f644b2/project/project.json
build/yora/snapshot-d0f644b2/authority/project.json
build/yora/runs/run-c70e3ff28d32/
```

Stable user-facing entry points:

```text
build/yora/index.html
build/yora/report.json
build/yora/project-location.json
build/yora/agent-context.txt
```

The pointer and public HTML move to the latest capture on another `./lih yora`
run. Old snapshots and decisions remain historical; do not assume these IDs
always identify the latest run.

Result: **BLOCKED / exit 1**. Of 30 obligations, 23 PASS, 2 FAIL, and 5 UNKNOWN.
The two failures are the suites stage and its dependent full-gate completion;
they are not two unrelated underlying suite failures.

Of the **21 canonical stages**, 20 PASS and only `suites` FAIL. Do not count
`unfiltered`, `red-proofs`, and `claim-replay` as additional canonical stages;
they are also present in the observer's measured case list.

Sole remaining failing suite: `repo-cleanup.test.sh`. Its `#781 AC-5` closed-WAL
registry test observed an initially absent `data.db-wal` become an empty file.
The database SHA-256, size, and nanosecond mtime stayed unchanged. This establishes
the failed local observation, not its upstream root cause or the result in
YORA's CI image. Do not label it a proven pre-existing YORA defect.

Retained failure log:

```text
build/yora/runs/run-c70e3ff28d32/observers/cockpit/canonical-suite-logs/37-repo-cleanup.test.sh.log
```

Other evidence under that run includes `decision.json`, `input.json`,
`subject.json`, `environment.json`, `observers/cockpit/gate.log`,
`observers/cockpit/gate-trace.log`, proof/replay artifacts, and the complete
canonical suite logs plus `run.txt` (98 files in that suite-log directory).
Original stdout can mention the now-removed private checkout; use the retained
artifact links, not that obsolete temporary path.

Both real controlled failures were detected correctly:

- Grow private `AGENTS.md`: actual `context-floor` rejects instruction growth.
- Add a tracked conflict marker to private `README.md`: actual `conflicts`
  rejects that marker.

Proof acceptance requires a healthy corresponding baseline, intended message,
and expected failure exit. Private bytes are restored; original cockpit bytes
were not changed.

The actual `live-work-claim-checks.py` resolver successfully replayed 19 canonical
fixture histories. The full gate also exercises additional live-resolution
fixtures. None of this is live claim acquisition or authenticated approval.
Lane labels are derived from actual cockpit instructions.

Saved screenshots are `build/yora/overview.png`, `contract-map.png`,
`sources.png`, `workflow.png`, and `mobile.png`.

## 8. Five intentional mandatory gaps

| Obligation | Missing real observer |
|---|---|
| `YORA-CHAT-PRIVATE` | Authenticated presentation-service ownership and persistent-data privacy behavior |
| `YORA-UI-CONFORMANCE` | Actual chat-ui design-contract/browser checks and complete blocking journeys |
| `YORA-SERVICE-TESTS` | Presentation zero-skip test inventory and real agent MySQL evidence |
| `YORA-REVIEW` | Authenticated current-revision approval, actor authority, and linked shipping order |
| `YORA-LIVE-FRESHNESS` | Actual remote/GitLab availability, freshness, and outage reconciliation |

These use explicit `unavailable` observers and always produce UNKNOWN. They
remain mandatory even when every local script passes. Never substitute the
portable demo's SQLite/API results, cached refs, a local Git bundle, screenshots,
or an agent's assertion.

## 9. Debugging lessons: do not regress

**Bash tracing must not leak into child suites.** The first full run exported
custom `PS4`, corrupting a path-claim suite that checks its own default `bash -x`
output. The fixed runner installs the parent prefix through `BASH_ENV`, unsets
`BASH_ENV` inside that setup, and uses `export -n PS4`. Normal stdout and
trace/stderr are separate. Do not require `BASH_XTRACEFD` on macOS Bash 3.2.
A regression verifies that a child Bash still sees `PS4="+ "`.

**Temporary HOME must not hide an installed Compose plugin.** The first run's
Compose test returned 125 despite working host Compose. The fixed runner
resolves installed `docker-compose` with `shutil.which` and symlinks only the
resolved executable into temporary `~/.docker/cli-plugins/docker-compose`.
Never solve this by restoring real HOME, copying Docker config/credentials, or
installing a new dependency into the cockpit. The final run cleared that failure.

**Preserve baseline logs before mutation and cleanup.** Copy regular files from
private `.hook-checks-logs/` into observer `canonical-suite-logs/` before proof
runs can overwrite them. The initial prototype lost its individual suite logs;
they cannot be reconstructed by pretending a new run is the old one.
That earlier run is `run-1d8193340930`; its Compose and path-claim failures were
adapter issues corrected before the delivered run, not proven upstream defects.

**Mobile overflow can be text, not an oversized element box.** Compact observed
claim-result JSON overflowed the workflow panel. The fix is
`#trace { overflow-wrap: anywhere; }`. Inspect `scrollWidth/clientWidth` as well
as bounding rectangles; do not merely hide document overflow.

**Historical context needs a real project path.** New decisions record
`project_path` pointing to the sealed project. Do not treat a run's evidence
`input.json` as a project configuration. Very early intermediate records lacked
this field; preserve their evidence rather than rewriting historical decisions
to manufacture current metadata.

Focused regressions are in `tests/test_yora.py`, including private source
capture, real Bash attribution, child trace isolation, installed-plugin
exposure, baseline log preservation, mandatory gaps, malformed measured cases,
catalogue digest validation, and historical context.

## 10. Visualization and verification scope

The HTML is self-contained and works via `file://`: no web server, frontend
build, CDN, LLM judge, or network request is needed. It includes a rule graph,
stage/gap board, observer artifacts, source/ADR search, source authority and
supersession, Golden rules, claim traces, red proofs, and generated context.
Keep `runs/` beside the HTML to retain functional full-log links.

Final browser automation verified source digests, 46 current ADR records,
supersession display, 21 gate rows, 30 rule nodes, five gaps, two real red proofs,
claim replay, local artifact links, copy controls, CLI-identical focused context
under 1000 characters, all seven mobile views at 390x844, and the portable demo.
No JavaScript errors or external requests were observed.

Browser tests were run through the installed Playwright skill in headed
Chromium, using an owned `/tmp` script. The script was removed after success;
there is no committed Playwright test suite or new browser dependency here.
Load the browser skill and create a fresh temporary script if UI changes need
verification. The view IDs are `overview`, `map`, `bindings`, `workflow`,
`context`, `adopt`, and `sources`; the portable demo omits `sources`.

Screenshots are explanatory artifacts, not product appearance proof. YORA's
existing decisions reject pixel-comparison gates. Any real appearance observer
must honor the operative computed-value/journey requirements, or obtain an
authorized change to that contract.

## 11. Formal methods and research boundaries

Implemented: JSON Schema for structure, OPA/Rego for decisions over explicit
facts, one executable Quint model, and separate concrete trace replay. No
general-purpose expression DSL, graph database, or LLM acceptance judge.

The Quint model covers Spec / Build / Review / Done, revisions 0 through 2,
independent approval, invalidation on revision change, and guarded merge.
Its tests and original bounded check do not prove the Python implementation,
arbitrary concurrency, complete application equivalence, or unbounded safety.

The optional checker uses Apalache 0.62.4 through the pinned Quint release.
Its initial run emitted an upstream gRPC/protobuf security warning. Keep the
optional checker local/isolated and do not expose its server. The LLM kit was
not installed or run.

Research considered Cedar, TLA+, Alloy, Lean, Dafny, Hypothesis, Schemathesis,
Spec Kit, Quint Connect, and Quint LLM Kit. Quint Connect's documented integration
was Rust-oriented; no off-the-shelf Python/Kotlin equivalence driver was
established. No claim that this general combination is novel was made.

Reduced drift, fewer repair loops, and lower total context/maintenance cost
remain hypotheses needing a measured pilot against YORA's existing workflow.
Finite scenario success is not a general equivalence proof.

`CONCEPT.md` and `RESEARCH.md` preserve the original research stage. Their old
"proposed / not implemented" statements and plan checkboxes are historical,
not the current implementation inventory. Do not automatically execute that
old plan or infer that the delivered runtime is missing.

## 12. Safe continuation and production adoption

If continuing implementation, choose a concrete missing observer, review its
meaning/scope against current operative YORA authority, add valid and intended-
failure cases, implement real collection, and review/reseal the changed
authority. Do not add a generic metadata layer or translate all prose blindly.

Keep the original cockpit read-only unless the user separately authorizes work
there. The surviving cleanup-suite failure needs investigation, not weakening
the imported gate. Preserve raw evidence and distinguish local-environment
behavior from conclusions about production.

Production enforcement still requires a reviewed read-only runtime/authority,
an externally approved digest, actual process/resource isolation, a protected
required CI job, and appropriate branch/approval controls. An agent sharing the
operator's OS identity can edit local tools; Python subprocesses do not solve
that trust problem.

CI examples use `LIH_TRUSTED_HOME`, `LIH_AUTHORITY_DIR`,
`LIH_AUTHORITY_SHA256`, `LIH_CANDIDATE_DIR`, and `LIH_OUTPUT_DIR`. Configuration
outside the candidate's write authority must enforce these choices. None of
those production controls was installed by this work.

Captured bundles contain committed private repository history. The HTML embeds
selected private YORA sources. Review recipients and contents before sharing;
do not upload them to third-party services. Original untracked credentials were
not read or imported.

The owned development capture `build/yora-source-check` and temporary browser
helper were removed. Preserve actual snapshot/run history. Do not delete the
workspace, foreign changes, or old evidence to make the current result cleaner.

Further reading, on demand:

- [README.md](README.md): current quickstart, commands, and architecture.
- [docs/yora.md](docs/yora.md): exact real integration scope and reproduction.
- [docs/adoption.md](docs/adoption.md): observer extension and production trust boundary.
- [CONCEPT.md](CONCEPT.md): original reasoning and logical design.
- [RESEARCH.md](RESEARCH.md): original research and primary-source references.
- [examples/test-evidence-gate.md](examples/test-evidence-gate.md): worked evidence-gate example.

## 13. v2 logic engine: governed unattended build

User intent (restated 2026-10-29): the engine is part of the harness. It
decides what the agent may do, which feature comes next, and what each feature
must satisfy. It should be deterministic at the abstract level (quantified laws
over a typed product map) and turn those laws into concrete checks, so that one
instruction can build a whole platform without steering the agent. YORA
(`../cockpit`) is read-only reference only. The proving ground is a greenfield
17-feature `taskboard` service.

Layers and files:

- **Map (A):** typed elements in `maps/taskboard.json`: features, entities,
  fields, endpoints, scenarios, `extends`. Schemas are in `logic/schemas/`. The
  law library is `logic/laws/platform.json`, with 19 quantified laws.
- **Profile (B):** `profiles/python-stdlib/`. It holds the scaffold (a kernel the
  agent may not edit) plus rules: layers, forbidden imports, the platform guard.
- **Rego (`logic/rego/`):**
  - `derive` builds obligations `LAW@element` and scope.
  - `decide` gives PASS/FAIL/ERROR/UNKNOWN per obligation, a BLOCKED verdict
    behind failed prerequisites, and `allow`.
  - `work` handles next feature, stop control and escalation.
  - `actions` authorizes each tool call.
  - Python only measures.
- **Engine (`src/lih/logic/`):**
  - `model.py`, `opa.py`, `authority.py` (seal and pin)
  - `measure.py` (pytest, static layers, guard-off mutant), `probes.py` (HTTP law probes)
  - `gate.py` (snapshot → derive → measure → decide)
  - `workspace.py` (state machine, kernel, claim/judge/submit/accept/escalate)
  - `hooks.py` (Copilot CLI `preToolUse`, `agentStop` with `MAX_STOP_BLOCKS=5`, `sessionStart`)
  - `drive.py` (one `copilot -p` per feature), `board.py` (HTML board),
    `commands.py`, `shell.py`, `agent.py`
- **Docs:** `docs/atlas.html` (guided, diagrammed overview for a cold reader;
  self-contained HTML, numbers read from `build/pilot/taskboard/`),
  `docs/engine.md` (architecture, evidence, trust boundary) and
  `docs/authoring.md` (maps, laws, profiles).

Commands: `./lih map check`, `workspace init|reseal`, `drive`, `board`. Inside
the candidate the agent runs `./lih next|scope|verify|submit`.

Evidence (all in `scripts/verify.sh`):

- `tests/test_logic_gate.py` takes a hand reference (`tests/fixtures/taskboard/projects_core`).
  The reference is ACCEPTED, and each of 17 single-defect variants is REJECTED
  with the named obligation in FAIL. Runs in about 2 minutes.
- `tests/test_logic_engine.py`: 39 tests (lint, derive, scope, work, 28 hook action cases).
- `logic/rego/work_test.rego`, `opa fmt/check`.

Pilot results (2026-10-29, `build/pilot/taskboard`, candidate `pilot/taskboard`):

- **17/17 features accepted unattended**, each in its first Copilot session, none escalated.
- 67 min, about 690 AI credits.
- Final run: 186/186 obligations PASS over all 19 laws, with 137 agent-written tests.
- The engine caught 2 `LAYERS` violations in `verify`; the agent fixed them.
- 19 of 442 tool calls were denied (16 shell `for` loops, 3 `mkdir` before the fix).
- Gate time grew from 9 s to 161 s, caused by the scaffold `serve_forever` 0.5 s poll on every test
  shutdown. Fixed with `poll_interval=0.01` (77 s → 6 s for 137 tests). The pilot keeps
  its sealed old kernel. Details are in `docs/engine.md` § Pilot.
- Not yet proven: 100-feature scale, a second profile/stack, and a map
  written by someone other than the engine author.

Gotchas, do not regress:

- **The authority pin covers the live engine Python** (`src/lih/project.py`,
  `process.py`, `logic/*.py` and the module set). Editing or adding any of these
  makes every workspace's hooks error, and `preToolUse` then denies everything.
  Never edit engine Python while a drive runs. Afterwards run
  `./lih workspace reseal --state <state>`, which keeps state. Rego, maps, docs
  and tests are safe, because workspaces use their sealed copy.
- On macOS, `killpg` gives EPERM when only a zombie leader is left. The
  `process._signal_group` helper tolerates it.
- A boot failure is a FAIL (`boots.started=false`), not an ERROR.
  ERROR/UNKNOWN behind a failed prerequisite gets the verdict BLOCKED.
- OPA treats any rule named `test_*` as a test. The function is called `required_test_name`.
- Real Copilot hook payloads: toolName `bash` `{command, description}`, `create`
  `{path, file_text}`, `view` `{path, ...}`. `toolArgs` may be a JSON string.
  `create` makes parent directories. `mkdir` of scope ancestors is allowed
  (`creates_scope_directory`). Shell `for`/`do` loops are denied by the allowlist.
- macOS has no `timeout`; BSD sed has no `\b`. Ruff excludes `pilot/`, because
  that is agent output.

Honest boundary:

- Agent tests run as the same OS user.
- Hook timeouts fail open.
- Reads are allowed anywhere.
- The shell allowlist is best effort.
- SQL layer detection is heuristic.
- One profile only (python-stdlib).

This is a governed local build, not production enforcement (see section 12).
