# Memory

Three things hold what an agent knows beyond its own conversation:

- Standing notes: lines the operator enters. `eh.memory.Keeper`, SQLite, five lines at the start of every turn.
- Project memory: `eh.memdb`, an OpenSearch node on this PC. The harness writes it and recalls from it by itself.
- lean-ctx: reads, project search, file outlines and the project map. It holds no memory here.

## Project memory (OpenSearch)

`src/eh/memdb.py`, standard library only. The node is the harness's own: OpenSearch from `C:\Tools\OpenSearch\<newest>` (or `EH_OPENSEARCH_HOME`), started with its own configuration, data and logs under `%LOCALAPPDATA%\EnforcerHarness\memdb`, on `127.0.0.1:9210` (`EH_MEMDB_URL`). It shares the installation with any other node on the PC and nothing else. Heap is 1 GB (`EH_MEMDB_HEAP`). The server starts it (`memdb.boot`), sets it up once and stops nothing when it exits. `EH_MEMDB=0` keeps the server from starting it.

### Indices

One index template `eh-memdb` covers `eh-*`. A project's prefix is `eh-<folder name>-<8 hex of its path>`.

| Index | Holds | Fades |
|---|---|---|
| `<prefix>-memories` | instruction, decision, lesson | instruction never; decision and lesson by disuse, half-life 60 days, floor 0.5 |
| `<prefix>-state` | state lines | half-life 3 days, deleted after 14 days |
| `<prefix>-runs` | one record per task, id `run-<task id>` | half-life 30 days, floor 0.3 |
| `eh-all-memories` | the operator's standing notes, mirrored | never |

A document has title, body, kind, who, task, files, tags, result, confidence, operator_confirmed, created, updated, last_accessed, access_count and a 384-dimension vector of title and body.

### What is written, and by whom

Nothing has to be entered by hand.

- After every build the harness writes the task's record: request, goal, files, check, result, what the operator said, the rounds and the end of the builder's report. A repeat of the task updates the same document.
- A builder reply may end with up to three `LESSON: ` lines. The harness stores each as a lesson with confidence 0.6. The agent names the lesson. The harness is the writer.
- Standing notes are mirrored into `eh-all-memories`, so a note beyond the first five is still recalled when it matches.
- The operator can add a line: Memory page, or `/remember TEXT` in the terminal. Those are confirmed and do not fade.

With the node down a write goes to `outbox.jsonl` and is sent by the next `flush` (server start).

### Recall

`memdb.search` sends one `hybrid` query: a keyword query (title^4, tags^3, files^2, body) and a `neural` vector query with a similarity floor (`EH_MEMDB_NEAR`, 0.66). The search pipeline `eh-rrf` fuses the two rank lists by RRF, rank constant 60. The harness then multiplies each hit by its decay, by `0.5 + 0.5 * confidence` and by 1.15 when the operator confirmed it. Without a deployed model the keyword query runs alone.

The embedding model is `all-MiniLM-L6-v2`, registered inside the node by ML Commons. Ingest pipeline `eh-embed` fills the vector on every write.

Every planner and builder turn starts with `memdb.recall(project, task text)`: at most five lines within 1500 characters, the task's own record left out. The prompt says these are records, not orders. A node that does not answer gives no lines and never stops a turn. The log shows `Memory · N recalled line(s) given to the planner · hybrid-rrf`. Recalled documents get `last_accessed` and `access_count`, so unused ones fade first.

Agents can also ask during a turn: connector route `project.memory` with a payload field `query`.

### Operator surfaces

- Page Memory, section 4: node state, counts per index, search, newest documents, forget, add.
- Terminal: `/memory [QUERY]`, `/remember TEXT`, `/forget ID`.
- Shell: `python -m eh.memdb start|setup|status|search|recent|put|forget|flush --project DIR`.

## lean-ctx

`lean-ctx-bin` 3.12.13, installed with `LEAN_CTX_NO_ONBOARD=1` so it writes no hooks into other agents. The LeanCTX Cockpit binary is a different product and is not used. The harness calls the program itself; the agents' own configuration stays untouched.

| Use | Call | Where |
|---|---|---|
| Places for the planner | `semantic-search <task> --json -k 8` | First planning turn only. Up to 1500 characters of `file:line · symbol`. |
| Search for agents | the same, `-k 10` | Connector route `project.search`, payload `query`. |
| File outline | `read <file> -m map` | Connector route `project.outline`, payload `file`. Names, signatures and line numbers without the body. |
| Project map | `repomap --max-tokens 1200` | Connector route `project.map`. |
| Exact read-back | `read <file> -m full --fresh` | The approved plan before each build, and the files sealed rules cover. Uncompressed on purpose: the text is compared byte for byte. |

A lean-ctx call that is slow or fails gives nothing and the turn goes on. lean-ctx does not rewrite what an agent's own tools read. Wrapping the agents' CLIs with lean-ctx hooks would do that, and would also put a second tool path beside the enforcer's policy, so it stays off.

## Standing notes

`memory.Keeper` in `memory.sqlite3` is the operator's list. The Inside memory page and `/remember` add a line. Every planner and builder turn calls `standing_notes`, which injects the first five live lines under a 2800 character budget. A budget failure omits the block and the turn still starts. Notes past the five lines stay in the store and are mirrored into the OpenSearch index `eh-all-memories`, so a later recall can still find them.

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

Catalog `memory` is the specified place to decide instruction versus decision versus lesson versus state versus drop. `drop` carries `enforce: true`, so the bias rules prefer it unless another option wins by the configured margin. The build path does not ask this catalog. The automatic memory is the project memory above. The standing notes stay the operator's own lines.
