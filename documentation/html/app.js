"use strict";

const NOW = 1700000000;
const PIN = "ab".repeat(32);
const AUTHORITY = "C:\\Users\\me\\AppData\\Local\\EnforcerHarness\\cockpit\\project-jobs\\task-repair\\1\\sealed-authority";
const LANES = [
  ["neon", "Neon Orchestrator", "agy", "gemini-pro-orchestrator-neon"],
  ["grok", "Grok", "grok", "grok-4.7"],
  ["opus", "Opus via Claude", "claude", "opus"],
  ["opus-google", "Opus via Antigravity", "agy", "claude-opus-5-5-high"],
  ["codex", "Codex", "codex", "gpt-6.2-astra"]
];
const WORKERS = [["neon-worker", "Neon worker", "agy", "gemini-4-neon-high"], ...LANES.filter(x => x[0] !== "neon")];

const WELCOME_SPEC = {
  goal: "Add a one-line welcome file at the project root.",
  steps: ["Create welcome.txt", "Write the word Welcome on the first line"],
  files: ["welcome.txt"],
  obligations: ["welcome.txt exists", "The first line is Welcome"],
  memory: ["The editable file is welcome.txt", "The check command reads that file"],
  requires_gate: false,
  setup: []
};
const REPAIR_SPEC = {
  goal: "Restore the Python chat service owner check so a stranger cannot read a transcript.",
  steps: ["Open python/chat_service.py", "Set ENFORCE_OWNER to True", "Leave the Node service unchanged"],
  files: ["python/chat_service.py"],
  obligations: ["A non-owner receives public not-found", "The foreign-owner test passes"],
  memory: ["The editable file is python/chat_service.py", "Owner enforcement stays on"],
  requires_gate: true,
  setup: ["The sealed authority must sit outside the editable project"]
};
const GATE_DRAFT = {
  checks: [{name: "Owner flag is on", file: "python/chat_service.py", kind: "contains", value: "ENFORCE_OWNER = True"}],
  manual: ["Compare the public not-found JSON with the Node service in a browser."],
  authority: AUTHORITY,
  pin: PIN
};
const PROJECT_RULES_WAIT = [
  {id: "SUBJECT", statement: "Identify the candidate files before and after observation.", parents: [], observer: "subject", status: "Awaiting evidence", reason: ""},
  {id: "INVENTORY", statement: "Observe all approved project checks.", parents: ["SUBJECT"], observer: "project", status: "Awaiting evidence", reason: ""},
  {id: "NO-SKIPS", statement: "Require every check to execute.", parents: ["INVENTORY"], observer: "project", status: "Awaiting evidence", reason: ""},
  {id: "PROJECT-CHECKS", statement: "Require every approved content condition to pass.", parents: ["NO-SKIPS"], observer: "project", status: "Awaiting evidence", reason: ""}
];
const PROJECT_RULES_FAIL = PROJECT_RULES_WAIT.map((r, i) => i < 3
  ? {...r, status: "PASS", reason: "Observed."}
  : {...r, status: "FAIL", reason: "python/chat_service.py does not contain ENFORCE_OWNER = True."});

const CHAIN = [
  {id: "EVIDENCE-SUBJECT", status: "PASS", blocked_by: [], requires: [], observer: "subject", statement: "Observe the sealed candidate and contract; reject stale or changed subjects.", reason: "The recorded subject matches the bound candidate."},
  {id: "TEST-INVENTORY", status: "PASS", blocked_by: [], requires: ["EVIDENCE-SUBJECT"], observer: "tests", statement: "Discover and execute every approved required test; an empty suite is not green.", reason: "The suite listed the required tests."},
  {id: "TEST-NO-SKIPS", status: "PASS", blocked_by: [], requires: ["TEST-INVENTORY"], observer: "tests", statement: "Required tests must not be skipped or aborted.", reason: "The recorded run has no skip marker."},
  {id: "TEST-GREEN", status: "FAIL", blocked_by: [], requires: ["TEST-NO-SKIPS"], observer: "tests", statement: "The real runner and every required test must pass.", reason: "pytest failed the foreign-owner assertion."},
  {id: "CHAT-OWNER", status: "PASS", blocked_by: [], requires: ["EVIDENCE-SUBJECT"], observer: "api", statement: "An authenticated owner can read their direct-chat messages.", reason: "The owner read returned the transcript."},
  {id: "CHAT-FOREIGN", status: "FAIL", blocked_by: [], requires: ["EVIDENCE-SUBJECT"], observer: "api", statement: "A non-owner receives public not-found, never transcript content.", reason: "A stranger saw transcript content. The Python flag ENFORCE_OWNER was False."},
  {id: "CHAT-MISSING", status: "PASS", blocked_by: [], requires: ["EVIDENCE-SUBJECT"], observer: "api", statement: "A missing chat receives public not-found.", reason: "The missing chat returned public not-found."},
  {id: "CHAT-NO-DISCLOSURE", status: "PASS", blocked_by: ["CHAT-FOREIGN"], requires: ["CHAT-FOREIGN", "CHAT-MISSING"], observer: "api", statement: "Foreign-owned and missing chats have identical public status and JSON body.", reason: "The two public bodies matched. CHAT-FOREIGN failed, so this row is shown as BLOCKED."},
  {id: "CHAT-PORTABLE", status: "PASS", blocked_by: ["CHAT-FOREIGN"], requires: ["CHAT-OWNER", "CHAT-FOREIGN", "CHAT-MISSING", "CHAT-NO-DISCLOSURE", "CHAT-PERSISTENCE"], observer: "api", statement: "Both implementations satisfy the same scenarios and produce the same observations.", reason: "The rule's own status is PASS. A failed prerequisite keeps the row off the pass list."}
];
const CHAIN_CLEAN = CHAIN.map(r => ({...r, status: "PASS", blocked_by: [], reason: "Passed in this clean picture of intact."}));

function H(title, where, meaning, example, changes, cannot) {
  return {title, where, meaning, example, changes, cannot};
}

const HELP = {
  "how-to": H("How to use this picture", "Yellow bar above the cockpit",
    "The page copies the browser cockpit. The column on the right already explains every part of the page on screen. A click jumps to that part. The story buttons move the picture through a task.",
    "Choose Repair the owner check, then step to Logic, and click CHAT-NO-DISCLOSURE.",
    "The picture changes phase, buttons, and verdicts. The real project folder stays where it is.",
    "It does not launch Hermes, call a model, write a file, or seal an authority."),
  brand: H("Product name", "Top left of the dark header",
    "The cockpit is the browser half of Enforcer Harness. The terminal half is a dedicated Hermes profile that shares this operator workspace.",
    "A bare ehar in a project folder opens Hermes and this browser on Project.",
    "Both surfaces read the same project task, the same plan, and the same gate binding.",
    "The title is not a run button."),
  "evidence-run": H("Evidence run", "Header, on every inspection tool. Hidden on Project and Enforcer.",
    "intact and false-green are historical demo runs from the first cockpit launch. intact ends DONE with a receipt. false-green ends BLOCKED with no receipt, because the Python owner flag was left False.",
    "On Logic, switch the picture's run and watch the banner change from DONE to BLOCKED.",
    "Every Logic row, Configuration draft, Memory check, MCP probe, and Decision readout on those pages belongs to this run name. The file the worker just wrote in the project is a different thing.",
    "Changing the run does not re-test the project. Refresh reloads the saved demo. It does not start a gate."),
  refresh: H("Refresh", "Header, beside Evidence run",
    "Reloads the selected historical run and the session list.",
    "After Hermes saves a draft, Refresh makes that draft appear under Configuration.",
    "The page rereads the operator workspace. It does not apply a draft.",
    "It does not verify the candidate again."),
  "tab-project": H("Project", "Always-visible header button",
    "The live task: plan, approval, the worker's files, the independent check, and the project gate.",
    "In Create welcome.txt, this page moves from Ready to plan through Check passed.",
    "Status, the stage rail, and the setup list follow one project task stored in the operator SQLite database.",
    "The evidence-run selector is hidden here, so the historical demo cannot be mistaken for this task."),
  "tab-enforcer": H("Enforcer", "Always-visible header button",
    "Two layers. The top card is the live project gate. The collapsed card is recorded demo evidence.",
    "On the repair story the top graph is SUBJECT → INVENTORY → NO-SKIPS → PROJECT-CHECKS. The collapsed card is the old false-green chat run.",
    "The top card polls the project task. The collapsed card reads the demo named on its own Evidence run picker.",
    "A green check on Project does not fill this graph. A BLOCKED demo does not edit the project."),
  "tab-help": H("Help", "Always-visible header button",
    "The cockpit's own short guide: field glossary and a reminder of the Hermes draft assistant.",
    "The built-in page says: ehar chat, then ask for a draft that adds TEST-GREEN as a prerequisite of CHAT-OWNER.",
    "It explains the other pages. It does not change a pin.",
    "That short guide is why this picture adds a side panel. Project has no built-in field guide at all."),
  tools: H("Inspection tools", "Header menu",
    "Tasks, Logic, Contract map, Configuration, MCP, Memory, and Decision. They inspect the historical evidence run, except Tasks, which starts a plan, a draft, or the older example build.",
    "Open Logic while Evidence run is false-green.",
    "The big phase banner comes back on these pages and names the demo run, such as BLOCKED · false-green.",
    "The menu does not open the live project task. Use Project for that."),
  "summary-banner": H("Phase banner", "Top of Logic, Configuration, Contract map, MCP, Memory, Decision, and Help",
    "One line for the selected demo: LiH phase, run id, the first blocking obligation, and whether a receipt may be held.",
    "false-green shows BLOCKED and Hold receipt. intact shows DONE and No further job scheduled.",
    "The banner follows Evidence run. On Project and Enforcer the cockpit hides it, because those pages follow the live task. Tasks also hides it.",
    "The banner does not describe welcome.txt. Candidate, Authority, and Observed are digests of the demo that was measured."),
  "page-guide": H("Built-in page guide", "Green box under the tabs, on Logic, Configuration, Contract map, MCP, Memory, and Decision",
    "A short title, one use sentence, and a glossary of that page's fields. The cockpit hides this box on Project, Tasks, Enforcer, and Help.",
    "Logic's glossary says PASS can be blocked by a failed prerequisite.",
    "It is documentation inside the cockpit. This side panel is the longer version of the same idea.",
    "It does not judge a rule. The verdicts below it do."),
  "project-status": H("Status line", "Large line in the Project header",
    "The task phase plus the model that is working. When the plan is ready and a gate is still missing, the words change to Setup required · worker idle.",
    "Planning · Neon Orchestrator, then Setup required · worker idle, then Check passed · Neon Orchestrator.",
    "The phase is the project runner's phase: Planning, Discussing, Executing, Checking, Reviewing, Plan ready, Worker finished, Check passed, Check failed, Gate DONE, Gate BLOCKED, Gate ERROR, Failed, Interrupted, Stopped.",
    "The status is not a LiH verdict. Check passed means the command exited 0. Gate DONE is the sealed verdict."),
  "project-next": H("Next action", "Sentence under the status",
    "Tells you the one thing the phase is waiting for. The cockpit computes it from the phase, the plan, the approval, and the gate.",
    "Plan ready with files and no gate requirement: Review the files and check, then approve the plan to start the worker. The same plan with a missing gate: Prepare verification or attach an authority.",
    "After 20 seconds without an event the display shows how long the runner has been waiting for output.",
    "The sentence does not press the button for you."),
  "project-live": H("Heartbeat line", "Small monospace line under the stage rail, only while a turn is running",
    "Elapsed time, whether the runner heartbeat is fresh, Hermes PID, process PID, and the age of the last event. A heartbeat older than 10 seconds is marked delayed.",
    "42s elapsed · Runner responding · Heartbeat 2s ago · Hermes PID 4100 · Process PID 4220.",
    "Interrupted means the heartbeat was gone for more than 90 seconds. The files already written stay on disk.",
    "A fresh heartbeat is not a passing test."),
  "project-latest": H("Latest operation", "Line under the heartbeat while a turn runs. Shows the error when the turn is idle.",
    "The newest tool, check, or gate event.",
    "Hermes tool write_file welcome.txt, then Independent project check.",
    "You can see the worker touch a file before the turn ends. The plan's file list is the limit.",
    "Tool text from the model is not applied until Hermes accepts the tool. A patch mode named patch is refused. The allowed write is a whole-file replace."),
  "stage-rail": H("Stage rail", "Plan · Approve · Implement · Verify",
    "Four stages. active is the current one. done is finished. blocked is a failed check or a gate that ended BLOCKED or ERROR. pending has not started.",
    "welcome.txt at Plan ready: Plan done, Approve active, Implement pending, Verify pending. On the repair plan, Approve also turns active while the pin is still missing.",
    "The rail marks Approve active whenever the phase is Plan ready and a spec exists. The Approve button stays disabled until any required gate is attached, and the status says Setup required · worker idle. The workflow node Verification setup stays amber until the pin exists. Verify turns done on Check passed or Gate DONE, and blocked on Check failed, Gate BLOCKED, or Gate ERROR.",
    "A done Plan stage means a spec was stored. It does not mean you approved the worker."),
  "btn-resolve": H("Set up required verification", "Project header, only when a plan needs a gate that is not attached",
    "Scrolls you to Project setup and opens the prepared review, or the attach form.",
    "On the repair story, before the pin is attached, this button is on the header and Approve stays disabled.",
    "In the cockpit it only moves your eyes to the gate controls. Prepare and Attach are the actions that write.",
    "It does not approve the worker and it does not invent a pin."),
  "btn-review": H("Open plan", "Project header, when a worker can be started",
    "Switches the panel to Plan so you can read files, worker, and check before approving.",
    "welcome.txt shows it once the spec exists. The repair story hides it until the authority is attached.",
    "It opens the plan. Approve plan and start worker is the control that starts the worker.",
    "It does not start the model."),
  "btn-steer": H("Message orchestrator", "Project header, only while Planning, Discussing, Executing, Checking, or Reviewing",
    "Opens Conversation so you can ask about progress while the worker continues.",
    "During Executing on welcome.txt the button is visible.",
    "Your orchestrator replies from the current task and activity records.",
    "Choose Interrupt and replan to request a change to the work."),
  "btn-terminal": H("Open project terminal", "Project header, and again on the Enforcer live card",
    "Asks the cockpit to launch the Hermes terminal for this project. The result line shows a PID.",
    "The picture cannot launch a process. In the cockpit the button posts to /terminal.",
    "The terminal and the browser share the task list, the phase, and the conversation.",
    "If the controller is older than terminal launch, the cockpit prints the ehar --project command instead of starting a window."),
  folder: H("Project folder and task history", "Disclosure under the stage rail",
    "Editable folder is the project the worker may change. Planning folder is the operator workspace. The selector lists this project's tasks.",
    "Editable folder C:\\work\\notes. Planning folder under %LOCALAPPDATA%\\EnforcerHarness.",
    "One project can hold many tasks. Only one task may be active. The database enforces that.",
    "The planning folder must stay outside the editable project when you attach a gate. Launching ehar inside the planning folder reopens the editable project."),
  "task-history": H("Project task selector", "Inside Project folder and task history",
    "Start a new project task, or reopen a saved one. The label is the phase plus the start of the task text.",
    "Plan ready · Create welcome.txt whose first line is Welcome.",
    "Reopening loads that task's plan, messages, events, check, and gate binding.",
    "Another running task makes this one wait. The status then says to select the running task."),
  "btn-new": H("New task", "Beside the task selector",
    "Selects Start a new project task and focuses the message box.",
    "Use it after welcome.txt has checked, when you want a second task in the same folder.",
    "The new task has no spec until you create a plan. The previous task remains in the list.",
    "It does not delete the previous task or its files."),
  "full-task": H("Full task description", "Disclosure of the sentence you submitted",
    "The original request, kept whole, even when the conversation shows a short preview.",
    "Restore the Python chat service owner check.",
    "Revise and steer add later messages. This disclosure stays the task you first submitted.",
    "It is not the plan. The plan is the structured goal, steps, and files."),
  "panel-workflow": H("Workflow", "First panel tab",
    "A graph of this task: brief, file scope, verification setup when a gate is required, approval, implementation, check, LiH decision, receipt.",
    "Click Plan and file scope. The inspector quotes the editable files.",
    "Node colour follows the task. Green is done, teal is active, amber is blocked or missing.",
    "The graph is computed in the browser from the task. It is not a second database."),
  "panel-activity": H("Activity", "Second panel tab",
    "Process starts, Hermes tool calls, refusals, the check, and the gate, newest first. Stop running process sits here.",
    "Hermes tool write_file welcome.txt, then Tool result.",
    "You watch the worker while Executing. Paths outside the project are refused. Worker writes stay inside the reviewed file list.",
    "Activity text is an observation of the turn. It is not the LiH decision."),
  "panel-conversation": H("Conversation", "Third panel tab",
    "Your messages and the orchestrator replies. The composer sends a plan, a discussion, a revision, or an interrupt.",
    "You: Create welcome.txt. Orchestrator: the editable file is welcome.txt and the check is Get-Content.",
    "The first send creates the plan. During a running turn, Send to orchestrator opens a concurrent conversation.",
    "The model does not write the file from this box. Hermes tools do that after you approve the plan."),
  "panel-plan": H("Plan", "Fourth panel tab",
    "The reviewed plan: goal, steps, files the worker may change, acceptance criteria, startup memory, worker, and check command.",
    "Files the worker may change: welcome.txt. Independent check: Get-Content welcome.txt.",
    "Approve reads this panel. The worker later receives the same plan through the sealed project.plan handoff.",
    "A revised plan clears approval. You approve the new revision before another execute."),
  flow: H("Workflow node", "Inside the Workflow panel",
    "Each node is one condition of the task. Parents are the nodes that must be done first. The inspector shows the data that node is using.",
    "Verification setup stays amber until you attach a pin. Receipt stays pending until the gate records one.",
    "Selecting a node only explains it. The real cockpit does the same: the graph does not post a command.",
    "A done Implementation node means a worker report was stored. It does not mean the gate passed."),
  "btn-stop": H("Stop running process", "Activity panel",
    "Asks the runner to end the current provider process.",
    "Enabled only while the phase is Planning, Discussing, Executing, Checking, or Reviewing.",
    "The turn becomes Stopped. Files already written remain. You can resume planning with a message.",
    "Stop is not a gate failure and it does not revert the folder."),
  message: H("Message", "Conversation composer",
    "Describe a new task here, or ask the orchestrator a question during a run.",
    "Create welcome.txt whose first line is Welcome. Or, while the worker runs: Also add the word there on the second line.",
    "Sending a message during a run leaves the worker running. Choose Interrupt and replan to change the instruction.",
    "The box accepts  the task. It does not by itself tick LiH."),
  "require-gate": H("Require a pinned gate before execution", "Checkbox under Message, only before the first plan",
    "Sets gate_required on the new task. The worker cannot start until an authority folder and a 64-character pin are attached.",
    "Leave it off for welcome.txt. Turn it on when you want a sealed content check.",
    "The plan can also set requires_gate true by itself. Either flag makes the gate mandatory.",
    "The checkbox disappears after the task exists. Change your mind by revising, or attach a gate from setup."),
  "btn-send": H("Create project plan / Send message / Send to orchestrator", "Conversation composer",
    "Start with Create project plan. Once work is running, use Send to orchestrator to get a progress update.",
    "For example, ask which file the worker last inspected.",
    "Create starts the orchestrator. It must return JSON: goal, steps, files, obligations, check, memory, requires_gate, and setup. The cockpit then stores a human plan.",
    "Send does not approve the worker. Approve is a separate button, and it stays disabled until the plan is ready and any required gate is attached."),
  "btn-revise": H("Revise plan", "Conversation composer",
    "Asks the orchestrator to write a new spec. Approval is cleared. The check box is filled from the new plan.",
    "Add a second file to the welcome plan. The old approval no longer counts.",
    "The worker's file list becomes the new list only after you approve that revision.",
    "During a run this button becomes Interrupt and replan."),
  orchestrator: H("Orchestrator", "Orchestrator settings, and the first setup row",
    "The signed-in CLI that supplies the planner's text. Hermes still executes tools. The CLI is the model transport.",
    "Neon Orchestrator · agy · gemini-pro-orchestrator-neon. Also Grok, Opus via Claude, Opus via Antigravity, and Codex.",
    "Switch orchestrator between turns. The real picker disables a row when that CLI is not on PATH. This picture shows them all as installed.",
    "Changing the orchestrator does not change the sealed rules."),
  "btn-switch": H("Switch orchestrator", "Inside Orchestrator settings",
    "Stores the selected planner on this task, between turns.",
    "Move a Plan ready task from Neon Orchestrator to Grok.",
    "The next planning turn uses that CLI. An active turn must be stopped first.",
    "It does not change the worker. The worker picker is on the Plan panel."),
  "plan-fields": H("Goal, steps, files, acceptance, memory", "Plan panel",
    "The spec the orchestrator returned. Files are relative paths with no .. . Memory is at most five lines. The worker may change only the listed files.",
    "Files the worker may change: welcome.txt. Acceptance: the first line is Welcome. Memory: The editable file is welcome.txt.",
    "Approve locks this spec for the worker. The handoff is written under the planning workspace and recalled through project.plan.",
    "A path outside the project is rejected. An empty file list means the worker has nothing it may change."),
  "plan-worker": H("Implementation worker", "Plan panel",
    "The model Hermes will call for the writing turn. Neon worker uses gemini-4-neon-high. The other workers reuse the orchestrator CLIs.",
    "Neon worker · agy · gemini-4-neon-high.",
    "The approved plan, the file list, and the startup memory are what that model sees. Hermes runs write_file or a whole-file replace.",
    "The worker cannot emit the gate verdict. An agent event cannot be verification.passed."),
  "plan-check": H("Independent check", "Plan panel",
    "One command the planner proposed. You can edit it before execution. The harness runs it in the project and stores the output and the exit code.",
    "Get-Content welcome.txt. On the repair story: python -m pytest tests/test_chat.py -q.",
    "Check passed means exit 0. Check failed leaves the gate unstarted. An empty command skips the check.",
    "A passing check is not a LiH receipt. The receipt exists only after the sealed gate allows."),
  "btn-execute": H("Approve plan and start worker", "Plan panel",
    "Records your approval and starts the worker on this spec, this file list, and this check command.",
    "Enabled on welcome.txt at Plan ready. Disabled on the repair story until the pin is attached. The button then reads as disabled in this picture.",
    "The phase becomes Executing. The stage rail marks Approve done and Implement active.",
    "It stays disabled when the phase is not Plan ready, the spec is missing, the gate is missing, or another task is running."),
  "btn-verify": H("Run check", "Plan panel",
    "Runs the independent check command after the worker has stored a report.",
    "Enabled once welcome.txt has an answer. Disabled before that, and disabled in this picture when no report exists.",
    "The phase becomes Checking, then Check passed or Check failed. Output is in Activity.",
    "It does not tick the sealed gate. The gate is a later process, and only if an authority is attached and the check did not fail."),
  setup: H("Project setup", "Right-hand card",
    "Six rows, plus any planner prerequisites: Orchestrator, Task, Plan and file scope, Worker approval, Independent check, LiH verification.",
    "LiH verification reads No pinned gate configured for this task on welcome.txt, and Setup required · attach the sealed authority on the repair plan.",
    "The rows are a checklist. They change as the plan, the approval, the check, and the pin change.",
    "A row that says Command available for review has not run the command yet."),
  "btn-prepare": H("Prepare verification with orchestrator", "Project setup",
    "Asks the orchestrator for a gate proposal: checks and manual review items. The harness seals the checks in the planning workspace.",
    "One contains check: python/chat_service.py must contain ENFORCE_OWNER = True. One manual item: compare the public JSON in a browser.",
    "You get a sealed folder, a SHA-256, and verification-review.json. The worker is still idle.",
    "The model must not write the seal itself. Checks are contains, json, or sha256, 1 to 60 of them, only on files named in the plan. Human items stay outside the automated verdict."),
  proposed: H("Review proposed verification", "Project setup, after prepare",
    "Shows the checks, the manual items, the sealed folder, and the manifest SHA-256 before you bind them.",
    "Automated checks contain the owner-flag text. Manual review lists the browser comparison. The pin is the digest you are about to accept.",
    "Review and attach gate binds this proposal to the task. The phase can then leave Setup required.",
    "Attaching stores the pin on the task. It does not start the worker and it does not run the checks yet."),
  "btn-attach": H("Review and attach gate", "Inside Review proposed verification",
    "Binds the prepared authority path and pin onto this task.",
    "After it, LiH verification says Gate waiting for implementation and a passing check.",
    "Approve plan and start worker becomes available when the phase is Plan ready.",
    "The authority directory must be outside the editable project. A pin that is not 64 hex characters is rejected."),
  "gate-form": H("Attach a sealed verification gate", "Project setup, when no authority is bound yet",
    "For a seal you already reviewed somewhere else. You paste the folder and the SHA-256 you approved.",
    "Sealed authority folder and Approved manifest SHA-256.",
    "Same bind as Review and attach gate. The task remembers the binding across resume.",
    "Hidden after a pin is stored, and hidden after the worker is approved. You do not swap the pin in the middle of a writing turn from this form."),
  "btn-bind": H("Attach verified authority", "Inside Attach a sealed verification gate",
    "Posts the folder and the pin. The cockpit checks they are a real sealed authority for this plan's files.",
    "The picture's repair pin is 64 repeats of the hex pair ab, so you can see the shape. A real pin is the seal digest.",
    "The live Enforcer graph can then draw SUBJECT, INVENTORY, NO-SKIPS, and PROJECT-CHECKS.",
    "A wrong pin does not attach. The project files are not edited by the attach."),
  "btn-ask": H("Ask the orchestrator about setup", "Bottom of Project setup",
    "Fills the message with a setup question if you left it empty, then opens Conversation.",
    "What is missing before this plan can run?",
    "The next Send message is a discussion turn. The orchestrator can explain the gate. You still attach it yourself.",
    "The orchestrator is not allowed to claim the gate already passed."),
  "live-gate": H("Current project gate", "Top card on Enforcer",
    "This card reports the sealed measurement for the task you have open, or it says you have not attached one. A sealed gate is a frozen rule folder plus the pin you approved on Project. You already made that decision, or you have not. Folder, task, gate sentence, phase, and heartbeat are all reports.",
    "welcome.txt: No pinned gate configured for this task. Repair after a failed check: Recorded gate decision · BLOCKED.",
    "Open project activity and controls returns to Project. When the plan is ready the label becomes Review plan and start worker in Project.",
    "This card is not the historical demo. A missing pin stays a missing pin even if false-green is BLOCKED underneath."),
  "gate-deps": H("Gate dependencies", "Graph under the live gate",
    "Rules of the prepared or attached project authority, and their prerequisites. A node is teal when running, green on PASS, amber on anything else, and plain while it says Awaiting evidence.",
    "SUBJECT → INVENTORY → NO-SKIPS → PROJECT-CHECKS. PROJECT-CHECKS fails when the contains check misses ENFORCE_OWNER = True.",
    "The four rules are what prepare writes. Your contains, json, and sha256 checks are measured inside PROJECT-CHECKS. Manual items never become a node.",
    "Until a decision file exists, every node says Awaiting evidence. An empty graph means no proposal and no pin."),
  recorded: H("Inspect recorded evidence", "Collapsed card under the live gate",
    "The historical demo, loaded when you open the card. Its own Evidence run picker is independent of the live task.",
    "Open it on false-green: LiH phase BLOCKED, no receipt. Open it on intact: phase DONE, a receipt link.",
    "Inside are three blocks: LiH verification, eh job life, and Teeth programs.",
    "This card does not re-run the demo. It shows the saved controller. The project worker's welcome.txt is not in here."),
  "lih-track": H("LiH verification", "Inside recorded evidence",
    "The gate's own phases: BUILDING, VERIFY_PENDING, RECEIPT_PENDING, DONE, plus BLOCKED and ERROR. The highlighted name is the recorded phase.",
    "false-green is BLOCKED. intact is DONE. The last event on false-green is verification.blocked by the gate worker.",
    "The agent may only request verification, by implementation.finished. The gate worker emits verification.passed or verification.blocked. The receipt worker emits receipt.recorded.",
    "BLOCKED stores no receipt. The next action on the banner is to correct the candidate and verify a new bound run."),
  "last-event": H("Last event, jobs, guards", "Tables inside LiH verification",
    "Last event names the type, the actor, and the phase change. Jobs are verify and receipt, with attempt counts. Guards say who may fire each event.",
    "false-green: verify attempts 1, status done, and the receipt cell says Unavailable. The line under the table says No receipt recorded.",
    "A verify job links to the gate decision. A receipt job links to the receipt only after allow is true.",
    "Job-life READING is a different machine. It is not this verify job, and it is not a pass."),
  "job-life": H("eh job life", "Second card inside recorded evidence",
    "ENDED → READING → READ → STAMPED → MERGED → CLOSED. READING requires an existing evidence file. MERGED and CLOSED also require a green main.",
    "The demo card usually stays on ENDED. The example build and the project runner do not emit the advance events that would walk the rest of the track.",
    "Each transition row has a Draft button that opens Configuration on that transition.",
    "A red main stops MERGED and CLOSED even if a draft points the arrow there. MERGED is not a synonym for the LiH phase DONE."),
  teeth: H("Teeth programs", "Third card inside recorded evidence",
    "Three rows shipped in teeth.json. The column Check without a supplied file runs the program with no path.",
    "claim-has-file has program eh.teeth.file_named and shows fail, because no file was supplied. red-main-stops and agent-cannot-pass have an empty program and show gap.",
    "A gap is not a pass. The ticker still implements those two behaviours in code. The empty cell means the teeth table itself does not name a program, so the judge will not call it a pass.",
    "Draft opens Configuration. Emptying a program that had one is a weakening, and the preview says the program was removed."),
  "feature-picker": H("Feature or contract", "Top of Logic",
    "The chat contract reads the selected evidence run. Any other choice is a taskboard feature and is a design preview, not a measured build.",
    "Portable direct-chat isolation uses false-green or intact. tasks-core shows the Projects/Tasks map as unverified.",
    "Switching feature does not switch the project task. It switches which obligation list you are reading.",
    "The taskboard card says Unverified · no observation was collected for this map in the selected chat run. That is the absence of a measurement, not a pass."),
  obligations: H("Recorded obligations", "Left column on Logic",
    "Search box and a table of Law, Verdict, Observer. Rows that are not a clean pass sort first.",
    "Search FOREIGN. CHAT-FOREIGN shows FAIL. CHAT-NO-DISCLOSURE shows BLOCKED.",
    "The verdict column uses the cockpit rule: if status is PASS and blocked_by is not empty, the word is BLOCKED. FAIL stays FAIL. UNKNOWN and ERROR stay themselves.",
    "This picture keeps the chain that explains the block and names the other chat rules that the real page also lists."),
  verdict: H("Verdict words", "Logic table and the detail card",
    "PASS: the check held and no prerequisite failed. FAIL: this rule's own check failed. BLOCKED: this rule's own status is PASS, but a prerequisite failed. UNKNOWN: evidence is not enough. ERROR: evaluation did not finish.",
    "CHAT-FOREIGN is FAIL because a stranger saw the transcript. CHAT-NO-DISCLOSURE is BLOCKED because its own check passed and CHAT-FOREIGN is in blocked_by.",
    "A BLOCKED row does not relax the failed prerequisite. The run stays unable to receipt while any mandatory obligation is blocked or failed.",
    "The Enforcer project graph is a different authority. Do not read a BLOCKED chat row as the result of welcome.txt."),
  "rule-detail": H("Rule evidence", "Right column on Logic",
    "The selected rule, as a report of the saved demo. An observer is the collector that gathered the facts for this rule. The observer does not decide allow. Statement, verdict, reason, prerequisites, and blocked-by are the report. Draft law and Draft observer binding only open a proposal.",
    "CHAT-NO-DISCLOSURE requires CHAT-FOREIGN and CHAT-MISSING. Blocked by CHAT-FOREIGN. Observer api.",
    "Draft law opens Configuration on that law. Draft observer binding opens the collector binding.",
    "The artifacts are from the evidence run. They are not a live tail of the project worker."),
  "draft-law": H("Draft law", "Rule evidence card",
    "Jumps to Configuration with this law loaded in Proposed version.",
    "Draft CHAT-OWNER, then add TEST-GREEN to requires and leave every other field the same.",
    "That shape can preview as Eligible tightening. Seal writes a new authority version. The old false-green decision stays on the old pin.",
    "The button does not seal. Save draft, then Preview, then Seal reviewed tightening are three later steps."),
  "draft-observer": H("Draft observer binding", "Rule evidence card",
    "An observer collects facts and does not decide allow. This button opens that collector’s row: which program, which Rego check, and which case id. You decide later, on Configuration, whether to keep the proposal.",
    "CHAT-FOREIGN is bound to observer api, check case, case foreign-owner-hidden.",
    "A preview re-judges the stored observations. It does not start the API server again.",
    "Changing a check is not automatically a tightening. If it is not an added prerequisite on an otherwise identical law, the decision stays a review hold."),
  taskboard: H("Taskboard design preview", "Logic, when the picker is a feature id",
    "Derived obligations from the sealed map, the feature's write scope, and a feature-by-law matrix. The cell text Unverified is a count of obligations with no observation in this chat run.",
    "Feature tasks-core, title Tasks. Draft feature and Draft map law open Configuration.",
    "Adding a path to scope_globs widens write access. The preview says Expanded write scope. That needs a human review. It does not auto-seal.",
    "Nothing in this card certifies the project. The chat run never collected map observations."),
  "auto-seal": H("Automatically seal validated tightenings on save", "Top of Configuration",
    "Off by default. When on, an operator Save of an eligible tightening also seals it. A Hermes propose never takes that path.",
    "Leave it off, save the CHAT-OWNER draft, and use the explicit Seal button so you see the preview first.",
    "Eligible means a law gained prerequisites and every other field is identical.",
    "The switch does not seal a weakening, an empty teeth program, a transition change, or an agent proposal."),
  "item-type": H("Item type", "Configuration form",
    "The kind of proposal: law, observer, feature, map-law, transition, or teeth. You pick the kind. The sealed pin does not move until you save and then seal or hold.",
    "law / CHAT-OWNER. transition / ENDED. teeth / red-main-stops.",
    "The form loads the sealed base on the left and the proposal on the right. id and from stay read-only so the identity cannot be swapped.",
    "Choosing an item does not change it. Save draft writes a proposal keyed by the current editing pin."),
  "editing-pin": H("Current editing pin", "Monospace line under the item pickers",
    "Digest of the authority version you are editing. A draft records this base. A newer pin makes an older approval stale.",
    "The picture uses a repeated ab digest so the shape is obvious. The cockpit shows the real seal.",
    "Preview and Seal both refuse a stale base. Reopen a draft after Refresh if Hermes just saved one.",
    "The pin is not the project folder and not the candidate digest."),
  "save-draft": H("Save draft", "Under the proposed fields",
    "Stores the proposal. The sealed base stays in force until a later seal.",
    "Change requires, press Save draft, then Preview saved draft.",
    "With auto-seal off, save only records. With auto-seal on, an eligible law tightening seals in the same step.",
    "Save does not edit the project tree. Invalid JSON in a structured field is rejected."),
  "preview-tighten": H("Eligible tightening", "Preview card, law example",
    "CHAT-OWNER requires changes from EVIDENCE-SUBJECT to EVIDENCE-SUBJECT plus TEST-GREEN. Statement, category, and id stay the same.",
    "Decision: Eligible tightening. Reason: Only prerequisites were added to the same mandatory law.",
    "The jobs table re-judges stored runs. intact previews as Allow, next receipt. false-green previews as Block, next hold. Affected obligations are CHAT-OWNER and every law that requires it, including CHAT-PERSISTENCE and CHAT-PORTABLE.",
    "Seal reviewed tightening writes a new authority version. The project folder is not edited. The old demo decision remains on the old pin until a task is bound to the new one."),
  "preview-weaken": H("Weakening", "Preview card, law example",
    "CHAT-NO-DISCLOSURE loses CHAT-FOREIGN from requires. That removes a mandatory prerequisite.",
    "Decision stays Human review required. Reason: Weakening: an existing mandatory prerequisite is removed. The button says Record review hold.",
    "No new pin. The recorded false-green verdict is untouched. The project is untouched.",
    "Approve of a weakening does not seal. Auto-seal will not pick it up."),
  "preview-teeth": H("Empty or unknown teeth program", "Preview card, teeth example",
    "red-main-stops already has an empty program, so the live judge says gap. Putting a program name the cockpit will not load, such as eh.teeth.unknown, also previews as gap.",
    "Error: Missing or unresolved teeth program. If you clear a program that previously had one, the reason is Weakening: the enforcing program was removed.",
    "The preview does not import or run the proposed program. Only an empty name or eh.teeth.file_named is actually judged. Anything else is reported as gap.",
    "The ticker can still refuse a red main in code. The teeth row stays a gap until its program cell resolves. That does not become a pass."),
  "preview-transition": H("Transition preview", "Preview card, job-life example",
    "from stays ENDED. to changes, for example to MERGED, skipping READING.",
    "Reason: Changed transition grants a different next-phase right. Three scenarios run: green, red main, and missing file. Each row shows the phase the current table reaches and the phase the proposal reaches.",
    "The file check applies when the next phase is READING. A jump from ENDED to MERGED skips that check in the preview. A red main still refuses to enter MERGED or CLOSED.",
    "The decision remains Human review required. The project and the LiH chat pin are not edited by a transition draft."),
  decisions: H("Recorded decisions", "Bottom of Configuration",
    "Draft id, base pin, decision words, and the version pin after review.",
    "A sealed tightening shows Sealed tightening and a new version. A hold shows Human review required and the same version as the base.",
    "This is the operator log of reviews. It is not the LiH decision.json of the demo.",
    "Recording a hold does not change the candidate and does not start a worker."),
  "task-form": H("Start a task", "Tasks page, left card",
    "An older desk than the Project page. Task type is Draft a configuration change, or Build and verify an example. The code still has a plan mode, but the picker rewrites plan to draft.",
    "Build and verify an example, run false-green, task: Restore the Python chat service’s owner check to match the Node implementation.",
    "Build copies a small candidate, runs a planner and a worker on the copy, applies exact edits, then ticks LiH. Draft asks for a JSON change and stores a proposal you reopen in Configuration.",
    "This is not the Project page. Project edits the live folder inside the plan's file list. Build works on a copy under the 18 KB example path."),
  "task-results": H("Task results", "Tasks page, right card",
    "Recent plans, drafts, and gate results. A draft id has Review proposed change, which reopens it in Configuration.",
    "The empty state offers Set up example task, which opens false-green with the repair sentence filled in.",
    "A blocked build stays on disk so you can read the decision. Exit code 2 means the phase was not DONE.",
    "A result link is the recorded evidence. It does not merge the candidate."),
  "contract-map": H("Contract map", "Inspection tool",
    "In the cockpit this region is an iframe of the LiH report, anchored at the map. Nodes are mandatory rules. Arrows point from a prerequisite to the rule that needs it.",
    "This picture draws the same false-green chain so the arrows are visible without the server. CHAT-NO-DISCLOSURE depends on CHAT-FOREIGN.",
    "In the real report, Inspect real evidence opens the observer, and Draft this rule posts a message back to the cockpit to open that law.",
    "The iframe follows Evidence run. It is the demo map, not the four-node project gate."),
  mcp: H("MCP", "Inspection tool",
    "The sealed entry advertises two tools: call and run_pipeline. Routes are intents. Pipelines are named chains. An unsealed route is refused.",
    "chat.read is sealed and runs the fixture child. draft.route is unsealed. project.plan is the sealed reader that hands the worker the approved plan. build.context chains contract.context then candidate.sources.",
    "Call and Run pipeline probe the local entry. The same chain requested three times becomes a draft chain. Running that draft id is refused.",
    "Hermes draft chat uses a different connector, ehar_drafts.py, whose tools are only inspect, propose, and preview."),
  memory: H("Memory", "Inspection tool",
    "Startup injection and a handoff packet. Decay labels are instruction never, decision slow, lesson slow, state hours. They are labels, not a clock. Recall uses lean-ctx.",
    "Five lines: phase BUILDING, job verify, authority pinned, candidate chat, gate required. Budget 2800 characters.",
    "Over five physical lines, or over the character budget, the whole injection is refused. The last accepted text stays. Handoff needs phase, obligations, evidence_path, next_job, and digest. A missing field is listed and the handoff does not start.",
    "Check injection and handoff writes a run-scoped activity row. It does not inject text into the model by itself."),
  decision: H("Decision consultant", "Inspection tool",
    "Picks one option from a catalog. It advises the operator. It does not issue PASS.",
    "Catalog stuck: wait, schedule, draft-stop, continue. A stuck situation that is not matched returns draft-stop. prior, margin, and threshold are the score knobs.",
    "Consult with no scores abstains or uses the catalog rule. Run frozen CPU readout asks the local llama.cpp model, Qwen3-0.6B, for probabilities. Shared hold means it abstained.",
    "The readout cannot emit the string PASS. A failed check in the project runner may consult stuck and stop at draft-stop. That is advice recorded on the task, not a sealed allow."),
  "help-page": H("Cockpit Help page", "Help tab",
    "Start here, the evidence-run glossary, and a Hermes example. Each later section has Open, which switches to that page.",
    "Ask Hermes: In false-green, draft a change that adds TEST-GREEN as a prerequisite to CHAT-OWNER.",
    "You then Refresh, open Configuration, and reopen the draft id.",
    "The Help page still shows the demo phase banner, because the cockpit only hides that banner on Tasks, Project, and Enforcer.")
};

const NODE_HELP = {
  task: ["Project brief", "The sentence you submitted. Done once a task exists."],
  plan: ["Plan and file scope", "Editable files, steps, and acceptance. Active while the orchestrator is planning."],
  discussion: ["Orchestrator reply", "A discussion turn, not a writing turn."],
  turn: ["Last turn", "Failed, Stopped, or Interrupted. Read activity before resuming."],
  pin: ["Verification setup", "Attached, or still missing. Amber until a pin is stored."],
  approval: ["Worker approval", "Your approve click. Active at Plan ready when the gate is satisfied."],
  worker: ["Implementation", "Hermes writing the allowed files. Done when a report is stored."],
  check: ["Independent check", "The command you reviewed. Failed checks do not start the gate."],
  gate: ["LiH decision", "The sealed measurement. Pending until the gate process records a phase."],
  receipt: ["Receipt", "Written only after allow. A passing check command is not this node."]
};
for (const [id, [title, meaning]] of Object.entries(NODE_HELP)) {
  HELP["node-" + id] = H(title, "Workflow graph", meaning,
    "Select the node. The inspector quotes the task data it is using.",
    "The colour changes when the task phase changes. The story stepper moves the phase.",
    "Selecting a node does not approve, check, or seal.");
}

Object.assign(HELP, {
  "plan-goal": H("Goal", "Plan panel",
    "The outcome the orchestrator wrote down, in one sentence. You read it before you approve. The worker is supposed to produce this outcome and nothing broader.",
    "Add a one-line welcome file at the project root.",
    "It is stored with the plan. Approving accepts this sentence as the job.",
    "Editing the goal by hand is a revision, which clears approval."),
  "plan-steps": H("Steps", "Plan panel",
    "The ordered list the orchestrator proposes. You are deciding whether this is the work you wanted, before any file is written.",
    "1. Create welcome.txt. 2. Write Welcome on the first line.",
    "The worker is told these steps. A later revision replaces them and needs a new approval.",
    "The steps are instructions to the model. They are not a measurement."),
  "plan-files": H("Files the worker may change", "Plan panel",
    "The only paths the worker is allowed to write. A path is relative to the editable folder and cannot contain .. .",
    "welcome.txt, or python/chat_service.py on the repair plan.",
    "Hermes refuses a write outside this list. Adding a file means a new plan and a new approval.",
    "This list is not the sealed rules and not the historical demo."),
  "plan-accept": H("Acceptance criteria", "Plan panel",
    "Sentences the orchestrator says will be true when the work is done. You use them to judge the plan before you start the worker.",
    "welcome.txt exists. The first line is Welcome.",
    "They are copied into the stored plan. They do not, by themselves, become a gate verdict.",
    "A criterion can fail in real life while this text still sits here. The check command and, if you attached one, the gate are the measurements."),
  "plan-memory": H("Worker startup memory", "Plan panel",
    "Up to five short lines handed to the worker at the start of the writing turn. Same cap as the Memory page: more than five physical lines is refused.",
    "The editable file is welcome.txt. The check command reads that file.",
    "These lines travel with the approved plan. They are not the Memory page, and typing them here does not fill that page.",
    "They do not grade the files. They remind the model of the limit you already set."),
  "plan-file": H("Planning file", "Plan panel, after a spec exists",
    "The approved-plan.json the harness wrote in the planning folder, outside the editable project.",
    "A path under project-jobs, ending in approved-plan.json.",
    "The worker is later given this file through the sealed project.plan route.",
    "It is not one of the files the worker may edit."),
  "task-file": H("Readable task record", "Plan panel",
    "A Task-<id>.md file beside the database, the same task in sentences a person can open.",
    "Task-task-welcome.md under the planning folder.",
    "It is rewritten when the task changes. The editable project is left alone.",
    "Opening it is reading. It is not approval and not a receipt."),
  "setup-orch": H("Setup · Orchestrator", "Project setup, first row",
    "Who is writing or about to write the plan. This is the signed-in CLI used as the model. Hermes still performs the tool calls.",
    "Neon Orchestrator, or Choose a model when no task exists.",
    "You change it from Orchestrator settings, between turns.",
    "Changing it does not change the rules or the files already written."),
  "setup-task": H("Setup · Task", "Project setup",
    "Whether a task sentence has been stored. Submitted means the conversation has a task. Describe the outcome means you have not sent one yet.",
    "Submitted, on every story step after Ready.",
    "Creating a plan sets it to Submitted.",
    "Submitted does not mean the plan is approved or the files exist."),
  "setup-scope": H("Setup · Plan and file scope", "Project setup",
    "How far the plan has got: still being written, or a count of steps and editable files.",
    "2 steps · 1 editable file, once welcome.txt is ready.",
    "The count comes from the stored spec. You approve that spec on the Plan panel.",
    "A count of files is the allow-list. It is not a list of files already changed."),
  "setup-approval": H("Setup · Worker approval", "Project setup",
    "Whether you have pressed Approve plan and start worker for the current spec. Pending means the worker has not been released. Ready for your review means the plan is sitting at Plan ready.",
    "Approved · Neon worker, while the worker is writing.",
    "Revise, and a correction that replans, clear this approval. The files already written stay.",
    "The stage rail can say Approve active while this row still says the gate is missing. The Approve button stays disabled until a required pin is attached."),
  "setup-check": H("Setup · Independent check", "Project setup",
    "The state of your command, not the sealed measurement. Awaiting plan, Command available for review, Running, Check passed, or Check failed.",
    "Command available for review, with Get-Content welcome.txt, before you approve.",
    "Check passed means the command exited 0. The gate has not run because of this row.",
    "A passing command is not a receipt."),
  "setup-lih": H("Setup · LiH verification", "Project setup",
    "Whether a sealed rule folder is attached to this task, and whether that measurement has run. The sentence is the gate status for this task only.",
    "No pinned gate configured for this task, on welcome.txt. Setup required · attach the sealed authority, on the repair plan before you attach. Recorded gate decision · BLOCKED, after a failed measurement.",
    "You attach the folder and the 64-character pin from the controls under this list. LiH then measures during Reviewing, after a passing check.",
    "This row is not the historical intact or false-green result."),
  "setup-prereq": H("Planner prerequisite", "Project setup, extra rows from the plan",
    "A condition the orchestrator listed that it cannot satisfy alone. The repair plan says the sealed rule folder must sit outside the editable project.",
    "The sealed authority must sit outside the editable project.",
    "You meet it by keeping the planning folder outside the project and by attaching that folder.",
    "The row does not check the disk for you."),
  "tooth-file": H("claim-has-file", "Teeth table, first row",
    "The rule that a done, fertig, or works claim may enter READING only when its path is a file that exists. The program cell names eh.teeth.file_named. Checked with no file, the program runs and returns fail.",
    "Program eh.teeth.file_named. Check without a supplied file: fail.",
    "fail here means the program was called and said no, because this check supplies no path. It is a report about the teeth table.",
    "This row does not move your project. Draft would open Configuration on this row."),
  "tooth-red": H("red-main-stops", "Teeth table, second row",
    "The intended rule is that a red main line never reaches MERGED or CLOSED. The program cell is empty, so the judge reports gap. Gap means the table names no program, so this row is not a pass, even though the ticker also enforces the same idea in code.",
    "Program (empty). Status gap.",
    "You see it on the recorded-evidence card. Changing the cell is a Configuration proposal.",
    "An empty cell does not turn the rule off in the ticker. It also does not count as the rule being proved."),
  "tooth-agent": H("agent-cannot-pass", "Teeth table, third row",
    "The intended rule is that an agent event cannot emit verification.passed. The program cell is empty, so the status is gap. The agent channel in the ticker already refuses any step event other than implementation.finished.",
    "Program (empty). Status gap.",
    "Same as the red-main row: a report of a missing program name, plus a separate code path that already refuses the event.",
    "The model cannot turn this gap into a pass by saying the work is done."),
  "mem-page": H("Memory page", "The page you get from Inspection tools → Memory",
    "This page checks two pieces of text against the saved demo named in Evidence run. You can edit the boxes and press the button. The result is stored on that demo. It does not send the text to a model, and it does not change the project folder.",
    "Open Memory while Evidence run is false-green. The boxes belong to that saved chat run.",
    "Use it when you want to see the five-line cap or a handoff with a hole in it. It is not a step in welcome.txt or in the repair.",
    "Nothing you type here is the worker startup memory on the Plan panel. Those are separate copies of the same kind of limit."),
  "mem-decay": H("Decay", "The line under Startup injection",
    "Four labels for how long a kind of note is meant to be kept: instruction never, decision slow, lesson slow, state hours. They are labels. This program does not delete notes on a clock.",
    "instruction never · decision slow · lesson slow · state hours.",
    "You only read this line. It tells you the vocabulary the Memory page uses.",
    "never, slow, and hours are not timers and not project phases."),
  "mem-instruction": H("instruction · never", "Inside the Decay line",
    "An instruction is text you want kept until you replace it. never means the label says it does not expire. Nothing in this program expires it.",
    "A standing rule such as “the editable file is welcome.txt”.",
    "You meet the word when you read Decay. The worker’s five memory lines are the instructions for one writing turn.",
    "It is not a law in the chat contract and not a gate result."),
  "mem-decision": H("decision · slow", "Inside the Decay line",
    "Here decision means a choice worth remembering, kept under the label slow. It is not the gate’s decision.json, not the Configuration review, and not the consultant’s answer. Those three also use the word decision.",
    "The label pair is decision slow.",
    "You only read it on this line.",
    "Recording a gate decision or sealing a draft does not write this decay class."),
  "mem-lesson": H("lesson · slow", "Inside the Decay line",
    "A lesson is a note about something that went wrong, kept under the label slow. slow is not a number of days.",
    "The label pair is lesson slow.",
    "You only read it here.",
    "A failed check does not automatically become a lesson."),
  "mem-state": H("state · hours", "Inside the Decay line",
    "State means a temporary fact. hours is the label for how short-lived it is supposed to be. This program does not delete it when an hour has passed.",
    "The label pair is state hours.",
    "You only read it here.",
    "The project phase and the runner heartbeat are not this state."),
  "mem-text": H("Startup text", "Startup injection",
    "The exact lines that would be placed in front of a model at the start of a turn. The cap is five physical lines. A sixth line refuses the whole text, including the lines that would have fitted.",
    "The box shows five lines: phase BUILDING, job verify, authority pinned, candidate chat, gate required.",
    "You can edit the box. The check runs when you press the button. A refusal leaves the last accepted text in place.",
    "These lines are not sent to the orchestrator from this page."),
  "mem-budget": H("Character budget", "Beside Startup text",
    "The maximum number of characters in the startup text. The usual number is 2800. Over the budget, the whole text is refused.",
    "2800.",
    "You can change the number and press the button to see the check. The stored demo keeps the result.",
    "The budget does not truncate the text to the first 2800 characters. It accepts all of it or none of it."),
  "mem-last": H("Last accepted startup injection", "Under the budget",
    "The last startup text that passed the check for this evidence run. A later refusal does not replace it.",
    "The five sample lines, once a check has accepted them.",
    "You only read this block. It is the demo’s memory activity, not your project.",
    "An empty project task does not fill this block."),
  "mem-handoff": H("Handoff packet", "The second card",
    "Five fields the harness wants before a worker turn is treated as fully specified: phase, obligations, evidence_path, next_job, digest. On a real project the harness fills them from the approved plan. This card lets you try a packet against the demo.",
    "The sample leaves evidence_path empty so the result is a refusal.",
    "You edit the five boxes and press the button. The project phase does not change.",
    "Filling the boxes does not start a worker."),
  "mem-phase": H("phase", "First handoff field",
    "A name for where the work is supposed to be. The sample says READING, which on the job-life track means an evidence file exists. It is not the large status line on Project.",
    "READING in the sample. A project handoff often says BUILDING at the start of a writing turn.",
    "You can type another name and the check will still only care that the field is not empty.",
    "Putting DONE here does not mark a gate passed."),
  "mem-obligations": H("obligations", "Second handoff field",
    "The names of the checks still open, written as text. In the sample the single name is verify, meaning the gate measurement is the outstanding job.",
    "verify.",
    "Empty is a refusal. A name here does not run that job.",
    "These are not the acceptance sentences on the Plan panel, though both are things the work is supposed to satisfy."),
  "mem-evidence": H("evidence_path", "Third handoff field",
    "Where the measurement file is. The sample leaves it empty on purpose. The button then reports the handoff held, missing evidence_path.",
    "Empty in the picture. A real value is a path to a decision or an evidence file.",
    "Type any non-empty path and this field stops being the reason for the refusal. The page does not open the path.",
    "An empty path is the demonstration of a held handoff. It is not a broken project."),
  "mem-next": H("next_job", "Fourth handoff field",
    "The kind of work the handoff says comes next. verify means run the gate measurement. It does not mean the measurement passed.",
    "verify.",
    "You can change the word. The check only requires a non-empty value.",
    "It does not schedule a job in the live project."),
  "mem-digest": H("digest", "Fifth handoff field",
    "The rule-folder fingerprint this handoff is tied to, normally 64 hex characters. The sample uses abc so you can see the field. abc is not a real pin.",
    "abc in the picture. A real attach pin looks like 64 hex characters.",
    "The check accepts any non-empty text. Attaching a gate on Project requires the real 64-character pin.",
    "Typing a digest here does not attach it to a task."),
  "mem-check": H("Check injection and handoff", "Under the two cards",
    "Runs both checks and stores the result on the evidence run named in the header. You decide to press it. The project folder stays as it is.",
    "Press it with the sample and the handoff is held, because evidence_path is empty.",
    "The result replaces the activity row for this demo’s memory check.",
    "The button does not call a model and does not start LiH."),
  "mem-result": H("Held · missing evidence_path", "The line under the button",
    "The sample result. Held means the handoff did not start. The missing name is the empty box. Filling that box and pressing the button again would report the handoff complete. Six physical lines in Startup text would refuse the whole injection instead.",
    "Held · missing evidence_path.",
    "You read it after the check. It is a report about the boxes, not about welcome.txt or the chat repair.",
    "Held is not the project phase Stopped, and not a gate BLOCKED."),
  "dec-page": H("Decision page", "Inspection tools → Decision",
    "This page asks a small advisor, the consultant, to pick one option from a fixed list. You can run it against the demo. The answer is advice. It is not a pass or a fail of the project, and it must not be the word PASS.",
    "Catalog stuck, situation “the check failed and the recovery catalog matched no row”, result draft-stop.",
    "You use it when a check has already failed and you want to see which recovery choice the advisor names. The live project does not move.",
    "The advisor does not edit files, does not seal a rule, and does not write a receipt."),
  "dec-catalog": H("Active catalog", "Decision page",
    "Which fixed list the advisor must choose from. stuck is the list used after a failed check: wait, schedule, draft-stop, continue. Other lists cover other situations, such as an unknown Rego result or a missing MCP route.",
    "stuck.",
    "You pick the list. The advisor may not invent an option that is not on it.",
    "The list is not the chat laws and not the project phases."),
  "dec-options": H("Option and Enforce", "The table under the catalog",
    "Each row is one allowed answer. Enforce Yes means that answer is biased toward action. Enforce No means it can win only if it leads by the margin.",
    "draft-stop is Enforce Yes. wait and continue are Enforce No.",
    "You only read the table. It is the menu the advisor is allowed to use.",
    "Enforce is not the gate and not the owner flag ENFORCE_OWNER."),
  "dec-situation": H("Situation", "Decision page",
    "The paragraph you want the advisor to consider. Leave it blank in the real cockpit and it uses the recorded run’s phase. The picture fills in a failed check that matched no recovery row.",
    "The check failed and the recovery catalog matched no row.",
    "You can rewrite it before you press a button. The text is the question, not the answer.",
    "The situation does not rerun the check."),
  "dec-prior": H("prior", "Decision page",
    "A bonus added to every Enforce Yes option before the advisor compares scores. Higher prior makes the action-biased options harder to beat.",
    "The box starts empty, which the real page treats as 0 when a previous readout had no number.",
    "You can type a number and run the readout. The project does not change.",
    "It is not a probability and not a gate score."),
  "dec-margin": H("margin", "Decision page",
    "How far an Enforce No option must lead the best Enforce Yes option before it can be chosen.",
    "A number you type, or 0.",
    "Used only when scores exist. Consult with no scores does not use it the same way.",
    "It does not relax a failed law."),
  "dec-threshold": H("threshold", "Decision page",
    "The minimum score the advisor will act on. Below it, the result is an abstention, shown as Shared hold.",
    "A number you type, or 0.",
    "You set it before a CPU readout. Shared hold means no option was chosen.",
    "A hold here is not a Configuration review hold and not Hold receipt on a BLOCKED banner."),
  "dec-consult": H("Consult with no scores", "Decision page",
    "Asks the advisor using the catalog rules and no model scores. On stuck, when the situation says nothing matched, the answer is draft-stop without calling the CPU model.",
    "The picture’s result is draft-stop.",
    "You press it to see that rule. The answer is stored as advice on the demo.",
    "draft-stop does not stop the live project from this page."),
  "dec-cpu": H("Run frozen CPU readout", "Decision page",
    "Asks the local llama.cpp model, Qwen3-0.6B, for a probability on each option, then applies prior, margin, and threshold. If that program or its weights are missing, the cockpit reports the failure.",
    "A table of options and percents, when the readout returns them.",
    "You choose to run it. The result is still advice.",
    "The model is forbidden to emit PASS. A probability is not allow."),
  "dec-result": H("draft-stop", "The result under the buttons",
    "The advisor’s choice for this sample. draft-stop means: stop and write a recovery draft, do not continue as if the check had passed. Shared hold would mean it abstained. Neither one is a gate result.",
    "draft-stop, because the stuck catalog was asked about an unmatched failure.",
    "You read it. On a real failed project check the runner may record the same kind of advice on the task.",
    "Seeing draft-stop here does not edit the candidate and does not seal a rule."),
  "mcp-page": H("MCP page", "Inspection tools → MCP",
    "MCP is the narrow door an agent uses to ask the harness for something by name. This page lists those names and lets you try one against the demo. A sealed name may run. An unsealed name is refused.",
    "chat.read is sealed. draft.route is unsealed.",
    "You use it to see what the agent is allowed to call. Trying a call records a probe on the demo.",
    "This door does not grade the project. The Hermes draft assistant is a second door, with only inspect, propose, and preview."),
  "mcp-routes": H("Route table", "First table",
    "A route is one allowed intent. The name is the word call looks up. Seal says whether that name is in the frozen table. Execution says what runs if the call is accepted.",
    "project.plan is sealed and reads the approved plan for the worker.",
    "You read the table. Call uses the name in the box under it.",
    "Adding a route is not something this table does by itself."),
  "mcp-chat-read": H("chat.read", "Route table",
    "A sealed intent that runs a local fixture child and returns a canned message. It is a probe of the door, using the demo’s fixture, not your project’s chat.",
    "Seal: Sealed. Execution: Local fixture process.",
    "Put chat.read in the intent box and press Call to record a probe.",
    "The fixture’s hello is not a gate pass."),
  "mcp-draft-route": H("draft.route", "Route table",
    "An unsealed intent. Unsealed means the call is refused. Draft here means “not in the frozen table”, not a Configuration draft.",
    "Seal: Draft.",
    "Calling it records a refusal.",
    "The name looks like a route you could finish. The entry will not run it."),
  "mcp-contract": H("contract.context", "Route table",
    "A sealed reader that returns the contract for the active build. The build pipeline calls it. It reads rules. It does not judge them.",
    "Seal: Sealed. Execution: contract · active build.",
    "You see it because build.context starts here.",
    "Reading the contract is not a verdict."),
  "mcp-sources": H("candidate.sources", "Route table",
    "A sealed reader that loads the candidate file text through lean-ctx. Candidate means the files under measurement, not a person and not a draft law.",
    "Seal: Sealed. Execution: lean-ctx · active build.",
    "build.context calls this after contract.context.",
    "Loading the text does not edit it and does not pass it."),
  "mcp-plan": H("project.plan", "Route table",
    "The sealed reader that hands the worker the approved plan. This is how the writing turn receives the file list and the startup memory.",
    "Seal: Sealed. Execution: project-plan · active build.",
    "You do not press this during a normal Project approval. The harness calls it for the worker.",
    "The route does not approve the plan. You already did that on Project."),
  "mcp-pipelines": H("Pipeline table", "Second table",
    "A pipeline is a named chain of steps. Sealed means the chain may run. The source column is either a canned fixture result or the steps in order.",
    "build.context runs contract.context, then candidate.sources.",
    "You read it, or you type the pipeline id and press Run pipeline.",
    "An unsealed chain id is refused."),
  "mcp-chat-pipe": H("chat.pipeline", "Pipeline table",
    "A sealed pipeline whose result is a canned fixture message. It does not call the steps of a build.",
    "Source: Configured fixture result.",
    "Run pipeline with this id records that canned result.",
    "It is not the project conversation."),
  "mcp-build": H("build.context", "Pipeline table",
    "The sealed chain the older example build uses: read the contract, then read the candidate sources. Project tasks do not need you to run this by hand.",
    "contract.context → candidate.sources.",
    "You can probe it from this page. The live Project worker gets its plan through project.plan instead.",
    "Running it does not build welcome.txt."),
  "mcp-intent": H("Intent or pipeline ID", "The text box",
    "The exact route name or pipeline name you want to try. The sample is chat.read.",
    "chat.read, or build.context, or draft.route.",
    "Call uses it as an intent. Run pipeline uses it as a pipeline id.",
    "A name that is not in the tables is a miss, which is recorded, and the call does not run."),
  "mcp-call": H("Call", "Under the intent box",
    "Tries the intent once, with a small probe payload. A sealed route returns its result. An unsealed route or an unknown name is refused and recorded.",
    "Call chat.read.",
    "The probe is stored on the evidence run. Your project files stay put.",
    "Three identical chain requests are a different button."),
  "mcp-run": H("Run pipeline", "Next to Call",
    "Tries the box as a pipeline id. chat.pipeline and build.context are sealed. A draft chain id, the kind created by a third identical chain request, is refused.",
    "Run pipeline on build.context.",
    "The result is recorded on the demo.",
    "It does not start the Project worker."),
  "mcp-steps": H("Chain steps", "The second text box",
    "A comma-separated list of step names. The sample is read,gate. Request chain asks for that sequence.",
    "read,gate.",
    "You edit the list before Request chain.",
    "The steps are a request for a chain. They are not automatically a sealed pipeline."),
  "mcp-chain": H("Request chain", "Under Chain steps",
    "Asks for the step list. The same list three times becomes a draft chain. Running that draft id is refused, because a draft chain is unsealed.",
    "Request read,gate once and the log gains a request. The third identical request becomes a draft.",
    "You are probing the door. The project is unchanged.",
    "This is not Prepare verification and not Approve."),
  "mcp-log": H("Requests, misses and draft chains", "The block at the bottom",
    "The recorded probes for this evidence run: calls, unknown names, and repeated chains. The picture starts empty.",
    "No probe recorded in this picture.",
    "You only read it. Call, Run pipeline, and Request chain append to it on the real cockpit.",
    "The log is not Activity on the Project page."),
  "help-cli": H("Use Hermes alongside the cockpit", "Help tab, second card",
    "The terminal is the other half of the same workspace. ehar chat opens the draft assistant, whose tools are inspect, propose, and preview. The example ask adds TEST-GREEN as a prerequisite of CHAT-OWNER on the false-green demo.",
    "ehar chat, then that sentence, then a draft id.",
    "You take the draft id back to Configuration, after Refresh, and you decide whether to preview and seal.",
    "The assistant cannot seal. Propose only stores a draft.")
});

Object.assign(HELP, {
  setup: H("Project setup", "The card beside the panels",
    "A readout of this task, one fact per row. You change the facts with the buttons under the list and with the Plan and Conversation panels. The rows themselves are reports.",
    "LiH verification says Setup required until you attach a folder.",
    "Prepare and Attach are the decisions. The sentences update after you make them.",
    "The card does not write project files."),
  "plan-verification": H("Verification", "Plan panel, under the buttons",
    "This line says what will measure the work. Independent project check means only your command runs. Pinned LiH authority plus a pin means a sealed rule folder is attached and will run after a passing check. You read the line. You attach the folder in Project setup.",
    "Independent project check, on welcome.txt. Pinned LiH authority, after the repair pin is attached.",
    "The words follow the task. Approving does not change this line by itself.",
    "Independent project check is not a receipt."),
  "plan-lih": H("LiH verdict", "Plan panel, after the gate has run",
    "The phase the sealed measurement recorded for this task. DONE means allow was given. BLOCKED means allow was not given. You read it. It is this task, not the historical demo banner.",
    "BLOCKED, on the failed repair.",
    "Open Enforcer for the rule that failed.",
    "The word is not the Logic page BLOCKED, and it is not Check passed."),
  "proposed-checks": H("Automated checks", "Inside Review proposed verification",
    "The checks the orchestrator proposed. A contains check looks for exact text in a file named in the plan. You read them, then you decide whether to attach. Nothing is being measured yet.",
    "Owner flag is on · python/chat_service.py · contains · ENFORCE_OWNER = True.",
    "Attach turns these into PROJECT-CHECKS. Until then they are a proposal.",
    "The model does not seal them. You do, with the pin."),
  "proposed-manual": H("Review in the running project", "Inside Review proposed verification",
    "Items a person must look at in the running project. They stay outside automated allow. The gate cannot pass them for you.",
    "Compare the public not-found JSON with the Node service in a browser.",
    "You do this review yourself. Attaching the gate does not tick the item off.",
    "A manual item never becomes a node in the gate graph."),
  "proposed-folder": H("Sealed folder", "Inside Review proposed verification",
    "The folder the proposal would freeze, outside the editable project. Attaching points this task at that folder.",
    "A path under project-jobs ending in sealed-authority.",
    "You accept it together with the pin. The project files are not copied into it by this line.",
    "The folder is not the editable project."),
  "proposed-pin": H("Manifest SHA-256", "Inside Review proposed verification",
    "The 64-character fingerprint of that sealed folder. You compare it with the pin you are willing to trust. The picture repeats ab so the shape is visible. A real pin is the seal digest.",
    "64 hex characters.",
    "Attach stores this pin on the task. A different pin is refused.",
    "Typing a pin here does not attach it. Attach verified authority does."),
  "stage-plan": H("Plan", "Stage rail, first pill",
    "Active while the orchestrator is writing the spec. Done once a spec exists. You read the pill. You do not press it.",
    "Plan · done, at Plan ready.",
    "The colour follows the phase.",
    "A done Plan pill is not approval."),
  "stage-approve": H("Approve", "Stage rail, second pill",
    "The rail turns Approve active whenever the phase is Plan ready and a spec exists, even when a required gate is still missing. The Approve button on the Plan panel stays disabled until that gate is attached. The colour is a report. The decision is the button.",
    "Approve · active, on the repair plan before the pin exists, while the button still says the worker is idle.",
    "Attaching the pin enables the button. Pressing the button is the approval.",
    "An active pill does not start the worker."),
  "stage-implement": H("Implement", "Stage rail, third pill",
    "Active while the worker is writing. Done when a worker report is stored. A stored report is not a passing check and not a receipt.",
    "Implement · active, while welcome.txt is being written.",
    "You watch Activity during this pill.",
    "Done here does not mean the gate passed."),
  "stage-verify": H("Verify", "Stage rail, fourth pill",
    "This pill covers your check command and, when a pin is attached, the sealed measurement. Check passed marks it done. Gate BLOCKED marks it blocked. Check passed is still not a receipt.",
    "Verify · done, after Get-Content exits 0 with no gate. Verify · blocked, after the repair gate fails.",
    "You read the pill, then the status line, to see which of the two measurements it means.",
    "A done Verify pill on a task with no pin means the command exited 0."),
  "config-page": H("Live configuration", "Configuration page",
    "Proposals about the demo rules named in Evidence run. You can save a draft, read the preview, and then seal one narrow kind of tightening or record a hold. Sealing writes a new rule-folder pin. It does not edit the project folder.",
    "The CHAT-OWNER example that adds TEST-GREEN.",
    "You decide at Seal reviewed tightening or Record review hold. Until then the pin stays.",
    "Hermes propose never seals, even if the auto-seal box is on."),
  "config-item": H("Item", "Configuration form, second picker",
    "The existing row the proposal is about: one law, one observer, one transition, or one tooth. The examples set it for you. Choosing it loads the before and after text. It does not change the sealed pin.",
    "CHAT-OWNER, CHAT-NO-DISCLOSURE, ENDED, or red-main-stops.",
    "Save draft writes a proposal for this row against the editing pin.",
    "The identity of the row stays read-only so a proposal cannot quietly point at a different rule."),
  "config-base": H("Sealed / base version", "Left column on Configuration",
    "The rule text that is sealed now, for the item you picked. You read it. It is the before picture.",
    "CHAT-OWNER requires EVIDENCE-SUBJECT.",
    "Preview compares this text with the proposal.",
    "Editing this side is not how a change is made. The proposal is the other column."),
  "config-proposed": H("Proposed version", "Right column on Configuration",
    "The text you are considering. Saving it stores a draft. The sealed pin stays put until you seal an eligible tightening.",
    "CHAT-OWNER also requires TEST-GREEN, and every other field matches.",
    "That shape can become Eligible tightening. A removed prerequisite stays a hold.",
    "The column is not yet the authority the gate will run."),
  "task-type": H("Task type", "Tasks page",
    "Draft a configuration change stores a proposal you later open in Configuration. Build and verify an example runs the older copy-and-measure path on the selected evidence run. Neither one is the live Project task.",
    "Build and verify an example, which the picture selects.",
    "The real Tasks picker rewrites a plan mode into draft. The two labels you see are the two paths.",
    "Choosing one does not start it. The button under the form does."),
  "task-build": H("Build and verify copy", "Tasks page, under the form",
    "Starts the older example on a copy of the demo, using the evidence run in the header. You decide to press it. Your project folder is not the copy.",
    "false-green ends BLOCKED with no receipt. intact can reach DONE with a receipt.",
    "The result lands in Task results. It is a different measurement from a Project task.",
    "It does not attach a gate to the project you have open."),
  "logic-search": H("Search obligations", "Logic, above the law table",
    "Hides law rows whose name or sentence does not contain what you type. The saved demo and the verdicts stay as they are. You are only filtering the report.",
    "Type FOREIGN. CHAT-FOREIGN and CHAT-NO-DISCLOSURE remain.",
    "Clear the box to see the chain again.",
    "The search does not rerun the measurement."),
  "dec-wait": H("wait", "Decision option table",
    "An allowed answer meaning do nothing yet. Enforce is No, so the advisor picks it only when it leads by the margin. You read the row. The advisor picks. You can ignore the advice.",
    "Enforce No.",
    "It is one of the four stuck answers.",
    "wait does not pause the live project from this page."),
  "dec-schedule": H("schedule", "Decision option table",
    "An allowed answer meaning try again later. Enforce is Yes, so the advisor is biased toward it. The row does not put a job on a clock.",
    "Enforce Yes.",
    "You read it. A CPU readout can score it.",
    "schedule is not the five-minute design note and not a project phase."),
  "dec-draftstop": H("draft-stop option", "Decision option table",
    "An allowed answer meaning stop and write a recovery draft. Enforce is Yes. On an unmatched stuck situation this is the answer without the CPU model. It is advice. It is not a gate failure and it is not the word PASS.",
    "Enforce Yes.",
    "The result under the buttons names this option for the sample situation.",
    "Seeing the row does not edit the candidate."),
  "dec-continue": H("continue", "Decision option table",
    "An allowed answer meaning go on. Enforce is No, so it needs a clear lead. Choosing it would still not be a pass of the project.",
    "Enforce No.",
    "You read it.",
    "continue does not mean the check passed."),
  "gate-SUBJECT": H("SUBJECT", "Gate dependencies, first node",
    "Names the candidate files before and after the look. Candidate means those files, not a person and not a draft law. Changed subjects means the candidate fingerprint or the contract fingerprint moved during the look. You read this node.",
    "Awaiting evidence until a decision file exists. PASS once the files were identified.",
    "It is the first of the four rules a prepared gate always writes.",
    "A PASS here is not allow for the whole task."),
  "gate-INVENTORY": H("INVENTORY", "Gate dependencies",
    "Lists every approved project check. It needs SUBJECT first. You read it. A missing check fails here instead of being skipped.",
    "Awaiting evidence, then PASS when the list was observed.",
    "The list is the checks you approved, not the acceptance sentences on the Plan panel.",
    "The node does not run the checks."),
  "gate-NO-SKIPS": H("NO-SKIPS", "Gate dependencies",
    "Reports whether every check in that list actually ran. It needs INVENTORY. You read it. A skip fails this rule.",
    "PASS when nothing was skipped.",
    "It sits between the list and your content checks.",
    "It does not grade the file contents."),
  "gate-PROJECT-CHECKS": H("PROJECT-CHECKS", "Gate dependencies, last node",
    "Your contains, json, and sha256 checks are measured inside this one node. It needs NO-SKIPS. Manual review items never become a node. On the repair picture this node fails because python/chat_service.py does not contain ENFORCE_OWNER = True. You read the fail and decide the next edit back on Project.",
    "FAIL · python/chat_service.py does not contain ENFORCE_OWNER = True.",
    "A fail here is why the task can say Gate BLOCKED. That BLOCKED means allow was not given.",
    "It is not the Logic page word BLOCKED. That other BLOCKED means a chat rule’s own check passed while a prerequisite failed."),
  "law-EVIDENCE-SUBJECT": H("EVIDENCE-SUBJECT", "Logic table and the contract map",
    "Observe the sealed candidate and the contract, and reject a stale or changed subject. Sealed candidate means the files frozen for this measurement, named by a fingerprint, not a person and not a draft law. Changed subjects means that fingerprint or the contract fingerprint moved while the facts were collected. The observer records the mismatch and does not decide allow. On false-green this row is PASS because the recorded subject still matched. On intact it is PASS too. You only read it.",
    "The recorded subject matches the bound candidate.",
    "Clicking the row or the map node only moves this explanation.",
    "A PASS here does not mean the chat rules passed. TEST-GREEN and CHAT-FOREIGN are separate rows.")
});

for (const rule of CHAIN) {
  const id = "law-" + rule.id;
  if (HELP[id]) continue;
  const word = rule.status === "PASS" && rule.blocked_by.length ? "BLOCKED" : rule.status;
  const because = rule.blocked_by.length ? " Its own check passed, and " + rule.blocked_by.join(", ") + " failed, so the cockpit word is BLOCKED." : "";
  HELP[id] = H(rule.id, "Logic table and the contract map",
    rule.statement + " On the false-green picture the cockpit shows " + word + "." + because + " On intact this same chain is all PASS. You are reading a saved measurement. Draft law, on Configuration, is the separate decision.",
    rule.reason,
    "Evidence run swaps the words. Clicking the row or the map node only moves this explanation.",
    "The row does not edit the project and does not issue a receipt.");
}

const PAGE_LEAD = {
  Project: "This is the live task. The large status tells you where the work is. You write the request, you approve the file list, and you attach a rule folder only when the plan requires one. The models write the plan and the files. Your check command is an exit code. A sealed measurement runs after that only if a pin is attached. Check passed is not that measurement.",
  Enforcer: "Two reports, one above the other. The top card is this task’s gate. The card you open underneath is an old saved demo, intact or false-green. Reading them does not rerun anything. You already made the attach decision on Project, or you have not made it yet.",
  Help: "The cockpit’s own short guide. Each block is one section of that guide. The column you are reading is this picture’s explanation of those sections.",
  Tasks: "An older desk than Project. Build and verify works on a copy of the demo. Draft a configuration change stores a proposal you later open in Configuration. Neither one is the live project task.",
  Logic: "A finished report of the demo named in Evidence run. You are not looking at the file the worker just wrote. PASS, FAIL, and BLOCKED are words about that saved measurement. Draft buttons only take you to Configuration, where a change becomes a separate decision.",
  "Contract map": "The same demo rules as Logic, drawn so you can see which rule depends on which. An arrow means the rule at the end needs the rule at the start. This is a report of the saved run.",
  Configuration: "Proposals about the demo’s rules. You can save a proposal, read the preview, and then either seal one narrow kind of tightening or record a hold. Sealing makes a new rule-folder pin. It does not edit the project folder. A hold leaves the pin where it is.",
  MCP: "The named door an agent uses. Each row is one name the agent may ask for. Sealed means the name is in the frozen table and a call may run. Unsealed means the call is refused. Trying a name here records a probe on the demo. It does not grade your project.",
  Memory: "Two text checks for the saved demo named in Evidence run. You can edit every box and press the button. The result is written on that demo. It is not sent to a model, and the project folder does not change. The five-line cap is the same cap the worker’s startup memory uses, but the text in these boxes is not that plan.",
  Decision: "An advisor with a fixed menu of answers. You pick the menu, describe the situation, and press a button. The answer is advice for a person. It is not a pass or a fail of the project, and it is not allowed to be the word PASS."
};

const LAW_IDS = CHAIN.map(rule => "law-" + rule.id);
const ON_SCREEN = {
  Project: [
    "project-status", "project-next", "project-live", "project-latest",
    "btn-resolve", "btn-review", "btn-steer", "btn-terminal",
    "stage-rail", "stage-plan", "stage-approve", "stage-implement", "stage-verify",
    "folder", "task-history", "btn-new", "full-task",
    "panel-workflow", "panel-activity", "panel-conversation", "panel-plan",
    "node-task", "node-plan", "node-discussion", "node-turn", "node-pin", "node-approval", "node-worker", "node-check", "node-gate", "node-receipt", "flow",
    "btn-stop", "message", "require-gate", "btn-send", "btn-revise", "orchestrator", "btn-switch",
    "plan-goal", "plan-steps", "plan-files", "plan-accept", "plan-memory", "plan-worker", "plan-check",
    "btn-execute", "btn-verify", "plan-verification", "plan-file", "task-file", "plan-lih",
    "setup", "setup-orch", "setup-task", "setup-scope", "setup-approval", "setup-check", "setup-lih", "setup-prereq",
    "btn-prepare", "proposed", "proposed-checks", "proposed-manual", "proposed-folder", "proposed-pin", "btn-attach",
    "gate-form", "btn-bind", "btn-ask"
  ],
  Enforcer: [
    "live-gate", "gate-deps", "gate-SUBJECT", "gate-INVENTORY", "gate-NO-SKIPS", "gate-PROJECT-CHECKS",
    "btn-terminal", "recorded", "lih-track", "last-event", "job-life", "teeth", "tooth-file", "tooth-red", "tooth-agent"
  ],
  Help: ["help-page", "help-cli"],
  Tasks: ["task-form", "orchestrator", "task-type", "plan-worker", "message", "task-build", "task-results"],
  Logic: ["feature-picker", "logic-search", "obligations", "verdict", "rule-detail", "draft-law", "draft-observer", "taskboard", ...LAW_IDS],
  "Contract map": ["contract-map", ...LAW_IDS],
  Configuration: [
    "config-page", "auto-seal", "item-type", "config-item", "editing-pin", "config-base", "config-proposed",
    "save-draft", "preview-tighten", "preview-weaken", "preview-teeth", "preview-transition", "decisions"
  ],
  MCP: [
    "mcp-page", "mcp-routes", "mcp-chat-read", "mcp-draft-route", "mcp-contract", "mcp-sources", "mcp-plan",
    "mcp-pipelines", "mcp-chat-pipe", "mcp-build", "mcp-intent", "mcp-call", "mcp-run", "mcp-steps", "mcp-chain", "mcp-log"
  ],
  Memory: [
    "mem-page", "mem-decay", "mem-instruction", "mem-decision", "mem-lesson", "mem-state",
    "mem-text", "mem-budget", "mem-last", "mem-handoff", "mem-phase", "mem-obligations", "mem-evidence",
    "mem-next", "mem-digest", "mem-check", "mem-result"
  ],
  Decision: [
    "dec-page", "dec-catalog", "dec-options", "dec-wait", "dec-schedule", "dec-draftstop", "dec-continue",
    "dec-situation", "dec-prior", "dec-margin", "dec-threshold", "dec-consult", "dec-cpu", "dec-result"
  ]
};
const FIRST = {
  Project: "project-status",
  Enforcer: "live-gate",
  Help: "help-page",
  Tasks: "task-form",
  Logic: "feature-picker",
  "Contract map": "contract-map",
  Configuration: "auto-seal",
  MCP: "mcp-page",
  Memory: "mem-page",
  Decision: "dec-page"
};
const CHROME = ["brand", "tab-project", "tab-enforcer", "tab-help", "tools", "evidence-run", "refresh", "summary-banner", "page-guide"];

const state = {
  story: "welcome",
  step: 0,
  screen: "Project",
  panel: "Conversation",
  help: "how-to",
  rule: "CHAT-FOREIGN",
  feature: "chat",
  configMode: "tighten",
  evidenceOpen: false,
  evidenceRun: "intact",
  flow: "plan",
  job: null,
  query: ""
};

function welcomeJob(over) {
  return Object.assign({
    id: "task-welcome", phase: "Plan ready", lane: "neon", laneName: "Neon Orchestrator",
    worker: "neon-worker", workerName: "Neon worker",
    task: "Create welcome.txt whose first line is Welcome.",
    project: "C:\\work\\notes",
    workspace: "C:\\Users\\me\\AppData\\Local\\EnforcerHarness\\cockpit",
    spec: WELCOME_SPEC, approval: null, check_cmd: "Get-Content welcome.txt",
    authority: "", pin: "", gate_required: false, gate_draft: null, gate: null,
    rules: [], events: [], messages: [
      {role: "You", text: "Create welcome.txt whose first line is Welcome."},
      {role: "Orchestrator", text: "The editable file is welcome.txt. The check reads that file with Get-Content welcome.txt."}
    ],
    error: "", answer: "", plan_file: "C:\\Users\\me\\AppData\\Local\\EnforcerHarness\\cockpit\\project-jobs\\task-welcome\\1\\approved-plan.json",
    task_file: "C:\\Users\\me\\AppData\\Local\\EnforcerHarness\\cockpit\\project-jobs\\task-welcome\\1\\Task-task-welcome.md",
    cancelled: false, pid: 0, host_pid: 0, pulse: NOW, started: NOW - 40
  }, over);
}
function repairJob(over) {
  return Object.assign({
    id: "task-repair", phase: "Plan ready", lane: "neon", laneName: "Neon Orchestrator",
    worker: "neon-worker", workerName: "Neon worker",
    task: "Restore the Python chat service’s owner check to match the Node implementation.",
    project: "C:\\work\\chat",
    workspace: "C:\\Users\\me\\AppData\\Local\\EnforcerHarness\\cockpit",
    spec: REPAIR_SPEC, approval: null, check_cmd: "python -m pytest tests/test_chat.py -q",
    authority: "", pin: "", gate_required: true, gate_draft: null, gate: null,
    rules: [], events: [], messages: [
      {role: "You", text: "Restore the Python chat service’s owner check to match the Node implementation."},
      {role: "Orchestrator", text: "The editable file is python/chat_service.py. ENFORCE_OWNER must be True. I can prepare a contains check. You attach the pin."}
    ],
    error: "", answer: "", plan_file: "", task_file: "",
    cancelled: false, pid: 0, host_pid: 0, pulse: NOW, started: NOW - 80
  }, over);
}

const STORIES = [
  {
    id: "welcome",
    title: "Create welcome.txt",
    blurb: "A project task with a file list and a check command, and no sealed gate. Check passed is the command’s exit code. It is not a LiH receipt.",
    steps: [
      {label: "1 Ready", screen: "Project", panel: "Conversation", job: null, help: "btn-send", evidenceRun: "intact"},
      {label: "2 Planning", screen: "Project", panel: "Workflow", help: "project-status", evidenceRun: "intact", job: welcomeJob({
        phase: "Planning", spec: null, messages: [{role: "You", text: "Create welcome.txt whose first line is Welcome."}],
        events: [{stamp: NOW - 3, message: "Orchestrator process started"}],
        pid: 4220, host_pid: 4100, started: NOW - 12, pulse: NOW - 1
      })},
      {label: "3 Plan ready", screen: "Project", panel: "Plan", help: "plan-goal", evidenceRun: "intact", job: welcomeJob({phase: "Plan ready"})},
      {label: "4 Worker writing", screen: "Project", panel: "Activity", help: "panel-activity", evidenceRun: "intact", job: welcomeJob({
        phase: "Executing", approval: {worker: "Neon worker"},
        events: [
          {stamp: NOW - 30, message: "Approved plan handed to the worker"},
          {stamp: NOW - 8, message: "Hermes tool write_file welcome.txt"}
        ],
        pid: 5100, host_pid: 4100, started: NOW - 42, pulse: NOW - 2
      })},
      {label: "5 Check passed", screen: "Project", panel: "Plan", help: "plan-check", evidenceRun: "intact", job: welcomeJob({
        phase: "Check passed", approval: {worker: "Neon worker"}, answer: "Wrote welcome.txt.",
        events: [
          {stamp: NOW - 80, message: "Hermes tool write_file welcome.txt"},
          {stamp: NOW - 20, message: "Independent project check exit 0"}
        ]
      })},
      {label: "6 No pinned gate", screen: "Enforcer", help: "live-gate", evidenceRun: "intact", evidenceOpen: false, job: welcomeJob({
        phase: "Check passed", approval: {worker: "Neon worker"}, answer: "Wrote welcome.txt."
      })},
      {label: "7 Historical intact", screen: "Enforcer", help: "recorded", evidenceRun: "intact", evidenceOpen: true, job: welcomeJob({
        phase: "Check passed", approval: {worker: "Neon worker"}, answer: "Wrote welcome.txt."
      })}
    ]
  },
  {
    id: "repair",
    title: "Repair the owner check",
    blurb: "A plan that requires a sealed gate, then the historical false-green demo beside it. The live project gate and the demo chat contract are different measurements.",
    steps: [
      {label: "1 Example on Tasks", screen: "Tasks", help: "task-form", evidenceRun: "false-green", job: null},
      {label: "2 Gate missing", screen: "Project", panel: "Plan", help: "btn-resolve", evidenceRun: "false-green", job: repairJob({phase: "Plan ready"})},
      {label: "3 Prepared", screen: "Project", panel: "Conversation", help: "proposed", evidenceRun: "false-green", job: repairJob({
        phase: "Plan ready", gate_draft: GATE_DRAFT, rules: PROJECT_RULES_WAIT
      })},
      {label: "4 Pin attached", screen: "Project", panel: "Plan", help: "btn-execute", evidenceRun: "false-green", job: repairJob({
        phase: "Plan ready", gate_draft: GATE_DRAFT, authority: AUTHORITY, pin: PIN, rules: PROJECT_RULES_WAIT
      })},
      {label: "5 Gate BLOCKED", screen: "Enforcer", help: "gate-deps", evidenceRun: "false-green", evidenceOpen: false, job: repairJob({
        phase: "Gate BLOCKED", approval: {worker: "Neon worker"}, answer: "Left ENFORCE_OWNER = False.",
        authority: AUTHORITY, pin: PIN, rules: PROJECT_RULES_FAIL,
        gate: {phase: "BLOCKED", links: {"Gate decision": "#decision"}},
        events: [{stamp: NOW - 15, message: "LiH is checking the candidate"}]
      })},
      {label: "6 Demo evidence", screen: "Enforcer", help: "teeth", evidenceRun: "false-green", evidenceOpen: true, job: repairJob({
        phase: "Gate BLOCKED", approval: {worker: "Neon worker"}, answer: "Left ENFORCE_OWNER = False.",
        authority: AUTHORITY, pin: PIN, rules: PROJECT_RULES_FAIL, gate: {phase: "BLOCKED"}
      })},
      {label: "7 Logic BLOCKED", screen: "Logic", help: "verdict", evidenceRun: "false-green", rule: "CHAT-NO-DISCLOSURE", feature: "chat"},
      {label: "8 Tightening", screen: "Configuration", help: "preview-tighten", evidenceRun: "false-green", configMode: "tighten"},
      {label: "9 Weakening", screen: "Configuration", help: "preview-weaken", evidenceRun: "false-green", configMode: "weaken"},
      {label: "10 Teeth gap", screen: "Configuration", help: "preview-teeth", evidenceRun: "false-green", configMode: "teeth"}
    ]
  }
];

function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function add(parent, ...nodes) { parent.append(...nodes); return parent; }
function hot(node, id) {
  node.dataset.h = id;
  node.classList.add("hot");
  if (id === state.help) node.classList.add("on");
  return node;
}
function btn(text, id, extra) {
  const b = hot(el("button", text), id);
  b.type = "button";
  if (extra) Object.assign(b.dataset, extra);
  return b;
}
function firstSentence(text) {
  const match = String(text || "").match(/^.*?[.!](\s|$)/);
  return match ? match[0].trim() : text;
}
function field(label, control, id) {
  const wrap = el("label", null, "field");
  wrap.append(el("span", label));
  if (id) hot(wrap, id);
  wrap.append(control);
  if (id && HELP[id]) wrap.append(el("small", firstSentence(HELP[id].meaning), "hint"));
  return wrap;
}
function note(id) {
  const item = HELP[id];
  const p = el("p", item ? firstSentence(item.meaning) : "", "hint");
  if (id) hot(p, id);
  return p;
}
function card(title, id) {
  const c = el("article", null, "card");
  const h = el("h2", title);
  if (id) hot(h, id);
  c.append(h);
  return c;
}
function line(label, text, id) {
  const d = el("div", null, "plan-field");
  const s = el("strong", label);
  if (id) hot(s, id);
  d.append(s, el("p", text));
  if (id && HELP[id]) d.append(el("small", firstSentence(HELP[id].meaning), "hint"));
  return d;
}
const busy = phase => ["Planning", "Discussing", "Executing", "Checking", "Reviewing"].includes(phase);
function gateMissing(j) { return !!((j?.gate_required || j?.spec?.requires_gate) && !j.authority); }
function projectGate(j) {
  if (!j) return "No project task selected";
  if (j.gate_draft && !j.authority) return "Verification prepared · waiting for your review";
  if (gateMissing(j)) return "Setup required · attach the sealed authority before execution";
  if (!j.authority || !j.pin) return "No pinned gate configured for this task";
  if (j.phase === "Reviewing") return "Gate running · verifying candidate";
  if (j.gate) return "Recorded gate decision · " + j.gate.phase;
  if (["Failed", "Stopped", "Interrupted", "Check failed"].includes(j.phase)) return "Gate idle · " + j.phase + " · no decision recorded";
  return "Gate waiting for implementation" + (j.check_cmd ? " and a passing check" : "");
}
function projectStages(j) {
  return [
    ["Plan", j?.phase === "Planning" ? "active" : j?.spec ? "done" : "pending"],
    ["Approve", j?.approval ? "done" : j?.phase === "Plan ready" && j.spec ? "active" : "pending"],
    ["Implement", j?.phase === "Executing" ? "active" : j?.approval && j.answer ? "done" : "pending"],
    ["Verify", ["Reviewing", "Checking"].includes(j?.phase) ? "active" : ["Check failed", "Gate BLOCKED", "Gate ERROR"].includes(j?.phase) ? "blocked" : ["Check passed", "Gate DONE"].includes(j?.phase) ? "done" : "pending"]
  ];
}
function nextAction(j) {
  const phase = j?.phase;
  const active = busy(phase);
  let next = {
    Planning: "The orchestrator is preparing the plan. No action is needed yet.",
    Discussing: "Waiting for the orchestrator’s reply.",
    Executing: "The worker is implementing the approved plan. Follow its file activity below.",
    Checking: "The independent check is running. Follow its output in activity.",
    Reviewing: "LiH is verifying the candidate. The decision appears when it finishes.",
    "Plan ready": j?.spec ? "Review the files and check, then approve the plan to start the worker." : "Request a plan revision to establish the editable file scope.",
    "Worker finished": "Review the worker report. Enter a check command to verify the result.",
    "Check passed": "The independent check passed. Review the worker report and output.",
    "Check failed": "Inspect the check output, then revise the plan or rerun the check.",
    "Gate DONE": "Verification finished. Open the gate decision and receipt.",
    "Gate BLOCKED": "Open the gate decision, review the failed obligations, and revise the plan.",
    "Gate ERROR": "Inspect the verification error and evidence before retrying.",
    Failed: "Inspect the error in activity and revise the plan to retry.",
    Interrupted: "Runner contact was lost. Inspect the files and activity before retrying.",
    Stopped: "The turn stopped. Review activity and any file changes before retrying."
  }[phase] || "Choose an orchestrator, describe your task, and create a project plan.";
  if (!active && j?.spec && !j.approval && gateMissing(j)) {
    next = j.gate_draft
      ? "Review the proposed automated checks and human review items, then attach the gate. Worker approval comes next."
      : "Prepare verification for this plan or attach an existing authority. Review the gate before approving the worker.";
  }
  return next;
}
function liveLine(j) {
  if (!j || !busy(j.phase)) return "";
  const age = NOW - j.started;
  const beat = NOW - j.pulse;
  return age + "s elapsed · " + (beat > 10 ? "Runner heartbeat delayed" : "Runner responding")
    + " · Heartbeat " + beat + "s ago"
    + (j.host_pid ? " · Hermes PID " + j.host_pid : "")
    + (j.pid ? " · Process PID " + j.pid : "")
    + " · Last activity " + (NOW - (j.events.at(-1)?.stamp || j.started)) + "s ago";
}
function sendLabel(j) {
  if (j && busy(j.phase)) return "Send to orchestrator";
  if (j && !j.spec && ["Failed", "Stopped", "Interrupted"].includes(j.phase)) return "Resume planning with message";
  if (j) return "Send message";
  return "Create project plan";
}
function statusLine(j) {
  if (!j) return "Ready to plan";
  const name = j.phase === "Executing" ? j.workerName : j.laneName;
  const phase = j.phase === "Plan ready" && gateMissing(j) ? "Setup required · worker idle" : j.phase;
  return phase + " · " + name;
}
function chain() { return state.evidenceRun === "intact" ? CHAIN_CLEAN : CHAIN; }
function verdictOf(r) { return r.status === "PASS" && r.blocked_by.length ? "BLOCKED" : r.status; }

function workflowNodes(j) {
  const nodes = [];
  const node = (id, title, status, detail, parents, tone) => nodes.push({id, title, status, detail, parents, tone});
  node("task", "Project brief", j ? "Submitted" : "Waiting", j?.task || "Describe the project in Conversation.", [], j ? "done" : "active");
  node("plan", "Plan and file scope", j?.phase === "Planning" ? "Planning" : j?.spec ? "Ready" : "Pending",
    j?.spec?.files?.join(", ") || "The orchestrator proposes the editable files, steps and acceptance criteria.", ["task"],
    j?.phase === "Planning" ? "active" : j?.spec ? "done" : "pending");
  if (j?.phase === "Discussing") node("discussion", "Orchestrator reply", "Running", nextAction(j), [j.spec ? "plan" : "task"], "active");
  if (["Failed", "Interrupted", "Stopped"].includes(j?.phase)) node("turn", "Last turn", j.phase, j.error || "Review the last activity before resuming.", [j.approval ? "worker" : j.spec ? "plan" : "task"], "blocked");
  const pinned = !!(j?.authority || j?.gate_required || j?.spec?.requires_gate);
  if (pinned) node("pin", "Verification setup", j.authority ? "Attached" : j.gate_draft ? "Review needed" : "Missing",
    j.authority || "Prepare a gate in Project setup.", ["plan"], j.authority ? "done" : "blocked");
  node("approval", "Worker approval", j?.approval ? "Approved" : "Pending", "Review the file scope, worker and check before starting implementation.",
    pinned ? ["plan", "pin"] : ["plan"], j?.approval ? "done" : j?.phase === "Plan ready" && !gateMissing(j) ? "active" : "pending");
  node("worker", "Implementation", j?.phase === "Executing" ? "Running" : j?.answer ? "Report saved" : "Pending",
    j?.worker ? "Assigned worker · " + j.worker : "The approved plan is handed to the worker.", ["approval"],
    j?.phase === "Executing" ? "active" : j?.answer ? "done" : "pending");
  let previous = "worker";
  if (j?.check_cmd) {
    const passed = j.phase === "Check passed" || j.phase === "Reviewing" || j.gate;
    node("check", "Independent check", j.phase === "Checking" ? "Running" : j.phase === "Check failed" ? "Failed" : passed ? "Passed" : "Pending",
      j.check_cmd, ["worker"], j.phase === "Checking" ? "active" : j.phase === "Check failed" ? "blocked" : passed ? "done" : "pending");
    previous = "check";
  }
  if (pinned) {
    node("gate", "LiH decision", j.gate?.phase || (j.phase === "Reviewing" ? "Running" : "Pending"),
      "Verify the candidate snapshot against the pinned rules.", [previous, "pin"],
      j.phase === "Reviewing" ? "active" : j.gate ? (j.gate.phase === "DONE" ? "done" : "blocked") : "pending");
    node("receipt", "Receipt", "Pending", "A passing decision bound to this candidate is required for a receipt.", ["gate"], "pending");
  }
  return nodes;
}

function markDisabled(node, off) {
  node.classList.toggle("is-disabled", !!off);
  node.setAttribute("aria-disabled", off ? "true" : "false");
  node.dataset.disabled = off ? "1" : "0";
}

function renderBar() {
  const story = STORIES.find(s => s.id === state.story);
  document.getElementById("blurb").textContent = story.blurb;
  const stories = document.getElementById("stories");
  stories.replaceChildren(...STORIES.map(s => {
    const b = el("button", s.title);
    b.type = "button";
    b.dataset.story = s.id;
    if (s.id === state.story) b.setAttribute("aria-current", "true");
    return b;
  }));
  const steps = document.getElementById("steps");
  steps.replaceChildren(...story.steps.map((step, i) => {
    const b = el("button", step.label);
    b.type = "button";
    b.dataset.step = String(i);
    if (i === state.step) b.setAttribute("aria-current", "true");
    return b;
  }));
}

function renderChrome() {
  const screen = state.screen;
  const mainTabs = ["Project", "Enforcer", "Help"];
  const tools = ["Tasks", "Logic", "Contract map", "Configuration", "MCP", "Memory", "Decision"];
  const nav = document.getElementById("tabs");
  nav.replaceChildren(...mainTabs.map(name => {
    const b = btn(name, "tab-" + name.toLowerCase(), {go: name});
    if (name === "Help") b.dataset.h = "tab-help";
    if (name === screen) b.setAttribute("aria-current", "page");
    return b;
  }));
  const select = hot(el("select"), "tools");
  select.setAttribute("aria-label", "Inspection tools");
  select.append(new Option("Inspection tools", ""));
  for (const name of tools) select.append(new Option(name, name));
  if (!mainTabs.includes(screen)) select.value = screen;
  select.dataset.go = "tool";
  nav.append(select);
  const runControls = document.getElementById("run-controls");
  runControls.hidden = screen === "Project" || screen === "Enforcer";
  const run = document.getElementById("evidence-run");
  hot(run, "evidence-run");
  run.replaceChildren(new Option("intact", "intact"), new Option("false-green", "false-green"));
  run.value = state.evidenceRun;
  hot(document.getElementById("refresh"), "refresh");
  hot(document.getElementById("brand"), "brand");
  const summary = document.getElementById("summary");
  summary.hidden = ["Tasks", "Project", "Enforcer"].includes(screen);
  summary.replaceChildren();
  if (!summary.hidden) {
    const blocked = state.evidenceRun === "false-green";
    const h = el("h1", blocked ? "BLOCKED · false-green" : "DONE · intact", blocked ? "bad" : "good");
    hot(h, "summary-banner");
    const first = chain().find(r => verdictOf(r) !== "PASS");
    summary.append(
      el("small", "Teaching picture of the historical demo banner. Digests here are shapes, not a paste of decision.json."),
      h,
      el("p", blocked && first ? first.id + " · " + first.reason + " (obligations that are not a clean pass in this picture: " + chain().filter(r => verdictOf(r) !== "PASS").length + ")" : "Every mandatory obligation passed."),
      el("strong", blocked ? "Hold receipt. Correct the candidate and request verification on a new bound run." : "No further job scheduled."),
      el("div", "Candidate " + "c".repeat(12) + "… · Authority " + "a".repeat(12) + "… · Observed 2026-12-05", "meta")
    );
  }
  const guide = document.getElementById("guide");
  const guided = ["Logic", "Contract map", "Configuration", "MCP", "Memory", "Decision"];
  guide.replaceChildren();
  if (guided.includes(screen)) {
    const box = el("div", null, "page-guide");
    box.append(hot(el("h2", "Built-in page guide"), "page-guide"), el("p", {
      Logic: "Choose the recorded contract to investigate this run, then a rule, and read why the verdict word is PASS, FAIL, or BLOCKED.",
      "Contract map": "Select a rule node. Arrows run from a prerequisite to the rule that depends on it.",
      Configuration: "Edit a proposal, save it, preview impact, then seal a tightening or record a hold.",
      MCP: "Probe call and run_pipeline. An unsealed route is refused.",
      Memory: "Five physical lines and a complete handoff, or the injection is refused.",
      Decision: "The consultant returns a catalog option. It does not return PASS."
    }[screen]));
    guide.append(box);
  }
}

function renderProject(view) {
  const j = state.job;
  const active = !!(j && busy(j.phase));
  const header = card("Project workspace");
  header.classList.add("project-header");
  header.append(hot(el("p", statusLine(j), "project-status"), "project-status"));
  header.append(hot(el("p", nextAction(j)), "project-next"));
  const actions = el("div", null, "project-actions");
  const resolve = btn("Set up required verification", "btn-resolve");
  const review = btn("Open plan", "btn-review", {panel: "Plan"});
  const steer = btn("Message orchestrator", "btn-steer", {panel: "Conversation"});
  const terminal = btn("Open project terminal", "btn-terminal");
  resolve.hidden = active || !j?.spec || !!j.approval || !gateMissing(j);
  review.hidden = j?.phase !== "Plan ready" || !j?.spec || gateMissing(j);
  steer.hidden = !active;
  actions.append(resolve, review, steer, terminal);
  header.append(actions);
  const rail = hot(el("ol", null, "stage-rail"), "stage-rail");
  const stageIds = {Plan: "stage-plan", Approve: "stage-approve", Implement: "stage-implement", Verify: "stage-verify"};
  for (const [label, stage] of projectStages(j)) {
    rail.append(hot(el("li", label + " · " + stage, stage), stageIds[label]));
  }
  header.append(rail);
  const live = hot(el("p", liveLine(j), "meta" + (j && busy(j.phase) && NOW - j.pulse > 10 ? " bad" : "")), "project-live");
  header.append(live);
  const latest = j && active ? (j.events.at(-1)?.message || "") : (j?.error || "");
  if (latest) header.append(hot(el("p", latest), "project-latest"));
  const folder = el("details");
  folder.append(hot(el("summary", "Project folder and task history"), "folder"));
  folder.append(el("p", "Editable folder · " + (j?.project || "C:\\work\\notes") + "\nPlanning folder · " + (j?.workspace || "C:\\Users\\me\\AppData\\Local\\EnforcerHarness\\cockpit"), "meta"));
  const history = el("select");
  history.append(new Option("Start a new project task", "new"));
  if (j) history.append(new Option(j.phase + " · " + j.task.slice(0, 64), j.id));
  history.append(new Option("Stopped · Earlier note about the README", "older"));
  history.value = j?.id || "new";
  folder.append(field("Project task", history, "task-history"), btn("New task", "btn-new"));
  if (j) {
    const full = el("details");
    full.append(hot(el("summary", "Full task description"), "full-task"), el("p", j.task));
    folder.append(full);
  }
  header.append(folder);

  const panels = el("div", null, "project-panels");
  const tabs = el("div", null, "panel-tabs");
  const bodies = {};
  for (const name of ["Workflow", "Activity", "Conversation", "Plan"]) {
    const id = "panel-" + name.toLowerCase();
    const b = btn(name, id, {panel: name});
    b.setAttribute("aria-selected", String(name === state.panel));
    tabs.append(b);
    const body = card(name);
    body.hidden = name !== state.panel;
    bodies[name] = body;
  }
  panels.append(tabs);

  const flow = el("div", null, "flow");
  const nodes = workflowNodes(j);
  const selected = nodes.find(n => n.id === state.flow) || nodes.find(n => n.tone === "active") || nodes[0];
  state.flow = selected.id;
  for (const n of nodes) {
    const b = el("button", null, "flow-node " + n.tone + (n.id === selected.id ? " on" : ""));
    b.type = "button";
    b.dataset.h = "node-" + n.id;
    b.dataset.flow = n.id;
    b.classList.add("hot");
    b.append(el("strong", n.title), el("span", n.status));
    flow.append(b);
  }
  const inspector = el("div", null, "flow-inspector");
  inspector.id = "flow-inspector";
  inspector.append(el("strong", selected.title + " · " + selected.status), el("p", selected.detail));
  bodies.Workflow.append(hot(el("p", "Parents point at the stage that must finish first. Colour is the task, not the historical demo."), "panel-workflow"), flow, inspector);

  const stop = btn("Stop running process", "btn-stop");
  markDisabled(stop, !active);
  const feed = el("div");
  const events = (j?.events || []).slice().reverse();
  if (!events.length) feed.append(el("p", "Process starts, tool calls and check results appear here."));
  for (const e of events) feed.append(line(new Date(e.stamp * 1000).toLocaleTimeString(), e.message, "panel-activity"));
  bodies.Activity.append(stop, feed);

  const messages = el("div");
  for (const m of j?.messages || []) {
    const node = el("div", null, m.role === "You" ? "chat-message from-user" : "chat-message");
    node.append(el("strong", m.role), el("p", m.text));
    messages.append(hot(node, "panel-conversation"));
  }
  if (!j?.messages?.length) messages.append(el("p", "The conversation starts when you describe the outcome."));
  const compose = el("div");
  const area = el("textarea");
  area.placeholder = active ? "Ask about progress while work continues." : "Describe the outcome or ask your orchestrator a question.";
  compose.append(field("Message", area, "message"));
  const required = el("input");
  required.type = "checkbox";
  const requiredLabel = field("Require a pinned gate before execution", required, "require-gate");
  requiredLabel.hidden = !!j;
  compose.append(requiredLabel);
  const send = btn(sendLabel(j), "btn-send");
  send.classList.add("primary");
  const revise = btn(active ? "Interrupt and replan" : "Revise plan", "btn-revise");
  markDisabled(revise, !j);
  compose.append(send, revise);
  const settings = el("details");
  settings.append(hot(el("summary", "Orchestrator settings"), "orchestrator"));
  const planner = el("select");
  for (const [id, name, cli, model] of LANES) planner.append(new Option(name + " · " + model, id));
  if (j) planner.value = j.lane;
  settings.append(field("Orchestrator", planner, "orchestrator"), btn("Switch orchestrator", "btn-switch"));
  markDisabled(settings.querySelector("button"), !j);
  compose.append(settings);
  bodies.Conversation.append(btn("Load 20 earlier messages", "panel-conversation"), messages, compose);

  const spec = j?.spec;
  if (spec) {
    bodies.Plan.append(
      line("Goal", spec.goal, "plan-goal"),
      line("Steps", spec.steps.map((x, i) => (i + 1) + ". " + x).join("\n"), "plan-steps"),
      line("Files the worker may change", spec.files.join("\n"), "plan-files"),
      line("Acceptance criteria", spec.obligations.join("\n"), "plan-accept"),
      line("Worker startup memory", spec.memory.join("\n"), "plan-memory")
    );
  } else bodies.Plan.append(el("p", j?.phase === "Planning" ? "The orchestrator is still writing the spec." : "Your orchestrator fills in the steps, files and acceptance criteria here."));
  const worker = el("select");
  for (const [id, name, cli, model] of WORKERS) worker.append(new Option(name + " · " + model, id));
  if (j?.worker) worker.value = j.worker;
  const check = el("textarea", j?.check_cmd || "");
  bodies.Plan.append(
    field("Implementation worker", worker, "plan-worker"),
    field("Independent check", check, "plan-check")
  );
  const execute = btn("Approve plan and start worker", "btn-execute");
  const verify = btn("Run check", "btn-verify");
  markDisabled(execute, j?.phase !== "Plan ready" || !j?.spec || gateMissing(j));
  markDisabled(verify, !j?.answer);
  bodies.Plan.append(execute, verify);
  if (j) bodies.Plan.append(line("Verification", j.authority ? "Pinned LiH authority · " + j.pin : "Independent project check", "plan-verification"));
  if (j?.plan_file) bodies.Plan.append(line("Planning file", j.plan_file, "plan-file"));
  if (j?.task_file) bodies.Plan.append(line("Readable task record", j.task_file, "task-file"));
  if (j?.gate) bodies.Plan.append(line("LiH verdict", j.gate.phase, "plan-lih"));

  panels.append(bodies.Workflow, bodies.Activity, bodies.Conversation, bodies.Plan);

  const setupCard = card("Project setup", "setup");
  const setupIds = {
    Orchestrator: "setup-orch", Task: "setup-task", "Plan and file scope": "setup-scope",
    "Worker approval": "setup-approval", "Independent check": "setup-check",
    "LiH verification": "setup-lih", "Planner prerequisite": "setup-prereq"
  };
  const rows = [
    ["Orchestrator", j ? j.laneName : "Choose a model"],
    ["Task", j ? "Submitted" : "Describe the outcome"],
    ["Plan and file scope", j?.phase === "Planning" ? "Being prepared" : spec ? spec.steps.length + " steps · " + spec.files.length + " editable files" : "Awaiting plan"],
    ["Worker approval", j?.approval ? "Approved · " + j.approval.worker : j?.phase === "Plan ready" && spec ? "Ready for your review" : "Pending"],
    ["Independent check", !spec ? "Awaiting plan" : j?.phase === "Checking" ? "Running" : j?.phase === "Check passed" || j?.phase === "Check failed" ? j.phase : j?.check_cmd ? "Command available for review" : "No command specified"],
    ["LiH verification", projectGate(j)]
  ];
  if (spec?.setup) for (const item of spec.setup) rows.push(["Planner prerequisite", item]);
  const list = el("ul", null, "setup-list");
  for (const [k, v] of rows) {
    const li = el("li");
    const id = setupIds[k] || "setup";
    li.append(hot(el("strong", k), id), el("span", v));
    if (HELP[id]) li.append(el("small", firstSentence(HELP[id].meaning), "hint"));
    list.append(li);
  }
  setupCard.append(list);
  const prepare = btn("Prepare verification with orchestrator", "btn-prepare");
  prepare.hidden = !j?.spec || !!j.approval || !!j.authority;
  setupCard.append(prepare);
  const proposed = el("details");
  proposed.open = !!(j?.gate_draft && !j.authority);
  proposed.hidden = !j?.gate_draft || !!j.authority;
  proposed.append(hot(el("summary", "Review proposed verification"), "proposed"));
  if (j?.gate_draft) {
    proposed.append(
      line("Automated checks", JSON.stringify(j.gate_draft.checks, null, 2), "proposed-checks"),
      line("Review in the running project", j.gate_draft.manual.join("\n"), "proposed-manual"),
      line("Sealed folder", j.gate_draft.authority, "proposed-folder"),
      line("Manifest SHA-256", j.gate_draft.pin, "proposed-pin"),
      btn("Review and attach gate", "btn-attach")
    );
  }
  setupCard.append(proposed);
  const gateForm = el("details");
  gateForm.hidden = !j || !!j.authority || !!j.approval;
  gateForm.append(hot(el("summary", "Attach a sealed verification gate"), "gate-form"));
  gateForm.append(el("p", "Choose the sealed contract prepared for this editable folder. The digest is the SHA-256 you approved when reviewing that contract."));
  const auth = el("input"); auth.value = "";
  const pin = el("input"); pin.value = "";
  gateForm.append(field("Sealed authority folder", auth, "gate-form"), field("Approved manifest SHA-256", pin, "gate-form"), btn("Attach verified authority", "btn-bind"));
  setupCard.append(gateForm, btn("Ask the orchestrator about setup", "btn-ask"));

  const layout = el("div", null, "task-layout project-layout");
  layout.append(panels, setupCard);
  view.append(header, layout);
}

function renderEnforcer(view) {
  const j = state.job;
  const live = card("Current project gate", "live-gate");
  live.append(el("p", j?.project || "No project selected", "meta"));
  if (j) {
    const task = el("details");
    task.open = true;
    task.append(el("summary", "Task description"), el("p", j.task));
    live.append(task);
  }
  live.append(hot(el("h3", projectGate(j)), "live-gate"));
  const noPin = j && (!j.authority || !j.pin);
  live.append(el("p", !j ? "Open Project to set up a task." : noPin && !j.approval
    ? "To enable sealed verification, open Project setup and attach the authority folder with its approved manifest digest."
    : noPin ? "For a sealed verdict, start a task with ehar --project <folder> --authority <sealed-folder> --pin <manifest-SHA256>."
    : "Pinned authority · " + j.authority));
  live.append(el("p", [j?.phase, j ? nextAction(j) : "", j?.events.at(-1)?.message || j?.error || ""].filter(Boolean).join(" · ")));
  live.append(el("p", liveLine(j), "meta"));
  const open = btn(j?.phase === "Plan ready" ? "Review plan and start worker in Project" : "Open project activity and controls", "tab-project", {go: "Project"});
  live.append(open, btn("Open project terminal", "btn-terminal"));
  const deps = card("Gate dependencies", "gate-deps");
  const rules = j?.rules || [];
  if (!rules.length) deps.append(el("p", "Rule dependencies appear when a verification proposal is prepared or an authority is attached."));
  else {
    const flow = el("div", null, "flow");
    for (const r of rules) {
      const tone = r.status === "PASS" ? "done" : r.status === "Awaiting evidence" ? "" : "blocked";
      const b = el("button", null, "flow-node " + tone);
      b.type = "button";
      b.dataset.h = "gate-" + r.id;
      b.classList.add("hot");
      b.append(el("strong", r.id), el("span", r.status));
      flow.append(b);
    }
    const failed = rules.find(r => r.status !== "PASS" && r.status !== "Awaiting evidence") || rules[0];
    const inspector = hot(el("div", null, "flow-inspector"), "gate-" + failed.id);
    add(deps, flow, inspector);
    inspector.append(
      el("strong", failed.id + " · " + failed.status),
      el("p", failed.statement + (failed.reason ? " · " + failed.reason : "") + " · Observer " + failed.observer)
    );
  }
  view.append(live, deps);
  const saved = el("details", null, "card");
  saved.open = state.evidenceOpen;
  saved.append(hot(el("summary", "Inspect recorded evidence · " + state.evidenceRun), "recorded"));
  if (state.evidenceOpen) saved.append(recordedEvidence());
  saved.addEventListener("toggle", () => { state.evidenceOpen = saved.open; if (saved.open && saved.childNodes.length < 3) saved.append(recordedEvidence()); });
  view.append(saved);
}

function recordedEvidence() {
  const box = el("div");
  const run = el("select");
  run.append(new Option("intact", "intact"), new Option("false-green", "false-green"));
  run.value = state.evidenceRun;
  run.dataset.h = "evidence-run";
  run.id = "recorded-run";
  box.append(field("Evidence run", run, "recorded"));
  const blocked = state.evidenceRun === "false-green";
  const lih = card("LiH verification", "lih-track");
  lih.append(track(["BUILDING", "VERIFY_PENDING", "RECEIPT_PENDING", "DONE", "BLOCKED", "ERROR"], blocked ? "BLOCKED" : "DONE"));
  lih.append(table(["Last event", "Actor", "Transition"], [[
    blocked ? "verification.blocked" : "receipt.recorded",
    blocked ? "Gate worker" : "Receipt worker",
    blocked ? "VERIFY_PENDING → BLOCKED" : "RECEIPT_PENDING → DONE"
  ]]));
  lih.append(table(["Job", "Attempts", "Status", "Evidence"], [
    ["verify", "1", "done", blocked ? "Gate decision" : "Gate decision"],
    ["receipt", "1", blocked ? "—" : "done", blocked ? "Unavailable" : "Receipt"]
  ]));
  if (blocked) lih.append(el("p", "No receipt recorded."));
  else lih.append(el("p", "One receipt recorded for the intact candidate. The 2026-12-05 demo receipt id starts 125d3346bee81259.", "meta"));
  const guards = el("details");
  guards.append(hot(el("summary", "Transition guards and permitted actors"), "last-event"));
  guards.append(table(["From", "Event", "Actor / guard", "Next job"], [
    ["BUILDING", "implementation.finished", "Agent · bound completion", "verify"],
    ["VERIFY_PENDING", "verification.passed", "Gate worker · bound gate result", "receipt"],
    ["VERIFY_PENDING", "verification.blocked", "Gate worker · bound gate result", "None"],
    ["RECEIPT_PENDING", "receipt.recorded", "Receipt worker · verified decision", "None"]
  ]));
  lih.append(guards, el("p", "Teaching snapshot of the cockpit tables. Job ids in the real demo differ. The false-green verify job from the 2026-12-05 measurement starts 05d7d1b89fd149c2.", "meta"));
  const life = card("eh job life", "job-life");
  life.append(track(["ENDED", "READING", "READ", "STAMPED", "MERGED", "CLOSED"], "ENDED", "job-life"));
  life.append(el("p", "ENDED · the build and the project runner do not emit advance, so this track stays here."));
  life.append(table(["Transition", "Guard", ""], [
    ["ENDED → READING", "Existing evidence file", "Draft"],
    ["READING → READ", "Previous phase reached", "Draft"],
    ["STAMPED → MERGED", "Green main", "Draft"],
    ["MERGED → CLOSED", "Green main", "Draft"]
  ]));
  const teethCard = card("Teeth programs · live sidecar", "teeth");
  teethCard.append(table(["Rule", "Program", "Check without a supplied file", ""], [
    ["claim-has-file", "eh.teeth.file_named", "fail", "Draft"],
    ["red-main-stops", "(empty)", "gap", "Draft"],
    ["agent-cannot-pass", "(empty)", "gap", "Draft"]
  ], ["tooth-file", "tooth-red", "tooth-agent"]));
  teethCard.append(el("p", "fail means the program ran and returned false. gap means the cell names nothing the judge can call."));
  box.append(lih, life, teethCard);
  return box;
}

function track(states, current, id) {
  return add(el("div", null, "track"), ...states.map(s => hot(el(current === s ? "strong" : "span", s), id || "lih-track")));
}
function table(headers, rows, rowIds) {
  const t = el("table");
  t.append(add(el("thead"), add(el("tr"), ...headers.map(h => el("th", h)))));
  const b = el("tbody");
  rows.forEach((row, i) => {
    const tr = add(el("tr"), ...row.map(v => el("td", v)));
    if (rowIds && rowIds[i]) hot(tr, rowIds[i]);
    b.append(tr);
  });
  return add(t, b);
}

function renderLogic(view) {
  const picker = el("select");
  picker.append(new Option("Portable direct-chat isolation", "chat"), new Option("tasks-core", "tasks-core"));
  picker.value = state.feature;
  picker.dataset.feature = "1";
  view.append(field("Feature or contract", picker, "feature-picker"));
  if (state.feature !== "chat") {
    const b = card("Tasks · taskboard design preview", "taskboard");
    b.append(el("p", "Sealed map · teaching pin", "meta"), el("p", "Derived scope · src/tasks/**"), el("p", "Unverified · no observation was collected for this map in the selected chat run."));
    b.append(table(["Feature", "owner-read"], [["tasks-core", "Unverified"]]));
    b.append(btn("Draft feature", "draft-law", {go: "Configuration"}), btn("Draft map law", "draft-law", {go: "Configuration"}));
    view.append(b);
    return;
  }
  const rules = chain();
  const left = card("Portable direct-chat isolation · recorded obligations", "obligations");
  left.append(el("p", "Picture of the verdict rule on the " + state.evidenceRun + " demo. The cockpit lists all 13 chat rules. This chain is the part that explains FAIL and BLOCKED. Also on the real page: TEST-RED-PROOF, CHAT-PERSISTENCE, FLOW-REVIEW, FLOW-REVISION."));
  const search = el("input");
  search.type = "search";
  search.placeholder = "Search obligations";
  left.append(field("Search obligations", search, "logic-search"));
  const list = el("div");
  left.append(list);
  const right = card("Rule evidence", "rule-detail");
  right.id = "rule-detail";
  function fill() {
    const q = search.value.toLowerCase();
    const shown = rules.filter(r => (r.id + " " + r.statement).toLowerCase().includes(q))
      .slice().sort((a, b) => Number(verdictOf(b) !== "PASS") - Number(verdictOf(a) !== "PASS"));
    const t = el("table");
    t.append(add(el("thead"), add(el("tr"), ...["Law", "Verdict", "Observer"].map(h => el("th", h)))));
    const body = el("tbody");
    for (const r of shown) {
      const b = btn(r.id, "law-" + r.id, {rule: r.id});
      if (r.id === state.rule) b.classList.add("on");
      const tr = el("tr");
      const verdict = verdictOf(r);
      tr.append(el("td"), el("td", verdict, verdict === "PASS" ? "good" : verdict === "BLOCKED" ? "hold" : "bad"), el("td", r.observer));
      tr.children[0].append(b);
      body.append(tr);
    }
    t.append(body);
    list.replaceChildren(t);
    const r = rules.find(x => x.id === state.rule) || shown[0];
    if (!r) return;
    state.rule = r.id;
    right.replaceChildren(hot(el("h2", r.id), "rule-detail"), hot(el("p", r.statement), "law-" + r.id),
      hot(el("strong", verdictOf(r) + " · " + r.reason, verdictOf(r) === "PASS" ? "good" : "bad"), "verdict"),
      el("p", "Own status · " + r.status),
      el("p", "Prerequisites · " + (r.requires.join(", ") || "None")),
      el("p", "Blocked by · " + (r.blocked_by.join(", ") || "None")),
      el("p", "Observer " + r.observer + " · data.lih.check(binding)"),
      btn("Draft law", "draft-law", {go: "Configuration"}),
      btn("Draft observer binding", "draft-observer", {go: "Configuration"}));
  }
  search.addEventListener("input", fill);
  fill();
  const cols = el("div", null, "columns");
  cols.append(left, right);
  view.append(cols);
}

function renderConfig(view) {
  const a = card("Live configuration · authority drafts", "config-page");
  const policy = el("input");
  policy.type = "checkbox";
  a.append(field("Automatically seal validated tightenings on save", policy, "auto-seal"));
  a.append(el("p", "Saved drafts for this evidence run appear here after Refresh. Hermes proposals wait for a person even when this box is on."));
  const chips = el("div", null, "chips");
  for (const [id, label] of [["tighten", "Add TEST-GREEN"], ["weaken", "Remove CHAT-FOREIGN"], ["teeth", "Teeth program"], ["transition", "Skip to MERGED"]]) {
    const b = btn(label, "preview-" + (id === "tighten" ? "tighten" : id === "weaken" ? "weaken" : id), {config: id});
    if (state.configMode === id) b.setAttribute("aria-current", "true");
    chips.append(b);
  }
  a.append(el("p", "Examples on this picture. Each one is a different preview."), chips);
  const mode = state.configMode;
  const kind = el("select");
  for (const name of ["law", "observer", "feature", "map-law", "transition", "teeth"]) kind.append(new Option(name, name));
  kind.value = mode === "teeth" ? "teeth" : mode === "transition" ? "transition" : "law";
  const item = el("select");
  item.append(new Option(mode === "teeth" ? "red-main-stops" : mode === "transition" ? "ENDED" : mode === "weaken" ? "CHAT-NO-DISCLOSURE" : "CHAT-OWNER"));
  a.append(field("Item type", kind, "item-type"), field("Item", item, "config-item"), hot(el("p", "Current editing pin · " + PIN, "meta"), "editing-pin"));
  const cols = el("div", null, "columns");
  const before = card("Sealed / base version", "config-base");
  const after = card("Proposed version", "config-proposed");
  if (mode === "teeth") {
    before.append(el("pre", "id: red-main-stops\nrule: A red main line never reaches MERGED or CLOSED.\nprogram: \"\""));
    after.append(el("pre", "id: red-main-stops\nrule: A red main line never reaches MERGED or CLOSED.\nprogram: eh.teeth.unknown"));
  } else if (mode === "transition") {
    before.append(el("pre", "from: ENDED\nto: READING"));
    after.append(el("pre", "from: ENDED\nto: MERGED"));
  } else if (mode === "weaken") {
    before.append(el("pre", "id: CHAT-NO-DISCLOSURE\nrequires:\n  - CHAT-FOREIGN\n  - CHAT-MISSING"));
    after.append(el("pre", "id: CHAT-NO-DISCLOSURE\nrequires:\n  - CHAT-MISSING"));
  } else {
    before.append(el("pre", "id: CHAT-OWNER\nrequires:\n  - EVIDENCE-SUBJECT"));
    after.append(el("pre", "id: CHAT-OWNER\nrequires:\n  - EVIDENCE-SUBJECT\n  - TEST-GREEN"));
  }
  cols.append(before, after);
  a.append(cols, btn("Save draft", "save-draft"), btn("Preview saved draft", "preview-" + (mode === "tighten" ? "tighten" : mode)));
  a.append(previewCard(mode));
  a.append(hot(el("h3", "Recorded decisions"), "decisions"), el("p", "Teaching rows, so the two outcomes are visible together. A live cockpit lists the reviews you actually recorded.", "meta"), table(["Draft", "Base", "Decision", "Version"], [
    ["CHAT-OWNER", PIN.slice(0, 12), "Sealed tightening", "cd".repeat(6)],
    ["CHAT-NO-DISCLOSURE", PIN.slice(0, 12), "Human review required", PIN.slice(0, 12)]
  ]));
  view.append(a);
}

function previewCard(mode) {
  const texts = {
    tighten: ["Eligible tightening", "Only prerequisites were added to the same mandatory law.",
      "Affected obligations: CHAT-OWNER, CHAT-PERSISTENCE, CHAT-PORTABLE.",
      "intact · Allow · next receipt\nfalse-green · Block · next hold",
      "The button in the cockpit reads Seal reviewed tightening."],
    weaken: ["Human review required", "Weakening: an existing mandatory prerequisite is removed.",
      "CHAT-FOREIGN is no longer required by CHAT-NO-DISCLOSURE. The other fields match.",
      "No jobs table is needed to see the hold. The pin does not change.",
      "The button in the cockpit reads Record review hold."],
    teeth: ["Human review required", "Missing or unresolved teeth program.",
      "Program eh.teeth.unknown · status gap. The preview does not import that module.",
      "Clearing a program that had a name would say: Weakening: the enforcing program was removed.",
      "The button in the cockpit reads Record review hold."],
    transition: ["Human review required", "Changed transition grants a different next-phase right.",
      "green · base walks toward CLOSED · proposal can enter MERGED on the first advance.",
      "red main · MERGED and CLOSED stay refused.\nmissing file · the READING file check is skipped because the next phase is no longer READING.",
      "The button in the cockpit reads Record review hold."]
  };
  const [title, reason, a, b, c] = texts[mode];
  const box = card(title, "preview-" + (mode === "tighten" ? "tighten" : mode));
  box.append(el("p", reason), el("p", "Preview against the editing pin, evidence run " + state.evidenceRun + ".", "meta"), el("p", a), el("pre", b), el("p", c));
  return box;
}

function renderTasks(view) {
  const form = card("Start a task", "task-form");
  const lane = el("select");
  for (const [id, name, cli, model] of LANES) lane.append(new Option(name + " · " + model, id));
  const mode = el("select");
  mode.append(new Option("Draft a configuration change", "draft"), new Option("Build and verify an example", "build"));
  mode.value = "build";
  const task = el("textarea", "Restore the Python chat service’s owner check to match the Node implementation.");
  form.append(
    field("Orchestrator", lane, "orchestrator"),
    field("Task type", mode, "task-type"),
    field("Implementation worker", workerSelect(), "plan-worker"),
    field("What should the orchestrator do?", task, "message"),
    btn("Build and verify copy", "task-build")
  );
  form.append(el("p", "Build uses the selected evidence run (" + state.evidenceRun + ") and a copy of that example. Project is the live folder instead."));
  const results = card("Task results", "task-results");
  results.append(el("p", "Submitted plans, drafts and gate results appear here."));
  results.append(el("h3", "Try the chat repair"), el("p", "A sample chat service fails its ownership check. Review the proposed task, pick a worker and watch the gate verify its fix."), btn("Set up example task", "task-results"));
  const layout = el("div", null, "task-layout");
  layout.append(form, results);
  view.append(layout);
}
function workerSelect() {
  const worker = el("select");
  for (const [id, name, cli, model] of WORKERS) worker.append(new Option(name + " · " + model, id));
  return worker;
}

function renderMap(view) {
  const c = card("Contract map", "contract-map");
  c.append(el("p", "The cockpit embeds the LiH report here. This picture draws the prerequisite arrows for the " + state.evidenceRun + " teaching chain."));
  const flow = el("div", null, "flow");
  for (const r of chain()) {
    const v = verdictOf(r);
    const b = el("button", null, "flow-node " + (v === "PASS" ? "done" : "blocked"));
    b.type = "button";
    b.dataset.h = "law-" + r.id;
    b.dataset.rule = r.id;
    b.classList.add("hot");
    b.append(el("strong", r.id), el("span", v));
    flow.append(b);
  }
  const r = chain().find(x => x.id === state.rule) || chain()[0];
  const inspector = el("div", null, "flow-inspector");
  c.append(flow, inspector);
  inspector.append(
    hot(el("strong", r.id + " · " + verdictOf(r)), "law-" + r.id),
    el("p", r.statement),
    el("small", r.requires.length ? "Requires " + r.requires.join(" + ") : "No prerequisites")
  );
  view.append(c);
}

function renderMcp(view) {
  const c = card("Agent interface · call and run_pipeline", "mcp-page");
  c.append(hot(el("h3", "Routes"), "mcp-routes"));
  c.append(table(["Route", "Seal", "Execution"], [
    ["chat.read", "Sealed", "Local fixture process"],
    ["draft.route", "Draft", "Local fixture process"],
    ["contract.context", "Sealed", "contract · active build"],
    ["candidate.sources", "Sealed", "lean-ctx · active build"],
    ["project.plan", "Sealed", "project-plan · active build"]
  ], ["mcp-chat-read", "mcp-draft-route", "mcp-contract", "mcp-sources", "mcp-plan"]));
  c.append(hot(el("h3", "Pipelines"), "mcp-pipelines"));
  c.append(table(["Pipeline", "Seal", "Source"], [
    ["chat.pipeline", "Sealed", "Configured fixture result"],
    ["build.context", "Sealed", "contract.context → candidate.sources"]
  ], ["mcp-chat-pipe", "mcp-build"]));
  const intent = el("input");
  intent.value = "chat.read";
  intent.setAttribute("value", "chat.read");
  const steps = el("input");
  steps.value = "read,gate";
  steps.setAttribute("value", "read,gate");
  c.append(field("Intent or pipeline ID", intent, "mcp-intent"), btn("Call", "mcp-call"), btn("Run pipeline", "mcp-run"), field("Chain steps", steps, "mcp-steps"), btn("Request chain", "mcp-chain"));
  c.append(hot(el("h3", "Requests, misses and draft chains"), "mcp-log"), hot(el("pre", "No probe recorded in this picture.\nA third identical chain request becomes a draft. Running the draft id is refused."), "mcp-log"));
  view.append(c);
}

function renderMemory(view) {
  const a = card("Startup injection", "mem-page");
  const decay = el("p");
  decay.append(hot(el("span", "Decay"), "mem-decay"), document.createTextNode(" · "));
  [["instruction never", "mem-instruction"], ["decision slow", "mem-decision"], ["lesson slow", "mem-lesson"], ["state hours", "mem-state"]].forEach((pair, index) => {
    decay.append(hot(el("span", pair[0]), pair[1]));
    if (index < 3) decay.append(document.createTextNode(" · "));
  });
  a.append(decay, note("mem-decay"));
  const lines = el("textarea", "phase BUILDING\njob verify\nauthority pinned\ncandidate chat\ngate required");
  const budget = el("input");
  budget.value = "2800";
  budget.setAttribute("value", "2800");
  a.append(field("Startup text", lines, "mem-text"), field("Character budget · five physical lines", budget, "mem-budget"));
  a.append(hot(el("h3", "Last accepted startup injection"), "mem-last"), hot(el("pre", lines.value), "mem-last"));
  const b = card("Handoff packet", "mem-handoff");
  const handoff = {phase: "mem-phase", obligations: "mem-obligations", evidence_path: "mem-evidence", next_job: "mem-next", digest: "mem-digest"};
  for (const k of ["phase", "obligations", "evidence_path", "next_job", "digest"]) {
    const n = el("input");
    n.value = k === "phase" ? "READING" : k === "obligations" ? "verify" : k === "next_job" ? "verify" : k === "digest" ? "abc" : "";
    n.setAttribute("value", n.value);
    b.append(field(k, n, handoff[k]));
  }
  view.append(a, b, btn("Check injection and handoff", "mem-check"));
  view.append(hot(el("p", "The sample handoff is missing evidence_path, so the cockpit would say Held · missing evidence_path. Filling that field lets it start. Six physical lines would refuse the whole injection.", "bad"), "mem-result"));
}

function renderDecision(view) {
  const a = card("Consultant", "dec-page");
  const cat = el("select");
  for (const name of ["stuck", "off-table", "handover", "memory", "mcp-miss", "rego-unknown", "completion", "session", "split"]) cat.append(new Option(name, name));
  cat.value = "stuck";
  a.append(field("Active catalog", cat, "dec-catalog"));
  const options = table(["Option", "Enforce"], [["wait", "No"], ["schedule", "Yes"], ["draft-stop", "Yes"], ["continue", "No"]], ["dec-wait", "dec-schedule", "dec-draftstop", "dec-continue"]);
  hot(options, "dec-options");
  a.append(options, note("dec-options"));
  const situation = el("textarea", "The check failed and the recovery catalog matched no row.");
  a.append(field("Situation", situation, "dec-situation"));
  for (const [k, id] of [["prior", "dec-prior"], ["margin", "dec-margin"], ["threshold", "dec-threshold"]]) a.append(field(k, el("input"), id));
  a.append(btn("Consult with no scores", "dec-consult"), btn("Run frozen CPU readout", "dec-cpu"));
  a.append(hot(el("h3", "draft-stop"), "dec-result"), hot(el("p", "A stuck catalog with matched false returns draft-stop without asking the CPU model. Shared hold is the other quiet result: the consultant abstained. Neither result is a gate PASS."), "dec-result"));
  view.append(a);
}

function renderHelpPage(view) {
  const intro = card("Start here", "help-page");
  intro.append(el("p", "Select intact or false-green at the top. Open Enforcer to see the last job and the next permitted action. Open Logic or Contract map to trace a blocking rule to its evidence."));
  const cli = card("Use Hermes alongside the cockpit", "help-cli");
  cli.append(el("p", "Run ehar chat in a shell to open the project’s Hermes draft assistant."), el("pre", "ehar chat"),
    el("p", "For example, ask Hermes: In false-green, draft a change that adds TEST-GREEN as a prerequisite to CHAT-OWNER. Preview its impact."));
  view.append(intro, cli);
}

function renderScreen() {
  const view = document.getElementById("view");
  view.replaceChildren();
  const screen = state.screen;
  if (screen === "Project") renderProject(view);
  else if (screen === "Enforcer") renderEnforcer(view);
  else if (screen === "Logic") renderLogic(view);
  else if (screen === "Configuration") renderConfig(view);
  else if (screen === "Tasks") renderTasks(view);
  else if (screen === "Contract map") renderMap(view);
  else if (screen === "MCP") renderMcp(view);
  else if (screen === "Memory") renderMemory(view);
  else if (screen === "Decision") renderDecision(view);
  else renderHelpPage(view);
}

function isVisible(node) {
  for (let parent = node; parent && parent !== document.body; parent = parent.parentElement) {
    if (parent.hidden) return false;
    if (parent.tagName === "DETAILS" && !parent.open && !node.closest("summary")) return false;
  }
  return true;
}
function presence(id) {
  const nodes = [...document.querySelectorAll("[data-h]")].filter(node => node.dataset.h === id);
  if (!nodes.length) return "absent";
  return nodes.some(isVisible) ? "visible" : "hidden";
}
function paintHelp() {
  const preferred = (ON_SCREEN[state.screen] || []).concat(CHROME);
  const seen = new Set();
  const ids = [];
  for (const id of preferred) if (HELP[id] && !seen.has(id)) { ids.push(id); seen.add(id); }
  for (const node of document.querySelectorAll("#view [data-h], #tabs [data-h], header.cock [data-h], #summary [data-h], #guide [data-h]")) {
    const id = node.dataset.h;
    if (HELP[id] && !seen.has(id)) { ids.push(id); seen.add(id); }
  }
  const aside = document.getElementById("help");
  aside.replaceChildren(el("h2", state.screen), el("p", PAGE_LEAD[state.screen] || ""));
  for (const id of ids) {
    const item = HELP[id];
    const block = el("article", null, "help-block" + (id === state.help ? " on" : ""));
    block.id = "help-" + id;
    block.append(el("h3", item.title));
    const where = presence(id);
    const prefix = where === "absent" ? "Not on the page in this phase. " : where === "hidden" ? "Not shown in this phase. " : "";
    block.append(el("p", prefix + item.meaning));
    if (item.changes) block.append(el("p", item.changes));
    const disabled = [...document.querySelectorAll("[data-disabled='1']")].some(node => node.dataset.h === id && isVisible(node));
    if (disabled) block.append(el("p", "The cockpit disables this control in the phase now on screen. You can still read what it is for.", "hold"));
    aside.append(block);
  }
  const block = document.getElementById("help-" + state.help);
  if (block) {
    const top = block.getBoundingClientRect().top - aside.getBoundingClientRect().top + aside.scrollTop;
    aside.scrollTop = Math.max(0, top - 8);
  }
}

function markOn() {
  document.querySelectorAll(".hot.on").forEach(n => n.classList.remove("on"));
  const safe = CSS.escape(state.help);
  document.querySelectorAll('[data-h="' + safe + '"]').forEach(n => n.classList.add("on"));
}

function render() {
  try {
    renderBar();
    renderChrome();
    renderScreen();
    paintHelp();
    markOn();
  } catch (error) {
    const view = document.getElementById("view");
    view.replaceChildren(el("pre", String(error && error.stack || error)));
  }
}

function applyStep() {
  const story = STORIES.find(s => s.id === state.story);
  const step = story.steps[state.step] || story.steps[0];
  state.screen = step.screen;
  if (step.panel) state.panel = step.panel;
  state.help = step.help;
  state.job = step.job || null;
  state.evidenceOpen = !!step.evidenceOpen;
  if (step.evidenceRun) state.evidenceRun = step.evidenceRun;
  if (step.configMode) state.configMode = step.configMode;
  if (step.rule) state.rule = step.rule;
  if (step.feature) state.feature = step.feature;
  render();
}

document.body.addEventListener("click", event => {
  const node = event.target.closest("[data-story], [data-step], [data-go], [data-panel], [data-config], [data-rule], [data-h], [data-flow]");
  if (!node) return;
  if (node.dataset.story) {
    state.story = node.dataset.story;
    state.step = 0;
    applyStep();
    return;
  }
  if (node.dataset.step) {
    state.step = Number(node.dataset.step);
    applyStep();
    return;
  }
  const previous = state.screen;
  let structural = false;
  if (node.dataset.go && node.dataset.go !== "tool") {
    state.screen = node.dataset.go;
    structural = true;
  }
  if (node.dataset.panel) { state.panel = node.dataset.panel; structural = true; }
  if (node.dataset.config) { state.configMode = node.dataset.config; structural = true; }
  if (node.dataset.rule) { state.rule = node.dataset.rule; structural = true; }
  if (node.dataset.flow) { state.flow = node.dataset.flow; structural = true; }
  if (node.dataset.h) state.help = node.dataset.h;
  if (state.screen !== previous) state.help = FIRST[state.screen] || state.help;
  if (structural || node.dataset.rule) render();
  else { paintHelp(); markOn(); }
});

document.body.addEventListener("change", event => {
  const node = event.target;
  if (node.id === "evidence-run" || node.id === "recorded-run") {
    state.evidenceRun = node.value;
    state.help = "evidence-run";
    render();
    return;
  }
  if (node.dataset.go === "tool" && node.value) {
    state.screen = node.value;
    state.help = FIRST[node.value] || "tools";
    render();
    return;
  }
  if (node.dataset.feature) {
    state.feature = node.value;
    state.help = node.value === "chat" ? "feature-picker" : "taskboard";
    render();
  }
});

const params = new URLSearchParams(location.search);
const requested = params.get("story");
const opened = params.get("screen");
if (STORIES.some(s => s.id === requested)) {
  state.story = requested;
  const index = Number(params.get("step") || 0);
  const count = STORIES.find(s => s.id === requested).steps.length;
  state.step = index >= 0 && index < count ? index : 0;
  applyStep();
} else if (opened && FIRST[opened]) {
  state.screen = opened;
  state.help = FIRST[opened];
  if (params.get("evidence") === "open") state.evidenceOpen = true;
  render();
} else applyStep();
