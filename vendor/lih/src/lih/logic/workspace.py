"""The work engine: a sealed authority, a candidate repository and the state between them.

Feature lifecycle (WIP = 1):  pending → active → accepted | escalated.
The engine, not the agent, decides what is next (work.rego), what must hold (derive.rego),
whether it holds (decide.rego), and which files the agent may touch while working.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

from lih.logic import authority, gate, measure, model, opa
from lih.project import ROOT, ContractError, read_json, write_json

GITIGNORE = "__pycache__/\n*.pyc\n.pytest_cache/\n*.sqlite3*\n*.db\n"
EXIT_REJECTED, EXIT_NOTHING = 1, 3


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def lih_binary() -> str:
    return str(ROOT / ".venv/bin/lih")


def git(candidate: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", "-c", "user.name=LiH engine", "-c", "user.email=lih@localhost", *args],
        cwd=candidate,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if check and result.returncode:
        raise ContractError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


class Workspace:
    def __init__(self, state_dir: Path):
        self.state_dir = state_dir.resolve()
        config_path = self.state_dir / "workspace.json"
        if not config_path.is_file():
            raise ContractError(f"No LiH workspace at {self.state_dir} (run lih workspace init)")
        self.config = read_json(config_path)
        self.candidate = Path(self.config["candidate"])
        self.authority = self.state_dir / "authority"
        self.bundle = authority.load(self.authority, self.config["pin"])
        self.rego = self.authority / "logic/rego"
        self.profile_dir = self.authority / "profiles" / self.bundle.map["profile"]

    # ------------------------------------------------------------------ creation
    @classmethod
    def init(
        cls,
        map_path: Path,
        candidate: Path,
        state_dir: Path,
        *,
        max_attempts: int = 6,
        continuous: bool = False,
        force: bool = False,
    ) -> Workspace:
        candidate, state_dir = candidate.resolve(), state_dir.resolve()
        for path in (candidate, state_dir):
            if path.exists() and any(path.iterdir()):
                if not force:
                    raise ContractError(f"{path} is not empty (use --force to replace it)")
                shutil.rmtree(path)
        state_dir.mkdir(parents=True, exist_ok=True)
        candidate.mkdir(parents=True, exist_ok=True)
        pin = authority.seal(map_path, state_dir / "authority")
        write_json(
            state_dir / "workspace.json",
            {
                "candidate": str(candidate),
                "map": str(map_path.resolve()),
                "pin": pin,
                "max_attempts": max_attempts,
                "continuous": continuous,
                "created": now(),
            },
        )
        ws = cls(state_dir)
        features = {
            f["id"]: {"status": "pending", "attempts": 0, "sessions": 0} for f in ws.bundle.features
        }
        ws.save({"features": features, "active": None, "baseline": 0, "scope_globs": []})
        ws.write_kernel([])
        git(candidate, "init", "-q", "-b", "main")
        git(candidate, "add", "-A")
        git(candidate, "commit", "-q", "-m", "lih: scaffold (baseline 0)")
        ws.record_baseline(0, [], [])
        ws.event("init", None, pin=pin)
        return ws

    # ------------------------------------------------------------------ state
    def state(self) -> dict:
        return read_json(self.state_dir / "state.json")

    def save(self, state: dict) -> None:
        write_json(self.state_dir / "state.json", state)

    def event(self, kind: str, feature: str | None, **details) -> None:
        line = {"at": now(), "event": kind, "feature": feature} | details
        with (self.state_dir / "events.jsonl").open("a") as handle:
            handle.write(json.dumps(line, sort_keys=True) + "\n")

    def accepted(self, state: dict | None = None) -> list[str]:
        state = state or self.state()
        return [
            f["id"]
            for f in self.bundle.features
            if state["features"][f["id"]]["status"] == "accepted"
        ]

    def baseline_dir(self, number: int) -> Path:
        return self.state_dir / "baselines" / f"{number:03d}"

    def context(self, state: dict | None = None) -> gate.Context:
        state = state or self.state()
        accepted = self.accepted(state)
        current = state["active"]
        base = self.baseline_dir(state["baseline"])
        return gate.Context(
            bundle=self.bundle,
            rego=self.rego,
            accepted=accepted,
            current=current,
            baseline_sigs=read_json(base / "sigs.json"),
            baseline_obligations=read_json(base / "obligations.json"),
            baseline_files=read_json(base / "files.json"),
            kernel=self.kernel([*accepted, *([current] if current else [])]),
        )

    # ------------------------------------------------------------------ kernel
    def kernel(self, active: list[str]) -> dict[str, bytes]:
        files: dict[str, bytes] = {}
        scaffold = self.profile_dir / "scaffold"
        for path in sorted(scaffold.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                files[path.relative_to(scaffold).as_posix()] = path.read_bytes()
        order = [f["id"] for f in self.bundle.features if f["id"] in set(active)]
        runtime = model.build_model(self.bundle, order)
        layout = self.bundle.profile["layout"]
        files[layout["generated_model"]] = model.render_model(runtime).encode()
        files["app/generated/__init__.py"] = b""
        files["AGENTS.md"] = render_agents(self).encode()
        files["lih"] = (
            f'#!/bin/sh\nexec "{lih_binary()}" agent --workspace "{self.state_dir}" "$@"\n'
        ).encode()
        files[".github/hooks/lih.json"] = (json.dumps(self.hooks(), indent=2) + "\n").encode()
        files[".lih/workspace.json"] = (
            json.dumps({"state": str(self.state_dir)}, indent=2) + "\n"
        ).encode()
        files[".gitignore"] = GITIGNORE.encode()
        return files

    def hooks(self) -> dict:
        def entry(event: str, timeout: int) -> dict:
            return {
                "type": "command",
                "exec": lih_binary(),
                "args": ["hook", event, "--workspace", str(self.state_dir)],
                "timeoutSec": timeout,
            }

        return {
            "version": 1,
            "hooks": {
                "sessionStart": [entry("session-start", 30)],
                "preToolUse": [entry("pre-tool-use", 30)],
                "agentStop": [entry("agent-stop", 30)],
            },
        }

    def write_kernel(self, active: list[str]) -> None:
        for name, content in self.kernel(active).items():
            target = self.candidate / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.is_file() or target.read_bytes() != content:
                target.write_bytes(content)
            if name == "lih":
                target.chmod(0o755)

    def protected(self) -> list[str]:
        return [*self.bundle.profile["protected"], ".gitignore"]

    # ------------------------------------------------------------------ baselines
    def record_baseline(self, number: int, accepted: list[str], obligations: list[str]) -> None:
        directory = self.baseline_dir(number)
        directory.mkdir(parents=True, exist_ok=True)
        files, _ = measure.source_files(self.candidate)
        sigs = {e["id"]: e["sig"] for e in model.elements(self.bundle, accepted)}
        write_json(directory / "files.json", files)
        write_json(directory / "sigs.json", sigs)
        write_json(directory / "obligations.json", sorted(obligations))
        write_json(directory / "accepted.json", accepted)
        (directory / "commit").write_text(git(self.candidate, "rev-parse", "HEAD") + "\n")

    # ------------------------------------------------------------------ work selection
    def work_input(self, state: dict) -> dict:
        return {
            "features": [
                {
                    "id": f["id"],
                    "depends_on": f.get("depends_on", []),
                    "extends": f.get("extends", []),
                    "status": state["features"][f["id"]]["status"],
                }
                for f in self.bundle.features
            ],
            "continuous": bool(self.config.get("continuous")),
        }

    def work(self, state: dict | None = None) -> dict:
        return opa.evaluate(
            "data.lih.v2.work.decision", self.work_input(state or self.state()), self.rego
        )

    def claim(self) -> tuple[str | None, str]:
        state = self.state()
        if state["active"]:
            return state["active"], self.package(state)
        decision = self.work(state)
        feature = decision["next"]
        if feature is None:
            return None, describe_work(decision)
        state["active"] = feature
        state["features"][feature]["status"] = "active"
        state["features"][feature]["claimed_at"] = now()
        ctx = self.context(state)
        self.write_kernel(ctx.active)
        work = gate.derive(ctx)
        state["scope_globs"] = work["scope_globs"]
        state["new_obligations"] = work["new_obligations"]
        self.save(state)
        self.event("claim", feature, scope=work["scope_features"], new=len(work["new_obligations"]))
        return feature, self.package(state, work)

    # ------------------------------------------------------------------ judging
    def run_dir(self, feature: str | None, kind: str) -> Path:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = self.state_dir / "runs" / f"{stamp}-{feature or 'none'}-{kind}"
        path, n = base, 1
        while path.exists():
            n += 1
            path = base.with_name(f"{base.name}-{n}")
        return path

    def judge(self, kind: str) -> tuple[dict, Path]:
        state = self.state()
        ctx = self.context(state)
        directory = self.run_dir(state["active"], kind)
        decision = gate.run(ctx, self.candidate, directory)
        state = self.state()
        state["last_run"] = str(directory)
        self.save(state)
        self.event(kind, state["active"], run=directory.name, counts=decision["counts"])
        return decision, directory

    def submit(self, *, by: str = "agent") -> tuple[str, dict, Path]:
        state = self.state()
        feature = state["active"]
        if feature is None:
            raise ContractError("No feature is active. Run ./lih next first.")
        decision, directory = self.judge("submit")
        state = self.state()
        record = state["features"][feature]
        if decision["allow"]:
            snapshot_files = read_json(directory / "sources.json")
            try:
                current_files = measure.source_manifest(self.candidate)
                if snapshot_files != current_files:
                    raise ContractError("the candidate changed while it was being judged")
            except ContractError as exc:
                decision["allow"] = False
                decision["drift"] = str(exc)
                write_json(directory / "decision.json", decision)
        if decision["allow"]:
            self.accept(state, feature, decision, directory, by)
            return "ACCEPTED", decision, directory
        record["attempts"] += 1
        record["last_failing"] = gate.summary(decision)["failing"][:40]
        self.save(state)
        self.event("reject", feature, attempt=record["attempts"], by=by, run=directory.name)
        if record["attempts"] >= int(self.config["max_attempts"]):
            self.escalate(f"{record['attempts']} rejected submissions", directory)
            return "ESCALATED", decision, directory
        return "REJECTED", decision, directory

    def accept(self, state: dict, feature: str, decision: dict, directory: Path, by: str) -> None:
        record = state["features"][feature]
        record |= {"status": "accepted", "accepted_at": now(), "run": directory.name}
        state["active"] = None
        state["scope_globs"] = []
        state["new_obligations"] = []
        state["baseline"] += 1
        git(self.candidate, "add", "-A")
        git(
            self.candidate,
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            f"lih: accept {feature} (baseline {state['baseline']})",
        )
        accepted = self.accepted(state)
        self.record_baseline(
            state["baseline"], accepted, [r["id"] for r in decision["obligations"]]
        )
        self.save(state)
        self.event(
            "accept",
            feature,
            by=by,
            baseline=state["baseline"],
            run=directory.name,
            counts=decision["counts"],
        )

    def escalate(self, reason: str, directory: Path | None = None) -> None:
        state = self.state()
        feature = state["active"]
        if feature is None:
            return
        target = self.state_dir / "escalations" / f"{feature}-{time.strftime('%Y%m%d-%H%M%S')}"
        target.mkdir(parents=True, exist_ok=True)
        measure.snapshot(self.candidate, target / "attempt")
        if directory is not None and (directory / "decision.json").is_file():
            shutil.copy2(directory / "decision.json", target / "decision.json")
        (target / "reason.txt").write_text(reason + "\n")
        commit = (self.baseline_dir(state["baseline"]) / "commit").read_text().strip()
        git(self.candidate, "reset", "-q", "--hard", commit)
        git(self.candidate, "clean", "-q", "-fd")
        state["features"][feature] |= {
            "status": "escalated",
            "escalated_at": now(),
            "reason": reason,
        }
        state["active"] = None
        state["scope_globs"] = []
        state["new_obligations"] = []
        self.save(state)
        self.write_kernel(self.accepted(state))
        self.event("escalate", feature, reason=reason, archive=str(target))

    # ------------------------------------------------------------------ reading
    def last_run(self) -> Path | None:
        state = self.state()
        return Path(state["last_run"]) if state.get("last_run") else None

    def package(self, state: dict, work: dict | None = None) -> str:
        return render_package(self, state, work or gate.derive(self.context(state)))


# ---------------------------------------------------------------------- rendering


def describe_work(decision: dict) -> str:
    lines = [f"Work state: {decision['state']}."]
    if decision["blocked"]:
        for feature, causes in decision["blocked"].items():
            lines.append(f"  {feature} is blocked by escalated {', '.join(causes)}")
    if decision["state"] == "done":
        lines.append("Every feature of the map is accepted.")
    return "\n".join(lines)


def formal(law: dict, element: str) -> str:
    return law["formal"].replace("{e}", element)


def statement(law: dict, element: str) -> str:
    return law["statement"].replace("{e}", element)


def render_package(ws: Workspace, state: dict, work: dict) -> str:
    feature_id = state["active"]
    feature = ws.bundle.feature(feature_id)
    order = [f["id"] for f in ws.bundle.features]
    slug = model.slug(feature_id)
    accepted = ws.accepted(state)
    lines = [
        f"# Work package: {feature_id} — {feature['title']}",
        f"Feature {order.index(feature_id) + 1} of {len(order)}; accepted so far: {len(accepted)}.",
        "",
        f"Story: {feature['story']}",
    ]
    if feature.get("notes"):
        lines += ["", "Notes:", *[f"- {note}" for note in feature["notes"]]]
    prereq = feature.get("depends_on", []) + feature.get("extends", [])
    if prereq:
        lines += ["", f"Builds on (already accepted): {', '.join(prereq)}"]
    if feature.get("extends"):
        lines.append(
            f"Extends: you must modify {', '.join(feature['extends'])}"
            " so that its endpoints honour the new rules."
        )
    delta = {
        key: feature[key]
        for key in ("entities", "fields", "lifecycles", "endpoints", "scenarios")
        if feature.get(key)
    }
    lines += [
        "",
        "## Map delta (authoritative; the merged view is app/generated/model.py)",
        "```json",
        json.dumps(delta, indent=1),
        "```",
        "",
        "## Where",
        f"- Implement in app/features/{slug}/"
        " (layout: __init__.py, schema.sql, store.py, service.py, routes.py).",
        f"- Tests in tests/test_{slug}.py (any tests/test_*.py file is writable).",
        "- Write scope for this feature (everything else is denied):",
        *[f"    {g}" for g in work["scope_globs"]],
    ]
    if len(work["scope_features"]) > 1:
        others = [f for f in work["scope_features"] if f != feature_id]
        lines.append(
            f"- The map change touches elements owned by {', '.join(others)}:"
            " update them as needed."
        )
    obligations = {o["id"]: o for o in work["obligations"]}
    laws = {law["id"]: law for law in ws.bundle.laws}
    new = [obligations[i] for i in work["new_obligations"] if i in obligations]
    tests = sorted({o["test"] for o in new if o["test"]})
    lines += [
        "",
        f"## New obligations ({len(new)}); all {len(obligations)} obligations"
        " are re-judged on submit",
    ]
    by_law: dict[str, list[dict]] = {}
    for item in new:
        by_law.setdefault(item["law"], []).append(item)
    for law_id, items in by_law.items():
        law = laws[law_id]
        lines.append(f"- {law_id}: {law['title']}")
        lines.append(f"    {statement(law, '<element>')}")
        lines.append(f"    on: {', '.join(i['element'] for i in items)}")
    if tests:
        lines += [
            "",
            "## Required tests (exact names; each must pass;"
            " isolation tests must fail when the owner guard is disabled)",
            *[f"- {name}" for name in tests],
        ]
    lines += [
        "",
        "## Loop",
        "1. Read app/core/README.md (kernel API and the complete behavioural contract).",
        "2. Implement, then `./lih verify`. For each failure: `./lih explain <OBLIGATION-ID>`.",
        "3. When verify shows 0 failing: `./lih submit`."
        " You are done only when it prints ACCEPTED.",
    ]
    return "\n".join(lines) + "\n"


def render_agents(ws: Workspace) -> str:
    total = len(ws.bundle.features)
    return f"""# This repository is built under LiH (Logic in Harness)

You are implementing the **{ws.bundle.map["name"]}** service, one feature at a time, from an
approved product map of {total} features. A logic engine decides what you build next, what each
feature must satisfy, and which files you may touch. You cannot change those rules; you can only
satisfy them. There is no human in the loop: do not ask questions, decide and proceed.

Vision: {ws.bundle.map["vision"]}

## The loop
1. `./lih next` claims the next feature and prints its work package. If a feature is already
   active it prints that package again.
2. Read `app/core/README.md` once: kernel API, layer rules, and the full behavioural contract.
3. Implement the feature in `app/features/<slug>/` and its tests in `tests/test_<slug>.py`.
4. `./lih verify` runs the complete gate over every accepted feature plus yours and lists what
   fails. `./lih explain <OBLIGATION-ID>` shows each check with expected and actual values.
5. `./lih submit` when verify is clean. ACCEPTED commits the feature. REJECTED costs an attempt;
   after {ws.config["max_attempts"]} rejected submissions the feature is escalated and rolled back.

## Enforced rules
- Writes are allowed only inside the write scope (`./lih scope`). Everything else is denied.
- Engine-owned files are read-only: app/core/**, app/generated/**, app/main.py,
  tests/conftest.py, AGENTS.md, lih, .github/**, .lih/**, .gitignore.
- Shell: read-only commands, `mkdir/touch/rm/mv/cp` inside the scope, `python -m pytest`,
  `python -m py_compile`, `./lih <next|verify|submit|explain|status|scope|guide|test>`.
  No pipes into files, no heredocs, no `$(...)`, no background jobs. Use the edit/create tools
  for file content.
- Tests use only `app.core.testing` (the `client` fixture) and must not import app.core.access.
- You may not end your turn while a feature is active and not yet ACCEPTED.
"""
