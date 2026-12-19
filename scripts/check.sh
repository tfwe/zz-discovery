#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> Python syntax check"
find src tests -name '*.py' -print0 | xargs -0 -r python3 -m py_compile

if command -v pytest >/dev/null 2>&1; then
  echo "==> Running pytest"
  PYTHONPATH=src pytest -q
elif python3 -m pytest --version >/dev/null 2>&1; then
  echo "==> Running python3 -m pytest"
  PYTHONPATH=src python3 -m pytest -q
else
  echo "==> Running unittest fallback (pytest not installed)"
  PYTHONPATH=src python3 -m unittest discover -s tests -v
fi

if [ -f "Cargo.toml" ]; then
  echo "==> Running cargo test"
  cargo test
fi
