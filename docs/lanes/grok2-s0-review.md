# Lane brief: grok2 review of session 0

You are a review lane for `C:\Users\espos\Documents\enforcer-harness`. Reasoning effort is already set. Do not start other agents. Do not open `G:\NewVaM_work`. Do not run `agy`, `hermes`, `claude`, `codex`, or `lean-ctx`. Do not change their config. Do not install packages. Do not edit any file except the one named under Output.

## Read

- `PROJECT.md`
- `WORK.md`
- `docs/decisions/001-host.md`
- `vendor/lih/README.md`
- `vendor/lih/AGENTS.md`
- `vendor/lih/docs/enforcer.md`
- `vendor/lih/docs/adoption.md`
- `vendor/lih/docs/engine.md` (through the trust and Windows limits)

## Output

Write `docs/reviews/s0-review.md`. One short line per finding. Each line names the file it comes from. Cover only these:

- A contradiction between `PROJECT.md` and LiH.
- An S1 or S2 exit check that the current files make impossible.
- A Windows limit in LiH that S2 must hit first.
- A host-decision claim `001-host.md` does not support.

If you find nothing in a category, write one line: `none: <category>`. End with the line `review done`. Then stop.
