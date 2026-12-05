"""Print the served route table as JSON (used by the engine's SURFACE measure)."""

from __future__ import annotations

import json

from app.core.http import routes

if __name__ == "__main__":
    print(json.dumps(routes()))
