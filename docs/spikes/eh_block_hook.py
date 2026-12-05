"""S1 spike hook. Blocks a terminal call whose payload contains EH_BLOCK."""
import json
import sys

raw = sys.stdin.read()
try:
    payload = json.loads(raw) if raw.strip() else {}
except json.JSONDecodeError:
    print(json.dumps({"action": "block", "message": "eh hook: payload was not json"}))
    sys.exit(0)

if "EH_BLOCK" in json.dumps(payload):
    print(json.dumps({"action": "block", "message": "eh hook blocked EH_BLOCK"}))
else:
    print("{}")
