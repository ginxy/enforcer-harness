# Real YORA integration

The YORA explorer is grounded in the sibling cockpit, not the Python/Node demo.
No cockpit file, guardrail, tracker state, remote ref or repository setting is
changed. This is a read-only integration **into LiH**, not an installation of LiH
as YORA's production referee.

## Run and inspect

```bash
./lih yora --cockpit ../cockpit --output build/yora
open build/yora/index.html
```

The command refuses an uncommitted cockpit or output inside that cockpit. It
captures committed HEAD and the existing `origin/main` base in a Git bundle,
splits it into hash-identified candidate parts, and reconstructs a private
checkout. Tracked skill symlinks and history are retained. Untracked files,
including the local `.env`, are not imported.

Each invocation creates a new snapshot, companion project, sealed authority and
evidence run. `build/yora/index.html` points at the newest report; older snapshots
and decisions remain intact. `build/yora/project-location.json` records the
companion project's path, also printed by the CLI.

Use that project's path for focused agent context:

```text
./lih context --project <printed-project.json> --focus YORA-CONTEXT-FLOOR --max-chars 1000
```

The source catalogue is a separate, sealed asset. Neither it nor the whole ADR
collection is inserted into the small generated agent context.

## What is actually executed

One invocation of the captured **unmodified** `scripts/ci/hook-checks.sh`, with no
selector and no skip-list override. Its own stage inventory must match the
reviewed integration; a new/unknown stage requires review instead of disappearing.
The gate's existing demotions, suite scoping and observation limitations are
preserved and disclosed, not reclassified as passed tests.

Normal stdout is `gate.log`. Bash tracing and stderr are retained separately in
`gate-trace.log`; tracing does not rewrite the checker or replace it with LiH
greps. Its prefix is deliberately not exported to child checkers, so a suite
asserting on its own Bash trace sees the original trace format. Complete
canonical per-suite logs and `run.txt` are copied out before the private checkout
is removed. The collector associates the canonical `want` boundaries and
`_hc_record_error` calls with the final verdict. A missing stage, interrupted run,
unrecognized verdict or inconsistent error count is not accepted. PASS means the
actual canonical stage completed within **its own documented scope**, not that
every application behavior named nearby was tested.

The runner uses a temporary HOME, scrubbed gate/CI overrides, four suite workers,
the installed Python environment, and a 900-second gate limit. This environment
is recorded; it is not claimed to be the GitLab CI image. No dependency is
installed inside the cockpit. If `docker-compose` is installed on PATH, only its
resolved executable is exposed as a plugin in the temporary HOME; Docker
credentials and the user's Docker configuration are never copied.

External Git transports and prompts are disabled. The private checkout's
`origin` is deliberately unavailable, rather than a local bundle masquerading as
an up-to-date GitLab server. A branch needing the real freshness probe can
therefore go red. That is a measurement limitation, never permission to bypass
YORA's outage/freshness rules.

Two controlled constructions run the real selected checks afterwards:

| Construction, private copy only | Required observation |
|---|---|
| Grow `AGENTS.md` beyond the instruction-floor baseline | The actual `context-floor` gate fails for instruction growth |
| Insert a tracked README conflict marker | The actual `conflicts` gate fails for that marker |

Detection counts only if the corresponding full-run baseline was healthy and
the intended failure message is present. A broken setup is not red proof. Original
private-copy bytes are restored; original cockpit bytes were never changed.

Workflow visualization calls the real `live-work-claim-checks.py` resolver on its
own fixture histories and checks the expected results. The canonical full gate
also executes the protocol's consumer pins and additional `resolve_live` cases.
These are real resolver executions over fixture identities, **not live GitLab
claim acquisition, approval or merge operations**.

## What the sources mean

The source reader includes actual content, canonical paths, line numbers,
SHA-256 digests and the captured commit. It imports the **current ADR index**, not
every historical decision indiscriminately, and keeps partial-supersession notes.
Operative target/engineering rules, executable checks and ADR rationale have
different authority labels. Golden-rule text retains its actual script-backed,
human-gate or advisory classification.

No automatic prose-to-policy translator is claimed. Stage requirements are a
reviewable binding to the original executable predicates. Product/workflow
requirements are selected translations with source citations, not an exhaustive
formalization of the entire application. Conflicting source descriptions remain
visible; neither an old ADR nor the importer silently overrules the operative
home.

## Why the whole contract can remain blocked

The map deliberately includes five real obligations that this local observer
cannot establish:

| Obligation | Evidence still needed |
|---|---|
| Direct-chat ownership and not-found privacy | Actual authenticated presentation-service and persistent-data observations |
| UI conformance | Actual design-contract/browser and full blocking journey results |
| Valid service tests | Presentation zero-skip inventory and real agent MySQL evidence |
| Review and ordered shipping | Authenticated current-revision approval and linked-MR evidence |
| Live freshness and outage posture | Real current remote/GitLab observations, not cached refs |

These are bound to explicit UNKNOWN observers. They are mandatory, not advisory
waivers; the overall CLI exits **1** even if every local script is green. Red
script results are also retained, not repaired or hidden to make the pitch green.
The portable API's evidence is never reused as evidence about YORA.

## Sharing and production

The HTML embeds the selected YORA sources and normalized observations, so it
works offline. Keep the referenced `runs/` evidence files alongside it if the
team should open the full logs. The candidate bundle contains committed private
repository history: do not redistribute the whole capture without reviewing its
contents and the recipients' access.

Candidate execution is local, **not an OS/resource sandbox**. External Git
transport restrictions are not general network containment. A protected runner,
reviewed authority digest, isolated candidate execution, real application/live
workflow adapters and required protected CI configuration are still necessary
for production enforcement. This integration performs none of the tracker or
merge mutations needed to install those controls.
