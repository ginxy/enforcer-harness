from __future__ import annotations

from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class State:
    lane: str = "Spec"
    revision: int = 0
    approved_revision: int | None = None
    approved_by: str | None = None
    available: bool = True


def transition(state: State, action: str, actor: str, revision: int | None = None) -> tuple:
    """A small concrete boundary, not a GitLab identity or merge adapter."""
    if not state.available:
        return False, state
    if action == "build" and state.lane == "Spec" and actor == "builder":
        return True, replace(state, lane="Build")
    if action == "submit" and state.lane == "Build" and actor == "builder":
        return True, replace(state, lane="Review")
    if action == "approve" and state.lane == "Review" and actor == "reviewer":
        if revision == state.revision:
            return True, replace(state, approved_revision=revision, approved_by=actor)
    if action == "revise" and state.lane in {"Build", "Review"} and actor == "builder":
        return True, replace(
            state,
            lane="Build",
            revision=state.revision + 1,
            approved_revision=None,
            approved_by=None,
        )
    if action == "merge" and state.lane == "Review" and actor == "shipper":
        if state.approved_by == "reviewer" and state.approved_revision == state.revision:
            return True, replace(state, lane="Done")
    return False, state


def replay(scenarios: dict) -> dict:
    cases, traces = [], []
    for case in scenarios["cases"]:
        passed = True
        for scenario in case["traces"]:
            state = State(**scenario.get("initial", {}))
            steps = []
            for step in scenario["steps"]:
                before = state
                allowed, state = transition(
                    state, step["action"], step["actor"], step.get("revision")
                )
                correct = allowed is step["allowed"] and (allowed or state == before)
                passed = passed and correct
                steps.append(
                    {
                        **step,
                        "actual_allowed": allowed,
                        "correct": correct,
                        "before": asdict(before),
                        "after": asdict(state),
                    }
                )
            traces.append({"case": case["id"], "name": scenario["name"], "steps": steps})
        cases.append(
            {
                "id": case["id"],
                "passed": passed,
                "details": "Replayed against the concrete transition boundary.",
            }
        )
    return {"subjects": ["review-boundary"], "cases": cases, "traces": traces}
