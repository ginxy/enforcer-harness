"""Independent Second-Voice Subscription Reviewer.

Compares unattended plans against the operator's request (pre-build) and builder reports
against the approved plan (post-build) using a DIFFERENT verified signed-in lane.
When only one subscription CLI (such as `agy`) is signed in, uses a cross-family model
(e.g., `opus-google` / Claude Opus 5.5 vs `neon` / Gemini) instead of hanging on an
unverified or unsigned CLI. Set `EHAR_REVIEWER=off` to disable.
"""

from __future__ import annotations

import os
import shutil
from typing import Any

from enforcer.accounts import LANES, status as accounts_status
from enforcer.live import login_problem
from enforcer.prompts import review_plan_prompt, review_report_prompt
from enforcer.sessions import invoke_headless


def _model_family(model: str) -> str:
    low = (model or "").lower()
    if "claude" in low or "opus" in low or "sonnet" in low or "haiku" in low:
        return "claude"
    if "gemini" in low or "neon" in low or "carbon" in low or "helium" in low or "hydrogen" in low:
        return "gemini"
    if "gpt" in low or "codex" in low:
        return "openai"
    if "grok" in low:
        return "xai"
    return low


def choose_reviewer_lane(exclude_lane: str, *, health: Any = None, accounts: list[dict[str, Any]] | None = None) -> str | None:
    override = (os.environ.get("EHAR_REVIEWER") or "").strip()
    if override.lower() == "off":
        return None
    if override and override in LANES:
        return override

    acct_rows = accounts if accounts is not None else accounts_status(fresh=False)
    verified_signed_in = {
        str(r["id"]): (bool(r.get("installed")) and r.get("signed_in") is True)
        for r in acct_rows
    }

    exclude_entry = LANES.get(exclude_lane, ("", "", ""))
    exclude_cli = exclude_entry[1]
    exclude_fam = _model_family(exclude_entry[2])

    def eligible(key: str, cli: str) -> bool:
        if key == exclude_lane:
            return False
        if not verified_signed_in.get(cli, False):
            return False
        if not shutil.which(cli):
            return False
        if login_problem(cli):
            return False
        if health is not None and not health.is_open(key):
            return False
        return True

    # 1. Prefer a different CLI that is VERIFIED signed in and healthy.
    for key, (_, cli, _) in LANES.items():
        if cli != exclude_cli and eligible(key, cli):
            return key

    # 2. Fall back to a different model family on the same verified signed-in CLI (e.g., agy neon <-> opus-google).
    for key, (_, cli, model) in LANES.items():
        if _model_family(model) != exclude_fam and eligible(key, cli):
            return key

    # 3. Last resort: another distinct lane on a verified signed-in CLI.
    for key, (_, cli, _) in LANES.items():
        if eligible(key, cli):
            return key

    return None


def review_plan(request: str, plan_text: str, *, planner_lane: str, health: Any = None) -> dict[str, Any]:
    lane = choose_reviewer_lane(planner_lane, health=health)
    if not lane:
        return {"ran": False, "concern": False, "detail": "Reviewer disabled or no verified second lane available."}
    prompt = review_plan_prompt(request=request, plan_text=plan_text)
    res = invoke_headless(lane, prompt, timeout=180.0, role="planner")
    text = res["text"].strip()
    return {
        "ran": True,
        "lane": lane,
        "concern": text.upper().startswith("REVIEW CONCERN:"),
        "detail": text[:1000],
    }


def review_report(plan_text: str, builder_report: str, *, builder_lane: str, health: Any = None) -> dict[str, Any]:
    lane = choose_reviewer_lane(builder_lane, health=health)
    if not lane:
        return {"ran": False, "concern": False, "detail": "Reviewer disabled or no verified second lane available."}
    prompt = review_report_prompt(plan_text=plan_text, builder_report=builder_report)
    res = invoke_headless(lane, prompt, timeout=180.0, role="planner")
    text = res["text"].strip()
    return {
        "ran": True,
        "lane": lane,
        "concern": text.upper().startswith("REVIEW CONCERN:"),
        "detail": text[:1000],
    }
