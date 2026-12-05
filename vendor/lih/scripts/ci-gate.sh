#!/usr/bin/env bash
set -euo pipefail
: "${LIH_TRUSTED_HOME:?Set the immutable trusted LiH source installation}"
: "${LIH_AUTHORITY_DIR:?Set the reviewed, read-only authority snapshot directory}"
: "${LIH_AUTHORITY_SHA256:?Set its externally approved manifest digest}"
: "${LIH_CANDIDATE_DIR:?Set the candidate source root}"
: "${LIH_OUTPUT_DIR:?Set a writable evidence output directory}"
exec "$LIH_TRUSTED_HOME/.venv/bin/lih" gate \
  --authority "$LIH_AUTHORITY_DIR" \
  --pin "$LIH_AUTHORITY_SHA256" \
  --require-pin \
  --candidate "$LIH_CANDIDATE_DIR" \
  --output "$LIH_OUTPUT_DIR"
