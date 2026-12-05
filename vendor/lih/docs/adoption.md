# Using and extending LiH

## The trust boundary, before the commands

LiH separates three things: the implementation being tested, the authority
describing success, and the runner collecting evidence. A project can be small
in agent context without being shallow in verification.

Local demonstration mode makes no OS-isolation claim. Source variants execute
with your current user's privileges. Only run code you trust here.

For adversarial agent use, provision a separate trusted runner:

1. Install a reviewed LiH source checkout and dependencies; mount it read-only.
2. Review contract meaning, source inventory, required tests, scenario fixtures,
   predicates, and observer implementation. Seal a new authority directory.
3. Store the printed manifest SHA-256 in protected CI configuration outside the
   candidate's write authority. A digest is not a secret.
4. Mount authority read-only outside the candidate tree. Candidate processes must
   not have the credentials, mounts, or OS privileges to change the runtime,
   evidence collector, authority, or approval identity. Isolation is an operator
   responsibility, not provided by a Python subprocess.
5. Install the required job from `ci/gitlab.yml` through protected CI
   configuration. Block merges on its failure. Prevent changes from removing the
   job, changing its runner, or replacing its authority pin.

Set `LIH_TRUSTED_HOME`, `LIH_AUTHORITY_DIR`, `LIH_AUTHORITY_SHA256`,
`LIH_CANDIDATE_DIR`, and `LIH_OUTPUT_DIR`. Invoke the trusted installation's
`scripts/ci-gate.sh`. Missing pins fail before observation; authority changes fail
hash checks; all configured rules remain mandatory.

An externally pinned report mode establishes which baseline was requested. It
does **not** attest that the operator actually supplied isolated hardware or
permissions. No self-reported Boolean can establish that.

## Defining a project

Run `./lih init build/my-project-contract` for a deliberately incomplete companion
pack. It blocks until you replace its placeholder source and required test name.
Run the installed kit's CLI with `--project path/to/project.json` on `check`,
`context`, and `seal`.

Layer A names requirements and dependencies. Layer B maps every requirement to
a real observer and an implemented policy predicate. Missing bindings, unknown
observers, duplicate IDs, invalid schemas, escaping paths, and dependency cycles
are rejected. There is no "advisory mandatory rule" or automatic waiver.

`candidate_files` is an explicit list of all source/configuration files relevant
to this acceptance surface, including test sources and imported local modules.
Files are copied into a fresh snapshot and hashed before/after collection.
Symlinks and missing files are refused. Do not claim whole-project acceptance
from an inventory that omits project surfaces. The runtime dependencies and
environment must also be controlled by the trusted runner.

Seal again only after an authorized semantic review. A new snapshot is a new
baseline; replacing a manifest cannot preserve an externally approved digest.
Snapshots refuse overwrite. Run fresh evidence for the selected baseline.

## Observers that exist today

**JUnit command:** a no-shell argv command using `{python}`, `{candidate}`, and
`{artifacts}` placeholders. It must write `{artifacts}/junit.xml`. Configure
nonempty `required_cases`. Case names must be unique within the collected report.
The collector distinguishes assertion failures, skipped cases, setup errors,
missing reports, malformed XML, runner exit, and expected inventory. It records
the raw log and report. This protocol works with other JUnit-producing runners;
pytest is the exercised implementation.

**HTTP/SQLite conformance:** launch declared loopback services, initialize real
SQLite, replay shared scenarios, independently update persistent data, compare
public responses, then repeat against controlled defective source copies. The
current protocol expects `--db <path>` and a first stdout JSON line containing
the allocated port. Redirects and HTTP proxying are disabled. The demo header
`X-Demo-User` represents synthetic identities only and is not authentication.
Actual YORA adoption needs its real authenticated identity seam and persistence
binding; changing a header in a fixture is not authorization proof.

**Concrete workflow replay:** call the built-in transition boundary with reviewed
traces, asserting successful transitions and rejected actions with no state
change. Actor identities are fixture roles. This is not a GitLab merge adapter.

**Subject observer:** automatic source snapshot identity and before/after
stability checks; never supplied by the implementation agent.

**YORA cockpit gate:** `./lih yora` captures the clean committed cockpit, including
Git history/base and tracked symlinks, then runs the actual unfiltered gate in a
private checkout. Its own recorded errors are attributed through separate shell
tracing; missing/inconsistent attribution is never PASS. Original exclusions,
stdout, stderr/trace, controlled failures and canonical claim replays are kept.
External Git transports are disabled; a bundle never impersonates a current remote.
See [the exact integration scope](yora.md).

**Unavailable observation:** explicitly records UNKNOWN with a reason. This
binds a required but not-yet-observable obligation without inventing success,
removing it from the contract, or trusting an agent's explanation.

Each observer writes normalized facts and raw artifacts. Missing measurement is
UNKNOWN; collection/parsing failure is ERROR. Rego computes requirement statuses;
observers do not supply a trusted "all good" verdict.

## Adding an enforced element

For an existing predicate: add the Layer-A requirement and its Layer-B binding,
update scenarios/inventory, add a focused positive and negative test, and review
the new authority.

For a new observation type: implement its collector in `src/lih/observers.py`,
define its facts and policy predicate in `policies/checks.rego`, and update the
binding schema. New predicate names are explicit, not expressions evaluated from
YAML. Extend the side-effect-free builtin allowlist only if required and reviewed.

Every new gate needs a meaningful failing construction and a valid success
construction. An always-deny gate is not acceptable. A negative case passing
because setup failed is not detection of the intended defect.

No automatic natural-language-to-policy adoption exists. An agent can draft a
translation, but a human must approve its meaning, domain, exceptions, and
supersession. Keep ADR rationale rather than duplicating editable rule prose.

## Model, traces, and assurance

`models/review.qnt` models Spec / Build / Review / Done, revisions 0 through 2,
independent approval, invalidation on revision, and guarded merge. Its executable
tests cover a valid merge and a changed revision; the optional model check
searches the invariant through 10 transitions.

This is bounded analysis of an abstract model, not an unrestricted proof of the
Python implementation. The concrete observer separately replays meaningful
traces; no generated trace-to-implementation equivalence proof is claimed.
The generic JUnit observer can bind additional model-test commands if a project
makes a pinned model runner a mandatory requirement.

The pinned Quint release uses Apalache 0.62.4 by default. During the initial local
bounded check, its gRPC/protobuf dependency emitted an upstream security warning.
Use the model checker only in a local isolated environment; do not expose its
server. It is optional and is not needed by the acceptance gate. The setup does
not install or run the LLM kit.

## Reports and small context

`./lih demo` generates a self-contained HTML file. No network request or LLM call
is needed to view it. Artifact digests are checked when generating a report.
HTML uses text nodes and escaped embedded JSON, never HTML supplied by a
candidate. A historical report is explanatory and cannot authorize an action.
Its files are not a tamper-proof attestation store.

Use the small `AGENTS.md` at session startup and request a focused context through
the CLI. Dependency closure is included. If an exact character budget is exceeded,
the command fails rather than dropping requirements. The machine gate always
evaluates the entire selected project contract, even if the agent saw one slice.

## Current limitations

Linux and macOS source-checkout installations are supported. Windows process
management, hosted services, authenticated remote workflow adapters, multi-repo
atomic operations, automatic source-to-rule coverage inference, browser-based
appearance observers, and arbitrary-language proof are not implemented.

Timeouts terminate known process groups but are not a resource sandbox. Pinning
authority does not pin every operating-system dependency. An acceptance surface
is only as complete as its reviewed source inventory, observers, and contract.
The sample API covers one direct-chat read surface, not every possible privacy
channel or timing side channel.
