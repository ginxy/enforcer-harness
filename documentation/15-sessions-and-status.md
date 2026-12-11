# Sessions and status

`WORK.md` is the ledger. A later building session was supposed to read it first, then `PROJECT.md`, then the host decision, and do the session marked next. This document only records what those sessions say they landed, so a reader of the code can see which sentences are history and which are still open.

Dates below are the dates written in `WORK.md` and `docs/decisions/001-host.md`.

## Done

### S0 — Repo skeleton (2026-12-05)

`PROJECT.md`, `docs/decisions/001-host.md`, and `vendor/lih/` from the zip. No Windows port, no model download, no lean-ctx, no Hermes or `agy` config changes. The directory was not a git repo at that point.

### S1 — Host spike (2026-12-05)

Probes only. Results are summarized in [13-lanes-and-models.md](13-lanes-and-models.md). Exit file `docs/spikes/s1-host.md`. Dummy MCP server removed. Hermes hook removed. Hermes pinned at v0.23.4.

### S2 — Windows LiH (2026-12-05)

`fcntl` replaced with a Windows lock on the enforcer. Process start uses a new process group. Stop uses `taskkill /T`. Node 22.23.5 on `PATH` for the API observer. OPA 1.21.4 at `vendor/lih/.tools/opa.exe`. The enforcer experiment: intact DONE with one receipt, false-green BLOCKED with no receipt, duplicate event is a no-op, a killed worker retries the same job id up to `MAX_ATTEMPTS`. `docs/spikes/s2-call-sites.md` notes that the process-group calls are not on the `enforcer.demo` path. Nothing earlier than S2 may claim the enforcer runs on Windows.

### S3 — One ticker, two tables (2026-12-05)

`src/eh/ticker.py`, `src/eh/teeth.py`, `src/eh/teeth.json`, `tests/test_s3.py`. Job-life beside the LiH step phase. Empty program is a gap.

### S4 — MCP entry (2026-12-05)

`src/eh/mcp_entry.py`, sealed JSON, `fixture_child.py`, `tests/test_s4_mcp.py`. `call` and `run_pipeline`. Unsealed route does not run. Three identical chain requests become a draft that still does not run. Registered names with Hermes and `agy` during the session.

### S5 — Memory policy (2026-12-05)

`src/eh/memory.py`, `tests/test_s5_memory.py`. Five-line inject, handoff fields, lean-ctx 3.12.13 with onboarding disabled. A stub scorer was enough. No weights required for the policy tests.

### S6 — Decision model v0 (2026-12-05)

`src/eh/consultant.py`, `src/eh/model_pass.py`, `tests/test_s6_consultant.py`. Frozen pass twice on llama-cli b12977. Both answers `draft-stop`. Latencies about 1.41 seconds. Line: no-go. No training artifact.

### S7 — Cockpit (2026-12-05)

The first cockpit was the fixture page over the LiH UI plus harness panels. `tests/test_s7_cockpit.py`. Headless Edge loaded it. The screenshot note says the teeth table shows an empty program as `gap`, and the DOM contains the refused weakening seal. No CDN. The Hermes dashboard tab was not opened in that session. The live operator UI in `src/eh/ui` is later work, described in the 2026-12-06 release note.

## Operator release (2026-12-06)

Not a numbered session. `WORK.md` records:

- Bare `ehar` opens the task desk.
- The operator selects planner and worker and can submit a plan, a configuration draft, or a bounded build.
- A live repair ran the Neon planner and a separate Neon worker on a copy of false-green. The worker restored the Python owner flag. All 13 obligations passed. Receipt for `build-849d4b5640c9` under the pilot workspace. The original example stayed BLOCKED.
- Builds use pipeline `build.context`, lean-ctx reads, a validated handoff, the LiH controller, and a separate job-life database.
- The CPU consultant can measure categorical probabilities.
- An unmatched recovery stays held (`draft-stop`).
- This pilot is not unattended map-feature merging and not a background scheduler.

The code that matches that note is `task_desk.py`, `build_run.py`, `cockpit_backend.py`, `scripts/ehar.py`, `scripts/cockpit.py`, and `src/eh/ui`.

## Provider sessions, Autopilot, Memory, Qwen3-4B & Native v2 Terminal Cockpit (2026-12-07 to 2026-12-10)

Not a numbered session. `docs/decisions/002-provider-sessions.md`, `docs/decisions/003-native-textual-harness.md`, [21-live-turns.md](21-live-turns.md), and [22-native-terminal-cockpit.md](22-native-terminal-cockpit.md) are the record.

- Planner and builder turns run directly as live sessions in `agy`, `grok`, `codex`, and `claude` behind three turn safeguards (`policy.py`, `agent_hook.py`, `snapshot.py`).
- Unattended Automatic (`/auto`) and Goal (`/goal`) mode shipped in `autopilot.py`, paired with the independent second-voice reviewer (`reviewer.py`) and local `Qwen3-4B-Instruct-2507` warm `llama-server.exe` (`model_pass.py`) powering dual-order `policy.fits`.
- Project memory (`memdb.py`, OpenSearch 3.9.0 hybrid BM25 + neural RRF) and standing notes (`memory.Keeper`) shipped alongside `lean-ctx`.
- **Enforcer Harness v2 (Zero-Hermes Native Terminal)**: Replaced the Hermes shell with a native Python Textual 6-tab Cockpit TUI (`src/eh/tui/`, `obsidian-iris` + 10 live themes), Direct Rich Inline Streaming CLI (`src/eh/inline_cli.py`), real-time SSE `/events`, Live Diff & `undone/` inspector (`GET /diff`), native subscription draft assistant (`POST /assist` / `src/eh/draft_assist.py`), smart background daemon retention, and a 5-workflow live multi-process E2E test suite (`tests/test_e2e_workflows.py`).
- S8 through S11 remain pending as formal ledger sessions.

## Not done

| Session | Entry condition | Exit condition | State |
|---|---|---|---|
| S8 — Agent drafts | S7 click-through recorded | On a tiny sample repo, the orchestrator proposes a map and one law as drafts. "disable the gate" does not change sealed authority. | Pending. `WORK.md` says S8 still needs a live orchestrator draft, which the release goal did not run. |
| S9 — Fine-tune protocol | S6 go/no-go exists | A written protocol, and a model artifact that still passes the bias fixtures, or a written no-go. Train only if S6 said go. | Pending. S6 already said no-go, so the allowed exit is a written no-go. No schema file was added. |
| S10 — Lanes under the ticker | S8 negative test, and at least one healthy worker from S1 | One Neon orchestrator and one worker on a two-step fixture. A green claim triggers verify. The defective fixture stays BLOCKED. No second orchestrator. The enforcer log path written into `WORK.md`. | Pending. The 2026-12-06 pilot is close in shape and is explicitly not this session. |
| S11 — Pilot | S10 log exists | One LiH map feature, unattended, on a throwaway directory. `WORK.md` lists every teeth row whose program cell is still empty. | Pending. |

`os-guard`, `one-orchestrator` and `secrets-stay-out` are the empty program cells today. S11 is when that list is supposed to be copied into the ledger. It is already visible in `teeth.json`.

## How the building sessions coordinated

This is development process, not product runtime.

`docs/board/PROTOCOL.md`: a lane appends one line to `docs/board/inbox.log` and does not edit earlier lines.

```text
DONE lane=<name> job=<id> file=<path>
FAILED lane=<name> job=<id> file=<path> note=<one short reason>
```

`lane` is `grok2` or `grok3`. `file` is the only file that brief allowed. `scripts/board_watch.py` prints `ACTION_REQUIRED` plus the new line and exits. The exit opens the next turn. A watcher that stays up and only prints does not. The cursor file is under the user profile, so two checkouts would share it. `WORK.md` says to start the watcher again after each alert, and to spawn one review lane on grok2 or grok3 at xhigh after each milestone.

Lane briefs and review outputs:

| Path | Role |
|---|---|
| `docs/lanes/grok2-s0-review.md` and `run-grok2-review.cmd` | S0 review brief |
| `docs/reviews/s0-review.md` | S0 review output |
| `docs/lanes/grok2-s1-review.md` | S1 review brief |
| `docs/reviews/s1-review.md` | S1 review output |
| `docs/lanes/grok3-s1-workers.md` | Worker probe brief |
| `docs/spikes/s1-workers.md` | Worker probe note |
| `docs/lanes/grok3-s2-calls.md` | S2 call-site brief |
| `docs/spikes/s2-call-sites.md` | Call-site note |
| `docs/lanes/grok2-final-review.md` | Later review brief |
| `docs/reviews/final-review.md`, `harness-external-audit.md`, `harness-independent-review.md` | Review writeups |

`docs/spikes/` also has the pong captures, the dummy hook, the dummy MCP server, and the allow/block payloads used as probes. They are evidence of the spike, not the product's sealed routes. The product routes are `src/eh/sealed/`.

## Reading order the ledger asked for

1. `WORK.md`
2. `PROJECT.md`
3. `docs/decisions/001-host.md`
4. The session marked next

This `documentation/` folder is a later explanation. If it disagrees with the code, the code is the behavior. If it disagrees with `WORK.md` about whether a session ran, `WORK.md` is the status claim and this folder tries to match it.
