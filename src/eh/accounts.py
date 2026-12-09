"""Which subscription CLIs are installed and signed in, and how to start each vendor's own sign-in.

The harness never sees a password or token. Sign-in happens in the vendor's CLI, which
opens the browser and keeps the login in its own store.
"""

import json
import os
import shutil
import subprocess
import time

from eh.task_desk import LANES, WORKERS

PROVIDERS = {
    "agy": dict(name="Google Antigravity", account="Google account", status=["usage"], login=["acp", "--login"]),
    "grok": dict(name="Grok", account="xAI account", status=None, login=["login", "--oauth"]),
    "codex": dict(name="Codex", account="ChatGPT account", status=["login", "status"], login=["login"]),
    "claude": dict(name="Claude", account="Claude account", status=["auth", "status"], login=["auth", "login"]),
}
_cache = {"at": 0.0, "value": None}


def _run(argv):
    try:
        done = subprocess.run(argv, capture_output=True, timeout=25, stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return done.returncode, (done.stdout + done.stderr).decode("utf-8", "replace").strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, type(exc).__name__


def _one(cli):
    info = PROVIDERS[cli]
    models = sorted({entry[2] for entry in (LANES | WORKERS).values() if entry[1] == cli})
    result = dict(id=cli, name=info["name"], account=info["account"], models=models, installed=False,
                  signed_in=None, detail="", limits="")
    binary = shutil.which(cli)
    if not binary:
        result["detail"] = f"The {cli} command is not installed."
        return result
    result["installed"] = True
    if not info["status"]:
        result["detail"] = "This CLI cannot report its sign-in. It is checked when a task starts."
        return result
    code, text = _run([binary, *info["status"]])
    if cli == "claude":
        try:
            data = json.loads(text)
            result["signed_in"] = bool(data.get("loggedIn"))
            result["detail"] = "Plan: " + str(data.get("subscriptionType") or "unknown")
        except ValueError:
            result["signed_in"] = code == 0
    elif cli == "codex":
        result["signed_in"] = code == 0 and "logged in" in text.lower()
        result["detail"] = text.splitlines()[0][:120] if text else ""
    else:
        result["signed_in"] = code == 0
        if code == 0:
            result["limits"] = "\n".join(line.replace("\t", "  ") for line in text.splitlines()[:8])[:900]
    if result["signed_in"] is False and not result["detail"]:
        result["detail"] = "Not signed in."
    return result


def status(fresh=False):
    if fresh or not _cache["value"] or time.time() - _cache["at"] > 60:
        _cache.update(at=time.time(), value=[_one(cli) for cli in PROVIDERS])
    return _cache["value"]


def login(cli):
    """Open the vendor's sign-in in its own console window. The vendor CLI opens the browser."""
    if cli not in PROVIDERS:
        raise ValueError("Unknown provider.")
    binary = shutil.which(cli)
    if not binary:
        raise ValueError(f"Install the {cli} command first.")
    if os.name != "nt":
        raise ValueError("Run " + " ".join([cli, *PROVIDERS[cli]["login"]]) + " in a terminal.")
    subprocess.Popen(["cmd", "/k", binary, *PROVIDERS[cli]["login"]], creationflags=subprocess.CREATE_NEW_CONSOLE)
    _cache["value"] = None
    return {"started": " ".join([cli, *PROVIDERS[cli]["login"]])}
