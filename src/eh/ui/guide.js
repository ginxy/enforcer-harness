"use strict";

const guide = {
    Overview: {
        title: "Start here",
        use: "Select intact or false-green at the top. Open Enforcer to see the last job and the next permitted action. Open Logic or Contract map to trace a blocking rule to its evidence.",
        fields: {
            "Selected run": "Every recorded verdict, artifact, activity log, and draft shown here belongs to this run. Use the same run name when asking the assistant to inspect or draft a change.",
            "Candidate": "Digest of the candidate files LiH verified. A source change requires fresh verification.",
            "Authority": "Digest of the rules and observer bindings used for the recorded verification. The current editing pin appears separately in Configuration.",
            "Observed": "When the gate produced the recorded evidence. Demo runs are historical, even when the configuration and activity panels are live.",
            "Refresh": "Reload the selected run. Use this after the Draft Workbench saves a draft or another window changes the editing workspace."
        }
    },
    Enforcer: {
        title: "Why did this run stop?",
        use: "Read the highlighted phase, then open the gate decision or receipt. Expand Transition guards and permitted actors to see which event can move each phase. Draft changes from the job-life or teeth tables.",
        fields: {
            "LiH verification": "Tracks completion, independent verification, and receipt recording. The gate worker alone may produce verification.passed.",
            "Last event / Actor / Transition": "The most recent accepted event, its producer, and the phase change it caused.",
            "Job / Attempts / Status / Evidence": "The scheduled work, number of tries, job result, and link to its recorded output.",
            "eh job life": "Tracks reading, stamping, merging, and closure. READING requires a file. Red main blocks merge and close. Some reports have no bound job-life state.",
            "Teeth programs": "Each row describes a rule and the program intended to enforce it. A blank or unresolved program is a gap. Draft opens an editable proposal."
        }
    },
    Logic: {
        title: "Trace an obligation to its proof",
        use: "Choose the recorded contract to investigate this run, search by rule ID or statement, then select a rule to see its reason, prerequisites, and actual artifacts. Choose a taskboard feature to inspect its proposed obligations and write scope.",
        fields: {
            "Feature or contract": "The chat contract uses the selected run’s recorded evidence. Taskboard features use a separate pinned map and show obligations awaiting verification.",
            "Law / Verdict / Observer": "The requirement, Rego result, and collector providing evidence. PASS can be blocked by a failed prerequisite. FAIL means the check failed, UNKNOWN means evidence is insufficient, and ERROR means evaluation could not complete.",
            "Prerequisites / Blocked by": "Rules that must hold first, and the subset that prevented this obligation from passing.",
            "Observer program / Rego predicate / Observed artifacts": "Code that collects the fact, policy that judges it, and the measurement files from this run.",
            "Derived scope / Feature-by-law matrix": "Paths a feature would be allowed to change and counts of obligations the map derives for each feature and law."
        }
    },
    "Contract map": {
        title: "Follow rule dependencies",
        use: "Select a colored rule node with the mouse or Tab and Enter. The right-hand inspector shows its result and dependency chain. Choose Inspect real evidence to open the observer and its artifacts, or Draft this rule to propose a change.",
        fields: {
            "Nodes / Arrows": "Nodes are mandatory rules. Arrows point from a prerequisite to the rule that depends on it.",
            "Decision reason / Raw observation status": "The gate’s explanation and the observer’s own result before prerequisite checks.",
            "Observer binding / Rego check": "The collector name and the predicate that turns its facts into a verdict."
        }
    },
    Configuration: {
        title: "Draft, preview, and review changes",
        use: "Choose an item type and item, edit the proposed version, and save it. Reopen a saved draft to compare with its base and preview the impact on obligations, jobs, and rights. The preview offers a review hold or a seal for an eligible tightening.",
        fields: {
            "Item type / Item": "Select a chat law, observer binding, taskboard feature or law, job-life transition, or teeth program. The item is the existing entry to revise.",
            "Current editing pin / Sealed base": "The digest of the authority used for editing and the exact values the draft was based on. A newer editing pin makes an earlier approval stale.",
            "Automatically seal validated tightenings on save": "Allows the operator’s save to adopt a proven tightening. Agent proposals always wait for human review. The current seal path accepts added prerequisites on an otherwise identical mandatory chat law.",
            "id / statement / category / requires": "A law’s stable ID, requirement text, grouping, and mandatory prerequisites. In a taskboard law, each prerequisite also specifies which element it applies to.",
            "observer / check / case": "The evidence collector, the Rego check, and the scenario ID used by a case check. Other binding fields identify the corresponding evidence for their selected check.",
            "title / story / depends_on / extends": "The feature’s name and goal, features it needs, and features it can extend. Entity, endpoint, field, and scenario lists use structured JSON.",
            "formal / applies_to / measure / predicate / test": "A map law’s formal expression, element selectors, collector, Rego predicate, and whether it requires a generated test.",
            "from / to": "The current job-life phase and the proposed next phase. The preview exercises green main, red main, and missing evidence.",
            "rule / program": "A teeth row’s expected behavior and the program that implements it. An unresolved program appears as a gap.",
            "Saved draft / Base / Decision / Version": "The proposal, authority digest it was written against, review outcome, and resulting editing pin. Reopen recovers the saved fields."
        }
    },
    MCP: {
        title: "Inspect and probe the tool entry",
        use: "Enter an intent and choose Call, or enter a pipeline ID and choose Run pipeline. The same chain requested three times becomes a draft. Try its draft ID in Run pipeline to see the refusal.",
        fields: {
            "Route / Pipeline / Seal": "A route maps an intent to a result source. A pipeline is a named chain. Unsealed entries are refused.",
            "Execution / Source": "Whether the probe contacts a real local fixture child or returns configured fixture data.",
            "Intent or pipeline ID / Chain steps": "The exact route or pipeline name, or a comma-separated ordered list of steps.",
            "Requests, misses and draft chains": "Run-scoped records of calls, unknown intents, and repeated chains. Request count and callable describe the recorded chain."
        }
    },
    Memory: {
        title: "Validate startup context and handoff",
        use: "Enter the proposed startup text and character budget, fill in the handoff fields, then check both. A rejected injection preserves the last accepted text. An incomplete handoff identifies each missing field.",
        fields: {
            "Decay": "Instructions never decay, decisions and lessons decay slowly, and transient state decays on an hours scale. Recall uses lean-ctx.",
            "Startup text / Character budget": "The exact text to inject and its character limit. The entire text is refused if it exceeds the budget or five physical lines.",
            "phase / obligations / evidence_path": "The handoff phase, outstanding checks, and where to find the evidence.",
            "next_job / digest": "The permitted next job and authority digest for the handoff.",
            "Last accepted startup injection": "The exact text from the most recent successful injection check for the selected run."
        }
    },
    Decision: {
        title: "Inspect the consultant’s choices",
        use: "Choose a catalog and describe a situation. Run the CPU readout to see the probability of each available choice. The result is advice for the operator.",
        fields: {
            "Active catalog / Option / Enforce": "The situation being evaluated, its allowed options, and which options get the enforcement bias.",
            "prior / margin / threshold": "The score bonus for enforce choices, how much a different choice must lead by, and the minimum eligible score before acting.",
            "Shared hold / selected option": "Shared hold means the consultant abstained. A selected option belongs to the catalog. Neither result issues a gate verdict.",
            "Latency / probabilities": "Elapsed seconds for the consultation or CPU readout. Per-option probabilities are available only if the backend reports them."
        }
    }
};
