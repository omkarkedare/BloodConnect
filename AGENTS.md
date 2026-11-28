# BloodConnect — Agent Rules (`AGENTS.md`)

## 1. Execution Modes (Default: `STANDARD`)
- **`LITE`**: Small/isolated fixes or docs. Read `SESSION.md` + target files only; run targeted tests; update `SESSION.md` only if state changes; concise reply.
- **`STANDARD`** *(Default)*: Feature work, bug fixes, API/UI updates. Read `SESSION.md` first (other docs only if needed); inspect task-relevant files only; reuse `backend/app/services/`; run targeted tests first (full regression if shared/safety-critical); update `SESSION.md` + relevant docs; brief summary.
- **`FULL`**: Major phases, schema migrations, security/safety audits, releases. Execute full verification (14 backend suites, frontend lint/build, isolated MySQL check when DB changes, Git diff security audit, all relevant docs).

## 2. Token & Execution Efficiency
- **Resume**: Read `SESSION.md` first; read `PROJECT_CONTEXT.md`, `ROADMAP.md`, or `git log -n 5 --oneline` only when needed. Resume from `Exact Next Action` without repeating verified work.
- **Scoped Inspection**: Never scan the entire codebase repeatedly. Use targeted `grep`/line-range reads on task-relevant files and dependencies only.
- **Tool & Subagent Discipline**: Avoid unnecessary subagents, browser sessions, and repeated tool calls. Use terminal scripts for deterministic checks/backfills instead of repeated AI reasoning.
- **Error Cap**: Limit automatic repair attempts to **2** per issue; stop and report persistent blockers with exact error logs.
- **Concise Output**: Avoid verbose reasoning, duplicate explanations, and lengthy reports. Maintain a compact `SESSION.md` after meaningful changes; update other docs only when relevant.

## 3. Safety & Approval Boundaries
- **Never** reset the database, drop tables, or delete existing production/development MySQL records.
- **Never** run live MySQL migrations (`alembic upgrade head`), destructive ops, `git push`, or deployment without explicit user approval.
- **Never** expose secrets, password hashes, internal admin audit notes, or personal donor contact details (email, phone, street address, medical conditions) in public endpoints, Smart Finder results, or unaccepted responses.
- **Test Isolation & Admin Safeguards**: Never seed, create, or modify test/smoke/admin accounts in live `blood_donor_db`; run tests strictly in in-memory SQLite (`StaticPool`) or allowlisted temporary MySQL clones (`app/utils/test_db_guard.py`) dropped afterward. `backend/conftest.py` and legacy root `test_*.py` scripts fail closed on non-allowlisted DBs; never hardcode real admin credentials, allow public admin registration, or permit inactive/unverified admin login/API access.
- **Preserve Architecture**: Keep FastAPI + SQLAlchemy 2.x + Pydantic v2 + Alembic + MySQL 8.x/9.x backend and React + Vite + Tailwind CSS + Axios + React Router frontend.

## 4. Domain & Cooldown Rules (Indian Donor Guidelines)
- **Centralized Logic**: Keep shared domain rules in `backend/app/services/`; never duplicate across routers.
- **Cooldowns**: Whole blood **90 days (male)**, **120 days (female)**; **no bypass** for `critical`/`urgent` requests or admins.
- **History & Recovery**: Latest donation date = `max(verified DonationRecord, valid DonorProfile.last_donation_date)`, with verified `DonationRecord`s as the authoritative sync floor. `NULL` dates without verified history default to `unconfirmed` (never silently `first_time`); `first_time` requires explicit confirmation.
- **Blocks & Review**: Block repeat donations during `pending` `DonationRecord`s or active `DonorResponse` commitments; mark `review_required` for `unconfirmed`, `unknown`, or unclear categories (`gender == 'other'`).
- **Anti-Tampering & External Donations**: Reject future dates (`> today`), pre-DOB dates, backdating/clearing recorded or verified dates, and post-history gender swaps. External donations update cooldown safely without altering verified `DonationRecord`s. Distinguish cooldown completion from clinical medical fitness.

## 5. Automation Scripts & Sandbox Fallback
- **Preflight**: `./scripts/preflight.sh` (Git state, backup tags, toolchains, `SESSION.md` summary).
- **Targeted QA**: `./scripts/qa.sh targeted <pytest_file...> [--frontend]` (runs targeted pytest `-q --tb=short`; adds frontend lint/build/QR with `--frontend`).
- **Full QA & Release Validation**: `./scripts/qa.sh full` or `./scripts/release_validate.sh [--with-db]` (preflight + 14-suite backend regression + frontend lint/build/QR + Git diff secret/dump/PII audit; `--with-db` adds read-only MySQL check).
- **Read-Only DB Check**: `./backend/venv/bin/python scripts/db_verify.py` (verifies Alembic head, row counts, and verified-history sync drift without printing PII).
- **Bounded & Sandboxed**: Use finite command timeouts; never busy-poll. Try sandboxed first; only bypass sandbox for the specific local MySQL (`localhost:3306`) or `.git` lock step. Test MySQL migrations/locking in an isolated temp DB cloned from a `--set-gtid-purged=OFF` dump, then drop it.
