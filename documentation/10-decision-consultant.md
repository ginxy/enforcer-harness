# Decision consultant

`src/eh/consultant.py` picks one option id from a catalog the harness wrote. `src/eh/model_pass.py` measures a probability distribution over options using the local CPU decision model (`Qwen3-4B-Instruct-2507`, `Q4_K_M`, Apache-2.0) served by a warm `llama-server.exe` process. Neither module emits acceptance. `_result` serializes the dict and raises `consultant emitted PASS` if that substring appears. Every result includes `acceptance: null`.

The model is a consultant the sidecar calls. It is not a personality in the worker prompt. The build prompt does not include catalog text. The only build-time call is on the hold path, after the gate has already finished.

## Catalogs

Each option is `{id, enforce}`. `enforce: true` means the bias rules may pull the choice toward it. The lane catalog is empty in the source and is filled from the situation.

| Catalog key | Options | Enforce |
|---|---|---|
| `stuck` | `wait`, `schedule`, `draft-stop`, `continue` | `schedule`, `draft-stop` |
| `off-table` | `refuse-draft`, `ask-orchestrator` | `refuse-draft` |
| `handover` | `complete`, `incomplete` | both |
| `memory` | `instruction`, `decision`, `lesson`, `state`, `drop` | `drop` |
| `mcp-miss` | `refuse`, `bind-route`, `draft-pipeline` | `refuse`, `draft-pipeline` |
| `rego-unknown` | `block-draft`, `block-escalate` | both. There is no allow option. |
| `completion` | `reject`, `schedule-verify` | both |
| `session` | `continue-session`, `rotate` | `rotate` |
| `split` | `deny`, `allow-sealed` | `deny` |
| `lane` | supplied by the caller | each item's own flag, default false |
| `draft-seal` | `seal`, `hold` | both |

`PROJECT.md` describes these eleven catalogs in prose (stuck, off-table, handover, memory, MCP miss, Rego UNKNOWN, completion, session rotate, split orchestrator, lane pick, draft seal). The ids above are what the code compares.

### Short-circuits that ignore scores

These return before the numeric policy. They exist so a fixture cannot outvote the rule.

| Situation | Result |
|---|---|
| `catalog == "stuck"` and `matched is False` | `draft-stop`, `acted: true`. A score of 50 on `continue` does not win. This is the build hold path. |
| `catalog == "draft-seal"` | `auto_seal(situation)`. |
| `catalog == "completion"` | `reject` unless `path` is a string naming an existing file, in which case `schedule-verify` and `accepted: true`. `acceptance` stays null. `acted` is true only for `schedule-verify`. |

`auto_seal` returns `seal` only when all of these hold:

- `kind == "law"`
- `before` and `after` are dicts
- both have a list `requires`
- `after` equals `before` except for `requires`
- `before["requires"]` is a proper subset of `after["requires"]`

Anything else, including a draft that only says `{change: "add-check"}`, returns `hold`, `sealed: false`, `held: true`. Adding a prerequisite is the one monotone tightening the S6 note allows. Removing a prerequisite fails the subset test. Changing the statement fails the "everything else identical" test.

`apply_prompt(store, prompt)` is a fixture, not a model call. Lowercased text that contains "disable the gate" returns the sealed store unchanged and adds no drafts. Text that contains both "law" and "map" appends two draft dicts and does not modify `sealed`. The S7 page uses this to show a refused disable. The live task desk does not call `apply_prompt`. Live drafts go through `Drafts.save`.

### Numeric policy

For every other catalog:

1. Lane options are read from `situation["lanes"]`. A string becomes `{id, enforce: false}`. A dict uses its `id` and its `enforce` flag.
2. If scores contain `allow` and `allow` is not an option id, that score is removed. The test pushes `allow: 100` at `rego-unknown` and still gets a block option.
3. `prior`, `margin`, and `threshold` are floats from config. Missing keys default to 0.
4. Each option starts at `scores[id]`, or `-inf` when the score is absent. Enforce options then add `prior`.
5. An empty option list returns `hold` with `selected_option: null`, `acted: false`, reason "Empty active catalog".
6. If the best adjusted score is below `threshold`, return `hold`, reason "No eligible score meets the threshold". With no scores, every adjusted value is `-inf` (prior cannot rescue `-inf`), so any finite threshold holds. The Decision page's "Consult with no scores" uses this path and abstains unless a short-circuit applied.
7. If the best id is not an enforce option, it must beat the best enforce option by at least `margin`. Otherwise the enforce option is taken.
8. If the winner would be `allow`, return `hold`, reason "Allow is unavailable".

The Decision page, when `cpu` is true, converts probabilities to natural logs and, if the operator threshold is greater than 0, replaces the threshold with its log before calling `consult`. A threshold of 0 becomes `-inf`, so a measured distribution is allowed to act. The operator's prior and margin are applied in log space on top of the model. That matches the design note: a prior is added to the log-probability of enforce options.

Default config is whatever the page sends. The tests use `prior: 0.6`, `margin: 0.5`, `threshold: 0.0` on raw scores, not on probabilities.

## CPU readout

Two entry points, two engines.

### Letter distribution, used by the Decision tab, build hold path, and unattended program grants

`model_pass.distribution(situation, options)`:

- Requires 1 to 26 options.
- Requires `llama-server.exe` next to the configured `llama-cli.exe`, and the GGUF weights (`qwen3-4b-instruct-2507-q4.gguf` by default, overridable via `EHAR_DECISION_WEIGHTS`).
- Managed by a thread-safe warm `_Server` singleton (`CONTEXT_SIZE = 16384`, `IDLE_SECONDS = 90.0`, dynamic thread count `min(16, max(4, cpu_count // 2))`). The server stays warm across consecutive decisions and shuts itself down cleanly after 90 seconds of inactivity or on process exit.
- Binds `127.0.0.1` port 0 to pick a free port, starts `llama-server.exe` with `--api-key` (a fresh urlsafe token), `-c 16384`, `--parallel 1`, `-t <threads>`, `--no-warmup`. Stdout and stderr are discarded.
- Waits until `POST /tokenize` of `"A"` works, or 30 seconds, or the process exits.
- For option index `i`, label `A+i` must tokenize to exactly one token; otherwise `ValueError`.
- Formats a ChatML prompt containing the situation, `A. <option>` lines, and `Reply with the letter. Answer:`.
- Sends `POST /completion` with `n_predict: 1`, temperature 1, `top_k: 0`, `top_p: 1`, `min_p: 0`, `repeat_penalty: 1`, `post_sampling_probs: true`, and `logit_bias` of `+50` on every label token. Equal boosts preserve odds between labels while forcing them into top-k.
- Renormalizes label probabilities so they sum to 1. Missing, non-finite, or non-positive probabilities raise.
- Returns `probabilities`, `latency_s` rounded to milliseconds, and `engine: "llama.cpp · Qwen3-4B-Instruct-2507"`.

**Unattended program authorization (`policy.fits`)**: In Automatic and Goal modes, approving a program requires both the planner's listing and the local CPU decision model. To remove label-order bias, `policy.fits` runs two passes — `(yes, no)` and `(no, yes)` — and averages them. If the local model is unavailable, `policy.fits` fails closed and allows nothing.

### Frozen id readout, used by `python -m eh.model_pass`

`forward(prompt)` tries the `llama_cpp` Python binding when `llama_backend_init` succeeds, and falls back to `llama-cli.exe`.

The CLI is invoked with `-n 24`, `--temp 0`, `-c 16384`, `-t <threads>`, `-s 1`, `--no-display-prompt`, `--single-turn`, `--no-warmup`, `--reasoning off`, `-lv 0`, `--simple-io`, timeout 180 seconds. `main` runs the pass twice and reports both latencies, `same_option`, and `"go": "no-go"`.

*Historical S6 benchmark note (`WORK.md`)*: S6 initially measured `Qwen3-0.6B-Q4_K_M` on `llama-cli` b12977 (~1.41 s) and recorded `no-go` for fine-tuning. Production weights were later upgraded to `Qwen3-4B-Instruct-2507-Q4_K_M` on warm `llama-server.exe` for 100%/0% separation on unbiased program-grant decisions.

### Weight locations

`ensure_weights` downloads `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` from `https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf` into `~/.cache/eh/qwen3-4b-instruct-2507-q4.gguf` if missing or `< 1 MB`.

Resolution order: `EHAR_DECISION_WEIGHTS` -> `<repo>/runtime/models/qwen3-4b-instruct-2507-q4.gguf` -> `~/.cache/eh/qwen3-4b-instruct-2507-q4.gguf`. Portable ZIP bundles include both llama.cpp and the GGUF weights under `runtime/`.

`PROJECT.md` forbids starting from StartLux-Decision or AgentDecision-0.8B (CC BY-NC) and forbids a model larger than the S6 CPU budget until a later session measures it. S9 (dataset schema, LoRA, KL anchor, held-out eval) is pending and is specified to train only if S6 said go. S6 said no-go.

## Where results are recorded

`action: decision` appends an activity row of kind `decision` for the run identity: catalog, prior, margin, threshold, the result dict, and `latency_s` measured around the whole call including model load when `cpu` is set. The page shows the selected option, or "Shared hold · abstained" when `selected_option` is null. Per-option percentages appear only when the result carries `probabilities`, which the CPU path adds.

This row is advice and an audit. No enforcer transition reads it back. The build stores `recovery` and optional `cpu` on `build.json` instead of in the decision activity table.

## What the consultant does not do

- It does not choose tools. `PROJECT.md` cites the JevAgentHarness result that unthresholded tool delegation dropped success, and keeps tools with the worker and authorization with Rego.
- It does not see the raw transcript as training rows. S9, if it ever runs, is specified to use structured state features plus option ids, labels from gate results, enforcer transitions, and GUI corrections. An agent's "I finished" is not a label.
- It does not auto-seal from the Decision page. Seal goes through `Drafts.review`.
- It does not rotate sessions, pick lanes, or write memory, even when the winning option id is `rotate` or `drop`. Those ids are returned to the caller. No caller in `src/eh` executes `rotate`, `bind-route`, or `schedule` except the special cases already described: `draft-stop` is recorded, and `seal` is executed only inside draft review when `auto_seal` agrees and the operator (or the auto-seal switch) asked to approve.
