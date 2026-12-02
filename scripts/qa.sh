#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="${1:-targeted}"
shift || true

FULL_SUITES=(
  test_smart_matching.py
  test_admin_donations_audit.py
  test_donor_gate_audit.py
  test_requester_donation_status_audit.py
  test_patient_validation_audit.py
  test_user_name_validation_audit.py
  test_certificate_verification_system.py
  test_donation_certificate_audit.py
  test_donor_badges_achievements.py
  test_admin_operations_dashboard.py
  test_admin_step_b.py
  test_admin_settings_security.py
  test_profile_dashboard_review.py
  test_donor_cooldown_safety.py
  test_persistent_rate_limiter.py
)

run_frontend() {
  echo "=== Frontend Lint, Build & QR Check ==="
  (cd "$ROOT_DIR/frontend" && npm run lint --silent && npm run build --silent && node test_qr_standards_compliance.mjs | tail -n 1)
}

case "$MODE" in
  targeted)
    if [[ $# -eq 0 ]]; then
      echo "Usage: $0 targeted <pytest_file_or_nodeid...> [--frontend]"
      exit 2
    fi
    WITH_FE=false
    TARGETS=()
    for arg in "$@"; do
      if [[ "$arg" == "--frontend" ]]; then
        WITH_FE=true
      else
        TARGETS+=("$arg")
      fi
    done
    if [[ ${#TARGETS[@]} -gt 0 ]]; then
      echo "=== Targeted Backend QA ==="
      (cd "$ROOT_DIR/backend" && ./venv/bin/pytest "${TARGETS[@]}" -q --tb=short)
    fi
    if [[ "$WITH_FE" == true ]]; then
      run_frontend
    fi
    ;;
  full)
    echo "=== Full Backend Regression (14 Suites) ==="
    (cd "$ROOT_DIR/backend" && ./venv/bin/pytest "${FULL_SUITES[@]}" -q --tb=short)
    run_frontend
    ;;
  *)
    echo "Unknown mode: $MODE (expected: targeted | full)"
    exit 2
    ;;
esac
