# Worked example: a green run that must not count

This is a contract-design example, not executable configuration. Identifiers, predicates, report shape, and proposed checks below are illustrative. No test, mutation, policy evaluator, or application described here was executed in this research.

## 1. Scope and source

Use one hypothetical change to direct-chat ownership enforcement.

The relevant existing YORA sources are:

- [Verification checks](../../cockpit/docs/engineering/verification-checks.md): missing measurement, subject identity, presence floors, negative constructions, and observer limitations.
- [Chat privacy decision](../../cockpit/docs/decisions/0033-chats-stay-strictly-private-no-sharing.md): direct user chats remain private; Cowork is a different domain.
- [Privacy regression contract](../../cockpit/specs/411-chat-sharing-governance-default/spec.md), AC-7: foreign-owner message reads look like not-found and the test fails when ownership filtering is removed.
- [Current presentation decisions](../../cockpit/targets/presentation/decisions.md): denied and nonexistent reads have the same public answer.

These relative paths are intended to resolve from this file in `logic-in-harness-lih/examples/`; the cockpit is the sibling of `logic-in-harness-lih`.

The example's public not-found comparison covers the status and normalized response body, including no transcript or citation content. It does not claim to prove timing-side-channel indistinguishability.

## 2. Layer A: the portable product contract

Use typed concepts rather than framework-specific classes:

```text
User
DirectChat(owner: User, messages: Message[])
PublicResponse(status, body)

read_messages(actor: User, chat_id: ChatId) -> PublicResponse
```

Assume authenticated users and a contract-defined normalizer that removes only permitted request-specific values.

```text
CHAT-OWNER-CAN-READ:
    given an existing chat and its owner,
    read_messages(owner, chat.id) returns the contracted success response
    containing that chat's messages.

CHAT-FOREIGN-OWNER-HIDDEN:
    given an existing chat and an authenticated non-owner,
    read_messages(non_owner, chat.id) is public-not-found.

CHAT-MISSING-HIDDEN:
    given a nonexistent chat ID,
    read_messages(authenticated_user, missing_id) is public-not-found.

CHAT-NO-EXISTENCE-DISCLOSURE:
    normalize(foreign_owner_response)
        = normalize(nonexistent_chat_response).
```

`public-not-found` means HTTP 404 with the current contracted error shape and no private content. Its exact wire shape must be bound to the approved API revision before implementation.

The positive owner case matters. A server returning 404 for every request satisfies the three negative cases but fails the feature contract.

This example tests one read surface. It does not establish that every export, search, memory, or alternate transport obeys privacy. Those need explicit surface inventory and separate obligations before claiming complete chat isolation.

## 3. Layer B: the evidence contract

For this example, define an approved required suite `chat-ownership`, exercised through the API with real persistence and two distinct principals.

The implementation agent cannot set the expected inventory to whatever its runner happened to discover. A trusted plan process establishes required semantic cases; discovery establishes their concrete test identities. Both are compared with execution.

| ID | Predicate | Where the fact comes from |
|---|---|---|
| TEST-SUBJECT | Reports identify the exact candidate and contract revision | Trusted checkout/build collector |
| TEST-INVENTORY | Every approved required case was discovered and executed | Plan, discovery output, runner results |
| TEST-NO-SKIP | No required case was skipped or aborted | Runner results, not just its exit code |
| TEST-ENVIRONMENT | The required real-persistence environment was available and used | Provisioning identity plus execution evidence |
| TEST-POSITIVE-PATH | The owner's legitimate read succeeds | Product conformance case |
| TEST-NEGATIVE-PATH | A non-owner's read returns the prescribed hidden response | Product conformance case |
| TEST-RED-PROOF | Removing the ownership predicate makes the intended assertion fail | Controlled negative variant and assertion diagnostics |
| TEST-RESTORED-GREEN | The candidate with the guard intact passes the required cases | A distinct candidate run |

The negative variant runs in a disposable, identified environment, never by weakening a production service or overwriting another developer's worktree.

Its expected failure must name the ownership assertion. A compilation failure, a missing database, or an unrelated red test does not satisfy `TEST-RED-PROOF`. Identify the candidate, the controlled delta, and the resulting variant separately; an unexplained different commit is not sufficient.

For an existing, unchanged gate, previously approved evidence about the checker itself may be reusable under explicit invalidation rules. Evidence that the current candidate passes is not reusable after its relevant subject changes.

## 4. Decision semantics

Let `required_cases` be the nonempty set established by the approved plan.

```text
inventory_complete =
    required_cases is nonempty
    AND required_cases is a subset of discovered_cases
    AND required_cases is a subset of executed_cases

run_accepted =
    report_shape_valid
    AND trusted_provenance_valid
    AND candidate_and_contract_match
    AND inventory_complete
    AND no_required_case_skipped_or_aborted
    AND all_required_cases_passed
    AND environment_obligation_passed
    AND required_red_proof_passed
```

A result counts as passed only if the runner's terminal result and required assertions meet the binding's rules. "Started" does not mean "executed successfully."

Additional required checks selected by the real repository's policy still apply. The small example suite is not permission to replace YORA's existing verify command with a narrow green.

## 5. Required pilot fixtures

The outcomes below are expected outcomes for a future implementation, not measured results.

| Input situation | Evidence result | Advancement |
|---|---|---|
| Correct candidate; complete real run; intended red proof; restored green | PASS | Allowed if other required gates pass |
| No report file | UNKNOWN: missing measurement | Blocked |
| Empty or malformed report | ERROR: unusable measurement | Blocked |
| Runner exits 0 but discovers no required cases | FAIL: inventory absent | Blocked |
| Required database-backed class skipped | FAIL: required execution missing | Blocked |
| Report belongs to an older candidate | FAIL: subject mismatch | Blocked |
| Report names the candidate but provenance cannot be verified | UNKNOWN: untrusted evidence | Blocked |
| Driver cannot observe whether the required database was used | UNKNOWN: unobservable environment | Blocked |
| Negative variant still passes after removal of the ownership guard | FAIL: prohibition not detected | Blocked |
| Negative variant fails only because the database is unavailable | FAIL: wrong red-proof cause | Blocked |
| Server hides every request, including the owner's | FAIL: required capability missing | Blocked |
| Contract or required plan changes after the run | FAIL: obsolete evidence binding | Blocked |
| Agent submits a plan omitting the foreign-owner case | FAIL: approved obligation omitted | Blocked |
| Decision query returns no result or the evaluator crashes | ERROR: no valid decision | Blocked |

Record both the raw execution outcome and the gate's conclusion:

```text
subject: presentation-service @ <candidate revision>
contract: <approved bundle digest>
raw runner: success; unrelated cases passed
obligation TEST-INVENTORY: FAIL
reason: required chat-ownership cases were not executed
verification: BLOCKED
next permitted step: restore required execution, then rerun
```

The evaluator should explain what is missing without allowing the agent to respond by deleting the obligation.

## 6. Illustrative observation envelope

This JSON is a shape sketch with placeholders, not a validated schema or trusted report:

```json
{
  "contract_digest": "<approved digest>",
  "candidate": {
    "repository": "presentation-service",
    "revision": "<candidate revision>"
  },
  "plan_digest": "<approved plan digest>",
  "collector": {
    "identity": "<trusted collector identity>",
    "version": "<pinned version>"
  },
  "environment_digest": "<observed environment digest>",
  "inventory_artifact": "<digest and location>",
  "execution_artifact": "<digest and location>",
  "red_proof": {
    "base_revision": "<candidate revision>",
    "controlled_delta_digest": "<ownership-guard removal>",
    "variant_identity": "<negative variant identity>",
    "expected_assertion": "foreign-owner messages are hidden",
    "observed_assertion_failure": "<trusted diagnostic artifact>"
  },
  "restored_green_artifact": "<candidate run artifact>"
}
```

An agent writing this JSON does not make its contents true. The collector, artifact store, and trust checks are essential parts of the implementation.

## 7. The language-replacement experiment

Implement a minimal API twice, for example once in Kotlin and once in Python, using synthetic data.

Keep the contract, fixtures, and external assertions unchanged. Only startup, fixture provisioning, authentication binding, and observation adapters may differ.

```text
same scenarios
    -> implementation A -> normalized observations
    -> implementation B -> normalized observations
    -> compare with contract and with each other
```

Accept both correct implementations. Reject both when their ownership enforcement is removed. Also reject an always-not-found implementation.

If assertions must be weakened to accept the second language, the contract was not actually preserved. If only operational bindings change, that demonstrates portability for this behavior.

This experiment does not demonstrate that the entire YORA application can be regenerated identically. It tests the central architectural hypothesis on one meaningful, bounded element.
