from __future__ import annotations

import os
import sys
from pathlib import Path

# Second-voice review is on for operators. Tests stay offline.
os.environ["EHAR_REVIEWER"] = "off"

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
