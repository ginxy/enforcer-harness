"""Engine-owned entry point: python -m app.main --port 0 --db app.sqlite3"""

from __future__ import annotations

import argparse
import json
import sys

from app.core import db
from app.core.http import make_server


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default="app.sqlite3")
    args = parser.parse_args()
    db.configure(args.db)
    db.migrate()
    server = make_server(args.port)
    print(json.dumps({"port": server.server_address[1]}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        sys.stdout.flush()


if __name__ == "__main__":
    main()
