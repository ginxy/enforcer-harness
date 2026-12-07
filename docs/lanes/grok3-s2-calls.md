# Lane brief: grok3 Windows call sites

You are a development lane for `C:\Users\espos\Documents\enforcer-harness`. Do not start other agents. Do not open `G:\NewVaM_work`. Do not run `agy`, `hermes`, `claude`, `codex`, or `lean-ctx`. Do not edit any Python file. Do not edit `PROJECT.md`, `WORK.md`, or `docs/decisions/001-host.md`.

## Do

Read every `start_new_session` and `os.killpg` use under `vendor/lih`. Write `docs/spikes/s2-call-sites.md`. One line per call site: file, line, and whether the enforcer demo (`enforcer.demo`) reaches it. The enforcer demo is the S2 exit. Call sites it does not reach are listed as later, not as S2 blockers.

## Last act

Append one line to `docs/board/inbox.log`. Do not rewrite the file. The line is exactly:

```
DONE lane=grok3 job=s2-calls file=docs/spikes/s2-call-sites.md
```

If you cannot finish, append `FAILED lane=grok3 job=s2-calls file=docs/spikes/s2-call-sites.md note=<short reason>` instead. Then stop. The board line is the completion signal. Closing the window is not.
