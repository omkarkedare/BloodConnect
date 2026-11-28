# BloodConnect — Changelog

All notable changes to BloodConnect are documented in this file.

## [1.5.3] — Phase 10.3: Local Migration & Release Readiness
### Changed
- Refreshed pre-migration restorable backup (`database/backups/blood_donor_db_pre_phase10_refresh.sql`) and applied Alembic migration `c4e8a1b9f012` to local `blood_donor_db` (`12fb7ac5e8b2` → `c4e8a1b9f012`).
- Verified 100% row-count preservation, automatic recovery of verified donor dates (`profile#5` → `2026-10-27` / `known_date`), live read-only API smoke checks, isolated-MySQL browser E2E smoke tests, final regression suites (`131 passed`), frontend lint/build (`0 errors`, `227ms`), and Git secrets/PII audit.

## [1.5.2] — Phase 10.2: Automatic Donation History Synchronization & Final Safety Correction
### Added
- `DonationHistoryStatus.UNCONFIRMED` default state (`requires_history_confirmation`), preventing `NULL` donation dates without verified history from silently qualifying as `first_time`.
- Authoritative verified-history recovery and sync (`get_latest_verified_donation_date`, `reconcile_verified_history_to_profile`, centralized `apply_donor_history_update`) plus SQL backfill in Alembic `c4e8a1b9f012` recovering `last_donation_date` from `MAX(donation_records.donation_date)` for verified donations.
- One-time confirmation endpoint `POST /api/donors/me/confirm-history` (blocked with `HISTORY_ALREADY_ESTABLISHED` once verified/recorded history exists) and inline confirmation UI inside `DonorCooldownCard.jsx`.
- Safe outside-BloodConnect reporting endpoint `POST /api/donors/me/external-donation` and `DonorProfile.jsx` form that updates self-reported cooldown dates without altering or overwriting verified `DonationRecord`s.
- Timeout-based recovery & fallback execution rules (Section 5) and Phase 10.2 history synchronization rules (Section 3) in `AGENTS.md`.
- 4 Phase 10.2 tests in `backend/test_donor_cooldown_safety.py` (17 tests total; 131 tests across all 14 backend suites).

### Fixed
- Made `evaluate_donor_eligibility` strictly read-only during matching/admin scans while keeping explicit profile reconciliation on `GET /api/donors/me`, `/eligibility`, `/readiness`, `POST /api/donors/`, and admin verification, ensuring automatic cooldown expiry cleanly restores matching eligibility.

## [1.5.1] — Phase 10.1: Donor Cooldown Final Verification
### Added
- MySQL InnoDB row-level locking (`lock_donor_for_eligibility_update` via `SELECT ... FOR UPDATE` and clean `REPEATABLE READ` snapshot reset) to serialize concurrent donor responses and requester acceptances.
- Safety-violation actual donation preservation in `POST /api/donations/` (`[SAFETY_VIOLATION_REVIEW_REQUIRED: ...]`), commitment mismatch rejection (`COMMITMENT_MISMATCH`), and admin repeat-cooldown audit tagging in `PUT /api/admin/donations/{id}/verify`.
- Local Git backup tag `backup/pre-phase-10` (`49b935e`) and verified restorable MySQL dump (`database/backups/blood_donor_db_pre_phase10.sql`, gitignored).

### Fixed
- Atomic compare-and-set update on `DonorProfile.cooldown_notified_for_date` in `sync_cooldown_completion_notification` to prevent duplicate notifications during parallel dashboard API requests.
- Auto-withdrawal of competing legacy pending responses when a requester accepts a donor response, preventing deadlocks while preserving single-commitment safety.
- `StatCard.jsx` date value truncation/responsive sizing and `Button.jsx` `isLoading` prop support (eliminating React DOM prop console warning).

## [1.5.0] — Phase 10: Donor Cooldown & Repeat Donation Safety
### Added
- Persistent autonomous development documentation (`AGENTS.md`, `SESSION.md`, `ROADMAP.md`, `CHANGELOG.md`).
- Centralized donor cooldown & safety service (`backend/app/services/donor_eligibility.py`) enforcing Indian whole-blood intervals (90 days male / 120 days female) with zero bypass for emergency requests or administrators.
- New donor history and cooldown tracking fields (`donation_history_status`, `cooldown_notified_for_date`) on `DonorProfile` with Alembic migration `c4e8a1b9f012` and updated `database/schema.sql`.
- `GET /api/donors/eligibility` endpoint and enriched `GET /api/donors/readiness`, `GET /api/admin/donors` (with `cooldown_status` filter), and `GET /api/admin/stats` (`donors_in_cooldown`, `donors_review_required`).
- Non-duplicate in-app cooldown completion notifications synced on donor eligibility/notifications checks, explicitly distinguishing cooldown completion from medical fitness to donate.
- `DonorCooldownCard.jsx` component integrated into `DonorDashboard.jsx`, `DonorProfile.jsx`, and `DonorRequests.jsx`, plus cooldown block banners & response withdrawal in `DonorRequestDetail.jsx` and cooldown KPIs/filters/table badges in `ManageDonors.jsx`.
- Comprehensive Phase 10 regression & security test suite (`backend/test_donor_cooldown_safety.py`, 11 tests).

### Changed
- Enforced centralized cooldown, verification lock, concurrent commitment lock, future-date rejection, and profile anti-tampering across `donors.py`, `donor_profile.py`, `responses.py`, `blood_requests.py`, `donations.py`, `admin.py`, and `notifications.py`.

## [1.4.0] — 2026-10-30
### Added
- Admin settings and account security improvements (`49b935e`), including password change endpoint (`POST /api/auth/change-password`) and security test suite (`test_admin_settings_security.py`).
- Admin successful donations view, operations analytics charts, and advanced reporting (`54d0669`, `b67ebdd`).
- Verified Donor Badges & Achievements system (`ab90e8d`) with `First Lifesaver`, `Bronze Donor`, `Silver Donor`, and `Gold Donor` milestones.

## [1.3.0] — 2026-10-30
### Added
- Phase 8 Donation Appreciation Certificate & Public Verification System (`7394ae0`) with HMAC-SHA256 certificate IDs, SVG QR codes, public anti-enumeration verification, key rotation support, and IP rate limiting.

## [1.2.0] — 2026-10-29
### Added
- Phases 5–7: Smart Emergency Donor Finder, Donor Profile Completion Gate, Requester Multi-Unit Progress Sync, Admin Verification/Rejection Portal, Multilingual Name Validation, and Mandatory Patient Fields (`75af68f`, `ed6980c`).
