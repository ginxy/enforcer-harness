"""Operator-selected planning processes and run-scoped configuration proposals."""
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from eh.drafts import fingerprint
from eh.build_run import build
from eh.memory import inject


# Model arguments are explicit, including when two lanes use the same provider.
LANES = {
    "neon": ("Neon Orchestrator", "agy", "gemini-pro-orchestrator-neon"),
    "grok": ("Grok", "grok", "grok-4.7"),
    "opus": ("Opus via Claude", "claude", "opus"),
    "opus-google": ("Opus via Antigravity", "agy", "claude-opus-5-5-high"),
    "codex": ("Codex", "codex", "gpt-6.2-astra"),
}
WORKERS = {"neon-worker": ("Neon worker", "agy", "gemini-4-neon-high"),
           **{k: LANES[k] for k in ("codex", "opus", "opus-google", "grok")}}


def lanes(catalog=LANES):
    return [dict(id=key, name=name, cli=cli, model=model, installed=bool(shutil.which(cli)))
            for key, (name, cli, model) in catalog.items()]


def invoke(lane, prompt, directory):
    name, cli, model = (LANES | WORKERS)[lane]
    binary = shutil.which(cli)
    if not binary:
        raise ValueError(f"{name} requires {cli} on PATH. Install it or choose another orchestrator.")
    with TemporaryDirectory() as tmp:
        result_file = Path(tmp) / "answer.txt"
        if cli == "agy":
            flags = ["--model", model, "--mode", "plan", "--sandbox",
                     "--print-timeout", "240s", "--output-format", "json", "-p", prompt]
        elif cli == "grok":
            flags = ["--model", model, "--permission-mode", "plan", "--no-subagents", "-p", prompt]
        elif cli == "claude":
            flags = ["--model", model, "--permission-mode", "plan", "--strict-mcp-config",
                     "--tools", "Read,Grep,Glob", "--no-session-persistence", "-p", prompt]
        else:
            flags = ["exec", "--model", model, "--sandbox", "read-only", "--ephemeral",
                     "--skip-git-repo-check", "--output-last-message", str(result_file), "-"]
        try:
            result = subprocess.run([binary, *flags], cwd=directory, capture_output=True,
                                    input=prompt if cli == "codex" else "", encoding="utf-8",
                                    errors="replace", timeout=300)
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"{name} timed out after five minutes.") from exc
        if result.returncode:
            detail = (result.stderr.strip() or result.stdout.strip()).splitlines()
            raise ValueError(f"{name} exited with code {result.returncode}. "
                             + (" ".join(detail[-3:])[-700:] if detail else f"Check your {cli} login."))
        answer = result.stdout.strip()
        if cli == "agy":
            packet = json.loads(answer)
            if packet.get("status") != "SUCCESS":
                raise ValueError(f"{name} reported {packet.get('status')}. Check {cli} login and quota.")
            answer = packet.get("response", "")
        if cli == "codex":
            answer = result_file.read_text(encoding="utf-8").strip()
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError(f"{name} returned an empty answer.")
        return answer.strip()


class TaskDesk:
    def __init__(self, operator, project):
        self.operator = operator
        self.project = project.resolve(strict=True)
        if not self.project.is_dir():
            raise ValueError("Select a project directory.")
        self.lock = Lock()
        self.active = None

    def scope(self, run):
        identity, *_ = self.operator.read(run)
        return fingerprint([str(self.project), identity])

    def session(self, run):
        scope = self.scope(run)
        with self.operator.store.transaction() as db:
            rows = db.execute("SELECT body FROM activity WHERE identity=? AND kind='task' ORDER BY rowid DESC LIMIT 10",
                              (scope,)).fetchall()
        recent = [json.loads(row[0]) for row in rows]
        for item in recent:
            if report := item.get("build"):
                root = Path(report["directory"])
                paths = {"Plan": root / "plan.txt", "Worker changes": root / "edits.json",
                         "Handoff": root / "handoff.json", "Receipt": root / "state/receipt.json"}
                for job in report["jobs"]:
                    if job["kind"] == "verify" and job["result"].get("decision"):
                        paths["Gate evidence"] = Path(job["result"]["decision"])
                item["links"] = {name: self.operator.asset(path) for name, path in paths.items()
                                 if path.is_relative_to(root) and path.is_file()}
        return dict(project=str(self.project), lanes=lanes(), workers=lanes(WORKERS),
                    recent=recent)

    def submit(self, run, request):
        lane, mode = request.get("lane"), request.get("mode")
        task = request.get("task")
        if lane not in LANES or mode not in ("plan", "draft", "build"):
            raise ValueError("Choose an orchestrator and a task type.")
        if not isinstance(task, str) or not 0 < len(task.strip()) <= 6000:
            raise ValueError("Enter a task of 1 to 6000 characters.")
        if not self.lock.acquire(blocking=False):
            raise ValueError("An orchestrator is already working in this cockpit. Wait for its result.")
        try:
            self.active = {"run": run, "model": LANES[lane][2], "stage": "Preparing request"}
            return self._submit(run, lane, mode, task.strip(), request)
        finally:
            self.active = None
            self.lock.release()

    def _submit(self, run, lane, mode, task, request):
        view = self.operator.execute(run, "inspect", {})
        result = dict(lane=lane, model=LANES[lane][2], task=task, mode=mode)
        accepted = next((m for m in reversed(view["activity"].get("memory", [])) if m["accepted"]), None)
        startup = inject(accepted["lines"], budget=min(accepted["budget"], 2800)) if accepted else []
        if mode == "build":
            worker = request.get("worker")
            if worker not in WORKERS or not shutil.which(WORKERS[worker][1]):
                raise ValueError("Select an installed implementation worker.")
            source = self.operator.runs[run].parents[2] / "candidate"
            result["build"] = build(self.operator.store.directory / "builds", Path(view["authority_path"]),
                                    view["base"], source, lane, worker, task, invoke,
                                    lambda stage: self.active.update(stage=stage, model={
                                        "Implementing": WORKERS[worker][2], "Planning": LANES[lane][2],
                                        "Reading candidate": "lean-ctx"}.get(stage, "LiH enforcer")),
                                    startup=startup)
            report = result["build"]
            result["answer"] = (f"{report['phase']} · {WORKERS[worker][2]}\n"
                                f"Candidate, plan, job results and evidence: {report['directory']}")
        elif mode == "plan":
            prompt = ("You are the planning orchestrator for Enforcer Harness in the current project. "
                      "Inspect relevant project files as needed. Return a concrete plan with the first job, "
                      "its scope, and evidence needed for verification. Do not edit files or launch workers.\n"
                      + task)
        else:
            kind, key = request["kind"], request["key"]
            current = view["items"][kind][key]
            prompt = ("Draft a change to this Enforcer Harness configuration item. Return only one JSON object "
                      "containing the top-level fields to change. Use only existing fields. "
                      f"Selected run {run}. {kind} {key}: {json.dumps(current)}\nRequest: {task}")
        if mode != "build":
            self.active["stage"] = "Planning" if mode == "plan" else "Drafting"
            if startup:
                prompt += "\nAccepted run context:\n" + "\n".join(startup)
            result["answer"] = invoke(lane, prompt, self.project)
        scope = self.scope(run)
        if mode == "draft":
            payload = result["answer"].removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            changes = json.loads(payload)
            if not isinstance(changes, dict) or not changes or changes.keys() - current.keys():
                raise ValueError("The model returned invalid configuration fields. Revise the request and retry.")
        with self.operator.store.transaction() as db:
            if mode == "draft":
                draft = self.operator.store.save(db, view["identity"], dict(base=view["base"], kind=kind,
                    key=key, changes=changes), proposed_by_agent=LANES[lane][0])
                result.update(draft_id=draft["id"], base=draft["base"], kind=kind, key=key)
            db.execute("INSERT INTO activity VALUES (?, 'task', ?)", (scope, json.dumps(result)))
        return result
