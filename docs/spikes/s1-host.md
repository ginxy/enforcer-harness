# S1 host spike

Date: 2026-12-05. Hermes pin: v0.23.4 (2026.9.24), local `8fc037444731`.

## Lane results

- Orchestrator: `agy -p "Reply with the single word pong." --model gemini-pro-orchestrator-neon --output-format json` exited 0. Status SUCCESS. Response was `pong`. Duration 2.6s. Transcript: `docs/spikes/agy-pong.txt`.
- Codex: `codex exec --skip-git-repo-check` with the same prompt exited 0 and printed `pong`. Model reported `gpt-6.2-astra`. The first attempt exited 1 because this directory is not a trusted git repo. The flag reaches the model without `--trust`. Transcript: `docs/spikes/codex-pong.txt`. The run reported the user's existing approval and sandbox settings. This spike did not change them.
- Claude: `claude -p` exited 1. Stdout was `Credit balance is too low`. No pong. Do not retry until the balance is restored. Opus on the Google login was not probed. `agy models` still lists `claude-opus-5-5-*`.
- `agy mcp add eh-s1-dummy` registered a stdio server. `agy mcp remove eh-s1-dummy` removed it. `agy mcp list` is empty again.
- `agy plugin` has install, list, enable, disable, and validate. It has no pre-tool refusal command. `~\.gemini\config\config.json` has no deny or hook keys. No shell command was refused from an agy plugin or settings file. The OS guard in `docs/decisions/001-host.md` stands.

## Hermes hook

A temporary `pre_tool_call` hook was appended to `%LOCALAPPDATA%\hermes\config.yaml` with `fail_closed: true` and matcher `terminal`. `hermes hooks test` then:

- Payload `echo EH_BLOCK` on tool `terminal` returned `{"action":"block","message":"eh hook blocked EH_BLOCK"}`.
- Payload `echo EH_ALLOW` on tool `terminal` returned `{}` and the dispatcher took nothing.
- The same block payload with `--for-tool read_file` fired no hook.

The hook was not allowlisted. The test runner fired it anyway. A live `hermes` turn was not started: the configured provider is `anthropic` and the model is `claude-opus-5-5`, and that credit balance is too low. The hook block was removed. `hermes hooks list` reports no shell hooks.

`tui_gateway/agent_factory.py` calls `shell_hooks.register_from_config` when it builds an agent, so this Hermes version registers hooks for the dashboard and TUI path. A live dashboard turn was not run.

## Review notes absorbed

- The LiH step event `implementation.finished` has no evidence path. It only schedules verify. The evidence path is the job-life gate into `READING`. `PROJECT.md` now says that.
- Auto-seal of a tighten-only draft is this harness's rule. LiH still has no auto-seal. `PROJECT.md` catalog 11 now says that.
- The planner model is `gemini-pro-orchestrator-neon`. `gemini-4-neon-high` is the implementation lane. `PROJECT.md` now says that.
- `001-host.md` now names the OS guard commands.

## Table

The lane table in `001-host.md` stands, with two operating notes: Codex from this directory needs `--skip-git-repo-check` or a trusted git repo, and `claude -p` is not a live lane until the credit balance returns.
