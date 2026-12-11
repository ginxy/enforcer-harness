# Lanes and models

The operator names which subscription pays. The harness does not rotate accounts, and it does not read `GEMINI_API_KEY` to reach Neon.

A Task-page turn opens a live session through `src/eh/sessions.py`. The same lane ids are used. `task_desk.invoke` is the headless one-shot used by `ehar build`, by a task-desk draft, and by the shell's `/host` endpoint. That helper runs in a temp directory with the plan or read-only flags below. See [Live turns](21-live-turns.md).

## The table the task desk actually calls

From `src/eh/task_desk.py`. `installed` is `shutil.which(cli)` at request time.

### Orchestrators (`LANES`)

| Key | Label | Executable | Model argument |
|---|---|---|---|
| `neon` | Neon Orchestrator | `agy` | `gemini-pro-orchestrator-neon` |
| `grok` | Grok | `grok` | `grok-4.7` |
| `opus` | Opus via Claude | `claude` | `opus` |
| `opus-google` | Opus via Antigravity | `agy` | `claude-opus-5-5-high` |
| `codex` | Codex | `codex` | `gpt-6.2-astra` |

### Workers (`WORKERS`)

| Key | Executable | Model argument |
|---|---|---|
| `neon-worker` | `agy` | `gemini-4-neon-high` |
| `codex` | `codex` | `gpt-6.2-astra` |
| `opus` | `claude` | `opus` |
| `opus-google` | `agy` | `claude-opus-5-5-high` |
| `grok` | `grok` | `grok-4.7` |

`neon` and `neon-worker` are different model ids on purpose. The test `test_nonexistent_planner_is_visible_and_neon_roles_are_distinct` locks that.

Hermes is not used in Enforcer Harness v2 (`docs/decisions/003-native-textual-harness.md`). The terminal cockpit is native Python Textual (`src/eh/tui/`), the inline CLI is Rich (`src/eh/inline_cli.py`), and the native draft assistant (`src/eh/draft_assist.py` / `ehar ask`) calls your chosen subscription CLI directly in read-only mode.

`claude`'s `opus` argument is the provider alias. `README.md` says the Anthropic `opus` identifier is a provider-managed alias. `opus-google` is a different route to an Opus-class model through `agy`, on the Google login.

## Flags on the headless helper

`invoke` uses a temporary directory as `cwd`. A live Task-page session uses the project directory and the policy in chapter 21. The flags in this table are the confinement of the helper, which is the sealed-copy build and the draft assistant's one-shot.

| CLI | Confinement the harness passes | Output the harness trusts |
|---|---|---|
| `agy` | `--mode plan`, `--sandbox`, `--print-timeout 240s`, `--output-format json` | JSON `response` only if `status` is `SUCCESS` |
| `grok` | `--permission-mode plan`, `--no-subagents` | stdout |
| `claude` | `--permission-mode plan`, `--strict-mcp-config`, `--tools Read,Grep,Glob`, `--no-session-persistence` | stdout |
| `codex` | `exec`, `--sandbox read-only`, `--ephemeral`, `--skip-git-repo-check` | the last-message file |

Timeout 300 seconds. The prompt is an argument for `agy`, `grok`, and `claude` (`-p`). For `codex` it is stdin, because `exec` reads the task from stdin when `-` is the last argument.

A missing executable raises before the process starts and names the CLI to install. A timeout names the lane and "five minutes". A non-zero exit keeps the last three lines, capped at 700 characters, and otherwise says to check that CLI's login.

## What S1 measured

`docs/decisions/001-host.md` and `docs/spikes/s1-host.md` are the host decision. The measured facts that later code relies on:

- `agy` is the official Antigravity CLI. Headless `-p` / `--print` works. Orchestrator (Neon) answered `pong`. Models on that login included Neon, Orchestrator, and Claude Opus / Sonnet ids. Codex was not in `agy models`.
- `agy` accepted a dummy MCP server and then dropped it. No plugin or settings file that refuses a shell command before it runs was found. The dummy server was removed at the end of the spike.
- `codex exec --skip-git-repo-check` answered `pong`. Without that flag the directory was not a trusted git repo and the model was not reached. The task desk still passes `--skip-git-repo-check`.
- `claude -p` did not answer. The credit balance was too low. The lane remains in the table so it can be selected when the CLI is installed and funded.
- Hermes Agent v0.23.4, git `8fc037444731`, had a `pre_tool_call` hook that can block or fail closed. The spike's hook was removed afterward. `WORK.md` says not to fork Hermes. The pin is that version.
- Nested plugins that drive `agy` from inside Hermes (`antigravity-agy`, `antigravity-oauth`) stay off. The decision records that Google's developer forum described `agy -p` in the user's own scripts as allowed, and another coding agent delegating to `agy -p` as not allowed. The harness the user starts is the process that launches `agy`. Hermes chat does not launch `agy`.

## The OS guard, as specified and as shipped

`docs/decisions/001-host.md` expected an OS guard because, at the time of that note, `agy` had no pre-tool hook. `docs/decisions/002-provider-sessions.md` replaces that paragraph.

What a live turn does:

- `policy.py` refuses a write outside the approved files and refuses a shell command that is not look-only, the approved check, or an approved program.
- `agent_hook.py` is installed for `agy` and `claude` for the length of the turn, and is self-tested before the session starts.
- `snapshot.py` puts back watched files the turn was not allowed to change.

`task_desk.invoke` still passes `agy --sandbox` and `--mode plan`, still uses a temp directory, and still keeps only the captured text. `ehar build` still applies edits only through `apply_edits`.

There is no Python module that intercepts `CreateProcess` for every program on the machine. The teeth row `os-guard` still has an empty program cell. A program the policy allowed can change the machine, and the snapshot repairs only watched files inside the project. LiH `logic/shell.py` and `logic/hooks.py` are not wrapped around the vendor CLIs.

## Local consultant model

Separate from the lanes. No network account.

| Piece | Pin in this tree |
|---|---|
| Weights | `Qwen3-4B-Instruct-2507`, quant `Q4_K_M` (Apache-2.0), file name `qwen3-4b-instruct-2507-q4.gguf` (override with `EHAR_DECISION_WEIGHTS`) |
| Engine | llama.cpp build b12977, warm `llama-server.exe` (`IDLE_SECONDS = 90.0`) and `llama-cli.exe` |
| Threads | Dynamic: `min(16, max(4, cpu_count // 2))` |
| Context | `16384` (`CONTEXT_SIZE = 16384`) |
| Fine-tune | no-go |

The download URL is in `model_pass.py`. A portable ZIP already contains the files under `runtime/`, and those paths win over the cache.

## Independent second-voice reviewer (`src/eh/reviewer.py`)

During unattended Automatic and Goal runs, `src/eh/reviewer.py` runs an independent read-only review on a different installed vendor CLI (configurable via `EHAR_REVIEWER`) comparing unattended plans and builder reports against requests and plans. A `REVIEW CONCERN:` verdict triggers a replan automatically. Set `EHAR_REVIEWER=off` to disable.

## Other pinned tools

| Tool | Where the pin lives | Used for |
|---|---|---|
| Python | `vendor/lih/.venv` from `uv sync --locked`, or `runtime/python` in the ZIP (`textual==8.2.8`, `rich==15.0.0`, `jsonschema==4.25.1`, `pytest==8.4.2`, `pytest-asyncio==1.5.0`) | Native TUI, Inline CLI, Cockpit, gate, pytest |
| Node | 22.23.5, or any Node 22 the installer found | Chat example's Node server, lean-ctx's neighborhood |
| OPA | `vendor/lih/tools.json` asset hash, 1.21.4 windows-amd64 | `data.lih.decision` and v2 derive/decide |
| lean-ctx-bin | 3.12.13 in the S5 note and the README | `lean-ctx read`, search, outline, repomap |
| OpenSearch (optional) | `C:\Tools\OpenSearch\<newest>` or `EH_OPENSEARCH_HOME` | Hybrid BM25 + neural RRF project memory (`127.0.0.1:9210`) |

Java is not required for `ehar`. Quint model checking is optional inside the vendor tree.

## One orchestrator

`TaskDesk.lock` is one lock per cockpit process for sealed-copy builds and drafts. A live project allows one busy phase at a time (`project_active`). The planner session and the builder session run one after the other. `PROJECT.md` allows a second orchestrator only when a sealed law names one. The consultant catalog `split` defaults toward `deny`. No build code reads that catalog. The teeth row `one-orchestrator` is still an empty program cell. The practical enforcement today is the single busy phase, the task-desk lock, and the single pair of sessions.

## Quota

The lane catalog in the design is "configured lanes whose quota window is open". The code's `lanes()` reports whether the executable exists. It does not ask the vendor whether the quota window is open. A quota failure shows up as a non-success `agy` status or a non-zero exit, and the task becomes an error string. The candidate copy is unchanged if the failure is before `apply_edits`, and unchanged by a later gate failure only in the sense that the original demo is a different directory. The build's own copy may already contain edits when verification fails. That copy is the thing to inspect. The demo's `false-green` candidate is not written by the build.
