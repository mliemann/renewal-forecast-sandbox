#!/usr/bin/env bash
# The CI check, the same on every OS. Expects $PY to point at a venv's python.
set -euo pipefail

"$PY" -m pip install --quiet --upgrade pip
"$PY" -m pip install --quiet -e ".[dev]"
"$PY" --version

echo "::group::ruff"
"$PY" -m ruff check .
"$PY" -m ruff format --check .
echo "::endgroup::"

echo "::group::pytest"
"$PY" -m pytest -q -p no:cacheprovider
echo "::endgroup::"

echo "::group::build and compare with the committed demo"
"$PY" -m sandbox run --seed 42 --out out
"$PY" - <<'EOF'
import sys
from pathlib import Path

built = Path("out/site/index.html").read_bytes()
committed = Path("docs/index.html").read_bytes()
if built != committed:
    sys.exit("docs/index.html is stale: rebuild with "
             "python -m sandbox run --seed 42 --out out --docs docs")
print("docs/index.html matches the seed-42 build")
EOF
echo "::endgroup::"

echo "::group::privacy scan (patterns only; the terms list never leaves the owner's PC)"
"$PY" tools/privacy_scan.py
"$PY" tools/privacy_scan.py --history
echo "::endgroup::"
