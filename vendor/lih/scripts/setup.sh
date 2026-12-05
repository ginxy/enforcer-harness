#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
uv sync --frozen --python 3.12
.venv/bin/python scripts/bootstrap.py
npm ci --ignore-scripts
echo "Ready. Run: ./lih demo"
