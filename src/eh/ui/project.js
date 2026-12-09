"use strict";

// Words used on every screen. Planner: the model that plans and answers. Builder: the model that edits files.
const projectBusy = phase => ["Planning", "Discussing", "Executing", "Checking", "Reviewing"].includes(phase);
let selectedProjectTask = "";

const PHASE_LABELS = {
    Planning: "Planning", Discussing: "Answering you", Executing: "Building", Checking: "Running the check",
    Reviewing: "Verifying against the sealed rules", "Plan ready": "Plan ready for your approval",
    "Plan needs input": "The planner has a question for you", "Worker finished": "Built · not checked yet",
    "Worker blocked": "The builder is stuck", "Check passed": "Check passed", "Check failed": "Check failed",
    "Gate DONE": "Verified", "Gate BLOCKED": "Verification failed", "Gate ERROR": "Verification could not run",
    Failed: "The turn failed", Stopped: "Stopped", Interrupted: "Interrupted"
};
function projectLabel(phase) {return PHASE_LABELS[phase] || phase || "Ready";}

function age(stamp, now) {
    const seconds = Math.max(0, Math.floor(now - stamp));
    return seconds < 60 ? seconds+"s" : Math.floor(seconds/60)+"m "+seconds%60+"s";
}

function projectStreams(job) {
    return [
        [job?.phase==="Executing"?"Builder":"Planner",
            ["Executing","Planning","Discussing"].includes(job?.phase) && job?.streams?.turn],
        ["Planner, answering you",job?.streams?.chat]
    ].filter(([,value])=>value);
}

function projectProgress(job, now = Date.now()/1000) {
    const phase = job?.phase, active = projectBusy(phase);
    const events = job?.events || [], last = events.at(-1);
    const operation = events.findLast(e => e.stamp >= job.started &&
        /^(Tool · |Tool refused|Undone · |Independent project check|Handover integrity verified|LiH is checking)/.test(e.message));
    let next = {
        Planning: "The planner is reading the project and writing a plan. Nothing can change yet.",
        Discussing: "The planner is answering.",
        Executing: "The builder is changing the approved files. Everything else is refused.",
        Checking: "The harness is running the check command itself.",
        Reviewing: "The rule checker is verifying the result against the sealed rules.",
        "Plan ready": job?.spec ? "Read the plan, then approve it to start the builder, or ask for changes." : "Ask for a revised plan that names the files to change.",
        "Worker finished": "Read the builder’s report. Enter a check command to verify the result.",
        "Worker blocked": "The builder could not finish. Ask the planner to investigate.",
        "Plan needs input": "Answer the planner’s question to continue.",
        "Check passed": "The check passed. Read the builder’s report.",
        "Check failed": job?.approval ? "Read the check output. Approve a retry, or rerun the check if the files are ready." : "Read the check output before retrying.",
        "Gate DONE": "Verification finished. Open the decision and receipt.",
        "Gate BLOCKED": "Open the decision, read the failed rules, and revise the plan.",
        "Gate ERROR": "Read the verification error before retrying.",
        Failed: "Read the error below, then ask for a revised plan to retry.",
        Interrupted: "Contact with the running turn was lost. Look at the files and the activity before retrying.",
        Stopped: "The turn stopped. Look at the activity and any changed files before retrying."
    }[phase] || "Choose a planner, describe what you want, and ask for a plan.";
    if (!active && job?.spec && !job.approval && gateMissing(job)) next=job.gate_draft ?
        "Review the proposed sealed rules, then attach them. Approving the plan comes next." :
        "This task needs sealed rules before it can start. Prepare them with the planner or attach existing ones.";
    if(phase==="Plan needs input") next="Answer the planner’s question to continue.";
    if(phase==="Check failed" && job.blocker) next="The builder reported a problem before the check failed. Ask the planner to investigate.";
    if (active && job.cancelled) next = job.steering ? "Correction saved. Planning restarts in a moment." : "Stopping.";
    const stale = active && (!job.pulse || now-job.pulse > 10);
    const live = active ? [
        age(job.started,now)+" elapsed", stale ? "No sign of life for "+age(job.pulse || job.started,now) : "",
        last && "last activity "+age(last.stamp,now)+" ago"
    ].filter(Boolean).join(" · ") : "";
    let failure = "";
    if (phase === "Check failed") {
        const start = events.findLastIndex(e => e.message.startsWith("Independent project check · "));
        const output = start < 0 ? [] : events.slice(start + 1);
        const exit = output.findIndex(e => /^Process \d+ exited with code -?\d+$/.test(e.message));
        if (exit >= 0) {
            const detail = output.slice(0, exit).findLast(e => e.message.trim() && !e.message.startsWith("Started "));
            failure = "Check exited with code " + output[exit].message.split(" ").at(-1) +
                (detail ? " · " + detail.message.slice(0, 240) : "");
        }
    }
    return {active, stale, next, live, failure, operation:operation?.message || ""};
}

function gateMissing(j) {return !!((j?.gate_required || j?.spec?.requires_gate) && !j.authority);}
function projectGate(j, binding) {
    if (!j) return binding?.authority ? "Sealed rules are set for new tasks" : "No task selected";
    if (j.gate_draft && !j.authority) return "Prepared · waiting for your review";
    if (gateMissing(j)) return "Required · attach sealed rules before the builder starts";
    if (!j.authority || !j.pin) return "Not used for this task";
    if (j.phase === "Reviewing") return "Running";
    if (j.gate) return "Decision recorded · "+projectLabel("Gate "+j.gate.phase);
    if (["Failed","Stopped","Interrupted","Check failed","Worker blocked","Plan needs input"].includes(j.phase))
        return "Not run · "+projectLabel(j.phase);
    return "Waits for the build"+(j.check_cmd ? " and a passing check" : "");
}

function projectSetup(j,state) {
    const spec=j?.spec;
    let check = "Waits for a plan";
    if(spec) check=j.check_cmd?"Command ready for your review":"No command given";
    if(j?.phase==="Checking") check="Running";
    if(["Check passed","Check failed"].includes(j?.phase)) check=projectLabel(j.phase);
    if(j?.phase==="Worker blocked" && j.check_cmd) check="Skipped · the builder is stuck";
    if(j?.gate && j.check_cmd) check="Passed";
    return [
        ["Planner",j ? state.lanes.find(x=>x.id===j.lane)?.name || j.lane : "Choose a model"],
        ["Plan",j?.phase==="Planning" ? "Being written" : spec ? spec.steps.length+" steps · "+spec.files.length+" files may change" : "Waits for a plan"],
        ["How it runs",MODE_NAMES[j?.mode || ""]+(j?.mode==="goal"?" · up to "+(j.auto?.max_rounds || 1)+" build attempts":j?.mode==="auto"?" · one pass":" · you approve each step")],
        ["Your approval",j?.approval ? (j.approval.approved_by?"Given by "+j.approval.approved_by:"Given")+" · builder "+j.approval.worker : j?.mode ? "Given by the harness in this mode" : j?.phase==="Plan ready" && spec ? "Waiting for you" : "Not yet"],
        ["Check command",check],["Sealed rules",projectGate(j)],
        ...(j?.effective_check && j.effective_check!==j.check_cmd?[["Check runs as",j.effective_check]]:[]),
        ...(spec?.setup || []).map(item=>["Still to set up",item])
    ];
}

function projectStages(j) {
    return [
        ["Plan",j?.phase==="Plan needs input"?"blocked":j?.phase==="Planning"?"active":j?.spec?"done":"pending"],
        ["Approve",j?.approval?"done":j?.phase==="Plan ready" && j.spec?"active":"pending"],
        ["Build",j?.phase==="Executing"?"active":j?.blocker && ["Worker blocked","Check failed"].includes(j.phase)?"blocked":j?.approval && j.answer?"done":"pending"],
        ["Check",["Reviewing","Checking"].includes(j?.phase)?"active":
            ["Check failed","Gate BLOCKED","Gate ERROR"].includes(j?.phase)?"blocked":
            ["Check passed","Gate DONE"].includes(j?.phase)?"done":"pending"]
    ];
}

// Unattended modes. "" = you approve each step. auto = one pass without approvals. goal = repeat until the check passes.
const MODE_NAMES = {"": "Step by step", auto: "Automatic", goal: "Goal"};
function projectAuto(j) {
    const mode = j?.mode || "", a = j?.auto || {};
    if (!mode) return {on: false, mode, label: "", halted: "", reached: false};
    const attempts = a.attempts || 0;
    return {on: true, mode, attempts, budget: a.max_rounds || 1, repeats: a.repeats || 0,
        label: mode === "goal" ? "Goal mode · build attempt " + Math.max(attempts, 1) + " of " + (a.max_rounds || 1) : "Automatic mode",
        halted: a.halted && a.halted.revision === j.revision ? a.halted.why : "",
        reached: a.reached === j.revision, verified: !!a.verified, waitUntil: a.wait_until || 0, check: a.check || ""};
}
function roundSpan(from, to) {
    const s = Math.max(0, Math.round(to - from));
    return s < 60 ? s + "s" : s < 3600 ? Math.floor(s/60) + "m " + s%60 + "s" : Math.floor(s/3600) + "h " + Math.floor(s%3600/60) + "m";
}
// One line per round: what it reached. The running round shows the live phase.
function projectRounds(j, now = Date.now()/1000) {
    return (j?.rounds || []).map(r => {
        const current = r.round === j.round, outcome = current ? j.phase : r.outcome;
        const tone = ["Check passed", "Gate DONE"].includes(outcome) ? "done" : current && projectBusy(outcome) ? "active" :
            ["Plan ready", "Worker finished"].includes(outcome) ? "pending" : "blocked";
        return {round: r.round, current, tone, label: PHASE_LABELS[outcome] || outcome || "Running", cause: r.cause, detail: current ? "" : r.detail,
            started: r.started, took: roundSpan(r.started, current ? (projectBusy(outcome) ? now : j.updated || now) : r.finished)};
    });
}

// Shared with the bundled terminal.
if (typeof module !== "undefined") module.exports = {projectProgress,projectGate,projectBusy,projectSetup,projectStages,projectStreams,projectLabel,projectAuto,projectRounds,MODE_NAMES};


// What the screen says at the top: where the task stands, in one sentence, and the one thing to do next.
// tone: work (an agent is busy), you (your turn), bad (something went wrong), done.
const TRY_AGAIN = "Your last turn did not finish. Continue from my most recent request and deliver the plan.";
function plainError(text) {
    text = String(text || "").trim();
    if (/single project check command|check command must be one line/i.test(text))
        return "The planner wrote a check command the harness could not accept (too long, or several lines). Ask it to try again: the harness now sends such a plan back to the planner by itself.";
    if (/differs from the operator approval/i.test(text)) return "The plan changed after you approved it. Approve the current plan again.";
    if (/task changed\. Review/i.test(text)) return "The task moved on while you clicked. Look at the current state and try again.";
    return text;
}
function projectNow(j, progress, now = Date.now()/1000) {
    const base = manualNow(j, progress), auto = projectAuto(j);
    if (!auto.on) return base;
    const manual = {label: "Switch to step by step", action: "mode", mode: ""};
    const lower = text => text.charAt(0).toLowerCase() + text.slice(1);
    if (projectBusy(j.phase)) return {...base, title: auto.label + " · " + lower(base.title),
        text: (base.text ? base.text + " " : "") + "The harness approves and continues by itself.", actions: [...base.actions, manual]};
    if (auto.reached) return {...base, title: (auto.verified ? "Goal reached · " : "") + lower(base.title),
        text: MODE_NAMES[auto.mode] + " mode finished after " + auto.attempts + " build attempt" + (auto.attempts === 1 ? "" : "s") + ". " + base.text};
    if (auto.halted) return {tone: "bad", title: (auto.mode === "goal" ? "Goal mode" : "Automatic mode") + " stopped · it needs you",
        text: auto.halted + "\nType below what should happen, or continue automatically.",
        actions: [{label: "Continue automatically", action: "mode", mode: auto.mode, primary: true},
            ...base.actions.filter(a => a.action !== "stop").map(a => ({...a, primary: false})), manual]};
    const waiting = auto.waitUntil > now;
    return {tone: "work", title: auto.label + (waiting ? " · the last step failed, retrying at " + new Date(auto.waitUntil*1000).toLocaleTimeString() :
        " · the harness takes the next step by itself"),
        text: waiting ? plainError(j.error) : "No approval is needed from you. Last state: " + lower(projectLabel(j.phase)) + ".", actions: [manual]};
}
function manualNow(j, progress) {
    if (!j) return {tone: "you", title: "What do you want done?",
        text: "Write it in the box below. The planner reads the project and proposes a plan. Nothing changes until you approve it.", actions: []};
    const p = j.phase, files = (j.spec?.files || []).join(", ") || "the approved files";
    const stop = {label: "Stop", action: "stop"};
    const typing = " Or type below what you want instead.";
    switch (p) {
    case "Planning": return {tone: "work", title: "The planner is working on the plan",
        text: "Nothing can change yet. What it writes appears below as it comes.", actions: [stop]};
    case "Discussing": return {tone: "work", title: "The planner is answering you", text: "Its reply appears below as it comes.", actions: [stop]};
    case "Executing": return {tone: "work", title: "The builder is making the changes",
        text: "It can change only " + files + ". Everything else is refused.", actions: [stop]};
    case "Checking": return {tone: "work", title: "The harness is running the check", text: "", actions: [stop]};
    case "Reviewing": return {tone: "work", title: "The harness is verifying the result against the sealed rules", text: "", actions: [stop]};
    case "Plan needs input": return {tone: "you", title: "The planner needs an answer from you", text: (j.blocker || "") + "\nType your answer below.", actions: []};
    case "Plan ready":
        if (!j.spec) return {tone: "you", title: "There is no usable plan yet", text: "Type below what you want. The planner will write a plan.", actions: []};
        if (gateMissing(j)) return j.gate_draft ?
            {tone: "you", title: "Your turn: review the sealed rules", text: "The planner prepared the checks this task must pass. Read them under Settings, then attach them.",
                actions: [{label: "Attach these rules", action: "bind_gate", binding: j.gate_draft, primary: true}]} :
            {tone: "you", title: "This task needs sealed rules first", text: "Sealed rules are the checks the result must pass. The builder cannot change them.",
                actions: [{label: "Let the planner prepare them", action: "prepare_gate", primary: true}]};
        return {tone: "you", title: "Your turn: read the plan and approve it",
            text: "The plan is below. Approving starts the builder for exactly these files: " + files + "." + typing.replace("instead", "changed in the plan"),
            actions: [{label: "Approve the plan and start building", action: "execute", primary: true}]};
    case "Worker blocked":
        if (j.auto?.asked_programs?.length) return {tone: "you", title: "Your turn: the builder asks to start " + j.auto.asked_programs.join(", "),
            text: "The approved plan does not list this program, so the harness refused it and asks you. Allowing it repeats the build with the program permitted." + typing,
            actions: [{label: "Allow " + j.auto.asked_programs.join(", ") + " and continue", action: "execute", allow: true, primary: true},
                {label: "Let the planner change the plan", action: "resolve"}]};
        return {tone: "bad", title: "The builder stopped and needs a new plan", text: "Its reason: " + (j.blocker || "see its report below") + typing,
        actions: [{label: "Let the planner fix the plan", action: "resolve", primary: true}]};
    case "Check failed": return {tone: "bad", title: "The check did not pass", text: (j.blocker || progress.failure || j.error || "") + typing,
        actions: [j.blocker ? {label: "Let the planner fix the plan", action: "resolve", primary: true} :
            {label: "Let the planner fix the plan", action: "revise", primary: true,
                note: "The check failed: " + (progress.failure || j.error || "see the activity") + ". Find out why and deliver a corrected plan."},
            {label: "Run the check again", action: "check"}]};
    case "Worker finished": return j.check_cmd || j.authority ?
        {tone: "you", title: "Built, but not checked yet", text: "The builder’s report is below.", actions: [{label: "Run the check", action: "check", primary: true}]} :
        {tone: "done", title: "Built", text: "No check command was set for this task. The builder’s report is below. To change something, type it below.", actions: []};
    case "Check passed": return {tone: "done", title: "Done · the check passed", text: "To change something in the result, type it below.", actions: []};
    case "Gate DONE": return {tone: "done", title: "Done and verified", text: "To change something in the result, type it below. The planner writes a new plan for the change.", actions: []};
    case "Gate BLOCKED": return {tone: "bad", title: "The result breaks a sealed rule", text: "The rule checker refused the result.",
        actions: [{label: "Let the planner fix the plan", action: "revise", primary: true,
            note: "The result failed the sealed rules. Find out which rule and why, and deliver a corrected plan."}]};
    case "Gate ERROR": return {tone: "bad", title: "The verification could not run", text: plainError(j.error), actions: [{label: "Try the verification again", action: "check", primary: true}]};
    default: return {tone: "bad", title: p === "Stopped" ? "You stopped this turn" : "The last step did not finish",
        text: (plainError(j.error) || "Nothing more is recorded.") + typing,
        actions: [{label: "Let the planner try again", action: "revise", primary: true, note: TRY_AGAIN}]};
    }
}

// How one stored message is shown: who said it, a short readable text, and what folds away.
function projectMessage(m, j) {
    const text = m.text || "";
    let who = m.role, kind = "agent", fold = "";
    if (m.role === "You") {who = "You"; kind = "user";}
    else if (/^Worker/.test(m.role)) {who = m.role.replace(/^Worker/, "Builder"); kind = "builder";}
    else if (m.role === "Harness") {
        // The unattended controller explains each decision in its first line. The evidence folds away.
        const first = text.split("\n")[0];
        return {who, kind: "note", text: "Harness · " + (first.length > 220 ? first.slice(0, 219) + "…" : first), fold: text.length > first.length || first.length > 220 ? text : ""};
    }
    else who = "Planner · " + m.role;
    if (kind === "user" && text.startsWith("Investigate this blocker"))
        return {who, kind: "note", text: "You asked the planner to fix the plan.", fold: ""};
    if (kind === "user" && text.startsWith("Prepare the verification gate"))
        return {who, kind: "note", text: "You asked the planner to prepare the sealed rules.", fold: ""};
    if (kind === "user" && text === TRY_AGAIN) return {who, kind: "note", text: "You asked the planner to try again.", fold: ""};
    if (kind !== "user" && /\nFiles: [^\n]*\nAcceptance:/.test(text))
        return {who, kind: "note", text: text === j?.plan ? "The planner delivered the plan shown below." : "The planner delivered an earlier version of the plan.", fold: text === j?.plan ? "" : text};
    const cut = kind === "user" ? -1 : text.search(/```json|\{\s*"(?:goal|needs_input|eh_gate)"/);
    if (cut > 0) return {who, kind, text: text.slice(0, cut).trim(), fold: text};
    if (kind !== "user" && /^\s*[{[]/.test(text)) return {who, kind, text: "Technical output.", fold: text};
    if (text.length > 1400) return {who, kind, text: text.slice(0, 900).replace(/\s+\S*$/, "") + " …", fold: text};
    return {who, kind, text, fold};
}

if (typeof module !== "undefined") Object.assign(module.exports, {projectNow, projectMessage, plainError});

// One screen for one task. Left: the task and where it stands. Right: what to do now,
// then one conversation with everything the planner and the builder say, and the box to answer.
function projectView(view) {
    let selected = selectedProjectTask, state, currentId, editingCheck = false, rendered = "";
    let newTask = false, epoch = 0, pending = false, chatId = null, openedRound = -1;
    const roundNodes = new Map();

    const side = el("aside", null, "task-side"), history = el("select");
    history.setAttribute("aria-label", "Task");
    const create = btn("New task", () => {history.value = "new"; history.onchange(); message.focus();});
    const flow = el("div", null, "task-flow");
    const loopTitle = el("h2", "Rounds"), loopNote = el("p", "", "meta"), loopBox = el("div", null, "loop-box");
    side.append(add(el("div", null, "task-pick"), history, create), el("h2", "Where this task stands"), flow, loopTitle, loopNote, loopBox);

    const now = el("section", null, "now-box"), status = el("h1", "", "project-status"), next = el("p", "", "task-next");
    const actions = el("div", null, "project-actions"), live = el("p", "", "meta"), note = el("p", "", "bad");
    now.setAttribute("aria-live", "polite");
    now.append(status, next, actions, live, note);

    const messages = el("div", null, "chat-scroll");
    messages.tabIndex = 0; messages.setAttribute("aria-label", "Conversation");
    const liveReply = el("div", null, "chat-message live-reply"), liveWho = el("strong"), liveText = el("p"), liveNow = el("p", "", "meta");
    liveReply.append(liveWho, liveText, liveNow);
    const plan = el("details", null, "plan-card"), planTitle = el("summary", "The plan"), planFields = el("div");
    plan.append(planTitle, planFields);
    const rounds = el("div", null, "round-list");
    messages.append(rounds, plan, liveReply);
    // Long runs: read one voice at a time.
    const filters = el("div", null, "chat-filter");
    filters.setAttribute("role", "group"); filters.setAttribute("aria-label", "Show messages from");
    for (const [key, label] of [["all", "Everything"], ["user", "You"], ["agent", "Planner"], ["builder", "Builder"], ["note", "Harness"]]) {
        const chip = el("button", label); chip.type = "button"; chip.setAttribute("aria-pressed", String(key === "all"));
        chip.onclick = () => {messages.dataset.show = key; for (const other of filters.children) other.setAttribute("aria-pressed", String(other === chip));};
        filters.append(chip);
    }
    // How the task runs: you approve each step, or the harness does.
    const modeSel = el("select"), attemptsIn = input("8"), goalCheck = input("");
    for (const [key, label] of [["", "Step by step · you approve each step"], ["auto", "Automatic · one pass, the harness approves"],
        ["goal", "Goal · repeat until the check passes"]]) modeSel.add(new Option(label, key));
    modeSel.setAttribute("aria-label", "How it runs");
    attemptsIn.type = "number"; attemptsIn.min = 1; attemptsIn.max = 200; attemptsIn.setAttribute("aria-label", "Build attempts");
    goalCheck.placeholder = "Optional check COMMAND, for example python -m pytest -q · not your request · leave empty and the planner names one";
    goalCheck.setAttribute("aria-label", "Check command that defines done");
    const attemptsLabel = add(el("label", "Build attempts at most "), attemptsIn);
    const modeRow = add(el("div", null, "mode-row"), add(el("label", "How it runs "), modeSel), attemptsLabel, goalCheck);
    function modeControls() {
        attemptsLabel.hidden = modeSel.value !== "goal";
        goalCheck.hidden = !modeSel.value || !(newTask || !state?.job);
    }
    modeSel.onchange = () => {modeControls(); if (!newTask && state?.job) command("mode");};
    attemptsIn.onchange = () => {if (!newTask && state?.job?.mode === "goal") command("mode");};

    const message = input("", true), compose = el("div", null, "chat-compose");
    const send = btn("Send", () => {
        const j = newTask ? null : state?.job;
        return command(!j ? "plan" : projectBusy(j.phase) ? "ask" :
            j.phase === "Plan needs input" || (!j.spec && ["Stopped","Failed","Interrupted"].includes(j.phase)) ? "revise" : "discuss");
    });
    send.className = "primary";
    const redirect = btn("Stop it and replan with this", () => command("steer"));
    message.setAttribute("aria-label", "Message");
    message.onkeydown = e => {if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {e.preventDefault(); send.click();}};
    compose.append(modeRow, message, add(el("div", null, "project-actions"), send, redirect, el("span", "Ctrl+Enter sends", "meta")));

    const activity = el("details", null, "activity"), feed = el("div", null, "project-feed"), activitySummary = el("summary", "Step-by-step log");
    activity.append(activitySummary, feed);

    const settings = el("details", null, "task-settings");
    const planner = el("select"), worker = el("select"), check = input("", true);
    const change = btn("Switch planner", () => command("switch"));
    const steps = el("ul", null, "setup-list");
    const gateForm = el("details"), authority = input(""), pin = input(""), gateNote = el("p", "", "bad");
    const bind = btn("Attach sealed rules", () => command("bind_gate"));
    const proposed = el("details"), gateChecks = el("div");
    proposed.append(el("summary", "The proposed sealed rules"), gateChecks);
    gateForm.append(el("summary", "Attach existing sealed rules"),
        el("p", "Sealed rules are a folder of checks that was reviewed and fingerprinted. Enter the folder and the fingerprint you approved."),
        field("Folder with the sealed rules", authority), field("Fingerprint (SHA-256)", pin), bind, gateNote);
    const required = input(""); required.type = "checkbox";
    const requiredLabel = field("Require sealed rules for this task", required);
    const folder = el("p", "", "meta");
    settings.append(el("summary", "Settings · models, check command, sealed rules"),
        field("Planner", planner, "The model that plans and answers you."), change,
        field("Builder", worker, "The model that changes the files. It can write only the files listed in the plan."),
        field("Check command", check, "The harness runs this itself after the build."),
        steps, requiredLabel, proposed, gateForm, folder, terminalControl(() => newTask ? "" : state?.job?.id));

    const main = add(el("section", null, "task-main"), now, add(el("div", null, "card task-thread"), filters, messages, compose), activity, settings);
    view.append(add(el("div", null, "task-screen"), side, main));

    function line(label, text) {return add(el("div", null, "plan-field"), el("strong", label), el("p", text));}
    function clock(stamp) {return stamp ? new Date(stamp*1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}) : "";}
    function chatMessage(m, j) {
        const shown = projectMessage(m, j), time = clock(m.stamp);
        const node = el("div", null, "chat-message from-" + shown.kind);
        if (shown.kind === "note") node.append(el("p", (time ? time + " · " : "") + shown.text));
        else node.append(add(el("div", null, "chat-head"), el("strong", shown.who), el("span", time, "meta")), el("p", shown.text));
        if (shown.fold) node.append(add(el("details"), el("summary", shown.kind === "note" ? "Show it" : "Show all of it"), el("p", shown.fold)));
        return node;
    }
    function nearEnd() {return messages.scrollHeight - messages.clientHeight - messages.scrollTop < 80;}
    // One agent turn: what the harness sent and what came back. The text loads when you open it.
    function turnTitle(t) {
        const agent = [...state.lanes, ...state.workers].find(x => x.id === t.lane);
        const what = {plan: "wrote a plan", build: "built", answer: "answered", chat: "answered a question",
            correction: "corrected its reply", "sealed rules": "proposed sealed rules"}[t.kind] || t.kind;
        return clock(t.started) + " · " + (t.kind === "build" ? "Builder" : "Planner") + " · " + (agent?.name || t.lane) + " · " + what + " · " +
            (t.finished ? roundSpan(t.started, t.finished) : "running") + (t.outcome ? " · did not finish" : "");
    }
    function turnRow(t, id) {
        const row = el("details", null, "turn-row"), body = el("div");
        row.append(el("summary", ""), body);
        row.load = async () => {
            if (!row.open || body.childElementCount) return;
            body.append(el("p", "Loading…", "meta"));
            try {
                const response = await fetch("/turn?id=" + encodeURIComponent(id) + "&seq=" + t.seq), d = await response.json();
                if (!response.ok) throw Error(d.error);
                body.replaceChildren(el("strong", "What the harness sent"), el("pre", d.prompt),
                    el("strong", d.outcome ? "Why it did not finish" : "What came back"), el("pre", d.outcome || d.answer || "Nothing yet."));
            } catch (e) {body.replaceChildren(el("p", e.message, "bad"));}
        };
        row.ontoggle = row.load;
        return row;
    }
    function fillRound(item, j, mine, turns) {
        if (item.plan !== j.plan || mine.length < item.shown) {item.msgs.replaceChildren(); item.shown = 0; item.plan = j.plan;}
        item.msgs.append(...mine.slice(item.shown).map(m => chatMessage(m, j))); item.shown = mine.length;
        for (const t of turns) {
            let row = item.turnNodes.get(t.seq);
            if (!row) {row = turnRow(t, j.id); item.turnNodes.set(t.seq, row); item.turnList.append(row);}
            row.firstChild.textContent = turnTitle(t); row.classList.toggle("failed", !!t.outcome);
            if (row.dataset.finished !== String(t.finished)) {row.dataset.finished = String(t.finished); row.lastChild.replaceChildren(); row.load();}
        }
        item.turnsBox.hidden = !turns.length;
        item.turnsTitle.textContent = "Agent turns in this round · " + turns.length + " · what the harness sent and what came back";
    }
    // The conversation is grouped by round. The running round is open, earlier ones fold to one line.
    function syncRounds(j) {
        const id = j?.id || "";
        if (id !== chatId) {rounds.replaceChildren(); roundNodes.clear(); chatId = id; openedRound = -1;}
        if (!j) return;
        const lines = projectRounds(j);
        if (!lines.length || j.messages.some(m => !m.round)) lines.unshift({round: 0, current: !lines.length, tone: "pending", label: "", cause: "", took: "", loose: true});
        const flat = lines.length === 1;
        for (const r of lines) {
            let item = roundNodes.get(r.round);
            if (!item) {
                item = {node: el("details", null, "round"), head: el("summary"), msgs: el("div"), turnsBox: el("details", null, "turns"),
                    turnsTitle: el("summary"), turnList: el("div"), shown: 0, plan: null, turnNodes: new Map(), loaded: false};
                item.turnsBox.append(item.turnsTitle, item.turnList);
                item.node.append(item.head, item.msgs, item.turnsBox);
                item.node.id = "round-" + r.round;
                item.node.ontoggle = async () => {
                    if (!item.node.open || !item.remote || item.loaded) return;
                    item.loaded = true;
                    try {
                        const response = await fetch("/round?id=" + encodeURIComponent(j.id) + "&round=" + r.round), d = await response.json();
                        if (!response.ok) throw Error(d.error);
                        fillRound(item, state.job, d.messages, d.turns);
                    } catch (e) {item.loaded = false; item.msgs.replaceChildren(el("p", e.message, "bad"));}
                };
                roundNodes.set(r.round, item); rounds.append(item.node);
            }
            item.node.classList.toggle("flat", flat);
            item.node.dataset.tone = r.tone;
            const head = [el("strong", r.loose ? "Before the first round" : "Round " + r.round)];
            if (r.label) head.push(el("span", r.label, "round-mark " + r.tone));
            if (r.started) head.push(el("span", clock(r.started) + " · " + r.took, "meta"));
            if (r.cause) head.push(el("span", "Started by: " + r.cause, "round-cause"));
            if (r.detail) head.push(el("span", r.detail, "round-cause bad"));
            item.head.replaceChildren(...head);
            item.remote = !r.loose && r.round < j.first_round && !item.shown;
            if (!item.remote && !(r.round < j.first_round && item.shown))
                fillRound(item, j, j.messages.filter(m => (m.round || 0) === r.round), j.turns.filter(t => (t.round || 0) === r.round));
            if (flat) item.node.open = true;
        }
        const live = flat ? lines[0].round : j.round;
        if (openedRound !== live) {
            for (const [number, item] of roundNodes) item.node.open = number === live;
            openedRound = live;
        }
    }
    check.oninput = () => {editingCheck = true;};
    history.onchange = () => {
        newTask = history.value === "new"; selected = newTask ? "" : history.value; selectedProjectTask = selected;
        currentId = null; editingCheck = false; epoch++; rendered = ""; load();
    };
    async function command(action, binding, preset, chosen, allow) {
        if (pending || !state) return;
        pending = true;
        const job = newTask ? null : state.job;
        try {
            note.textContent = ""; gateNote.textContent = "";
            const text = preset || message.value;
            const body = {action, id: job?.id, revision: job?.revision, lane: planner.value, worker: worker.value,
                task: text, note: text, check: check.value, require_gate: required.checked,
                mode: chosen === undefined ? modeSel.value : chosen, max_rounds: Math.round(Number(attemptsIn.value)) || 8,
                goal_check: action === "plan" ? goalCheck.value.trim() : "", ...(allow ? {allow: true, worker: job?.worker || worker.value, check: job?.check_cmd || ""} : {}),
                authority: binding?.authority || authority.value.trim(), pin: binding?.pin || pin.value.trim()};
            const response = await request("/project", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
            selected = response.id; selectedProjectTask = selected; newTask = false; epoch++;
            if (!preset && ["plan","revise","discuss","steer","ask"].includes(action)) message.value = "";
            if (["plan","revise"].includes(action)) editingCheck = false;
            if (action === "plan") goalCheck.value = "";
            rendered = ""; await load();
        } catch (e) {
            note.textContent = /Enter the change you want|Describe the task|enter a message/i.test(e.message) ?
                "Type your message in the box below first." : plainError(e.message);
            if (action === "bind_gate") gateNote.textContent = e.message;
        }
        finally {pending = false;}
    }
    function fill(control, rows) {
        if (!control.options.length) for (const x of rows) {
            const o = new Option(x.name+(x.installed ? "" : " · not installed"), x.id);
            o.title = x.model; o.disabled = !x.installed; control.add(o);
        }
        if (control.selectedOptions[0]?.disabled) control.value = rows.find(x => x.installed)?.id || "";
    }
    function draw() {
        const j = newTask ? null : state.job, progress = projectProgress(j), active = progress.active;
        const other = state.history.find(x => projectBusy(x.phase) && x.id !== j?.id);
        const agent = j?.phase === "Executing" ? state.workers.find(x => x.id === j.worker) : state.lanes.find(x => x.id === j?.lane);
        live.textContent = progress.live; live.classList.toggle("bad", !!progress.stale);
        // The live reply is redrawn on every poll. Everything else only when something changed.
        const streams = projectStreams(j);
        const text = streams.map(([, value]) => value).join("\n\n");
        const follow = nearEnd();
        liveReply.hidden = !active && !j?.reply_pending;
        // The live text belongs to one voice, so the filter hides it with the others.
        liveReply.className = "chat-message live-reply from-" + (j?.phase === "Executing" ? "builder" : "agent");
        liveWho.textContent = (j?.phase === "Executing" ? "Builder" : "Planner") + (agent ? " · " + agent.name : "") + (text ? " · writing…" : " · working, no text yet…");
        if (liveText.textContent !== text) liveText.textContent = text;
        liveNow.textContent = active ? (progress.operation || "").replace(/^Tool · /, "Right now: ") : "";
        if (follow && !liveReply.hidden) messages.scrollTop = messages.scrollHeight;
        const signature = JSON.stringify([newTask, j?.id, j?.phase, j?.revision, j?.cancelled, j?.error, j?.events.at(-1)?.seq, j?.messages.length, j?.reply_pending, state.history,
            j?.mode, j?.auto, j?.round, j?.turns?.length, j?.turns?.at(-1)?.finished]);
        if (signature === rendered) return;
        rendered = signature;

        drawFlow(flow, workflowNodes(j), "Where this task stands");
        const what = other && !j ? {tone: "work", title: "Another task is running", text: "Pick it at the top left to follow it.", actions: []} : projectNow(j, progress);
        if (active && j.cancelled) Object.assign(what, {title: j.steering ? "Stopping to replan with your correction" : "Stopping", actions: []});
        now.className = "now-box " + what.tone;
        status.textContent = what.title; next.textContent = what.text;
        actions.replaceChildren(...what.actions.map(a => {
            const b = btn(a.label, () => command(a.action, a.binding, a.note, a.mode, a.allow));
            if (a.primary) b.className = "primary";
            b.disabled = (!!other && a.action !== "stop") || (a.action === "execute" && !worker.value);
            return b;
        }));
        actions.hidden = !what.actions.length;
        // A message that did not go through is said once, here, in plain words.
        note.textContent = !active && j?.error && !["Failed","Interrupted","Stopped","Check failed","Gate ERROR"].includes(j.phase) ?
            "Your last message did not go through. " + plainError(j.error) : "";

        history.replaceChildren(new Option("＋ New task", "new"), ...state.history.map(x => {
            const title = x.task.replace(/\s+/g, " ").trim();
            return new Option((title.length > 46 ? title.slice(0, 45)+"…" : title)+" · "+projectLabel(x.phase), x.id);
        }));
        history.value = j?.id || "new"; create.hidden = !j;
        fill(planner, state.lanes); fill(worker, state.workers);
        if (currentId !== j?.id || !currentId) {
            if (j) {planner.value = j.lane; worker.value = j.worker || (j.lane === "neon" ? "neon-worker" : j.lane);}
            currentId = j?.id; editingCheck = false;
        }
        if (j) {modeSel.value = j.mode || ""; if (j.mode === "goal") attemptsIn.value = j.auto.max_rounds;}
        modeControls();
        const auto = projectAuto(j), lines = projectRounds(j);
        loopTitle.hidden = loopNote.hidden = loopBox.hidden = lines.length < 2 && !auto.on;
        loopNote.textContent = !auto.on ? "Each new plan starts a round." :
            auto.label + (auto.halted ? " · stopped" : auto.reached ? " · finished" : "") + (auto.repeats > 1 && !auto.halted ? " · same failure " + auto.repeats + " times" : "") +
            (auto.check ? "\nMeasured by: " + auto.check : "");
        loopBox.replaceChildren(...lines.map(r => {
            const row = el("button", null, "loop-row " + r.tone);
            row.type = "button"; row.title = r.cause || "";
            row.append(el("strong", String(r.round)), el("span", r.label), el("span", r.took, "meta"));
            row.onclick = () => {const item = roundNodes.get(r.round); if (item) {item.node.open = true; item.node.scrollIntoView({block: "start"});}};
            return row;
        }));
        if (!editingCheck) check.value = j?.check_cmd || "";
        change.hidden = !j; change.disabled = !!other;
        send.textContent = j?.reply_pending ? "The planner is answering…" : !j ? "Ask for a plan" : active ? "Ask (the work continues)" : "Send";
        send.disabled = (!!other && !active) || !planner.value || !!j?.reply_pending;
        redirect.hidden = !active || j.phase === "Checking" || j.phase === "Reviewing";
        message.placeholder = !j ? "Describe what you want done." :
            active ? "Ask something while it works." : j.phase === "Plan needs input" ? "Your answer to the planner." :
            "Type a question, or what you want changed. The planner answers here.";

        const spec = j?.spec, waiting = j?.phase === "Plan ready" && !!spec;
        plan.hidden = !spec;
        if (spec) {
            planTitle.textContent = waiting ? "The plan · waiting for your approval" : j.approval ? (j.approval.approved_by ? "The plan the harness approved in " + MODE_NAMES[j.mode || "auto"].toLowerCase() + " mode" : "The plan you approved") : "The plan";
            plan.open = waiting;
            planFields.replaceChildren(line("Goal", spec.goal), line("Steps", spec.steps.map((x, i) => (i+1)+". "+x).join("\n")),
                line("Files the builder may change", spec.files.join("\n") || "None"),
                line("Done when", spec.obligations.join("\n")),
                add(el("details", null, "plan-field"), el("summary", j.check_cmd ? "Check the harness runs afterwards" : "No check command"), el("p", j.check_cmd || "Set one under Settings if you want an automatic check.", "meta")));
            if (j.gate) {
                planFields.append(line("Verification result", projectLabel("Gate "+j.gate.phase)));
                for (const [name, url] of Object.entries(j.gate.links || {})) planFields.append(link(name, url));
            }
        }
        const retry = j?.phase === "Check failed" && !!j.approval;
        worker.disabled = check.disabled = !!j?.approval && !retry && j.phase !== "Worker finished";
        const events = (j?.events || []).filter(e => !/^(Started |Process \d+ exited)/.test(e.message));
        const refused = events.filter(e => /^(Tool refused|Undone)/.test(e.message)).length;
        activity.hidden = !events.length;
        activitySummary.textContent = "Step-by-step log · " + events.length + " entries" + (refused ? " · " + refused + " refused or undone" : "");
        feed.replaceChildren(...events.slice(-60).reverse().map(e => {
            const row = line(new Date(e.stamp*1000).toLocaleTimeString(), e.message);
            if (/^(Tool refused|Undone)/.test(e.message)) row.classList.add("refused");
            return row;
        }));
        const gates = state.capabilities?.includes("bind_gate");
        steps.replaceChildren(...projectSetup(j, state).map(([label, value]) => add(el("li"), el("strong", label), el("span", value))));
        proposed.hidden = !j?.gate_draft || !!j.authority;
        if (!proposed.hidden) gateChecks.replaceChildren(line("Automatic checks", JSON.stringify(j.gate_draft.checks, null, 2)),
            line("For you to check by hand", j.gate_draft.manual.join("\n") || "Nothing listed"),
            line("Folder", j.gate_draft.authority), line("Fingerprint", j.gate_draft.pin));
        bind.disabled = !!other;
        requiredLabel.hidden = !!j || !gates;
        gateForm.hidden = !gates || !j || !!j.authority || !!j.approval;
        folder.textContent = "Project folder · " + state.project + (state.workspace ? "\nRecords · " + state.workspace : "") +
            (j?.plan_file ? "\nPlan record · " + j.plan_file : "");
        const atEnd = nearEnd();
        syncRounds(j);
        if (atEnd) messages.scrollTop = messages.scrollHeight;
    }
    async function load() {
        if (!view.contains(now)) return;
        const version = epoch;
        try {
            const response = await fetch("/project"+(selected ? "?id="+encodeURIComponent(selected) : ""));
            const result = await response.json();
            if (!response.ok) throw Error(result.error);
            if (version !== epoch) return;
            state = result; draw();
        } catch (e) {if (version === epoch) live.textContent = "Connection to the harness lost · retrying. " + e.message;}
    }
    async function monitor() {
        await load();
        if (view.contains(now)) setTimeout(monitor, projectBusy(state?.job?.phase) || state?.job?.reply_pending ? 300 : 1200);
    }
    monitor();
}
