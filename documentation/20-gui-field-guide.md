# GUI field guide

Open [html/index.html](html/index.html) in a browser. It is a picture of the cockpit in `src/eh/ui`. The story buttons move that picture. The right-hand column already explains every part of the page on screen. A click only jumps to that part. Each field also carries the first sentence of its explanation under the control.

Nothing in that page starts Hermes, calls a model, writes a file, or seals an authority.

## Words that are easy to mix up

Each word has one meaning here. A second meaning is named as a different thing.

| Word | Meaning on this cockpit | Where you meet it | Your part |
|---|---|---|---|
| Sealed gate | A frozen rule folder plus the pin you approved. LiH runs it only after you attach it. | Project setup, then the Enforcer top card | You decide to prepare and attach. The card afterwards is a report. |
| Sealed candidate | The files frozen for a measurement, named by a fingerprint. Not a person. Not a draft law. | EVIDENCE-SUBJECT on Logic, and SUBJECT on the project gate | You read the report. |
| Changed subjects | That fingerprint, or the contract fingerprint, moved while facts were being collected. | EVIDENCE-SUBJECT | A report. The observer records it and does not allow the run. |
| Observer | The collector for one rule. It gathers facts. It does not decide allow. | Logic, rule evidence, Draft observer binding | You read it. Drafting a binding is a later decision on Configuration. |
| Check passed | Your command exited 0. | Project status and the Verify pill | A report of the command. Not a receipt. |
| Receipt | Written only after the sealed measurement allows the run. | Workflow, last node. intact demo has one. false-green has none. | You read it. |
| BLOCKED on a task | The sealed measurement did not allow the run. | Project status, Enforcer, PROJECT-CHECKS | A report. You decide the next edit on Project. |
| BLOCKED on Logic | That chat rule’s own check passed, and a prerequisite failed. | CHAT-NO-DISCLOSURE when CHAT-FOREIGN failed | A report of the saved demo. Not the task gate. |
| decision · slow | A Memory decay label for a note worth keeping. Not a clock. | Memory, the Decay line | You only read the label. |
| Gate decision | The recorded allow or refusal. | Enforcer, and `decision.json` in a real run | A report. |
| Configuration decision | Eligible tightening, or Human review required. | Configuration preview | You decide to seal or to hold. |
| Consultant decision | One option from a fixed menu. Never the word PASS. | Decision page | You can ask. The answer is advice. |
| Draft on Configuration | A proposal that is not sealed yet. | Configuration | You decide later. |
| Draft on MCP | A route or chain that is not in the frozen table, so a call is refused. | draft.route | A refusal. Not a proposal you can finish from that row. |
| Pin | The 64-character fingerprint of a sealed rule folder. | Attach gate, editing pin | You approve it when you attach. |
| Held | A handoff that did not start because a field was empty. | Memory, under the check button | A report about the boxes. Not Stopped, and not gate BLOCKED. |
| Enforce on Decision | A scoring bias. Yes is easier for the advisor to pick. | The option table | Not the owner flag `ENFORCE_OWNER`. |

The real cockpit is the browser that `ehar` opens on Project. This chapter uses the same labels as that page. Two worked examples run through the picture:

- **Create welcome.txt** is a live project task with one editable file and a check command, and no sealed gate.
- **Repair the owner check** is a plan that requires a gate, set beside the historical `false-green` demo.

## How the header is organised

Three buttons stay visible: **Project**, **Enforcer**, and **Help**.

**Inspection tools** holds Tasks, Logic, Contract map, Configuration, MCP, Memory, and Decision.

**Evidence run** and **Refresh** sit in the header on the inspection tools and on Help. They are hidden on Project and Enforcer. The run is `intact` or `false-green`. Those are historical demos from the first cockpit launch. `intact` ends DONE and has a receipt. `false-green` ends BLOCKED and has no receipt, because the Python flag `ENFORCE_OWNER` was left `False`.

The big phase banner (phase, run id, first blocking obligation, candidate and authority digests) is hidden on Tasks, Project, and Enforcer. On the other pages it describes the evidence run, not the file the worker just wrote.

A green **page guide** appears on Logic, Contract map, Configuration, MCP, Memory, and Decision. Project has no built-in field guide. That is what this chapter and the picture are for.

## What belongs to the live task

A project task lives in the operator SQLite database: phase, messages, events, spec, approval, check command, and gate binding. The editable folder is the project. The planning folder is the operator workspace, under `%LOCALAPPDATA%\EnforcerHarness` unless you passed `--workspace`. The planning folder stays outside the editable project when a gate is attached.

Hermes calls tools. The signed-in CLI (`agy`, `grok`, `claude`, or `codex`) is only the model. The worker may change only the files named in the approved plan. A tool path outside the project is refused. A patch mode named `patch` is refused. The allowed write is a whole-file replace.

One task in a project may be active. The runner heartbeat is stale after 10 seconds and the phase becomes Interrupted after about 90 seconds. Files already written stay on disk.

## Story: Create welcome.txt

The task sentence is: create `welcome.txt` whose first line is `Welcome`. The project folder in the picture is `C:\work\notes`.

The orchestrator returns a spec shaped like this:

| Field | Example |
|---|---|
| Goal | Add a one-line welcome file at the project root. |
| Steps | Create `welcome.txt`. Write `Welcome` on the first line. |
| Files the worker may change | `welcome.txt` |
| Acceptance | The file exists. The first line is `Welcome`. |
| Worker startup memory | The editable file is `welcome.txt`. The check command reads that file. |
| Independent check | `Get-Content welcome.txt` |
| `requires_gate` | false |

Memory is at most five lines. File paths are relative and cannot contain `..`.

### Ready

Status is **Ready to plan**. The composer button says **Create project plan**. The checkbox **Require a pinned gate before execution** is visible only before the task exists. Leave it off for this story. Turning it on makes a pin mandatory even if the plan itself does not ask for one.

### Planning

The phase is Planning. The heartbeat line shows elapsed time, Hermes PID, and process PID. The composer button changes to **Interrupt and replan with message**. Sending a sentence now stops the turn and plans again. Files already written are kept.

### Plan ready

The Plan panel shows the spec. **Approve plan and start worker** is enabled. **Run check** stays disabled until a worker report exists. The setup row **LiH verification** says **No pinned gate configured for this task**. The stage rail shows Plan done and Approve active.

**Revise plan** asks for a new spec and clears approval. You approve the new revision before another execute.

### Worker writing

Approve starts the worker. The phase is Executing. Activity shows `Hermes tool write_file welcome.txt`. **Stop running process** ends the provider process and leaves the files. **Message orchestrator** focuses the composer so a correction can interrupt the turn.

### Check passed

**Run check** runs `Get-Content welcome.txt` in the project and stores the output and the exit code. Exit 0 becomes **Check passed**.

Check passed is the command. It is not a LiH receipt. The receipt node in the workflow stays pending, because no authority was pinned and no gate process ran.

### Enforcer after the check

The live card says **No pinned gate configured for this task**. The rule graph is empty: rules appear when a proposal is prepared or a pin is attached. The collapsed card **Inspect recorded evidence · intact** is the old demo. Open it and the LiH track is DONE, with a receipt. That receipt belongs to the intact chat candidate from the bundled measurement. It does not certify `welcome.txt`.

## Story: Repair the owner check

The task sentence matches the Tasks example: restore the Python chat service’s owner check to match the Node implementation. The editable file is `python/chat_service.py`. The check command is `python -m pytest tests/test_chat.py -q`. The plan sets `requires_gate` true, so the worker cannot start until a sealed authority is attached.

### Tasks is a different desk

The Tasks page can **Draft a configuration change** or **Build and verify an example**. Build copies the selected demo, runs a planner and a worker on that copy, applies exact edits, and ticks LiH. That is the older 18 KB example path. It is not the Project page. Project edits the live folder, inside the plan’s file list.

**Set up example task** opens `false-green` with the repair sentence filled in.

### Gate missing

Status becomes **Setup required · worker idle**. The next sentence says to prepare verification or attach an authority. **Approve plan and start worker** is disabled. **Set up required verification** is on the header. **Review plan to start worker** is hidden.

The stage rail still marks Approve active, because the phase is Plan ready and a spec exists. The workflow picture does not. Its **Verification setup** node stays amber until a pin is stored. Trust the disabled Approve button and the status line together.

### Prepare, then attach

**Prepare verification with orchestrator** asks for checks and manual items. The harness seals the checks in the planning workspace and writes `verification-review.json`. The model does not write the seal.

A check is one of:

- `contains`, a required string in a plan file
- `json`, a path through objects and arrays, with optional `where`, `minimum`, `maximum`, or exact `value`
- `sha256`, a known digest

There are 1 to 60 checks. Every file is one of the plan’s files. Manual items, such as comparing a JSON body in a browser, stay outside the automated verdict.

The picture’s proposal is one contains check: `python/chat_service.py` must contain `ENFORCE_OWNER = True`, plus one manual browser comparison.

**Review and attach gate** binds the sealed folder and the 64-character SHA-256. **Attach verified authority** is the same bind when you already have a folder and a pin from somewhere else. A wrong pin does not attach. The project files are not edited.

The sealed contract is four rules, in order:

1. **SUBJECT** identifies the candidate files.
2. **INVENTORY** requires SUBJECT and observes the approved checks.
3. **NO-SKIPS** requires INVENTORY and requires every check to run.
4. **PROJECT-CHECKS** requires NO-SKIPS and requires every content condition to pass.

Your contains, json, and sha256 checks are measured inside PROJECT-CHECKS. They are not extra nodes.

### After the pin

**LiH verification** says **Gate waiting for implementation and a passing check**. Approve is enabled. The gate process runs after the worker report, and only if the check did not fail. An empty check command skips the check and the gate can run after implementation.

### Gate BLOCKED

In the picture the worker left `ENFORCE_OWNER = False`. PROJECT-CHECKS is FAIL: the file does not contain the required text. SUBJECT, INVENTORY, and NO-SKIPS are PASS. The live card says **Recorded gate decision · BLOCKED**. There is no receipt.

A failed project gate does not rewrite the historical demo, and the demo does not rewrite the project.

### The collapsed demo

**Inspect recorded evidence · false-green** is the chat contract measurement, not the four project rules.

| Piece | What the picture shows |
|---|---|
| LiH phase | BLOCKED |
| Last event | `verification.blocked`, gate worker, VERIFY_PENDING → BLOCKED |
| verify job | attempts 1, done, link to the gate decision |
| receipt | Unavailable. The line under the table is **No receipt recorded.** |
| intact, for contrast | DONE, `receipt.recorded`, one receipt |

The 2026-12-05 measurement’s false-green verify job starts `05d7d1b89fd149c2`. The intact receipt starts `125d3346bee81259`. Those are the bundled demo, not a digest you should paste as if it were today’s file. The picture says so.

Guards on that card:

| From | Event | Who |
|---|---|---|
| BUILDING | `implementation.finished` | The agent, and only as a request for verification |
| VERIFY_PENDING | `verification.passed` | The gate worker |
| VERIFY_PENDING | `verification.blocked` | The gate worker |
| RECEIPT_PENDING | `receipt.recorded` | The receipt worker |

The agent channel cannot emit `verification.passed`. A second `implementation.finished` after the run has left BUILDING is an illegal step.

### Job life is a second machine

ENDED → READING → READ → STAMPED → MERGED → CLOSED.

READING requires an existing evidence file. MERGED and CLOSED also require a green main. A red main stops those two phases.

The demo card stays on ENDED. The example build and the project runner do not emit the `advance` events that would walk the rest of the track. MERGED is not the LiH phase DONE. READING is not a pass.

### Teeth

| Rule | Program | Check without a supplied file |
|---|---|---|
| claim-has-file | `eh.teeth.file_named` | fail |
| red-main-stops | empty | gap |
| agent-cannot-pass | empty | gap |

`fail` means the program ran and returned false, here because no path was supplied. `gap` means the cell names nothing the judge can call. A gap is not a pass. The ticker still implements red-main and the agent-channel refusal in code. The empty cell means the teeth table will not report those rows as pass.

**Draft** on a row opens Configuration on that item.

## Logic

The picker **Feature or contract** chooses what the page is reading.

**Portable direct-chat isolation** is the chat contract for the evidence run. It is not the project gate on Enforcer.

The verdict column uses one rule from the cockpit:

- PASS stays PASS when `blocked_by` is empty.
- PASS becomes the word **BLOCKED** when `blocked_by` is not empty.
- FAIL stays FAIL, including when you might have expected the word BLOCKED.
- UNKNOWN and ERROR stay themselves.

The false-green picture uses this chain. It is a teaching picture of that rule, not a paste of `decision.json`. The real Logic page lists all 13 chat rules. Also on that page, and not drawn in the chain: TEST-RED-PROOF, CHAT-PERSISTENCE, FLOW-REVIEW, FLOW-REVISION.

| Law | Own status | Shown as | Why |
|---|---|---|---|
| EVIDENCE-SUBJECT | PASS | PASS | The recorded subject matches the bound candidate. |
| TEST-INVENTORY | PASS | PASS | The suite was listed. An empty suite is not green. |
| TEST-NO-SKIPS | PASS | PASS | No skip marker. |
| TEST-GREEN | FAIL | FAIL | pytest failed the foreign-owner assertion. |
| CHAT-OWNER | PASS | PASS | The owner read returned the transcript. |
| CHAT-FOREIGN | FAIL | FAIL | A stranger saw transcript content. `ENFORCE_OWNER` was False. |
| CHAT-MISSING | PASS | PASS | A missing chat returned public not-found. |
| CHAT-NO-DISCLOSURE | PASS | BLOCKED | Its own check passed. It requires CHAT-FOREIGN, which failed. |
| CHAT-PORTABLE | PASS | BLOCKED | Same prerequisite failure. |

Click a law. The detail card shows the statement, the prerequisites, blocked by, the observer, and `data.lih.check(binding)`. **Draft law** and **Draft observer binding** open Configuration. They do not seal.

CHAT-FOREIGN is bound to observer `api`, check `case`, case `foreign-owner-hidden`. Changing an observer binding re-judges stored observations in the preview. It does not start the servers again.

On `intact` the same laws are a clean pass and the banner says **No further job scheduled.** On `false-green` the banner says **Hold receipt.**

### Taskboard features

Choose `tasks-core` and the page leaves the chat evidence. The card is a design preview of the sealed map: derived scope, a feature-by-law matrix, and the sentence **Unverified · no observation was collected for this map in the selected chat run.** That is a missing measurement, not a pass. Adding a path to a feature’s write scope widens who may write. The preview calls that expanded write scope and holds it for a person. It does not auto-seal.

## Configuration

This page edits a proposal against the evidence run’s authority pin. It does not edit the project folder. The current editing pin is the digest of the authority you are editing. A draft stores that base. A newer pin makes an older approval stale.

**Automatically seal validated tightenings on save** starts off. When it is on, an operator **Save draft** of an eligible tightening also seals it. A Hermes `propose` never takes that path. Hermes tools on the draft connector are inspect, propose, and preview.

Item types are law, observer, feature, map-law, transition, and teeth. `id` and `from` stay read-only.

**Save draft** records the proposal. **Preview saved draft** fills the impact card: decision, reason, errors, affected obligations, jobs, and rights. The seal button’s label follows the decision.

### Eligible tightening

Law CHAT-OWNER, requires change from `EVIDENCE-SUBJECT` to `EVIDENCE-SUBJECT` plus `TEST-GREEN`. Every other field stays the same.

| Preview field | Value |
|---|---|
| Decision | Eligible tightening |
| Reason | Only prerequisites were added to the same mandatory law. |
| Obligations | CHAT-OWNER and every law that requires it, including CHAT-PERSISTENCE and CHAT-PORTABLE |
| intact | Allow, next action receipt |
| false-green | Block, next action hold |

**Seal reviewed tightening** writes a new authority version. The old false-green decision stays on the old pin. The project folder is not edited. A task uses the new pin only after you attach it.

### Weakening

CHAT-NO-DISCLOSURE loses CHAT-FOREIGN from requires.

| Preview field | Value |
|---|---|
| Decision | Human review required |
| Reason | Weakening: an existing mandatory prerequisite is removed. |
| Button | Record review hold |
| New pin | none |

Auto-seal will not pick this up.

### Teeth program

A proposed program is not imported. Only an empty name or `eh.teeth.file_named` is judged. Any other name, such as `eh.teeth.unknown`, previews as gap, with the error **Missing or unresolved teeth program.** Clearing a program that previously had a name sets the reason **Weakening: the enforcing program was removed.** The decision stays a review hold.

### Transition

Changing ENDED’s next phase, for example to MERGED, sets the reason **Changed transition grants a different next-phase right.** The preview runs three scenarios and shows the phase each table reaches:

- green main, with a file
- red main, with a file
- missing file

The file check applies when the next phase is READING. A jump from ENDED to MERGED skips that check. A red main still refuses MERGED and CLOSED. The decision stays a review hold. The chat authority pin is not edited.

**Recorded decisions** at the bottom is the operator log of those reviews. It is not the demo’s `decision.json`.

## The other inspection tools

### Contract map

The cockpit embeds the LiH report in an iframe, anchored at the map. Nodes are mandatory rules. Arrows run from a prerequisite to the rule that needs it. The picture draws the same chat chain so the arrows are visible without the server. The iframe follows Evidence run. It is not the four-node project gate.

### MCP

The sealed entry advertises `call` and `run_pipeline`.

| Route | Seal | What it runs |
|---|---|---|
| chat.read | Sealed | Local fixture child |
| draft.route | Unsealed, so a call is refused | Fixture child |
| contract.context | Sealed | Contract reader |
| candidate.sources | Sealed | lean-ctx reader |
| project.plan | Sealed | The approved plan handed to the worker |

`chat.pipeline` is a sealed fixture result. `build.context` runs `contract.context` then `candidate.sources`. The same chain requested three times becomes a draft. Running that draft id is refused.

The Hermes draft assistant is a different connector, `scripts/ehar_drafts.py`. Its tools are inspect, propose, and preview.

### Memory

This page checks two pieces of text against the saved demo named in Evidence run. You can edit the boxes and press the button. The result is stored on that demo. It is not sent to a model, and the project folder does not change. The five-line cap is the same cap as worker startup memory on the Plan panel. The text in these boxes is a different copy.

**Decay** is four labels, not a clock. Nothing here deletes a note when time passes.

- **instruction · never** is text you want kept until you replace it. `never` does not expire it.
- **decision · slow** is a note about a choice. It is not `decision.json`, not the Configuration review, and not the consultant.
- **lesson · slow** is a note about something that went wrong. `slow` is not a number of days.
- **state · hours** is a temporary fact. The program does not delete it after an hour. The project phase is not this state.

**Startup text** is the exact lines that would be placed in front of a model. The cap is five physical lines. A sixth line refuses the whole text. The sample is five lines: phase BUILDING, job verify, authority pinned, candidate chat, gate required.

**Character budget** is the maximum number of characters. The usual number is 2800. Over the budget, the whole text is refused. It is not truncated.

**Last accepted startup injection** is the last text that passed the check for this evidence run. A later refusal does not replace it. You only read it.

**Handoff packet** is five fields the harness wants before a worker turn is treated as fully specified. On a real project the harness fills them from the approved plan. This card tries a packet against the demo. Filling the boxes does not start a worker.

- **phase** is a name for where the work is supposed to be. The sample says READING. That is the job-life word, not the large status line on Project. The check only cares that the field is not empty. Typing DONE does not mark a gate passed.
- **obligations** names the checks still open. The sample says verify. Empty is a refusal. A name here does not run that job.
- **evidence_path** is where the measurement file is. The sample leaves it empty on purpose.
- **next_job** is the kind of work the handoff says comes next. verify means run the measurement. It does not mean the measurement passed.
- **digest** is the rule-folder fingerprint, normally 64 hex characters. The sample uses abc so the field is visible. abc is not a real pin, and typing one here does not attach it.

**Check injection and handoff** runs both checks and stores the result on the evidence run. You decide to press it.

**Held · missing evidence_path** is the sample result. Held means the handoff did not start. Fill that box and press the button again and the handoff is complete. Six physical lines in Startup text refuse the whole injection instead. Held is not the phase Stopped, and not a gate BLOCKED.

Recall of an accepted plan uses `lean-ctx read -m full --fresh`. That command is not a control on this page.

### Decision

The consultant picks one catalog option. It does not emit PASS.

The stuck catalog is wait, schedule, draft-stop, and continue. A stuck situation that is not matched returns draft-stop without the CPU model. **Consult with no scores** can abstain: the screen says **Shared hold**. **Run frozen CPU readout** asks the local llama.cpp model, Qwen3-0.6B, for probabilities when that server and its weights are present.

`prior`, `margin`, and `threshold` are the score knobs. A failed project check may record a stuck consultation on the task. That record is advice. It is not a sealed allow.

### Help

The Help tab repeats the short glossary and shows `ehar chat`. The example ask is: in false-green, draft a change that adds TEST-GREEN as a prerequisite of CHAT-OWNER, then preview it. You Refresh, open Configuration, and reopen the draft id. The phase banner stays visible on Help, because the cockpit hides it only on Tasks, Project, and Enforcer.

## Phases you will see on Project

| Phase | Next action in the cockpit |
|---|---|
| Planning | Wait. The orchestrator is writing the plan. |
| Discussing | Wait for the reply. |
| Plan ready | Review files and check, then approve. If a gate is missing, prepare or attach it first. |
| Executing | Watch Activity. A message interrupts and replans. |
| Worker finished | Review the report and the check command. |
| Checking | Watch the check output. |
| Check passed | Read the report. This is not a receipt. |
| Check failed | Revise or rerun the check. The gate does not start. |
| Reviewing | Wait for the LiH decision. |
| Gate DONE | Open the decision and the receipt. |
| Gate BLOCKED | Read the failed obligations and revise. |
| Gate ERROR | Read the verification error before a retry. |
| Failed, Stopped, Interrupted | Read Activity. Resume with a message when you are ready. |

## Terminal words for the same actions

The Hermes terminal and Project share the phase. `/plan`, `/execute`, `/test`, `/stop`, `/orchestrator`, `/gate prepare`, `/gate review`, and `/gate attach` are the terminal forms of the buttons above. A correction typed during a turn interrupts and replans, the same way **Interrupt and replan with message** does.
