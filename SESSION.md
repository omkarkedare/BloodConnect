# BloodConnect — Active Session Checkpoint (`SESSION.md`)

> Historical archive (Phases 1–8): [SESSION_LOG.md](file:///Users/apple/Downloads/blood%20donor%20system/SESSION_LOG.md).

## Current State
- **Current Phase**: Zero-Cost Cloud Deployment Preparation *(COMPLETE & VERIFIED — awaiting Git commit/push/deploy approval)*
- **Branch**: `main` @ `b7a1909` (with uncommitted Cloudflare Worker, Forgot Password OTP, Persistent Rate Limiter, and Zero-Cost Cloud Compatibility changes)
- **Localhost Alembic Revision**: `a1b2c3d4e5f6 (head)` live on `blood_donor_db` (`48` users, `0` sync drift via `scripts/db_verify.py`)
- **Cloud TiDB Starter Revision**: `a1b2c3d4e5f6 (head)` live on `gateway01.ap-southeast-1.prod.aws.tidbcloud.com:4000/blood_donor_db` (`15` tables, `TLSv1.3` `VerifyMode.CERT_REQUIRED`)
- **Backups** *(gitignored in `database/backups/`)*:
  - `bloodconnect_workspace_backup_20261204.tar.gz` (32 MB)
  - `blood_donor_db_pre_cloud_deploy_20261204.sql` (66,384 bytes)

## Verified Status
- **Full Backend Regression (`./scripts/qa.sh full`)**: **149/149 passed** (61.29s)
- **Extended Suites (`./scripts/qa.sh targeted test_blood_centre_integration.py test_forgot_password_otp.py test_cloudflare_worker_readiness.py`)**: **29/29 passed** (21.53s) — **178/178 total backend tests passed**
- **Frontend QA**: `oxlint` 0 errors (98 files, 37 warnings), `vite build` 283ms ✓, Vercel split-origin build verified (`VITE_API_BASE_URL` & `VITE_APP_URL`), QR compliance 100%
- **Zero-Cost Cloud Readiness**:
  - **TiDB Starter**: Configurable TLS (`DB_SSL_ENABLED`, `DB_SSL_CA`), `pool_recycle=280`, URL normalization (`database.py`, `alembic/env.py`), `d7f3c2a8b104` `ENUM` collation fix, live `alembic upgrade head` **PASSED**
  - **Render Free**: `render.yaml` (`pip install -r requirements.txt`, `alembic upgrade head`, single-worker Uvicorn, `/api/health`), CIDR-aware proxy IP resolution (`rate_limiter.py`), unconditional cold-start scheduler recovery (`main.py`), pytest env leak fixed
  - **Brevo Free API**: `EMAIL_PROVIDER=brevo` HTTPS adapter (`email_service.py`), live OTP template email delivery to verified sender **PASSED**; `EMAIL_PROVIDER=smtp` (Gmail) preserved for localhost
  - **Vercel Hobby**: `frontend/vercel.json` SPA rewrite + `frontend/.env.example` documented
- **Pre-Commit Audit**:
  - `backend/.env`, `backend/.env.cloud`, `frontend/.env`, `.dev.vars`, and `database/backups/` confirmed gitignored (`git check-ignore -v`); zero real credentials/PII/dumps in `git diff`

## Pending (Owner Decision)
- Approve Git commit plan (staging cloud/feature changes cleanly, excluding unrelated local folders unless desired)
- Push to GitHub and deploy Render Free + Vercel Hobby services (requires explicit owner approval)

## Exact Next Action
Approve which files to stage/commit before running `git add` / `git commit` / `git push`.
