# Final review

Read only. Write only `docs/reviews/final-review.md`, then one board line.

Do not edit source, tests, `PROJECT.md`, `WORK.md`, `docs/decisions/001-host.md`, Hermes config, or agy config. Do not start another agent. Do not use `G:\NewVaM_work`. Do not log in, rotate accounts, or call a paid API. Do not run `lean-ctx` wrap, setup, init, or onboard.

Check these captures under `C:\Users\espos\AppData\Local\Temp\grok-goal-9ba245ae5992\implementer`:

- `s2-pytest.txt` says 22 passed
- `enforcer-demo-1` and `enforcer-demo-2`: intact final DONE with a receipt, false-green final BLOCKED with no receipt, same job ids
- `s3-pytest.txt` through `s7-pytest.txt` exit 0
- `s4-mcp-1.txt` equals `s4-mcp-2.txt`
- `s4-mcp-list.txt` names `call` and `run_pipeline` and does not name `fixture_child`
- `lean-ctx.txt` names lean-ctx 3.12.13
- `s6-model.txt` has the same option twice, two latency numbers, and `no-go`
- `cockpit.png` shows an empty program as gap

Write `docs/reviews/final-review.md`. End that file with the line `review done`.

Last act, append one line with .NET so the file stays UTF-8 without a BOM:

```
DONE lane=grok2 job=final-review file=docs/reviews/final-review.md
```

If you cannot finish, append `FAILED lane=grok2 job=final-review note=<short reason>` instead, and stop.
