#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "=== BloodConnect Preflight ==="
echo "Branch/HEAD : $(git rev-parse --abbrev-ref HEAD) @ $(git rev-parse --short HEAD)"
echo "Backup Tags : $(git tag -l 'backup/*' | tr '\n' ' ' || true)"
echo "Dirty Files : $(git status --porcelain | wc -l | tr -d ' ')"

[[ -x "backend/venv/bin/pytest" ]] || { echo "FAIL: backend/venv/bin/pytest missing"; exit 1; }
[[ -d "frontend/node_modules" ]] || { echo "FAIL: frontend/node_modules missing"; exit 1; }
echo "Toolchains  : backend venv OK, frontend node_modules OK"

if [[ -f "SESSION.md" ]]; then
  echo "--- SESSION.md Summary ---"
  grep -E "^- \*\*(Latest Milestone|Exact Next Action)\*\*:|^Ready for " SESSION.md || true
fi
