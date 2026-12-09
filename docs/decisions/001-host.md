# 001 — Host split

Date: 2026-12-05. Status: accepted for S0. Amend only from an S1 spike note.

## Decision

Hermes Agent is the portable host. The official Antigravity CLI (`agy`) is the process that runs Gemini 4 Neon and Orchestrator (Neon). The product is not built on the Antigravity Python SDK. Community plugins that drive `agy` from inside another agent (`antigravity-agy`, `antigravity-oauth`) stay off.

The harness the user starts launches the official CLIs. That is the consumer-plan path Google’s developer forum described in November 2026: `agy -p` in the user’s own scripts is allowed; another coding agent delegating to `agy -p` is not.

## Measured on this PC

- `agy` 1.5.25, `%LOCALAPPDATA%\agy\bin\agy.exe`. Headless: `-p` / `--print`, `--output-format json|stream-json`, `--model`, `--json-schema`. Models on this login include `gemini-4-neon-*`, `gemini-pro-orchestrator-neon`, `gemini-pro-orchestrator`, `claude-opus-5-5-*`, `claude-sonnet-5-5-*`. No Codex model in that list. No plugins. No MCP servers. Plugin subcommands are install, list, and enable. No documented hook refuses a tool call before it runs.
- Hermes Agent v0.23.4, git checkout `%LOCALAPPDATA%\hermes\hermes-agent`. `pre_tool_call` can block or fail closed. Dashboard plugin tabs, MCP manager, cron, kanban, profiles, headless `-z`. One external memory provider; built-in `MEMORY.md` stays on. Native Gemini uses a Google AI Studio API key. Codex and Claude subscriptions are first-class providers.
- `claude` and `codex` are on PATH.

## Why not the alternatives

- The SDK (`google-antigravity`) authenticates with `GEMINI_API_KEY`. This project does not depend on the paid API. The runtime is a closed wheel. It does not host a Codex subscription loop. Use it as a reference for MCP wiring only.
- `agy` is the subscription path to Neon and Orchestrator (Neon), including headless. It is a closed binary. The enforcer needs a program that refuses. Hermes can refuse today. `agy` may not.
- Hermes alone cannot launch Neon on the subscription without an API key or a nested-agent plugin. The nested path stays off.
- Codex is absent from `agy models` here. Opus is present on this Google login and as `claude` on the Anthropic subscription. The user names which subscription pays. The harness does not rotate accounts.

## Lanes

Each lane is its own process, attached to the same sidecar. One orchestrator per effort.

| Lane | Process | When |
|---|---|---|
| Orchestrator | `agy --model gemini-pro-orchestrator-neon` | Planning and review |
| Neon worker | `agy --model gemini-4-neon-high` | Implementation on the Google quota |
| Opus | `agy --model claude-opus-5-5-high` | `claude -p` is not a live lane until the Anthropic credit balance returns. This agy row is listed and not yet probed. |
| Codex | `codex exec --skip-git-repo-check` | OpenAI subscription. Drop the flag only after this directory is a trusted git repo. |
| Portable shell | `hermes` | Interactive work, hooks, dashboard, non-Google models |

## OS guard on agy lanes

Out of date since 2026-12-07: `agy` has a pre-tool hook and the harness uses it. See `002-provider-sessions.md`. The original text follows.

`agy` has no documented pre-tool hook. Until a spike shows one, an `agy` lane is refused at the OS guard and at the single MCP entry. The guard stops `git push`, `rebase`, `reset --hard`, and writes into the archive before the command runs. The sandbox stays on.

## S1 spike (2026-12-05)

Headless Orchestrator (Neon) returned `pong`. Codex returned `pong` with `--skip-git-repo-check`. `claude -p` did not: credit balance too low. `agy` accepted and then dropped a dummy MCP server. No agy pre-tool refusal surface turned up. Detail: `docs/spikes/s1-host.md`.

## What would amend this

S1 writes `docs/spikes/` and either confirms this table or replaces this file’s status with the spike result. In particular: whether an `agy` plugin or settings file can refuse a shell command. The design does not require that to succeed. If it fails, `agy` lanes use the OS guard and see only the entry MCP plus the sandbox.
