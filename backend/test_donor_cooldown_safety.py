"""
Comprehensive Phase 10 QA Test Suite: Donor Cooldown & Repeat Donation Safety.
Uses an isolated in-memory SQLite database so live MySQL is never touched.

Covers:
1. 89/90-day male and 119/120-day female Indian donor selection boundaries.
2. No cooldown bypass for critical emergency requests or administrators.
3. First-time donor support and review-required status for unknown history / unclear category ('other').
4. Latest actual donation date resolution across verified & self-reported history (ignoring rejected).
5. Prevention of future dates, backdating/clearing manipulation, and female->male category swap.
6. Repeat donation blocking while DonationRecord awaits verification.
7. Concurrent donation commitment prevention, withdrawal release, and requester acceptance enforcement.
8. Admin verification date synchronization (without regressing newer dates).
9. Non-duplicate cooldown completion notifications & medical fitness disclaimer.
10. Admin donor cooldown status fields and filtering.
"""

import os
import sys
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.core.security import create_access_token, get_password_hash
from app.database.database import Base, get_db
from app.main import app
from app.models.blood_request import BloodRequest
from app.models.donation_record import DonationRecord
from app.models.donor_profile import DonorProfile
from app.models.donor_response import DonorResponse
from app.models.notification import Notification
from app.models.user import User
from app.services.donor_eligibility import (
    COOLDOWN_NOTIFICATION_TITLE,
    evaluate_donor_eligibility,
)
from app.utils.enums import (
    BloodGroup,
    DonationHistoryStatus,
    DonationStatus,
    EligibilityStatus,
    Gender,
    RequestStatus,
    ResponseStatus,
    UrgencyLevel,
    UserRole,
)

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db():
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    def override_get_db():
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    yield session

    session.close()
    transaction.rollback()
    connection.close()
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def client(db):
    return TestClient(app)


def make_user(db, email, role=UserRole.DONOR.value, full_name="Test User", is_active=True):
    u = User(
        email=email,
        password_hash=get_password_hash("Password123!"),
        full_name=full_name,
        phone="9876543210",
        role=role,
        is_active=is_active,
        is_verified=True,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def make_profile(
    db,
    user_id,
    *,
    blood_group=BloodGroup.O_POSITIVE.value,
    gender=Gender.MALE.value,
    city="Pune",
    is_available=True,
    last_donation_date=None,
    donation_history_status=None,
):
    hist = donation_history_status or (
        DonationHistoryStatus.KNOWN_DATE.value
        if last_donation_date is not None
        else DonationHistoryStatus.FIRST_TIME.value
    )
    p = DonorProfile(
        user_id=user_id,
        blood_group=blood_group,
        date_of_birth=date(1995, 4, 15),
        gender=gender,
        weight_kg=64.0,
        address="10 MG Road",
        city=city,
        state="Maharashtra",
        is_available=is_available,
        last_donation_date=last_donation_date,
        donation_history_status=hist,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def make_request(
    db,
    requester_id,
    *,
    blood_group=BloodGroup.O_POSITIVE.value,
    city="Pune",
    urgency=UrgencyLevel.CRITICAL.value,
    status=RequestStatus.OPEN.value,
):
    req = BloodRequest(
        requester_id=requester_id,
        patient_name="Emergency Patient",
        blood_group=blood_group,
        units_needed=1,
        urgency=urgency,
        hospital_name="Sahyadri Hospital",
        city=city,
        contact_phone="9123456789",
        required_date=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        status=status,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return req


def auth(user):
    return {"Authorization": f"Bearer {create_access_token(subject=user.id)}"}


# ─────────────────────────────────────────────────────────────────────────────
# 1. Male 89 / 90-day boundary tests
# ─────────────────────────────────────────────────────────────────────────────
def test_male_89_and_90_day_cooldown_boundaries(client, db):
    today = date.today()
    requester = make_user(db, "req_m@test.com", role=UserRole.REQUESTER.value)
    req = make_request(db, requester.id, urgency=UrgencyLevel.CRITICAL.value)

    d89 = make_user(db, "male_89@test.com")
    make_profile(db, d89.id, gender=Gender.MALE.value, last_donation_date=today - timedelta(days=89))

    d90 = make_user(db, "male_90@test.com")
    make_profile(db, d90.id, gender=Gender.MALE.value, last_donation_date=today - timedelta(days=90))

    # Day 89: blocked
    el89 = client.get("/api/donors/eligibility", headers=auth(d89)).json()
    assert el89["eligibility_status"] == EligibilityStatus.IN_COOLDOWN.value
    assert el89["cooldown_days"] == 90
    assert el89["days_elapsed"] == 89
    assert el89["days_remaining"] == 1
    assert el89["is_eligible"] is False
    assert el89["can_respond"] is False
    assert el89["next_eligible_date"] == (today + timedelta(days=1)).isoformat()

    resp89 = client.post("/api/responses/", json={"request_id": req.id}, headers=auth(d89))
    assert resp89.status_code == 400
    assert "DONATION_COOLDOWN_ACTIVE" in resp89.json()["detail"]

    # Day 90: eligible
    el90 = client.get("/api/donors/eligibility", headers=auth(d90)).json()
    assert el90["eligibility_status"] == EligibilityStatus.ELIGIBLE.value
    assert el90["cooldown_days"] == 90
    assert el90["days_elapsed"] == 90
    assert el90["days_remaining"] == 0
    assert el90["progress_percentage"] == 100
    assert el90["is_eligible"] is True
    assert el90["can_respond"] is True

    # Smart Finder excludes d89 and includes d90 (even for critical emergency)
    matches = client.get(f"/api/blood-requests/{req.id}/matches", headers=auth(requester)).json()
    match_ids = [m["user_id"] for m in matches]
    assert d89.id not in match_ids
    assert d90.id in match_ids

    resp90 = client.post("/api/responses/", json={"request_id": req.id}, headers=auth(d90))
    assert resp90.status_code == 200


# ─────────────────────────────────────────────────────────────────────────────
# 2. Female 119 / 120-day boundary tests
# ─────────────────────────────────────────────────────────────────────────────
def test_female_119_and_120_day_cooldown_boundaries(client, db):
    today = date.today()
    requester = make_user(db, "req_f@test.com", role=UserRole.REQUESTER.value)
    req = make_request(db, requester.id, urgency=UrgencyLevel.CRITICAL.value)

    f119 = make_user(db, "female_119@test.com")
    make_profile(db, f119.id, gender=Gender.FEMALE.value, last_donation_date=today - timedelta(days=119))

    f120 = make_user(db, "female_120@test.com")
    make_profile(db, f120.id, gender=Gender.FEMALE.value, last_donation_date=today - timedelta(days=120))

    # Day 119: blocked (even though > 90 days!)
    el119 = client.get("/api/donors/eligibility", headers=auth(f119)).json()
    assert el119["eligibility_status"] == EligibilityStatus.IN_COOLDOWN.value
    assert el119["cooldown_days"] == 120
    assert el119["days_elapsed"] == 119
    assert el119["days_remaining"] == 1
    assert el119["is_eligible"] is False
    assert el119["can_respond"] is False

    resp119 = client.post("/api/responses/", json={"request_id": req.id}, headers=auth(f119))
    assert resp119.status_code == 400
    assert "DONATION_COOLDOWN_ACTIVE" in resp119.json()["detail"]

    # Day 120: eligible
    el120 = client.get("/api/donors/eligibility", headers=auth(f120)).json()
    assert el120["eligibility_status"] == EligibilityStatus.ELIGIBLE.value
    assert el120["cooldown_days"] == 120
    assert el120["days_elapsed"] == 120
    assert el120["days_remaining"] == 0
    assert el120["progress_percentage"] == 100
    assert el120["is_eligible"] is True
    assert el120["can_respond"] is True

    matches = client.get(f"/api/blood-requests/{req.id}/matches", headers=auth(requester)).json()
    match_ids = [m["user_id"] for m in matches]
    assert f119.id not in match_ids
    assert f120.id in match_ids

    resp120 = client.post("/api/responses/", json={"request_id": req.id}, headers=auth(f120))
    assert resp120.status_code == 200


# ─────────────────────────────────────────────────────────────────────────────
# 3. No cooldown bypass for emergency requests or administrators
# ─────────────────────────────────────────────────────────────────────────────
def test_no_cooldown_bypass_for_emergency_or_admin(client, db):
    today = date.today()
    admin = make_user(db, "admin_nobypass@test.com", role=UserRole.ADMIN.value)
    requester = make_user(db, "req_nobypass@test.com", role=UserRole.REQUESTER.value)
    critical_req = make_request(db, requester.id, urgency=UrgencyLevel.CRITICAL.value)

    d_cool = make_user(db, "d_cool_emer@test.com")
    make_profile(db, d_cool.id, gender=Gender.MALE.value, last_donation_date=today - timedelta(days=30))

    # Even admin querying Smart Finder on a CRITICAL request must NOT see donor on cooldown
    admin_matches = client.get(
        f"/api/blood-requests/{critical_req.id}/matches",
        headers=auth(admin),
    ).json()
    assert d_cool.id not in [m["user_id"] for m in admin_matches]

    # Critical request response still blocked
    resp = client.post("/api/responses/", json={"request_id": critical_req.id}, headers=auth(d_cool))
    assert resp.status_code == 400
    assert "DONATION_COOLDOWN_ACTIVE" in resp.json()["detail"]


# ─────────────────────────────────────────────────────────────────────────────
# 4. First-time donor & review-required status (unknown history / 'other')
# ─────────────────────────────────────────────────────────────────────────────
def test_first_time_donor_and_review_required_statuses(client, db):
    requester = make_user(db, "req_rev@test.com", role=UserRole.REQUESTER.value)
    req = make_request(db, requester.id)

    # First-time donor
    d_first = make_user(db, "first_timer@test.com")
    make_profile(
        db,
        d_first.id,
        gender=Gender.FEMALE.value,
        last_donation_date=None,
        donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
    )
    el_first = client.get("/api/donors/eligibility", headers=auth(d_first)).json()
    assert el_first["eligibility_status"] == EligibilityStatus.ELIGIBLE.value
    assert el_first["is_first_time_donor"] is True
    assert el_first["is_eligible"] is True
    assert el_first["can_respond"] is True
    assert "medical fitness" in el_first["medical_fitness_disclaimer"].lower()

    # Unknown donation history -> review_required
    d_unknown = make_user(db, "unknown_hist@test.com")
    make_profile(
        db,
        d_unknown.id,
        gender=Gender.MALE.value,
        last_donation_date=None,
        donation_history_status=DonationHistoryStatus.UNKNOWN.value,
    )
    el_unk = client.get("/api/donors/eligibility", headers=auth(d_unknown)).json()
    assert el_unk["eligibility_status"] == EligibilityStatus.REVIEW_REQUIRED.value
    assert el_unk["review_required"] is True
    assert el_unk["is_eligible"] is False
    assert el_unk["can_respond"] is False

    r_unk = client.post("/api/responses/", json={"request_id": req.id}, headers=auth(d_unknown))
    assert r_unk.status_code == 400
    assert "REVIEW_REQUIRED" in r_unk.json()["detail"]

    # Unclear eligibility category (gender='other') -> review_required
    d_other = make_user(db, "other_cat@test.com")
    make_profile(
        db,
        d_other.id,
        gender=Gender.OTHER.value,
        last_donation_date=None,
        donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
    )
    el_other = client.get("/api/donors/eligibility", headers=auth(d_other)).json()
    assert el_other["eligibility_status"] == EligibilityStatus.REVIEW_REQUIRED.value
    assert el_other["review_required"] is True
    assert el_other["can_respond"] is False

    r_other = client.post("/api/responses/", json={"request_id": req.id}, headers=auth(d_other))
    assert r_other.status_code == 400
    assert "REVIEW_REQUIRED" in r_other.json()["detail"]

    # Smart Finder includes only d_first
    matches = client.get(f"/api/blood-requests/{req.id}/matches", headers=auth(requester)).json()
    match_ids = [m["user_id"] for m in matches]
    assert d_first.id in match_ids
    assert d_unknown.id not in match_ids
    assert d_other.id not in match_ids


# ─────────────────────────────────────────────────────────────────────────────
# 5. Latest actual date across verified & self-reported history
# ─────────────────────────────────────────────────────────────────────────────
def test_latest_actual_date_from_verified_and_self_reported_history(client, db):
    today = date.today()

    # Case A: Self-reported 150d ago, verified donation 15d ago -> uses 15d ago (in cooldown)
    d1 = make_user(db, "latest_ver@test.com")
    make_profile(db, d1.id, gender=Gender.MALE.value, last_donation_date=today - timedelta(days=150))
    db.add(
        DonationRecord(
            donor_id=d1.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            units_donated=1,
            donation_date=today - timedelta(days=15),
            status=DonationStatus.VERIFIED.value,
        )
    )
    # Also add a REJECTED record 2 days ago (must be ignored!)
    db.add(
        DonationRecord(
            donor_id=d1.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            units_donated=1,
            donation_date=today - timedelta(days=2),
            status=DonationStatus.REJECTED.value,
        )
    )
    db.commit()

    el1 = client.get("/api/donors/eligibility", headers=auth(d1)).json()
    assert el1["eligibility_status"] == EligibilityStatus.IN_COOLDOWN.value
    assert el1["latest_donation_date"] == (today - timedelta(days=15)).isoformat()
    assert el1["latest_donation_source"] == "verified_record"
    assert el1["days_remaining"] == 75

    # Case B: Verified 150d ago, self-reported 10d ago -> uses 10d ago (in cooldown)
    d2 = make_user(db, "latest_self@test.com")
    make_profile(db, d2.id, gender=Gender.MALE.value, last_donation_date=today - timedelta(days=10))
    db.add(
        DonationRecord(
            donor_id=d2.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            units_donated=1,
            donation_date=today - timedelta(days=150),
            status=DonationStatus.VERIFIED.value,
        )
    )
    db.commit()

    el2 = client.get("/api/donors/eligibility", headers=auth(d2)).json()
    assert el2["eligibility_status"] == EligibilityStatus.IN_COOLDOWN.value
    assert el2["latest_donation_date"] == (today - timedelta(days=10)).isoformat()
    assert el2["latest_donation_source"] == "self_reported"
    assert el2["days_remaining"] == 80


# ─────────────────────────────────────────────────────────────────────────────
# 6. Future dates & profile manipulation prevention
# ─────────────────────────────────────────────────────────────────────────────
def test_future_dates_and_profile_manipulation_blocked(client, db):
    today = date.today()
    future_date = (today + timedelta(days=5)).isoformat()

    # Future date on profile creation
    d_new = make_user(db, "future_create@test.com")
    res_future_create = client.post(
        "/api/donors/",
        json={
            "blood_group": "O+",
            "date_of_birth": "1995-01-01",
            "gender": "male",
            "weight_kg": 65,
            "city": "Pune",
            "donation_history_status": "known_date",
            "last_donation_date": future_date,
        },
        headers=auth(d_new),
    )
    assert res_future_create.status_code == 400
    assert "FUTURE_DATE_NOT_ALLOWED" in res_future_create.json()["detail"]

    # Female donor who donated 100 days ago (in 120-day cooldown) tries manipulation
    d_fem = make_user(db, "manip_female@test.com")
    recorded_date = today - timedelta(days=100)
    make_profile(db, d_fem.id, gender=Gender.FEMALE.value, last_donation_date=recorded_date)

    # 1. Try clearing last_donation_date to null
    r_clear = client.put(
        "/api/donors/me",
        json={"last_donation_date": None},
        headers=auth(d_fem),
    )
    assert r_clear.status_code == 400
    assert "DATE_MANIPULATION_BLOCKED" in r_clear.json()["detail"]

    # 2. Try backdating last_donation_date to 200 days ago
    r_backdate = client.put(
        "/api/donors/me",
        json={"last_donation_date": (today - timedelta(days=200)).isoformat()},
        headers=auth(d_fem),
    )
    assert r_backdate.status_code == 400
    assert "DATE_MANIPULATION_BLOCKED" in r_backdate.json()["detail"]

    # 3. Try switching history to first_time
    r_first = client.put(
        "/api/donors/me",
        json={"donation_history_status": "first_time"},
        headers=auth(d_fem),
    )
    assert r_first.status_code == 400
    assert "DATE_MANIPULATION_BLOCKED" in r_first.json()["detail"]

    # 4. Try swapping gender female -> male to shorten 120d cooldown to 90d
    r_gender = client.put(
        "/api/donors/me",
        json={"gender": "male"},
        headers=auth(d_fem),
    )
    assert r_gender.status_code == 400
    assert "ELIGIBILITY_CATEGORY_LOCKED" in r_gender.json()["detail"]

    # 5. Try future date on update
    r_future_upd = client.put(
        "/api/donors/me",
        json={"last_donation_date": future_date},
        headers=auth(d_fem),
    )
    assert r_future_upd.status_code == 400
    assert "FUTURE_DATE_NOT_ALLOWED" in r_future_upd.json()["detail"]

    # 6. Future date on POST /api/donations/
    r_don_future = client.post(
        "/api/donations/",
        json={
            "donor_id": d_fem.id,
            "blood_group": "O+",
            "units_donated": 1,
            "donation_date": future_date,
        },
        headers=auth(d_fem),
    )
    assert r_don_future.status_code == 400
    assert "FUTURE_DATE_NOT_ALLOWED" in r_don_future.json()["detail"]

    # 7. Future actual_donation_date on admin verify
    admin = make_user(db, "admin_fut@test.com", role=UserRole.ADMIN.value)
    pend = DonationRecord(
        donor_id=d_fem.id,
        blood_group=BloodGroup.O_POSITIVE.value,
        units_donated=1,
        donation_date=today,
        status=DonationStatus.PENDING.value,
    )
    db.add(pend)
    db.commit()
    db.refresh(pend)

    r_adm_fut = client.put(
        f"/api/admin/donations/{pend.id}/verify",
        json={"reference_number": "REF-FUT", "actual_donation_date": future_date},
        headers=auth(admin),
    )
    assert r_adm_fut.status_code == 400
    assert "FUTURE_DATE_NOT_ALLOWED" in r_adm_fut.json()["detail"]

    # 8. If corrupted future date exists in DB directly, eligibility forces review_required
    d_corrupt = make_user(db, "corrupt_db@test.com")
    make_profile(db, d_corrupt.id, last_donation_date=today + timedelta(days=3))
    el_corrupt = evaluate_donor_eligibility(d_corrupt, db)
    assert el_corrupt.eligibility_status == EligibilityStatus.REVIEW_REQUIRED.value
    assert el_corrupt.is_eligible is False


# ─────────────────────────────────────────────────────────────────────────────
# 7. Block repeat donations while records await verification
# ─────────────────────────────────────────────────────────────────────────────
def test_pending_verification_blocks_repeat_donations(client, db):
    today = date.today()
    admin = make_user(db, "admin_pend@test.com", role=UserRole.ADMIN.value)
    requester = make_user(db, "req_pend@test.com", role=UserRole.REQUESTER.value)
    req = make_request(db, requester.id)

    donor = make_user(db, "donor_pend_lock@test.com")
    make_profile(db, donor.id, gender=Gender.MALE.value, last_donation_date=today - timedelta(days=150))

    # Pending donation record exists
    pend = DonationRecord(
        donor_id=donor.id,
        blood_group=BloodGroup.O_POSITIVE.value,
        units_donated=1,
        donation_date=today,
        status=DonationStatus.PENDING.value,
    )
    db.add(pend)
    db.commit()
    db.refresh(pend)

    el = client.get("/api/donors/eligibility", headers=auth(donor)).json()
    assert el["eligibility_status"] == EligibilityStatus.PENDING_VERIFICATION.value
    assert el["pending_verification"] is True
    assert el["can_respond"] is False

    # Blocked from responding
    r_resp = client.post("/api/responses/", json={"request_id": req.id}, headers=auth(donor))
    assert r_resp.status_code == 400
    assert "DONATION_VERIFICATION_PENDING" in r_resp.json()["detail"]

    # Actual donation recorded during pending verification is PRESERVED for review & blocks repeat donations
    r_don = client.post(
        "/api/donations/",
        json={
            "donor_id": donor.id,
            "blood_group": "O+",
            "units_donated": 1,
            "donation_date": today.isoformat(),
        },
        headers=auth(donor),
    )
    assert r_don.status_code == 200
    preserved = r_don.json()
    assert preserved["status"] == DonationStatus.PENDING.value
    assert "SAFETY_VIOLATION_REVIEW_REQUIRED" in (preserved["notes"] or "")

    # Still blocked from responding while pending records exist
    r_resp_still = client.post("/api/responses/", json={"request_id": req.id}, headers=auth(donor))
    assert r_resp_still.status_code == 400
    assert "DONATION_VERIFICATION_PENDING" in r_resp_still.json()["detail"]

    # Excluded from Smart Finder
    matches = client.get(f"/api/blood-requests/{req.id}/matches", headers=auth(requester)).json()
    assert donor.id not in [m["user_id"] for m in matches]

    # Once admin rejects both pending records, donor is eligible again (since last verified/self-reported was 150d ago)
    for pid in (pend.id, preserved["id"]):
        r_rej = client.put(
            f"/api/admin/donations/{pid}/reject",
            json={"rejection_reason": "Duplicate unverified submission"},
            headers=auth(admin),
        )
        assert r_rej.status_code == 200

    el_after = client.get("/api/donors/eligibility", headers=auth(donor)).json()
    assert el_after["eligibility_status"] == EligibilityStatus.ELIGIBLE.value
    assert el_after["can_respond"] is True


# ─────────────────────────────────────────────────────────────────────────────
# 7b. Actual donation preservation during cooldown/commitment conflicts
# ─────────────────────────────────────────────────────────────────────────────
def test_safety_violation_donation_preserved_and_commitment_conflicts_audited(client, db):
    today = date.today()
    admin = make_user(db, "admin_sv@test.com", role=UserRole.ADMIN.value)
    requester = make_user(db, "req_sv@test.com", role=UserRole.REQUESTER.value)
    req_accepted = make_request(db, requester.id)
    req_other = make_request(db, requester.id)

    donor = make_user(db, "donor_sv@test.com")
    make_profile(db, donor.id, gender=Gender.MALE.value, last_donation_date=today - timedelta(days=20))

    # Accepted response on req_accepted (without an existing DonationRecord yet)
    resp_acc = DonorResponse(
        request_id=req_accepted.id,
        donor_id=donor.id,
        status=ResponseStatus.ACCEPTED.value,
    )
    db.add(resp_acc)
    db.commit()

    # 1. Linking to a request where donor was NOT accepted is rejected
    r_mismatch = client.post(
        "/api/donations/",
        json={
            "donor_id": donor.id,
            "request_id": req_other.id,
            "blood_group": "O+",
            "units_donated": 1,
            "donation_date": today.isoformat(),
        },
        headers=auth(donor),
    )
    assert r_mismatch.status_code == 400
    assert "COMMITMENT_MISMATCH" in r_mismatch.json()["detail"]

    # 2. Recording voluntary donation while having an accepted commitment + active cooldown
    #    MUST preserve the actual DonationRecord for review and block repeat donations
    r_vol = client.post(
        "/api/donations/",
        json={
            "donor_id": donor.id,
            "blood_group": "O+",
            "units_donated": 1,
            "donation_date": today.isoformat(),
            "hospital_name": "Walk-In Blood Bank",
        },
        headers=auth(donor),
    )
    assert r_vol.status_code == 200
    vol_data = r_vol.json()
    assert vol_data["status"] == DonationStatus.PENDING.value
    assert "SAFETY_VIOLATION_REVIEW_REQUIRED" in vol_data["notes"]
    assert "Conflicting accepted commitment" in vol_data["notes"]
    assert "Cooldown safety violation" in vol_data["notes"]

    # Admin received safety review notification
    adm_notif = (
        db.query(Notification)
        .filter(Notification.user_id == admin.id)
        .order_by(Notification.id.desc())
        .first()
    )
    assert adm_notif is not None
    assert "Safety Violation" in adm_notif.title

    # Repeat donations remain blocked
    el = client.get("/api/donors/eligibility", headers=auth(donor)).json()
    assert el["eligibility_status"] == EligibilityStatus.PENDING_VERIFICATION.value
    assert el["can_respond"] is False

    # Admin verifies the preserved donation -> syncs last_donation_date to today and logs safety audit
    r_ver = client.put(
        f"/api/admin/donations/{vol_data['id']}/verify",
        json={"reference_number": "SV-AUDIT-1", "actual_donation_date": today.isoformat()},
        headers=auth(admin),
    )
    assert r_ver.status_code == 200
    assert "Verified" in r_ver.json()["notes"]

    # After verification, donor is in full 90-day cooldown from today (and blocked from repeat donations)
    el_post = client.get("/api/donors/eligibility", headers=auth(donor)).json()
    assert el_post["in_cooldown"] is True
    assert el_post["active_commitment"] is True
    assert el_post["can_respond"] is False
    assert el_post["latest_donation_date"] == today.isoformat()
    assert el_post["days_remaining"] == 90


def test_finalize_own_accepted_commitment_succeeds_without_conflict(client, db):
    today = date.today()
    requester = make_user(db, "req_own_acc@test.com", role=UserRole.REQUESTER.value)
    req = make_request(db, requester.id)
    donor = make_user(db, "donor_own_acc@test.com")
    make_profile(db, donor.id, gender=Gender.MALE.value, last_donation_date=None)

    resp_acc = DonorResponse(
        request_id=req.id,
        donor_id=donor.id,
        status=ResponseStatus.ACCEPTED.value,
    )
    db.add(resp_acc)
    db.commit()

    r_fin = client.post(
        "/api/donations/",
        json={
            "donor_id": donor.id,
            "request_id": req.id,
            "blood_group": "O+",
            "units_donated": 1,
            "donation_date": today.isoformat(),
            "hospital_name": "Sahyadri Hospital",
        },
        headers=auth(donor),
    )
    assert r_fin.status_code == 200
    data = r_fin.json()
    assert data["status"] == DonationStatus.PENDING.value
    assert data["request_id"] == req.id
    # Step 2b: Clean finalize of own accepted commitment succeeds without conflict
    assert "SAFETY_VIOLATION_REVIEW_REQUIRED" not in (data["notes"] or "")


# ─────────────────────────────────────────────────────────────────────────────
# 12. Phase 10.2 — NULL dates never silently classified as first-time
# ─────────────────────────────────────────────────────────────────────────────
def test_null_donation_date_never_classified_as_first_time_without_confirmation(client, db):
    requester = make_user(db, "req_unconf@test.com", role=UserRole.REQUESTER.value)
    req = make_request(db, requester.id)

    # A) Direct ORM row with NULL last_donation_date and default 'unconfirmed' status
    d_orm = make_user(db, "donor_orm_null@test.com")
    db.add(
        DonorProfile(
            user_id=d_orm.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            date_of_birth=date(1995, 4, 15),
            gender=Gender.MALE.value,
            weight_kg=65.0,
            city="Pune",
            is_available=True,
            last_donation_date=None,
        )
    )
    db.commit()

    el_orm = client.get("/api/donors/eligibility", headers=auth(d_orm)).json()
    assert el_orm["donation_history_status"] == DonationHistoryStatus.UNCONFIRMED.value
    assert el_orm["requires_history_confirmation"] is True
    assert el_orm["is_first_time_donor"] is False
    assert el_orm["is_eligible"] is False
    assert el_orm["can_respond"] is False
    assert el_orm["block_code"] == "HISTORY_CONFIRMATION_REQUIRED"

    # B) API profile creation omitting donation_history_status and last_donation_date
    d_api = make_user(db, "donor_api_null@test.com")
    res_create = client.post(
        "/api/donors/",
        json={
            "blood_group": "O+",
            "date_of_birth": "1995-04-15",
            "gender": "female",
            "weight_kg": 58.0,
            "city": "Pune",
        },
        headers=auth(d_api),
    )
    assert res_create.status_code == 200
    assert res_create.json()["donation_history_status"] == DonationHistoryStatus.UNCONFIRMED.value

    el_api = client.get("/api/donors/eligibility", headers=auth(d_api)).json()
    assert el_api["requires_history_confirmation"] is True
    assert el_api["is_first_time_donor"] is False
    assert el_api["can_respond"] is False

    # Unconfirmed donor blocked from responding and excluded from Smart Finder
    r_block = client.post("/api/responses/", json={"request_id": req.id}, headers=auth(d_api))
    assert r_block.status_code == 400
    assert "HISTORY_CONFIRMATION_REQUIRED" in r_block.json()["detail"]

    matches = client.get(f"/api/blood-requests/{req.id}/matches", headers=auth(requester)).json()
    match_ids = [m["user_id"] for m in matches]
    assert d_orm.id not in match_ids
    assert d_api.id not in match_ids


# ─────────────────────────────────────────────────────────────────────────────
# 13. Phase 10.2 — Authoritative verified history auto-recovers NULL profiles
# ─────────────────────────────────────────────────────────────────────────────
def test_verified_donation_auto_recovers_null_profile_without_confirmation(client, db):
    today = date.today()
    verified_date = today - timedelta(days=30)

    # Case A: Existing DonorProfile has NULL last_donation_date and 'unconfirmed' status,
    #         while DonationRecord has a verified donation (e.g., legacy DB inconsistency).
    d_legacy = make_user(db, "legacy_ver_rec@test.com")
    db.add(
        DonorProfile(
            user_id=d_legacy.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            date_of_birth=date(1996, 1, 1),
            gender=Gender.FEMALE.value,
            weight_kg=60.0,
            city="Pune",
            is_available=True,
            last_donation_date=None,
            donation_history_status=DonationHistoryStatus.UNCONFIRMED.value,
        )
    )
    db.add(
        DonationRecord(
            donor_id=d_legacy.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            units_donated=1,
            donation_date=verified_date,
            hospital_name="MGM Hospital",
            status=DonationStatus.VERIFIED.value,
        )
    )
    db.commit()

    el = client.get("/api/donors/eligibility", headers=auth(d_legacy)).json()
    assert el["has_verified_history"] is True
    assert el["requires_history_confirmation"] is False
    assert el["donation_history_status"] == DonationHistoryStatus.KNOWN_DATE.value
    assert el["latest_donation_date"] == verified_date.isoformat()
    assert el["latest_donation_source"] == "verified_record"
    assert el["eligibility_status"] == EligibilityStatus.IN_COOLDOWN.value
    assert el["days_remaining"] == 90  # 120 - 30 for female

    prof = client.get("/api/donors/me", headers=auth(d_legacy)).json()
    assert prof["last_donation_date"] == verified_date.isoformat()
    assert prof["donation_history_status"] == DonationHistoryStatus.KNOWN_DATE.value

    # Case B: User had verified DonationRecord BEFORE creating DonorProfile
    d_post_prof = make_user(db, "post_prof_ver@test.com")
    db.add(
        DonationRecord(
            donor_id=d_post_prof.id,
            blood_group=BloodGroup.A_POSITIVE.value,
            units_donated=1,
            donation_date=today - timedelta(days=15),
            hospital_name="City Hospital",
            status=DonationStatus.VERIFIED.value,
        )
    )
    db.commit()

    res_new = client.post(
        "/api/donors/",
        json={
            "blood_group": "A+",
            "date_of_birth": "1994-05-05",
            "gender": "male",
            "weight_kg": 70.0,
            "city": "Pune",
        },
        headers=auth(d_post_prof),
    )
    assert res_new.status_code == 200
    assert res_new.json()["last_donation_date"] == (today - timedelta(days=15)).isoformat()
    assert res_new.json()["donation_history_status"] == DonationHistoryStatus.KNOWN_DATE.value


# ─────────────────────────────────────────────────────────────────────────────
# 14. Phase 10.2 — One-time confirmation & external donation protection
# ─────────────────────────────────────────────────────────────────────────────
def test_one_time_confirmation_and_safe_external_donation_reporting(client, db):
    today = date.today()
    d1 = make_user(db, "confirm_first@test.com")
    db.add(
        DonorProfile(
            user_id=d1.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            date_of_birth=date(1995, 1, 1),
            gender=Gender.MALE.value,
            weight_kg=68.0,
            city="Pune",
            is_available=True,
            last_donation_date=None,
            donation_history_status=DonationHistoryStatus.UNCONFIRMED.value,
        )
    )
    db.commit()

    # One-time confirm as first_time -> unlocks eligibility
    r_conf = client.post(
        "/api/donors/me/confirm-history",
        json={"donation_history_status": "first_time"},
        headers=auth(d1),
    )
    assert r_conf.status_code == 200
    assert r_conf.json()["is_first_time_donor"] is True
    assert r_conf.json()["is_eligible"] is True
    assert r_conf.json()["requires_history_confirmation"] is False

    # Later donor donates via BloodConnect and admin verifies -> automatically switches to known_date
    ver_date = today - timedelta(days=100)
    rec = DonationRecord(
        donor_id=d1.id,
        blood_group=BloodGroup.O_POSITIVE.value,
        units_donated=1,
        donation_date=ver_date,
        status=DonationStatus.VERIFIED.value,
    )
    db.add(rec)
    db.commit()

    # Attempting to overwrite verified history via confirm-history is blocked
    r_overwrite = client.post(
        "/api/donors/me/confirm-history",
        json={"donation_history_status": "first_time"},
        headers=auth(d1),
    )
    assert r_overwrite.status_code == 400
    assert "HISTORY_ALREADY_ESTABLISHED" in r_overwrite.json()["detail"]

    # Attempting to report an external donation EARLIER than verified history is blocked
    r_older_ext = client.post(
        "/api/donors/me/external-donation",
        json={"donation_date": (ver_date - timedelta(days=10)).isoformat()},
        headers=auth(d1),
    )
    assert r_older_ext.status_code == 400
    assert "DATE_MANIPULATION_BLOCKED" in r_older_ext.json()["detail"]

    # Reporting a NEWER external donation outside BloodConnect succeeds and triggers cooldown
    # WITHOUT altering or deleting the verified DonationRecord
    ext_date = today - timedelta(days=10)
    r_ext = client.post(
        "/api/donors/me/external-donation",
        json={"donation_date": ext_date.isoformat(), "hospital_name": "Red Cross Camp"},
        headers=auth(d1),
    )
    assert r_ext.status_code == 200
    ext_el = r_ext.json()
    assert ext_el["eligibility_status"] == EligibilityStatus.IN_COOLDOWN.value
    assert ext_el["latest_donation_date"] == ext_date.isoformat()
    assert ext_el["latest_donation_source"] == "self_reported"
    assert ext_el["has_verified_history"] is True
    assert ext_el["verified_donation_date"] == ver_date.isoformat()
    assert ext_el["days_remaining"] == 80

    # Verified DonationRecord remains completely intact
    db.refresh(rec)
    assert rec.donation_date == ver_date
    assert rec.status == DonationStatus.VERIFIED.value


# ─────────────────────────────────────────────────────────────────────────────
# 15. Phase 10.2 — Automatic cooldown expiry restores matching & notification
# ─────────────────────────────────────────────────────────────────────────────
def test_automatic_cooldown_expiry_restores_matching_and_notification(client, db):
    today = date.today()
    requester = make_user(db, "req_auto_exp@test.com", role=UserRole.REQUESTER.value)
    req = make_request(db, requester.id)

    donor = make_user(db, "donor_auto_exp@test.com")
    make_profile(db, donor.id, gender=Gender.MALE.value, last_donation_date=None)

    # Verified donation 89 days ago -> blocked & excluded from Smart Finder
    ver_rec = DonationRecord(
        donor_id=donor.id,
        blood_group=BloodGroup.O_POSITIVE.value,
        units_donated=1,
        donation_date=today - timedelta(days=89),
        status=DonationStatus.VERIFIED.value,
    )
    db.add(ver_rec)
    db.commit()

    matches_d89 = client.get(f"/api/blood-requests/{req.id}/matches", headers=auth(requester)).json()
    assert donor.id not in [m["user_id"] for m in matches_d89]

    # Time passes by 1 day (verified donation is now 90 days ago) — NO manual donor action!
    ver_rec.donation_date = today - timedelta(days=90)
    db.commit()

    # Smart Finder automatically restores donor as eligible
    matches_d90 = client.get(f"/api/blood-requests/{req.id}/matches", headers=auth(requester)).json()
    assert donor.id in [m["user_id"] for m in matches_d90]

    # Eligibility & notification automatically update without duplicates
    el_d90 = client.get("/api/donors/eligibility", headers=auth(donor)).json()
    assert el_d90["eligibility_status"] == EligibilityStatus.ELIGIBLE.value
    assert el_d90["can_respond"] is True
    assert el_d90["cooldown_completed"] is True

    client.get("/api/notifications/", headers=auth(donor))
    assert (
        db.query(Notification)
        .filter(
            Notification.user_id == donor.id,
            Notification.title == COOLDOWN_NOTIFICATION_TITLE,
        )
        .count()
        == 1
    )


# ─────────────────────────────────────────────────────────────────────────────
# 8. Concurrent commitments & requester acceptance enforcement
# ─────────────────────────────────────────────────────────────────────────────
def test_concurrent_commitments_and_requester_acceptance_enforcement(client, db):
    today = date.today()
    requester1 = make_user(db, "req_c1@test.com", role=UserRole.REQUESTER.value)
    requester2 = make_user(db, "req_c2@test.com", role=UserRole.REQUESTER.value)
    req1 = make_request(db, requester1.id)
    req2 = make_request(db, requester2.id)

    donor = make_user(db, "donor_conc@test.com")
    make_profile(db, donor.id, gender=Gender.MALE.value, last_donation_date=None)

    # Donor responds to req1
    r1 = client.post("/api/responses/", json={"request_id": req1.id}, headers=auth(donor))
    assert r1.status_code == 200
    resp1_id = r1.json()["id"]

    # Blocked from responding concurrently to req2
    r2 = client.post("/api/responses/", json={"request_id": req2.id}, headers=auth(donor))
    assert r2.status_code == 400
    assert "ACTIVE_DONATION_COMMITMENT" in r2.json()["detail"]

    # Excluded from Smart Finder while committed
    matches = client.get(f"/api/blood-requests/{req2.id}/matches", headers=auth(requester2)).json()
    assert donor.id not in [m["user_id"] for m in matches]

    # Donor cannot accept their own response
    r_self_acc = client.put(
        f"/api/responses/{resp1_id}",
        json={"status": ResponseStatus.ACCEPTED.value},
        headers=auth(donor),
    )
    assert r_self_acc.status_code == 403

    # Donor withdraws resp1 -> now allowed to respond to req2
    r_withdraw = client.put(
        f"/api/responses/{resp1_id}",
        json={"status": ResponseStatus.WITHDRAWN.value},
        headers=auth(donor),
    )
    assert r_withdraw.status_code == 200

    r2_after = client.post("/api/responses/", json={"request_id": req2.id}, headers=auth(donor))
    assert r2_after.status_code == 200
    resp2_id = r2_after.json()["id"]

    # Suppose donor later receives a verified donation 10 days ago (enters cooldown) before requester2 accepts
    db.add(
        DonationRecord(
            donor_id=donor.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            units_donated=1,
            donation_date=today - timedelta(days=10),
            status=DonationStatus.VERIFIED.value,
        )
    )
    db.commit()

    # Requester2 tries to accept resp2 -> blocked because donor is now in cooldown!
    r_accept_blocked = client.put(
        f"/api/responses/{resp2_id}",
        json={"status": ResponseStatus.ACCEPTED.value},
        headers=auth(requester2),
    )
    assert r_accept_blocked.status_code == 400
    assert "DONATION_COOLDOWN_ACTIVE" in r_accept_blocked.json()["detail"]


# ─────────────────────────────────────────────────────────────────────────────
# 9. Admin verification date synchronization (never regress newer date)
# ─────────────────────────────────────────────────────────────────────────────
def test_admin_verification_synchronizes_latest_donation_date(client, db):
    today = date.today()
    admin = make_user(db, "admin_sync@test.com", role=UserRole.ADMIN.value)
    donor = make_user(db, "donor_sync@test.com")
    newer_date = today - timedelta(days=10)
    older_date = today - timedelta(days=60)
    prof = make_profile(db, donor.id, last_donation_date=newer_date)

    # Backlogged pending record from 60 days ago
    backlogged = DonationRecord(
        donor_id=donor.id,
        blood_group=BloodGroup.O_POSITIVE.value,
        units_donated=1,
        donation_date=older_date,
        status=DonationStatus.PENDING.value,
    )
    db.add(backlogged)
    db.commit()
    db.refresh(backlogged)

    res = client.put(
        f"/api/admin/donations/{backlogged.id}/verify",
        json={"reference_number": "BACKLOG-01", "actual_donation_date": older_date.isoformat()},
        headers=auth(admin),
    )
    assert res.status_code == 200

    db.refresh(prof)
    # Must keep newer_date (10d ago), not overwrite backwards to 60d ago!
    assert prof.last_donation_date == newer_date


# ─────────────────────────────────────────────────────────────────────────────
# 10. Non-duplicate cooldown completion notifications & medical disclaimer
# ─────────────────────────────────────────────────────────────────────────────
def test_non_duplicate_cooldown_completion_notifications(client, db):
    today = date.today()
    donor = make_user(db, "donor_notif_cd@test.com")
    cycle_date = today - timedelta(days=95)
    make_profile(db, donor.id, gender=Gender.MALE.value, last_donation_date=cycle_date)

    # First-time donor should NOT get cooldown completion notification
    first_timer = make_user(db, "first_no_notif@test.com")
    make_profile(db, first_timer.id, gender=Gender.MALE.value, last_donation_date=None)
    client.get("/api/donors/eligibility", headers=auth(first_timer))
    assert (
        db.query(Notification)
        .filter(
            Notification.user_id == first_timer.id,
            Notification.title == COOLDOWN_NOTIFICATION_TITLE,
        )
        .count()
        == 0
    )

    # Repeat donor who completed cooldown gets notified ONCE even across multiple API calls
    client.get("/api/donors/eligibility", headers=auth(donor))
    client.get("/api/donors/readiness", headers=auth(donor))
    client.get("/api/notifications/", headers=auth(donor))
    client.get("/api/notifications/", headers=auth(donor))

    notifs = (
        db.query(Notification)
        .filter(
            Notification.user_id == donor.id,
            Notification.title == COOLDOWN_NOTIFICATION_TITLE,
        )
        .all()
    )
    assert len(notifs) == 1
    assert cycle_date.isoformat() in notifs[0].message
    assert "medical fitness" in notifs[0].message.lower()


# ─────────────────────────────────────────────────────────────────────────────
# 11. Admin cooldown status visibility & filtering
# ─────────────────────────────────────────────────────────────────────────────
def test_admin_donor_cooldown_status_and_filters(client, db):
    today = date.today()
    admin = make_user(db, "admin_cd_filter@test.com", role=UserRole.ADMIN.value)

    d_el = make_user(db, "adm_el@test.com")
    make_profile(db, d_el.id, gender=Gender.MALE.value, last_donation_date=None)

    d_cd = make_user(db, "adm_cd@test.com")
    make_profile(db, d_cd.id, gender=Gender.FEMALE.value, last_donation_date=today - timedelta(days=100))

    d_rev = make_user(db, "adm_rev@test.com")
    make_profile(
        db,
        d_rev.id,
        gender=Gender.MALE.value,
        last_donation_date=None,
        donation_history_status=DonationHistoryStatus.UNKNOWN.value,
    )

    all_donors = client.get("/api/admin/donors", headers=auth(admin)).json()
    by_id = {d["user_id"]: d for d in all_donors}

    assert by_id[d_el.id]["eligibility_status"] == EligibilityStatus.ELIGIBLE.value
    assert by_id[d_el.id]["is_first_time_donor"] is True

    assert by_id[d_cd.id]["eligibility_status"] == EligibilityStatus.IN_COOLDOWN.value
    assert by_id[d_cd.id]["cooldown_days"] == 120
    assert by_id[d_cd.id]["days_remaining"] == 20

    assert by_id[d_rev.id]["eligibility_status"] == EligibilityStatus.REVIEW_REQUIRED.value

    # Filter by cooldown_status
    cd_only = client.get("/api/admin/donors?cooldown_status=in_cooldown", headers=auth(admin)).json()
    cd_ids = [d["user_id"] for d in cd_only]
    assert d_cd.id in cd_ids
    assert d_el.id not in cd_ids
    assert d_rev.id not in cd_ids

    rev_only = client.get("/api/admin/donors?cooldown_status=review_required", headers=auth(admin)).json()
    rev_ids = [d["user_id"] for d in rev_only]
    assert d_rev.id in rev_ids
    assert d_cd.id not in rev_ids

    stats = client.get("/api/admin/stats", headers=auth(admin)).json()
    assert stats["donors_in_cooldown"] >= 1
    assert stats["donors_review_required"] >= 1


# ─────────────────────────────────────────────────────────────────────────────
# 16. Resolved commitment exclusion & multi-blocker cooldown display
# ─────────────────────────────────────────────────────────────────────────────
def test_resolved_commitments_excluded_and_multi_blocker_reasons_exposed(client, db):
    from datetime import datetime, timezone

    today = date.today()
    requester = make_user(db, "req_conflict_audit@test.com", role=UserRole.REQUESTER.value)
    req_fulfilled = make_request(db, requester.id, status=RequestStatus.FULFILLED.value)
    req_legacy = make_request(db, requester.id, status=RequestStatus.OPEN.value)
    req_unresolved = make_request(db, requester.id, status=RequestStatus.OPEN.value)

    # Donor A: accepted on FULFILLED request + legacy pending offer BEFORE verified donation -> NOT active_commitment
    d_resolved = make_user(db, "donor_resolved_commit@test.com")
    ver_date = today - timedelta(days=30)
    make_profile(db, d_resolved.id, gender=Gender.MALE.value, last_donation_date=ver_date)
    db.add(
        DonorResponse(
            request_id=req_fulfilled.id,
            donor_id=d_resolved.id,
            status=ResponseStatus.ACCEPTED.value,
        )
    )
    db.add(
        DonorResponse(
            request_id=req_legacy.id,
            donor_id=d_resolved.id,
            status=ResponseStatus.PENDING.value,
            responded_at=datetime.now(timezone.utc) - timedelta(days=31),
        )
    )
    db.add(
        DonationRecord(
            donor_id=d_resolved.id,
            request_id=req_fulfilled.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            units_donated=1,
            donation_date=ver_date,
            status=DonationStatus.VERIFIED.value,
        )
    )

    # Donor C: accepted on FULFILLED request WITHOUT concluded donation -> MUST stay blocked!
    d_unconcluded = make_user(db, "donor_fulfilled_unconcluded@test.com")
    req_fulfilled_unconcluded = make_request(db, requester.id, status=RequestStatus.FULFILLED.value)
    make_profile(db, d_unconcluded.id, gender=Gender.MALE.value, last_donation_date=None, donation_history_status="first_time")
    db.add(
        DonorResponse(
            request_id=req_fulfilled_unconcluded.id,
            donor_id=d_unconcluded.id,
            status=ResponseStatus.ACCEPTED.value,
        )
    )

    # Donor B: genuine unresolved commitment AFTER verified donation + in cooldown -> both reasons + metrics exposed
    d_multi = make_user(db, "donor_multi_blocker@test.com")
    make_profile(db, d_multi.id, gender=Gender.FEMALE.value, last_donation_date=ver_date)
    db.add(
        DonorResponse(
            request_id=req_unresolved.id,
            donor_id=d_multi.id,
            status=ResponseStatus.PENDING.value,
            responded_at=datetime.now(timezone.utc) - timedelta(days=2),
        )
    )
    db.add(
        DonationRecord(
            donor_id=d_multi.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            units_donated=1,
            donation_date=ver_date,
            status=DonationStatus.VERIFIED.value,
        )
    )
    db.commit()

    el_res = client.get("/api/donors/eligibility", headers=auth(d_resolved)).json()
    assert el_res["eligibility_status"] == EligibilityStatus.IN_COOLDOWN.value
    assert el_res["active_commitment"] is False
    assert el_res["days_remaining"] == 60
    assert el_res["next_eligible_date"] == (ver_date + timedelta(days=90)).isoformat()

    # FULFILLED request without concluded DonationRecord must NOT release accepted commitment
    el_unc = client.get("/api/donors/eligibility", headers=auth(d_unconcluded)).json()
    assert el_unc["eligibility_status"] == EligibilityStatus.ACTIVE_COMMITMENT.value
    assert el_unc["active_commitment"] is True
    assert el_unc["can_respond"] is False

    # Stale legacy pending response cannot be reactivated/accepted on an open request while donor is in cooldown
    r_stale_accept = client.put(
        f"/api/responses/{db.query(DonorResponse).filter(DonorResponse.donor_id == d_resolved.id, DonorResponse.request_id == req_legacy.id).first().id}",
        json={"status": "accepted"},
        headers=auth(requester),
    )
    assert r_stale_accept.status_code == 400
    assert "DONATION_COOLDOWN_ACTIVE" in r_stale_accept.json()["detail"]

    el_multi = client.get("/api/donors/eligibility", headers=auth(d_multi)).json()
    assert el_multi["eligibility_status"] == EligibilityStatus.ACTIVE_COMMITMENT.value
    assert el_multi["active_commitment"] is True
    assert el_multi["in_cooldown"] is True
    assert el_multi["days_remaining"] == 90
    assert el_multi["progress_percentage"] == 25
    assert el_multi["next_eligible_date"] == (ver_date + timedelta(days=120)).isoformat()
    assert len(el_multi["reasons"]) >= 2
    assert any("active donation commitment" in r.lower() for r in el_multi["reasons"])
    assert any("cooldown active" in r.lower() for r in el_multi["reasons"])
