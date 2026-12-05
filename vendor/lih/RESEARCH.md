# Research and local grounding

Date consulted: 2026-10-28. Primary documentation and canonical project files were used. Findings below distinguish documented mechanisms from this proposal's judgments.

## 1. Existing work: what to reuse

| Approach | What the sources establish | Fit for LiH |
|---|---|---|
| OPA / Rego [R1-R3] | Declarative decisions over structured data; integration APIs; policy tests | Strong first candidate for evidence and action gates. Collection and enforcement remain integration work. |
| Cedar [R4-R5] | Principal/action/resource/context authorization; forbid overrides permit; default deny; skip-on-error diagnostics | Strong authorization alternative. Narrower than general evidence evaluation; errors need an explicit LiH refusal policy. |
| Quint [R6-R8] | Typed executable specifications based on TLA, simulation, model checking through Apalache, and model-based testing integrations | Closest match for precise flows and sequences. Do not invent a competing state-machine language first. |
| TLA+ [R9] | Mathematical descriptions of systems, particularly concurrency and distribution, with model-checking/proof tools | Strong foundation for ownership, approval races, outages, and shipping. An abstract model is not a verified implementation. |
| Alloy [R10] | Relational constraints, evolving structures, satisfying instances, and counterexamples | Useful for access relations, cardinality, scope, and configuration consistency; record analyzer scope and assumptions. |
| Lean [R11] | Machine-checked formal claims and proof objects; reasoning about mathematical and computational systems | Relevant analogy and selective high-assurance tool, not a universal harness gate. |
| Dafny [R12] | Preconditions, postconditions, invariants, and verification of code against annotations | Useful when code-level proof is warranted; correctness still depends on the specification. |
| Hypothesis / Schemathesis [R13-R14] | Stateful action-sequence generation and schema-driven API testing | Useful operational bridges. Schemas alone do not encode all business semantics or ownership rules. |
| Spec Kit [R15] | Structured agent processes, specifications, constitutions, templates, and extensible gates/workflows | Adjacent workflow infrastructure. The overview is not evidence that prose alone provides formal semantics or complete enforcement. |

### The particularly important discovery: Quint already connects these ideas

Quint's current repository links both an LLM-oriented specification toolkit and a model-to-implementation testing framework.

**Quint Connect** generates traces and replays them through an implementation driver, comparing observed state with the specification [R7]. Its documented implementation is for **Rust**. The concept is language-independent; an off-the-shelf Kotlin or Python binding was not established by this research.

**Quint LLM Kit** supports modeling, implementation from specifications, and related agent workflows [R8]. Its own README explicitly says the agents/tools have not been thoroughly evaluated for general public use. Treat it as substantial prior art and a candidate experiment, not evidence that reliable arbitrary application generation is solved.

**Implication:** LiH is not novel as "formal specifications plus LLMs." A useful contribution would be a project-wide contract/evidence/enforcement integration spanning workflow, product behavior, testing discipline, and implementation profiles.

### Tool defaults that matter

OPA documents that an undefined decision can return HTTP 200 without a `result` [R2]. It also documents that `opa test` succeeds when no tests run unless `--fail-on-empty` is used [R3]. Transport success and process success are not sufficient acceptance predicates.

Cedar documents skip-on-error: an erroneous policy does not contribute to the authorization decision [R5]. A valid permit can therefore coexist with an error elsewhere. LiH would need to reject relevant evaluation errors explicitly, not infer strict fail-closed behavior from default deny.

Quint's introductory verification command checks executions up to a stated step bound, while simulation samples executions [R6]. "No counterexample found" must always retain the method, scope, bounds, and assumptions.

## 2. What the YORA cockpit already teaches us

Read-only snapshot:

```text
directory: ../cockpit
commit:    e385be84e84fe67defd3df22c0e41919b03b88bc
worktree:  git status --short returned no entries at inspection
```

This was a focused examination of selected rules, not a full service-code or CI audit. No `.env` or credential files were read. No private project content was sent to external research services.

### A. The project already distinguishes enforced rules from advice

[`AGENTS.md`](../cockpit/AGENTS.md), especially Golden rules, identifies script-backed checks and advisory rules. [`scripts/ci/hook-checks.sh`](../cockpit/scripts/ci/hook-checks.sh), header, defines the actual gate, selectors, and the requirement that a check which cannot run is not green.

**LiH implication:** preserve this honesty. A formal-looking rule with no observer is not stronger than its prose equivalent. Classify each migrated rule as enforced, observed, human-reviewed, or unenforced.

### B. The proposed test-validity gate has unusually strong local material

[`docs/engineering/verification-checks.md`](../cockpit/docs/engineering/verification-checks.md), Conventions, already states:

- Absent or unparseable measurements must not silently become defaults.
- Counts need a presence floor; zero executed tests is not a clean suite.
- A gate must have a construction that makes it red.
- A prohibition needs a suite capable of constructing the forbidden state.
- A probe must identify its subject.
- Unobservable and observed-wrong are different outcomes.

**LiH implication:** this is a better first contract pack than importing every architecture decision. It supplies concrete failure modes and adversarial examples.

### C. Rules have scope and authority; ADR text is not the whole source

[`docs/decisions/README.md`](../cockpit/docs/decisions/README.md) says ADRs preserve reasoning, while operative rules live in other designated homes. Its catalogue records partial supersession.

[`targets/README.md`](../cockpit/targets/README.md), Precedence, distinguishes facts about existing code from normative decisions. [`docs/engineering/README.md`](../cockpit/docs/engineering/README.md) defines guide adoption and pipeline-wide binding.

The inspected records also demonstrate why extraction cannot be blind: the older ADR-0027 describes a CI posture later changed in the current registry; presentation execution/authentication descriptions are not perfectly synchronized across the inspected documents.

**LiH implication:** record source revision, authority, scope, and supersession. Where sources conflict, require an authoritative resolution; do not let an LLM choose whichever version is easier to implement. This research did not resolve those project discrepancies.

### D. There is a direct warning against contracts with no consumer

[`styleguide/README.md`](../cockpit/styleguide/README.md), The transcription rule, and [`ADR-0027`](../cockpit/docs/decisions/0027-how-the-ui-is-verified.md), amended Decision, record that a machine-readable component-contract mechanism was retired with no live consumers.

**LiH implication:** a schema, generated map, and many rule entries are not proof of value. Demand one real failing input at an actual required boundary before expanding the contract catalogue.

### E. There is also a successful structured-source pattern

[`ADR-0024`](../cockpit/docs/decisions/0024-generate-the-token-tiers-from-owned-data.md) explains why parsing prose token tables produced incorrect accept-sets. The current [`styleguide/README.md`](../cockpit/styleguide/README.md) identifies owned token data, generated artifacts, and a check for drift.

**LiH implication:** structured canonical meaning with derived representations is promising where real consumers exist. Retain rationale; do not generate or replace human reasoning merely to make every artifact uniform.

### F. Product rules cannot be reduced to workflow rules

[`ADR-0033`](../cockpit/docs/decisions/0033-chats-stay-strictly-private-no-sharing.md) scopes privacy to direct user chats and explicitly distinguishes Cowork. [`specs/411-chat-sharing-governance-default/spec.md`](../cockpit/specs/411-chat-sharing-governance-default/spec.md), AC-7, requires foreign-owner reads to look like not-found and a test that fails if the owner predicate is removed.

The current [`targets/presentation/decisions.md`](../cockpit/targets/presentation/decisions.md) states that denied and nonexistent reads have the same answer, while cancellation commands have their own distinct contract.

**LiH implication:** this is a useful portable behavior pilot, but "all denied actions return 404" would be an incorrect generalization. Scope and operation type are part of the logic.

### G. "Exactly the same appearance" is not the existing visual contract

[`ADR-0030`](../cockpit/docs/decisions/0030-this-pipeline-does-not-compare-pixels.md) removes pixel gates and says screenshots are not checks. [`specs/_template/AUTHORING.md`](../cockpit/specs/_template/AUTHORING.md), Verification, requires real-browser computed-value evidence for appearance and transition-sensitive checks for relevant UI claims.

**LiH implication:** preserve those rules in a YORA binding. The general language-replacement goal needs explicit observable experience requirements; do not claim exact visual equality or silently reintroduce screenshot comparison.

### H. Approval and outages require sequence-sensitive semantics

[`guardrails/git-workflow.md`](../cockpit/guardrails/git-workflow.md), Merge rules, describes the Review gate, narrowly scoped delegation, separation of implementation and verification, and ordered multi-repository shipping.

[`docs/gitlab/outages.md`](../cockpit/docs/gitlab/outages.md) distinguishes an operation failing from an outcome becoming uncertain, and requires reconciliation rather than blind replay.

[`scripts/ci/live-work-claim-checks.py`](../cockpit/scripts/ci/live-work-claim-checks.py) contains an existing executable model of claim recognition, ordering, and release legality.

**LiH implication:** reuse existing predicates and fixtures where possible. Model approval lifetimes, candidate revisions, and uncertain side effects; a list of independent true/false rules will miss ordering and race conditions.

## 3. Conclusions and unresolved claims

**Supported:** machine-readable contracts, policy decisions, executable state models, and model-based tests already exist and can be combined. The cockpit has suitable concrete rules and cautionary history.

**Proposed, not established:** combining them into LiH will reduce agent drift, context cost, or rework enough to justify contract maintenance. That needs a measured pilot against the current workflow.

**Not established:** formulas improve an LLM's understanding by themselves; finite tests prove arbitrary program equivalence; any selected tool can verify an entire heterogeneous application automatically.

No formal toolchain was installed or executed for this research. Public documentation was read live on the consultation date; this is not a version-pinned release, security, licensing, or maintenance audit.

## Primary sources

- **R1 - OPA language:** <https://www.openpolicyagent.org/docs/policy-language>
- **R2 - OPA integration:** <https://www.openpolicyagent.org/docs/integration>
- **R3 - OPA policy testing:** <https://www.openpolicyagent.org/docs/policy-testing>
- **R4 - Cedar policy semantics:** <https://docs.cedarpolicy.com/policies/syntax-policy.html>
- **R5 - Cedar authorization and errors:** <https://docs.cedarpolicy.com/auth/authorization.html>
- **R6 - Quint language and bounded-verification walkthrough:** <https://github.com/quint-co/quint> and <https://quint.sh/docs/getting-started>
- **R7 - Quint Connect:** <https://github.com/quint-co/quint-connect>
- **R8 - Quint LLM Kit:** <https://github.com/quint-co/quint-llm-kit>
- **R9 - TLA+ creator's overview and tools:** <https://lamport.azurewebsites.net/tla/tla.html>
- **R10 - Alloy:** <https://alloytools.org/about.html>
- **R11 - Lean, Theorem Proving in Lean 4, introduction:** <https://lean-lang.org/theorem_proving_in_lean4/Introduction.html>
- **R12 - Dafny tutorial:** <https://dafny.org/latest/OnlineTutorial/guide>
- **R13 - Hypothesis stateful testing:** <https://hypothesis.readthedocs.io/en/latest/stateful.html>
- **R14 - Schemathesis:** <https://schemathesis.readthedocs.io/en/stable/>
- **R15 - Spec Kit overview:** <https://github.com/github/spec-kit>
