"""A stand-in for a provider CLI that speaks the Agent Client Protocol. It asks permission for one edit and one command."""
import json
import sys


def send(message):
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def update(session, body):
    send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": session, "update": body}})


def ask(ident, session, kind, raw):
    send({"jsonrpc": "2.0", "id": ident, "method": "session/request_permission", "params": {
        "sessionId": session, "toolCall": {"toolCallId": "c" + str(ident), "kind": kind, "title": "t", "rawInput": raw},
        "options": [{"optionId": "yes", "kind": "allow_once"}, {"optionId": "no", "kind": "reject_once"}]}})
    return json.loads(sys.stdin.readline())["result"]["outcome"].get("optionId")


for line in sys.stdin:
    request = json.loads(line)
    method, ident = request.get("method"), request.get("id")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": ident, "result": {"protocolVersion": 1}})
    elif method == "session/new":
        send({"jsonrpc": "2.0", "id": ident, "result": {"sessionId": "fresh"}})
    elif method == "session/resume":
        if request["params"]["sessionId"] == "gone":
            send({"jsonrpc": "2.0", "id": ident, "error": {"code": 1, "message": "unknown session"}})
        else:
            send({"jsonrpc": "2.0", "id": ident, "result": {}})
    elif method == "session/set_model":
        send({"jsonrpc": "2.0", "id": ident, "result": {}})
    elif method == "session/prompt":
        session = request["params"]["sessionId"]
        update(session, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Working. "}})
        edit = ask(900, session, "edit", {"file_path": "a.txt"})
        other = ask(901, session, "edit", {"file_path": "b.txt"})
        shell = ask(902, session, "execute", {"command": "Remove-Item a.txt"})
        look = ask(903, session, "execute", {"command": "git status"})
        update(session, {"sessionUpdate": "agent_message_chunk",
                         "content": {"type": "text", "text": f"edit={edit} other={other} shell={shell} look={look}"}})
        send({"jsonrpc": "2.0", "id": ident, "result": {"stopReason": "end_turn"}})
