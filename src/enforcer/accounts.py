"""Subscription CLI Accounts & Sign-in Probes (Zero API Keys).

The harness never reads passwords or API tokens. Each vendor CLI (`agy`, `grok`, `codex`, `claude`)
runs under the operator's own subscription login in its own OS credential store.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

LANES: dict[str, tuple[str, str, str]] = {
    "neon": ("Neon Orchestrator", "agy", "gemini-pro-orchestrator-neon"),
    "opus-google": ("Opus via Antigravity", "agy", "claude-opus-5-5-high"),
    "agy-sonnet": ("Sonnet via Antigravity", "agy", "claude-sonnet-5-5-high"),
    "grok": ("Grok", "grok", "grok-4.7"),
    "codex": ("Codex", "codex", "gpt-6.2-astra"),
    "opus": ("Opus via Claude", "claude", "opus"),
}

WORKERS: dict[str, tuple[str, str, str]] = {
    "neon-worker": ("Gemini 4 Neon", "agy", "gemini-4-neon-high"),
    "opus-google": ("Opus via Antigravity", "agy", "claude-opus-5-5-high"),
    "agy-sonnet": ("Sonnet via Antigravity", "agy", "claude-sonnet-5-5-high"),
    "codex": ("Codex", "codex", "gpt-6.2-astra"),
    "grok": ("Grok", "grok", "grok-4.7"),
    "opus": ("Opus via Claude", "claude", "opus"),
}

PROVIDERS: dict[str, dict[str, Any]] = {
    "agy": {"name": "Google Antigravity", "account": "Google subscription", "status": ["usage"], "login": ["acp", "--login"], "models_cmd": ["models"]},
    "grok": {"name": "Grok", "account": "xAI subscription", "status": None, "login": ["login", "--oauth"], "models_cmd": None},
    "codex": {"name": "Codex", "account": "ChatGPT subscription", "status": ["login", "status"], "login": ["login"], "models_cmd": None},
    "claude": {"name": "Claude", "account": "Claude subscription", "status": ["auth", "status"], "login": ["auth", "login"], "models_cmd": None},
}

SUGGESTED_MODELS: dict[str, list[str]] = {
    "agy": [
        "gemini-pro-orchestrator-neon",
        "gemini-4-neon-high",
        "gemini-4-neon-xhigh",
        "gemini-4-neon-medium",
        "gemini-4-neon-low",
        "claude-opus-5-5-high",
        "claude-sonnet-5-5-high",
        "gemini-4-carbon-high",
        "gemini-helium-high",
        "gemini-4-hydrogen-high",
    ],
    "grok": ["grok-4.7", "grok-4.7-high", "grok-4.7-fast"],
    "codex": ["gpt-6.2-astra", "gpt-5.4-high", "gpt-5.3-codex"],
    "claude": ["opus", "sonnet", "haiku"],
}

_MODEL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,79}$")

_cache: dict[str, Any] = {"at": 0.0, "value": None}


def _run_probe(argv: list[str], timeout: float = 20.0) -> tuple[int, str]:
    try:
        kwargs: dict[str, Any] = {
            "capture_output": True,
            "timeout": timeout,
            "stdin": subprocess.DEVNULL,
        }
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        res = subprocess.run(argv, **kwargs)
        text = (res.stdout + res.stderr).decode("utf-8", "replace").strip()
        return res.returncode, text
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, type(exc).__name__


def probe_one(cli: str) -> dict[str, Any]:
    info = PROVIDERS[cli]
    models = sorted({entry[2] for entry in (LANES | WORKERS).values() if entry[1] == cli})
    out: dict[str, Any] = {
        "id": cli,
        "name": info["name"],
        "account": info["account"],
        "models": models,
        "installed": False,
        "signed_in": None,
        "detail": "",
        "limits": "",
    }
    binary = shutil.which(cli)
    if not binary:
        out["detail"] = f"{cli} CLI is not installed on PATH."
        return out
    out["installed"] = True
    if not info["status"]:
        out["detail"] = "Checked when a live session starts (no headless status probe)."
        return out
    rc, text = _run_probe([binary, *info["status"]])
    if cli == "claude":
        try:
            data = json.loads(text)
            if data.get("authMethod") == "api_key":
                out["signed_in"] = False
                out["detail"] = "Signed in with API key (refused; run 'claude auth login' for subscription)"
            else:
                out["signed_in"] = bool(data.get("loggedIn"))
                out["detail"] = f"Plan: {data.get('subscriptionType') or 'unknown'}"
        except ValueError:
            out["signed_in"] = rc == 0
    elif cli == "codex":
        out["signed_in"] = rc == 0 and "logged in" in text.lower()
        out["detail"] = text.splitlines()[0][:120] if text else ""
    else:
        out["signed_in"] = rc == 0
        if rc == 0:
            out["limits"] = "\n".join(line.replace("\t", "  ") for line in text.splitlines()[:8])[:900]
    if out["signed_in"] is False and not out["detail"]:
        out["detail"] = "Not signed in."
    return out


def status(fresh: bool = False) -> list[dict[str, Any]]:
    if fresh or _cache["value"] is None or (time.time() - _cache["at"] > 60.0):
        _cache["value"] = [probe_one(cli) for cli in PROVIDERS]
        _cache["at"] = time.time()
    return list(_cache["value"])


def login(cli: str) -> dict[str, Any]:
    if cli not in PROVIDERS:
        raise ValueError(f"Unknown subscription provider: {cli}")
    binary = shutil.which(cli)
    if not binary:
        raise ValueError(f"Install the {cli} CLI first.")
    cmd = [binary, *PROVIDERS[cli]["login"]]
    if os.name == "nt":
        subprocess.Popen(["cmd", "/k", *cmd], creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        subprocess.Popen(cmd)
    _cache["value"] = None
    return {"started": " ".join(cmd)}


def installed_lanes() -> dict[str, dict[str, Any]]:
    return {
        key: {
            "key": key,
            "label": label,
            "cli": cli,
            "model": model,
            "installed": bool(shutil.which(cli)),
        }
        for key, (label, cli, model) in LANES.items()
    }


def resolve_lane(
    lane_key: str,
    *,
    role: str = "planner",
    model_override: str = "",
    cli_override: str = "",
) -> tuple[str, str, str]:
    """Resolve (label, cli, model) supporting custom `cli:model` specs or explicit overrides."""
    raw = (lane_key or "").strip()
    if ":" in raw and raw.split(":", 1)[0] in PROVIDERS:
        cli, mdl = raw.split(":", 1)
        cli = cli_override.strip() or cli
        mdl = model_override.strip() or mdl.strip()
        if not mdl:
            raise ValueError(f"Empty model in lane spec '{raw}'.")
        return (f"{PROVIDERS[cli]['name']} ({mdl})", cli, mdl)

    table = LANES if role == "planner" else WORKERS
    if raw in table:
        label, cli, model = table[raw]
        cli = cli_override.strip() or cli
        model = model_override.strip() or model
        return (label, cli, model)

    if raw in PROVIDERS:
        cli = cli_override.strip() or raw
        model = model_override.strip() or SUGGESTED_MODELS[cli][0]
        return (f"{PROVIDERS[cli]['name']} ({model})", cli, model)

    raise ValueError(f"Unknown {role} lane '{lane_key}'. Use a lane key or '<cli>:<model>'.")


def discover_models(cli: str) -> list[str]:
    """Return available models for a subscription CLI, probing the CLI when supported."""
    if cli not in PROVIDERS:
        raise ValueError(f"Unknown subscription provider: {cli}")
    known = list(SUGGESTED_MODELS.get(cli, []))
    cmd = PROVIDERS[cli].get("models_cmd")
    binary = shutil.which(cli)
    if cmd and binary:
        rc, text = _run_probe([binary, *cmd], timeout=12.0)
        if rc == 0 and text:
            found: list[str] = []
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped or "fetching" in stripped.lower():
                    continue
                tok = stripped.split()[0]
                if _MODEL_ID_RE.match(tok) and tok not in found:
                    found.append(tok)
            if found:
                for m in known:
                    if m not in found:
                        found.append(m)
                return found
    return known


def default_lanes(accounts_list: list[dict[str, Any]] | None = None) -> tuple[str, str]:
    """Choose best default (planner, worker) lanes from signed-in subscription CLIs."""
    rows = accounts_list if accounts_list is not None else status(fresh=False)
    by_id = {str(r.get("id")): r for r in rows}
    if by_id.get("agy", {}).get("installed") and by_id.get("agy", {}).get("signed_in") is True:
        return ("neon", "neon-worker")
    if by_id.get("codex", {}).get("installed") and by_id.get("codex", {}).get("signed_in") is True:
        return ("codex", "codex")
    if by_id.get("claude", {}).get("installed") and by_id.get("claude", {}).get("signed_in") is True:
        return ("opus", "opus")
    if by_id.get("agy", {}).get("installed"):
        return ("neon", "neon-worker")
    return ("grok", "grok")


def load_model_prefs(workspace_dir: Path) -> dict[str, str]:
    path = Path(workspace_dir) / "models.json"
    def_planner, def_worker = default_lanes()
    if not path.is_file():
        return {"planner": def_planner, "planner_model": "", "worker": def_worker, "worker_model": "", "reviewer_model": ""}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "planner": str(data.get("planner") or def_planner),
                "planner_model": str(data.get("planner_model") or ""),
                "worker": str(data.get("worker") or def_worker),
                "worker_model": str(data.get("worker_model") or ""),
                "reviewer_model": str(data.get("reviewer_model") or ""),
            }
    except (OSError, ValueError):
        pass
    return {"planner": def_planner, "planner_model": "", "worker": def_worker, "worker_model": "", "reviewer_model": ""}


def save_model_prefs(workspace_dir: Path, patch: dict[str, str]) -> dict[str, str]:
    cur = load_model_prefs(workspace_dir)
    for k in ("planner", "planner_model", "worker", "worker_model", "reviewer_model"):
        if k in patch and patch[k] is not None:
            cur[k] = str(patch[k]).strip()
    path = Path(workspace_dir) / "models.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return cur
