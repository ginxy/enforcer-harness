# Lane board

Append one line to `docs/board/inbox.log` when the job is finished. Do not edit earlier lines.

```
DONE lane=<name> job=<id> file=<path>
FAILED lane=<name> job=<id> file=<path> note=<one short reason>
```

`lane` is `grok2` or `grok3`. `file` is the only file the brief allowed you to write. `scripts/board_watch.py` prints that new line and exits. The exit is the wake. The session starts the watcher again. The grok process exiting is not the signal. This line is.
