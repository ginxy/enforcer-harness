"""The gate: derive obligations (Rego) → measure the candidate (Python) → judge (Rego).

Everything runs against a snapshot whose source hashes are checked before and after
collection. This detects source drift; it does not isolate candidate processes.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from lih.logic import measure, model, opa, probes
from lih.logic.model import Bundle
from lih.project import ContractError, write_json


@dataclass
class Context:
    bundle: Bundle
    rego: Path
    accepted: list[str]
    current: str | None
    baseline_sigs: dict[str, str] = field(default_factory=dict)
    baseline_obligations: list[str] = field(default_factory=list)
    baseline_files: dict[str, str] = field(default_factory=dict)
    kernel: dict[str, bytes] = field(default_factory=dict)

    @property
    def active(self) -> list[str]:
        chosen = set(self.accepted) | ({self.current} if self.current else set())
        return [f["id"] for f in self.bundle.features if f["id"] in chosen]


def context_document(ctx: Context) -> dict:
    return {
        "elements": model.elements(ctx.bundle, ctx.active),
        "laws": ctx.bundle.laws,
        "profile": ctx.bundle.profile,
        "context": {
            "current": ctx.current,
            "features": {
                f["id"]: {"depends_on": f.get("depends_on", []), "extends": f.get("extends", [])}
                for f in ctx.bundle.features
            },
            "baseline": ctx.baseline_sigs,
            "baseline_obligations": ctx.baseline_obligations,
        },
    }


def derive(ctx: Context, document: dict | None = None) -> dict:
    return opa.evaluate("data.lih.v2.derive.work", document or context_document(ctx), ctx.rego)


def command(profile: dict, name: str, **values: str) -> list[str]:
    values.setdefault("python", sys.executable)
    result = []
    for part in profile["commands"][name]:
        for key, value in values.items():
            part = part.replace("{" + key + "}", value)
        result.append(part)
    return result


def protected_dirs(profile: dict) -> list[str]:
    return [g[:-2] for g in profile["protected"] if g.endswith("/**")]


class Timer:
    def __init__(self):
        self.marks: dict[str, float] = {}

    def __call__(self, name: str, started: float) -> None:
        self.marks[name] = round(time.monotonic() - started, 2)


def _safe(function, *args, **kwargs) -> dict:
    try:
        return function(*args, **kwargs)
    except Exception as exc:  # measurement trouble is evidence, not an engine crash
        return {"error": f"{type(exc).__name__}: {exc}"}


def run(ctx: Context, candidate: Path, directory: Path, *, quick: bool = False) -> dict:
    """Judge the candidate. Returns the decision enriched with work-derived context."""
    directory.mkdir(parents=True, exist_ok=True)
    timer = Timer()
    started = time.monotonic()
    snapshot = directory / "snapshot"
    sources = measure.snapshot(candidate, snapshot)
    write_json(directory / "sources.json", sources)
    document = context_document(ctx)
    work = derive(ctx, document)
    write_json(directory / "work.json", work)
    timer("derive", started)

    profile = ctx.bundle.profile
    obligations = work["obligations"]
    by_measure: dict[str, list[dict]] = {}
    for item in obligations:
        by_measure.setdefault(item["measure"], []).append(item)
    facts: dict[str, dict] = {}
    shared: dict[str, dict] = {}

    def assign(name: str, value: dict) -> None:
        for item in by_measure.get(name, []):
            facts[item["id"]] = value

    t = time.monotonic()
    shared["subject"] = _safe(measure.subject, snapshot, ctx.kernel, protected_dirs(profile))
    shared["scope"] = _safe(measure.scope, snapshot, ctx.baseline_files, set(ctx.kernel))
    shared["layers"] = _safe(measure.layers, snapshot, profile, ctx.active)
    shared["surface"] = _safe(measure.routes, snapshot, command(profile, "routes"), directory)
    for name in ("subject", "scope", "layers", "surface"):
        assign(name, shared[name])
    timer("static", t)

    t = time.monotonic()
    shared["tests"] = _safe(
        measure.tests, snapshot, command(profile, "test", junit="{junit}"), directory / "tests"
    )
    assign("tests", shared["tests"])
    timer("tests", t)

    mutant_dir = directory / "mutant"
    mutant_error = None
    try:
        measure.mutate(snapshot, mutant_dir, profile["mutants"]["guard-off"])
    except (OSError, RuntimeError) as exc:
        mutant_error = f"cannot build the guard-off mutant: {exc}"
    if not quick and by_measure.get("tests_mutant"):
        t = time.monotonic()
        if mutant_error:
            shared["tests_mutant"] = {"error": mutant_error}
        else:
            shared["tests_mutant"] = _safe(
                measure.tests,
                mutant_dir,
                command(profile, "test", junit="{junit}"),
                directory / "tests-mutant",
            )
        assign("tests_mutant", shared["tests_mutant"])
        timer("tests_mutant", t)

    t = time.monotonic()
    http_facts(ctx, snapshot, directory, by_measure, facts, quick=quick)
    timer("http", t)
    if not quick:
        t = time.monotonic()
        mutant_facts(ctx, mutant_dir, directory, by_measure, facts, mutant_error)
        timer("mutant_http", t)
    shutil.rmtree(mutant_dir, ignore_errors=True)

    write_json(directory / "facts.json", facts)
    if measure.source_manifest(snapshot) != sources:
        raise ContractError("Snapshot source changed during evidence collection.")
    t = time.monotonic()
    decision = opa.evaluate("data.lih.v2.decide.decision", document | {"facts": facts}, ctx.rego)
    timer("decide", t)
    derived = {item["id"] for item in obligations}
    judged = {item["id"] for item in decision["obligations"]}
    if derived != judged:
        raise ContractError("the decision does not cover exactly the derived obligations")
    if decision["allow"] != all(item["verdict"] == "PASS" for item in decision["obligations"]):
        raise ContractError("the decision's allow flag contradicts its verdicts")
    if quick:
        decision["allow"] = False
    decision |= {
        "quick": quick,
        "feature": ctx.current,
        "active": ctx.active,
        "new_obligations": work["new_obligations"],
        "scope_globs": work["scope_globs"],
        "timings": timer.marks | {"total": round(time.monotonic() - started, 2)},
    }
    write_json(directory / "decision.json", decision)
    return decision


def _start(server: probes.Server) -> tuple[int | None, str | None]:
    try:
        return server.start(), None
    except (OSError, RuntimeError) as exc:
        return None, str(exc)


def _health(port: int) -> int:
    status, _ = probes.Api(port, {"IDENTITY_HEADER": "X-None"}).raw("GET", "/__health")
    return status


HTTP_MEASURES = (
    "http.serves",
    "http.auth",
    "http.isolation",
    "http.list_isolation",
    "http.validation",
    "http.transition_guard",
    "http.frozen",
    "http.scenario",
)


def http_facts(
    ctx: Context,
    snapshot: Path,
    directory: Path,
    by_measure: dict[str, list[dict]],
    facts: dict,
    *,
    quick: bool,
) -> None:
    profile = ctx.bundle.profile
    runtime = model.build_model(ctx.bundle, ctx.active)
    element_index = {e["id"]: e for e in model.elements(ctx.bundle, ctx.active)}
    db = directory / "service.sqlite3"
    server = probes.Server(command(profile, "serve", db=str(db)), snapshot, directory / "serve.log")
    port, error = _start(server)
    try:
        boots = (
            {"started": False, "reason": error}
            if error
            else {"started": True, "health": _health(port)}
        )
        for item in by_measure.get("boots", []):
            facts[item["id"]] = boots
        number = 0
        for name in HTTP_MEASURES:
            for item in by_measure.get(name, []):
                number += 1
                if error:
                    facts[item["id"]] = {"error": f"the service did not start: {error}"}
                    continue
                api = probes.Api(port, runtime)
                probe = probes.Probe(api, runtime, f"p{number}", ctx.bundle)
                facts[item["id"]] = probes.run(probe, name, element_index[item["element"]])
        persistence = by_measure.get("http.persistence", [])
        if quick or not persistence:
            for item in persistence:
                facts[item["id"]] = {"error": "not measured in a quick run"}
            return
        if error:
            for item in persistence:
                facts[item["id"]] = {"error": f"the service did not start: {error}"}
            return
        api = probes.Api(port, runtime)
        created = {}
        for item in persistence:
            probe = probes.Probe(api, runtime, f"persist-{item['element']}", ctx.bundle)
            created[item["id"]] = (probe, probes.persistence_create(probe, item["element"]))
        server.stop()
        port, error = _start(server)
        for item in persistence:
            probe, row = created[item["id"]]
            if error:
                facts[item["id"]] = {"error": f"the service did not restart: {error}"}
                continue
            probe.api = probes.Api(port, runtime)
            facts[item["id"]] = probes.persistence_verify(probe, item["element"], row)
    finally:
        server.stop()


def mutant_facts(
    ctx: Context,
    mutant_dir: Path,
    directory: Path,
    by_measure: dict[str, list[dict]],
    facts: dict,
    mutant_error: str | None,
) -> None:
    items = by_measure.get("http.guard_red", [])
    if not items:
        return
    if mutant_error:
        for item in items:
            facts[item["id"]] = {"error": mutant_error}
        return
    runtime = model.build_model(ctx.bundle, ctx.active)
    element_index = {e["id"]: e for e in model.elements(ctx.bundle, ctx.active)}
    db = directory / "mutant.sqlite3"
    server = probes.Server(
        command(ctx.bundle.profile, "serve", db=str(db)), mutant_dir, directory / "mutant.log"
    )
    port, error = _start(server)
    try:
        for number, item in enumerate(items, 1):
            if error:
                facts[item["id"]] = {"error": f"the guard-off mutant did not start: {error}"}
                continue
            probe = probes.Probe(probes.Api(port, runtime), runtime, f"m{number}", ctx.bundle)
            facts[item["id"]] = probes.run(probe, "http.guard_red", element_index[item["element"]])
    finally:
        server.stop()


def summary(decision: dict) -> dict:
    return {
        "allow": decision["allow"],
        "counts": decision["counts"],
        "failing": [r["id"] for r in decision["obligations"] if r["verdict"] not in {"PASS"}],
    }


def dump(value) -> str:
    return json.dumps(value, indent=2, sort_keys=True)
