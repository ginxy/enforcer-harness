# What the harness is

Enforcer Harness is a local sidecar named `eh`. It sits beside coding-agent CLIs and beside Logic in Harness. The CLIs talk. The sidecar and LiH decide.

A sentence in a prompt is not a rule. A rule names the program that refuses, or the teeth table shows an empty program cell. An empty cell is a gap. A gap is not a pass.

## The job it does

The operator points it at a project directory. A recorded evidence run (`intact` or `false-green`) is available on the rule checker for the bundled chat example.

- **Run a task.** The planner reads the project and returns a plan. After approval, the builder edits only the files in that plan, inside its own CLI session. The harness judges every tool request and puts back files outside the list. The harness then runs the check command itself. [21-live-turns.md](21-live-turns.md) is the mechanism.
- **Attach sealed rules.** Optional. A fingerprinted rule folder is bound to the task. After the check, LiH measures the project. A receipt appears only when every mandatory obligation passes.
- **Draft.** A CLI can propose a change to one configuration item. The harness saves an immutable draft against the current authority pin. Preview shows the effect. Seal is allowed only for one narrow tightening.
- **Build a sealed copy.** `ehar build` copies a candidate that is already bound to a sealed LiH authority. The worker returns a JSON list of exact replacements. The harness applies them, then asks the LiH enforcer to verify. This is a separate path from the Task page.
- **Inspect.** Accounts, the four Under the hood pages, and the rule checker read the same workspace. They do not issue the verdict. Only the gate does.

The bundled exercise is the portable chat example inside `vendor/lih`. Two historical runs ship with the first cockpit launch: `intact` (owner check on, phase DONE, one receipt) and `false-green` (Python `ENFORCE_OWNER = False`, phase BLOCKED, no receipt). Both agents claimed finished, tested, and all green. The claims scheduled verification. They did not certify it.

## Principles, as the code keeps them

These are the rules in `PROJECT.md`, with the mechanism that currently holds each one.

| Principle | Where it is held |
|---|---|
| The agent does not pick the transition | `vendor/lih/src/lih/enforcer.py` `TRANSITIONS` and `src/eh/ticker.py` `LIFE_NEXT` / `STEP_NEXT` are lookups. Logs supply events. They do not supply the next state. |
| An LLM never judges acceptance | Gate verdicts come from OPA (`data.lih.decision`). The consultant raises if its result JSON contains the string `PASS`. There is no acceptance catalog. |
| PASS, FAIL, UNKNOWN, ERROR stay distinct | OPA results are rejected unless each rule status is one of those four, and `allow` is true only when every rule is PASS with an empty `blocked_by`. |
| Missing evidence is not green | Unknown and error block. An empty test inventory is not green (`TEST-INVENTORY` on the chat contract). A completion claim without a file that exists does not enter READING. |
| One orchestrator per effort | One project may have one busy phase. `TaskDesk` also holds one lock for sealed-copy builds and drafts. A second busy submit is refused. |
| Candidate, authority, and runner are different | `enforcer.init` refuses an authority or state directory inside the candidate. The pin is the SHA-256 of the sealed manifest. Agents do not write that directory through the draft tools. |
| Secrets stay out of the repo | Model calls use the CLIs' own logins. The cockpit binds `127.0.0.1` and stores drafts, pins, and activity. It does not store API keys. |
| A draft is not a sealed rule | Routes, pipelines, laws, and map items run or adopt only when sealed. An unsealed route returns `refused: true, reason: unsealed` and does not start the child. |
| Auto-seal cannot weaken | `consultant.auto_seal` returns `seal` only when a law draft adds prerequisite ids and leaves every other field identical. The switch starts off. Agent proposals never take the auto-seal path. |

## Three subjects that must not be collapsed

`PROJECT.md` and the LiH concept note keep three different machines apart.

1. **Laws.** What must be true of a candidate. Layer A is meaning (contract ids, requirements). Layer B is how it is observed (commands, files, HTTP probes).
2. **The enforcer.** Which job is next, given state and an event. It does not re-judge the laws. It schedules `verify`, and only the gate worker may emit `verification.passed`.
3. **The consultant.** A small CPU model, or a pure function over scores, that picks one id from a catalog the harness wrote. It advises. It does not accept.

The Nacht-report world model (a local model over a Markov scene, VaM, the 3D scene) is a different machine. This tree does not implement it. `PROJECT.md` lists it as out of scope.

## What a rule looks like when it is real

`src/eh/teeth.json` is the teeth table the GUI shows.

| id | program | what the program does |
|---|---|---|
| `claim-has-file` | `eh.teeth.claim_needs_file` | Runs a throwaway job-life controller. A claim without a file stays ENDED. A claim with a file enters READING. |
| `red-main-stops` | `eh.teeth.red_main_stops` | Red before the climb stops at STAMPED. Red after MERGED blocks CLOSED. A green line reaches CLOSED. |
| `agent-cannot-pass` | `eh.teeth.agent_cannot_pass` | `verification.passed` and `receipt.recorded` on the agent channel raise. `implementation.finished` only schedules verify. |
| `unsealed-does-not-run` | `eh.teeth.unsealed_does_not_run` | An unknown intent is a miss. An unsealed route, an unsealed pipeline and a chain drafted on the third request do not run. |
| `memory-holds` | `eh.teeth.memory_holds` | Six physical lines fail the inject. A handoff missing any one field keeps the previous phase. |
| `consultant-holds` | `eh.teeth.consultant_holds` | No acceptance field is ever set, UNKNOWN has no allow, a weakening draft does not seal. |
| `os-guard` | empty | Gap. No program stops a lane without a pre-tool hook from running git push, rebase, reset --hard or archive writes. |
| `one-orchestrator` | empty | Gap. One running task per project is enforced. A second orchestrator named by a sealed law is not modelled. |
| `secrets-stay-out` | empty | Gap. No program scans the repo, the saved GUI state or the logs for secrets. |

Each program exercises the refusing code in temporary state and returns `True` only when the refusal holds. The result is cached for the life of the process. `eh.teeth.file_named` remains for a row that carries its own `path`.

`eh.teeth.judge` treats three failures the same way: empty program, unimportable program, missing function. All three are `gap`, not pass. A function that raises is `error`, not pass. A function that returns anything other than `True` is `fail`.

The teeth judge is not the LiH gate. It does not emit PASS for a build. During draft preview of a teeth row, a proposed program is executed only if it is `""` or one of the shipped names in `eh.teeth.SHIPPED`. Any other name is reported as a gap and is not imported.

## What this tree is not

- Not a hosted service. The cockpit is a `ThreadingHTTPServer` on loopback.
- Not a new orchestrator hierarchy and not account rotation. The operator picks the lane. Each lane uses that CLI's existing login.
- Not a replacement of Rego by the decision model.
- Not a fine-tune. S6 measured the frozen CPU decision model and recorded no-go. The production decision model is `Qwen3-4B-Instruct-2507` (`Q4_K_M`, Apache-2.0) running on a warm `llama-server.exe` process (`CONTEXT_SIZE = 16384`, `IDLE_SECONDS = 90`), used both on the Decision tab and for dual-order unbiased program grants (`policy.fits`) during unattended Automatic/Goal runs.
- Not unattended map-feature merging. `lih drive` exists inside the vendor tree. The harness build runner does not call it. S11 (one unattended map feature) is pending.
- Not a git publishing tool. There is no push, rebase, or seal-without-review path in `src/eh`.
- Not the Antigravity Python SDK. Neon is reached through the `agy` CLI on the subscription login, not through `GEMINI_API_KEY`.

## Vocabulary that prevents false greens

| Word | Meaning here |
|---|---|
| Claim | An agent event that asks for the next job. `implementation.finished`, or a job-life `claim` of done / fertig / works. |
| Verdict | A Rego status on one obligation: PASS, FAIL, UNKNOWN, or ERROR. A PASS with a failed prerequisite is shown as BLOCKED in the UI. |
| Allow | The single boolean on a gate decision. True only when every mandatory obligation is PASS and unblocked. |
| Receipt | `state/receipt.json` written by the LiH receipt worker after a bound allow. It records a local observation. It is not merge or deploy permission. |
| Pin | SHA-256 of a sealed authority manifest, or of the sealed taskboard map. Historical evidence keeps the pin it was measured under. Editing can move forward. It does not rewrite the old run. |
| Gap | A teeth row whose program cell is empty or does not resolve. Displayed so the missing enforcer stays visible. |
