# MCP entry

The model sees one sealed harness server, not a bag of downstream servers. `PROJECT.md` calls the tools `call` and `run_pipeline`. That server is `src/eh/mcp_entry.py` (invoked via `scripts/eh_mcp.py --stdio`). Child names stay inside the process. They are not listed in `tools/list`.

In v2, draft proposals and assistant queries run natively inside the cockpit (`src/eh/draft_assist.py` via `POST /assist` / `ehar ask` and Tab `[4] Rules, LiH & Drafts`) without Hermes. The legacy `scripts/ehar_drafts.py` stdio bridge (`inspect`, `propose`, `preview`) is retained only for backward-compatible script tests. Agents running sealed routes always use `scripts/eh_mcp.py`.

## Sealed data

Loaded from `src/eh/sealed/` unless the CLI passes `--routes` and `--pipelines`. A workspace-bound stdio process refuses custom route files. It uses the shipped files so a caller cannot point the server at a writable substitute.

`routes.json`:

| Intent | Sealed | Dispatch |
|---|---|---|
| `chat.read` | yes | Child process `fixture_child`. Stdin is the intent and payload. Stdout is the result. |
| `draft.route` | no | Refused. Reason `unsealed`. Child does not start. |
| `contract.context` | yes | Reader `contract`. Requires a bound reader. Returns `lih.project.context`. |
| `candidate.sources` | yes | Reader `lean-ctx`. Recalls each declared candidate file. |
| `project.plan` | yes | Reader `project-plan`. The approved plan, as recorded. The harness reads it back before each build. |
| `project.search` | yes | Reader `lean-search`. Places in the project for a query. |
| `project.outline` | yes | Reader `lean-outline`. One file's structure without its body. |
| `project.map` | yes | Reader `lean-map`. The project's most connected files and symbols. |
| `project.memory` | yes | Reader `project-memory`. Lines from this project's memory for a query. |

`pipelines.json`:

| Id | Sealed | Body |
|---|---|---|
| `chat.pipeline` | yes | Fixed result `{"messages": ["hello"]}`. No steps. |
| `build.context` | yes | Steps `contract.context`, then `candidate.sources`. |

A route with a `reader` does not look at `result` or `child`. A missing reader binding returns "A bound candidate is required" and does not guess. A `child` other than the literal `fixture_child` returns "unresolved child".

## Call results

`Entry.call` returns a dict. Shapes:

| Situation | Fields that matter |
|---|---|
| Unknown intent | `ok: false`, `miss: true`, `ran: false`, `result: null` |
| Unsealed route | `ok: false`, `refused: true`, `reason: unsealed`, `ran: false` |
| Reader success | `ok: true`, `ran: true`, `source` is the reader name, `result` is the reader return value |
| Child success | `ok: true`, `ran: true`, `source: "local fixture process"`, `result` parsed from the child stdout. The child name is appended to `child_runs`. |
| Child non-zero | `ok: false`, `ran: false`, `reason: "child refused intent"` |
| Configured result, no child and no reader | `ok: true`, `source: "configured fixture result"` |

`fixture_child.py` accepts only intent `chat.read`. Any other intent exits 2. It returns `{"messages": ["hello"]}` and copies `payload.echo` onto the result when that key is present. The cockpit probe sends `echo: "Operator probe"`.

The child is started as `[sys.executable, fixture_child.py]` with a 10 second timeout. Its name is not in `Entry.tools()`, which returns only `["call", "run_pipeline"]`. `handle({"tool": "tools"})` also reports `child_advertised: false`. S4 checked that `agy mcp list` showed `eh` and not `fixture_child`.

## Pipelines

`run_pipeline`:

- Unknown id, or a known id with `sealed` false, including a draft: `ok: false`, `refused: true`, `reason: unsealed`, `ran: false`.
- A sealed pipeline with `steps`: calls `call` on each step in order. The first failure is returned with the pipeline id added. Success returns `result` as a list of step results.
- A sealed pipeline with a fixed `result`: returns that object.

`request_chain(steps)` counts identical tuples in memory. The count lives on the `Entry` instance, not in a file, except when the cockpit records each probe.

- Count 1 or 2: `{count, draft: null, callable: false}`.
- Count 3 or more: creates `drafts["draft:" + "/".join(steps)] = {sealed: false, steps}` and returns the draft id, `callable: false`, and the result of `run_pipeline` on that id, which refuses.

The draft is not callable until something seals it. Nothing in this module seals a pipeline. Sealing a pipeline is not a GUI action. The sealed set is the JSON file shipped in `src/eh/sealed/`.

The cockpit MCP panel replays chain counts from recorded activity before handling `request_chain`, so three probes of the same step list still produce a draft after a restart of the entry object. The in-memory counter on a long-lived stdio process is its own process lifetime.

## Stdio protocol

`serve_stdio` speaks MCP over stdin/stdout.

Writes are one JSON object per line, UTF-8, no extra spaces, then `\n`. The comment in the code says Content-Length frames are not what this server writes, because they do not parse for the clients it targets.

Reads accept either:

- a line that is a JSON object, or
- a `Content-Length:` header, then headers, then a body of that length.

Blank lines are skipped. EOF returns 0.

Handshake versions the server will echo: `2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25`. Any other offered version is replaced with `2025-11-25`.

| Method | Result |
|---|---|
| `initialize` | `protocolVersion`, capabilities `tools.listChanged: false`, server info name plus version. The entry server says name `eh`, version `0.1.0`. The Hermes draft server says name `enforcer_harness` through the same writer. |
| `tools/list` | The two tools, or the three draft tools. |
| `ping` | `{}` |
| `tools/call` | `content: [{type: text, text: <json>}]`. `isError` is true only when dispatch raises `ValueError`, `KeyError`, `TypeError`, `OSError`, or `RuntimeError`. A structured miss (`ok: false`) is a successful tool result whose JSON says the call did not run. |
| notifications (`id` absent) | Ignored. |
| anything else | JSON-RPC error `-32601`. |

`scripts/eh_mcp.py` only inserts `src` and `vendor/lih/src` on `sys.path` and calls `mcp_entry.main`. That is how Hermes and `agy` can spawn it without a pre-set `PYTHONPATH`.

### Workspace binding

```text
python scripts/eh_mcp.py --stdio --workspace <dir> --demo <dir> --run <run>
```

This constructs an `Operator`, loads the run's authority by the decision's digest, and binds readers to that run's candidate. Each `call` and `run_pipeline` inserts an `activity` row of kind `mcp` under the fingerprint of the run identity. Unbound `--stdio` (no workspace) still serves the sealed routes. Fixture routes work. Reader routes fail closed with "A bound candidate is required". Activity is not recorded. The README calls that an unbound session with no run attribution.

`--routes` or `--pipelines` together with `--workspace` is a parser error.

Batch mode, used by tests and by a file of scripted requests:

```text
python -m eh.mcp_entry --routes routes.json --pipelines pipelines.json --requests requests.json --out responses.json
```

No stdio handshake. One JSON list out.

## What the build uses

`build_run` does not spawn a stdio server. It constructs `Entry` in-process with the shipped routes and pipelines and the bound readers, then calls `run_pipeline("build.context")`. The contract text and the lean-ctx file bodies are the pipeline result. If lean-ctx fails, `recall` raises and the pipeline call fails. The build stops in "Reading candidate".

`memory.recall` runs:

```text
lean-ctx read <absolute path> -m full --fresh
```

with `cwd` at the harness project root when that root contains `PROJECT.md` and `src/eh`. Timeout 60 seconds. Non-zero exit becomes `RuntimeError` with stderr or stdout. See [09-memory.md](09-memory.md).

## Registration notes and live turn delivery

On a live Task turn, `scripts/cockpit.py` publishes `EHAR_MCP` pointing at `scripts/eh_mcp.py --stdio`, and `scripts/project_job.py` offers that single sealed `eh` MCP server to each vendor CLI session so agents can call `project.plan`, `project.search`, `project.outline`, `project.map`, and `project.memory` without exposing downstream tools.

*Historical S4 note (`WORK.md`)*: S4 verified `agy mcp list` named `eh` and not `fixture_child`. `unity-mcp` was left untouched on the dev machine and is never started by `ehar`. The installer does not edit global `agy` MCP config. An operator who wants the build entry on a standalone coding CLI registers `scripts/eh_mcp.py --stdio` themselves.

## Misses are data

An unknown intent is a structured miss. The entry does not fuzzy-match a nearby route. The consultant catalog `mcp-miss` has options `refuse`, `bind-route`, and `draft-pipeline`. The MCP server does not call the consultant. The Decision page can exercise that catalog. A draft pipeline created by `request_chain` is still unsealed, which matches the catalog note that a draft is not executed.
