(() => {
  "use strict";

  const TUI_THEMES = {
    "obsidian-iris": {
      label: "Obsidian Iris (Default)",
      vars: "--tui-bg:#0d1017;--tui-surface:#131722;--tui-panel:#1b2130;--tui-border:#283147;--tui-text:#e8ecf8;--tui-muted:#98a4c2;--tui-primary:#7c8aff;--tui-accent:#5eead4;--tui-ok:#34d399;--tui-warn:#f59e0b;--tui-bad:#fb7185;"
    },
    "tokyo-night": {
      label: "Tokyo Night",
      vars: "--tui-bg:#1a1b26;--tui-surface:#24283b;--tui-panel:#292e42;--tui-border:#3b4261;--tui-text:#c0caf5;--tui-muted:#9aa5ce;--tui-primary:#7aa2f7;--tui-accent:#7dcfff;--tui-ok:#9ece6a;--tui-warn:#e0af68;--tui-bad:#f7768e;"
    },
    "catppuccin-mocha": {
      label: "Catppuccin Mocha",
      vars: "--tui-bg:#1e1e2e;--tui-surface:#181825;--tui-panel:#313244;--tui-border:#45475a;--tui-text:#cdd6f4;--tui-muted:#a6adc8;--tui-primary:#89b4fa;--tui-accent:#94e2d5;--tui-ok:#a6e3a1;--tui-warn:#f9e2af;--tui-bad:#f38ba8;"
    },
    "rose-pine": {
      label: "Rosé Pine",
      vars: "--tui-bg:#191724;--tui-surface:#1f1d2e;--tui-panel:#26233a;--tui-border:#403d52;--tui-text:#e0def4;--tui-muted:#908caa;--tui-primary:#c4a7e7;--tui-accent:#9ccfd8;--tui-ok:#31748f;--tui-warn:#f6c177;--tui-bad:#eb6f92;"
    },
    "catppuccin-latte": {
      label: "Catppuccin Latte (Light)",
      vars: "--tui-bg:#eff1f5;--tui-surface:#e6e9ef;--tui-panel:#dce0e8;--tui-border:#bcc0cc;--tui-text:#4c4f69;--tui-muted:#6c6f85;--tui-primary:#1e66f5;--tui-accent:#179299;--tui-ok:#40a02b;--tui-warn:#df8e1d;--tui-bad:#d20f39;"
    }
  };

  const INSPECTORS = {
    sse_task: {
      title: "Tab [1] Task & Real-Time SSE Stream",
      code: "src/eh/tui/app.py · GET /events · POST /project",
      what: "Streams live planner/builder replies, phase changes, and tool verdicts at < 80 ms latency over Server-Sent Events — zero polling lag and zero Hermes proxy.",
      example: "Type / for floating slash-command autocomplete (Tab completes).\nType @ or Ctrl+O for .gitignore-aware fuzzy project file mentions.\nPress Ctrl+Y to approve a ready plan; press Ctrl+\\ to toggle the live Safeguard ticker.",
      effect: "Every command posts directly to scripts/cockpit.py (PROTOCOL 13) and updates the Browser GUI simultaneously.",
      boundary: "Ctrl+Y enforces strict can_approve checking against the displayed revision so stale approvals are impossible."
    },
    diff_tab: {
      title: "Tab [2] Live Diff & Undone Scope Viewer",
      code: "src/eh/diff_view.py · GET /diff · ehar diff",
      what: "Displays syntax-highlighted unified diffs of working-tree edits split into IN-SCOPE (approved files[]) vs UNSCOPED, plus every unauthorized write Snapshot rolled back into undone/.",
      example: "IN SCOPE:  greeting.txt (+1 / -0)\nUNDONE:    sneaky.txt   (rogue agent write restored to disk, copy archived in session-grok/undone/)",
      effect: "Works in both Git repos and non-Git folders tracked by out-of-tree Snapshot.",
      boundary: "Read-only inspection. Never mutates project files or Git state."
    },
    safeguards_tab: {
      title: "Tab [3] Three-Layer Safeguards & Activity",
      code: "policy.py · agent_hook.py · snapshot.py · GET /inside",
      what: "Shows live status of all three turn safeguards plus Allowed, Refused, Put Back, and Sealed MCP call counters with a one-click Refused/Undone filter.",
      example: "Layer 1: Turn Policy (wire refusal)\nLayer 2: PreToolUse Hook (agy/claude, self-tested fail-closed)\nLayer 3: Out-of-Tree Snapshot (restores rogue disk writes to undone/)",
      effect: "Every tool refusal and snapshot restore is logged durably in operator.sqlite3.",
      boundary: "No agent can bypass the turn policy or disable the PreToolUse hook."
    },
    rules_tab: {
      title: "Tab [4] Sealed Rules (LiH), Teeth & Native Draft Workbench",
      code: "vendor/lih · drafts.py · draft_assist.py · POST /assist",
      what: "Displays live sealed-rule DAG verdicts, human-readable gate_draft checklists, receipt status, the 9-row Teeth Table, AND v2's built-in Draft / OPA Preview / Monotone-Seal workbench.",
      example: "Press Ctrl+G to prepare or attach sealed rules.\nRun `ehar ask \"Why did false-green block?\" --run false-green` for Hermes-free operator Q&A.",
      effect: "Eliminates v1's separate `ehar chat` Hermes process completely.",
      boundary: "Auto-seal permits prerequisite-only law tightenings. Weakening drafts always hold for explicit operator review."
    },
    memory_tab: {
      title: "Tab [5] 3-Tier Memory & Qwen3-4B Consultant Probe",
      code: "memory.py · memdb.py · consultant.py · model_pass.py",
      what: "Manage 5-line Keeper standing notes, search/add OpenSearch 3.9.0 hybrid BM25 + neural RRF memories, boot the local OpenSearch node, and run live probability probes across all 11 Jev catalogs on warm Qwen3-4B-Instruct-2507.",
      example: "Engine: llama.cpp · Qwen3-4B-Instruct-2507 (Q4_K_M, -c 16384, 90s warm idle)\nUnattended programs require dual-order (yes/no + no/yes) policy.fits agreement.",
      effect: "Recalled lines update last_accessed and access_count; standing notes fail closed past 5 physical lines / 2800 chars.",
      boundary: "Consultant raises immediately if PASS ever appears in its JSON output."
    },
    accounts_tab: {
      title: "Tab [6] Subscription CLI Accounts",
      code: "src/eh/accounts.py · GET /accounts · POST /login",
      what: "Live installation and sign-in cards for Google Antigravity (agy), Grok (grok), Codex (codex), and Claude (claude) with one-click browser sign-in launchers.",
      example: "agy     · Installed · Signed in · neon / neon-worker / opus-google\ngrok    · Installed · Signed in · grok-4.7\ncodex   · Installed · Signed in · gpt-6.2-astra\nclaude  · Installed · Signed in · opus",
      effect: "Uses your existing CLI logins directly. Zero cloud API keys are stored in the repository.",
      boundary: "The harness never rotates accounts behind your back; you pick Planner (F2) and Builder (F3)."
    }
  };

  const STORIES = [
    {
      id: "plan-revise",
      label: "1. Plan → Discuss → /revise → Check",
      tab: "task",
      tone: "ok",
      phase: "Check passed",
      headline: "Plan v1 discussed, revised to greeting.txt, built in scope, check exited 0",
      detail: "Verified end-to-end in test_e2e_plan_discuss_revise_approve_build_undo_and_diff",
      inspect: "sse_task",
      lines: [
        { who: "YOU", cls: "iris", text: "Create a text file for our greeting" },
        { who: "PLANNER", cls: "mint", text: "Plan v1 ready: files=[draft.txt], check=exists(draft.txt)" },
        { who: "YOU", cls: "iris", text: "Why did you pick draft.txt?" },
        { who: "PLANNER", cls: "mint", text: "I chose draft.txt as a placeholder until you confirmed the final filename." },
        { who: "YOU", cls: "iris", text: "/revise Switch the file to greeting.txt and write Hello World" },
        { who: "PLANNER", cls: "mint", text: "Plan v2 ready (rev bumped): files=[greeting.txt]" },
        { who: "HARNESS", cls: "ok", text: "Approved via `yes` · greeting.txt kept · sneaky.txt undone · Independent check exited 0!" }
      ]
    },
    {
      id: "diff-undo",
      label: "2. Snapshot undone/ & Live Diff",
      tab: "diff",
      tone: "warn",
      phase: "Check passed · 1 file put back",
      headline: "Tab [2] Diff & Scope caught sneaky.txt outside approved files[]",
      detail: "In-scope greeting.txt preserved; rogue write restored from out-of-tree Git snapshot and archived in undone/.",
      inspect: "diff_tab",
      lines: []
    },
    {
      id: "midbuild-ask",
      label: "3. Concurrent Mid-Build Ask & /steer",
      tab: "task",
      tone: "",
      phase: "Executing (Builder active) · Concurrent ask answered",
      headline: "Talked to orchestrator mid-build without disturbing the running builder",
      detail: "Verified end-to-end in test_e2e_talk_to_orchestrator_during_active_task_without_disrupting_build & test_e2e_steer_interrupts_active_turn_and_replans",
      inspect: "sse_task",
      lines: [
        { who: "HARNESS", cls: "mint", text: "Builder active on build_target.txt (phase: Executing · SSE heartbeat live)" },
        { who: "YOU", cls: "iris", text: "What step are you working on right now?" },
        { who: "ORCHESTRATOR (ask)", cls: "mint", text: "Executing step 1 on build_target.txt and keeping everything strictly in scope." },
        { who: "HARNESS", cls: "ok", text: "Builder completed undisturbed -> build_target.txt verified PASS. (Use /steer to interrupt & replan instead.)" }
      ]
    },
    {
      id: "goal-heal",
      label: "4. /auto & Multi-Round /goal Self-Healing",
      tab: "safeguards",
      tone: "ok",
      phase: "Check passed · Goal verified (Attempt 2/4)",
      headline: "Locked --check preserved despite planner trying to weaken it on Round 2",
      detail: "Verified end-to-end in test_e2e_auto_mode_and_multi_round_goal_mode",
      inspect: "memory_tab",
      lines: [
        { who: "YOU", cls: "iris", text: "/goal 4 Make goal.txt hold PASS --check python check_goal.py" },
        { who: "HARNESS", cls: "warn", text: "Attempt 1 failed (goal.txt held FAIL_1). Feeding failure evidence to Round 2 planner." },
        { who: "HARNESS", cls: "mint", text: "Locked --check preserved (refused planner's weakened `echo fake_always_pass`)." },
        { who: "HARNESS", cls: "ok", text: "Attempt 2 wrote PASS -> Independent check exited 0 -> auto.verified = True!" }
      ]
    },
    {
      id: "sealed-gate",
      label: "5. Sealed LiH Gate & Atomic Receipt",
      tab: "rules",
      tone: "ok",
      phase: "Gate DONE · 13/13 PASS",
      headline: "false-green blocked with 0 receipts; repaired candidate earned bound receipt",
      detail: "Pinned opa.exe evaluates data.lih.decision over fresh observers + red-proof mutant.",
      inspect: "rules_tab",
      lines: []
    }
  ];

  const COMMANDS = [
    { group: "TUI Hotkeys", cmd: "Ctrl+Y · yes", desc: "Approve ready plan & start scoped builder (strict revision & can_approve check)." },
    { group: "TUI Hotkeys", cmd: "F6 · /theme [name]", desc: "Open Theme Picker modal or switch live across 10 curated themes (persisted in last-session.json)." },
    { group: "TUI Hotkeys", cmd: "Alt+1 .. Alt+6", desc: "Jump immediately across all 6 tabs: Task, Diff & Scope, Safeguards, Rules/LiH/Drafts, Memory/CPU, Accounts." },
    { group: "TUI Hotkeys", cmd: "F2 · F3 · F4 · F5", desc: "Switch Planner / Switch Builder / Switch Mode (Step-by-step, Auto, Goal) / Re-run Check or Refresh." },
    { group: "TUI Hotkeys", cmd: "Ctrl+O · @ · Tab", desc: "Fuzzy .gitignore-aware file picker (@file) and floating slash-command autocomplete." },
    { group: "TUI Hotkeys", cmd: "Ctrl+R · Ctrl+T · Ctrl+G", desc: "Revise plan / Edit independent check command / Prepare or attach sealed LiH rules." },
    { group: "TUI Hotkeys", cmd: "Ctrl+S · Ctrl+X · Ctrl+A", desc: "Steer (interrupt & replan) / Stop active turn / Allow requested program." },
    { group: "TUI Hotkeys", cmd: "Ctrl+\\ · Ctrl+B · Ctrl+Q", desc: "Toggle Live Safeguard feed / Open Browser GUI / Quit (smartly retains background daemon if busy or /goal)." },
    { group: "Direct CLI", cmd: "ehar [--theme obsidian-iris]", desc: "Launch Native Textual Cockpit TUI (< 0.4 s, zero Hermes, no browser pop-up unless --browser)." },
    { group: "Direct CLI", cmd: "ehar --inline", desc: "Launch Rich streaming scrollback REPL directly inside PowerShell." },
    { group: "Direct CLI", cmd: "ehar status · ehar diff", desc: "Print formatted Rich task summary or syntax-highlighted in_scope/unscoped + undone/ diffs." },
    { group: "Direct CLI", cmd: "ehar plan / auto / goal \"...\" [--check CMD]", desc: "Run planning, single-pass auto, or multi-round goal mode with inline streaming." },
    { group: "Direct CLI", cmd: "ehar ask \"...\" --run false-green", desc: "Native Hermes-free subscription operator assistant (POST /assist -> draft_assist.py)." },
    { group: "Direct CLI", cmd: "ehar accounts · ehar login <id>", desc: "Check CLI install/login cards or launch browser sign-in for agy, grok, codex, claude." },
    { group: "Direct CLI", cmd: "ehar gui · ehar stop-daemon", desc: "Open synchronized Browser GUI, or cleanly stop a retained background cockpit daemon." },
    { group: "Slash Commands", cmd: "/revise TEXT · /test CMD · /check", desc: "Revise current plan (bumps revision), set check command, or re-run independent check." },
    { group: "Slash Commands", cmd: "<text while Executing> · /steer TEXT", desc: "Concurrent read-only orchestrator ask during active build vs clean interrupt & replan." },
    { group: "Slash Commands", cmd: "/auto [REQ] [--check CMD] · /goal [N] [REQ] [--check CMD]", desc: "Start unattended pass or bounded goal loop (--check accepted anywhere in the command)." },
    { group: "Slash Commands", cmd: "/gate require|prepare|review|attach", desc: "Manage sealed LiH rules on the current task." },
    { group: "Slash Commands", cmd: "/memory [Q] · /remember TEXT · /forget ID", desc: "Search OpenSearch hybrid RRF project memory or manage standing notes." }
  ];

  const TEETH = [
    ["claim-has-file", "Enforced", "eh.teeth.claim_needs_file", "A done/fertig claim enters READING only when path is a file that exists."],
    ["red-main-stops", "Enforced", "eh.teeth.red_main_stops", "A red main line never reaches MERGED or CLOSED."],
    ["agent-cannot-pass", "Enforced", "eh.teeth.agent_cannot_pass", "An agent event cannot emit verification.passed or receipt.recorded."],
    ["unsealed-does-not-run", "Enforced", "eh.teeth.unsealed_does_not_run", "Unknown intent is a miss. Unsealed routes, pipelines, and drafted chains refuse to run."],
    ["memory-holds", "Enforced", "eh.teeth.memory_holds", "Startup inject over 5 physical lines fails closed. Incomplete handoff keeps previous phase."],
    ["consultant-holds", "Enforced", "eh.teeth.consultant_holds", "Consultant never accepts, never allows UNKNOWN, and never seals a weakening draft."],
    ["os-guard", "Gap", "(empty — visible gap)", "No machine-wide CreateProcess filter for lanes without hooks."],
    ["one-orchestrator", "Gap", "(empty — visible gap)", "Single busy task per project is enforced; second law-named orchestrator not modeled."],
    ["secrets-stay-out", "Gap", "(empty — visible gap)", "No automated repo/state secret scanner wired yet."]
  ];

  const CHAPTERS = [
    ["22", "22-native-terminal-cockpit.md", "Native Terminal Cockpit & Inline CLI (v2)", "Zero-Hermes Textual 6-tab TUI, Obsidian Iris + 10 themes, SSE /events, Live Diff, 5 E2E tests."],
    ["ADR-003", "../docs/decisions/003-native-textual-harness.md", "Decision 003: Native Textual Harness", "Full evaluation of Hermes, OpenCode, Pi, Goose, Toad, and why Native Textual + Rich won."],
    ["21", "21-live-turns.md", "Live Turns & 3 Safeguards", "ACP, Codex app-server, Claude stream-json, Policy, PreToolUse hook, Snapshot, Autopilot, Reviewer."],
    ["20", "20-gui-field-guide.md", "Browser GUI Field Guide", "Screen-by-screen written tour of the synchronized browser cockpit."],
    ["19", "19-hermes-project-sessions.md", "Migration: v1 Hermes → v2 Native TUI", "Why Hermes was eliminated and v1-to-v2 command mapping."],
    ["01", "01-what-it-is.md", "What the Harness Is", "Core principles, 9-row teeth table, Qwen3-4B upgrade, explicit out-of-scope."],
    ["02", "02-architecture.md", "Architecture (v2)", "Zero-Hermes process topology, SSE & Diff endpoints, write boundaries, module map."],
    ["03", "03-startup-and-processes.md", "Startup & Processes", "ehar.exe, all v2 CLI verbs/flags, PROTOCOL 13 HTTP/SSE surface, smart daemon retention."],
    ["04", "04-operator-surfaces.md", "Operator Surfaces (v2)", "6-tab Textual TUI, Inline Rich CLI, Browser GUI, hotkeys, slash commands, draft_assist.py."],
    ["05", "05-build-and-verify.md", "Build & Verify", "Sealed-copy ehar build, atomic apply_edits, LiH gate, receipt, hold."],
    ["06", "06-lih-law-engine.md", "LiH Law Engine", "Vendored Logic in Harness: Layer A contracts, Layer B observers, pinned OPA Rego."],
    ["07", "07-two-controllers.md", "Two Controllers", "LiH step state machine (controller.sqlite3) and prefix-hashed Job-Life ticker (eh.sqlite3)."],
    ["08", "08-mcp-entry.md", "Single Sealed MCP Entry", "scripts/eh_mcp.py (call & run_pipeline), sealed routes/pipelines, live turn delivery."],
    ["09", "09-memory.md", "3-Tier Memory", "Keeper 5-line notes, OpenSearch 3.9.0 hybrid RRF (memdb.py), lean-ctx exact read-back."],
    ["10", "10-decision-consultant.md", "Decision Consultant & Qwen3-4B", "11 catalogs, warm llama-server.exe (-c 16384, 90s idle), dual-order unbiased policy.fits."],
    ["11", "11-drafts-preview-seal.md", "Drafts, Preview & Monotone Seal", "Immutable drafts, disposable OPA preview, prerequisite-only tightening seal."],
    ["12", "12-stores-and-files.md", "Stores & Files", "SQLite databases, evidence digests, session/undone/ archives."],
    ["13", "13-lanes-and-models.md", "Lanes, Models & Reviewer", "Subscription CLI table, Qwen3-4B-Instruct-2507 pins, independent reviewer.py."],
    ["14", "14-windows-package.md", "Windows Package & 21 Test Suites", "install.ps1 (ehar2 side-by-side), textual+rich portable ZIP, full test matrix."],
    ["15", "15-sessions-and-status.md", "Sessions & Status", "S0–S11 ledger through v2 Native Terminal Cockpit release."],
    ["16", "16-trust-and-limits.md", "Trust Boundaries & Limits", "Hard enforced boundaries vs honest unclosed gaps."],
    ["17", "17-source-map.md", "Source Map", "Complete file-by-file map of v2 (tui/, inline_cli, diff_view, draft_assist, tests)."],
    ["18", "18-glossary.md", "Glossary", "Exact definitions of every harness term."]
  ];

  const state = {
    view: "simulator",
    tuiTheme: "obsidian-iris",
    tuiTab: "task",
    storyId: "plan-revise",
    inspectKey: "sse_task",
    cmdQuery: ""
  };

  const appEl = document.getElementById("app");
  const themeBtn = document.getElementById("themeBtn");

  function setPageTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    themeBtn.textContent = t === "dark" ? "Light Mode" : "Dark Mode";
    try { localStorage.setItem("eh-v2-doc-theme", t); } catch {}
  }
  try {
    const saved = localStorage.getItem("eh-v2-doc-theme");
    if (saved === "light" || saved === "dark") setPageTheme(saved);
  } catch {}
  themeBtn.addEventListener("click", () => setPageTheme((document.documentElement.getAttribute("data-theme") || "dark") === "dark" ? "light" : "dark"));

  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.view = btn.dataset.view;
      document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b === btn));
      render();
    });
  });

  function esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function renderTuiTabContent(story) {
    if (state.tuiTab === "diff") {
      return `
        <div class="tui-card ${state.inspectKey === "diff_tab" ? "selected" : ""}" data-inspect="diff_tab">
          <h4><span>GET /diff · Working Tree &amp; Snapshot undone/</span><span>1 in-scope · 1 undone</span></h4>
          <div class="tui-diff">
<div class="diff-hdr">● IN SCOPE · greeting.txt (+1 / -0)</div>
<div class="diff-add">+ Hello World</div>
<br>
<div class="diff-hdr" style="color:#fb7185;">✖ PUT BACK BY SNAPSHOT (undone/) · sneaky.txt</div>
<div class="diff-del">- unauthorized agent write (reverted on disk; copy saved in session-grok/undone/sneaky.txt)</div>
          </div>
        </div>
      `;
    }
    if (state.tuiTab === "safeguards") {
      return `
        <div class="tui-card ${state.inspectKey === "safeguards_tab" ? "selected" : ""}" data-inspect="safeguards_tab">
          <h4><span>Three Safeguards in Force</span><span>Allowed: 4 · Refused: 1 · Put back: 1 · MCP: 3</span></h4>
          <div style="display:grid;gap:6px;font-size:12.5px;">
            <div><strong>1. Turn Policy:</strong> Write scope locked strictly to <code>files[]</code>; look-only shell allowlist.</div>
            <div><strong>2. PreToolUse Hook:</strong> <code>agent_hook.py</code> self-tested before <code>agy</code>/<code>claude</code> turns (fail closed).</div>
            <div><strong>3. Out-of-Tree Snapshot:</strong> Restores rogue disk edits to <code>undone/</code> automatically.</div>
          </div>
        </div>
      `;
    }
    if (state.tuiTab === "rules") {
      return `
        <div class="tui-card ${state.inspectKey === "rules_tab" ? "selected" : ""}" data-inspect="rules_tab">
          <h4><span>Sealed LiH Rules, Teeth &amp; Native Draft Workbench</span><span>13/13 PASS · Receipt Bound</span></h4>
          <div style="display:grid;gap:8px;font-size:12.5px;">
            <div><span class="tag ok">Gate DONE</span> <code>authority: sha256:9f3a81c4…</code> · <code>state/receipt.json</code> written via atomic rename.</div>
            <div><span class="tag iris">Native Drafts</span> Save immutable proposal → disposable OPA preview → monotone tightening seal (no Hermes <code>ehar chat</code> needed).</div>
            <div><span class="tag warn">Teeth</span> 6 active refusing test programs · 3 explicit visible gap rows.</div>
          </div>
        </div>
      `;
    }
    if (state.tuiTab === "memory") {
      return `
        <div class="tui-card ${state.inspectKey === "memory_tab" ? "selected" : ""}" data-inspect="memory_tab">
          <h4><span>3-Tier Memory &amp; Qwen3-4B-Instruct-2507 Consultant</span><span>OpenSearch 9210 · Warm llama-server</span></h4>
          <div style="display:grid;gap:8px;font-size:12.5px;">
            <div><strong>Standing Notes (Keeper):</strong> 2 / 5 lines · 184 / 2800 chars (fail-closed cap).</div>
            <div><strong>Project Memory (OpenSearch RRF):</strong> <code>hybrid-rrf</code> BM25 + <code>all-MiniLM-L6-v2</code> recalled 3 past lessons.</div>
            <div><strong>CPU Consultant Probe (stuck):</strong> <code>draft-stop 84.2%</code> · <code>schedule 11.1%</code> · <code>wait 3.4%</code> · <code>hold 1.3%</code> (<code>acceptance: null</code>).</div>
          </div>
        </div>
      `;
    }
    if (state.tuiTab === "accounts") {
      return `
        <div class="tui-card ${state.inspectKey === "accounts_tab" ? "selected" : ""}" data-inspect="accounts_tab">
          <h4><span>Subscription CLI Accounts (Zero API Keys)</span><span>4 Providers</span></h4>
          <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;font-size:12.5px;">
            <div><strong>Antigravity (<code>agy</code>)</strong> · <span class="tag ok">Signed in</span></div>
            <div><strong>Grok (<code>grok</code>)</strong> · <span class="tag ok">Signed in</span></div>
            <div><strong>Codex (<code>codex</code>)</strong> · <span class="tag ok">Signed in</span></div>
            <div><strong>Claude (<code>claude</code>)</strong> · <span class="tag ok">Signed in</span></div>
          </div>
        </div>
      `;
    }
    const msgs = story.lines.length ? story.lines : STORIES[0].lines;
    return `
      <div class="tui-card ${state.inspectKey === "sse_task" ? "selected" : ""}" data-inspect="sse_task">
        <h4><span>Live Stream (SSE /events · &lt; 80 ms push)</span><span>Click to inspect</span></h4>
        <div style="display:grid;gap:7px;font-size:12.5px;">
          ${msgs.map((m) => `<div><span class="tag ${esc(m.cls)}">${esc(m.who)}</span> ${esc(m.text)}</div>`).join("")}
        </div>
      </div>
    `;
  }

  function renderSimulator() {
    const story = STORIES.find((s) => s.id === state.storyId) || STORIES[0];
    const themeObj = TUI_THEMES[state.tuiTheme] || TUI_THEMES["obsidian-iris"];
    const insp = INSPECTORS[state.inspectKey] || INSPECTORS.sse_task;

    return `
      <div class="section-head">
        <h2>Interactive Native Textual Cockpit Simulator</h2>
        <p>Click through all <strong>6 native TUI tabs</strong>, preview v2's live <strong>Theme Presets</strong> (press <code>F6</code> in the real app), and step through <strong>5 verified workflows</strong>.</p>
      </div>

      <div class="bar-row">
        <span style="font-size:12px;font-weight:700;color:var(--subtle);text-transform:uppercase;">Workflow Story:</span>
        ${STORIES.map((s) => `<button class="chip ${s.id === story.id ? "active" : ""}" data-story="${s.id}" type="button">${esc(s.label)}</button>`).join("")}
      </div>

      <div class="bar-row">
        <span style="font-size:12px;font-weight:700;color:var(--subtle);text-transform:uppercase;">Live TUI Theme (F6):</span>
        ${Object.entries(TUI_THEMES).map(([k, v]) => `<button class="chip mint ${k === state.tuiTheme ? "active" : ""}" data-tuitheme="${k}" type="button">${esc(v.label)}</button>`).join("")}
      </div>

      <div class="sim-layout">
        <div class="tui-frame" style="${themeObj.vars}">
          <div class="tui-header">
            <span class="tui-title">◆ ENFORCER HARNESS v2</span>
            <span class="tui-meta">SSE Live · Theme: ${esc(state.tuiTheme)} · Planner: neon · Builder: neon-worker</span>
          </div>
          <div class="tui-tabs">
            <button class="tui-tab ${state.tuiTab === "task" ? "active" : ""}" data-tuitab="task" type="button">[1] Task</button>
            <button class="tui-tab ${state.tuiTab === "diff" ? "active" : ""}" data-tuitab="diff" type="button">[2] Diff &amp; Scope</button>
            <button class="tui-tab ${state.tuiTab === "safeguards" ? "active" : ""}" data-tuitab="safeguards" type="button">[3] Safeguards</button>
            <button class="tui-tab ${state.tuiTab === "rules" ? "active" : ""}" data-tuitab="rules" type="button">[4] Rules &amp; Drafts</button>
            <button class="tui-tab ${state.tuiTab === "memory" ? "active" : ""}" data-tuitab="memory" type="button">[5] Memory &amp; CPU</button>
            <button class="tui-tab ${state.tuiTab === "accounts" ? "active" : ""}" data-tuitab="accounts" type="button">[6] Accounts</button>
          </div>
          <div class="tui-body">
            <div class="tui-now ${esc(story.tone)}" data-inspect="${esc(story.inspect)}">
              <div class="tag-row">NOW · ${esc(story.phase)}</div>
              <div class="head">${esc(story.headline)}</div>
              <div class="sub">${esc(story.detail)}</div>
            </div>
            ${renderTuiTabContent(story)}
          </div>
          <div class="tui-dock">
            <span><span class="kbd">Ctrl+Y</span> Approve · <span class="kbd">F2/F3</span> Lanes · <span class="kbd">F6</span> Theme · <span class="kbd">@</span> Files · <span class="kbd">/</span> Commands</span>
            <span><span class="kbd">Ctrl+Q</span> Smart Detach</span>
          </div>
        </div>

        <aside class="card inspector">
          <h3>${esc(insp.title)}</h3>
          <div class="sub">${esc(insp.code)}</div>
          <div class="inspect-row"><div class="lbl">What It Does</div><div>${esc(insp.what)}</div></div>
          <div class="inspect-row"><div class="lbl">Live Example</div><pre>${esc(insp.example)}</pre></div>
          <div class="inspect-row"><div class="lbl">State Effect</div><div>${esc(insp.effect)}</div></div>
          <div class="inspect-row"><div class="lbl">Hard Boundary</div><div>${esc(insp.boundary)}</div></div>
        </aside>
      </div>
    `;
  }

  function renderInline() {
    return `
      <div class="section-head">
        <h2>Direct Rich Inline Streaming CLI (<code>src/eh/inline_cli.py</code>)</h2>
        <p>Prefer keeping your native Windows PowerShell scrollback buffer with zero fullscreen takeover? Every workflow runs directly inline with Rich Markdown panels, SSE streaming, and syntax-highlighted diffs.</p>
      </div>
      <div class="cli-demo" style="margin-bottom:18px;">
<div><span class="cli-prompt">PS C:\work\app&gt;</span> <span class="cli-cmd">.\ehar.exe --inline</span></div>
<div class="cli-dim">Connected to Enforcer Cockpit (http://127.0.0.1:8765 · PROTOCOL 13 · SSE Live)</div>
<div><span class="cli-iris">enforcer&gt;</span> <span class="cli-cmd">/goal 4 Fix failing auth test --check "python -m pytest -q"</span></div>
<div class="cli-dim">  [SSE] Planning (neon) · read-only policy active · 2 OpenSearch memories recalled</div>
<div class="cli-dim">  [SSE] Plan ready (rev 2) · files=[src/auth.py] · locked check preserved</div>
<div class="cli-ok">  [SSE] Executing (neon-worker) -> Allowed edit src/auth.py -> Independent check exited 0!</div>
<div class="cli-ok">  ✔ Goal reached · Check passed · 1 build attempt · verified = true</div>
<br>
<div><span class="cli-prompt">PS C:\work\app&gt;</span> <span class="cli-cmd">.\ehar.exe diff</span></div>
<div class="cli-ok">  IN SCOPE: src/auth.py (+4 / -2) · UNSCOPED: 0 · UNDONE: 0</div>
<br>
<div><span class="cli-prompt">PS C:\work\app&gt;</span> <span class="cli-cmd">.\ehar.exe ask "Why did false-green block?" --run false-green</span></div>
<div class="cli-dim">  [Native draft_assist.py · zero Hermes] CHAT-OWNER-001 failed because ENFORCE_OWNER = False.</div>
      </div>
      <div class="grid-3">
        <div class="card"><h3 style="margin-top:0;">One-Shot Inspection</h3><p style="color:var(--muted);"><code>ehar status</code>, <code>ehar diff</code>, <code>ehar accounts</code>, and <code>ehar inspect --run false-green</code> print clean Rich output and exit immediately.</p></div>
        <div class="card"><h3 style="margin-top:0;">Unattended Streaming</h3><p style="color:var(--muted);"><code>ehar plan</code>, <code>ehar auto</code>, and <code>ehar goal --attempts N --check CMD</code> stream live progress over SSE directly in CI or PowerShell.</p></div>
        <div class="card"><h3 style="margin-top:0;">Smart Daemon Control</h3><p style="color:var(--muted);">Closing the terminal keeps background <code>/goal</code> runs alive automatically. Run <code>ehar stop-daemon</code> when you want to shut down <code>cockpit.py</code>.</p></div>
      </div>
    `;
  }

  function renderArchitecture() {
    return `
      <div class="section-head">
        <h2>Zero-Hermes Architecture Upgrade (v1 → v2)</h2>
        <p>Enforcer Harness v2 removes the detached Node/Ink Hermes layer while preserving 100% of every non-negotiable Enforcer safeguard, login, controller, memory tier, and local model. <a href="../../harness-diagram.html">Open full interactive architecture diagram →</a></p>
      </div>
      <div class="card" style="padding:0;overflow:hidden;margin-bottom:18px;">
        <table>
          <thead><tr><th style="width:210px;">Capability</th><th>Original Harness (v1)</th><th>Enforcer Harness v2</th></tr></thead>
          <tbody>
            <tr><td><strong>Terminal Frontend</strong></td><td>Patched Hermes v0.23.4 Node/Ink bundle + fake <code>/host</code> proxy</td><td><strong>Native Python Textual 8.2.8 6-Tab Cockpit</strong> + <strong>Rich 15.0.0 Inline CLI</strong> (zero Hermes)</td></tr>
            <tr><td><strong>Visual Theme</strong></td><td>Fixed terminal styling</td><td><strong>Obsidian Iris</strong> default + <strong>10 live switchable themes</strong> (<code>F6</code> / <code>/theme</code> / <code>--theme</code>)</td></tr>
            <tr><td><strong>Live Updates</strong></td><td>300–1000 ms HTTP polling</td><td>Persistent <strong>SSE <code>GET /events</code></strong> push stream (<code>&lt; 80 ms</code> latency)</td></tr>
            <tr><td><strong>Diff &amp; Undo Visibility</strong></td><td>Inspect <code>undone/</code> manually on disk</td><td>Dedicated <strong>Tab [2] Diff &amp; Scope</strong> + <code>GET /diff</code> + <code>ehar diff</code> (<code>in_scope</code> / <code>unscoped</code> / <code>undone/</code>)</td></tr>
            <tr><td><strong>Draft Assistant</strong></td><td>Separate <code>ehar chat</code> Hermes profile + <code>ehar_drafts.py</code></td><td>Built-in <strong>Tab [4] Draft Workbench</strong> + Hermes-free <code>ehar ask</code> (<code>POST /assist</code>)</td></tr>
            <tr><td><strong>Daemon Lifecycle</strong></td><td>Stops server on exit</td><td><strong>Smart Daemon Retention</strong> keeps busy/<code>/goal</code> runs alive; <code>ehar stop-daemon</code> stops cleanly</td></tr>
            <tr><td><strong>Automated Verification</strong></td><td>17 unit/integration test files</td><td><strong>21 test files (181+ tests)</strong> incl. 5 live multi-process E2E workflows + 22 LiH tests</td></tr>
          </tbody>
        </table>
      </div>
      <div class="grid-3">
        <div class="card"><h3 style="margin-top:0;">Preserved: Subscription CLIs</h3><p style="color:var(--muted);"><code>agy</code>, <code>grok</code>, <code>codex</code>, and <code>claude</code> run live via <code>sessions.py</code> on your own logins. Zero API keys.</p></div>
        <div class="card"><h3 style="margin-top:0;">Preserved: 3 Safeguards &amp; LiH</h3><p style="color:var(--muted);"><code>policy.py</code>, fail-closed <code>agent_hook.py</code>, out-of-tree <code>snapshot.py</code>, untouched <code>vendor/lih</code>, pinned <code>opa.exe</code>, and 9-row <code>teeth.json</code>.</p></div>
        <div class="card"><h3 style="margin-top:0;">Preserved: Qwen3-4B &amp; Memory</h3><p style="color:var(--muted);">Warm <code>Qwen3-4B-Instruct-2507</code> (<code>-c 16384</code>), <code>reviewer.py</code>, 5-line <code>Keeper</code>, OpenSearch 3.9.0 RRF, <code>lean-ctx</code>, and sealed <code>eh</code> MCP.</p></div>
      </div>
    `;
  }

  function renderCommands() {
    const q = state.cmdQuery.trim().toLowerCase();
    const rows = COMMANDS.filter((c) => !q || c.cmd.toLowerCase().includes(q) || c.desc.toLowerCase().includes(q) || c.group.toLowerCase().includes(q));
    return `
      <div class="section-head">
        <h2>Commands, Slash Commands &amp; TUI Hotkeys</h2>
        <p>Instant search across every v2 keyboard shortcut, slash command, and direct CLI verb.</p>
      </div>
      <input class="search-input" id="cmdSearch" type="search" placeholder="Search (e.g. F6, theme, /goal, /steer, diff, Ctrl+Y, ask)..." value="${esc(state.cmdQuery)}">
      <div class="card" style="padding:0;overflow:hidden;">
        <table>
          <thead><tr><th style="width:150px;">Category</th><th style="width:310px;">Shortcut / Command</th><th>Behavior</th></tr></thead>
          <tbody>
            ${rows.map((r) => `<tr><td><span class="tag iris">${esc(r.group)}</span></td><td><code>${esc(r.cmd)}</code></td><td>${esc(r.desc)}</td></tr>`).join("")}
            ${rows.length ? "" : `<tr><td colspan="3" style="color:var(--muted);text-align:center;padding:24px;">No matches for "${esc(state.cmdQuery)}".</td></tr>`}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderTeeth() {
    return `
      <div class="section-head">
        <h2>9-Row Teeth Table &amp; Security Boundaries</h2>
        <p>Rules are programs. Six rows execute real refusing tests in temporary state; three rows stay explicitly visible as gaps until enforcing programs exist.</p>
      </div>
      <div class="card" style="padding:0;overflow:hidden;">
        <table>
          <thead><tr><th style="width:190px;">Rule ID</th><th style="width:110px;">Status</th><th style="width:260px;">Program</th><th>Invariant</th></tr></thead>
          <tbody>
            ${TEETH.map(([id, st, prog, rule]) => `
              <tr>
                <td><code>${esc(id)}</code></td>
                <td><span class="tag ${st === "Enforced" ? "ok" : "warn"}">${esc(st)}</span></td>
                <td><code>${esc(prog)}</code></td>
                <td>${esc(rule)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderChapters() {
    return `
      <div class="section-head">
        <h2>Complete v2 Documentation Index (Chapters 01–22 + ADR-003)</h2>
        <p>Every chapter reflects Enforcer Harness v2's zero-Hermes architecture, Obsidian Iris design system, warm <code>Qwen3-4B-Instruct-2507</code> consultant, and 21-file test suite.</p>
      </div>
      <div class="grid-3">
        ${CHAPTERS.map(([num, file, title, desc]) => `
          <a class="chapter-card" href="../${esc(file)}">
            <span class="chapter-num">${num.startsWith("ADR") ? esc(num) : "CHAPTER " + esc(num)}</span>
            <span class="chapter-title">${esc(title)}</span>
            <span class="chapter-desc">${esc(desc)}</span>
          </a>
        `).join("")}
      </div>
    `;
  }

  function render() {
    if (state.view === "simulator") appEl.innerHTML = renderSimulator();
    else if (state.view === "inline") appEl.innerHTML = renderInline();
    else if (state.view === "architecture") appEl.innerHTML = renderArchitecture();
    else if (state.view === "commands") appEl.innerHTML = renderCommands();
    else if (state.view === "teeth") appEl.innerHTML = renderTeeth();
    else appEl.innerHTML = renderChapters();

    appEl.querySelectorAll("[data-story]").forEach((b) => b.addEventListener("click", () => {
      state.storyId = b.dataset.story;
      const st = STORIES.find((s) => s.id === state.storyId);
      state.tuiTab = st.tab;
      state.inspectKey = st.inspect;
      render();
    }));
    appEl.querySelectorAll("[data-tuitheme]").forEach((b) => b.addEventListener("click", () => {
      state.tuiTheme = b.dataset.tuitheme;
      render();
    }));
    appEl.querySelectorAll("[data-tuitab]").forEach((b) => b.addEventListener("click", () => {
      state.tuiTab = b.dataset.tuitab;
      const tabToInspect = { task: "sse_task", diff: "diff_tab", safeguards: "safeguards_tab", rules: "rules_tab", memory: "memory_tab", accounts: "accounts_tab" };
      state.inspectKey = tabToInspect[state.tuiTab] || "sse_task";
      render();
    }));
    appEl.querySelectorAll("[data-inspect]").forEach((el) => el.addEventListener("click", () => {
      state.inspectKey = el.dataset.inspect;
      render();
    }));
    const search = document.getElementById("cmdSearch");
    if (search) {
      search.focus();
      search.setSelectionRange(search.value.length, search.value.length);
      search.addEventListener("input", () => { state.cmdQuery = search.value; render(); });
    }
  }

  render();
})();
