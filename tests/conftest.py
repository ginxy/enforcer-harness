"""Tests never reach the real memory node, index their folders with lean-ctx or ask a reviewer model."""

import os
import tempfile

os.environ["EH_MEMDB"] = "0"
os.environ["EH_MEMDB_URL"] = "http://127.0.0.1:9"
os.environ["EH_MEMDB_HOME"] = tempfile.mkdtemp(prefix="eh-memdb-test-")
os.environ["EH_LEAN_SEARCH"] = "0"
os.environ["EHAR_REVIEWER"] = "off"
