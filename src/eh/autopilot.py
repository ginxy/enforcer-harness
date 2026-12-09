"""Unattended runs. The harness takes the operator's routine decisions from a fixed table.

Automatic mode: one pass. Plan, sealed rules when required, approval, build, check.
Goal mode: the same pass repeated with the failure evidence until the check (and the sealed rules) pass.

Nothing here judges the work. The check command and the rule checker do. This module only chooses
the next allowed command, and it stops instead of guessing when the table has no row.
"""

import re
import time

from eh.project_runs import BUSY

DONE = ("Check passed", "Gate DONE")
RETRY_WAITS = (20, 60, 180, 600, 1800, 1800)
SAME_FAILURE_LIMIT = 4

RETRY = ("The last step did not finish: {reason}\nLook at the current state of the project, keep the work "
         "that is already done, and deliver the plan for what remains.")
SELF_ANSWER = ("The harness answers your question: decide it yourself.\n"
               "No operator is present. This task runs unattended. An assumption may fill in an open detail, "
               "and never removes, weakens or postpones something the request asks for. A requested step that "
               "needs a program stays in the plan with the program in programs. State your assumption as the "
               "first step of the plan and deliver the plan. Your question was: {question}")
NEED_CHECK = ("The plan needs a check command.\n"
              "This task runs in goal mode. The harness repeats the work until a check command passes, so the plan "
              "must name one command in its check field that exits with 0 only when the goal is reached. "
              "Deliver the plan again with that command.")
FIX = ("Build attempt {attempt} did not reach the goal. Outcome: {outcome}.\n{evidence}\n"
       "Find the cause from this evidence before you plan. Keep what already works. Deliver a corrected plan.")
SAME_AGAIN = ("\nThis is the same failure as in the previous attempt, so the last correction did not work. "
              "Do not repeat that approach. Read the files and the check output again and name the real cause first.")
FRESH = ("\nThis failure came back three times. You start with a new session and no memory of the earlier attempts. "
         "Rely only on the project files and the evidence above.")


def signature(phase, text):
    """Two failures count as the same when they differ only in numbers."""
    return phase + "|" + re.sub(r"\d+", "#", " ".join((text or "").lower().split()))[:240]


def check_output(job, limit=2500):
    events = [e["message"] for e in job.get("events") or []]
    start = max((i for i, m in enumerate(events) if m.startswith("Independent project check · ")), default=-1)
    if start < 0:
        return ""
    lines = []
    for message in events[start + 1:]:
        if re.match(r"Process \d+ exited", message):
            break
        if not message.startswith("Started "):
            lines.append(message)
    return "\n".join(lines)[-limit:]


def evidence(job, rules=()):
    phase, parts = job["phase"], []
    if job.get("blocker"):
        parts.append("The builder reported: " + job["blocker"][:1200])
    if phase == "Check failed":
        parts.append("Check command: " + (job.get("check_cmd") or ""))
        if job.get("error"):
            parts.append(job["error"][:600])
        output = check_output(job)
        if output:
            parts.append("Last lines of the check output:\n" + output)
    if phase == "Gate BLOCKED":
        failed = [f"- {r['id']}: {r['statement']} · {r['status']} · {r.get('reason') or 'no reason recorded'}"
                  for r in rules if r.get("status") not in ("PASS", "PASSED", "Awaiting evidence")]
        parts.append("The rule checker refused the result against the sealed rules."
                     + ("\n" + "\n".join(failed)[:2000] if failed else ""))
    if job.get("answer") and phase != "Worker blocked":
        report = job["answer"]
        if len(report) > 1400:
            parts.append("Builder's report (start and end):\n" + report[:700] + "\n...\n" + report[-700:])
        else:
            parts.append("Builder's report:\n" + report)
    return "\n".join(parts)


def decide(job, now, rules=()):
    """The next command for an unattended task, or None when there is nothing to do right now."""
    mode, auto, phase = job.get("mode"), job.get("auto") or {}, job["phase"]
    if not mode or phase in BUSY:
        return None
    revision = job["revision"]
    if (auto.get("halted") or {}).get("revision") == revision or auto.get("wait_until", 0) > now:
        return None
    goal = mode == "goal"
    attempts, budget = auto.get("attempts", 0), auto.get("max_rounds", 1)
    reason = (job.get("blocker") or job.get("error") or "").strip()

    def halt(why):
        return dict(action="autopilot", patch={"halted": {"why": why, "revision": revision, "at": now}},
                    event="Automatic mode stopped · " + why, say="Automatic mode stopped. " + why)

    def replan(note, cause, **patch):
        return dict(action="revise", note=note[:6000], cause=cause, patch=patch, event="Automatic decision · " + cause)

    if phase in DONE or (phase == "Worker finished" and not goal):
        if auto.get("reached") == revision:
            return None
        verified = phase in DONE
        text = ("Goal reached · " + ("the sealed rules passed" if phase == "Gate DONE" else "the check passed")
                if verified else "Built · no check command was set, so nothing was verified")
        return dict(action="autopilot", patch={"reached": revision, "verified": verified, "retries": 0},
                    event="Automatic mode finished · " + text,
                    say=text + f" · {attempts} build attempt{'s' if attempts != 1 else ''}.")

    if phase == "Plan ready":
        spec = job.get("spec")
        if not spec:
            return replan(RETRY.format(reason=reason or "no usable plan was delivered"), "No usable plan · asking again")
        if (job.get("gate_required") or spec.get("requires_gate")) and not job.get("authority"):
            draft = job.get("gate_draft")
            if draft:
                return dict(action="bind_gate", authority=draft["authority"], pin=draft["pin"],
                            event="Automatic decision · attaching the prepared sealed rules")
            if auto.get("gate_tries", 0) >= 2:
                return halt("The planner could not prepare the sealed rules in two tries. " + reason)
            return dict(action="prepare_gate", patch={"gate_tries": auto.get("gate_tries", 0) + 1},
                        event="Automatic decision · the planner prepares the sealed rules")
        if goal and not job.get("check_cmd") and not job.get("authority"):
            if auto.get("check_asks", 0) >= 2:
                return halt("The plan names no check command, so the harness cannot measure the goal.")
            return replan(NEED_CHECK, "The plan had no check command",
                          check_asks=auto.get("check_asks", 0) + 1)
        if attempts >= budget and goal:
            return halt(f"All {budget} build attempts are used and the goal is not reached.")
        return dict(action="execute", worker=auto.get("worker") or job.get("worker"), check=job.get("check_cmd") or "",
                    patch={"attempts": attempts + 1, "gate_tries": 0, "check_asks": 0, "retries": 0,
                           "pending_retry": None},
                    event=f"Automatic decision · plan approved · build attempt {attempts + 1}"
                          + (f" of {budget}" if goal else ""))

    if phase in ("Failed", "Interrupted"):
        retries = auto.get("retries", 0)
        bad_plan = "did not deliver a usable plan after three tries" in reason
        limit = 2 if bad_plan else (12 if goal else 4)
        # A subscription limit can last hours. Goal mode waits it out: twelve tries span about five hours.
        if retries >= limit:
            return halt(f"The last step failed {retries} times in a row. {reason}")
        if auto.get("pending_retry") != revision:
            wait = RETRY_WAITS[min(retries, len(RETRY_WAITS) - 1)]
            return dict(action="autopilot", patch={"pending_retry": revision, "wait_until": now + wait},
                        event=f"Automatic retry in {wait} s · {reason[:300] or phase}")
        step = replan(RETRY.format(reason=reason or phase), "Retry after an unfinished step",
                      retries=retries + 1, pending_retry=None, wait_until=0)
        if bad_plan:
            step["fresh_sessions"] = True
        return step

    if phase == "Stopped":
        if auto.get("resume"):
            # The operator chose the mode again after a stop. That is the order to go on.
            return replan(RETRY.format(reason="the operator stopped the turn and now asks to continue"),
                          "You chose to continue after a stop")
        return halt("You stopped the run. Send a message or choose the mode again to continue.")

    if phase == "Plan needs input":
        if not goal:
            return halt("The planner needs an answer from you. " + reason)
        # One question may be settled by an assumption. The same question again, or a third one, is yours.
        asked = signature("question", reason)
        if asked == auto.get("asked") or auto.get("asks", 0) >= 2:
            return halt("The planner asks for a decision that an assumption cannot settle. " + reason)
        step = replan(SELF_ANSWER.format(question=reason[:2000]), "The planner asked a question · the harness told it to decide",
                      asks=auto.get("asks", 0) + 1, asked=asked)
        step["same_round"] = True
        return step

    if phase == "Gate ERROR":
        if auto.get("gate_errors", 0) >= 2:
            return halt("The rule checker could not run. " + reason)
        return dict(action="check", check=job.get("check_cmd") or "", patch={"gate_errors": auto.get("gate_errors", 0) + 1},
                    event="Automatic decision · running the verification again")

    if phase in ("Worker blocked", "Check failed", "Gate BLOCKED", "Worker finished"):
        outcome = {"Worker blocked": "the builder stopped", "Check failed": "the check failed",
                   "Gate BLOCKED": "the sealed rules refused the result",
                   "Worker finished": "nothing measured the result"}[phase]
        if not goal:
            return halt(f"The single pass ended: {outcome}. {reason}"[:900])
        if attempts >= budget:
            return halt(f"All {budget} build attempts are used and the goal is not reached. Last outcome: {outcome}. {reason}"[:900])
        patch = {}
        if phase == "Check failed" and re.search(
                r"was not found on this PC|could not start|was unexpected at this time|is not recognized as", reason):
            if auto.get("check_fixed"):
                return halt("The check command you set cannot run on this PC. " + reason)
            patch["check"] = ""  # The planner may correct a check that cannot start.
        mark = signature(phase, reason or check_output(job, 400))
        repeats = auto.get("repeats", 0) + 1 if mark == auto.get("signature") else 1
        if repeats >= SAME_FAILURE_LIMIT:
            return halt(f"The same failure came back {repeats} times, so the run is not getting closer. {reason}"[:900])
        note = FIX.format(attempt=attempts, outcome=outcome, evidence=evidence(job, rules))
        step = replan(note[:5200] + (SAME_AGAIN if repeats == 2 else FRESH if repeats == 3 else ""),
                      f"Attempt {attempts}: {outcome}" + (f" · same failure, time {repeats}" if repeats > 1 else "")
                      + " · the planner gets the evidence",
                      signature=mark, repeats=repeats, **patch)
        # A session that carried ten attempts is renewed too. The round list in the prompt keeps the history short.
        if repeats == 3 or (attempts and attempts % 10 == 0):
            step["fresh_sessions"] = True
        return step
    return None


def advance(store, identifier, now=None):
    """Take one step for one task. Returns the step taken, or None."""
    job = store.state(identifier)["job"]
    rules = ()
    if job.get("mode") and job["phase"] == "Gate BLOCKED":
        try:
            from eh.project_gate import rule_graph
            rules = rule_graph(job)
        except (OSError, ValueError, KeyError):
            rules = ()
    step = decide(job, now or time.time(), rules)
    if not step:
        return None
    step["patch"] = dict(step.get("patch") or {}, resume=False)
    args = dict(step, id=identifier, revision=job["revision"], lane=job["lane"])
    if step["action"] != "autopilot":
        args["auto"] = True
    store.command(args)
    return step


def tick(store, now=None):
    """Called every few seconds by the server. Moves the oldest waiting unattended task one step."""
    import json
    now = now or time.time()
    with store.db() as db:
        if db.execute("SELECT 1 FROM project_runs WHERE project=? AND phase IN (%s)" % ",".join("?" * len(BUSY)),
                      (store.project, *BUSY)).fetchone():
            return None
        rows = db.execute("SELECT id,revision,auto FROM project_runs WHERE project=? AND mode<>'' ORDER BY started",
                          (store.project,)).fetchall()
    for row in rows:
        try:
            auto = json.loads(row["auto"] or "{}")
        except ValueError:
            auto = {}
        if row["revision"] in ((auto.get("halted") or {}).get("revision"), auto.get("reached")) \
                or auto.get("wait_until", 0) > now:
            continue
        try:
            step = advance(store, row["id"], now)
        except ValueError as exc:
            # A refused command must not spin. Park the task with the reason. A changed task simply retries.
            try:
                store.command(dict(action="autopilot", id=row["id"], revision=row["revision"],
                                   patch={"halted": {"why": str(exc), "revision": row["revision"], "at": now}},
                                   event="Automatic mode stopped · " + str(exc),
                                   say="Automatic mode stopped. " + str(exc)))
            except ValueError:
                pass
            continue
        if step and step["action"] != "autopilot":
            return step
    return None
