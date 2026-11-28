# BloodConnect - Project Context

## Project Overview
* **Project Name**: BloodConnect
* **Description**: A comprehensive blood donor management and smart emergency matching system.
* **Context**: BCS TY Semester V College Project.
* **Active Branch**: `main`
* **Latest Base Commit**: `49b935e` (with Phases 10–10.3 migrated locally on `blood_donor_db` and release-ready)

---

## Technology Stack
The project leverages a modern, decoupled full-stack architecture:
* **Frontend**: React 19, Vite, Tailwind CSS, Axios, React Router v7, Lucide React
* **Backend**: Python 3.9, FastAPI, Uvicorn, SQLAlchemy 2.x, Pydantic v2, Alembic
* **Database**: MySQL 8.x, PyMySQL
* **Authentication**: Stateless JWT (`python-jose`), Passlib, `bcrypt==4.0.1`
* **Testing**: PyTest, FastAPI TestClient, SQLite in-memory (`poolclass=StaticPool`)

---

## Architecture
The application is structured into clearly separated layers:
* **`frontend/`**: Single Page Application (SPA). Manages UI components, route protection, interactive state, client-side validation, and Axios services.
* **`backend/app/`**:
  * **`routers/`**: Endpoint routing (`auth.py`, `donors.py`, `blood_requests.py`, `responses.py`, `donations.py`, `admin.py`, `notifications.py`, `health.py`).
  * **`models/`**: SQLAlchemy declarative models (`User`, `DonorProfile`, `BloodRequest`, `DonorResponse`, `DonationRecord`, `Notification`).
  * **`schemas/`**: Pydantic v2 schemas enforcing request/response validation contracts.
  * **`services/`**: Business logic engines:
    * `donor_eligibility.py`: Centralized whole-blood cooldown (90d male / 120d female), anti-tampering, commitment/verification locking, and notification synchronization.
    * `donor_profile.py`: Profile completion gating and response readiness validation.
    * `blood_request.py`: Requester-facing display status and donation progress computation.
    * `achievements.py`: Verified donor milestone badge calculation (`First Lifesaver` → `Gold Donor`).
  * **`utils/`**: Shared validators (`validators.py:validate_human_name`), enums (`enums.py`), pagination.
* **`database/`**: Relational database schema definitions and Alembic migrations (`12fb7ac5e8b2` → `c4e8a1b9f012`).

---

## Implemented Features (Phases 1–10)

1. **Authentication & Role-Based Access Control (RBAC)**:
   * Secure registration and login issuing stateless JWT access tokens, password change security, and admin protection.
2. **Smart Emergency Donor Finder**:
   * Medically accurate ABO/Rh compatibility mapping, same-city prioritization, availability filtering, and strict centralized cooldown/eligibility enforcement.
3. **Donor Profile Completion Gate & Readiness**:
   * Validates mandatory fields (blood group, age $\ge$ 18, weight $\ge$ 45kg, gender, city) and readiness via `/api/donors/readiness`.
4. **Requester Real-Time Donation Progress Synchronization**:
   * Multi-unit progress tracking (`OPEN`, `MATCHED`, `PENDING`, `PARTIALLY_VERIFIED`, `VERIFIED`, `REJECTED`) with privacy scrubbing.
5. **Admin Verification, Operations Dashboard & Advanced Reports**:
   * Donation verification with official blood bank reference numbers, rejection tracking, audit trails, analytics charts, and CSV/report views.
6. **Centralized Multilingual Human Name Validation & Mandatory Patient Fields**:
   * Unicode `unicodedata` (`L*`, `M*`) name validation supporting English, Marathi, Hindi, and regional scripts with null safety.
7. **Donation Appreciation Certificates & Public Verification (Phase 8)**:
   * HMAC-SHA256 deterministic certificates, ISO/IEC 18004 SVG QR codes, public anti-enumeration verification, key rotation, and sliding-window IP rate limiting.
8. **Donor Badges & Achievements**:
   * Verified donation milestone badges (`First Lifesaver`, `Bronze Donor`, `Silver Donor`, `Gold Donor`).
9. **Donor Cooldown & Repeat Donation Safety (Phases 10–10.2)**:
   * Indian donor selection whole-blood cooldowns (**90 days male / 120 days female**) with **zero bypass** for critical emergencies or admins.
   * Explicit one-time confirmation (`first_time` vs `unconfirmed` vs `known_date` vs `unknown`) so `NULL` dates without verified history never default silently to first-time eligibility; automatic history recovery and cooldown sync from authoritative verified `DonationRecord`s.
   * Safe reporting for donations made outside BloodConnect (`POST /api/donors/me/external-donation`) without overwriting or altering verified records, plus automatic Smart Finder & eligibility restoration on cooldown expiry.
   * Strict protections against future dates, backdating/clearing donation dates, gender-category swapping, pending-verification repeat donations, and concurrent request commitments (MySQL InnoDB row-level locks).
   * Non-duplicate cooldown completion notifications, explicit medical fitness vs. cooldown distinction, Donor Cooldown Card UI, and Admin cooldown status visibility & filtering.

---

## Known Limitations
* Notifications are delivered via database-backed in-app alerts and polling rather than WebSocket streams or SMS gateways.
* Matching proximity uses city-level matching rather than real-time GPS coordinate calculations.
* Phase 10–10.3 changes remain uncommitted locally awaiting explicit user instruction before `git commit` / `git push`.
