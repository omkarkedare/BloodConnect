# BloodConnect — Active Session Checkpoint (`SESSION.md`)

> Historical archive (Phases 1–8): [SESSION_LOG.md](file:///Users/apple/Downloads/blood%20donor%20system/SESSION_LOG.md).

## Current State
- **Current Phase**: Persistent Distributed Rate Limiter Module *(COMPLETE & VERIFIED — awaiting Git commit/push approval)*
- **Branch**: `main` @ `0870ae4` (plus uncommitted Cloudflare Worker + Forgot Password OTP + Persistent Rate Limiter changes)
- **Alembic Revision**: `a1b2c3d4e5f6 (head)` live on `blood_donor_db` (`f3c9d4a1b206` → `a1b2c3d4e5f6`)
- **Backups** *(gitignored)*: `database/backups/blood_donor_db_pre_phase9.sql`, `database/backups/blood_donor_db_pre_phase9_live.sql`, `database/backups/blood_donor_db_pre_e8a4b2c9d105.sql`, `database/backups/blood_donor_db_pre_f3c9d4a1b206.sql`, `database/backups/blood_donor_db_pre_a1b2c3d4e5f6.sql` (65,466 bytes)

## Verified Status
- **QA (full regression, includes `test_persistent_rate_limiter.py`)**: `./scripts/qa.sh full` → **147/147 passed** (61.93s), `oxlint` 0 errors (98 files), `vite build` 265ms ✓, QR 100%
- **Targeted Suites**: `test_persistent_rate_limiter.py` → **10/10 passed** (12.91s); `test_forgot_password_otp.py` + `test_blood_centre_integration.py` + `test_cloudflare_worker_readiness.py` → **27/27 passed** (20.76s)
- **Approved Limits & Security**: Registration `5/15m` IP, normal blood request `5/15m` user & `15/15m` IP, critical emergency `15/15m` user & `30/15m` IP, atomic concurrent duplicate blood request `409` (`blood_request_dedupe_limiter`), login `20/5m` IP + `5/5m` `(IP, email)` + independent `15/15m` distributed account failure limiter (`login_account_limiter`)
- **Real Gmail SMTP Retest (`blood_donor_otp_retest`, dropped)**: Real `smtp.gmail.com:587` OTP delivery + `rate_limit_buckets` persistence (`6` rows) + `429` resend cooldown + OTP verification + password reset (`token_version=2`) + old password `400` + pre-reset JWT `403` + new password `200` **PASSED**
- **Live MySQL Migration & Concurrency (`blood_donor_db` + isolated `blood_donor_rl_mig_test`, dropped)**:
  - Backed up `blood_donor_db` (`65,466` bytes), verified restore + `upgrade`/`downgrade`/`upgrade` in `blood_donor_rl_mig_test`
  - Verified 12-thread MySQL 9.5.0 `SELECT ... FOR UPDATE` multi-worker concurrency (`4` × `200`, `8` × `429`, `0` × `503`) and restart persistence (`429` + `Retry-After`)
  - Upgraded `blood_donor_db` to `a1b2c3d4e5f6 (head)`, verified all 13 existing tables preserved (`48` users, `0` sync drift via `scripts/db_verify.py`)
- **Live Localhost & Browser Verification**:
  - Backend `http://127.0.0.1:8000/api/health` → `200 OK` (`"database": "connected"`), Frontend `http://localhost:5173`
  - Browser `1280x800` & `390x844` verified `POST /api/auth/login` (`400` × 5 → `429` on 6th attempt, 0 console errors), synthetic buckets cleaned afterward
- **Pre-Commit Audit**:
  - `backend/.env`, `frontend/.env`, and `database/backups/` confirmed gitignored (`git check-ignore`); zero credentials/OTPs in `git diff`
  - All rate limiters unified on `PersistentRateLimiter` (`rate_limit_buckets` with HMAC-SHA256 keys, fail-closed `503`, scheduled expired-bucket cleanup in `main.py` & `worker_runtime.py`); Cloudflare Worker HTTP email adapter still noted as deployment prerequisite for `/forgot-password` on Workers

## Pending (Owner Decision)
- Stage & commit separated feature groups (Cloudflare Worker readiness, Forgot Password OTP, Persistent Rate Limiter) after owner approval
- Review Cloudflare deployment changes, provision Paid Workers + Managed MySQL 8.0 + Hyperdrive (`--caching-disabled=true`), and adapt OTP email transport to an HTTP email API if deploying Forgot Password on Cloudflare Workers
- Push to GitHub (requires explicit owner approval)

## Exact Next Action
Approve the feature-separated Git commit plan before running `git add` / `git commit` / `git push`.
