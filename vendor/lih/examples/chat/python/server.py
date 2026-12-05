"""Synthetic, loopback-only fixture. X-Demo-User is NOT production authentication."""

import argparse
import json
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ENFORCE_OWNER = True
READS_ENABLED = True
NOT_FOUND = {"code": "not-found", "message": "Chat not found"}


def read_messages(database, chat_id, actor):
    if not READS_ENABLED:
        return 404, NOT_FOUND
    with sqlite3.connect(database) as connection:
        if ENFORCE_OWNER:
            row = connection.execute(
                "SELECT messages FROM chats WHERE id = ? AND owner = ?", (chat_id, actor)
            ).fetchone()
        else:
            row = connection.execute(
                "SELECT messages FROM chats WHERE id = ?", (chat_id,)
            ).fetchone()
    return (200, {"messages": json.loads(row[0])}) if row else (404, NOT_FOUND)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    args = parser.parse_args()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            match = re.fullmatch(r"/api/chats/([a-z0-9-]+)/messages", self.path)
            status, body = (
                read_messages(args.db, match[1], self.headers.get("X-Demo-User", ""))
                if match
                else (404, NOT_FOUND)
            )
            encoded = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    print(json.dumps({"port": server.server_port}), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
