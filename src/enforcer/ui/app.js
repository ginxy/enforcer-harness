(() => {
  "use strict";

  const token = document.body.dataset.token || "";
  const headers = () => ({ "Content-Type": "application/json", "X-Enforcer-Token": token });
  const $ = (s) => document.querySelector(s);
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  const fmtTime = (ts) => (ts ? new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "");

  const LANES = [
    ["neon", "Neon Orchestrator (agy)"],
    ["opus-google", "Opus 5.5 via Antigravity (agy)"],
    ["agy-sonnet", "Sonnet 5.5 via Antigravity (agy)"],
    ["codex", "Codex (ChatGPT)"],
    ["grok", "Grok (xAI)"],
    ["opus", "Opus (Claude sub)"],
  ];
  const WORKERS = [
    ["neon-worker", "Gemini 4 Neon (agy)"],
    ["opus-google", "Opus 5.5 via Antigravity (agy)"],
    ["agy-sonnet", "Sonnet 5.5 via Antigravity (agy)"],
    ["codex", "Codex (ChatGPT)"],
    ["grok", "Grok (xAI)"],
    ["opus", "Opus (Claude sub)"],
  ];

  let currentTaskId = "";
  let currentTask = null;
  let snapshot = {};
  let composing = false;
  let selectedId = "";
  let requestSeq = 0;
  let voiceFilter = "all";
  let liveStreamBuf = "";
  let statusRefreshTimer = null;

  function fillLaneSelect(sel, rows) {
    sel.replaceChildren();
    for (const [id, label] of rows) {
      const opt = new Option(label, id);
      sel.add(opt);
    }
  }
  fillLaneSelect($("#planner"), LANES);
  fillLaneSelect($("#worker"), WORKERS);

  // Tab switching
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $("#panel-" + btn.dataset.tab).classList.add("active");
      if (btn.dataset.tab === "diff") refreshDiff();
      if (btn.dataset.tab === "safeguards") refreshTeeth();
      if (btn.dataset.tab === "rules") { refreshDrafts(); refreshMcp(); }
      if (btn.dataset.tab === "memory") { refreshMemory($("#mem-query").value); refreshCatalogs(); }
      if (btn.dataset.tab === "accounts") { refreshAccounts(false); refreshAudit(); }
    });
  });

  // Voice filter chips
  document.querySelectorAll("#voice-filters .chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#voice-filters .chip-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      voiceFilter = btn.dataset.voice;
      if (currentTask) renderMessages(currentTask);
    });
  });

  $("#mode").addEventListener("change", () => {
    if ($("#mode").value === "goal") $(".settings").open = true;
    $("#max-rounds-wrap").classList.toggle("hidden", $("#mode").value !== "goal");
  });

  async function getJson(url) {
    const r = await fetch(url, { cache: "no-store" });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
    return data;
  }

  async function postJson(url, body) {
    const r = await fetch(url, { method: "POST", headers: headers(), body: JSON.stringify(body || {}) });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
    return data;
  }

  function scheduleStatusRefresh() {
    clearTimeout(statusRefreshTimer);
    statusRefreshTimer = setTimeout(() => refreshStatus(currentTaskId || ""), 120);
  }

  function computeBanner(task) {
    if (!task) {
      return {
        tone: "you",
        title: "What do you want accomplished?",
        text: "Describe the outcome. Step-by-step mode shows you the plan before any edits.",
        actions: [],
      };
    }
    const p = task.phase;
    const busy = ["Planning", "Discussing", "Executing", "Checking", "Reviewing"].includes(p);
    const auto = task.auto || {};
    const halted = auto.halted && auto.halted.revision === task.revision ? auto.halted.why : "";
    const actions = [];
    const asked = task.asked_programs || [];
    const gateDraft = auto.gate_draft;
    const needGate = (task.gate_required || (task.spec && task.spec.requires_gate)) && !task.authority;

    if (busy) {
      actions.push({ label: "Stop", cls: "danger", fn: () => taskAction("stop") });
      return {
        tone: "work",
        title: `${p} | Round ${task.round || 0}`,
        text: p === "Executing"
          ? `Builder is editing only approved plan files (${((task.spec && task.spec.files) || []).join(", ")}).`
          : p === "Checking"
          ? `Running independent check: ${task.check_cmd || "sealed gate"}`
          : "Read-only turn in progress. Project files cannot change.",
        actions,
      };
    }
    if (halted) {
      actions.push({ label: "Continue Auto", cls: "primary", fn: () => taskAction("drive") });
      actions.push({ label: "Switch to Manual", cls: "ghost", fn: () => taskAction("mode", { mode: "" }) });
      return { tone: "bad", title: `Automatic mode stopped`, text: halted, actions };
    }
    if (p === "Plan ready") {
      if (needGate && gateDraft) {
        actions.push({ label: "Attach Sealed Gate", cls: "primary", fn: () => taskAction("gate-attach", { manual: true }) });
      } else if (needGate) {
        actions.push({ label: "Prepare Sealed Gate", cls: "primary", fn: () => taskAction("gate-prepare") });
      } else {
        actions.push({ label: "Approve & Build", cls: "primary", fn: () => taskAction("approve") });
      }
      actions.push({ label: "Revise Plan", cls: "ghost", fn: () => draftCommand("/revise ") });
      return {
        tone: "you",
        title: needGate ? "Sealed rules required before building" : "Plan ready for your approval",
        text: needGate
          ? "Prepare and attach the SHA-256 pinned gate before starting the builder."
          : "Review the files and steps below, then click Approve & Build.",
        actions,
      };
    }
    if (p === "Check passed" || p === "Gate DONE") {
      if (task.check_cmd) actions.push({ label: "Re-run Check", cls: "sm", fn: () => taskAction("check") });
      return {
        tone: "done",
        title: p === "Gate DONE" ? "Verified · Sealed Gate Passed" : "Done · Independent Check Passed",
        text: task.check_cmd ? `Check passed: ${task.check_cmd}` : "All sealed rules verified.",
        actions,
      };
    }
    if (p === "Worker blocked" && asked.length) {
      for (const prog of asked) {
        actions.push({
          label: `Allow '${prog}' & Retry`,
          cls: "primary",
          fn: () => taskAction("allow-program", { program: prog }),
        });
      }
      actions.push({ label: "Revise Plan", cls: "ghost", fn: () => taskAction("revise", { note: "Adjust plan for blocked program." }) });
      return { tone: "you", title: `Builder asked to run: ${asked.join(", ")}`, text: task.blocker || "Program was not in approved plan list.", actions };
    }
    if (["Check failed", "Gate BLOCKED", "Worker blocked", "Failed", "Interrupted"].includes(p)) {
      if (task.spec) actions.push({ label: "Revise & Retry", cls: "primary", fn: () => taskAction("revise", { note: task.error || task.blocker || "Fix the previous failure." }) });
      if (task.check_cmd) actions.push({ label: "Re-run Check", cls: "sm", fn: () => taskAction("check") });
      return { tone: "bad", title: p, text: (task.blocker || task.error || "Inspect the activity log below.").slice(0, 600), actions };
    }
    if (task.check_cmd) actions.push({ label: "Run Check", cls: "primary", fn: () => taskAction("check") });
    return { tone: "you", title: p, text: p === "Worker finished" ? "Review the changes and run an independent check below." : task.request, actions };
  }

  function draftCommand(prefix) {
    const input = $("#prompt-line");
    if (!input.value.startsWith(prefix)) input.value = prefix + input.value;
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  }

  function renderGuide(task, guide) {
    $(".task-layout").classList.toggle("empty", !task);
    const step = task ? (guide.stage ?? (task.phase === "Plan ready" ? 1 : 2)) : 0;
    document.querySelectorAll(".journey li").forEach((item, index) => {
      item.classList.toggle("past", index < step);
      if (index === step) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
    });
    $("#guide-question").textContent = task ? guide.question || "" : "";
    $("#evidence").classList.toggle("hidden", step !== 3);
    $("#evidence-text").textContent = guide.evidence || "";
    $("#manual-items").replaceChildren(...(guide.manual || []).map(item => el("p", "Manual review: " + item)));
    $("#verify-row").classList.toggle("hidden", !task || task.phase !== "Worker finished" || !!task.check_cmd);
    if ($("#verify-command").dataset.task !== currentTaskId) {
      $("#verify-command").value = "";
      $("#verify-command").dataset.task = currentTaskId;
    }
    $("#btn-steer").classList.toggle("hidden", !task || !["Executing", "Planning"].includes(task.phase));
    $("#plan-card").classList.toggle("past-plan", step === 3);
    const plan = $("#plan-card");
    const context = currentTaskId + "/" + step + "/" + (task?.revision || 0);
    if (plan.dataset.context !== context) {
      plan.open = step === 1;
      plan.dataset.context = context;
    }
  }

  function renderStatus(data) {
    snapshot = data;
    if (composing) data = { ...data, task: null, guide: {}, stream: "", usage: {} };
    if (!composing && selectedId && data.task?.task_id !== selectedId) return;
    $("#version-badge").textContent = `v${data.version || "3"}`;
    $("#project-path").textContent = data.project || "";
    $("#project-path").title = data.project || "";

    const cpu = data.model || {};
    const cpuPill = $("#cpu-pill");
    cpuPill.textContent = cpu.available ? "CPU Ready" : "CPU Missing";
    cpuPill.className = "pill " + (cpu.available ? "ok" : "warn");
    const cBadge = $("#consultant-badge");
    if (cBadge) {
      cBadge.textContent = cpu.available ? cpu.engine : "Weights not found";
      cBadge.className = "pill " + (cpu.available ? "ok" : "warn");
    }

    const aud = data.audit_summary || {};
    const audPill = $("#audit-pill");
    audPill.textContent = aud.ok ? `Audit ${aud.entries || 0}` : "Audit ERR";
    audPill.className = "pill " + (aud.ok ? "ok" : "bad");

    // Task history dropdown
    const hist = $("#task-history");
    const summaries = data.tasks || [];
    hist.replaceChildren(new Option("＋ New task", ""));
    for (const s of summaries) {
      const label = `${(s.request || "").slice(0, 34)}${(s.request || "").length > 34 ? "…" : ""} · ${s.phase}`;
      hist.add(new Option(label, s.task_id));
    }

    const task = data.task || null;
    if (currentTask?.task_id !== task?.task_id) liveStreamBuf = "";
    currentTask = task;
    currentTaskId = task ? task.task_id : "";
    hist.value = currentTaskId;
    renderGuide(task, data.guide || {});

    // Detected test chips
    const dt = $("#detected-tests");
    const tests = data.detected_tests || [];
    if (tests.length) {
      dt.classList.remove("hidden");
      dt.replaceChildren(el("span", "Detected tests:", "muted"));
      for (const cmd of tests) {
        const chip = el("span", cmd, "chip clickable");
        chip.addEventListener("click", () => { $("#check-cmd").value = cmd; });
        dt.appendChild(chip);
      }
    } else {
      dt.classList.add("hidden");
    }

    // Flow DAG
    if (window.EnforcerFlow) {
      window.EnforcerFlow.drawFlow($("#flow-host"), window.EnforcerFlow.workflowNodes(task), "Task workflow");
    }

    // Now banner
    const banner = computeBanner(task);
    if (data.guide?.manual?.length && task?.phase === "Gate DONE") {
      banner.title = "Automated checks passed";
      banner.text = "Complete the manual review items below.";
      banner.tone = "you";
    }
    const bEl = $("#now-banner");
    bEl.className = `now-banner tone-${banner.tone}`;
    $("#now-title").textContent = banner.title;
    $("#now-text").textContent = banner.text;
    $("#goal-text").textContent = task?.request || "";
    $("#latest-event").textContent = data.guide?.stage === 2 ? data.guide.progress || "" : "";
    const actBox = $("#now-actions");
    actBox.replaceChildren();
    for (const a of banner.actions) {
      const b = el("button", a.label, a.cls || "");
      b.addEventListener("click", a.fn);
      actBox.appendChild(b);
    }

    // Token usage pill
    const usage = data.usage || {};
    const uPill = $("#usage-pill");
    if (usage.used && usage.size) {
      uPill.textContent = `${Math.round(usage.used / 1000)}k / ${Math.round(usage.size / 1000)}k tok`;
      uPill.classList.remove("hidden");
    } else {
      uPill.classList.add("hidden");
    }

    // Mini tiles
    $("#tile-allowed").textContent = task ? String(task.tool_count || 0) : "0";
    $("#tile-refused").textContent = task ? String(task.refused_count || 0) : "0";
    $("#tile-undone").textContent = task ? String(task.undone_count || 0) : "0";

    // Rounds
    const rBox = $("#rounds-list");
    const rounds = (task && task.rounds) || [];
    if (!rounds.length) {
      rBox.replaceChildren(el("div", "No rounds yet.", "muted"));
    } else {
      rBox.replaceChildren();
      for (const r of rounds.slice().reverse()) {
        const tone = ["Check passed", "Gate DONE"].includes(r.outcome) ? "done"
          : ["Failed", "Check failed", "Gate BLOCKED", "Worker blocked", "Interrupted"].includes(r.outcome) ? "blocked"
          : r.finished ? "done" : "active";
        const row = el("div", null, `round-row tone-${tone}`);
        row.append(
          el("strong", `R${r.round}`),
          el("span", r.outcome || "Running", "muted"),
          el("span", r.finished ? `${Math.max(1, Math.round(r.finished - r.started))}s` : "live", "meta-text")
        );
        row.title = r.cause || "";
        rBox.appendChild(row);
      }
    }

    // Plan card
    const spec = task && task.spec;
    const pCard = $("#plan-card");
    if (spec) {
      pCard.classList.remove("hidden");
      $("#plan-title").textContent = task.phase === "Plan ready" ? "Proposed Plan · Waiting for Approval" : "Approved Plan";
      $("#plan-meta").textContent = `Rev ${task.revision} · Planner: ${task.planner}${task.planner_model ? " (" + task.planner_model + ")" : ""} · Builder: ${task.worker}${task.worker_model ? " (" + task.worker_model + ")" : ""}`;
      $("#plan-summary").textContent = spec.summary || "";
      const pFiles = $("#plan-files");
      pFiles.replaceChildren(...(spec.files || []).map((f) => el("span", f, "chip")));
      const pProgs = $("#plan-programs");
      pProgs.replaceChildren(...((spec.programs || []).length ? spec.programs.map((p) => el("span", p, "chip")) : [el("span", "none", "muted")]));
      const pSteps = $("#plan-steps");
      pSteps.replaceChildren(...(spec.steps || []).map((s) => el("li", s)));
      const checkRow = $("#plan-check-row");
      checkRow.textContent = task.check_cmd ? `Independent check: ${task.check_cmd}` : task.authority ? "Sealed gate attached." : "No check command set.";
      if (task.auto?.gate_draft || task.authority) {
        const review = el("button", "Review sealed rules", "sm");
        review.onclick = () => $('.tab[data-tab="rules"]').click();
        checkRow.append(" ", review);
      }
    } else {
      pCard.classList.add("hidden");
    }

    renderMessages(task);
    renderTurns(task);
    renderActivity(task);
    renderGateCard(task);

    // Live stream buffer
    const busy = task && ["Planning", "Discussing", "Executing"].includes(task.phase);
    if (busy) {
      liveStreamBuf = data.stream || liveStreamBuf;
      $("#live-bubble").classList.remove("hidden");
      $("#live-stream-text").textContent = liveStreamBuf || "Waiting for output…";
    } else {
      $("#live-bubble").classList.add("hidden");
    }

    // Prefs sync if inputs empty
    if (data.prefs) {
      if (data.prefs.planner && !$("#planner").dataset.touched) $("#planner").value = data.prefs.planner;
      if (data.prefs.worker && !$("#worker").dataset.touched) $("#worker").value = data.prefs.worker;
    }
  }

  function renderMessages(task) {
    const box = $("#messages-list");
    const msgs = ((task && task.messages) || []).filter((m) => voiceFilter === "all" || m.role === voiceFilter);
    if (!msgs.length) {
      box.replaceChildren(el("div", "No messages matching this filter.", "empty-hint"));
      return;
    }
    box.replaceChildren();
    for (const m of msgs) {
      const card = el("div", null, `msg role-${m.role}`);
      const head = el("div", null, "msg-head");
      head.append(el("strong", `${m.role}${m.round ? " · R" + m.round : ""}`), el("span", fmtTime(m.ts), "meta-text"));
      card.append(head, el("div", m.text, "msg-body"));
      box.appendChild(card);
    }
    box.scrollTop = box.scrollHeight;
  }

  function renderTurns(task) {
    const panel = $("#turns-panel");
    const turns = (task && task.turns) || [];
    if (!turns.length) {
      panel.classList.add("hidden");
      return;
    }
    panel.classList.remove("hidden");
    $("#turns-summary").textContent = `Turn Inspector (${turns.length} turn${turns.length === 1 ? "" : "s"})`;
    const list = $("#turns-list");
    list.replaceChildren();
    for (const t of turns.slice().reverse()) {
      const det = el("details", null, "turn-row");
      const dur = t.finished ? `${Math.max(1, Math.round(t.finished - t.started))}s` : "running";
      det.append(el("summary", `Turn #${t.seq} · R${t.round} · ${t.kind} · ${t.lane}/${t.model} · ${dur}${t.outcome ? " · " + t.outcome.slice(0, 60) : ""}`));
      const body = el("div", null);
      det.append(body);
      det.addEventListener("toggle", async () => {
        if (!det.open || body.dataset.loaded) return;
        body.textContent = "Loading…";
        try {
          const data = await getJson(`/api/tasks/${task.task_id}/turns/${t.seq}`);
          const tr = data.turn;
          body.dataset.loaded = "1";
          body.replaceChildren(
            el("h4", "Prompt Sent"),
            el("pre", tr.prompt || "", "turn-pre"),
            el("h4", "Response"),
            el("pre", tr.answer || tr.outcome || "(empty)", "turn-pre")
          );
        } catch (err) {
          body.textContent = err.message;
        }
      });
      list.appendChild(det);
    }
  }

  function renderActivity(task) {
    const events = (task && task.events) || [];
    $("#activity-summary").textContent = `Step-by-step Activity Log (${events.length})`;
    const buildRows = (container, onlyBad) => {
      container.replaceChildren();
      const filtered = events.filter((e) => !onlyBad || /^(Refused|Undone|Planner failed|Builder failed)/.test(e.message));
      if (!filtered.length) {
        container.replaceChildren(el("div", onlyBad ? "No refusals or undone edits recorded." : "No activity yet.", "muted"));
        return;
      }
      for (const e of filtered.slice().reverse().slice(0, 100)) {
        const isBad = /^(Refused|Undone)/.test(e.message);
        const isWarn = /failed|blocked|stopped/i.test(e.message);
        const row = el("div", null, "ev-row" + (isBad ? " ev-bad" : isWarn ? " ev-warn" : ""));
        row.append(el("span", fmtTime(e.ts), "ev-time"), el("span", e.message));
        container.appendChild(row);
      }
    };
    buildRows($("#activity-list"), false);
    buildRows($("#sg-events-list"), $("#sg-only-bad").checked);
  }

  $("#sg-only-bad").addEventListener("change", () => currentTask && renderActivity(currentTask));

  function renderGateCard(task) {
    const body = $("#gate-card-body");
    if (!task) {
      body.replaceChildren(el("span", "No task selected.", "muted"));
      return;
    }
    const draft = task.auto && task.auto.gate_draft;
    if (!task.authority && !draft) {
      body.replaceChildren(el("span", "No sealed gate prepared for this task. Click Prepare Gate to propose measurable checks.", "muted"));
      return;
    }
    const wrap = el("div");
    wrap.append(
      el("div", `Status: ${task.authority ? "ATTACHED (SHA-256 pinned)" : "DRAFT READY (not yet attached)"}`, "meta-line"),
      el("div", `Pin: ${task.authority_pin || (draft && draft.pin) || ""}`, "meta-text"),
      el("div", `Path: ${task.authority || (draft && draft.authority) || ""}`, "meta-text")
    );
    const checks = (draft && draft.checks) || [];
    if (checks.length) {
      const tbl = el("table");
      tbl.innerHTML = "<thead><tr><th>Check</th><th>File</th><th>Kind</th><th>Detail</th></tr></thead>";
      const tb = el("tbody");
      for (const c of checks) {
        const tr = el("tr");
        tr.append(el("td", c.name), el("td", c.file), el("td", c.kind), el("td", c.value || (c.path || []).join(".")));
        tb.appendChild(tr);
      }
      tbl.appendChild(tb);
      wrap.appendChild(tbl);
    }
    for (const item of draft?.manual || []) wrap.append(el("p", "Manual review: " + item));
    body.replaceChildren(wrap);
  }

  async function refreshStatus(taskId = "") {
    const seq = ++requestSeq;
    try {
      const data = await getJson("/api/status" + (taskId ? `?id=${encodeURIComponent(taskId)}` : ""));
      if (seq === requestSeq) renderStatus(data);
    } catch (err) {
      $("#task-status").textContent = err.message;
    }
  }

  async function taskAction(action, body = {}) {
    if (!currentTaskId) {
      $("#task-status").textContent = "No active task yet.";
      return;
    }
    try {
      const res = await postJson(`/api/tasks/${currentTaskId}/${action}`, body);
      $("#task-status").textContent = res.error ? res.error : `${action} sent for ${currentTaskId}`;
      scheduleStatusRefresh();
    } catch (err) {
      $("#task-status").textContent = err.message;
    }
  }

  async function refreshDiff() {
    try {
      const data = await getJson("/api/diff" + (currentTaskId ? `?id=${encodeURIComponent(currentTaskId)}` : ""));
      $("#diff-in-count").textContent = String((data.in_scope || []).length);
      $("#diff-un-count").textContent = String((data.unscoped || []).length);
      $("#diff-undone-count").textContent = String((data.undone || []).length);
      const box = $("#diff-content");
      box.replaceChildren();

      const addGroup = (title, items, badgeCls) => {
        if (!items || !items.length) return;
        box.appendChild(el("h3", title));
        for (const item of items) {
          const card = el("div", null, "diff-card");
          const head = el("div", null, "diff-head");
          head.append(el("span", item.path), el("span", item.status || "undone", `pill ${badgeCls}`));
          card.appendChild(head);
          const db = el("div", null, "diff-body");
          const raw = item.diff != null ? item.diff : item.preview || "(no text preview)";
          for (const line of raw.split("\n")) {
            const cls = line.startsWith("+") && !line.startsWith("+++") ? "diff-add"
              : line.startsWith("-") && !line.startsWith("---") ? "diff-del"
              : line.startsWith("@@") ? "diff-hunk" : "";
            db.appendChild(el("div", line || " ", `diff-line ${cls}`));
          }
          card.appendChild(db);
          box.appendChild(card);
        }
      };

      addGroup("In Scope (Approved Files)", data.in_scope, "ok");
      addGroup("Unscoped Changes", data.unscoped, "warn");
      addGroup("Reverted / Undone by Snapshot Guard", data.undone, "bad");
      if (!box.childElementCount) {
        box.replaceChildren(el("div", "Working tree is clean and no reverted files were recorded.", "muted"));
      }
    } catch (err) {
      $("#diff-content").replaceChildren(el("div", err.message, "pill bad"));
    }
  }

  async function refreshTeeth() {
    try {
      const data = await getJson("/api/teeth");
      const pill = $("#teeth-pill");
      pill.textContent = `Teeth ${data.total - data.gaps}/${data.total}`;
      pill.className = "pill " + (data.gaps === 0 ? "ok" : "bad");
      const tbody = $("#teeth-table tbody");
      tbody.replaceChildren();
      for (const t of data.teeth) {
        const tr = el("tr");
        tr.append(
          el("td", null),
          el("td", t.status.toUpperCase(), `st-${t.status}`),
          el("td", t.rule),
          el("td", null)
        );
        tr.children[0].appendChild(el("code", t.id));
        tr.children[3].appendChild(el("code", t.program || "GAP"));
        tbody.appendChild(tr);
      }
    } catch (err) {
      $("#teeth-pill").textContent = "Teeth ERR";
    }
  }

  async function refreshDrafts() {
    try {
      const data = await getJson("/api/drafts");
      $("#editing-pin").textContent = data.pin ? `pin: ${data.pin.slice(0, 12)}…` : "no sealed pin yet";
      const list = $("#drafts-list");
      list.replaceChildren();
      if (!(data.drafts || []).length) {
        list.replaceChildren(el("div", "No drafts saved yet.", "muted"));
        return;
      }
      for (const d of data.drafts) {
        const card = el("div", null, "draft-card");
        const head = el("div", null, "card-head");
        const badgeCls = d.status === "sealed" || d.status === "sealed-override" ? "ok" : d.status === "held" ? "warn" : "info";
        head.append(
          el("strong", `${d.draft_id} · ${d.kind}:${d.key}`),
          el("span", d.status.toUpperCase(), `pill ${badgeCls}`)
        );
        const diff = el("div", null, "draft-diff");
        diff.append(
          el("pre", JSON.stringify(d.before, null, 2), "turn-pre"),
          el("pre", JSON.stringify(d.after, null, 2), "turn-pre")
        );
        const btns = el("div", null, "btn-group");
        const bPrev = el("button", "Preview", "sm");
        const bSeal = el("button", "Seal (Monotone)", "primary sm");
        const bOver = el("button", "Override & Seal", "danger sm");
        const note = el("span", d.reason || "", "muted");
        bPrev.onclick = async () => {
          const r = await postJson(`/api/drafts/${d.draft_id}/preview`, { base: d.base_pin });
          note.textContent = r.eligible_auto_seal ? "Eligible for monotone auto-seal." : "Will HOLD for operator review.";
        };
        bSeal.onclick = async () => { await postJson(`/api/drafts/${d.draft_id}/review`, { base: d.base_pin, override: false }); refreshDrafts(); };
        bOver.onclick = async () => { await postJson(`/api/drafts/${d.draft_id}/review`, { base: d.base_pin, override: true }); refreshDrafts(); };
        btns.append(bPrev, bSeal, bOver, note);
        card.append(head, diff, btns);
        list.appendChild(card);
      }
    } catch (err) {
      $("#drafts-list").replaceChildren(el("div", err.message, "muted"));
    }
  }

  async function refreshMcp() {
    try {
      const data = await getJson("/api/mcp");
      const box = $("#mcp-content");
      box.replaceChildren();
      const tbl = el("table");
      tbl.innerHTML = "<thead><tr><th>Sealed Route</th><th>Handler</th><th>Status</th></tr></thead>";
      const tb = el("tbody");
      for (const [k, v] of Object.entries(data.routes || {})) {
        const tr = el("tr");
        const c1 = el("td"); c1.appendChild(el("code", k));
        const c2 = el("td"); c2.appendChild(el("code", v.handler || "—"));
        const c3 = el("td"); c3.appendChild(el("span", v.sealed ? "SEALED" : "DRAFT", `pill ${v.sealed ? "ok" : "warn"}`));
        tr.append(c1, c2, c3);
        tb.appendChild(tr);
      }
      tbl.appendChild(tb);
      box.append(el("h4", "Routes"), tbl);

      const evs = data.events || [];
      if (evs.length) {
        box.appendChild(el("h4", `Recent MCP Calls & Misses (${evs.length})`));
        const list = el("div", null, "activity-list");
        for (const e of evs.slice().reverse().slice(0, 20)) {
          const row = el("div", null, "ev-row" + (e.ok ? "" : " ev-bad"));
          row.append(el("span", fmtTime(e.ts), "ev-time"), el("span", `${e.kind.toUpperCase()} · ${e.target} ${e.detail ? "· " + e.detail : ""}`));
          list.appendChild(row);
        }
        box.appendChild(list);
      }
    } catch (err) {
      $("#mcp-content").replaceChildren(el("div", err.message, "muted"));
    }
  }

  async function refreshMemory(q = "") {
    try {
      const data = await getJson("/api/memory?q=" + encodeURIComponent(q || ""));
      const standing = data.standing || [];
      const meter = $("#keeper-meter");
      meter.textContent = `${standing.length} / 5 lines`;
      meter.className = "pill " + (standing.length <= 5 ? "ok" : "warn");

      const sBox = $("#standing-list");
      sBox.replaceChildren();
      if (!standing.length) {
        sBox.replaceChildren(el("div", "No standing notes stored yet.", "muted"));
      } else {
        for (const item of standing) {
          const card = el("div", null, "mem-card");
          const head = el("div", null, "mem-head");
          head.append(el("span", item.kind, "pill info"));
          const fBtn = el("button", "Forget", "ghost sm");
          fBtn.onclick = async () => { await postJson("/api/memory/forget", { target: "standing", id: String(item.id) }); refreshMemory(q); };
          head.appendChild(fBtn);
          card.append(head, el("div", item.text));
          sBox.appendChild(card);
        }
      }

      const hBox = $("#mem-hits");
      hBox.replaceChildren();
      const hits = data.hits || [];
      if (!q) {
        hBox.replaceChildren(el("div", "Enter a query above to run Hybrid BM25 + Cosine RRF recall.", "muted"));
      } else if (!hits.length) {
        hBox.replaceChildren(el("div", "No matching memories found.", "muted"));
      } else {
        for (const h of hits) {
          const card = el("div", null, "mem-card");
          const head = el("div", null, "mem-head");
          head.append(el("strong", h.title), el("span", `${h.kind} · ${h.score.toFixed(4)}`, "pill ok"));
          const fBtn = el("button", "Forget", "ghost sm");
          fBtn.onclick = async () => { await postJson("/api/memory/forget", { target: "hybrid", id: h.doc_id }); refreshMemory(q); };
          head.appendChild(fBtn);
          card.append(head, el("div", h.body, "muted"));
          hBox.appendChild(card);
        }
      }
    } catch (err) {
      $("#mem-hits").replaceChildren(el("div", err.message, "muted"));
    }
  }

  async function refreshCatalogs() {
    try {
      const data = await getJson("/api/catalogs");
      const sel = $("#dec-catalog");
      sel.replaceChildren(...(data.catalogs || []).map((c) => new Option(c, c)));
    } catch {}
  }

  async function runConsultant(liveCpu) {
    const out = $("#dec-result");
    out.replaceChildren(el("div", liveCpu ? "Running Qwen3-4B CPU readout…" : "Evaluating deterministic policy…", "muted"));
    try {
      const res = await postJson("/api/decision", {
        catalog: $("#dec-catalog").value,
        situation: { text: $("#dec-situation").value || "Operator probe", matched: true },
        config: { prior: 0.5, margin: 0.2, threshold: 0.0 },
        live_cpu: liveCpu,
      });
      const d = res.decision || {};
      const wrap = el("div", null, "draft-card");
      const head = el("div", null, "card-head");
      head.append(
        el("strong", `Selected: ${d.selected_option || "HOLD"}`),
        el("span", `acceptance: ${String(d.acceptance)} · ${d.engine || "deterministic"}`, "pill info")
      );
      wrap.append(head, el("div", d.reason || "", "muted"));
      if (d.cpu_probabilities) {
        for (const [k, p] of Object.entries(d.cpu_probabilities)) {
          const row = el("div", null, "prob-row");
          const track = el("div", null, "prob-track");
          const fill = el("div", null, "prob-fill");
          fill.style.width = `${Math.round(p * 100)}%`;
          track.appendChild(fill);
          row.append(el("code", k), track, el("span", `${(p * 100).toFixed(1)}%`, "meta-text"));
          wrap.appendChild(row);
        }
        if (d.latency_s != null) wrap.appendChild(el("div", `Latency: ${d.latency_s}s`, "meta-text"));
      }
      out.replaceChildren(wrap);
    } catch (err) {
      out.replaceChildren(el("div", err.message, "pill bad"));
    }
  }

  async function refreshAccounts(fresh = false) {
    try {
      const data = await getJson("/api/accounts" + (fresh ? "?fresh=1" : ""));
      const health = data.lane_health || {};
      const grid = $("#accounts-grid");
      grid.replaceChildren();
      for (const a of data.accounts || []) {
        const card = el("div", null, "acct-card");
        const head = el("div", null, "acct-head");
        const stLabel = !a.installed ? "Not installed" : a.signed_in === true ? "Signed in" : a.signed_in === false ? "Not signed in" : "On-Use";
        const stCls = !a.installed ? "bad" : a.signed_in === true ? "ok" : a.signed_in === false ? "bad" : "warn";
        head.append(el("strong", a.name), el("span", stLabel, `pill ${stCls}`));
        card.append(head, el("div", a.account, "muted"));
        if (a.detail) card.appendChild(el("div", a.detail, "muted"));
        if (a.limits) card.appendChild(el("div", a.limits, "acct-limits"));
        const chips = el("div", null, "chips");
        for (const m of (a.models || []).slice(0, 6)) chips.appendChild(el("span", m, "chip"));
        card.appendChild(chips);
        const h = health[a.id];
        if (h) card.appendChild(el("div", `Circuit: ${h.open ? "OPEN" : "COOLDOWN " + h.cooldown_remaining_s + "s"}`, "meta-text"));
        const loginBtn = el("button", `Sign in (${a.id})`, "sm");
        loginBtn.onclick = async () => { await postJson("/api/login", { provider: a.id }); };
        card.appendChild(loginBtn);
        grid.appendChild(card);
      }
    } catch (err) {
      $("#accounts-grid").replaceChildren(el("div", err.message, "muted"));
    }
  }

  async function refreshModels(discover = false) {
    try {
      const data = await getJson("/api/models" + (discover ? "?discover=1" : ""));
      const dl = $("#model-suggestions");
      dl.replaceChildren();
      const seen = new Set();
      for (const [cli, list] of Object.entries(data.models || {})) {
        for (const m of list) {
          if (!seen.has(m)) {
            seen.add(m);
            const opt = el("option");
            opt.value = m;
            opt.label = `${cli}: ${m}`;
            dl.appendChild(opt);
          }
        }
      }
      if (data.prefs) {
        if (data.prefs.planner && !$("#planner").dataset.touched) $("#planner").value = data.prefs.planner;
        if (data.prefs.worker && !$("#worker").dataset.touched) $("#worker").value = data.prefs.worker;
        if (data.prefs.planner_model && !$("#planner-model").value) $("#planner-model").value = data.prefs.planner_model;
        if (data.prefs.worker_model && !$("#worker-model").value) $("#worker-model").value = data.prefs.worker_model;
      }
    } catch {}
  }

  async function refreshAudit() {
    try {
      const data = await getJson("/api/audit");
      const v = data.verified || {};
      const banner = $("#audit-banner");
      banner.textContent = v.ok
        ? `Chain VERIFIED · ${v.entries} entries · head ${(v.head_sha256 || "").slice(0, 16)}…`
        : `Chain INTEGRITY ERROR: ${v.error || "broken"}`;
      banner.className = "audit-banner " + (v.ok ? "ok" : "bad");
      const tbody = $("#audit-table tbody");
      tbody.replaceChildren();
      for (const entry of (data.entries || []).slice().reverse()) {
        const tr = el("tr");
        const detail = JSON.stringify(entry.payload || {});
        const cHash = el("td"); cHash.appendChild(el("code", (entry.entry_sha256 || "").slice(0, 12) + "…"));
        tr.append(
          el("td", String(entry.seq)),
          el("td", fmtTime(entry.ts), "meta-text"),
          el("td", entry.actor),
          el("td", entry.category),
          el("td", detail.length > 90 ? detail.slice(0, 90) + "…" : detail, "muted"),
          cHash
        );
        tbody.appendChild(tr);
      }
    } catch (err) {
      $("#audit-banner").textContent = err.message;
    }
  }

  // Controls
  $("#planner").addEventListener("change", () => {
    $("#planner").dataset.touched = "1";
    postJson("/api/models", { planner: $("#planner").value }).catch(() => {});
  });
  $("#worker").addEventListener("change", () => {
    $("#worker").dataset.touched = "1";
    postJson("/api/models", { worker: $("#worker").value }).catch(() => {});
  });
  function chooseTask(id) {
    selectedId = id;
    composing = !id;
    ++requestSeq;
    currentTaskId = "";
    currentTask = null;
    liveStreamBuf = "";
    $("#task-status").textContent = "";
    if (id) {
      $("#now-actions").replaceChildren();
      refreshStatus(id);
    } else {
      $("#mode").value = "";
      $("#mode").dispatchEvent(new Event("change"));
      $("#check-cmd").value = "";
      $("#require-gate").checked = false;
      renderStatus(snapshot);
      $("#prompt-line").focus();
    }
  }
  $("#task-history").addEventListener("change", () => chooseTask($("#task-history").value));
  $("#btn-new-task").addEventListener("click", () => chooseTask(""));
  $("#review-diff").addEventListener("click", () => $('.tab[data-tab="diff"]').click());
  $("#verify-run").addEventListener("click", () => {
    const cmd = $("#verify-command").value.trim();
    if (cmd) taskAction("check", { check_cmd: cmd });
    else $("#verify-command").focus();
  });

  $("#btn-prompt").addEventListener("click", async () => {
    if (selectedId && !currentTask) return;
    if (!snapshot.guide && $("#prompt-line").value.trim().startsWith("/") &&
        currentTaskId !== snapshot.tasks?.[0]?.task_id) {
      $("#task-status").textContent = "Restart the project daemon before sending commands to a selected task.";
      return;
    }
    const raw = $("#prompt-line").value.trim();
    if (!raw) return;
    let text = raw;
    const mode = $("#mode").value;
    const chk = $("#check-cmd").value.trim();
    if (!raw.startsWith("/")) {
      if (mode === "auto" || mode === "goal") text = `/${mode} ${raw}`;
      if (chk && !raw.includes("--check")) text += ` --check ${chk}`;
    }
    try {
      const res = await postJson("/api/prompt", {
        text,
        selected_task: currentTaskId,
        max_rounds: Number($("#max-rounds").value) || 8,
        planner: $("#planner").value,
        planner_model: $("#planner-model").value.trim(),
        worker: $("#worker").value,
        worker_model: $("#worker-model").value.trim(),
        gate_required: $("#require-gate").checked,
      });
      $("#task-status").textContent = res.message || res.action || "";
      $("#prompt-line").value = "";
      liveStreamBuf = "";
      if (res.task_id) {
        composing = false;
        selectedId = currentTaskId = res.task_id;
      }
      scheduleStatusRefresh();
    } catch (err) {
      $("#task-status").textContent = err.message;
    }
  });
  $("#prompt-line").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("#btn-prompt").click();
  });
  $("#btn-steer").addEventListener("click", async () => {
    const note = $("#prompt-line").value.trim();
    if (!note || !currentTaskId) return;
    await taskAction("steer", { note });
    $("#prompt-line").value = "";
  });

  $("#btn-global-refresh").addEventListener("click", () => { refreshStatus(currentTaskId); refreshTeeth(); refreshAudit(); });
  $("#btn-diff").addEventListener("click", refreshDiff);
  $("#btn-teeth").addEventListener("click", refreshTeeth);
  $("#btn-gate-prepare").addEventListener("click", () => taskAction("gate-prepare"));
  $("#btn-gate-attach").addEventListener("click", () => taskAction("gate-attach", { manual: true }));
  $("#btn-draft-save").addEventListener("click", async () => {
    try {
      const before = JSON.parse($("#draft-before").value || "{}");
      const after = JSON.parse($("#draft-after").value || "{}");
      await postJson("/api/drafts", {
        kind: $("#draft-kind").value,
        key: $("#draft-key").value || "rule",
        before,
        after,
      });
      refreshDrafts();
    } catch (err) {
      alert("Invalid JSON: " + err.message);
    }
  });
  $("#btn-mcp-refresh").addEventListener("click", refreshMcp);
  $("#btn-mcp-probe").addEventListener("click", async () => {
    const out = $("#mcp-probe-out");
    out.classList.remove("hidden");
    try {
      const payload = $("#mcp-probe-payload").value.trim() ? JSON.parse($("#mcp-probe-payload").value) : {};
      const res = await postJson("/api/mcp/probe", { intent: $("#mcp-probe-intent").value.trim(), payload });
      out.textContent = JSON.stringify(res.result, null, 2);
      refreshMcp();
    } catch (err) {
      out.textContent = err.message;
    }
  });
  $("#btn-remember").addEventListener("click", async () => {
    const text = $("#mem-text").value.trim();
    if (!text) return;
    await postJson("/api/memory/remember", { text, kind: $("#mem-kind").value });
    $("#mem-text").value = "";
    refreshMemory($("#mem-query").value);
  });
  $("#btn-search").addEventListener("click", () => refreshMemory($("#mem-query").value));
  $("#btn-dec-policy").addEventListener("click", () => runConsultant(false));
  $("#btn-dec-cpu").addEventListener("click", () => runConsultant(true));
  $("#btn-accounts").addEventListener("click", () => refreshAccounts(true));
  $("#btn-discover-models").addEventListener("click", async () => {
    await refreshModels(true);
    await refreshAccounts(false);
  });
  $("#btn-audit").addEventListener("click", refreshAudit);

  // Real-time SSE stream
  const es = new EventSource("/events");
  es.addEventListener("hello", () => {
    $("#sse-pill").textContent = "SSE live";
    $("#sse-pill").className = "pill ok";
  });
  es.addEventListener("state", (e) => {
    try {
      const payload = JSON.parse(e.data);
      if (payload.project && payload.tasks && (!selectedId || payload.task?.task_id === selectedId)) {
        renderStatus(payload);
      } else {
        scheduleStatusRefresh();
      }
    } catch {
      scheduleStatusRefresh();
    }
  });
  es.addEventListener("task.text", (e) => {
    try {
      const d = JSON.parse(e.data);
      if (!composing && d.task_id === currentTaskId) {
        liveStreamBuf = (liveStreamBuf + (d.text || "")).slice(-12000);
        $("#live-bubble").classList.remove("hidden");
        $("#live-stream-text").textContent = liveStreamBuf;
      }
    } catch {}
  });
  es.addEventListener("task.event", () => scheduleStatusRefresh());
  es.addEventListener("task.error", (e) => {
    try { $("#task-status").textContent = JSON.parse(e.data).message || "Task error"; } catch {}
    scheduleStatusRefresh();
  });
  es.addEventListener("task.usage", (e) => {
    try {
      const u = JSON.parse(e.data);
      if (u.used && u.size) {
        $("#usage-pill").textContent = `${Math.round(u.used / 1000)}k / ${Math.round(u.size / 1000)}k tok`;
        $("#usage-pill").classList.remove("hidden");
      }
    } catch {}
  });
  es.addEventListener("memory", () => refreshMemory($("#mem-query").value));
  es.addEventListener("drafts", () => refreshDrafts());
  es.addEventListener("models", () => refreshModels(false));
  es.onerror = () => {
    $("#sse-pill").textContent = "SSE reconnecting…";
    $("#sse-pill").className = "pill bad";
  };

  // Boot
  refreshStatus("");
  refreshModels(false);
})();
