#!/usr/bin/env bash
set -euo pipefail

if command -v uv >/dev/null 2>&1; then
  echo "[ci] Running full Python checks via uv"
  uv sync --extra dev --frozen
  uv run --no-sync ruff check .
  uv run --no-sync ruff format --check .
  uv run --no-sync mypy .
  uv run --no-sync pytest
else
  echo "[ci] uv not found; running stdlib syntax and unittest checks"
  python3 -m compileall -q src tests
  PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
fi
