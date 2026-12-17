#!/usr/bin/env bash
# Run every check locally (the same set CI runs). Usage: ./scripts/check.sh
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Backend: ruff, pyright, pytest"
(
  cd backend
  uv run ruff check .
  uv run ruff format --check .
  uv run pyright
  uv run pytest -q
)

echo "==> Frontend: eslint, typecheck, vitest, build"
(
  cd frontend
  npm run lint
  npm run typecheck
  npm test -- --run
  npm run build
)

echo "All checks passed."
