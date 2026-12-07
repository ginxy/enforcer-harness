# Windows package and install

The harness is built for 64-bit Windows. `package_windows.py` exits unless `os.name == "nt"` and the interpreter is 64-bit. LiH's own README still says macOS or Linux for the original `./lih` flow. S2 is the port that made the enforcer experiment run here: file locking, process groups, `taskkill /T`, a Windows OPA binary, and Node on `PATH`.

The portable installer copies the shipped launcher. Source installs compile it locally. Both validate the terminal bundle, report available provider CLIs and register the installation for the current user.

## Source install

`scripts/install.ps1` from the checkout:

1. Picks Python: `runtime\python\python.exe` if present, else `vendor\lih\.venv\Scripts\python.exe`.
2. If that interpreter is missing, `uv sync --project vendor/lih --locked`.
3. Imports `jsonschema` and `pytest`. On failure, `uv sync --locked --inexact`.
4. If `vendor\lih\.tools\opa.exe` exists, asks `lih.logic.opa.binary()` to validate it. Otherwise runs `vendor\lih\scripts\bootstrap.py`, which downloads the pinned OPA asset.
5. Resolves Node as described in the startup document. Missing Node is a hard error. Missing Hermes is a warning. `ehar gui` works without Hermes.
6. Compiles `launcher\Program.cs` with `csc.exe` from the .NET Framework 4 runtime (`C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe`, or `RuntimeEnvironment`'s directory). PowerShell 7 is called out in a comment: use the Framework compiler there too, not a dotnet SDK assumption.
7. Replaces `ehar.exe` via `File.Replace` when it already exists, so a running image can fail the replace with a message to close the session.
8. Adds the bin directory to the user `Path` if it is not already there.
9. Sets user `EHAR_ROOT` and `EHAR_NODE_HOME`.

Open a new shell so `Path` is visible. `ehar` from a project directory then starts the cockpit with that directory as `--project`.

Requirements stated in `README.md` for a source tree: 64-bit Windows, uv, Python 3.12 or newer, Node 22.13 or newer. Candidate reads also need `lean-ctx-bin@3.12.13` installed with `LEAN_CTX_NO_ONBOARD=1`. The packager expects that package under the Node home's `node_modules`.

## What the packager puts in the ZIP

`python scripts/package_windows.py` writes `logic-in-harness-lih.zip` at the repo root (it replaces that file). A separate archive `dist/enforcer-harness-0.2.0-windows-x64.zip` is also present in the tree. The script's output name is the LiH zip name. Treat `0.2.0` as the dist file's name, not as a version constant inside `src/eh` (the MCP server info string is `0.1.0`).

The script stages a compiled `ehar.exe` and a zip that contains:

| Included | Role |
|---|---|
| `ehar.exe` | Launcher, compiled on the build machine |
| `README.md`, `documentation/`, `PROJECT.md`, `WORK.md`, `pytest.ini` | Operator and design docs |
| `launcher/Program.cs`, `scripts/install.ps1`, `scripts/ehar.py`, `scripts/cockpit.py`, `scripts/eh_mcp.py`, `scripts/ehar_drafts.py`, `scripts/package_windows.py`, `scripts/project_job.py` | Reinstall and entry points |
| `src/eh` | The sidecar |
| `integrations/hermes` | Modified Hermes terminal source, compiled bundle, license and dashboard integration |
| `tests` | Harness tests |
| `docs/decisions` | The host decision. `docs/reviews` and `short-instr.txt` name local folders and are not packed. |
| `vendor/lih` source, policies, contracts, examples, logic, maps, schemas, OPA exe, `pyproject.toml`, `uv.lock` | The law engine |
| `runtime/python` | `python.exe`, DLLs, stdlib without `site-packages` tests, tkinter, idle, ensurepip. Then a chosen set of wheels: attrs, colorama, iniconfig, jsonschema, jsonschema-specifications, packaging, pluggy, Pygments, pytest, referencing, rpds-py, typing_extensions |
| `runtime/bin/node.exe`, `lean-ctx.exe` | Node and the reader |
| `runtime/llama/` | `llama-cli.exe`, `llama-server.exe`, matching DLLs, license files from the cache build |
| `runtime/models/qwen3-0.6b-q4.gguf` | CPU consultant weights |

Excluded while walking trees: `__pycache__`, `.pytest_cache`, `.lean-ctx`, `.pyc`, `.pyo`. The packager does not include `docs/spikes`, `docs/lanes`, `docs/board`. Those stay in the working checkout.

`short-instr.txt` is the pocket version of the start: extract the ZIP, start `ehar.exe`, optionally run `install.ps1`, pick an orchestrator, describe a task, review the plan and run /execute.

## How a portable launch differs

`Program.cs` sees `runtime\python\python.exe` and:

- uses that interpreter,
- sets `EHAR_NODE_HOME` to `runtime\bin`,
- prepends `runtime\bin` to `PATH`,
- sets `PYTHONNOUSERSITE=1` so a user site-packages directory cannot shadow the bundled libraries.

`install.ps1` detects the same portable interpreter and pins `EHAR_NODE_HOME` to `runtime\bin` as well. The operator can move the folder and run the installer again. `EHAR_ROOT` then points at the new location.

## Tests

`pytest.ini`:

```text
testpaths = tests
pythonpath = src vendor/lih/src
```

Harness tests live in `tests/` and do not need a model download:

| File | What it locks |
|---|---|
| `test_s3.py` | One job per tick, replay, red main, fertig without a file, agent cannot pass, teeth gap |
| `test_s4_mcp.py` | Child hidden, unsealed refused, stdio tool list, sealed `chat.read`, two file boots agree |
| `test_s5_memory.py` | Six-line inject, incomplete handoff, decay labels, lean-ctx read |
| `test_s6_consultant.py` | No-row is draft-stop, UNKNOWN cannot allow, weaken does not seal, completion needs a file, disable-the-gate fixture |
| `test_s7_cockpit.py` | UI has the pages and no CDN, view uses shipped teeth, rendered gap and refused seal |
| `test_task_desk.py` | Edit batch is atomic, missing CLIs stay visible, Neon roles differ |
| `test_revision.py` | Physical lines, bare advance and late red, shared abstention, launcher and persisted authority |

Vendor tests live under `vendor/lih/tests`. S2 recorded `tests/test_enforcer.py` at 22 passed, including the real experiment, partial lines and duplicates, a second completion that is not a second job, bounded retries, and receipt recovery. Those tests are LiH's, run with LiH's venv. They are the Windows proof for the step controller. They are not imported by `pytest.ini`'s default `testpaths`, which is only the harness `tests/` directory. Run them from `vendor/lih` when you need that proof again.

`test_s5_memory.py`'s lean-ctx test and `test_s7`'s rendered page need the tools those sessions had (lean-ctx, and a headless Edge for the screenshot note in `WORK.md`). The S7 automated test renders HTML and checks the DOM strings. The Edge screenshot was a session capture, not something `pytest` starts by itself.

## Rebuild the ZIP

From `WORK.md` and `README.md`:

```text
vendor\lih\.venv\Scripts\python.exe scripts\package_windows.py
```

The machine needs the Framework C# compiler, the pinned Node with `lean-ctx-bin` installed, OPA at `vendor/lih/.tools/opa.exe`, llama.cpp b12977 unpacked under `~/.cache/eh/llama-b12977` with `llama-cli.exe` and `llama-server.exe`, and the GGUF under `~/.cache/eh/`. The script copies them. It does not download them.

## Version strings that disagree on purpose

Do not collapse these into one product version.

| String | Where |
|---|---|
| MCP server `0.1.0` | `serve_tools` serverInfo for the `eh` entry |
| Hermes plugin `1.0.0` | `integrations/hermes/eh-cockpit/dashboard/manifest.json` |
| HTTP `protocol: 5` | `/health`. The CLI requires this exact number. |
| Dist zip `0.2.0` | `dist/enforcer-harness-0.2.0-windows-x64.zip` file name |
| LiH collector `lih/0.1.0` | `environment.json` inside a gate run |
| Hermes `v0.23.4` | External pin in `WORK.md` |
