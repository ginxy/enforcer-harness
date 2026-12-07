"use strict";

// Under the hood, for the task chosen on the Task page. Every page starts with one sentence that says what it shows.
const insideTabs = {
    "Inside rules": ["Rules in force", "What the agents may and may not do in this task right now, and what checks the result must pass."],
    "Inside decisions": ["What the agents did", "Every tool an agent used in this task, and every one the harness refused or undid."],
    "Inside connector": ["Connector (MCP)", "The small tool server the harness gives each agent, what the agent can ask it, and every call made in this task."],
    "Inside memory": ["Memory and lean-ctx", "What an agent knows when a turn starts, what you can make it remember, and what lean-ctx does here."]
};

function insideView(view, tab) {
    const [title, about] = insideTabs[tab];
    const head = el("section", null, "card inside-head"), which = el("p", "", "inside-task"), body = el("div");
    head.append(el("h1", title), el("p", about, "inside-about"), which);
    view.append(head, body);
    let drawn = "";
    const when = stamp => new Date(stamp * 1000).toLocaleTimeString();
    const day = stamp => new Date(stamp * 1000).toLocaleString();
    function rows(pairs) {
        return add(el("dl", null, "inside-rows"), ...pairs.flatMap(([name, value]) =>
            [el("dt", name), value instanceof Node ? add(el("dd"), value) : el("dd", value)]));
    }
    function fold(label, text) {return add(el("details"), el("summary", label), el("p", text, "meta"));}
    function section(name, ...nodes) {return add(card(name), ...nodes);}
    function mark(text, tone) {return el("span", text, "inside-mark " + tone);}

    function rules(d) {
        const j = d.job, t = d.current;
        const state = el("p", !t ? "No agent has worked on this task yet. The rules appear with the first turn." :
            j.busy ? t.agent + " is working right now in a turn that " + (t.writing ? "may change files." : "may only read.") :
            "No agent is working right now. These are the rules of the last turn (" + t.agent + ", " + day(t.started) + ").");
        const turn = section("Rules of this turn", state);
        if (t) turn.append(rows([
            ["Files it may change", t.writing ? (t.files.join("\n") || "None") : "None. This is a read-only turn: planning or answering."],
            ["Commands it may run", add(el("div"), el("p", "Only commands that look and change nothing" + (t.writing && t.check ? ", plus the check command of the plan." : ".")),
                fold("The look-only commands", d.fixed.look.join(", ") + "\ngit only with: " + d.fixed.git.join(", ")),
                ...(t.writing && t.check ? [fold("The check command", t.check)] : []))],
            ["Connectors it may use", t.connectors.join(", ") || "None"],
            ["Helper agents", "Allowed. They work under the same rules."],
            ["Everything else", "Refused: any other file, any other command, tools the harness does not know, writes that name no file."]
        ]));
        const cli = t?.cli || "";
        const guards = section("The three safeguards", table(["Safeguard", "What it does", "In this task"], [
            ["1 · Rules of the turn", "Every tool request of the agent is judged before it runs.",
                mark(d.counts.Tool + " allowed · " + d.counts["Tool refused"] + " refused", d.counts["Tool refused"] ? "warn" : "ok")],
            ["2 · Before-tool hook", "A second gate inside the agent’s own program, for programs that do not ask before every edit.",
                !t ? "—" : ["agy", "claude"].includes(cli) ? mark("Active for " + cli, "ok") : mark("Not needed · " + cli + " asks before every edit and command", "off")],
            ["3 · Record and undo", "The project is recorded before each turn. Any change outside the approved files is put back afterwards.",
                mark(d.snapshots ? d.counts.Undone + " changes put back" : "No record yet", d.counts.Undone ? "warn" : d.snapshots ? "ok" : "off")]
        ]));
        const sealed = section("Checks the result must pass");
        sealed.append(rows([
            ["Check command", j.check ? add(el("div"), el("p", "The harness runs it itself after the build. The agent’s word is not taken for it."), fold("Show the command", j.check)) : "None set for this task."],
            ["Sealed rules", j.authority ? "Attached · " + (j.gate ? "last verdict: " + (j.gate === "DONE" ? "passed" : j.gate) : "not verified yet") :
                "None. This task is judged by the check command only. Sealed rules are an optional, fingerprinted set of checks the builder cannot edit."]
        ]));
        if (d.sealed_error) sealed.append(el("p", d.sealed_error, "bad"));
        if (d.sealed.length) {
            sealed.append(table(["Rule", "What it demands", "Checked by", "Result"], d.sealed.map(r =>
                [r.id, r.statement, r.observer, mark(r.status === "PASS" ? "Passed" : r.status === "Awaiting evidence" ? "Not checked yet" : r.status + (r.reason ? " · " + r.reason : ""),
                    r.status === "PASS" ? "ok" : r.status === "Awaiting evidence" ? "off" : "bad")])),
                fold("Where the sealed rules are stored", j.authority + "\nFingerprint " + j.pin));
        }
        const all = section("Every turn of this task", d.turns.length ? table(["When", "Agent", "Kind of turn", "Files it could change"],
            d.turns.slice().reverse().map(x => [day(x.started), x.agent + " · " + x.model, x.writing ? "Build (may write)" : "Plan or answer (read-only)", x.files.join(", ") || "None"])) :
            el("p", "No turn yet."));
        return [turn, guards, sealed, all];
    }

    function decisions(d) {
        const c = d.counts, tiles = add(el("div", null, "inside-tiles"),
            ...[["Allowed", c.Tool, "ok"], ["Refused", c["Tool refused"], c["Tool refused"] ? "warn" : "ok"], ["Put back", c.Undone, c.Undone ? "warn" : "ok"], ["Connector calls", c.Connector, "off"]]
                .map(([name, n, tone]) => add(el("div", null, "inside-tile " + tone), el("strong", String(n)), el("span", name))));
        const explain = el("p", "Allowed: a tool the agent used. Refused: the harness said no before it ran. Put back: a file changed outside the approved list and was restored.");
        const only = el("select");
        only.append(new Option("Show everything", ""), new Option("Only refused and put back", "bad"));
        only.value = insideView.filter || "";
        only.onchange = () => {insideView.filter = only.value; drawn = ""; load();};
        const shown = d.decisions.filter(x => !only.value || x.kind === "Tool refused" || x.kind === "Undone").reverse();
        const names = {Tool: "Allowed", "Tool refused": "Refused", Undone: "Put back", Connector: "Connector"};
        const list = shown.length ? table(["When", "", "What"], shown.slice(0, 200).map(x =>
            [when(x.stamp), mark(names[x.kind], x.kind === "Tool" ? "ok" : x.kind === "Connector" ? "off" : "warn"), x.text])) :
            el("p", only.value ? "Nothing was refused or put back in this task." : "No agent has used a tool in this task yet.");
        const own = (d.automatic || []).slice().reverse();
        const steps = own.length ? table(["When", "What the harness decided"], own.map(x => [when(x.stamp), x.text.replace(/^Automatic (decision|mode|retry) ?·? ?/, m => m.includes("retry") ? "Retry " : "")])) :
            el("p", "Nothing yet. In automatic and goal mode the harness approves plans, attaches sealed rules and sends failures back to the planner by itself. Each of those steps is listed here with its reason.");
        return [section("In this task", tiles, explain),
            section("Decisions the harness took for you" + (d.mode?.mode ? " · " + (d.mode.mode === "goal" ? "goal mode" : "automatic mode") : ""), steps),
            section("The list, newest first", only, list)];
    }

    function connector(d) {
        const k = d.connector;
        const what = section("What it is", el("p", "The connector is a tool server named eh. The harness starts it for every agent session, using the MCP protocol. Through it an agent can ask the harness for the things listed below and nothing else. It cannot change files."),
            el("p", k.offered ? "Given to every agent session started from this window." : "Not configured in this window, so agents here work without it.", k.offered ? "good" : "bad"));
        const routes = section("What an agent can ask for", table(["Request", "What comes back", "In this task"], k.routes.map(r =>
            [r.intent, r.about, r.works ? mark("Available", "ok") : r.sealed ? mark("Needs sealed rules", "off") : mark("Always refused", "off")])));
        const calls = section("Calls in this task",
            el("p", "The harness itself used the plan request " + k.handovers + " time" + (k.handovers === 1 ? "" : "s") + ": before each build it reads the plan back and starts the builder only if it is exactly the plan you approved."),
            k.calls.length ? table(["When", "Call and outcome"], k.calls.slice().reverse().map(x => [when(x.stamp), x.text])) :
                el("p", "No agent has called the connector in this task. Agent calls are recorded from 7 December 2026 on; earlier ones were not."));
        return [what, routes, calls];
    }

    function memoryPage(d) {
        const j = d.job, m = d.memory;
        const own = section("1 · Its own conversation",
            el("p", "Within a task each agent continues its own session in its own program. It still knows what it read and said in earlier turns of this task. A new task starts a new conversation."),
            d.sessions.length ? table(["Agent", "Conversation it will continue"], d.sessions.map(s => [s.agent, s.session])) : el("p", "No conversation is stored for this task yet."));
        const plan = section("2 · Notes in the plan",
            el("p", "The planner may put up to five short notes for the builder into the plan. They travel with the approved plan."),
            j.memory.length ? add(el("ul"), ...j.memory.map(x => el("li", x))) : el("p", "The current plan carries no notes."));
        const note = input(""), cls = el("select"), status = el("p", "", "bad");
        const classes = {instruction: "A standing rule · never expires", decision: "A decision already made · expires slowly", lesson: "A lesson from a failure · expires slowly", state: "True for the next hours only"};
        for (const [id, label] of Object.entries(classes)) cls.add(new Option(label, id));
        note.maxLength = 400; note.className = "inside-wide"; note.placeholder = "One line, for example: Never rename atoms in an existing scene.";
        const keep = btn("Remember this", async () => {
            status.textContent = "";
            try {
                await act("memory-admit", {text: note.value, "class": cls.value});
                note.value = ""; drawn = ""; await load();
            } catch (e) {status.textContent = e.message;}
        });
        const standing = section("3 · Standing notes · the harness memory",
            el("p", "Lines you want every agent to know in every task of this project. The first five are put at the start of each planner and builder turn."),
            m.items.length ? table(["Note", "Kind", "Added by", "Expires", ""], m.items.map(x => [x.text, x["class"], x.admitted_by, x.expires == null ? "Never" : day(x.expires),
                btn("Forget", async () => {await act("memory-forget", {id: x.id}); drawn = ""; await load();})])) :
                el("p", "Nothing is stored. Until you add a note here, agents start each new task knowing only the task text.", "inside-empty"),
            m.startup.error ? el("p", "These notes are not given to agents: " + m.startup.error, "bad") :
                m.startup.omitted ? el("p", m.startup.omitted + " note(s) do not fit into the five lines and are not given to agents.", "bad") : el("span"),
            field("New note", note), field("Kind", cls), keep, status);
        const l = d.lean;
        const lean = section("lean-ctx",
            el("p", l.installed ? "Installed." : "Not installed. The builder cannot be started without it.", l.installed ? "good" : "bad"),
            rows([
                ["What it does here", "It reads files back for the harness. Before each build the approved plan is read back through it and compared with what you approved (" + l.handovers + " time" + (l.handovers === 1 ? "" : "s") + " in this task). " +
                    (l.sources ? "It also serves the files the sealed rules cover to the agent." : "With sealed rules attached it also serves the covered files to the agent.")],
                ["What it does not do", "It does not shorten prompts and it does not keep agent memory in this harness. Each agent’s own program manages its conversation. Memory is the three things above."],
                ["Program", l.binary || "—"]
            ]));
        return [section("What an agent knows when a turn starts", el("p", "Three things, plus the task text and the plan.")), own, plan, standing, lean];
    }

    async function load() {
        if (!view.contains(head)) return;
        try {
            const response = await fetch("/inside" + (selectedProjectTask ? "?id=" + encodeURIComponent(selectedProjectTask) : ""), {cache: "no-store"});
            const d = await response.json();
            if (!response.ok) throw Error(d.error);
            if (!view.contains(head)) return;
            const signature = JSON.stringify([d.job?.id, d.job?.phase, d.decisions?.length, d.automatic?.length, d.turns?.length, d.memory.items.length, d.sealed, d.sessions]);
            if (signature === drawn) return;
            // Do not redraw under the operator's hands while a note is being typed.
            if (drawn && body.contains(document.activeElement) && ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
            drawn = signature;
            const j = d.job;
            which.replaceChildren();
            if (!j) {
                which.textContent = "No task yet. Start one on the Task page.";
                body.replaceChildren(...(tab === "Inside memory" ? memoryPage({...d, job: {memory: []}, sessions: [], lean: {installed: true, handovers: 0, binary: ""}}).slice(3, 4) : []));
                return;
            }
            const text = j.task.replace(/\s+/g, " ").trim();
            which.append(el("strong", "Task: "), (text.length > 110 ? text.slice(0, 109) + "…" : text) + " · " + projectLabel(j.phase) + " ",
                btn("Open the task", () => navigate("Project")));
            const pages = {"Inside rules": rules, "Inside decisions": decisions, "Inside connector": connector, "Inside memory": memoryPage};
            body.replaceChildren(...pages[tab](d));
        } catch (e) {which.textContent = "The harness did not answer · retrying. " + e.message;}
    }
    async function watch() {
        await load();
        if (view.contains(head)) setTimeout(watch, 2000);
    }
    watch();
}
