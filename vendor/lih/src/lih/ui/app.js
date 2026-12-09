"use strict";
const DATA = JSON.parse(document.getElementById("lih-data").textContent);
const embedded = window.parent !== window && location.protocol === "http:";
if (embedded) document.body.classList.add("embedded-map");
const $ = (id) => document.getElementById(id);
const YORA = DATA.catalog?.system === "YORA";
let activeRun = 0, selectedRule = DATA.contract.rules[0].id, selectedObserver = YORA ? "cockpit" : "tests";
let page = "overview";
function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}
function status(value) { return node("span", value, `status ${value}`); }
function clear(id) { $(id).replaceChildren(); return $(id); }
function current() { return DATA.runs[activeRun]; }
function effective(rule) { return rule.status === "PASS" && rule.blocked_by.length ? "BLOCKED" : rule.status; }
function table(container, headers, rows) {
  const element = node("table"), head = node("thead"), heading = node("tr");
  headers.forEach((value) => heading.append(node("th", value)));
  head.append(heading); element.append(head);
  const body = node("tbody");
  rows.forEach((values) => {
    const row = node("tr");
    values.forEach((value) => {
      const cell = node("td");
      cell.append(value instanceof Node ? value : document.createTextNode(String(value)));
      row.append(cell);
    });
    body.append(row);
  });
  element.append(body); container.replaceChildren(element);
}
function setPage(name) {
  page = name;
  document.querySelectorAll(".page").forEach((section) => { section.hidden = section.id !== `page-${name}`; });
  document.querySelectorAll("[data-page]").forEach((button) => {
    if (button.dataset.page === name) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  if (name === "map") drawGraph();
}
document.querySelectorAll("[data-page]").forEach((button) => button.addEventListener("click", () => setPage(button.dataset.page)));
$("project-name").textContent = DATA.project;
if (YORA) {
  document.body.classList.add("yora");
  document.title = "LiH - YORA / real rules and gates";
  $("source-nav").hidden = false;
  $("yora-overview").hidden = false;
  $("demo-overview").hidden = true;
  $("report-mode").textContent = "Real YORA snapshot / offline report";
  $("hero-title").replaceChildren(document.createTextNode("YORA rules."), node("br"), document.createTextNode("Executable evidence."));
  $("hero-description").textContent = "Your cockpit's real gates, source authority and explicit observation gaps. Not a toy service wearing a project name.";
  $("scenario-description").textContent = "Actual committed source. Unmodified canonical checks.";
  $("contract-location").textContent = DATA.project_config.contract || "contracts/yora.json";
  $("binding-location").textContent = DATA.project_config.bindings || "bindings/yora.json";
  $("binding-description").textContent = "Canonical cockpit scripts, real claim histories, controlled defects, and explicit unavailable observations.";
  $("red-proof-title").textContent = "Controlled failures in the real YORA gates";
  $("red-proof-description").textContent = "Only the private snapshot is changed. One case grows AGENTS.md beyond the actual instruction-floor ratchet; the other inserts a conflict marker. The intended canonical failure must fire on a previously healthy gate.";
  const lanes = clear("workflow-lanes");
  DATA.catalog.lanes.forEach((lane, index) => {
    if (index) lanes.append(node("b", "→"));
    lanes.append(node("span", lane));
  });
  $("workflow-description").textContent = "Canonical YORA lanes (+ Blocked). Below: recognized claim events replayed through the real live-work resolver, using its own fixture histories.";
  $("workflow-boundary").textContent = "These are executions of scripts/ci/live-work-claim-checks.py, not the demo approval model and not live GitLab operations. Only recognized ownership events are shown; the original raw-body fixtures remain in Sources. A green claim replay does not establish human Review approval or merge authorization.";
  $("context-command").textContent = `./lih context --project ${JSON.stringify(DATA.project_path)} --focus YORA-CONTEXT-FLOOR --max-chars 1000`;
}
function render() {
  const run = current(), scenarios = clear("scenarios");
  DATA.runs.forEach((record, index) => {
    const button = node("button", record.label || `Run ${index + 1}`);
    button.setAttribute("aria-pressed", String(index === activeRun));
    button.addEventListener("click", () => { activeRun = index; render(); });
    scenarios.append(button);
  });
  const bar = clear("decision-bar"), description = node("div"), identity = node("div", undefined, "hash");
  bar.classList.toggle("blocked", !run.allow);
  description.append(node("strong", run.allow ? "ACCEPTED" : "BLOCKED"));
  const failures = run.rules.filter((rule) => effective(rule) !== "PASS");
  description.append(node("p", run.allow
    ? `All ${run.rules.length} mandatory obligations satisfied by fresh observations.`
    : `${failures.length} mandatory obligations are failed, unknown, errored, or prerequisite-blocked. No partial credit.`));
  identity.append(node("div", `candidate ${run.context.candidate_digest.slice(0, 12)}`));
  identity.append(node("div", `authority ${run.context.authority_digest.slice(0, 12)}`));
  bar.append(description, identity);
  $("report-date").textContent = `Observed ${new Date(run.created_at).toLocaleString()}`;
  const api = run.observations.api?.facts;
  table($("portability"), ["Scenario", ...(api?.subjects || [])], DATA.bindings.observers.api
    ? DATA.contract.rules.filter((rule) => DATA.bindings.rules[rule.id].check === "case" && rule.category === "product").map((rule) => [
      rule.id.replace("CHAT-", ""),
      ...(api?.subjects || []).map((subject) => {
        const found = api.cases?.find((item) => item.subject === subject && item.id === DATA.bindings.rules[rule.id].case);
        return status(found ? (found.passed ? "PASS" : "FAIL") : "UNKNOWN");
      }),
    ]) : []);
  const summary = clear("test-summary"), facts = run.observations.tests?.facts || {};
  const lines = [
    ["Raw runner exit", facts.exit_code ?? "not observed"],
    ["Required tests", (DATA.bindings.observers.tests?.required_cases || []).length],
    ["Executed / passed", `${facts.executed?.length ?? 0} / ${facts.passed?.length ?? 0}`],
    ["Skipped / aborted", `${facts.skipped?.length ?? 0} / ${facts.aborted?.length ?? 0}`],
  ];
  lines.forEach(([label, value]) => { const line = node("div", undefined, "summary-line"); line.append(node("span", label), node("strong", String(value))); summary.append(line); });
  renderRules(); renderObservers(); renderWorkflow(); renderContext();
  if (YORA) renderYora();
  if (page === "map") drawGraph();
  renderHarness();
}
function renderHarness() {
  const harness = DATA.harness;
  if (!harness) {
    const run = current(), c = run.controller;
    $("report-mode").textContent = c.source;
    $("scenario-description").textContent = c.run_id;
    $("enforcer-phase").textContent = [c.phase || "Verification lifecycle unavailable", c.life?.life_phase || "Job-life state unavailable for this run."].join(" · ");
    const box = clear("teeth-table");
    table(box, ["Job", "Attempts", "Status"], c.jobs.map(j => [j.kind, j.attempts, j.status]));
    c.events.forEach(e => box.append(node("p", e.before_phase + " → " + e.after_phase + " · " + e.payload.type)));
    for (const [name, href] of [["Gate decision", run.decision_href], ["Receipt", run.receipt_href]]) {
      if (href) { const a = node("a", name); a.href = href; box.append(a, " "); }
      else box.append(node("p", "No receipt recorded"));
    }
    $("laws-sealed").textContent = run.rules.map(r => r.id).join(", ");
    for (const id of ["laws-drafts", "mcp-routes", "inject-lines", "handoff-status", "decision-catalogs", "seal-refusal"])
      $(id).textContent = "No record in this historical report.";
    return;
  }
  $("report-mode").textContent = "Fixture";
  const sealed = clear("laws-sealed");
  harness.sealed_laws.forEach((law) => sealed.append(node("p", law)));
  $("sealed-gate").textContent = harness.gate ? "gate sealed" : "gate off";
  const drafts = clear("laws-drafts");
  harness.drafts.forEach((draft) => drafts.append(node("p", `${draft.kind}: ${draft.text}`)));
  $("enforcer-phase").textContent = `step ${harness.step_phase} / life ${harness.life_phase}`;
  table($("teeth-table"), ["Rule", "Program", "Result"], harness.teeth.map((row) => [
    row.id,
    row.program || "(empty)",
    row.gap ? "gap" : (row.passed ? "met" : "not-met"),
  ]));
  $("mcp-tools").textContent = harness.tools.join(", ");
  const routes = clear("mcp-routes");
  harness.routes.forEach((route) => routes.append(node("p", `${route.intent} sealed=${route.sealed}`)));
  const injectLines = clear("inject-lines");
  harness.inject.forEach((line) => injectLines.append(node("p", line)));
  const handoff = harness.handoff;
  $("handoff-status").textContent = handoff.started
    ? `started ${handoff.phase}`
    : `held at ${handoff.phase}; missing ${handoff.missing.join(", ")}`;
  const catalogs = clear("decision-catalogs");
  Object.entries(harness.catalogs).forEach(([name, ids]) => catalogs.append(node("p", `${name}: ${ids.join(", ") || "(lanes)"}`)));
  $("seal-refusal").textContent = harness.weaken.sealed
    ? "weakening sealed"
    : "refused weakening seal";
}
function renderRules() {
  const category = $("category-filter").value;
  const term = $("rule-search").value.toLowerCase();
  const rules = current().rules.filter(rule => (category === "all" || rule.category === category)
      && (rule.id + " " + rule.statement).toLowerCase().includes(term));
  table($("rule-table"), ["Element", "Requirement", "Observer", "Result"], rules.map((rule) => {
    const button = node("button", rule.id);
    button.style.cssText = "border:0;background:none;color:#007f78;padding:0;text-align:left;font:inherit;cursor:pointer";
    button.addEventListener("click", () => inspect(rule.id));
    return [button, rule.statement, rule.observer, status(effective(rule))];
  }));
}
$("rule-search").addEventListener("input", renderRules);
$("category-filter").addEventListener("change", renderRules);
function svg(tag, attributes = {}) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attributes).forEach(([key, value]) => element.setAttribute(key, value));
  return element;
}
function drawGraph() {
  const graph = clear("graph"), rules = current().rules, rank = {}, positions = {}, counts = {};
  function depth(id) { if (rank[id] !== undefined) return rank[id]; const rule = rules.find((r) => r.id === id); return rank[id] = rule.requires.length ? 1 + Math.max(...rule.requires.map(depth)) : 0; }
  rules.forEach((rule) => { const level = depth(rule.id); const row = counts[level] || 0; counts[level] = row + 1; positions[rule.id] = { x: 15 + level * 182, y: 20 + row * 74 }; });
  const width = 25 + (Math.max(...Object.values(rank)) + 1) * 182;
  const height = 30 + Math.max(...Object.values(counts)) * 74;
  graph.setAttribute("viewBox", `0 0 ${width} ${height}`);
  rules.forEach((rule) => rule.requires.forEach((dependency) => {
    const a = positions[dependency], b = positions[rule.id], start = a.x + 163, end = b.x;
    graph.append(svg("path", { d: `M${start},${a.y + 24} C${start + 18},${a.y + 24} ${end - 18},${b.y + 24} ${end},${b.y + 24}`, class: "graph-edge" }));
  }));
  rules.forEach((rule) => {
    const point = positions[rule.id], result = effective(rule);
    const group = svg("g", { transform: `translate(${point.x},${point.y})`, class: `graph-node ${result}${selectedRule === rule.id ? " selected" : ""}`, tabindex: "0", role: "button", "aria-label": `${rule.id}: ${result}` });
    group.append(svg("rect", { width: 163, height: 49, rx: 7 }));
    const title = svg("text", { x: 9, y: 19 }); title.textContent = rule.id;
    const state = svg("text", { x: 9, y: 35, class: "node-state" }); state.textContent = `${rule.category} / ${result}`;
    group.append(title, state);
    group.addEventListener("click", () => inspect(rule.id));
    group.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); inspect(rule.id); } });
    graph.append(group);
  });
  inspect(selectedRule, false);
}
function inspect(id, redraw = true) {
  selectedRule = id;
  const rule = current().rules.find((item) => item.id === id), panel = clear("inspector");
  panel.append(node("p", rule.category.toUpperCase(), "eyebrow"), node("h3", id), status(effective(rule)), node("p", rule.statement));
  const details = node("dl");
  [["Decision reason", rule.reason], ["Requires", rule.requires.join(", ") || "No prerequisites"], ["Blocked by", rule.blocked_by.join(", ") || "Nothing"], ["Real observer", rule.observer], ["Raw observation status", rule.status]].forEach(([name, value]) => { details.append(node("dt", name), node("dd", value)); });
  const binding = DATA.bindings.rules[id];
  if (binding) details.append(node("dt", "Observer binding / Rego check"), node("dd", JSON.stringify(binding)));
  panel.append(details);
  const definition = DATA.contract.rules.find((item) => item.id === id);
  if (YORA && definition.sources?.length) {
    panel.append(node("h3", "Canonical sources"));
    definition.sources.forEach((source) => {
      const link = node("button", `${source.path} / L${source.line}`, "source-link");
      link.addEventListener("click", () => { selectSource(source.path, source.line); setPage("sources"); });
      panel.append(link);
    });
  }
  const button = node("button", "Inspect real evidence");
  button.addEventListener("click", () => { selectedObserver = rule.observer; setPage("bindings"); renderObservers(); });
  panel.append(button);
  if (embedded) {
    const draft = node("button", "Draft this rule");
    draft.addEventListener("click", () => parent.postMessage({rule: id, run: current().controller.run_id}, location.origin));
    panel.append(draft);
  }
  if (redraw) drawGraph();
}
function renderObservers() {
  const grid = clear("observer-grid"), observations = current().observations;
  Object.entries(observations).forEach(([name, observation]) => {
    const button = node("button", undefined, "observer-card");
    button.setAttribute("aria-pressed", String(name === selectedObserver));
    button.append(observation.state === "OBSERVED" ? node("span", "COLLECTED", "pill") : status(observation.state), node("h3", name), node("p", `${observation.artifacts.length} inspectable artifacts`));
    button.addEventListener("click", () => { selectedObserver = name; renderObservers(); });
    grid.append(button);
  });
  if (!observations[selectedObserver]) selectedObserver = Object.keys(observations)[0];
  const observation = observations[selectedObserver];
  $("observer-name").textContent = selectedObserver;
  $("observer-summary").textContent = observation.summary;
  $("observer-facts").textContent = JSON.stringify(observation.facts, null, 2);
  const links = clear("artifacts");
  observation.artifacts.forEach((artifact) => { const link = node("a", artifact.path.split("/").slice(-2).join("/")); link.href = artifact.href; link.target = "_blank"; link.rel = "noopener"; link.title = `SHA-256 ${artifact.sha256}`; links.append(link); });
  if (YORA) {
    const proofs = observations.cockpit?.facts.red_proofs || [];
    table($("red-proofs"), ["Real gate", "Controlled defect", "Baseline", "Exit", "Intended detection"], proofs.map((proof) => [
      proof.gate, proof.mutation, proof.setup_ok ? "healthy" : "not proved healthy", proof.exit_code,
      status(proof.detected ? "PASS" : "FAIL"),
    ]));
  } else {
    const proofs = observations.api?.facts.red_proofs || [];
    table($("red-proofs"), ["Implementation", "Source changed", "Setup", "Intended failure", "Result"], proofs.map((proof) => [
      proof.subject, proof.source_changed ? "yes" : "no", proof.setup_ok ? "healthy" : "failed",
      proof.expected_case, status(proof.detected && proof.setup_ok ? "PASS" : "FAIL"),
    ]));
  }
}
function renderWorkflow() {
  const select = clear("trace-select"), traces = (YORA ? current().observations.cockpit?.facts.traces : current().observations.workflow?.facts.traces) || [];
  traces.forEach((trace, index) => { const option = node("option", trace.name); option.value = index; select.append(option); });
  function show() {
    const target = clear("trace"), trace = traces[Number(select.value)];
    if (!trace) { target.append(node("p", "No workflow trace was observed.")); return; }
    if (YORA) {
      target.append(status(trace.passed ? "PASS" : "FAIL"), node("p", `Observed result: ${JSON.stringify(trace.observed)}`, "subtle"));
    }
    trace.steps.forEach((step, index) => {
      const row = node("div", undefined, "trace-step"), description = node("div");
      description.append(node("strong", `${step.actor}: ${step.action}`), node("p", step.description || `${step.before.lane} @ r${step.before.revision} -> ${step.after.lane} @ r${step.after.revision}${step.actual_allowed ? "" : " / no state change"}`));
      row.append(node("span", String(index + 1), "step-index"), description, status(YORA ? "OBSERVED" : step.actual_allowed ? "PASS" : "BLOCKED"));
      target.append(row);
    });
  }
  select.onchange = show; show();
}
const focus = $("focus-select");
const all = node("option", "Entire contract"); all.value = ""; focus.append(all);
DATA.contract.rules.forEach((rule) => { const option = node("option", rule.id); option.value = rule.id; focus.append(option); });
focus.value = YORA ? "YORA-CONTEXT-FLOOR" : DATA.contract.rules.some((rule) => rule.id === "CHAT-NO-DISCLOSURE") ? "CHAT-NO-DISCLOSURE" : DATA.contract.rules[0].id;
function renderContext() {
  const selected = focus.value, included = new Set(selected ? [selected] : DATA.contract.rules.map((r) => r.id));
  function include(id) { DATA.contract.rules.find((r) => r.id === id).requires.forEach((dependency) => { if (!included.has(dependency)) { included.add(dependency); include(dependency); } }); }
  [...included].forEach(include);
  const lines = [`LiH contract: ${DATA.contract.name}`, "All project rules gate acceptance. This view does not waive omitted rules."];
  DATA.contract.rules.filter((rule) => included.has(rule.id)).forEach((rule) => lines.push(`${rule.id} <- ${rule.requires.join(",") || "-"}: ${rule.statement}`));
  lines.push("Run lih gate for fresh evidence. A report, promise, or narrow green is not acceptance.");
  const text = lines.join("\n") + "\n";
  $("agent-context").textContent = text;
  $("context-size").textContent = `${included.size} rules / ${text.length.toLocaleString()} characters`;
}
focus.addEventListener("change", renderContext);
$("copy-context").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("agent-context").textContent); $("copy-status").textContent = "Copied."; }
  catch { $("copy-status").textContent = "Clipboard is unavailable for this local file. Select and copy the text above."; }
});
function ruleButton(rule) {
  const button = node("button", rule.id, "source-link");
  button.addEventListener("click", () => { selectedRule = rule.id; setPage("map"); });
  return button;
}
function renderYora() {
  const facts = current().observations.cockpit?.facts || {}, catalog = DATA.catalog;
  $("yora-revision").textContent = `cockpit @ ${catalog.revision.slice(0, 12)}`;
  const stageRules = current().rules.filter((rule) => {
    const binding = DATA.bindings.rules[rule.id];
    return binding.observer === "cockpit" && !["unfiltered", "red-proofs", "claim-replay"].includes(binding.case);
  });
  const metrics = clear("yora-metrics");
  [
    [`${stageRules.filter((rule) => effective(rule) === "PASS").length} / ${stageRules.length}`, "canonical stages pass"],
    [String(catalog.sources.length), "revision-pinned sources"],
    [String(catalog.sources.filter((source) => source.role === "rationale").length), "current ADR records"],
    [String(current().rules.filter((rule) => rule.status === "UNKNOWN").length), "unverified obligations"],
  ].forEach(([value, label]) => {
    const card = node("article", undefined, "metric-card");
    card.append(node("strong", value), node("span", label));
    metrics.append(card);
  });
  $("canonical-exit").textContent = `actual runner exit: ${facts.exit_code ?? "not observed"}`;
  table($("yora-stages"), ["Gate", "Canonical obligation", "Actual result"], stageRules.map((rule) => [
    ruleButton(rule), rule.statement, status(effective(rule)),
  ]));
  const failed = clear("yora-failed-suites");
  if (facts.failed_suites?.length) {
    failed.append(node("h3", "Suites that actually failed in this runner"));
    const links = node("div", undefined, "artifact-links");
    facts.failed_suites.forEach((name) => {
      const artifact = current().observations.cockpit.artifacts.find((item) => item.path.endsWith(`-${name}.log`));
      const item = node(artifact ? "a" : "span", name);
      if (artifact) { item.href = artifact.href; item.target = "_blank"; item.rel = "noopener"; }
      links.append(item);
    });
    failed.append(links, node("p", "These are results under the recorded local environment, not a claim that the same failures occur in YORA CI. Full suite logs and run conditions are preserved.", "subtle"));
  }
  $("scope-notices").textContent = (facts.scope_notices || []).join("\n") || "No scope notices captured. Inspect the complete gate.log and gate-trace.log.";
  const gaps = current().rules.filter((rule) => DATA.bindings.observers[rule.observer]?.kind === "unavailable");
  table($("yora-gaps"), ["Obligation", "Missing observation", "Result"], gaps.map((rule) => [
    ruleButton(rule), current().observations[rule.observer]?.summary || rule.reason, status(effective(rule)),
  ]));
}
function renderSourceList() {
  if (!YORA) return;
  const query = $("source-search").value.toLowerCase(), role = $("source-role").value;
  const sources = DATA.catalog.sources.filter((source) => (role === "all" || source.role === role)
    && `${source.path} ${source.title} ${source.status} ${source.content}`.toLowerCase().includes(query));
  $("source-count").textContent = `${sources.length} / ${DATA.catalog.sources.length} sources`;
  table($("source-list"), ["Source / canonical path", "Authority", "Recorded status / supersession"], sources.map((source) => {
    const button = node("button", source.path, "source-link");
    button.addEventListener("click", () => selectSource(source.path));
    return [button, source.role, source.status];
  }));
}
function selectSource(path, line = 1) {
  if (!YORA) return;
  const source = DATA.catalog.sources.find((item) => item.path === path);
  if (!source) return;
  $("source-name").textContent = source.path;
  $("source-kind").textContent = source.role;
  $("source-status").textContent = source.status;
  $("source-digest").textContent = `SHA-256 ${source.sha256} / cockpit ${DATA.catalog.revision}`;
  $("source-text").textContent = source.content.split("\n").map((text, index) => `L${index + 1}: ${text}`).join("\n");
  $("source-text").scrollTop = Math.max(0, line - 2) * 21;
}
if (YORA) {
  $("source-search").addEventListener("input", renderSourceList);
  $("source-role").addEventListener("change", renderSourceList);
  renderSourceList();
  selectSource("AGENTS.md");
  const golden = clear("golden-rules");
  DATA.catalog.golden_rules.forEach((rule) => {
    const detail = node("details"), summary = node("summary", `${rule.number}. ${rule.coverage}`);
    detail.append(summary, node("p", rule.text));
    golden.append(detail);
  });
}
render();
if (location.hash === "#map") setPage("map");
