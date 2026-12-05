# LiH entry point

Run `./lih context --focus <RULE-ID>` for the task's contract and prerequisites.
Run `./lih check` for structural validation, never acceptance.
For YORA use the project printed by `./lih yora` with `--project`; its source
catalogue is on-demand, not startup context. The portable demo is not YORA evidence.

The approved authority, not this file, determines all mandatory obligations.
`./lih gate --authority <sealed-bundle> --candidate <source-root>` collects
fresh evidence and exits nonzero unless every required gate passes.

Do not edit authority to make a candidate pass. Missing, stale, skipped, or
unobservable evidence is not green. A dashboard is a historical explanation,
not authorization. Production enforcement needs an externally pinned authority
and a trusted runner outside the agent's write permissions.

Setup, examples, and trust boundaries: `README.md`. Do not preload the research
documents or the whole contract catalogue.

v2 logic engine (map → laws → Rego → hooks → unattended `./lih drive`):
`docs/engine.md`, `docs/authoring.md`; `docs/atlas.html` is the diagrammed reader's guide. Inside a governed candidate, follow its
own `AGENTS.md` and use `./lih next|scope|verify|submit`. Never edit engine
Python (`src/lih/logic/`) while a drive runs: the pin covers it.

Project history, verified results, known gaps, and debugging lessons:
[`MEMORY.md`](MEMORY.md) (read relevant sections on demand; it is not acceptance authority).
