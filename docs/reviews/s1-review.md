docs/spikes/s1-host.md cites docs/spikes/agy-pong.txt for exit 0 and model gemini-pro-orchestrator-neon, and docs/spikes/codex-pong.txt for exit 0, --skip-git-repo-check, and a first exit 1; agy-pong.txt has SUCCESS and pong, and codex-pong.txt has gpt-6.2-astra and pong.
docs/decisions/001-host.md still lists Codex as `codex exec` and Opus as `claude -p`; docs/spikes/s1-host.md records the flag requirement and the dead claude lane, and those rows are unchanged.
none: hook or MCP change left behind
WORK.md starts S2 from the S1 note, and docs/spikes/s1-host.md says the docs/decisions/001-host.md lane table stands, so S2 inherits Codex as `codex exec` and `claude -p` as a live Opus process.
review done
