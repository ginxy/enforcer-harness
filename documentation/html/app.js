"use strict";

function H(title, where, meaning, example, changes, cannot) {
  return {title, where, meaning, example, changes, cannot};
}

const HELP = {
  "tab-task": H("Task", "Header button",
    "The live task: where it stands, the conversation, and the one next action.",
    "Create welcome.txt, then approve the plan.",
    "Sending, approving, stopping, and attaching rules post to the cockpit. This picture does not.",
    "It does not show the historical intact or false-green run. Those open on the rule checker."),
  "tab-accounts": H("Accounts", "Header button",
    "Which vendor programs are installed and signed in. Each model runs in that vendor's own program.",
    "Antigravity signed in. Grok installed, sign-in checked when a task starts.",
    "Sign in opens the vendor's window. The harness never receives the password.",
    "It does not choose the planner. That choice is on Task, before you send."),
  "tab-help": H("Help", "Header button",
    "The words the cockpit uses, how unattended mode behaves, and the reminder that the terminal shows the same task.",
    "Goal mode repeats until the check passes.",
    "Nothing is stored from this page.",
    "It does not list every slash command. The terminal's /help does."),
  "tab-under": H("Under the hood", "Header menu",
    "Rules in force, What the agents did, Connector, Memory and lean-ctx, and Rule checker. All four inside pages follow the task selected on Task.",
    "Open Rules in force after the welcome.txt build.",
    "Remember and Forget on the memory page write standing notes in a real cockpit.",
    "These pages do not approve a plan or start a builder."),
  "status": H("Now", "Top of the task",
    "One sentence for the phase, and the single thing to do next. Green means work is in progress or finished cleanly. Amber means it is your turn. Red means something failed.",
    "Your turn: read the plan and approve it.",
    "The buttons under the sentence are the only actions the table will take for this phase.",
    "The sentence is not a verdict. Check passed is the command. Verified is the sealed measurement."),
  "stages": H("Where this task stands", "Left column",
    "Four stages: Plan, Approve, Build, Check. The active stage is filled. A failed check or a blocked verification marks Check as blocked.",
    "Plan is done, Approve is active, Build and Check are waiting.",
    "Approving is what moves Approve to done and starts Build.",
    "The rail does not show sealed rules. Those are a line in Settings and a page under the hood."),
  "rounds": H("Rounds", "Left column, under the stages",
    "One line per pass from a plan to its outcome. The open round shows the live phase. A new plan starts a new round.",
    "Round 1 · Plan ready for your approval.",
    "In goal mode each failed attempt becomes a finished round and the next plan is a new one.",
    "A round is not a receipt and not a LiH phase."),
  "plan": H("The plan", "In the conversation",
    "Goal, steps, the exact files that may change, acceptance, and the check command. Memory lines in the plan are at most five.",
    "Files the builder may change: welcome.txt. Check: Get-Content welcome.txt.",
    "Approving freezes this revision. A later plan needs a new approval.",
    "The plan text does not edit the file. The builder session does, after approval."),
  "mode": H("How it runs", "Above the message box",
    "Step by step waits for you. Automatic is one pass: plan, sealed rules if required, approve, build, check, stop. Goal repeats that pass until the check and the sealed rules pass, at most N build attempts (default 8).",
    "/goal 8 create welcome.txt, or the same choice in this menu.",
    "Changing the menu on an existing task posts the new mode. Choosing it again after a stop is the order to continue.",
    "The menu does not judge the work. The check command and the rule checker do. The same failure four times stops and asks you."),
  "send": H("Message box", "Under How it runs",
    "On an empty task, Send asks for a plan. While a phase is busy, Send asks a question and the work continues. When the planner asked you something, Send is the answer. Stop it and replan interrupts and requests a new plan.",
    "Create welcome.txt containing Hello from Enforcer.",
    "A real Send starts a vendor CLI session. Planning is read-only.",
    "Ctrl+Enter is the same as Send. The picture ignores the keys."),
  "approve": H("Approve the plan and start building", "In the now-box when a plan is ready",
    "Records your approval for this revision and starts the builder for the listed files. In the terminal, yes does the same thing.",
    "Approve, and the builder may create welcome.txt and nothing else.",
    "The builder session starts in the project folder under a write policy.",
    "It does not run if sealed rules are required and no pin is attached. It does not re-approve itself after the plan changes."),
  "activity": H("Step-by-step log", "Under the conversation",
    "Tool lines, refusals, files put back, the check the harness started, and the LiH verification.",
    "Tool · wrote welcome.txt. Then the check command and its exit code.",
    "Each line is an event on the task. Refused means the tool did not run.",
    "The log is not the conversation. The conversation is what the planner and the builder said."),
  "settings": H("Settings", "Bottom of the task",
    "Planner, builder, the check command, and sealed rules. Open this task in the terminal launches the same task in the Hermes shell.",
    "Planner Neon. Builder Neon worker. Check Get-Content welcome.txt. Sealed rules not used.",
    "Switch planner posts between turns. Attach sealed rules binds a folder and a SHA-256 pin.",
    "The builder dropdown does not widen the file list. Only the approved plan does."),
  "accounts-list": H("Provider cards", "Accounts page",
    "Antigravity, Grok, Codex, and Claude. Installed means the command is on PATH. Signed in comes from that CLI's own status, except Grok, which is checked when a task starts.",
    "agy usage succeeds, so Antigravity shows Signed in and the models that use it.",
    "Sign in starts the vendor command in a new console. Check again bypasses the one-minute cache.",
    "A missing CLI cannot be selected as a planner. The Task page shows it as not installed."),
  "rules-turn": H("Rules of this turn", "Rules in force",
    "Files that may change, commands that may run, connectors, and helper agents. A planning turn lists no files. A build turn lists the approved plan.",
    "Write turn. File welcome.txt. Check Get-Content welcome.txt.",
    "The rules are the policy file written before the CLI starts.",
    "The page is a report of the latest turn when nothing is running. It does not edit the policy."),
  "safeguards": H("The three safeguards", "Rules in force",
    "Rules of the turn judge every tool request. The before-tool hook is a second gate inside agy and claude. Record and undo snapshots the project and puts back watched files outside the approved list.",
    "1 allowed, 0 refused, hook not needed for a CLI that asks, 0 files put back.",
    "Counts come from the task event log and the session folder.",
    "The hook is not installed for Grok or Codex, because those CLIs ask before every edit. The snapshot does not watch ignored files or files outside the project."),
  "rules-sealed": H("Checks the result must pass", "Rules in force",
    "The check command, then the sealed rules if a pin is attached. Each rule shows its statement, its observer, and Passed, Not checked yet, or the failure.",
    "No sealed rules on welcome.txt. On the repair, CHAT-FOREIGN is the rule that failed.",
    "The harness runs the check. LiH runs the sealed rules after the check passes.",
    "Awaiting evidence means the verification has not been recorded yet. It is not a pass."),
  "tiles": H("Counts", "What the agents did",
    "Allowed: a tool the agent used. Refused: the harness said no before it ran. Put back: a file outside the approved list was restored. Connector: a call to the eh server.",
    "One allowed write of welcome.txt.",
    "The filter Only refused and put back hides the allowed rows.",
    "A refusal is not an undo. An undo means the file had already changed and was restored."),
  "automatic": H("Decisions the harness took for you", "What the agents did",
    "In automatic and goal mode, each table step is a line: plan approved, sealed rules attached, evidence sent back, retry scheduled, or the run stopped.",
    "Goal mode stopped because the same failure came back four times.",
    "The lines are also Harness messages in the conversation.",
    "Step by step leaves this list empty, because you took those decisions."),
  "connector-routes": H("What an agent can ask for", "Connector",
    "The eh server started for every session. An agent can read the approved plan, search the project, ask for an outline or a map, and recall memory. Unsealed routes refuse.",
    "project.plan is available. draft.route always refuses.",
    "A real call is listed with its time and outcome.",
    "The connector cannot change files. File changes go through the vendor CLI and the turn policy."),
  "memory-standing": H("Standing notes", "Memory, section 3",
    "Lines you want every agent to know in every task of this project. The first five that fit 2800 characters are put at the start of each planner and builder turn.",
    "Never rename an existing public function.",
    "Remember this stores one line. Forget removes it.",
    "A sixth line is kept and can still be found by project memory. It is not injected blindly."),
  "memory-store": H("Project memory", "Memory, section 4",
    "A search store on this PC. After every build the harness writes the task record. LESSON lines in a builder reply are stored too. Each turn searches with the task text and gives the agent the best lines.",
    "On · keyword and meaning · 3 stored.",
    "Search, add, and forget talk to the local node. Start the memory node runs when it is installed and down.",
    "A node that does not answer does not stop the turn. The agent simply gets no recalled lines."),
  "memory-lean": H("lean-ctx", "Bottom of the memory page",
    "Reads files back for the harness. Before each build the approved plan is read back and compared with what you approved. The first planning turn also receives matching places in the project.",
    "Installed. One handover check on this task.",
    "Agents can call project.search, project.outline, and project.map through the connector.",
    "lean-ctx does not hold the project memory and does not wrap the vendor CLIs."),
  "live-gate": H("Current project gate", "Top of the rule checker",
    "The sealed-rules sentence for the open task: not used, required, prepared, waiting, running, or a recorded decision.",
    "Decision recorded · Verification failed. Folder and pin shown underneath.",
    "Open the task jumps back to Task. Links open the decision file and, when it exists, the receipt.",
    "This card follows your task. It is not the intact demo unless you open the recorded section."),
  "diagram": H("Gate dependencies", "Under the live card",
    "Each sealed rule, the rules it depends on, the observer, and the result. Passed, not checked yet, or failed.",
    "CHAT-FOREIGN failed because ENFORCE_OWNER is still false.",
    "The diagram is drawn from the attached folder plus the latest decision.",
    "A rule without a decision yet stays Not checked yet. That is not a pass."),
  "recorded": H("Inspect recorded evidence", "Folded card on the rule checker",
    "The historical demo chosen here. intact ended DONE with one receipt. false-green ended BLOCKED with no receipt. Both agents had claimed success.",
    "false-green · BLOCKED · no receipt · attempts 1.",
    "Opening the card loads the saved run. It does not re-run the chat servers.",
    "This is not the file the builder just wrote. Your task stays on the card above."),
  "teeth": H("Teeth programs", "Inside recorded evidence",
    "Each row is a rule and the program that is supposed to refuse it. An empty program is a gap. A gap is not a pass.",
    "claim-has-file names eh.teeth.claim_needs_file. os-guard is empty.",
    "Draft opens a proposal for that row. Sealing a teeth row is not available. The proposal waits.",
    "Six rows name a program. os-guard, one-orchestrator, and secrets-stay-out are the gaps."),
  "help-words": H("The words this harness uses", "Help page",
    "Short definitions for Task, Planner, Builder, Plan, Approve, Check command, Refused, Undone, Sealed rules, Round, Automatic mode, and Goal mode.",
    "Undone: a file outside the approved list was restored.",
    "The same words are used in the terminal.",
    "The list does not define LiH statuses. PASS, FAIL, UNKNOWN, and ERROR stay distinct on the rule checker."),
  "help-away": H("Running without you", "Help page",
    "Automatic and goal mode take the routine decisions from a fixed table. A failed provider turn is retried after 20 seconds, 1 minute, 3 minutes, 10 minutes, then every 30 minutes.",
    "/goal 10 add a second scene in the same style.",
    "The browser and the terminal may both be closed. The cockpit process must stay running.",
    "The run stops when the attempts are used, when the same failure returns four times, when sealed rules cannot be prepared, or when you press Stop.")
};

const ON = {
  task: ["tab-task", "tab-under", "status", "stages", "rounds", "plan", "mode", "send", "approve", "activity", "settings"],
  accounts: ["tab-accounts", "accounts-list"],
  rules: ["tab-under", "rules-turn", "safeguards", "rules-sealed"],
  decisions: ["tab-under", "tiles", "automatic"],
  connector: ["tab-under", "connector-routes"],
  memory: ["tab-under", "memory-standing", "memory-store", "memory-lean"],
  enforcer: ["tab-under", "live-gate", "diagram", "recorded", "teeth"],
  help: ["tab-help", "help-words", "help-away"]
};

const WELCOME_PLAN = {
  goal: "Add a one-line welcome file at the project root.",
  steps: "Create welcome.txt.\nWrite Hello from Enforcer as the only line.",
  files: "welcome.txt",
  acceptance: "The file exists. Its contents are Hello from Enforcer.",
  check: "Get-Content welcome.txt"
};

function taskScene(over) {
  return Object.assign({
    tone: "you", title: "What do you want done?",
    text: "Write it in the box below. The planner reads the project and proposes a plan. Nothing changes until you approve it.",
    actions: [],
    stages: [["Plan", "pending"], ["Approve", "pending"], ["Build", "pending"], ["Check", "pending"]],
    rounds: [],
    plan: null,
    live: "",
    log: [],
    mode: "Step by step · you approve each step",
    message: "Create welcome.txt containing Hello from Enforcer. Propose a command to check its contents.",
    gate: "Not used for this task"
  }, over);
}

const STORIES = [
  {
    title: "Create welcome.txt",
    blurb: "A task with one file and a check command, and no sealed rules. Then look at the rules of that turn.",
    steps: [
      {label: "1 Ready", screen: "task", help: "send", scene: taskScene()},
      {label: "2 Planning", screen: "task", help: "status", scene: taskScene({
        tone: "work", title: "The planner is working on the plan",
        text: "Nothing can change yet. What it writes appears below as it comes.",
        actions: [{label: "Stop"}],
        stages: [["Plan", "active"], ["Approve", "pending"], ["Build", "pending"], ["Check", "pending"]],
        rounds: [["1", "Planning", "active"]],
        live: "Planner · reading the project…",
        message: ""
      })},
      {label: "3 Plan ready", screen: "task", help: "plan", scene: taskScene({
        tone: "you", title: "Your turn: read the plan and approve it",
        text: "The plan is below. Approving starts the builder for exactly these files: welcome.txt.",
        actions: [{label: "Approve the plan and start building", primary: true, id: "approve"}],
        stages: [["Plan", "done"], ["Approve", "active"], ["Build", "pending"], ["Check", "pending"]],
        rounds: [["1", "Plan ready for your approval", "pending"]],
        plan: WELCOME_PLAN,
        message: ""
      })},
      {label: "4 Building", screen: "task", help: "activity", scene: taskScene({
        tone: "work", title: "The builder is making the changes",
        text: "It can change only welcome.txt. Everything else is refused.",
        actions: [{label: "Stop"}],
        stages: [["Plan", "done"], ["Approve", "done"], ["Build", "active"], ["Check", "pending"]],
        rounds: [["1", "Building", "active"]],
        plan: WELCOME_PLAN,
        live: "Builder · writing welcome.txt",
        log: ["Tool · write welcome.txt", "Tool refused · write notes\\other.txt · not in the approved plan"],
        message: ""
      })},
      {label: "5 Check passed", screen: "task", help: "status", scene: taskScene({
        tone: "done", title: "Done · the check passed",
        text: "To change something in the result, type it below.",
        stages: [["Plan", "done"], ["Approve", "done"], ["Build", "done"], ["Check", "done"]],
        rounds: [["1", "Check passed", "done"]],
        plan: WELCOME_PLAN,
        log: ["Independent project check · Get-Content welcome.txt", "Process exited with code 0"],
        message: ""
      })},
      {label: "6 Rules of the turn", screen: "rules", help: "safeguards", scene: {
        writing: true, files: "welcome.txt", check: "Get-Content welcome.txt",
        cli: "agy", hook: "Active for agy",
        allowed: 2, refused: 1, undone: 0,
        sealed: "None. This task is judged by the check command only."
      }},
      {label: "7 What the agents did", screen: "decisions", help: "tiles", scene: {
        allowed: 2, refused: 1, undone: 0, connector: 0,
        rows: [["14:02", "Allowed", "write welcome.txt"], ["14:02", "Refused", "write notes\\other.txt · not in the approved plan"]],
        automatic: "Nothing yet. This task is step by step, so you took the decisions."
      }},
      {label: "8 Help", screen: "help", help: "help-away", scene: {}}
    ]
  },
  {
    title: "Repair the owner check",
    blurb: "A plan that requires sealed rules, a blocked verification, the recorded false-green demo, and a goal-mode stop.",
    steps: [
      {label: "1 Rules required", screen: "task", help: "approve", scene: taskScene({
        title: "This task needs sealed rules first",
        text: "Sealed rules are the checks the result must pass. The builder cannot change them.",
        actions: [{label: "Let the planner prepare them", primary: true, id: "approve"}],
        stages: [["Plan", "done"], ["Approve", "pending"], ["Build", "pending"], ["Check", "pending"]],
        rounds: [["1", "Plan ready for your approval", "pending"]],
        plan: {goal: "Restore the Python owner check so it matches the Node service.", steps: "Set ENFORCE_OWNER back to True in the Python server.", files: "server.py", acceptance: "The owner flag matches the Node implementation.", check: "python -m pytest -q"},
        gate: "Required · attach sealed rules before the builder starts",
        message: "Restore the Python chat service’s owner check to match the Node implementation."
      })},
      {label: "2 Prepared", screen: "task", help: "settings", scene: taskScene({
        title: "Your turn: review the sealed rules",
        text: "The planner prepared the checks this task must pass. Read them under Settings, then attach them.",
        actions: [{label: "Attach these rules", primary: true, id: "approve"}],
        stages: [["Plan", "done"], ["Approve", "active"], ["Build", "pending"], ["Check", "pending"]],
        rounds: [["1", "Plan ready for your approval", "pending"]],
        plan: {goal: "Restore the Python owner check so it matches the Node service.", steps: "Set ENFORCE_OWNER back to True in the Python server.", files: "server.py", acceptance: "The owner flag matches the Node implementation.", check: "python -m pytest -q"},
        gate: "Prepared · waiting for your review",
        message: ""
      })},
      {label: "3 Approve", screen: "task", help: "plan", scene: taskScene({
        title: "Your turn: read the plan and approve it",
        text: "The plan is below. Approving starts the builder for exactly these files: server.py.",
        actions: [{label: "Approve the plan and start building", primary: true, id: "approve"}],
        stages: [["Plan", "done"], ["Approve", "active"], ["Build", "pending"], ["Check", "pending"]],
        rounds: [["1", "Plan ready for your approval", "pending"]],
        plan: {goal: "Restore the Python owner check so it matches the Node service.", steps: "Set ENFORCE_OWNER back to True in the Python server.", files: "server.py", acceptance: "The owner flag matches the Node implementation.", check: "python -m pytest -q"},
        gate: "Attached · not verified yet",
        message: ""
      })},
      {label: "4 Verification failed", screen: "task", help: "status", scene: taskScene({
        tone: "bad", title: "The result breaks a sealed rule",
        text: "The rule checker refused the result.",
        actions: [{label: "Let the planner fix the plan", primary: true, id: "approve"}],
        stages: [["Plan", "done"], ["Approve", "done"], ["Build", "done"], ["Check", "blocked"]],
        rounds: [["1", "Verification failed", "blocked"]],
        plan: {goal: "Restore the Python owner check so it matches the Node service.", steps: "Set ENFORCE_OWNER back to True in the Python server.", files: "server.py", acceptance: "The owner flag matches the Node implementation.", check: "python -m pytest -q"},
        gate: "Decision recorded · Verification failed",
        log: ["Independent project check · python -m pytest -q", "Process exited with code 0", "LiH is checking the sealed rules", "Gate BLOCKED · CHAT-FOREIGN"],
        message: ""
      })},
      {label: "5 Rule checker", screen: "enforcer", help: "diagram", scene: {recorded: false}},
      {label: "6 Recorded false-green", screen: "enforcer", help: "teeth", scene: {recorded: true}},
      {label: "7 Goal mode stopped", screen: "task", help: "mode", scene: taskScene({
        tone: "bad", title: "Goal mode stopped · it needs you",
        text: "The same failure came back 4 times, so the run is not getting closer.\nType below what should happen, or continue automatically.",
        actions: [{label: "Continue automatically", primary: true, id: "approve"}, {label: "Switch to step by step"}],
        stages: [["Plan", "done"], ["Approve", "done"], ["Build", "done"], ["Check", "blocked"]],
        rounds: [["1", "Verification failed", "blocked"], ["2", "Verification failed", "blocked"], ["3", "Verification failed", "blocked"], ["4", "Verification failed", "blocked"]],
        mode: "Goal · repeat until the check passes",
        gate: "Decision recorded · Verification failed",
        message: ""
      })}
    ]
  },
  {
    title: "Accounts and inside",
    blurb: "Sign-in, standing notes, the connector, and a refusal next to a file that was put back.",
    steps: [
      {label: "1 Accounts", screen: "accounts", help: "accounts-list", scene: {}},
      {label: "2 Memory", screen: "memory", help: "memory-store", scene: {}},
      {label: "3 Connector", screen: "connector", help: "connector-routes", scene: {}},
      {label: "4 Refused and put back", screen: "decisions", help: "tiles", scene: {
        allowed: 1, refused: 1, undone: 1, connector: 1,
        rows: [
          ["14:11", "Allowed", "write server.py"],
          ["14:11", "Refused", "run git push · not a look-only git command"],
          ["14:12", "Put back", "README.md · changed outside the approved list"]
        ],
        automatic: "Nothing yet."
      }}
    ]
  }
];

const state = {story: 0, step: 0, help: STORIES[0].steps[0].help};

function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function add(parent, ...nodes) { parent.append(...nodes); return parent; }
function hot(node, id) {
  node.classList.add("hot");
  if (id === state.help) node.classList.add("on");
  node.addEventListener("click", event => {
    event.preventDefault();
    event.stopPropagation();
    state.help = id;
    render();
  });
  return node;
}

function step() { return STORIES[state.story].steps[state.step]; }

function renderBar() {
  const stories = document.getElementById("stories");
  stories.replaceChildren(...STORIES.map((story, index) => {
    const b = el("button", story.title);
    b.type = "button";
    if (index === state.story) b.setAttribute("aria-current", "true");
    b.onclick = () => { state.story = index; state.step = 0; state.help = STORIES[index].steps[0].help; render(); };
    return b;
  }));
  document.getElementById("blurb").textContent = STORIES[state.story].blurb;
  const steps = document.getElementById("steps");
  steps.replaceChildren(...STORIES[state.story].steps.map((item, index) => {
    const b = el("button", item.label);
    b.type = "button";
    if (index === state.step) b.setAttribute("aria-current", "true");
    b.onclick = () => { state.step = index; state.help = item.help; render(); };
    return b;
  }));
}

function renderTabs() {
  const screen = step().screen;
  const main = [["task", "Task", "tab-task"], ["accounts", "Accounts", "tab-accounts"], ["help", "Help", "tab-help"]];
  const under = el("select");
  under.setAttribute("aria-label", "Under the hood");
  under.append(new Option("Under the hood…", ""));
  [["rules", "Rules in force"], ["decisions", "What the agents did"], ["connector", "Connector (MCP)"], ["memory", "Memory and lean-ctx"], ["enforcer", "Rule checker"]].forEach(([id, label]) => under.append(new Option(label, id)));
  under.value = main.some(([id]) => id === screen) ? "" : screen;
  hot(under, "tab-under");
  const nav = document.getElementById("tabs");
  nav.replaceChildren(...main.map(([id, label, helpId]) => {
    const b = el("button", label);
    b.type = "button";
    if (id === screen) b.setAttribute("aria-current", "page");
    return hot(b, helpId);
  }), under);
}

function card(title, id) {
  const node = add(el("article", null, "card"), el("h2", title));
  if (id) hot(node, id);
  return node;
}

function renderTask(view, scene) {
  const side = el("aside", null, "task-side");
  const stages = el("ul", null, "stage-rail");
  scene.stages.forEach(([name, tone]) => stages.append(el("li", name, tone)));
  const rounds = el("div");
  if (!scene.rounds.length) rounds.append(el("p", "No round yet. Sending the task starts round 1.", "meta"));
  scene.rounds.forEach(([n, label, tone]) => rounds.append(el("p", "Round " + n + " · " + label, tone === "blocked" ? "bad" : tone === "done" ? "good" : "")));
  side.append(el("h2", "Where this task stands"), hot(stages, "stages"), el("h2", "Rounds"), hot(rounds, "rounds"));

  const now = el("section", null, "now-box " + scene.tone);
  now.append(el("h1", scene.title, "project-status"), el("p", scene.text));
  const actions = el("div", null, "project-actions");
  scene.actions.forEach(action => {
    const b = el("button", action.label);
    b.type = "button";
    if (action.primary) b.className = "primary";
    actions.append(hot(b, action.id || "approve"));
  });
  now.append(actions);
  hot(now, "status");

  const thread = card("Conversation");
  if (scene.live) thread.append(el("div", scene.live, "chat-message"));
  if (scene.plan) {
    const plan = el("div");
    [["Goal", scene.plan.goal], ["Steps", scene.plan.steps], ["Files the builder may change", scene.plan.files], ["Acceptance", scene.plan.acceptance], ["Check command", scene.plan.check]].forEach(([label, text]) => {
      plan.append(add(el("div", null, "plan-field"), el("strong", label), el("p", text)));
    });
    thread.append(hot(plan, "plan"));
  } else thread.append(el("p", "No plan yet.", "meta"));

  const compose = el("div");
  compose.append(hot(el("p", "How it runs · " + scene.mode), "mode"));
  const box = el("textarea");
  box.value = scene.message;
  box.readOnly = true;
  compose.append(hot(box, "send"));
  thread.append(compose);

  const log = card("Step-by-step log", "activity");
  log.append(scene.log.length ? el("pre", scene.log.join("\n"), "meta") : el("p", "No events yet.", "meta"));

  const settings = card("Settings · models, check command, sealed rules", "settings");
  settings.append(el("p", "Planner · Neon Orchestrator"), el("p", "Builder · Neon worker"), el("p", "Sealed rules · " + scene.gate));

  const main = el("section", null, "task-main");
  main.append(now, thread, log, settings);
  view.append(add(el("div", null, "task-screen"), side, main));
}

function renderAccounts(view) {
  const intro = card("Accounts", "accounts-list");
  intro.append(el("p", "Each model runs in its vendor’s own command-line program under your subscription. Sign-in happens there, in your browser. The harness never sees a password or key."));
  view.append(intro);
  [
    ["Google Antigravity", "Signed in", "good", "agy · gemini-pro-orchestrator-neon, gemini-4-neon-high, claude-opus-5-5-high"],
    ["Grok", "Installed", "", "grok · grok-4.7 · sign-in is checked when a task starts"],
    ["Codex", "Signed in", "good", "codex · gpt-6.2-astra"],
    ["Claude", "Not signed in", "bad", "claude · opus"]
  ].forEach(([name, stateText, tone, models]) => {
    const c = card(name);
    c.append(el("p", stateText, tone), el("p", models, "meta"), el("button", stateText === "Not signed in" ? "Sign in" : "Sign in again"));
    view.append(c);
  });
}

function renderRules(view, scene) {
  view.append(el("h1", "Rules in force"), el("p", "What the agents may and may not do in this task right now, and what checks the result must pass."));
  const turn = card("Rules of this turn", "rules-turn");
  turn.append(el("p", scene.writing ? "The last turn may change files." : "The last turn may only read."));
  turn.append(el("p", "Files it may change"), el("pre", scene.files, "meta"));
  turn.append(el("p", "Commands it may run"), el("p", "Only commands that look and change nothing, plus the check command of the plan.", "meta"), el("pre", scene.check, "meta"));
  const guards = card("The three safeguards", "safeguards");
  guards.append(el("p", "Rules of the turn · " + scene.allowed + " allowed · " + scene.refused + " refused"));
  guards.append(el("p", "Before-tool hook · " + scene.hook));
  guards.append(el("p", "Record and undo · " + scene.undone + " changes put back"));
  const sealed = card("Checks the result must pass", "rules-sealed");
  sealed.append(el("p", scene.sealed));
  view.append(turn, guards, sealed);
}

function renderDecisions(view, scene) {
  view.append(el("h1", "What the agents did"), el("p", "Every tool an agent used in this task, and every one the harness refused or undid."));
  const tiles = el("div", null, "tiles");
  [["Allowed", scene.allowed, "ok"], ["Refused", scene.refused, "warn"], ["Put back", scene.undone, "warn"], ["Connector calls", scene.connector, "off"]].forEach(([name, n, tone]) => {
    tiles.append(add(el("div", null, "tile"), el("strong", String(n)), el("span", name, "mark " + tone)));
  });
  view.append(hot(add(card("In this task"), tiles), "tiles"));
  const auto = card("Decisions the harness took for you", "automatic");
  auto.append(el("p", scene.automatic));
  const list = card("The list, newest first");
  const table = el("table");
  scene.rows.forEach(row => table.append(add(el("tr"), ...row.map(cell => el("td", cell)))));
  list.append(table);
  view.append(auto, list);
}

function renderConnector(view) {
  view.append(el("h1", "Connector (MCP)"), el("p", "The small tool server the harness gives each agent. It cannot change files."));
  const routes = card("What an agent can ask for", "connector-routes");
  const table = el("table");
  [
    ["project.plan", "The plan you approved", "Available"],
    ["project.search", "Where a question lands in the project", "Available"],
    ["project.outline", "One file’s structure without its body", "Available"],
    ["project.map", "The project’s most connected files", "Available"],
    ["project.memory", "Lines from this project’s memory", "Available"],
    ["contract.context", "The sealed rules as text", "Needs sealed rules"],
    ["draft.route", "A built-in test route", "Always refused"]
  ].forEach(row => table.append(add(el("tr"), ...row.map(cell => el("td", cell)))));
  routes.append(el("p", "The harness itself reads the approved plan back before each build. Agent calls are listed under this table."), table);
  view.append(routes);
}

function renderMemory(view) {
  view.append(el("h1", "Memory and lean-ctx"), el("p", "What an agent knows when a turn starts, besides the task text and the plan."));
  const standing = card("3 · Standing notes", "memory-standing");
  standing.append(el("p", "Lines you want every agent to know in every task of this project. The first five that fit are injected. Further notes are recalled when they match."), el("p", "Never rename an existing public function. · standing rule · never expires"));
  const store = card("4 · Project memory", "memory-store");
  store.append(el("p", "On · search by keyword and by meaning · 3 stored", "good"), el("p", "After every build the harness stores the task record. LESSON lines in a builder reply are stored too."));
  const lean = card("lean-ctx", "memory-lean");
  lean.append(el("p", "Installed.", "good"), el("p", "It reads the approved plan back before each build and finds places for the first planning turn. It does not hold the project memory."));
  const own = card("1 · Its own conversation");
  own.append(el("p", "Neon Orchestrator · session resumed for this task."));
  const notes = card("2 · Notes in the plan");
  notes.append(el("p", "The check command reads welcome.txt."));
  view.append(own, notes, standing, store, lean);
}

function renderEnforcer(view, scene) {
  const live = card("Current project gate", "live-gate");
  live.append(el("p", "C:\\work\\notes", "meta"), el("h3", "Decision recorded · Verification failed"), el("p", "Pinned authority · the folder you attached"), el("p", "Open the decision. No receipt was written.", "bad"));
  const diagram = card("Gate dependencies", "diagram");
  diagram.append(el("p", "CHAT-FOREIGN · A non-owner receives public not-found · FAIL · ENFORCE_OWNER is false", "bad"), el("p", "CHAT-NO-DISCLOSURE · blocked because CHAT-FOREIGN failed", "bad"));
  view.append(live, diagram);
  const saved = card(scene.recorded ? "Inspect recorded evidence · false-green" : "Inspect recorded evidence · folded", "recorded");
  if (scene.recorded) {
    saved.append(el("p", "BLOCKED · candidate claimed finished · no receipt.", "bad"));
    saved.append(el("p", "Phase track: BUILDING → VERIFY_PENDING → BLOCKED. Attempts 1."));
    const teeth = el("div");
    teeth.append(el("p", "claim-has-file · eh.teeth.claim_needs_file · holds"), el("p", "os-guard · (empty) · gap · no program refuses this yet", "hold"));
    saved.append(hot(teeth, "teeth"));
  } else saved.append(el("p", "Folded in this step. The next step opens the historical false-green run. intact, the other demo, ended DONE with one receipt."));
  view.append(saved);
}

function renderHelp(view) {
  const words = card("The words this harness uses", "help-words");
  words.append(el("p", "Planner writes the plan and cannot change files. Builder changes only the approved files. Check command is run by the harness. Refused means the tool did not run. Put back means a file outside the list was restored. Sealed rules are optional and fingerprinted."));
  const away = card("Running without you", "help-away");
  away.append(el("p", "Choose How it runs, or type /auto or /goal N. The check command and the sealed rules decide whether the work is done. A failed provider turn is retried. The same failure four times stops the run."));
  const cli = card("The same task in the terminal");
  cli.append(el("pre", "ehar\nyes          approve the plan\n/goal 8      repeat until the check passes\n/manual      approve each step yourself", "meta"));
  view.append(words, away, cli);
}

function renderView() {
  const view = document.getElementById("view");
  view.replaceChildren();
  const item = step();
  const scene = item.scene;
  if (item.screen === "task") renderTask(view, scene);
  if (item.screen === "accounts") renderAccounts(view);
  if (item.screen === "rules") renderRules(view, scene);
  if (item.screen === "decisions") renderDecisions(view, scene);
  if (item.screen === "connector") renderConnector(view);
  if (item.screen === "memory") renderMemory(view);
  if (item.screen === "enforcer") renderEnforcer(view, scene);
  if (item.screen === "help") renderHelp(view);
}

function renderHelp() {
  const aside = document.getElementById("help");
  const ids = ON[step().screen] || [];
  aside.replaceChildren(el("h2", "On this page"), el("p", "Click a highlighted part of the picture. The matching note opens here.", "meta"));
  ids.forEach(id => {
    const item = HELP[id];
    if (!item) return;
    const block = el("section", null, "help-block" + (id === state.help ? " on" : ""));
    block.append(el("h3", item.title), el("p", item.where, "meta"));
    [["Meaning", item.meaning], ["Example", item.example], ["What changes in a real cockpit", item.changes], ["What it does not do", item.cannot]].forEach(([label, text]) => {
      block.append(el("div", label, "k"), el("p", text));
    });
    aside.append(block);
  });
  const current = aside.querySelector(".on");
  if (current) current.scrollIntoView({block: "nearest"});
}

function render() {
  renderBar();
  renderTabs();
  renderView();
  renderHelp();
}

render();
