#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

WITH_DB=false
if [[ "${1:-}" == "--with-db" ]]; then
  WITH_DB=true
fi

./scripts/preflight.sh
./scripts/qa.sh full

echo "=== Git Diff Security & Dump Audit ==="
./backend/venv/bin/python - <<'PY'
import re
import subprocess
import sys

diff = subprocess.check_output(["git", "diff"], text=True)
untracked = subprocess.check_output(
    ["git", "ls-files", "--others", "--exclude-standard"], text=True
).splitlines()

bad_files = [f for f in untracked if f.endswith(".sql") or f == ".env" or "/.env" in f]
body = diff + "\n" + "\n".join(
    open(f, errors="ignore").read() for f in untracked if not f.endswith(".sql")
)

checks = {
    "gmail_pii": re.findall(r"[A-Za-z0-9._%+-]+@gmail\.com", body),
    "secret_assign": re.findall(r"(SECRET_KEY|DATABASE_URL|MYSQL_PWD)\s*=\s*['\"][^'\"]+", body),
    "bcrypt_hash": re.findall(r"\$2[aby]\$\d\d\$", body),
}

print(f"Unignored dumps/env: {len(bad_files)} {bad_files}")
for k, v in checks.items():
    print(f"{k}: {len(v)}")

if bad_files or any(checks.values()):
    print("SECURITY AUDIT: FAILED")
    sys.exit(1)
print("SECURITY AUDIT: PASSED")
PY

if [[ "$WITH_DB" == true ]]; then
  echo "=== Read-Only Local MySQL Verification ==="
  ./backend/venv/bin/python ./scripts/db_verify.py
fi

echo "RELEASE VALIDATION: PASSED"
