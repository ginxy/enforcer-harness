"""The second voice of an unattended run: an independent model that reads the request beside the plan and the report.

The planner and the builder each speak for their own work. In an unattended run nobody else reads along, so a
requested step that a planner replaces by an assumption, or that a builder leaves out, would pass unnoticed.
The reviewer is another model program in a one-shot, read-only session of its own. It sees only the texts given
here. It judges nothing about quality: it lists what the request asks for and the plan or the report lacks.

The local CPU models tested on 2026-12-09 through llama-server (Qwen3-0.6B, Qwen3-4B-Instruct-2507, Qwen3-8B,
and Qwen3-30B-A3B-Instruct-2507) did not pass the full free-form plan/report review benchmark: 0.6B echoed prompt
placeholders, 4B-Instruct-2507 and 30B-A3B-Instruct-2507 excelled at single yes/no and program-grant decisions
(100%/0% separation) but still produced false positives or rule-echoing on multi-page plan/report comparisons,
and 8B missed both yes/no and plan/report cases. The vendor CLI reviewer therefore remains in place here, while
Qwen3-4B-Instruct-2507 serves the local decision model and program grants in eh.model_pass / eh.policy.fits.
"""

import json
import os
import re
import shutil
from tempfile import TemporaryDirectory

from eh import task_desk

PLAN_QUESTION = """You review a work plan for an operator who is away. Compare the operator's request with the plan.
List every thing the request asks for that the plan leaves out, weakens, postpones, or replaces by an assumption
such as "assume this cannot be done". A requested step that is hard, or that needs a program to be started, still
belongs in the plan: the plan can list that program, and the harness decides whether it may run.
List only what the request itself states. Do not add wishes of your own, and do not judge the quality of the plan.
A constraint the request states, such as files that must not change, counts as asked for.
A plan step that covers an item in other words covers it. The plan may continue earlier work: an item the plan
describes as already present in the files counts as covered. An item the plan calls impossible, out of scope or
not part of this run does not.
Answer with one JSON object and nothing else: {"missing": ["one short sentence per item, quoting the request"]}
Use an empty list when the plan covers everything.

Operator's request:
<<<
%s
>>>

Plan:
<<<
%s
>>>"""

REPORT_QUESTION = """You review a builder's report for an operator who is away. Compare the approved plan with the report.
List only these plan steps:
- a step the report itself says was skipped, refused, left for later, not possible or not done;
- a step that starts a program or captures something from a running program, when the report gives no sign that
  this happened.
A report is short. A step that edits or reads files counts as carried out when the report says the files are
ready, also when it does not repeat the details. The harness runs the check command itself, so a check that the
builder did not run is never listed. Do not judge quality.
Answer with one JSON object and nothing else: {"missing": ["one short sentence per step, naming the step"]}
Use an empty list when every step was carried out.

Approved plan:
<<<
%s
>>>

Builder's report:
<<<
%s
>>>"""


def pick(lane):
    """The lane that reviews: EHAR_REVIEWER, else an installed program other than the planner's, else the planner's."""
    catalog = task_desk.LANES | task_desk.WORKERS
    chosen = os.environ.get("EHAR_REVIEWER", "")
    if chosen == "off":
        return ""
    if chosen in catalog and shutil.which(catalog[chosen][1]):
        return chosen
    own = catalog[lane][1] if lane in catalog else ""
    for key in ("codex", "opus", "grok", "neon"):
        if catalog[key][1] != own and shutil.which(catalog[key][1]):
            return key
    return lane if own and shutil.which(own) else ""


def listed(answer):
    """The missing list in a reviewer's reply. A reply without it is an error, never an empty list."""
    for body in [*reversed(re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", answer, re.S)),
                 answer[answer.find("{"):answer.rfind("}") + 1]]:
        try:
            found = json.loads(body).get("missing")
        except (ValueError, AttributeError):
            continue
        if isinstance(found, list):
            return [" ".join(str(item).split())[:400] for item in found if str(item).strip()][:12]
    raise ValueError("The reviewer did not answer with the missing list.")


def ask(lane, question):
    with TemporaryDirectory() as empty:
        return listed(task_desk.invoke(lane, question, empty))


def plan_gaps(lane, request, plan):
    return ask(lane, PLAN_QUESTION % (str(request)[:9000], str(plan)[:14000]))


def report_gaps(lane, plan, report):
    return ask(lane, REPORT_QUESTION % (str(plan)[:14000], str(report)[:9000]))
