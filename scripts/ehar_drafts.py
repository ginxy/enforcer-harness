"""Stdio connector for the project-specific Hermes session."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "vendor/lih/src")]

from eh.cockpit_backend import Operator
from eh.mcp_entry import serve_tools

KINDS = ["law", "observer", "feature", "map-law", "transition", "teeth"]
STRING = {"type": "string"}
KIND = {"type": "string", "enum": KINDS}


def spec(name, description, properties, required=()):
    return {"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": properties, "required": list(required),
        "additionalProperties": False,
    }}


TOOLS = [
    spec("inspect", "Inspect a run and current editing base. Supply kind for item IDs and key for an item's fields.",
         {"run": STRING, "kind": KIND, "key": STRING}),
    spec("propose", "Save a draft for human review. Only include the top-level fields to replace in changes.",
         {"run": STRING, "base": STRING, "kind": KIND, "key": STRING, "changes": {"type": "object"}},
         ("base", "kind", "key", "changes")),
    spec("preview", "Preview a saved draft's effects in disposable state. It cannot approve the draft.",
         {"run": STRING, "id": STRING, "base": STRING}, ("id", "base")),
    spec("draft_memory_item", "Offer one line for the harness memory. The operator admits or drops it. Nothing is stored by this call.",
         {"run": STRING, "text": STRING}, ("text",)),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--demo", type=Path, required=True)
    args = parser.parse_args()
    operator = Operator(args.workspace, args.demo)

    def dispatch(name, request):
        if name not in {"inspect", "propose", "preview", "draft_memory_item"}:
            raise ValueError("Unknown draft tool")
        run = request.get("run", "intact")
        if name == "draft_memory_item":
            return operator.execute(run, "memory-draft", {"text": request.get("text"), "proposed_by": "Hermes"})
        if name != "inspect":
            return operator.execute(run, name, request)
        view = operator.execute(run, "inspect", {})
        result = {k: view[k] for k in ("identity", "base", "names", "allow")}
        kind, key = request.get("kind"), request.get("key")
        if kind:
            entries = view["items"][kind]
            result["item"] = entries[key] if key else sorted(entries)
        else:
            result["phase"] = view["controller"]["phase"]
            result["blocking"] = [r for r in view["rules"] if r["status"] != "PASS" or r["blocked_by"]]
            result["types"] = KINDS
            result["drafts"] = [{k: d[k] for k in ("id", "kind", "key", "base")} for d in view["drafts"]]
        return result

    return serve_tools("enforcer_harness", TOOLS, dispatch)


if __name__ == "__main__":
    sys.exit(main())
