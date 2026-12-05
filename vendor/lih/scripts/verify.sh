#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.tools/opa fmt --fail --diff policies/
.tools/opa test policies/ --fail-on-empty --explain=notes
.tools/opa fmt --fail --diff logic/rego/
.tools/opa check logic/rego/
.tools/opa test logic/rego/ --fail-on-empty
./lih map check maps/taskboard.json
.venv/bin/pytest -q
npm run model:typecheck
npm run model:test
./lih check
