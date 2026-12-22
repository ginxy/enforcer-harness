"use strict";

/**
 * Interactive SVG Workflow DAG Renderer for Enforcer Harness.
 * Renders stage dependencies and lets the operator click any node to inspect details.
 */
(function () {
  const SVG_NS = "http://www.w3.org/2000/svg";

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      node.setAttribute(k, String(v));
    }
    return node;
  }

  function makeEl(tag, text, cls) {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }

  function workflowNodes(task) {
    const nodes = [];
    const add = (id, title, status, detail, parents = [], tone = "pending") =>
      nodes.push({ id, title, status, detail, parents, tone });

    const p = task ? task.phase : "";
    const spec = task && task.spec;
    const busy = ["Planning", "Discussing", "Executing", "Checking", "Reviewing"].includes(p);
    const hasGate = !!(task && (task.gate_required || task.authority || (spec && spec.requires_gate)));

    add(
      "req",
      "1 · Request",
      task ? (task.mode ? task.mode.toUpperCase() : "MANUAL") : "Waiting",
      task ? task.request : "Enter a task request or slash command in the composer.",
      [],
      task ? "done" : "active"
    );

    const planTone =
      p === "Planning" ? "active" : p === "Failed" && !spec ? "blocked" : spec ? "done" : "pending";
    const planStatus =
      p === "Planning" ? "Running" : spec ? `${(spec.files || []).length} file(s)` : p === "Failed" ? "Failed" : "Not yet";
    add(
      "plan",
      "2 · Plan",
      planStatus,
      spec
        ? `${spec.summary || "Plan ready"}\nFiles: ${(spec.files || []).join(", ") || "none"}`
        : "Read-only planner analyzes the repo and proposes minimal files and steps.",
      ["req"],
      planTone
    );

    if (hasGate) {
      const hasDraft = !!(task.auto && task.auto.gate_draft);
      const gateTone = task.authority ? "done" : hasDraft ? "active" : "blocked";
      const gateStatus = task.authority ? "Attached" : hasDraft ? "Draft ready" : "Missing";
      add(
        "rules",
        "Sealed Rules",
        gateStatus,
        task.authority
          ? `Pin: ${task.authority_pin || ""}\nPath: ${task.authority}`
          : hasDraft
          ? "Prepared by planner and pinned outside project. Click Attach Gate."
          : "Required before builder starts. Prepare measurable checks.",
        ["plan"],
        gateTone
      );
    }

    const built = ["Checking", "Check passed", "Check failed", "Worker finished", "Worker blocked", "Gate DONE", "Gate BLOCKED"].includes(p);
    const apprTone =
      built || p === "Executing"
        ? "done"
        : p === "Plan ready" && (!hasGate || task.authority)
        ? "active"
        : "pending";
    const apprStatus =
      task && task.mode
        ? built || p === "Executing"
          ? "Auto-approved"
          : "Automatic"
        : built || p === "Executing"
        ? "Approved"
        : p === "Plan ready"
        ? "Waiting on you"
        : "Not yet";
    add(
      "approve",
      "3 · Approve",
      apprStatus,
      task && task.mode
        ? "Autopilot approves validated plans automatically; the check still decides."
        : "Nothing in the project is modified until you approve the plan.",
      hasGate ? ["plan", "rules"] : ["plan"],
      apprTone
    );

    const bldTone =
      p === "Executing" ? "active" : p === "Worker blocked" ? "blocked" : built ? "done" : "pending";
    const bldStatus =
      p === "Executing"
        ? "Building"
        : p === "Worker blocked"
        ? "Blocked"
        : built
        ? "Finished"
        : "Not yet";
    add(
      "build",
      "4 · Build",
      bldStatus,
      task
        ? `Builder: ${task.worker}${task.worker_model ? " (" + task.worker_model + ")" : ""}\nScoped strictly to approved plan files.`
        : "Builder edits only approved files under PreToolUse hook and Git Snapshot.",
      ["approve"],
      bldTone
    );

    if (task && task.check_cmd) {
      const chkTone =
        p === "Checking"
          ? "active"
          : p === "Check failed"
          ? "blocked"
          : p === "Check passed" || p === "Gate DONE" || p === "Gate BLOCKED"
          ? "done"
          : "pending";
      const chkStatus =
        p === "Checking"
          ? "Running"
          : p === "Check failed"
          ? "Failed"
          : chkTone === "done"
          ? "Passed"
          : "Not yet";
      add("check", "5 · Check", chkStatus, `Command: ${task.check_cmd}`, ["build"], chkTone);
    }

    if (hasGate) {
      const gTone =
        p === "Gate DONE" ? "done" : p === "Gate BLOCKED" ? "blocked" : p === "Reviewing" ? "active" : "pending";
      const gStatus = p === "Gate DONE" ? "Verified" : p === "Gate BLOCKED" ? "Blocked" : p === "Reviewing" ? "Running" : "Pending";
      add(
        "gate",
        "6 · Verify Gate",
        gStatus,
        "Deterministic SHA-256 authority checks decide whether the candidate passes.",
        task && task.check_cmd ? ["check", "rules"] : ["build", "rules"],
        gTone
      );
    }

    if (p === "Discussing") {
      add("ask", "Q&A Turn", "Answering", "Read-only planner is answering your question.", ["plan"], "active");
    } else if (busy === false && ["Interrupted", "Failed"].includes(p) && spec) {
      add("stop", "Turn Ended", p, task.error || "Inspect activity and revise or retry.", ["build"], "blocked");
    }

    return nodes;
  }

  function drawFlow(host, nodes, title) {
    if (!host) return;
    const sig = JSON.stringify(nodes);
    if (host.dataset.flowSig === sig) return;
    host.dataset.flowSig = sig;

    if (!nodes.length) {
      host.replaceChildren(makeEl("p", "No workflow stages yet.", "muted"));
      return;
    }

    const byId = new Map(nodes.map((n) => [n.id, n]));
    const depthMap = new Map();
    const getDepth = (n) => {
      if (!depthMap.has(n.id)) {
        const parentDepths = (n.parents || []).filter((pid) => byId.has(pid)).map((pid) => getDepth(byId.get(pid)));
        depthMap.set(n.id, parentDepths.length ? Math.max(...parentDepths) + 1 : 0);
      }
      return depthMap.get(n.id);
    };

    const rows = [];
    for (const n of nodes) {
      const d = getDepth(n);
      (rows[d] = rows[d] || []).push(n);
    }

    const nodeW = 152;
    const nodeH = 46;
    const rowGap = 72;
    const width = Math.max(240, Math.max(...rows.map((r) => r.length)) * 166);
    const height = rows.length * rowGap + 6;
    const pos = new Map();

    rows.forEach((row, rIdx) => {
      row.forEach((n, cIdx) => {
        pos.set(n.id, {
          x: (width * (cIdx + 0.5)) / row.length,
          y: 8 + rIdx * rowGap,
        });
      });
    });

    const svg = svgEl("svg", {
      viewBox: `0 0 ${width} ${height}`,
      role: "group",
      "aria-label": title || "Workflow graph",
      class: "flow-svg",
    });

    const edges = [];
    for (const n of nodes) {
      const end = pos.get(n.id);
      for (const pid of n.parents || []) {
        const start = pos.get(pid);
        if (!start) continue;
        const y1 = start.y + nodeH;
        const mid = (y1 + end.y) / 2;
        const p = svgEl("path", {
          d: `M ${start.x} ${y1} C ${start.x} ${mid} ${end.x} ${mid} ${end.x} ${end.y - 3}`,
          class: "flow-edge",
        });
        const arrow = svgEl("path", {
          d: `M ${end.x - 3.5} ${end.y - 6.5} L ${end.x} ${end.y - 1} L ${end.x + 3.5} ${end.y - 6.5}`,
          class: "flow-edge",
        });
        svg.append(p, arrow);
        edges.push({ src: pid, dst: n.id, p, arrow });
      }
    }

    const inspector = makeEl("div", null, "flow-inspector");
    const buttons = new Map();

    function selectNode(n) {
      host.dataset.selectedNode = n.id;
      for (const [id, b] of buttons) b.setAttribute("aria-pressed", String(id === n.id));
      for (const e of edges) {
        const hit = e.src === n.id || e.dst === n.id;
        e.p.classList.toggle("selected", hit);
        e.arrow.classList.toggle("selected", hit);
      }
      inspector.replaceChildren(
        makeEl("div", `${n.title} · ${n.status}`, "flow-ins-title"),
        makeEl("div", n.detail, "flow-ins-detail")
      );
    }

    for (const n of nodes) {
      const pt = pos.get(n.id);
      const fo = svgEl("foreignObject", {
        x: pt.x - nodeW / 2,
        y: pt.y,
        width: nodeW,
        height: nodeH,
      });
      const btn = makeEl("button", null, `flow-node tone-${n.tone}`);
      btn.type = "button";
      btn.append(makeEl("strong", n.title), makeEl("span", n.status));
      btn.addEventListener("click", () => selectNode(n));
      fo.appendChild(btn);
      svg.appendChild(fo);
      buttons.set(n.id, btn);
    }

    host.replaceChildren(svg, inspector);
    const initial =
      byId.get(host.dataset.selectedNode) ||
      nodes.find((n) => n.tone === "blocked") ||
      nodes.find((n) => n.tone === "active") ||
      nodes[nodes.length - 1];
    if (initial) selectNode(initial);
  }

  window.EnforcerFlow = { workflowNodes, drawFlow };
})();
