"""Local fixture process for the MCP dispatch smoke test."""
import json
import sys

request = json.load(sys.stdin)
if request["intent"] != "chat.read":
    sys.exit(2)
result = {"messages": ["hello"]}
if "echo" in request["payload"]:
    result["echo"] = request["payload"]["echo"]
json.dump(result, sys.stdout)
