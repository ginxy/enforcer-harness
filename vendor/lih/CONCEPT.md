# LiH: executable project contracts

Status: proposal, not implementation. Date: 2026-10-28.

Implementation follow-up: the original proposal below is preserved as the design
record. The working local framework, supported scope, and remaining trust-boundary
requirements are now documented in [README.md](README.md) and
[docs/adoption.md](docs/adoption.md). The current v2 engine derives obligations from
typed maps and laws and governs unattended feature delivery; see
[docs/engine.md](docs/engine.md), including the exact determinism guarantees and limits.
The checklist below is the original plan, not a
claim that every long-term acceptance criterion has been proven.

## 1. The idea, made precise

Instead of asking an agent to remember every rule, give it a versioned project model and make consequential actions conditional on independently checked obligations.

```text
human intent
    -> approved contract
    -> implementation by an agent
    -> observations from trusted tools
    -> deterministic acceptance decision
    -> authorized transition, or an explained refusal
```

The agent proposes changes and repairs failures. It does not decide which obligations apply, certify its own reports, or authorize exceptions.

This combines established ideas: design by contract, policy as code, state-machine specifications, model-based testing, and evidence-based delivery. [RESEARCH.md](RESEARCH.md) describes the relevant tools and prior art.

If "Lin" means **Lean**, that is a useful analogy: a proof assistant checks a claim rather than trusting the author's explanation. But ordinary LLMs are not universally required to solve mathematics through Lean, and symbolic notation does not automatically make their reasoning reliable. LiH should depend on machine checking, not on a claim that models intrinsically understand formulas better than language.

## 2. Two layers, with three different subjects

### Layer A: project meaning

Describe what must remain true, independently of implementation:

| Subject | Examples |
|---|---|
| Product behavior | Who can see a conversation; what survives reload; which error is observable |
| Engineering evidence | A required test actually ran against the candidate revision; a negative case detects the forbidden outcome |
| Agent workflow | Who may approve; which transitions are legal; what happens when the tracker is unavailable |

These are different models, not interchangeable sections of one giant Boolean expression. A well-governed workflow can still produce a defective product. A correct feature can still lack acceptable delivery evidence.

### Layer B: operational bindings

Bind abstract requirements to concrete mechanisms:

| Abstract requirement | Binding in one implementation |
|---|---|
| Verify ownership isolation | An API test with two real principals and real persistence |
| Check rendered token conformance | A real-browser computed-style assertion |
| Establish executed-test inventory | A collector for that runner's discovery and result reports |
| Enforce approval before merge | A required CI decision plus protected-branch and approver controls |
| Observe workflow authority | An authenticated tracker adapter and a current grant record |

Bindings can change with language and framework. The product requirements should not change merely because Kotlin becomes Rust.

Some architecture requirements are intentionally implementation-specific: "use JDBC" or "no declarative transactions" cannot survive every language rewrite unchanged. Keep those in an explicit implementation profile. Replacing the profile requires an authorized decision, not an agent silently dropping inconvenient constraints.

## 3. What an element in the map contains

A contract element needs more than a name and a predicate:

```text
stable ID and revision
domain types and scope
preconditions
required outcomes and forbidden outcomes
state transitions, if applicable
evidence obligations and required assurance
dependencies
source and human approval
operational binding
```

For example, `chat.foreign-owner-read-hidden` applies to direct user chats, not automatically to Cowork conversations. It requires the same public not-found outcome for a nonexistent chat and a foreign-owned chat, without exposing transcript or citation data.

The source establishes why that is required. The binding establishes how it is checked. Neither replaces the other.

Useful map relationships include `requires`, `constrains`, `observed-by`, `enforced-at`, and `supersedes`. Start with files and stable IDs; a graph database or graphical editor is not necessary.

Every mandatory element must identify an enforcement boundary. An unbound element is **unenforced**, not green. Human judgments may be explicit obligations, but must be labeled as judgments rather than deterministic proofs.

## 4. Minimal logical semantics

The following is design notation, not an executable language shipped here.

Let:

```text
C = approved, immutable contract bundle
S = identified candidate snapshot, including all relevant repositories
P = verification plan
E = observed evidence
R(C, S) = required obligations derived from approved scope rules
```

An evidence-backed obligation has one of four results:

| Result | Meaning |
|---|---|
| PASS | Its required evidence and assurance conditions are satisfied |
| FAIL | An observed condition violates it |
| UNKNOWN | Evidence is absent, insufficient, stale, or unobservable |
| ERROR | Parsing, collection, or evaluation failed |

`UNKNOWN` should retain its cause: "not yet measured" differs from "this driver cannot observe the host." Neither authorizes advancement.

```text
verification_accepted(C, S, P, E) =
    plan_admissible(C, S, P)
    AND required_inventory_present(C, S, E)
    AND evidence_bound_to_candidate(C, S, E)
    AND every_required_test_has_accepted_result(C, S, E)
    AND every_required_evidence_obligation_is_PASS(C, S, E)

feature_accepted(C, S, E) =
    verification_accepted(C, S, P, E)
    AND every_other_applicable_mandatory_obligation_is_PASS(C, S, E)
```

`P` is the plan identified by `E`; the evaluator must verify that binding, not accept an unrelated plan.

There is no weighted score. Ten passing gates do not cancel one failed mandatory gate.

### Avoid four logical traps

**Empty sets:** "all required tests passed" is vacuously true if no tests were discovered. An approved inventory or presence floor must establish that the required subject existed. A legitimately test-free change needs an explicit scope rule, not an empty report.

**Missing applicability:** a rule may be inapplicable only after its scope has been evaluated successfully. Missing scope information is unknown, not "not applicable." The implementation agent must not be able to remove obligations by editing its own scope declaration.

**Unreachable antecedents:** an invariant can hold because its triggering situation never occurs. Include positive reachability cases: an owner can read a chat, a valid feature can reach acceptance, and the forbidden state can actually be constructed in a negative fixture.

**Inconsistent requirements:** "everything is forbidden" satisfies many safety rules while delivering nothing. Check satisfiability, required capabilities, and reachable success paths. Model checks can help within declared bounds; they do not establish completeness of human intent.

### Action authorization

For governed actions, such as opening admission or merging:

```text
allow(action) =
    explicit_permission
    AND complete_valid_context
    AND applicable_obligations_pass
    AND no_applicable_prohibition
    AND no_evaluation_error
```

Default-deny applies to these governed actions. It need not become a permission ceremony for every harmless local edit.

Engine defaults require care: Cedar can skip a policy that errors; OPA can return an undefined decision. The integration must explicitly reject malformed, undefined, errored, or incomplete decisions rather than assuming an engine's "deny by default" covers every failure mode.

## 5. Tests must earn the right to count

Your proposed test gate is important, but it has both a pre-run and a post-run half.

**Before running:** check the plan's scope, required subjects, allowed observation layer, approved collector, and required negative cases.

**After running:** check actual discovery and execution, skips, subject identity, environment, assertions' observable results, and required red-proof evidence.

Some properties of a test can only be evaluated by executing it. No static rule can establish that every test meaningfully protects its intended behavior.

```text
admissible plan
    -> execution
    -> validated evidence
    -> accepted verification
```

If the validity gate fails, the test results **do not establish acceptance**. Do not falsify their raw outcome:

```text
runner:       128 passed
evidence:     UNKNOWN -- required persistence suite did not execute
verification: BLOCKED
```

This expresses "a priori failed for acceptance" without confusing an implementation defect with an observation failure.

Red proofs should demonstrate the intended violation, not just any nonzero exit. A broken database connection is not proof that a test detects missing ownership isolation. Apply negative-case obligations proportionately to the gate or behavior being changed; do not require a separate mutation of every legacy test on every run.

The [worked example](examples/test-evidence-gate.md) specifies this in more detail.

## 6. Sequences need state machines, not just dependency lists

A gate graph answers "what must be established before this decision?" A state machine answers "what may happen next?" Keep the concepts separate.

Use an acyclic dependency graph for one evaluation. Use explicit state-machine cycles for rework, retries, and recovery.

For a simplified delivery model:

```text
Spec -> Build -> Review -> Done
           ^       |
           +-------+  decline and rework
```

This is not a replacement for YORA's full lane model. A real binding must preserve Backlog, Sprint, Blocked, admission, delegation, and recovery rules.

Specify both:

```text
safety:
    always(merged(candidate) implies valid_approval_for(candidate))

progress:
    under stated availability and fairness assumptions,
    admitted work eventually completes or reports a defined terminal outcome
```

Never promise unconditional completion: external services and humans may remain unavailable forever. A bounded operational timeout is measurable; a general liveness theorem needs explicit environmental assumptions.

Quint or TLA+ is a better fit than a policy query for exploring concurrent owners, stale approvals, late events, and partial shipping. A model checker checks the model under its configured scope and bounds. It does not automatically prove the scripts implement that model.

The bridge is conformance testing: generate or hand-author traces, replay them against the real mechanism, observe normalized outcomes, and compare them with permitted model behavior.

### Implementation follow-up: condense procedures into steps

A long-running session needs more than an exit gate: its next consequential job should
not depend on the agent remembering a handoff. A periodic controller can consume a
structured event and calculate `(next state, permitted job)` from `(current state, event)`.
The schedule controls *when* the controller looks; the transition law controls *what*
it does. Persisting the transition and pending job together lets a restarted worker
resume without reinterpreting a conversation.

In the [runnable enforcer experiment](docs/enforcer.md), the agent's completion claim
only schedules verification. A fresh, revision-bound gate result can schedule a receipt;
a false green claim cannot. This is a separate guarantee from deterministic acceptance:
the laws judge evidence, while the step controller enforces the order of effects.

## 7. Enforcement is the essential part

```text
                         approved contract bundle
                                  |
agent proposes -> controlled boundary -> evaluator -> allow / refuse
                                  ^
                                  |
                       trusted observations
```

There are three distinct levels:

| Level | What it provides |
|---|---|
| Advisory | The agent sees a rule or receives a refusal message |
| Acceptance enforcement | CI and branch protection prevent unacceptable work from merging |
| Action containment | A tool boundary or restricted credential prevents a forbidden action before its side effect |

A CI gate cannot undo data already exposed by a tool call. A local hook cannot contain an agent that has unrestricted shell access and bypass credentials. Runtime containment requires that every relevant route to the protected effect be mediated; a wrapper around one tool is insufficient.

For a first pilot, target **acceptance enforcement**. Describe runtime prevention as future work unless the actual permissions and tool paths justify it.

The trusted side should control:

- The contract revision and mandatory scope calculation.
- Evidence collection, including source identity and raw artifacts.
- Evaluator version and its restricted built-ins.
- Branch protection and merge/approval authority.

The implementation agent may propose changes to those assets, but cannot activate a weakened policy in the same run it is supposed to satisfy. Use a protected baseline and a separate authorized policy-change process.

Hashes establish identity, not truth. A signed report written by the implementation agent is still self-attestation. A trusted collector must obtain the result independently; an agent-controlled runner or adapter remains part of the trust problem.

### Revision and concurrency safety

Bind acceptance evidence to at least:

```text
contract digest
candidate repository/revision vector
verification plan and expected inventory
collector and adapter versions
toolchain/environment identity
raw-artifact digests
```

Bind approvals and grants to their actual scope and lifetime too. Changed code, contracts, relevant configuration, or revoked authority invalidate affected decisions.

Check and perform a governed transition against the same authoritative version, using a conditional update or equivalent server-side protection where available. Otherwise a green check on revision A may authorize revision B.

Do not invent a cross-repository atomic merge guarantee. Where the platform cannot supply one, use ordered shipping, explicit partial outcomes, and reconciliation after ambiguous responses.

## 8. What "the same application in another language" means

Two implementations satisfying the same incomplete constraints can still be very different.

A useful target is **observational equivalence relative to an agreed contract**, not identical internals:

```text
normalize(observe(implementation_A, scenario))
    =
normalize(observe(implementation_B, scenario))
```

Normalization may remove generated IDs and permitted timing variation. It must not erase a difference the product contract cares about.

Specify observations at several levels:

| Level | Contract examples |
|---|---|
| Domain | Ownership, allowed state changes, idempotency, conservation rules |
| API/events | Errors, payloads, ordering, cancellation, reconnect behavior |
| Experience | Visible steps, exact copy where required, focus, empty/error states |
| Presentation | Tokens, geometry constraints, responsive behavior, accessibility |
| Operations | Data compatibility, recovery, resource bounds, migration behavior |

Conformance to a specification is weaker than equivalence between implementations. A model allowing several outcomes may accept both implementations even when they choose different ones. Decide whether that variation is permitted.

Finite trace replay supplies evidence for the scenarios exercised, not a general equivalence proof. Formal refinement proofs require a much stronger connection between implementation semantics and specification.

For LLM-generated output, define allowed variation and hard invariants. A stochastic answer need not be byte-identical to be valid. An LLM judge's opinion is not a deterministic proof and must not silently become the gate's authority.

YORA currently rejects pixel-comparison gates. A pilot must preserve that decision. Exact visual identity is therefore not a claim this proposal makes; any stronger visual oracle needs an explicit product and governance decision.

## 9. Recommended technology boundary

**First pilot:** structured contract metadata plus OPA/Rego for decisions over collected facts. Reuse an existing schema format for report shape. Do not invent a general-purpose expression language inside YAML.

**Sequence-heavy extension:** Quint, with one small reference state model and a real trace-replay adapter. Its existing Connect framework is Rust-oriented; Kotlin/Python integration still requires investigation and adapter work.

**Later, selectively:** Alloy for relational constraints and counterexamples; Lean or Dafny for isolated proof-heavy algorithms where the assurance benefit warrants the cost.

OPA is not a temporal model checker. Quint is not a replacement for branch protection. Lean is not a drop-in verifier of arbitrary generated Angular, Kotlin, and Python applications. No single tool solves all three problems.

Keep the deterministic kernel side-effect-free: no ambient time, random choices, or network reads during evaluation. Supply collected facts explicitly, pin evaluator behavior, and enforce collection/resource limits. Deterministic decisions do not imply deterministic observations or generated implementations.

Agents can receive a generated, task-scoped view: applicable elements, required observations, permitted next actions, and failure explanations. Derive it from the canonical contract rather than maintaining another prose copy. Keep an auditable record of omitted and inapplicable obligations.

## 10. Adopt without recreating the cockpit's failed machinery

The cockpit records both successful executable checks and retired declarative contracts with no live consumers. That should determine the adoption strategy.

Do not translate ADRs wholesale. They preserve rationale and supersession history; current binding rules also live in target packs, engineering guides, skills, and gates. Some historical statements are no longer operative.

For each selected rule:

```text
identify current authority and scope
    -> draft predicate and examples
    -> human validates meaning and exceptions
    -> implement real observation and enforcement
    -> demonstrate valid acceptance and intended rejection
    -> make that check a required gate
```

During migration, the approved existing rule remains authoritative until the executable replacement is explicitly adopted. Afterwards, generate the short operative reference where appropriate; retain rationale and historical records without turning them into a second editable rule set.

Make semantic changes visible: adding a required condition, removing a prohibition, widening scope, and weakening assurance are policy changes, not formatting.

## Improvement Plan

Proposed future work only. The paths below do not exist yet; this research did not implement or execute these commands.

### Tasks

1. [TASK_ID: T1] Agree one bounded contract pack for test-evidence validity.
   - File(s): proposed `contracts/test-evidence.json`, `schemas/evidence.schema.json`.
   - Verification: human review of a positive example and each forbidden/unknown case; explicit scope, inventory authority, and trust boundary.
2. [TASK_ID: T2] Implement the decision gate and fixture tests; depends on T1.
   - File(s): proposed `policies/evidence.rego`, `policies/evidence_test.rego`.
   - Verification: `opa test policies/ --fail-on-empty`; exercise every row in the worked example's decision table.
3. [TASK_ID: T3] Connect one real test runner and required CI job; depends on T2.
   - File(s): proposed `adapters/<selected-runner>/`, that pilot repository's CI configuration.
   - Verification: run a real valid candidate and controlled missing-report, skip, wrong-revision, and ineffective-negative-case variants through the same required job.
4. [TASK_ID: T4] Establish one portable product contract; depends on T3.
   - File(s): proposed `contracts/chat-isolation.json`, `conformance/chat-isolation/`.
   - Verification: unchanged external assertions accept two minimal implementations and reject an implementation with the ownership guard removed.
5. [TASK_ID: T5] Model one sequence-sensitive workflow only if the pilot exposes that need; depends on T3.
   - File(s): proposed `models/review.qnt`, `conformance/review/`.
   - Verification: simulation and model checking with recorded bounds; replay valid and invalid approval/revision traces against the real boundary.

### Acceptance Criteria

- [ ] An authorized, valid candidate can pass; an always-deny gate does not qualify.
- [ ] Every required negative fixture fails for its intended reason.
- [ ] Missing, malformed, empty, stale, wrong-subject, or required-skipped evidence never authorizes advancement.
- [ ] The actual protected boundary rejects a failing decision; an informative report alone does not qualify.
- [ ] The agent cannot activate weaker rules or forge accepted evidence with its ordinary implementation permissions.
- [ ] Every decision names contract revision, candidate identity, applicable obligations, and inspectable evidence.
- [ ] One portable behavior contract runs unchanged against two implementations.
- [ ] Claims distinguish observed tests, bounded model checking, human judgment, and formal proof.

Measure valid-case acceptance, injected-defect rejection, false refusals, repair iterations, evaluation cost, and contract-maintenance effort. Compare the same cases with the existing prose-and-checks workflow; where that workflow already rejects them, LiH's benefit must be clarity, reuse, or cost rather than a claimed new detector.

Do not expand if the pilot produces mostly declaration files, cannot observe its subjects, or needs an expensive bespoke language to express a handful of checks.

## 11. Decisions needed before implementation

The recommendation is deliberately narrower than the long-term vision. Before coding, choose the first runner/repository, approve the first contract's meaning, establish who controls policy changes and evidence, and decide whether the first deployment is advisory or actually merge-blocking.

No whole-project migration, new production dependency, workflow replacement, or removal of human review is implied by this concept.
