"""Comprehensive Phase 9 Blood Centre Integration (BCI) test suite (isolated SQLite)."""

from datetime import date, datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token, get_password_hash
from app.database.database import Base, get_db
from app.main import app
from app.models.blood_centre import (
    BloodCentre,
    BloodInventoryBatch,
    StockReservation,
)
from app.models.donation_record import DonationRecord
from app.models.donor_profile import DonorProfile
from app.models.notification import Notification
from app.models.user import User
from app.utils.enums import (
    BloodComponent,
    BloodGroup,
    DonationHistoryStatus,
    DonationStatus,
    Gender,
    RequestStatus,
    ReservationStatus,
    ScreeningStatus,
    UrgencyLevel,
    UserRole,
)

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db):
    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def auth(user_id: int) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def make_user(db, email, role=UserRole.DONOR.value, name="Test User", is_verified=True):
    u = User(
        email=email,
        password_hash=get_password_hash("Pass1234!"),
        full_name=name,
        phone="9876543210",
        role=role,
        is_active=True,
        is_verified=is_verified,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def register_and_approve_centre(client, admin, *, email="centre@example.com", licence="LIC-2026-001", city="Pune"):
    reg = client.post(
        "/api/auth/register-blood-centre",
        json={
            "email": email,
            "password": "CentrePass123!",
            "full_name": "Centre Director",
            "phone": "9876500001",
            "centre_name": f"{city} Regional Blood Centre",
            "licence_number": licence,
            "licence_authority": "SBTC Maharashtra",
            "licence_expiry_date": (date.today() + timedelta(days=365)).isoformat(),
            "address": "123 Medical Road",
            "city": city,
            "state": "Maharashtra",
        },
    )
    assert reg.status_code == 201, reg.text
    centre_data = reg.json()
    assert centre_data["status"] == "pending_approval"

    login_blocked = client.post("/api/auth/login", data={"username": email, "password": "CentrePass123!"})
    assert login_blocked.status_code == 403
    assert "BLOOD_CENTRE_NOT_APPROVED" in login_blocked.json()["detail"]

    app_res = client.put(f"/api/admin/blood-centres/{centre_data['id']}/approve", headers=auth(admin.id))
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "approved"

    login = client.post("/api/auth/login", data={"username": email, "password": "CentrePass123!"})
    assert login.status_code == 200
    hdr = {"Authorization": f"Bearer {login.json()['access_token']}"}
    return centre_data, hdr


def test_centre_registration_approval_staff_permissions_and_suspension(client, db):
    admin = make_user(db, "admin_bci@test.com", role=UserRole.ADMIN.value, name="Main Admin")
    centre, hdr = register_and_approve_centre(client, admin)

    # Duplicate licence rejected
    dup = client.post(
        "/api/auth/register-blood-centre",
        json={
            "email": "other@example.com",
            "password": "CentrePass123!",
            "full_name": "Other Director",
            "phone": "9876500009",
            "centre_name": "Dup Centre",
            "licence_number": "LIC-2026-001",
            "licence_authority": "SBTC",
            "licence_expiry_date": (date.today() + timedelta(days=180)).isoformat(),
            "address": "12 Road",
            "city": "Pune",
            "state": "Maharashtra",
        },
    )
    assert dup.status_code == 400

    # Add Inventory Manager (cannot verify donations)
    staff_res = client.post(
        "/api/blood-centres/staff",
        json={
            "email": "inv_mgr@example.com",
            "password": "StaffPass123!",
            "full_name": "Inventory Manager",
            "staff_role": "inventory_manager",
        },
        headers=hdr,
    )
    assert staff_res.status_code == 201
    inv_login = client.post("/api/auth/login", data={"username": "inv_mgr@example.com", "password": "StaffPass123!"})
    inv_hdr = {"Authorization": f"Bearer {inv_login.json()['access_token']}"}

    assert client.get("/api/blood-centres/inventory", headers=inv_hdr).status_code == 200
    assert client.get("/api/blood-centres/donations/pending", headers=inv_hdr).status_code == 403

    # Admin suspension blocks centre access
    susp = client.put(f"/api/admin/blood-centres/{centre['id']}/suspend?reason=Audit+hold", headers=auth(admin.id))
    assert susp.status_code == 200
    assert susp.json()["status"] == "suspended"
    assert client.get("/api/blood-centres/inventory", headers=hdr).status_code == 403


def test_component_inventory_unscreened_exclusion_and_freshness(client, db):
    admin = make_user(db, "admin_inv@test.com", role=UserRole.ADMIN.value)
    _, hdr = register_and_approve_centre(client, admin)
    today = date.today()

    # Unscreened batch: MUST report 0 usable_units
    r_unscr = client.post(
        "/api/blood-centres/inventory",
        json={
            "blood_group": "O+",
            "component": "prbc",
            "units_total": 4,
            "collection_date": (today - timedelta(days=1)).isoformat(),
            "expiry_date": (today + timedelta(days=20)).isoformat(),
            "batch_code": "BATCH-UNSCR-1",
            "screening_status": "unscreened",
        },
        headers=hdr,
    )
    assert r_unscr.status_code == 201
    b_unscr = r_unscr.json()
    assert b_unscr["usable_units"] == 0
    assert b_unscr["status"] == "unscreened"

    # Near-expiry (<= 7 days) & passed batch
    r_near = client.post(
        "/api/blood-centres/inventory",
        json={
            "blood_group": "O+",
            "component": "platelets",
            "units_total": 2,
            "collection_date": (today - timedelta(days=1)).isoformat(),
            "expiry_date": (today + timedelta(days=5)).isoformat(),
            "batch_code": "BATCH-NEAR-1",
            "screening_status": "passed",
        },
        headers=hdr,
    )
    assert r_near.status_code == 201
    assert r_near.json()["usable_units"] == 2
    assert r_near.json()["is_near_expiry"] is True
    assert r_near.json()["is_expired"] is False

    # Expired batch (< today) -> 0 usable_units
    r_exp = client.post(
        "/api/blood-centres/inventory",
        json={
            "blood_group": "A+",
            "component": "ffp",
            "units_total": 3,
            "collection_date": (today - timedelta(days=40)).isoformat(),
            "expiry_date": (today - timedelta(days=1)).isoformat(),
            "batch_code": "BATCH-EXP-1",
            "screening_status": "passed",
        },
        headers=hdr,
    )
    assert r_exp.status_code == 201
    assert r_exp.json()["usable_units"] == 0
    assert r_exp.json()["is_expired"] is True

    dash = client.get("/api/blood-centres/dashboard", headers=hdr).json()
    assert dash["usable_units_total"] == 2
    assert dash["unscreened_units_total"] == 4
    assert dash["near_expiry_batches"] == 1
    assert dash["expired_batches"] == 1

    # Screening unscreened batch as passed unlocks 4 usable units
    scr = client.put(
        f"/api/blood-centres/inventory/{b_unscr['id']}/screen",
        json={"screening_status": "passed"},
        headers=hdr,
    )
    assert scr.status_code == 200
    assert scr.json()["usable_units"] == 4


def test_routing_blood_centre_first_critical_parallel_and_partial_issuance(client, db):
    admin = make_user(db, "admin_route@test.com", role=UserRole.ADMIN.value)
    centre, hdr = register_and_approve_centre(client, admin, city="Pune")
    requester = make_user(db, "req_route@test.com", role=UserRole.REQUESTER.value)
    donor = make_user(db, "donor_route@test.com", role=UserRole.DONOR.value)
    db.add(
        DonorProfile(
            user_id=donor.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            date_of_birth=date(1995, 5, 5),
            gender=Gender.MALE.value,
            weight_kg=70.0,
            city="Pune",
            is_available=True,
            donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
        )
    )
    db.commit()

    today = date.today()
    # Add 2 usable units of O+ whole_blood
    batch_res = client.post(
        "/api/blood-centres/inventory",
        json={
            "blood_group": "O+",
            "component": "whole_blood",
            "units_total": 2,
            "collection_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=30)).isoformat(),
            "batch_code": "BATCH-O-1",
            "screening_status": "passed",
        },
        headers=hdr,
    ).json()

    # 1. URGENT request for 3 units -> Blood Centre First (no immediate donor notification!)
    urg = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Urgent Patient",
            "blood_group": "O+",
            "component": "whole_blood",
            "units_needed": 3,
            "urgency": "urgent",
            "hospital_name": "City Care",
            "city": "Pune",
            "contact_phone": "9876543210",
            "required_date": (today + timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
        headers=auth(requester.id),
    )
    assert urg.status_code == 200, urg.text
    urg_id = urg.json()["id"]
    assert db.query(Notification).filter(Notification.user_id == donor.id).count() == 0

    # 2. CRITICAL request -> Parallel routing (notifies BOTH centre AND eligible donor immediately!)
    crit = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Critical Patient",
            "blood_group": "O+",
            "component": "whole_blood",
            "units_needed": 1,
            "urgency": "critical",
            "hospital_name": "Trauma Unit",
            "city": "Pune",
            "contact_phone": "9876543210",
            "required_date": today.isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat(),
        },
        headers=auth(requester.id),
    )
    assert crit.status_code == 200
    assert db.query(Notification).filter(Notification.user_id == donor.id).count() == 1

    # 3. No auto-reservation on creation; requester views matching centres and explicitly selects one
    assert client.get(f"/api/blood-requests/{urg_id}/reservations", headers=auth(requester.id)).json() == []
    matching = client.get(f"/api/blood-requests/{urg_id}/matching-centres", headers=auth(requester.id))
    assert matching.status_code == 200
    assert len(matching.json()) == 1
    assert matching.json()[0]["centre_id"] == centre["id"]

    sel_res = client.post(
        f"/api/blood-requests/{urg_id}/select-centre",
        json={"centre_id": centre["id"], "units": 3, "notes": "Ward 4"},
        headers=auth(requester.id),
    )
    assert sel_res.status_code == 201, sel_res.text

    # Partial fulfillment: Centre sees patient/requester/contact info and reserves 2 units on URGENT request (needs 3)
    res_list = client.get("/api/blood-centres/reservations", headers=hdr).json()
    urg_res = next(r for r in res_list if r["request_id"] == urg_id)
    assert urg_res["patient_name"] == "Urgent Patient"
    assert urg_res["contact_phone"] == "9876543210"

    r_rsv = client.post(
        f"/api/blood-centres/reservations/{urg_res['id']}/reserve",
        json={"batch_id": batch_res["id"], "units": 2},
        headers=hdr,
    )
    assert r_rsv.status_code == 200
    assert r_rsv.json()["status"] == "reserved"
    assert r_rsv.json()["units_reserved"] == 2
    assert r_rsv.json()["units_issued"] == 0

    r_iss = client.post(
        f"/api/blood-centres/reservations/{urg_res['id']}/issue",
        json={"units": 2},
        headers=hdr,
    )
    assert r_iss.status_code == 200
    assert r_iss.json()["status"] == "partially_issued"
    assert r_iss.json()["units_issued"] == 2
    assert r_iss.json()["units_reserved"] == 0

    # Remaining 1 unit triggers donor_fallback and keeps request IN_PROGRESS
    req_state = client.get(f"/api/blood-requests/{urg_id}", headers=auth(requester.id)).json()
    assert req_state["status"] == RequestStatus.IN_PROGRESS.value


def test_low_stock_appeals_respect_consent_cooldown_and_staff_verification_issues_certificate(client, db):
    admin = make_user(db, "admin_app@test.com", role=UserRole.ADMIN.value)
    centre, hdr = register_and_approve_centre(client, admin, city="Pune")
    today = date.today()

    # Donor 1: eligible & consented -> receives appeal & can book appointment
    d_ok = make_user(db, "donor_ok@test.com")
    db.add(
        DonorProfile(
            user_id=d_ok.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            date_of_birth=date(1994, 1, 1),
            gender=Gender.MALE.value,
            weight_kg=68.0,
            city="Pune",
            is_available=True,
            consent_low_stock_appeals=True,
            donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
        )
    )
    # Donor 2: opted out of appeals -> NOT notified
    d_optout = make_user(db, "donor_optout@test.com")
    db.add(
        DonorProfile(
            user_id=d_optout.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            date_of_birth=date(1994, 1, 1),
            gender=Gender.MALE.value,
            weight_kg=68.0,
            city="Pune",
            is_available=True,
            consent_low_stock_appeals=False,
            donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
        )
    )
    # Donor 3: in 90-day cooldown -> NOT notified & blocked from booking appointment
    d_cool = make_user(db, "donor_cool@test.com")
    db.add(
        DonorProfile(
            user_id=d_cool.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            date_of_birth=date(1994, 1, 1),
            gender=Gender.MALE.value,
            weight_kg=68.0,
            city="Pune",
            is_available=True,
            consent_low_stock_appeals=True,
            last_donation_date=today - timedelta(days=10),
            donation_history_status=DonationHistoryStatus.KNOWN_DATE.value,
        )
    )
    db.commit()

    appeal = client.post(
        "/api/blood-centres/appeals",
        json={"blood_group": "O+", "component": "whole_blood", "units_needed": 5, "message": "Low O+ stock"},
        headers=hdr,
    )
    assert appeal.status_code == 201
    assert appeal.json()["notified_donors"] == 1
    assert db.query(Notification).filter(Notification.user_id == d_ok.id).count() == 1
    assert db.query(Notification).filter(Notification.user_id == d_optout.id).count() == 0
    assert db.query(Notification).filter(Notification.user_id == d_cool.id).count() == 0

    # Cooldown donor blocked from booking appointment
    bad_appt = client.post(
        "/api/blood-centres/appointments",
        json={"centre_id": centre["id"], "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()},
        headers=auth(d_cool.id),
    )
    assert bad_appt.status_code == 400
    assert "DONATION_COOLDOWN_ACTIVE" in bad_appt.json()["detail"]

    # Eligible donor books appointment & has pending donation verified by Blood Centre staff (Phase 9.8)
    ok_appt = client.post(
        "/api/blood-centres/appointments",
        json={
            "centre_id": centre["id"],
            "appeal_id": appeal.json()["id"],
            "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        },
        headers=auth(d_ok.id),
    )
    assert ok_appt.status_code == 201

    pending_rec = DonationRecord(
        donor_id=d_ok.id,
        centre_id=centre["id"],
        blood_group=BloodGroup.O_POSITIVE.value,
        units_donated=1,
        donation_date=today - timedelta(days=1),
        hospital_name=centre["name"],
        status=DonationStatus.PENDING.value,
    )
    db.add(pending_rec)
    db.commit()

    ver = client.put(
        f"/api/blood-centres/donations/{pending_rec.id}/verify",
        json={"blood_bank_reference": "BBC-REF-9001", "units_donated": 1},
        headers=hdr,
    )
    assert ver.status_code == 200
    cert_id = ver.json()["certificate_id"]
    assert cert_id.startswith("BC-CERT-")

    # Existing Certificate + QR verification & Cooldown + Badges work automatically
    cert_res = client.get(f"/api/donations/{pending_rec.id}/certificate", headers=auth(d_ok.id))
    assert cert_res.status_code == 200
    assert cert_res.json()["certificate_id"] == cert_id

    pub_qr = client.get(f"/api/donations/verify/{cert_id}")
    assert pub_qr.status_code == 200
    assert pub_qr.json()["certificate_id"] == cert_id

    el_after = client.get("/api/donors/eligibility", headers=auth(d_ok.id)).json()
    assert el_after["eligibility_status"] == "in_cooldown"
    assert el_after["has_verified_history"] is True
    assert el_after["days_remaining"] == 89

    # Duplicate verification prevented
    dup_ver = client.put(
        f"/api/blood-centres/donations/{pending_rec.id}/verify",
        json={"blood_bank_reference": "BBC-REF-9002", "units_donated": 1},
        headers=hdr,
    )
    assert dup_ver.status_code == 400

    # Donor badge achievement updated automatically
    ach = client.get("/api/donations/achievements", headers=auth(d_ok.id)).json()
    assert ach["total_verified_donations"] >= 1
    assert len(ach["earned_badges"]) >= 1


def test_automatic_timeout_fallback_expiry_cancellation_and_centre_isolation(client, db):
    """
    Acceptance test for:
    - 15m Urgent / 60m Normal automatic fallback via simulated time
    - Concurrent / over-reservation protection, batch freshness (7d vs 8d), and cancellation
    - Cross-centre isolation & suspended-centre JWT blocking
    """
    admin = make_user(db, "admin_acc@test.com", role=UserRole.ADMIN.value)
    c1, hdr1 = register_and_approve_centre(client, admin, email="c1@example.com", licence="LIC-C1", city="Pune")
    c2, hdr2 = register_and_approve_centre(client, admin, email="c2@example.com", licence="LIC-C2", city="Mumbai")
    requester = make_user(db, "req_acc@test.com", role=UserRole.REQUESTER.value)
    donor = make_user(db, "donor_acc@test.com", role=UserRole.DONOR.value)
    db.add(
        DonorProfile(
            user_id=donor.id,
            blood_group=BloodGroup.A_POSITIVE.value,
            date_of_birth=date(1995, 1, 1),
            gender=Gender.MALE.value,
            weight_kg=70.0,
            city="Pune",
            is_available=True,
            donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
        )
    )
    db.commit()

    today = date.today()
    # Freshness boundary: 7d -> is_near_expiry=True; 8d -> is_near_expiry=False
    b7 = client.post(
        "/api/blood-centres/inventory",
        json={
            "blood_group": "A+",
            "component": "whole_blood",
            "units_total": 1,
            "collection_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=7)).isoformat(),
            "batch_code": "FRESH-7D",
            "screening_status": "passed",
        },
        headers=hdr1,
    ).json()
    b8 = client.post(
        "/api/blood-centres/inventory",
        json={
            "blood_group": "A+",
            "component": "whole_blood",
            "units_total": 1,
            "collection_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=8)).isoformat(),
            "batch_code": "FRESH-8D",
            "screening_status": "passed",
        },
        headers=hdr1,
    ).json()
    assert b7["is_near_expiry"] is True
    assert b8["is_near_expiry"] is False

    # Normal request (60m) & Urgent request (15m) routed Blood Centre First
    r_norm = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Normal Fallback",
            "blood_group": "A+",
            "units_needed": 1,
            "urgency": "normal",
            "hospital_name": "Ruby Hall",
            "city": "Pune",
            "contact_phone": "9876543210",
            "required_date": (today + timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
        headers=auth(requester.id),
    ).json()
    r_urg = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Urgent Fallback",
            "blood_group": "A+",
            "units_needed": 1,
            "urgency": "urgent",
            "hospital_name": "Ruby Hall",
            "city": "Pune",
            "contact_phone": "9876543210",
            "required_date": (today + timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
        headers=auth(requester.id),
    ).json()

    # Explicit requester selection for r_urg so a pending_centre reservation exists to test expiry
    assert client.post(
        f"/api/blood-requests/{r_urg['id']}/select-centre",
        json={"centre_id": c1["id"], "units": 1},
        headers=auth(requester.id),
    ).status_code == 201

    # Simulate 16m elapsed for Urgent & 61m elapsed for Normal (no centre action!)
    from app.models.blood_request import BloodRequest
    req_u = db.query(BloodRequest).filter(BloodRequest.id == r_urg["id"]).first()
    req_n = db.query(BloodRequest).filter(BloodRequest.id == r_norm["id"]).first()
    assert req_u.routing_mode == "blood_centre_first"
    assert req_n.routing_mode == "blood_centre_first"
    req_u.centre_fallback_at = datetime.utcnow() - timedelta(minutes=1)
    req_n.centre_fallback_at = datetime.utcnow() - timedelta(minutes=1)
    for sr in db.query(StockReservation).filter(StockReservation.request_id.in_([req_u.id, req_n.id])).all():
        sr.response_deadline_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()

    # Sync triggered via /reservations or /matches expires pending reservation and activates donor_fallback
    u_res_list = client.get(f"/api/blood-requests/{req_u.id}/reservations", headers=auth(requester.id)).json()
    assert u_res_list[0]["status"] == "expired"
    db.refresh(req_u)
    assert req_u.routing_mode == "donor_fallback"

    n_matches = client.get(f"/api/blood-requests/{req_n.id}/matches", headers=auth(requester.id)).json()
    assert donor.id in [m["user_id"] for m in n_matches]
    db.refresh(req_n)
    assert req_n.routing_mode == "donor_fallback"

    # Cross-centre isolation: Centre 2 cannot screen Centre 1's batch or reserve Centre 1's reservation
    assert client.put(f"/api/blood-centres/inventory/{b7['id']}/screen", json={"screening_status": "failed"}, headers=hdr2).status_code == 404
    c1_res = client.get("/api/blood-centres/reservations", headers=hdr1).json()[0]
    assert client.post(f"/api/blood-centres/reservations/{c1_res['id']}/decline", json={"reason": "Hijack"}, headers=hdr2).status_code == 404

    # Over-reservation / insufficient stock rejected cleanly
    r_bad_rsv = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Cancel Test",
            "blood_group": "A+",
            "units_needed": 1,
            "urgency": "normal",
            "hospital_name": "KEM",
            "city": "Pune",
            "contact_phone": "9876543210",
            "required_date": (today + timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
        headers=auth(requester.id),
    ).json()
    assert client.post(
        f"/api/blood-requests/{r_bad_rsv['id']}/select-centre",
        json={"centre_id": c1["id"], "units": 1},
        headers=auth(requester.id),
    ).status_code == 201
    c1_rsv_new = next(r for r in client.get("/api/blood-centres/reservations", headers=hdr1).json() if r["request_id"] == r_bad_rsv["id"])
    assert client.post(f"/api/blood-centres/reservations/{c1_rsv_new['id']}/reserve", json={"batch_id": b7["id"], "units": 5}, headers=hdr1).status_code == 400

    # Requester cancels request -> Centre reservation blocked afterward
    req_c = db.query(BloodRequest).filter(BloodRequest.id == r_bad_rsv["id"]).first()
    req_c.status = RequestStatus.CANCELLED.value
    db.commit()
    assert client.post(f"/api/blood-centres/reservations/{c1_rsv_new['id']}/reserve", json={"batch_id": b7["id"], "units": 1}, headers=hdr1).status_code == 400


def test_blood_centre_registration_mandatory_and_invalid_fields(client, db):
    """
    Verify all existing Blood Centre registration fields are mandatory, whitespace/invalid
    values are rejected with 422, duplicate email/licence return 400, and valid payload
    creates PENDING_APPROVAL.
    """
    valid_payload = {
        "email": "mandatory.centre@example.com",
        "password": "ValidPassword123!",
        "full_name": "Dr. Priya Sharma",
        "phone": "9876543210",
        "centre_name": "Sahyadri Blood Centre",
        "licence_number": "LIC-MAND-001",
        "licence_authority": "SBTC Maharashtra",
        "licence_expiry_date": (date.today() + timedelta(days=365)).isoformat(),
        "address": "45 FC Road, Pune",
        "city": "Pune",
        "state": "Maharashtra",
    }

    # Missing required fields (e.g. licence_authority, licence_expiry_date, state) -> 422
    for field in ("licence_authority", "licence_expiry_date", "state", "full_name", "licence_number"):
        missing = dict(valid_payload)
        missing.pop(field)
        res = client.post("/api/auth/register-blood-centre", json=missing)
        assert res.status_code == 422, f"Expected 422 when missing {field}, got {res.status_code}"

    # Empty / whitespace-only values -> 422
    for field in ("full_name", "password", "phone", "centre_name", "licence_number", "licence_authority", "address", "city", "state"):
        blank = dict(valid_payload, **{field: "   "})
        res = client.post("/api/auth/register-blood-centre", json=blank)
        assert res.status_code == 422, f"Expected 422 for blank {field}, got {res.status_code}"

    # Invalid values: digits in representative name, bad email, short phone, past expiry -> 422
    invalid_cases = [
        {"full_name": "Director 123"},
        {"email": "not-an-email"},
        {"phone": "123"},
        {"password": "123"},
        {"licence_expiry_date": (date.today() - timedelta(days=1)).isoformat()},
    ]
    for patch in invalid_cases:
        res = client.post("/api/auth/register-blood-centre", json=dict(valid_payload, **patch))
        assert res.status_code == 422, f"Expected 422 for {patch}, got {res.status_code}"

    # Valid submission -> 201 PENDING_APPROVAL
    ok = client.post("/api/auth/register-blood-centre", json=valid_payload)
    assert ok.status_code == 201, ok.text
    assert ok.json()["status"] == "pending_approval"

    # Duplicate email -> 400
    dup_email = dict(valid_payload, licence_number="LIC-MAND-002")
    assert client.post("/api/auth/register-blood-centre", json=dup_email).status_code == 400

    # Duplicate licence -> 400
    dup_lic = dict(valid_payload, email="another.centre@example.com")
    assert client.post("/api/auth/register-blood-centre", json=dup_lic).status_code == 400


def test_offline_fallback_scheduler_restart_recovery_and_no_duplicate_notifications(client, db):
    """
    Verify Bug 2 scheduler (`process_due_centre_fallbacks`):
    - Transitions overdue blood_centre_first requests when all users are offline
    - Recovers overdue requests cleanly across restarts (repeated runs)
    - Never creates duplicate REQUEST_CREATED notifications
    """
    from app.models.blood_request import BloodRequest
    from app.services.blood_centre import process_due_centre_fallbacks

    admin = make_user(db, "admin_sched@test.com", role=UserRole.ADMIN.value)
    _, hdr = register_and_approve_centre(client, admin, email="sched.centre@example.com", licence="LIC-SCHED-1", city="Pune")
    requester = make_user(db, "req_sched@test.com", role=UserRole.REQUESTER.value)
    donor = make_user(db, "donor_sched@test.com", role=UserRole.DONOR.value)
    db.add(
        DonorProfile(
            user_id=donor.id,
            blood_group=BloodGroup.O_POSITIVE.value,
            date_of_birth=date(1995, 1, 1),
            gender=Gender.MALE.value,
            weight_kg=70.0,
            city="Pune",
            is_available=True,
            donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
        )
    )
    today = date.today()
    client.post(
        "/api/blood-centres/inventory",
        json={
            "blood_group": "O+",
            "component": "whole_blood",
            "units_total": 2,
            "collection_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=30)).isoformat(),
            "batch_code": "SCHED-O1",
            "screening_status": "passed",
        },
        headers=hdr,
    )
    db.commit()

    req_res = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Offline Fallback Patient",
            "blood_group": "O+",
            "units_needed": 1,
            "urgency": "urgent",
            "hospital_name": "Ruby Hall",
            "city": "Pune",
            "contact_phone": "9876543210",
            "required_date": (today + timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
        headers=auth(requester.id),
    ).json()

    # Before timeout: 0 donor notifications
    assert db.query(Notification).filter(Notification.user_id == donor.id).count() == 0

    # Simulate 16 minutes passing offline
    req_obj = db.query(BloodRequest).filter(BloodRequest.id == req_res["id"]).first()
    req_obj.centre_fallback_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()

    # First scheduler pass (e.g. startup recovery or 60s tick)
    assert process_due_centre_fallbacks(db) == 1
    db.refresh(req_obj)
    assert req_obj.routing_mode == "donor_fallback"
    assert db.query(Notification).filter(Notification.user_id == donor.id).count() == 1

    # Second scheduler pass -> idempotent, zero duplicate notifications
    assert process_due_centre_fallbacks(db) == 0
    assert db.query(Notification).filter(Notification.user_id == donor.id).count() == 1


def test_phase910_donor_discovery_and_centre_certificate_access(client, db):
    admin = make_user(db, "admin_p910@test.com", role=UserRole.ADMIN.value)
    centre, hdr = register_and_approve_centre(
        client, admin, email="p910.centre@example.com", licence="LIC-P910-1", city="Pune"
    )
    donor_ok = make_user(db, "donor_ok_p910@test.com", role=UserRole.DONOR.value, name="Aarav Kulkarni")
    donor_cd = make_user(db, "donor_cd_p910@test.com", role=UserRole.DONOR.value, name="Cooldown Donor")
    today = date.today()
    db.add_all(
        [
            DonorProfile(
                user_id=donor_ok.id,
                blood_group=BloodGroup.O_POSITIVE.value,
                date_of_birth=date(1994, 4, 4),
                gender=Gender.MALE.value,
                weight_kg=68.0,
                city="Pune",
                is_available=True,
                donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
            ),
            DonorProfile(
                user_id=donor_cd.id,
                blood_group=BloodGroup.O_POSITIVE.value,
                date_of_birth=date(1994, 4, 4),
                gender=Gender.MALE.value,
                weight_kg=68.0,
                city="Pune",
                is_available=True,
                donation_history_status=DonationHistoryStatus.KNOWN_DATE.value,
                last_donation_date=today - timedelta(days=15),
            ),
        ]
    )
    db.commit()

    disc = client.get("/api/blood-centres/donors/discover", params={"blood_group": "O+"}, headers=hdr)
    assert disc.status_code == 200, disc.text
    rows = disc.json()
    assert len(rows) == 1
    assert rows[0]["donor_id"] == donor_ok.id
    assert "email" not in rows[0] and "phone" not in rows[0]

    # Log donation for centre and verify by centre staff -> centre staff can fetch certificate & public QR verifies
    d_res = client.post(
        "/api/donations/",
        json={
            "donor_id": donor_ok.id,
            "blood_group": "O+",
            "units_donated": 1,
            "donation_date": today.isoformat(),
            "hospital_name": centre["name"],
        },
        headers=auth(donor_ok.id),
    )
    assert d_res.status_code == 200, d_res.text
    donation_id = d_res.json()["id"]

    v_res = client.put(
        f"/api/blood-centres/donations/{donation_id}/verify",
        json={"blood_bank_reference": "BBC-P910-1", "units_donated": 1},
        headers=hdr,
    )
    assert v_res.status_code == 200, v_res.text
    cert_id = v_res.json()["certificate_id"]

    centre_cert = client.get(f"/api/donations/{donation_id}/certificate", headers=hdr)
    assert centre_cert.status_code == 200, centre_cert.text
    assert centre["name"] in centre_cert.json()["verifier_name"]

    pub_qr = client.get(f"/api/donations/verify/{cert_id}")
    assert pub_qr.status_code == 200, pub_qr.text
    assert pub_qr.json()["is_valid"] is True

    # Phase 9.11: Dashboard real metrics, /requests/matching (200 OK), and /reports?timeframe=30d
    dash_res = client.get("/api/blood-centres/dashboard", headers=hdr)
    assert dash_res.status_code == 200, dash_res.text
    dash_json = dash_res.json()
    assert dash_json["verified_donations_count"] == 1
    assert dash_json["issued_certificates_count"] == 1
    assert "matching_open_requests" in dash_json
    assert "eligible_donors_count" in dash_json

    match_res = client.get("/api/blood-centres/requests/matching", headers=hdr)
    assert match_res.status_code == 200, match_res.text

    rep_res = client.get("/api/blood-centres/reports", params={"timeframe": "30d"}, headers=hdr)
    assert rep_res.status_code == 200, rep_res.text
    rep_json = rep_res.json()
    assert rep_json["verified_donations"] == 1
    assert rep_json["summary"]["certificates_issued"] == 1
    assert "requests_by_urgency" in rep_json
    assert "monthly_activity" in rep_json


def test_separate_confirm_reserve_issue_and_duplicate_click_protection(client, db):
    """
    Verify separated Confirm -> Reserve -> Issue workflow, duplicate-click safety,
    unchanged stock during matching/confirm, and preserved donor workflow.
    """
    admin = make_user(db, email="admin_sep@test.com", role=UserRole.ADMIN)
    requester = make_user(db, email="req_sep@test.com", role=UserRole.REQUESTER)
    donor = make_user(db, email="donor_sep@test.com", role=UserRole.DONOR)
    donor.full_name = "Donor Sep"
    requester.phone = "9000011111"
    donor.phone = "9000022222"
    db.add(
        DonorProfile(
            user_id=donor.id,
            blood_group="O+",
            date_of_birth=date(1995, 5, 10),
            gender="male",
            weight_kg=68.0,
            city="Pune",
            is_available=True,
            donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
        )
    )
    db.commit()

    centre, hdr = register_and_approve_centre(
        client,
        admin,
        email="centre_sep@test.com",
        licence="LIC-SEP-077",
        city="Pune",
    )
    today = date.today()
    batch = client.post(
        "/api/blood-centres/inventory",
        json={
            "blood_group": "O+",
            "component": "whole_blood",
            "units_total": 4,
            "collection_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=20)).isoformat(),
            "batch_code": "SEP-O1",
            "screening_status": "passed",
        },
        headers=hdr,
    ).json()

    # 1. Requester creates request -> automatic matching shows centre, stock unchanged (4 available)
    req_resp = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Separated Flow Patient",
            "blood_group": "O+",
            "units_needed": 2,
            "urgency": "critical",
            "hospital_name": "KEM Hospital",
            "hospital_address": "Rasta Peth, Pune",
            "city": "Pune",
            "contact_phone": "9888877777",
            "required_date": (today + timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
        headers=auth(requester.id),
    )
    assert req_resp.status_code in (200, 201), req_resp.text
    req_id = req_resp.json()["id"]

    # Critical request also notifies eligible donor in parallel (donor workflow preserved)
    donor_notifs = db.query(Notification).filter(Notification.user_id == donor.id).all()
    assert len(donor_notifs) >= 1
    resp_create = client.post(
        "/api/responses/",
        json={"request_id": req_id, "message": "I am on my way"},
        headers=auth(donor.id),
    )
    assert resp_create.status_code in (200, 201), resp_create.text

    # Read-only View Details does not change status or stock
    det = client.get(f"/api/blood-centres/requests/{req_id}", headers=hdr)
    assert det.status_code == 200, det.text
    assert det.json()["centre_usable_stock"] == 4
    assert det.json()["status"] == "open"

    # Matching centres returned without reserving stock
    mc = client.get(f"/api/blood-requests/{req_id}/matching-centres", headers=auth(requester.id)).json()
    assert len(mc) == 1
    assert mc[0]["usable_units"] == 4
    assert mc[0]["email"] == centre["email"]
    inv_now = client.get("/api/blood-centres/inventory", headers=hdr).json()
    assert inv_now[0]["units_available"] == 4
    assert inv_now[0]["units_reserved"] == 0

    # Requester selects centre -> pending_centre
    sel = client.post(
        f"/api/blood-requests/{req_id}/select-centre",
        json={"centre_id": centre["id"], "units": 2},
        headers=auth(requester.id),
    )
    assert sel.status_code == 201, sel.text
    rsv_id = sel.json()["id"]
    assert sel.json()["is_confirmed"] is False

    # 2. Confirm Request -> acknowledges without reserving/deducting stock; duplicate Confirm rejected
    conf1 = client.post(f"/api/blood-centres/reservations/{rsv_id}/confirm", headers=hdr)
    assert conf1.status_code == 200, conf1.text
    assert conf1.json()["is_confirmed"] is True
    assert conf1.json()["status"] == "pending_centre"
    assert conf1.json()["units_reserved"] == 0

    inv_after_confirm = client.get("/api/blood-centres/inventory", headers=hdr).json()
    assert inv_after_confirm[0]["units_available"] == 4
    assert inv_after_confirm[0]["units_reserved"] == 0

    conf_dup = client.post(f"/api/blood-centres/reservations/{rsv_id}/confirm", headers=hdr)
    assert conf_dup.status_code == 400
    assert "ALREADY_CONFIRMED" in conf_dup.json()["detail"]

    # 3. Reserve Blood -> reserves exactly once, never issues; duplicate Reserve rejected
    res1 = client.post(
        f"/api/blood-centres/reservations/{rsv_id}/reserve",
        json={"batch_id": batch["id"], "units": 2},
        headers=hdr,
    )
    assert res1.status_code == 200, res1.text
    assert res1.json()["status"] == "reserved"
    assert res1.json()["units_reserved"] == 2
    assert res1.json()["units_issued"] == 0

    res_dup = client.post(
        f"/api/blood-centres/reservations/{rsv_id}/reserve",
        json={"batch_id": batch["id"], "units": 2},
        headers=hdr,
    )
    assert res_dup.status_code == 400
    assert "ALREADY_RESERVED" in res_dup.json()["detail"]

    inv_after_reserve = client.get("/api/blood-centres/inventory", headers=hdr).json()
    assert inv_after_reserve[0]["units_available"] == 2
    assert inv_after_reserve[0]["units_reserved"] == 2
    assert inv_after_reserve[0]["units_issued"] == 0

    # 4. Partial Issue -> keeps remaining 1 unit reserved, then final Issue -> ISSUED (0 remaining)
    iss_part = client.post(
        f"/api/blood-centres/reservations/{rsv_id}/issue",
        json={"units": 1, "notes": "Partial issue 1"},
        headers=hdr,
    )
    assert iss_part.status_code == 200, iss_part.text
    assert iss_part.json()["status"] == "partially_issued"
    assert iss_part.json()["units_reserved"] == 1
    assert iss_part.json()["units_issued"] == 1

    # Dashboard & Reports count partial reservation with remaining units as active, not completed
    dash_part = client.get("/api/blood-centres/dashboard", headers=hdr).json()
    assert dash_part["active_reservations"] == 1
    assert dash_part["completed_reservations"] == 0
    assert dash_part["partial_issues_count"] == 1

    iss1 = client.post(
        f"/api/blood-centres/reservations/{rsv_id}/issue",
        json={"units": 1, "notes": "Issued to ward 4"},
        headers=hdr,
    )
    assert iss1.status_code == 200, iss1.text
    assert iss1.json()["status"] == "issued"
    assert iss1.json()["units_reserved"] == 0
    assert iss1.json()["units_issued"] == 2
    assert iss1.json()["issued_by_name"] is not None

    dash_done = client.get("/api/blood-centres/dashboard", headers=hdr).json()
    assert dash_done["active_reservations"] == 0
    assert dash_done["completed_reservations"] == 1

    iss_dup = client.post(
        f"/api/blood-centres/reservations/{rsv_id}/issue",
        json={"units": 1},
        headers=hdr,
    )
    assert iss_dup.status_code == 400
    assert "ALREADY_ISSUED" in iss_dup.json()["detail"]

    inv_after_issue = client.get("/api/blood-centres/inventory", headers=hdr).json()
    assert inv_after_issue[0]["units_available"] == 2
    assert inv_after_issue[0]["units_reserved"] == 0
    assert inv_after_issue[0]["units_issued"] == 2

    # 5. Reject Request workflow with mandatory reason + requester notification
    req_rej = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Reject Case Patient",
            "blood_group": "O+",
            "units_needed": 1,
            "urgency": "urgent",
            "hospital_name": "Ruby Hall",
            "city": "Pune",
            "contact_phone": "9777766666",
            "required_date": (today + timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
        headers=auth(requester.id),
    ).json()
    assert client.post(f"/api/blood-centres/requests/{req_rej['id']}/reject", json={"reason": "x"}, headers=hdr).status_code == 422
    rej_ok = client.post(
        f"/api/blood-centres/requests/{req_rej['id']}/reject",
        json={"reason": "Cross-match lab unavailable"},
        headers=hdr,
    )
    assert rej_ok.status_code == 200, rej_ok.text
    assert rej_ok.json()["status"] == "declined"
    req_notifs = db.query(Notification).filter(Notification.user_id == requester.id).all()
    assert any("Cross-match lab unavailable" in n.message for n in req_notifs)


def test_centre_rejection_recalculates_other_centres_and_20m_normal_fallback(client, db):
    """
    Verify:
    - Centre A declines -> request remains OPEN, stock unchanged, Centre A excluded
    - Centre B remains eligible -> requester can see and select Centre B
    - Normal request fallback = 20 minutes from original creation (not premature on decline)
    - Urgent = 15 minutes; Critical = immediate parallel
    - All centres decline -> request remains OPEN, fallback fires only at 20m/15m without duplicate donor notifs
    """
    from app.models.blood_request import BloodRequest
    from app.services.blood_centre import process_due_centre_fallbacks

    admin = make_user(db, email="admin_rej2@test.com", role=UserRole.ADMIN)
    requester = make_user(db, email="req_rej2@test.com", role=UserRole.REQUESTER)
    donor = make_user(db, email="donor_rej2@test.com", role=UserRole.DONOR)
    db.add(
        DonorProfile(
            user_id=donor.id,
            blood_group="O+",
            date_of_birth=date(1994, 4, 15),
            gender="male",
            weight_kg=70.0,
            city="Pune",
            is_available=True,
            donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
        )
    )
    db.commit()

    c_a, hdr_a = register_and_approve_centre(client, admin, email="ca_rej@test.com", licence="LIC-CA-911", city="Pune")
    c_b, hdr_b = register_and_approve_centre(client, admin, email="cb_rej@test.com", licence="LIC-CB-911", city="Pune")
    today = date.today()
    for hdr_x, code in [(hdr_a, "REJ-A1"), (hdr_b, "REJ-B1")]:
        client.post(
            "/api/blood-centres/inventory",
            json={
                "blood_group": "O+",
                "component": "whole_blood",
                "units_total": 3,
                "collection_date": today.isoformat(),
                "expiry_date": (today + timedelta(days=20)).isoformat(),
                "batch_code": code,
                "screening_status": "passed",
            },
            headers=hdr_x,
        )

    # Normal request -> 20m fallback window from creation
    r_norm = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Normal Reject Flow",
            "blood_group": "O+",
            "units_needed": 1,
            "urgency": "normal",
            "hospital_name": "Ruby Hall",
            "city": "Pune",
            "contact_phone": "9800011122",
            "required_date": (today + timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
        headers=auth(requester.id),
    ).json()
    req_obj = db.query(BloodRequest).filter(BloodRequest.id == r_norm["id"]).first()
    assert req_obj.routing_mode == "blood_centre_first"
    delta_mins = round((req_obj.centre_fallback_at - req_obj.created_at).total_seconds() / 60)
    assert delta_mins == 20

    # Urgent -> 15m; Critical -> immediate parallel
    r_urg = client.post(
        "/api/blood-requests/",
        json={
            "patient_name": "Urgent Timing",
            "blood_group": "O+",
            "units_needed": 1,
            "urgency": "urgent",
            "hospital_name": "KEM",
            "city": "Pune",
            "contact_phone": "9800011123",
            "required_date": (today + timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
        headers=auth(requester.id),
    ).json()
    urg_obj = db.query(BloodRequest).filter(BloodRequest.id == r_urg["id"]).first()
    assert round((urg_obj.centre_fallback_at - urg_obj.created_at).total_seconds() / 60) == 15

    # Centre A declines Normal request -> request remains OPEN, stock unchanged, no premature donor fallback
    rej_a = client.post(
        f"/api/blood-centres/requests/{r_norm['id']}/reject",
        json={"reason": "No cross-match staff on shift"},
        headers=hdr_a,
    )
    assert rej_a.status_code == 200, rej_a.text
    db.refresh(req_obj)
    assert req_obj.status == RequestStatus.OPEN.value
    assert req_obj.routing_mode == "blood_centre_first"
    assert db.query(Notification).filter(Notification.user_id == donor.id).count() == 0

    # Matching centres immediately excludes Centre A and still shows Centre B
    mc = client.get(f"/api/blood-requests/{r_norm['id']}/matching-centres", headers=auth(requester.id)).json()
    assert [m["centre_id"] for m in mc] == [c_b["id"]]
    assert mc[0]["email"] == c_b["email"]

    # Centre B also declines -> all centres declined, request STILL remains OPEN, fallback still respects 20m timer
    rej_b = client.post(
        f"/api/blood-centres/requests/{r_norm['id']}/reject",
        json={"reason": "Refrigerator maintenance"},
        headers=hdr_b,
    )
    assert rej_b.status_code == 200, rej_b.text
    db.refresh(req_obj)
    assert req_obj.status == RequestStatus.OPEN.value
    assert req_obj.routing_mode == "blood_centre_first"
    assert client.get(f"/api/blood-requests/{r_norm['id']}/matching-centres", headers=auth(requester.id)).json() == []
    assert db.query(Notification).filter(Notification.user_id == donor.id).count() == 0

    # Before 20 minutes -> scheduler does not trigger fallback; at 20 minutes -> triggers once without duplicate notifs
    req_obj.centre_fallback_at = datetime.utcnow() - timedelta(seconds=5)
    urg_obj.centre_fallback_at = datetime.utcnow() + timedelta(minutes=5)
    db.commit()
    assert process_due_centre_fallbacks(db) == 1
    assert process_due_centre_fallbacks(db) == 0
    db.refresh(req_obj)
    assert req_obj.routing_mode == "donor_fallback"
    assert db.query(Notification).filter(Notification.user_id == donor.id).count() == 1


def test_appointment_accept_complete_donation_badge_and_certificate_lifecycle(client, db):
    """
    Verify:
    - Appointment View Details (read-only) -> Accept (no DonationRecord/cert/cooldown)
    - Complete & Verify Donation -> creates 1 DonationRecord, 90-day cooldown, First Lifesaver badge
    - Duplicate accept & duplicate completion rejected
    - Certificate & public QR verification include actual Blood Centre address and earned badge
    """
    admin = make_user(db, email="admin_apt@test.com", role=UserRole.ADMIN)
    donor = make_user(db, email="donor_apt@test.com", role=UserRole.DONOR)
    donor.full_name = "Aarav Apt"
    db.add(
        DonorProfile(
            user_id=donor.id,
            blood_group="B+",
            date_of_birth=date(1993, 6, 20),
            gender="male",
            weight_kg=72.0,
            city="Pune",
            is_available=True,
            donation_history_status=DonationHistoryStatus.FIRST_TIME.value,
        )
    )
    db.commit()

    centre, hdr = register_and_approve_centre(client, admin, email="apt_centre@test.com", licence="LIC-APT-911", city="Pune")
    sched_at = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat()
    booked = client.post(
        "/api/blood-centres/appointments",
        json={"centre_id": centre["id"], "scheduled_at": sched_at, "notes": "Morning slot"},
        headers=auth(donor.id),
    )
    assert booked.status_code == 201, booked.text
    appt_id = booked.json()["id"]

    # 1. View Details does not change status
    det = client.get(f"/api/blood-centres/appointments/{appt_id}", headers=hdr)
    assert det.status_code == 200, det.text
    assert det.json()["status"] == "scheduled"
    assert det.json()["donor_name"] == "Aarav Apt"

    # 2. Accept -> ACCEPTED, notifies donor, NO DonationRecord / cert / cooldown
    acc = client.post(f"/api/blood-centres/appointments/{appt_id}/accept", headers=hdr)
    assert acc.status_code == 200, acc.text
    assert acc.json()["status"] == "accepted"
    assert acc.json()["donation_record_id"] is None
    assert client.post(f"/api/blood-centres/appointments/{appt_id}/accept", headers=hdr).status_code == 400
    assert client.get("/api/donations/me", headers=auth(donor.id)).json() == []
    elig_before = client.get("/api/donors/eligibility", headers=auth(donor.id)).json()
    assert elig_before["is_eligible"] is True

    # 3. Complete & Verify Donation -> creates 1 verified DonationRecord, updates cooldown + badge, generates cert
    comp = client.post(
        f"/api/blood-centres/appointments/{appt_id}/complete-donation",
        json={"blood_bank_reference": "BBC-APT-01", "units_donated": 1},
        headers=hdr,
    )
    assert comp.status_code == 200, comp.text
    comp_data = comp.json()
    assert comp_data["appointment_status"] == "completed"
    assert comp_data["donation_status"] == "verified"
    cert_id = comp_data["certificate_id"]
    assert cert_id.startswith("BC-CERT-")
    assert len(client.get("/api/donations/me", headers=auth(donor.id)).json()) == 1

    # Duplicate completion blocked
    dup_comp = client.post(
        f"/api/blood-centres/appointments/{appt_id}/complete-donation",
        json={"blood_bank_reference": "BBC-APT-02", "units_donated": 1},
        headers=hdr,
    )
    assert dup_comp.status_code == 400
    assert "ALREADY_COMPLETED" in dup_comp.json()["detail"]

    # Cooldown now active (90 days for male)
    elig_after = client.get("/api/donors/eligibility", headers=auth(donor.id)).json()
    assert elig_after["is_eligible"] is False
    assert elig_after["days_remaining"] >= 89

    # Certificate & QR verification include actual Blood Centre address and earned badge
    cert = client.get(f"/api/donations/{comp_data['donation_id']}/certificate", headers=auth(donor.id))
    assert cert.status_code == 200, cert.text
    cj = cert.json()
    assert cj["centre_name"] == centre["name"]
    assert cj["centre_address"] == centre["address"]
    assert cj["centre_city"] == centre["city"]
    assert cj["earned_badge_name"] == "First Lifesaver"

    qr = client.get(f"/api/donations/verify/{cert_id}")
    assert qr.status_code == 200, qr.text
    qj = qr.json()
    assert qj["is_valid"] is True
    assert qj["centre_name"] == centre["name"]
    assert qj["earned_badge_name"] == "First Lifesaver"
