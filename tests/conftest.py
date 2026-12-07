"""Tests never reach the real memory node or index their folders with lean-ctx."""

import os
import tempfile

os.environ["EH_MEMDB"] = "0"
os.environ["EH_MEMDB_URL"] = "http://127.0.0.1:9"
os.environ["EH_MEMDB_HOME"] = tempfile.mkdtemp(prefix="eh-memdb-test-")
os.environ["EH_LEAN_SEARCH"] = "0"
