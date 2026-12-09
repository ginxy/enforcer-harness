#!/usr/bin/env bash
set -euo pipefail
: "${LIH_TRUSTED_HOME:?Set the immutable trusted LiH source installation}"
: "${LIH_AUTHORITY_DIR:?Set the reviewed, read-only authority snapshot directory}"
: "${LIH_AUTHORITY_SHA256:?Set its externally approved manifest digest}"
: "${LIH_CANDIDATE_DIR:?Set the candidate source root}"
: "${LIH_OUTPUT_DIR:?Set a writable evidence output directory}"
runner=("$LIH_TRUSTED_HOME/.venv/bin/lih")
if [[ ${OS:-} == Windows_NT ]]; then
  trusted="$(cygpath -u "$LIH_TRUSTED_HOME")"
  python="$trusted/.venv/Scripts/python.exe"
  if [[ ! -x "$python" ]]; then python="$trusted/../../runtime/python/python.exe"; fi
  export PYTHONPATH="$(cygpath -w "$trusted/src")"
  runner=("$python" -m lih.cli)
fi
exec "${runner[@]}" gate \
  --authority "$LIH_AUTHORITY_DIR" \
  --pin "$LIH_AUTHORITY_SHA256" \
  --require-pin \
  --candidate "$LIH_CANDIDATE_DIR" \
  --output "$LIH_OUTPUT_DIR"
