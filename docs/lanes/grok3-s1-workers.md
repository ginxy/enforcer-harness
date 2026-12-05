# Lane brief: grok3 worker-lane probe

You are a development lane for `C:\Users\espos\Documents\enforcer-harness`. This is the worker half of session S1 only. Do not start other agents. Do not open `G:\NewVaM_work`. Do not run `agy` or `hermes`. Do not add or remove MCP servers. Do not log in, do not rotate accounts, do not set API keys. Do not edit `PROJECT.md`, `WORK.md`, `vendor\lih`, or anything outside the output file and this probe.

## Do

1. Run a one-line headless prompt on the Claude CLI already on PATH: `claude -p` with the text `Reply with the single word pong.` Record the exit code and the first five lines of stdout. If it asks for a login, record that and do not log in.
2. Run a one-line headless prompt on the Codex CLI already on PATH. Prefer `codex exec` with the text `Reply with the single word pong.` If that subcommand does not exist, record the help line that shows the headless form, try that one form once, and stop. Record the exit code and the first five lines of stdout. If it asks for a login, record that and do not log in.

Do not print tokens, keys, or home-directory auth files.

## Output

Write `docs/spikes/s1-workers.md` with one line per command: the command, the exit code, and whether stdout contained `pong`. Then one line, `probe done`, and stop.
