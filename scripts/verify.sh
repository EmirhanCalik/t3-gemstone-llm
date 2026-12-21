#!/usr/bin/env bash
# Fast checks: lint, format, unit tests. No device, network or e2e.
set -euo pipefail
cd "$(dirname "$0")/.."
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
