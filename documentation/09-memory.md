# Memory

Compaction, the content-addressed read cache, and the transcript store are lean-ctx. `src/eh/memory.py` does not reimplement them. The harness owns the policy around them: how much text may be injected at startup, when a handoff may start a worker, and which decay class a fact belongs to.

The LeanCTX Cockpit binary is a different product with a separate license. This tree uses the npm package `lean-ctx-bin`. Install onboarding must stay off so that package does not write hooks into other agents. S5 recorded lean-ctx 3.12.13 installed with `LEAN_CTX_NO_ONBOARD=1`.

## Decay labels

```python
DECAY = {
    "instruction": "never",
    "decision": "slow",
    "lesson": "slow",
    "state": "hours",
}
```

`eh.memory.Keeper` is the one writer of the memory store (`memory.sqlite3` in the operator workspace). `admit(text, decision)` stores a single line only when the decision names one of the four classes and was acted on. `drop`, a hold, or any other option stores nothing. On the Memory page the operator either names the class or lets the CPU model score the `memory` catalog, where `drop` is the option tagged `enforce`. `items()` deletes what is past its class lifetime: `hours` is 8 hours, `slow` is 30 days, `never` does not expire. Both numbers can be changed on the page. `startup()` returns the first five live lines in the order instruction, decision, lesson, state, newest first, and counts the rest as omitted. It fails rather than trims when the five lines exceed the character budget. An agent can only offer a line through `draft_memory_item`, which stores nothing.

Recall of candidate source during a build goes through lean-ctx. It is not filtered by these classes.

## Startup injection

```python
inject(lines, budget=None) -> list[str]
```

Physical line count:

```text
sum over lines of: number of lines in (line + "\n")
```

If that sum is greater than 5, `InjectError` names the count and the cap. The caller's list is not modified. The test that feeds six lines checks the original list is intact after the exception.

If `budget` is not `None` and `len("\n".join(lines))` is greater than `budget`, `InjectError` is "Character budget exceeded". The failure is total. The function does not drop lines until the text fits.

The build runner calls `inject(startup or [], budget=2800)` and puts the joined text in the planner and worker prompt. The task desk, for plan and draft modes, takes the last accepted memory activity for the run and injects it with `budget=min(accepted budget, 2800)`. A rejected activity is not injected. If injection raises, the task fails before the CLI starts.

The memory page sends the textarea as a single list element. Newlines inside it count as physical lines because of `splitlines`. The default budget field is 2800. The check is recorded even when it fails, so the page can show "Entire injection refused" and still keep the previous accepted text on screen.

`PROJECT.md` also says the inject must fit the LiH character budget when a contract is in force. The build hard-codes 2800, which is the same default `lih context` mentions as a character budget in the vendor tools (`context` default in code is 2800 in `lih.project.context`). Overflow fails the build. It does not trim.

## Handoff packet

Required fields, in order: `phase`, `obligations`, `evidence_path`, `next_job`, `digest`.

`accept_handoff(packet, phase)` returns:

- If any required field is missing, `None`, `""`, or `[]`: `{started: false, phase: <the phase argument, unchanged>, missing: [...]}`.
- Otherwise: `{started: true, phase: packet["phase"], missing: []}`.

It does not check that `evidence_path` exists, that `digest` is 64 hex characters, or that `obligations` is a list. A non-empty string satisfies the emptiness test. The build runner fills the fields with real values and treats `started: false` as a hard stop before the worker process exists.

The enforcer is not moved backward by a failed handoff. The function returns the caller's phase. The build simply does not start the worker. `PROJECT.md` says an incomplete packet leaves the enforcer in the previous phase. The code matches that by not ticking.

The memory page shows "Held · missing …" from the same function and does not start a worker either. That page is a validator and a log, not a dispatcher.

## lean-ctx lookup

`lean_ctx_binary`:

1. `lean-ctx.cmd` on `PATH`. If found, prefer `<that dir>/node_modules/lean-ctx-bin/bin/lean-ctx.exe` when that file exists.
2. Otherwise `lean-ctx` on `PATH`, then the `.cmd` shim.

The portable ZIP places `lean-ctx.exe` on `runtime\bin`, which the launcher puts on `PATH`. `model_pass` is unrelated. Do not confuse the two binaries.

`recall(path)` requires the binary. It resolves the path, finds a project root by walking parents for `PROJECT.md` plus `src/eh`, and runs the read command above. `--fresh` skips a stale cache. `-m full` asks for the full mode the S5 note called the policy read. The stdout string is the file body the build embeds in the worker prompt.

`project_root` falls back to the file's parent when it is not inside this harness checkout. Reading a candidate under a demo directory still uses the harness root as `cwd` when the walk finds it, because the candidate path's parents include the checkout only if the demo lives inside the checkout. A demo under `%LOCALAPPDATA%` does not. Then `cwd` is the candidate file's parent. lean-ctx is still pointed at the absolute file path.

## What is stored

Accepted and rejected checks are rows in `operator.sqlite3` `activity`, kind `memory`, scoped by the fingerprint of the run identity (run id, authority digest, candidate digest, evidence time). They are not a vector database. They are the audit of what the operator validated.

The build copies the last accepted lines into the prompt. It does not write a new memory row of its own. Task rows are a different activity kind, `task`, scoped by project path plus run identity.

## Admission and the consultant

Catalog `memory` is the specified place to decide instruction versus decision versus lesson versus state versus drop. `drop` carries `enforce: true`, so the bias rules prefer it unless another option wins by the configured margin. The build path does not ask this catalog. Wiring admission to a keeper job is future work. Until then, the only automatic memory behavior is the five-line cap, the character budget, the handoff field check, and lean-ctx reads of declared source.
