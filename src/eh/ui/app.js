"use strict";
const $ = id => document.getElementById(id);
const tabs = ["Project", "Accounts", "Inside rules", "Inside decisions", "Inside connector", "Inside memory", "Enforcer", "Help"];
// Pages that show the live task. The others show the built-in example and need its data.
const liveTabs = ["Project", "Enforcer", "Accounts", "Inside rules", "Inside decisions", "Inside connector", "Inside memory", "Help"];
let data, run = new URLSearchParams(location.search).get("run") || "intact";
let tab = tabs.includes(decodeURIComponent(location.hash.slice(1))) ? decodeURIComponent(location.hash.slice(1)) : tabs[0];
let selection, draft, feature, session, frame = 0;
const composer = {lane: "", mode: "plan", task: "", kind: "law", key: "", busy: false, error: ""};
const repairTask = "Restore the Python chat service’s owner check to match the Node implementation.";
if (new URLSearchParams(location.search).get("exercise") === "repair" && run === "false-green") {
    composer.mode = "build"; composer.task = repairTask;
}
const json = x => JSON.stringify(x, null, 2);
function el(tag, text, cls) {
    const n = document.createElement(tag);
    if (text != null)
        n.textContent = text;
    if (cls)
        n.className = cls;
    return n;
}
function add(parent, ...nodes) {
    parent.append(...nodes);
    return parent;
}
function btn(text, fn) {
    const b = el("button", text);
    b.onclick = () => work(fn);
    return b;
}
function link(text, url) {
    const a = el("a", text);
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener";
    return a;
}
function card(title) {
    return add(el("article", null, "card"), el("h2", title));
}
function field(label, input, hint) {
    const name = label.split(" · ")[0].toLowerCase();
    const match = Object.entries(guide[tab]?.fields || {}).find(([terms]) =>
        terms.toLowerCase().split(" / ").includes(name));
    const wrapper = add(el("label", label), input);
    if (hint || match) wrapper.append(el("small", hint || match[1], "field-hint"));
    return wrapper;
}
function select(values, current) {
    const s = el("select");
    for (const v of values) {
        const o = el("option", v);
        o.value = v;
        s.append(o);
    }
    if (current != null)
        s.value = current;
    return s;
}
function input(value, area = false) {
    const n = el(area ? "textarea" : "input");
    n.value = value ?? "";
    return n;
}
function table(headers, rows) {
    const t = el("table");
    t.append(add(el("thead"), add(el("tr"), ...headers.map(h => el("th", h)))));
    const b = el("tbody");
    for (const row of rows)
        b.append(add(el("tr"), ...row.map(v => add(el("td"), v instanceof Node ? v : String(v ?? "—")))));
    return add(t, b);
}
function pre(value) {
    return el("pre", typeof value === "string" ? value : json(value));
}
async function work(fn) {
    $("feedback").textContent = "";
    try {
        await fn();
    }
    catch (e) {
        $("feedback").textContent = e.message;
    }
}
async function request(url, options) {
    const res = await fetch(url + "?run=" + encodeURIComponent(run), options);
    const obj = await res.json();
    if (!res.ok)
        throw Error(obj.error || res.status);
    return obj;
}
function act(action, args = {}) {
    return request("/action", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action, ...args })
    });
}
async function refresh() {
    if (!liveTabs.includes(tab)) {
        [data, session] = await Promise.all([request("/api"), request("/session")]);
    }
    render();
}
function navigate(name) {
    tab = name;
    history.replaceState(null, "", "?run=" + run + "#" + encodeURIComponent(tab));
    if(!data && !liveTabs.includes(name)) return refresh();
    render();
}
function edit(kind, key) {
    selection = { kind, key };
    draft = null;
    navigate("Configuration");
}
function verdict(rule) { return rule.status === "PASS" && rule.blocked_by.length ? "BLOCKED" : rule.status; }
function blockers() {
    return data.rules.filter(r => r.status !== "PASS" || r.blocked_by.length);
}
function render() {
    frame++;
    const s = $("summary");
    s.replaceChildren();
    s.hidden = tab === "Tasks" || liveTabs.includes(tab);
    document.querySelector(".run-controls").hidden = true;
    if(data && !liveTabs.includes(tab)) {
    const c = data.controller, id = data.identity;
    const fails = blockers();
    add(s, el("small", data.source), el("h1", (c.phase || "Phase unavailable") + " · " + id.run_id, data.allow ? "good" : "bad"), el("p", fails.length ? fails[0].id + " · " + fails[0].reason + " (" + fails.length + " blocking obligations)" : "Every mandatory obligation passed."), el("strong", c.phase === "BLOCKED" ? "Hold receipt. Correct the candidate and request verification on a new bound run." : c.phase === "DONE" ? "No further job scheduled." : c.jobs.find(j => j.status === "pending")?.kind || "Inspect the gate decision before proceeding."), el("div", "Candidate " + id.candidate_digest + " · Authority " + id.authority_digest + " · Observed " + id.evidence_time, "meta"));
    const picker = $("run");
    picker.replaceChildren(...data.names.map(n => new Option(n, n)));
    picker.value = run;
    picker.onchange = () => {
        location.href = "/?run=" + encodeURIComponent(picker.value) + "#" + encodeURIComponent(tab);
    };
    }
    const mainTabs=["Project","Accounts","Help"];
    const tools=el("select");
    tools.setAttribute("aria-label","Under the hood");
    tools.append(new Option("Under the hood…",""),...tabs.filter(n=>!mainTabs.includes(n)).map(n=>new Option(insideTabs[n]?.[0] || tabNames[n] || n,n)));
    tools.value=mainTabs.includes(tab)?"":tab;
    tools.onchange=()=>{if(tools.value)work(()=>navigate(tools.value));};
    $("tabs").replaceChildren(...mainTabs.map(n => {
        const b = btn(tabNames[n] || n, () => navigate(n));
        if (n === tab)
            b.setAttribute("aria-current", "page");
        return b;
    }),tools);
    pageGuide();
    const v = $("view");
    v.replaceChildren();
    if (tab === "Project") projectView(v);
    if (insideTabs[tab]) insideView(v, tab);
    if (tab === "Accounts") accountsView(v);
    if (tab === "Tasks") tasks(v);
    if (tab === "Enforcer")
        enforcer(v);
    if (tab === "Logic")
        logic(v);
    if (tab === "Configuration")
        config(v);
    if (tab === "Contract map") {
        const f = el("iframe");
        f.title = "Contract map";
        f.src = "/report?run=" + run + "#map";
        v.append(f);
    }
    if (tab === "Memory")
        memoryView(v);
    if (tab === "MCP")
        mcp(v);
    if (tab === "Decision")
        decide(v);
    if (tab === "Help")
        help(v);
}
function tasks(view) {
    const form = card("Start a task");
    const lane = el("select");
    for (const item of session.lanes) {
        const option = new Option(item.name + " · " + item.model + (item.installed ? "" : " · CLI missing"), item.id);
        option.disabled = !item.installed;
        lane.add(option);
    }
    const selected = session.lanes.find(x => x.installed && x.id === composer.lane)
        || session.lanes.find(x => x.installed);
    lane.value = composer.lane = selected?.id || "";
    const mode = el("select");
    if (composer.mode === "plan") composer.mode = "draft";
    mode.add(new Option("Draft a configuration change", "draft"));
    mode.add(new Option("Build and verify an example", "build"));
    mode.value = composer.mode;
    function change(control, key) {
        control.onchange = () => {composer[key] = control.value; composer.error = ""; render();};
    }
    change(lane, "lane");
    change(mode, "mode");
    form.append(field("Orchestrator", lane, selected
        ? "Requests go through your " + selected.cli + " login using model " + selected.model + "."
        : "Install a supported CLI and refresh to choose an orchestrator."),
        field("Task type", mode, composer.mode === "plan"
            ? "The orchestrator can inspect " + session.project + " and return a plan for your review."
            : composer.mode === "build" ? "Build a new copy of " + run + " under the sealed chat contract. LiH runs the tests and records the verdict."
            : "Save a proposal against the current configuration for " + run + ". You can review its impact below."));
    if (composer.mode === "build") {
        const workers = session.workers.filter(x => x.installed);
        const worker = el("select");
        for (const w of workers) worker.add(new Option(w.name + " · " + w.model, w.id));
        worker.value = composer.worker = workers.find(w => w.id === composer.worker)?.id || workers[0]?.id || "";
        change(worker, "worker");
        form.append(field("Implementation worker", worker, "The planner hands this model the task, approved rules and candidate source."));
    }
    if (composer.mode === "draft") {
        const kind = select(Object.keys(data.items), composer.kind);
        const keys = Object.keys(data.items[kind.value]);
        composer.key = keys.includes(composer.key) ? composer.key : keys[0];
        const key = select(keys, composer.key);
        change(kind, "kind"); change(key, "key");
        form.append(field("Configuration type", kind), field("Item to revise", key),
            add(el("details"), el("summary", "Current values"), pre(data.items[composer.kind][composer.key])));
    }
    const task = input(composer.task, true);
    task.maxLength = 6000;
    task.placeholder = composer.mode === "plan" ? "Find the project’s startup command and plan how to verify it."
        : composer.mode === "build" ? "Make the Python service enforce the same ownership check as the Node service."
        : "Describe the exact requirement or field you want to change.";
    task.oninput = () => {composer.task = task.value; send.disabled = !task.value.trim() || !selected || composer.busy;};
    form.append(field("What should the orchestrator do?", task));
    const send = btn(composer.busy ? "Waiting for the orchestrator…" :
        composer.mode === "plan" ? "Request plan" : composer.mode === "build" ? "Build and verify copy" : "Request draft", async () => {
        if (composer.busy) return;
        composer.busy = true; composer.error = ""; render();
        const timer = setInterval(async () => {
            try {
                const {active} = await request("/progress");
                const status = $("task-status");
                if (status && active?.run === run) status.textContent = active.stage + " · " + active.model;
            } catch { /* The pending submission reports connection failures in the form. */ }
        }, 1200);
        try {
            await request("/task", {method: "POST", headers: {"Content-Type": "application/json"},
                body: JSON.stringify({task: composer.task, mode: composer.mode, key: composer.key,
                    kind: composer.kind, lane: composer.lane, worker: composer.worker})});
            composer.task = "";
            session = await request("/session");
        } catch (error) {
            composer.error = error.message;
        } finally {
            clearInterval(timer);
            composer.busy = false; render();
        }
    });
    send.disabled = composer.busy || !selected || !task.value.trim();
    for (const control of form.querySelectorAll("input,select,textarea")) control.disabled = composer.busy;
    form.append(send, el("p", composer.error, "bad"));
    if (composer.busy) {
        const status = el("p", "Submitting your request…");
        status.id = "task-status"; status.setAttribute("role", "status"); form.append(status);
    }
    const results = card("Task results");
    if (!session.recent.length) {
        results.append(el("p", "Submitted plans, drafts and gate results appear here."));
        if (data.names.includes("false-green")) results.append(el("h3", "Try the chat repair"),
            el("p", "A sample chat service fails its ownership check. Review the proposed task, pick a worker and watch the gate verify its fix."),
            btn("Set up example task", () => {location.href = "/?run=false-green&exercise=repair#Tasks";}));
    }
    for (const item of session.recent) {
        const block = add(el("details"), el("summary", item.task), el("p", item.model, "meta"), pre(item.answer));
        block.open = item === session.recent[0];
        for (const [name, url] of Object.entries(item.links || {})) block.append(link(name, url));
        if (item.draft_id) block.append(btn("Review proposed change", async () => {
            draft = await act("reopen", {id: item.draft_id});
            selection = draft;
            data = await request("/api");
            navigate("Configuration");
        }));
        results.append(block);
    }
    view.append(add(el("div", null, "task-layout"), form, results));
}
const tabNames = {Project: "Task", Enforcer: "Rule checker", Logic: "Rules and proof", "Contract map": "Rule map",
    Configuration: "Rule changes", MCP: "Connector", Memory: "Agent memory", Decision: "Recovery advice"};
const vocabulary = {
    "Task": "One thing you want done in the project folder. It goes Plan, Approve, Build, Check.",
    "Planner": "The model that reads the project, answers you and writes the plan. It cannot change files.",
    "Builder": "The model that changes files after you approve. It can write only the files the plan lists.",
    "Plan": "Goal, steps, the exact files that may change, and how to tell it is done.",
    "Approve": "Your go-ahead for one plan. A changed plan needs a new approval.",
    "Check command": "A command the harness runs itself after the build. The agent’s word is not taken for it.",
    "Refused": "The agent tried something outside the rules of the turn and the harness said no.",
    "Undone": "A file changed outside the approved list and the harness put it back. The agent’s version is kept in the records.",
    "Sealed rules": "Optional. A reviewed, fingerprinted set of checks the builder cannot edit, run by the rule checker after the build.",
    "Records": "The folder outside the project where plans, approvals, logs and undone files are kept.",
    "Round": "One pass from a plan to its outcome. A new plan starts a new round. The conversation folds by round.",
    "Automatic mode": "One pass without you. The harness approves the plan, runs the build and the check, and stops with the result.",
    "Goal mode": "Automatic mode repeated. After a failed check the planner gets the check output and plans again, until the check passes or the build attempts are used. The same failure four times stops the run."
};
function accountsView(view) {
    const intro = card("Accounts");
    intro.append(el("p", "Each model runs in its vendor’s own command-line program under your subscription. Sign-in happens there, in your browser. The harness never sees a password or key."));
    const list = el("div"), note = el("p", "", "bad");
    const again = btn("Check again", () => load(true));
    intro.append(again, note);
    view.append(intro, list);
    async function load(fresh) {
        again.disabled = true; note.textContent = "";
        try {
            const result = await request("/accounts" + (fresh ? "?fresh=1" : ""));
            list.replaceChildren(...result.providers.map(p => {
                const c = card(p.name);
                const state = !p.installed ? "Not installed" : p.signed_in === true ? "Signed in" : p.signed_in === false ? "Not signed in" : "Installed";
                c.append(el("p", state, p.signed_in === true ? "good" : p.installed && p.signed_in !== false ? "" : "bad"),
                    el("p", p.detail), el("p", "Used for: " + p.models.join(", "), "meta"));
                if (p.limits) c.append(add(el("details"), el("summary", "Usage limits"), pre(p.limits)));
                if (p.installed) c.append(btn(p.signed_in ? "Sign in again with your " + p.account : "Sign in with your " + p.account, async () => {
                    try {
                        const started = await request("/login", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({provider: p.id})});
                        note.textContent = "A window opened running “" + started.started + "”. Finish in the browser, then choose Check again.";
                        note.className = "";
                    } catch (e) {note.textContent = e.message; note.className = "bad";}
                }));
                return c;
            }));
        } catch (e) {note.textContent = e.message;}
        finally {again.disabled = false;}
    }
    list.append(el("p", "Checking the installed programs…"));
    load(false);
}
function glossary(fields) {
    return add(el("dl", null, "glossary"), ...Object.entries(fields).flatMap(([term, meaning]) =>
        [el("dt", term), el("dd", meaning)]));
}
function pageGuide() {
    const panel = $("guide");
    panel.replaceChildren();
    const page = guide[tab];
    if (!page || ["Enforcer","Project","Accounts","Help"].includes(tab)) return;
    panel.append(el("p", "Built-in example · this page does not show your task. It demonstrates the rule checker on the recorded example chosen at the top right. Your task is under “Your task” in the Under the hood menu.", "example-banner"));
    const fields = add(el("details"), el("summary", "What the fields mean"), glossary(page.fields));
    fields.open = true;
    panel.append(add(el("div", null, "page-guide"), el("h2", page.title), el("p", page.use), fields));
}
function help(view) {
    const words = card("The words this harness uses");
    words.append(glossary(vocabulary));
    const cli = card("The same task in the terminal");
    cli.append(el("p", "Run ehar in a shell. The terminal and this page show the same task. You can approve a plan in either."), pre("ehar"));
    const away = card("Running without you");
    away.append(el("p", "Choose “How it runs” above the message box, or type /auto REQUEST or /goal N REQUEST in the terminal (N is the most build attempts, REQUEST is what you want done). The harness then takes the routine decisions from a fixed table: approve the plan, prepare and attach sealed rules when the task requires them, run the build, run the check. The check command and the sealed rules decide whether the work is done, never the agent."),
        el("p", "In goal mode the check command is fixed after the first plan, so a later plan cannot make a failing check easier. A failed provider turn is retried after a wait. The run stops and waits for you when the attempts are used, when the same failure returns four times, or when no safe step is left. The browser and the terminal may both be closed. The run needs only the harness itself to stay running."));
    view.append(words);
    view.append(away);
    view.append(cli);
}
function track(states, current) {
    return add(el("div", null, "track"), ...states.map(s => el(current === s ? "strong" : "span", s)));
}
function terminalControl(taskId) {
    const result=el("span","","terminal-result");
    result.setAttribute("role","status");
    const button=btn("Open this task in the terminal",async()=>{
        button.disabled=true;
        result.textContent="Opening the terminal…";
        try {
            const opened=await request("/terminal",{method:"POST",headers:{"Content-Type":"application/json"},
                body:JSON.stringify({id:taskId() || null})});
            result.textContent="Terminal launched · PID "+opened.pid;
        } catch(e) {
            if(e.message==="Unknown path") {
                const h=await request("/health");
                const quote=s=>"'"+s.replaceAll("'","''")+"'";
                result.textContent="This controller predates terminal launch. Open PowerShell and run ehar --project "+quote(h.project)+" --workspace "+quote(h.workspace)+" --demo "+quote(h.demo);
            } else result.textContent=e.message;
        } finally {button.disabled=false;}
    });
    return add(el("div",null,"terminal-control"),button,result);
}
function enforcer(v) {
    const live = card("Current project gate"), folder = el("p", "", "meta"), gate = el("h3");
    const detail = el("p"), activity = el("p"), heartbeat = el("p", "", "meta"), artifacts = el("div");
    const task = el("details"), description = el("p", "", "task-text");
    task.append(el("summary","Task description"),description);
    const open = btn("Open project",()=>navigate("Project"));
    live.append(folder,task,gate,detail,activity,heartbeat,artifacts,open,terminalControl(()=>selectedProjectTask));
    gate.textContent="Connecting to project controller…";
    const dependencies=card("Gate dependencies"),ruleDiagram=el("div");
    dependencies.append(ruleDiagram);v.append(live,dependencies);
    async function pollGate() {
        if (!v.contains(live)) return;
        try {
            const url="/project?rules=1"+(selectedProjectTask?"&id="+encodeURIComponent(selectedProjectTask):"");
            const response=await fetch(url,{cache:"no-store"});
            if(!response.ok) throw Error(response.statusText);
            const snapshot=await response.json();
            if(!v.contains(live)) return;
            const j=snapshot.job, progress=projectProgress(j);
            folder.textContent=snapshot.project;
            task.hidden=!j;description.textContent=j?.task || "";
            gate.textContent=projectGate(j);
            if(j?.rule_error)ruleDiagram.textContent=j.rule_error;
            else if(typeof drawFlow==="function")drawFlow(ruleDiagram,(j?.rules || []).map(r=>({
                id:r.id,title:r.id,parents:r.parents,status:r.status,detail:r.statement+" · Observer "+r.observer+(r.reason?" · "+r.reason:""),
                tone:r.status==="PASS"?"done":r.status==="Awaiting evidence"?"pending":"blocked"
            })),"Pinned gate rules and prerequisites");
            detail.textContent=j && (!j.authority || !j.pin)
                ? snapshot.capabilities?.includes("bind_gate") && !j.approval ? "To enable sealed verification, open Project setup and attach the authority folder with its approved manifest digest." : "For a sealed verdict, start a task with ehar --project <folder> --authority <sealed-folder> --pin <manifest-SHA256>."
                : j?.authority ? "Pinned authority · "+j.authority : "Open Project to set up a task.";
            activity.textContent=[j?.phase,progress.next,progress.operation || j?.error].filter(Boolean).join(" · ");
            heartbeat.textContent=progress.live;
            open.textContent=j?.phase==="Plan ready" ? "Review plan and start worker in Project" : "Open project activity and controls";
            const links=Object.entries(j?.gate?.links || {});
            const signature=JSON.stringify(links);
            if(artifacts.dataset.signature!==signature) {
                artifacts.dataset.signature=signature;artifacts.replaceChildren(...links.map(([name,url])=>link(name,url)));
            }
        } catch(e) {heartbeat.textContent="Connection lost · retrying. Last displayed status may be stale. "+e.message;}
        if(v.contains(live))setTimeout(pollGate,900);
    }
    pollGate();
    const saved = el("details",null,"card");
    const container=el("div");
    saved.append(el("summary","Inspect recorded evidence · "+run),container);
    v.append(saved);
    saved.ontoggle=()=>work(async()=>{
        if(!saved.open || container.children.length) return;
        container.textContent="Loading recorded evidence…";
        const evidence=await request("/api");
        if(v.contains(saved)) recordedEnforcer(container,evidence);
    });
}
function recordedEnforcer(container,data) {
    const c = data.controller, a = card("LiH verification");
    a.append(track([...new Set(data.steps.flatMap(r => [r.phase, r.next]))], c.phase));
    a.append(table(["Last event", "Actor", "Transition"], c.events.slice(-1).map(e => [e.payload.type, e.id.startsWith("agent:") ? "Implementation agent" : e.payload.type.startsWith("receipt") ? "Receipt worker" : "Gate worker", e.before_phase + " → " + e.after_phase])));
    a.append(table(["Job", "Attempts", "Status", "Evidence"], c.jobs.map(j => [j.kind, j.attempts, j.status, j.kind === "verify" ? link("Gate decision", c.decision_href) : c.receipt_href ? link("Receipt", c.receipt_href) : "Unavailable"])));
    if (!c.receipt_href)
        a.append(el("p", "No receipt recorded."));
    const guards = el("details");
    guards.append(el("summary", "Transition guards and permitted actors"), table(["From", "Event", "Actor / guard", "Next job"], data.steps.map(r => [r.phase, r.event, r.event.startsWith("implementation") ? "Agent · bound completion" : r.event.startsWith("verification") ? "Gate worker · bound gate result" : "Receipt worker · verified decision", r.job || "None"])));
    a.append(guards);
    const b = card("eh job life");
    b.append(track(data.life, c.life?.life_phase), el("p", c.life ? c.life.life_phase + " · main " + c.life.main : "Job-life state unavailable for this run."), table(["Transition", "Guard", ""], Object.entries(data.items.transition).map(([k, x]) => [k + " → " + x.to, x.to === "READING" ? "Existing evidence file" : ["MERGED", "CLOSED"].includes(x.to) ? "Green main" : "Previous phase reached", btn("Draft", () => edit("transition", k))])));
    if (c.life) b.append(el("p", "Ticker · "+c.life.guard+" · next job "+(c.life.next_job||"None")),pre(c.life.event||"No event yet"));
    const t = card("Teeth programs · live sidecar");
    t.append(table(["Rule", "Program", "Does the refusal hold", ""], data.teeth.map(x => [x.id, x.program || "(empty)", x.status === "gap" ? "gap · no program refuses this yet" : x.status, btn("Draft", () => edit("teeth", x.id))])));
    const picker = select(data.names,run);
    picker.onchange=()=>{location.href="/?run="+encodeURIComponent(picker.value)+"#Enforcer";};
    container.replaceChildren(field("Evidence run",picker),a,b,t);
}
function logic(v) {
    const picker = select([data.contract, ...Object.keys(data.items.feature)], feature || data.contract);
    v.append(field("Feature or contract", picker));
    picker.onchange = () => {feature = picker.value; render();};
    if (picker.value !== data.contract) {
        designFeature(v, picker.value);
        return;
    }
    const a = card(data.contract + " · recorded obligations"), search = input(""), detail = card("Rule evidence"), list = el("div", null, "scroll");
    search.type = "search";
    a.append(field("Search obligations", search), list);
    function inspect(r) {
        detail.replaceChildren(el("h2", r.id), el("p", r.statement), el("strong", verdict(r) + " · " + r.reason), el("p", "Prerequisites · " + (r.requires.join(", ") || "None")), el("p", "Blocked by · " + (r.blocked_by.join(", ") || "None")), el("p", "Observer " + r.observer + " · data.lih.check(binding)"), pre(data.bindings.rules[r.id]), btn("Draft law", () => edit("law", r.id)), btn("Draft observer binding", () => edit("observer", r.id)));
        detail.append(link("Observer program", data.programs[r.observer === "subject" ? "subject" : "observer"]), link("Rego predicate", data.programs.predicate), el("h3", "Observed artifacts"), ...data.observations[r.observer].artifacts.map(x => link(x.path, x.href)));
    }
    function rows() {
        list.replaceChildren(table(["Law", "Verdict", "Observer"], [...data.rules].sort((a, b) => Number(b.status !== "PASS") - Number(a.status !== "PASS")).filter(r => (r.id + " " + r.statement).toLowerCase().includes(search.value.toLowerCase())).map(r => [btn(r.id, () => inspect(r)), verdict(r), r.observer])));
    }
    search.oninput = rows;
    rows();
    inspect(blockers()[0] || data.rules[0]);
    v.append(add(el("div", null, "columns"), a, detail));
}
function designFeature(v, chosen) {
    const b = card(data.items.feature[chosen].title + " · taskboard design preview"), out = el("div");
    b.append(el("p","Sealed map "+data.map_pin,"meta"),btn("Draft feature", () => edit("feature", chosen)), out);
    v.append(b);
    const generation = frame;
    async function load() {
        feature = chosen;
        out.textContent = "Deriving obligations…";
        const work = await act("feature", { key: chosen });
        if (frame !== generation || feature !== chosen)
            return;
        const laws = Object.keys(data.items["map-law"]).filter(law => Object.values(work.matrix).some(row => row[law]));
        const matrix = table(["Feature", ...laws], Object.entries(work.matrix).map(([name, row]) =>
            [name, ...laws.map(law => row[law]?.Unverified || "")]));
        const matches = work.obligations.filter(o => o.feature === chosen || !o.feature);
        const search = input(""), list = el("div", null, "scroll"), detail = card("Obligation");
        search.type = "search";
        function inspect(o) {
            detail.replaceChildren(el("h3", o.id), el("p", data.items["map-law"][o.law].statement),
                el("p", "Measure " + o.measure + " · Rego predicate " + o.predicate),
                el("p", "Prerequisites · " + (o.requires.join(", ") || "None")),
                el("p", "Unverified · no observation was collected for this map in the selected chat run."),
                btn("Draft map law", () => edit("map-law", o.law)));
        }
        function showRows() {
            const rows = matches.filter(o => o.id.toLowerCase().includes(search.value.toLowerCase()));
            list.replaceChildren(table(["Element", "Applicable law"], rows.map(o =>
                [o.element, btn(o.law, () => inspect(o))])));
        }
        search.oninput = showRows;
        showRows();
        if (matches.length) inspect(matches[0]);
        out.replaceChildren(el("p", "Derived scope · " + work.scope_globs.join(", ")),
            add(el("details"), el("summary", "Feature-by-law matrix"), add(el("div",null,"scroll"),matrix)),
            field("Search obligations", search), add(el("div",null,"columns"),list,detail));
    }
    work(load);
}
function impact(p) {
    const summary = card(p.decision);
    summary.append(el("p", p.reason), el("p", "Preview against " + p.base, "meta"));
    for (const error of p.errors) summary.append(el("p",error,"bad"));
    const issues = p.obligations;
    if (issues.length && typeof issues[0] === "string")
        summary.append(el("h3","Affected obligations"),el("p",issues.join(", ")));
    else if (issues.some(x=>x.feature))
        summary.append(table(["Feature","Added obligations","Removed obligations"],issues.map(x=>[x.feature,x.added.length,x.removed.length])));
    else if (issues.length)
        summary.append(table(["Program","Verdict"],issues.map(x=>[x.program || "(empty)",x.status])));
    if (p.jobs.some(x=>x.run))
        summary.append(table(["Recorded input","Preview verdict","Next action"],p.jobs.map(x=>[x.run,x.verify?"Allow":"Block",x.next])));
    else if (p.jobs.some(x=>x.scenario))
        summary.append(table(["Scenario","Base phase","Proposed phase","Scheduled jobs"],p.jobs.map(x=>[x.scenario,x.before.phase,x.after.phase,x.after.jobs.join(", ")])));
    if (p.rights.some(x=>x.feature))
        summary.append(table(["Feature","Write access added","Write access removed"],p.rights.map(x=>[x.feature,x.added.join(", "),x.removed.join(", ")])));
    summary.append(add(el("details"),el("summary","Full comparison, including jobs and rights"),pre(p)));
    return summary;
}
function config(v) {
    const a = card("Live configuration · authority drafts");
    v.append(a);
    const policy = el("input");
    policy.type = "checkbox";
    policy.checked = data.auto_seal;
    policy.onchange = () => work(async () => {
        await act("policy", { enabled: policy.checked, base: data.base });
        await refresh();
    });
    a.append(field("Automatically seal validated tightenings on save", policy));
    const drafts = data.drafts.filter(d => Object.keys(data.identity).every(k => data.identity[k] === d.identity[k]));
    if (drafts.length)
        a.append(table(["Saved draft", "Proposed by", "Base", ""], drafts.map(d => [d.kind + " / " + d.key, d.proposed_by || "Operator", d.base.slice(0, 12), btn("Reopen", () => {
                draft = d;
                selection = d;
                render();
            })])));
    const kind = select(Object.keys(data.items), selection?.kind || "law");
    let keys = Object.keys(data.items[kind.value]);
    const key = select(keys, selection?.key || keys[0]);
    kind.onchange = () => edit(kind.value, Object.keys(data.items[kind.value])[0]);
    key.onchange = () => edit(kind.value, key.value);
    a.append(field("Item type", kind), field("Item", key), el("p", "Current editing pin · " + data.base, "meta"));
    const before = draft?.before || data.items[kind.value][key.value], after = draft?.after || before, form = card("Proposed version"), values = {};
    const fields = { ...after };
    if (kind.value === "feature")
        for (const k of ["depends_on", "extends"])
            fields[k] ??= [];
    for (const [k, val] of Object.entries(fields)) {
        const multi = (k === "requires" && kind.value === "law") || ["depends_on", "extends"].includes(k);
        if (multi) {
            const n = select(Object.keys(data.items[kind.value]).filter(x => x !== key.value));
            n.multiple = true;
            n.size = 5;
            for (const o of n.options)
                o.selected = val.includes(o.value);
            values[k] = () => Array.from(n.selectedOptions, o => o.value);
            form.append(field(k, n));
            continue;
        }
        const choices = k === "to" ? data.life : k === "observer" ? Object.keys(data.observations) : null;
        const n = choices ? select(choices, val) : input(typeof val === "string" ? val : json(val), typeof val === "object");
        if (k === "id" || k === "from")
            n.readOnly = true;
        values[k] = () => typeof val === "string" ? n.value : JSON.parse(n.value);
        form.append(field(k, n));
    }
    a.append(add(el("div", null, "columns"), add(card("Sealed / base version"), pre(before)), form));
    const out = el("div");
    async function save() {
        const proposed = Object.fromEntries(Object.entries(values).map(([k, read]) => [k, read()]));
        const pinBefore = data.base;
        // A new save always starts from the current pin. An older draft's base is history.
        draft = await act("save", {
            kind: kind.value, key: key.value, base: data.base, after: proposed
        });
        selection = draft;
        await refresh();
        if (draft.error)
            $("feedback").textContent = "Saved. Automatic sealing was refused · " + draft.error;
        else if (data.base !== pinBefore) {
            $("feedback").textContent = "Sealed tightening · " + data.base;
            draft = null;
            render();
        }
    }
    a.append(btn("Save draft", save));
    if (draft) {
        a.append(btn("Preview saved draft", async () => {
            const reviewed = {id: draft.id, base: draft.base};
            const p = await act("preview", reviewed);
            async function decide(extra) {
                const res = await act("approve", {...reviewed, ...extra});
                const sealed = res.version !== reviewed.base;
                if (sealed) { draft = null; selection = null; }
                await refresh();
                $("feedback").textContent = res.decision + " · " + res.version;
            }
            out.replaceChildren(impact(p), btn(p.decision === "Eligible tightening" ? "Seal reviewed tightening" : "Record review hold", () => decide({})));
            if (p.override_available) {
                // Only a person at this page can seal a change that removes or loosens something.
                const accept = el("input");
                accept.type = "checkbox";
                const seal = btn("Seal as operator override", () => decide({override: true}));
                seal.disabled = true;
                accept.onchange = () => { seal.disabled = !accept.checked; };
                out.append(field("I read the impact above. Seal this change although it is not a pure tightening", accept), seal);
            }
            out.scrollIntoView({block:"center"});
        }), el("p", "Review applies to saved draft " + draft.id, "meta"));
    }
    a.append(out);
    if (data.decisions.length)
        a.append(el("h3", "Recorded decisions"), table(["Draft", "Base", "Decision", "Version"], data.decisions.map(row => row.map((s, i) => i === 2 ? s : s.slice(0, 14)))));
}
function memoryView(v) {
    const a = card("Startup injection"), last = data.activity.memory?.at(-1), lines = input(last?.lines.join("\n") || "", true), budget = input(last?.budget ?? 2800), packet = {};
    a.append(el("p", "Decay · " + Object.entries(data.decay).map(([k, x]) => k + " " + x).join(" · ")), field("Startup text", lines), field("Character budget · five physical lines", budget));
    const active = data.activity.memory?.filter(m => m.accepted).at(-1);
    a.append(el("h3", "Last accepted startup injection"), pre(active ? active.lines.join("\n") : "No accepted injection for this run."));
    const b = card("Handoff packet");
    for (const k of data.handoff_fields) {
        const n = input(last?.packet[k] || "");
        packet[k] = n;
        b.append(field(k, n));
    }
    v.append(a, b, btn("Check injection and handoff", async () => {
        await act("memory", {
            lines: [lines.value], budget: Number(budget.value), packet: Object.fromEntries(Object.entries(packet).map(([k, n]) => [k, n.value]))
        });
        await refresh();
    }));
    if (last)
        v.append(el("h3", last.accepted ? "Injection accepted" : "Entire injection refused"), pre(last), el("p", last.handoff.started ? "Handoff complete" : "Held · missing " + last.handoff.missing.join(", ")));
    else
        v.append(el("p", "No startup injection or handoff recorded for this run."));
    const store = card("Memory store · kept by the harness");
    const when = stamp => stamp == null ? "never" : new Date(stamp * 1000).toLocaleString();
    const items = data.memory_items || [];
    store.append(items.length ? table(["Class", "Text", "Admitted by", "Expires", ""], items.map(x => [x["class"], x.text, x.admitted_by, when(x.expires),
        btn("Forget", async () => { await act("memory-forget", {id: x.id}); await refresh(); })])) : el("p", "No item is stored."));
    const start = data.memory_startup || {lines: [], omitted: 0};
    store.append(el("h3", "The five lines a session starts with"), pre(start.error ? "Refused · " + start.error : start.lines.join("\n") || "Nothing to inject."),
        el("p", start.omitted ? start.omitted + " live item(s) do not fit in five lines and are not injected." : "Every live item fits.", "meta"));
    const note = input(""), cls = select(["Let the decision model choose", ...Object.keys(data.decay)]);
    store.append(field("New item · one line", note), field("Class", cls), btn("Admit", async () => {
        const res = await act("memory-admit", cls.selectedIndex ? {text: note.value, "class": cls.value} : {text: note.value});
        await refresh();
        $("feedback").textContent = res.stored ? "Stored as " + res["class"] + " · decay " + res.decay : "Not stored · " + res.reason;
    }));
    const offered = (data.activity["memory-draft"] || []).filter(d => !items.some(x => x.text === d.text));
    if (offered.length)
        store.append(el("h3", "Offered by an agent · not stored"), table(["Text", "From", ""], offered.map(d => [d.text, d.proposed_by, btn("Use", () => { note.value = d.text; note.focus(); })])));
    const life = data.memory_lifetimes || {};
    for (const speed of ["slow", "hours"]) {
        const hours = input(String(Math.round((life[speed] || 0) / 360) / 10));
        store.append(field("Lifetime of " + speed + " classes in hours · " + Object.entries(data.decay).filter(([, s]) => s === speed).map(([k]) => k).join(", "), hours),
            btn("Set " + speed + " lifetime", async () => { await act("memory-lifetime", {speed, seconds: Number(hours.value) * 3600}); await refresh(); }));
    }
    v.append(store);
}
function mcp(v) {
    const a = card("Agent interface · call and run_pipeline");
    a.append(table(["Route", "Seal", "Execution"], Object.entries(data.routes).map(([k, r]) => [k, r.sealed ? "Sealed" : "Draft", r.reader ? r.reader + " · active build" : r.child ? "Local fixture process" : "Configured fixture result"])), table(["Pipeline", "Seal", "Source"], Object.entries(data.pipelines).map(([k, p]) => [k, p.sealed ? "Sealed" : "Draft", p.steps ? p.steps.join(" → ") : "Configured fixture result"])));
    const name = input("chat.read"), steps = input("read,gate");
    async function probe(args) {
        await act("mcp", args);
        await refresh();
    }
    a.append(field("Intent or pipeline ID", name), btn("Call", () => probe({
        tool: "call", intent: name.value, payload: { echo: "Operator probe" }
    })), btn("Run pipeline", () => probe({ tool: "run_pipeline", id: name.value })), field("Chain steps", steps), btn("Request chain", () => probe({ tool: "request_chain", steps: steps.value.split(",").map(x => x.trim()) })), el("h3", "Requests, misses and draft chains"), pre(data.activity.mcp || []));
    v.append(a);
}
function decide(v) {
    const a = card("Consultant"), last = data.activity.decision?.at(-1), cat = select(Object.keys(data.catalogs), last?.catalog || "rego-unknown"), settings = {}, options = el("div");
    function choices() {
        options.replaceChildren(table(["Option", "Enforce"], data.catalogs[cat.value].map(o => [o.id, o.enforce ? "Yes" : "No"])));
    }
    choices();
    cat.onchange = choices;
    a.append(field("Active catalog", cat), options);
    const situation = input(last?.result.situation || "", true);
    situation.maxLength = 1600;
    a.append(field("Situation", situation, "Describe the decision for the local CPU model. Leave blank to use the recorded run phase."));
    for (const k of ["prior", "margin", "threshold"]) {
        settings[k] = input(last?.[k] ?? 0);
        a.append(field(k, settings[k]));
    }
    async function check(cpu) {
        await act("decision", {
            catalog: cat.value, cpu, situation: situation.value, ...Object.fromEntries(Object.entries(settings).map(([k, n]) => [k, n.value]))
        });
        await refresh();
    }
    a.append(btn("Consult with no scores", () => check(false)), btn("Run frozen CPU readout", () => check(true)));
    if (last) {
        a.append(el("h3", last.result.selected_option ?? "Shared hold · abstained"));
        if (last.result.probabilities) a.append(table(["Option", "CPU probability"], Object.entries(last.result.probabilities)
            .map(([option, p]) => [option, (100*p).toFixed(1) + "%"])));
        a.append(pre(last));
    }
    else
        a.append(el("p", "No consultant measurement for this run."));
    v.append(a);
}
window.addEventListener("message", event => {
    if (event.origin === location.origin && event.source === document.querySelector("#view iframe")?.contentWindow &&
        event.data?.run === data.identity.run_id && Object.hasOwn(data.items.law,event.data.rule)) edit("law",event.data.rule);
});
$("refresh").onclick = () => work(refresh);
work(refresh);
