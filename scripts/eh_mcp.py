"""Stdio entry so vendor CLIs can start the sealed eh MCP server without PYTHONPATH."""

from __future__ import annotations

import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "src"), str(root / "vendor/lih/src")]

from eh.mcp_entry import main

raise SystemExit(main())
