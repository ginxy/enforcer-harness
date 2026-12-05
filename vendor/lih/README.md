# Logic in Harness (LiH)

**A project contract an agent can reason about, but cannot declare itself to have satisfied.**

A working local framework: two compact contract layers, checksum-pinned OPA/Rego,
real evidence collectors, a fail-closed CLI gate, an executable Quint workflow
model, and an interactive **offline visual explorer**. No LLM is used to judge
acceptance. The original research remains in [CONCEPT.md](CONCEPT.md) and
[RESEARCH.md](RESEARCH.md).

## v2: the logic engine that drives an agent through a whole product

v1 judges one candidate. v2 governs the build. A typed product map
(`maps/taskboard.json`, 17 features) and a library of quantified laws
(`logic/laws/platform.json`) derive every obligation (`LAW@element`) for every feature. Rego
selects the next feature, authorizes each Copilot CLI tool call through hooks, and judges
real evidence:
- HTTP probes,
- pytest,
- static layer analysis,
- a guard-off mutant that proves the isolation tests can fail.

`lih drive` then runs one unattended Copilot session per feature until the map is done.

```bash
./lih map check maps/taskboard.json
./lih workspace init --map maps/taskboard.json --candidate pilot/taskboard --state build/pilot/taskboard
./lih drive --state build/pilot/taskboard          # unattended; see drive.log
./lih board --state build/pilot/taskboard && open build/pilot/taskboard/board.html
```

Guided overview with diagrams (how a build flows, the gate-by-gate control flow, how the engine is built, the laws,
the map, the pilot evidence): open [docs/atlas.html](docs/atlas.html) in a browser.
Architecture, lifecycle, evidence and trust boundary: [docs/engine.md](docs/engine.md).
How to write maps, laws and profiles: [docs/authoring.md](docs/authoring.md).

## Step determinism: a small log-driven enforcer

An agent's structured "finished, tested, all green" record can **trigger verification,
not certify success**. A periodic `./lih enforcer tick` uses durable state to select
the next job; only a fresh passing LiH gate can schedule a local receipt. Run
`./lih enforcer demo --output build/enforcer-step-demo` with a new output directory
to compare two green claims: the intact candidate reaches DONE, the defective one
stays BLOCKED. This standalone experiment uses the v1 gate, not the v2 drive.
See [step contract, scheduling and crash semantics](docs/enforcer.md).

## Start with the real YORA project

```bash
./lih yora
open build/yora/index.html
```

This imports the sibling cockpit's actual instructions, operative target packs,
engineering guides, current ADR catalogue and supersession notes. It executes the
**unchanged, unfiltered** `scripts/ci/hook-checks.sh` on a private committed Git
snapshot, attributes the real stage outcomes, and demonstrates two intended
failures in disposable copies. The original cockpit is not changed.

The YORA explorer adds revision-pinned sources, a searchable ADR/rule reader,
canonical claim-history replay, and explicit observation gaps. Actual application
tests, live Review approval and remote freshness are **UNKNOWN**, not borrowed
from the portable demo. Consequently an overall **BLOCKED / exit 1 is expected**
until those real observers are bound. A local script pass is not merge approval.

See [the YORA integration guide](docs/yora.md) for scope, reproduction and sharing.

## See it working

Requirements: macOS or Linux, `git`, `uv`, Node >=22.13, and `curl`. Java >=17 is needed
only for the optional bounded model check. Installation is local to this source
checkout; this is not a hosted service.

```bash
bash scripts/setup.sh
./lih demo
open build/demo/index.html        # macOS; or open this file in any browser
```

The demo **actually runs** three candidates: correct ownership, ownership removed,
and an implementation hiding everything. It accepts only the first. Each run
starts Python and Node HTTP services against real SQLite, executes a real pytest
suite, creates controlled defective source variants, and replays approval traces.
All child services are stopped afterwards.

The explorer visualizes both layers, the dependency graph, actual responses,
red proofs, workflow sequences, evidence links, and focused agent context.
Changing its selected scenario changes only the displayed historical run.

## The whole system

```mermaid
flowchart LR
  A["Layer A: contract IDs + requirements"] --> B["Layer B: observer bindings"]
  B --> C["Frozen candidate snapshot"]
  C --> D["Real tests / HTTP / SQLite / workflow"]
  D --> E["Normalized evidence + raw artifacts"]
  A --> F["Pinned Rego acceptance policy"]
  E --> F
  F --> G{"Every required gate PASS?"}
  G -->|yes| H["Exit 0: accepted"]
  G -->|no, unknown, error| I["Nonzero: blocked"]
  E --> J["Offline visual explanation"]
  A --> K["Small task-scoped agent context"]
```

| What | Canonical location |
|---|---|
| Project meaning, IDs and dependencies | [`contracts/chat.json`](contracts/chat.json) |
| Real observers, exact source inventory and checks | [`bindings/local.json`](bindings/local.json) |
| Executable predicates and all-gates policy | [`policies/`](policies/) |
| Schemas and immutable authority snapshots | [`schemas/`](schemas/) / `lih seal` |
| Shared API scenarios / concrete workflow traces | [`conformance/`](conformance/) |
| Executable formal approval model | [`models/review.qnt`](models/review.qnt) |
| Tiny agent entry point | [`AGENTS.md`](AGENTS.md) |
| Trust model, extension and CI adoption | [`docs/adoption.md`](docs/adoption.md) |

## Everyday commands

```bash
./lih check
./lih context --focus CHAT-NO-DISCLOSURE --max-chars 1000
./lih seal --output build/authority-v1
./lih gate --authority build/authority-v1 --candidate examples/chat
./lih report build/runs/<run-id> --output build/report.html
./lih init build/my-project-contract
```

`check` validates structure, not behavior. `seal` records a baseline, not human
approval. `gate` **always collects fresh evidence** and never accepts a supplied
JSON verdict. Exit codes: `0` accepted, `1` policy blocked, `2` configuration,
collection boundary, or evaluator error.

All configured obligations are mandatory. `context --focus` includes prerequisites
and never changes gate scope. Its budget is an exact character limit, not a claimed
model-specific token count. The agent need not preload the research documents.

## Verify the framework

```bash
bash scripts/verify.sh
npm run model:verify             # optional: bounded invariant check, 10 steps
```

The dashboard itself needs no server, build tool, CDN, or JavaScript dependencies.

## Honest enforcement boundary

A green runner exit, many passing gates, or an attractive report cannot override
one mandatory failure. PASS, FAIL, UNKNOWN, and ERROR remain distinct.

This checkout demonstrates **deterministic acceptance**, not identical code
generation or a proof of an entire application. It observes the explicitly listed
candidate files and scenarios, not unspecified project surfaces.

An agent sharing your OS identity can edit local tools. Production use requires
a reviewed, read-only runtime and authority, an external authority digest, isolated
candidate execution, and a protected required CI job. The provided
[`scripts/ci-gate.sh`](scripts/ci-gate.sh) and [`ci/gitlab.yml`](ci/gitlab.yml)
implement the gate invocation; repository permissions and protected pipeline
configuration must be set by your operator. No production merge protection is
claimed to have been installed here.

The cockpit remains untouched. Its real content and gate scripts are imported
read-only; no protected YORA CI adoption, policy change, tracker operation,
application-service execution or production merge authorization is implied.
