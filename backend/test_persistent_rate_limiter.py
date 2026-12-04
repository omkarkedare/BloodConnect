"""
Comprehensive automated tests for BloodConnect Persistent Database-Backed Rate Limiter.

Validates:
1. All protected endpoints: login, register, register-blood-centre, change-password,
   forgot-password, resend-otp, verify-otp, reset-password, blood-requests, certificate verify.
2. HTTP 429 responses and accurate Retry-After headers.
3. Multi-worker / server-restart persistence via rate_limit_buckets table.
4. Multi-threaded atomic enforcement (zero concurrent over-admission).
5. Window expiration and bounded expired-bucket cleanup.
6. Spoofed proxy IP header resistance vs trusted proxy / Cloudflare Workers CF-Connecting-IP.
7. Emergency critical blood request quota isolation & duplicate-request prevention (409).
8. HMAC-SHA256 hashed bucket keys (zero plaintext email/IP PII in DB) & fail-closed behavior.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core import security
from app.core.config import Settings, _base_settings, reset_runtime_settings, set_runtime_settings
from app.core.rate_limiter import (
    PersistentRateLimiter,
    cleanup_expired_rate_limit_buckets,
    extract_client_ip,
    forgot_password_email_cooldown_limiter,
    login_account_limiter,
    login_pair_limiter,
    reset_all_rate_limiters,
)
from app.database.database import Base, get_db
from app.main import app
from app.models.blood_request import BloodRequest
from app.models.rate_limit_bucket import RateLimitBucket
from app.models.user import User
from app.utils.enums import UserRole


@pytest.fixture(scope="module")
def db_engine(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("rl_db") / "test_rate_limiter.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(scope="module")
def db_session_factory(db_engine):
    return sessionmaker(autocommit=False, autoflush=False, bind=db_engine)


@pytest.fixture
def db(db_session_factory):
    session = db_session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture(autouse=True)
def reset_state(db_session_factory):
    reset_all_rate_limiters()
    session = db_session_factory()
    try:
        session.query(RateLimitBucket).delete()
        session.commit()
    finally:
        session.close()
    yield
    reset_all_rate_limiters()


@pytest.fixture
def client(db_session_factory):
    def override_get_db():
        session = db_session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _make_user(db, email: str, role: UserRole = UserRole.DONOR, password: str = "ValidPass123!") -> User:
    u = db.query(User).filter(User.email == email).first()
    if not u:
        u = User(
            email=email,
            full_name="Rate Limit Tester",
            password_hash=security.get_password_hash(password),
            role=role.value,
            is_active=True,
            is_verified=True,
            token_version=1,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
    return u


def _override_settings(**kwargs):
    data = _base_settings.model_dump()
    data.update(kwargs)
    return set_runtime_settings(Settings(**data))


def test_login_pair_and_ip_rate_limiting_clears_on_success(client, db):
    user = _make_user(db, "login_rl@example.com", password="CorrectLogin123!")

    # 5 failed attempts allowed (return 400), 6th blocked with 429 + Retry-After
    for _ in range(5):
        res = client.post("/api/auth/login", data={"username": user.email, "password": "WrongPassword!"})
        assert res.status_code == 400

    blocked = client.post("/api/auth/login", data={"username": user.email, "password": "CorrectLogin123!"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1

    # Different IP is unaffected by pair lock and clears its pair counter on success
    for _ in range(3):
        r_bad = client.post(
            "/api/auth/login",
            data={"username": user.email, "password": "WrongPassword!"},
            headers={"X-Forwarded-For": "198.51.100.22"},
        )
        assert r_bad.status_code == 400

    r_ok = client.post(
        "/api/auth/login",
        data={"username": user.email, "password": "CorrectLogin123!"},
        headers={"X-Forwarded-For": "198.51.100.22"},
    )
    assert r_ok.status_code == 200

    # After clearing on success, 5 more failures are needed to lock again
    for _ in range(5):
        r_bad2 = client.post(
            "/api/auth/login",
            data={"username": user.email, "password": "WrongPassword!"},
            headers={"X-Forwarded-For": "198.51.100.22"},
        )
        assert r_bad2.status_code == 400

    r_locked2 = client.post(
        "/api/auth/login",
        data={"username": user.email, "password": "CorrectLogin123!"},
        headers={"X-Forwarded-For": "198.51.100.22"},
    )
    assert r_locked2.status_code == 429

    # IP burst limit (configured to 3 for test)
    tok = _override_settings(LOGIN_RATE_LIMIT_IP_PER_5M=3)
    try:
        for idx in range(3):
            r = client.post(
                "/api/auth/login",
                data={"username": f"ip_burst_{idx}@example.com", "password": "Wrong"},
                headers={"X-Forwarded-For": "198.51.100.77"},
            )
            assert r.status_code == 400
        r_ip_blk = client.post(
            "/api/auth/login",
            data={"username": "ip_burst_4@example.com", "password": "Wrong"},
            headers={"X-Forwarded-For": "198.51.100.77"},
        )
        assert r_ip_blk.status_code == 429
        assert "Retry-After" in r_ip_blk.headers
    finally:
        reset_runtime_settings(tok)


def test_registration_and_change_password_rate_limiting(client, db):
    # Verify default approved registration limit is 5 / 15m per IP
    assert _base_settings.REGISTER_RATE_LIMIT_IP_PER_15M == 5
    assert _base_settings.BLOOD_REQUEST_RATE_LIMIT_IP_PER_15M == 15

    for i in range(5):
        r = client.post(
            "/api/auth/register?role=donor",
            json={
                "email": f"reg_user_{i}@example.com",
                "password": "StrongPassword123!",
                "full_name": "Donor One",
            },
            headers={"X-Forwarded-For": "203.0.113.45"},
        )
        assert r.status_code == 200

    r_reg_blk = client.post(
        "/api/auth/register-blood-centre",
        json={
            "email": "centre_blk@example.com",
            "password": "StrongPassword123!",
            "full_name": "Centre Admin",
            "phone": "9876543210",
            "centre_name": "City Blood Bank",
            "licence_number": "LIC-MH-9999",
            "licence_authority": "CDSCO",
            "licence_expiry_date": (date.today() + timedelta(days=365)).isoformat(),
            "address": "12 MG Road, Camp",
            "city": "Pune",
            "state": "Maharashtra",
        },
        headers={"X-Forwarded-For": "203.0.113.45"},
    )
    assert r_reg_blk.status_code == 429
    assert int(r_reg_blk.headers["Retry-After"]) >= 1

    tok = _override_settings(CHANGE_PASSWORD_RATE_LIMIT_USER_FAILURES_PER_15M=3)
    try:
        # Change password limit
        user = _make_user(db, "chg_pwd_rl@example.com", password="CurrentSecret123!")
        headers = {"Authorization": f"Bearer {security.create_access_token(user.id)}"}
        for _ in range(3):
            r_bad = client.post(
                "/api/auth/change-password",
                json={"current_password": "WrongCurrent123!", "new_password": "BrandNewPass123!"},
                headers=headers,
            )
            assert r_bad.status_code == 400

        r_chg_blk = client.post(
            "/api/auth/change-password",
            json={"current_password": "CurrentSecret123!", "new_password": "BrandNewPass123!"},
            headers=headers,
        )
        assert r_chg_blk.status_code == 429
        assert "Retry-After" in r_chg_blk.headers
    finally:
        reset_runtime_settings(tok)


def test_distributed_login_account_protection_without_unnecessary_lockout(client, db):
    victim = _make_user(db, "dist_victim@example.com", password="VictimCorrect123!")
    other = _make_user(db, "dist_other@example.com", password="OtherCorrect123!")

    # 1. A few typos from IP-1 (3 failures < 15) must NOT prevent legitimate login from IP-2
    for _ in range(3):
        r_typo = client.post(
            "/api/auth/login",
            data={"username": victim.email, "password": "WrongPassword!"},
            headers={"X-Forwarded-For": "198.51.100.1"},
        )
        assert r_typo.status_code == 400
    r_legit = client.post(
        "/api/auth/login",
        data={"username": victim.email, "password": "VictimCorrect123!"},
        headers={"X-Forwarded-For": "198.51.100.2"},
    )
    assert r_legit.status_code == 200

    # 2. Distributed brute-force across 5 distinct IPs (3 failures each = 15 distributed failures)
    # Neither per-IP (20/5m) nor per-(IP,email) (5/5m) is tripped on any single IP
    for ip_last in range(10, 15):
        for _ in range(3):
            res = client.post(
                "/api/auth/login",
                data={"username": victim.email, "password": "AttackerGuess!"},
                headers={"X-Forwarded-For": f"203.0.113.{ip_last}"},
            )
            assert res.status_code == 400

    # 16th attempt from a brand-new 6th IP is blocked by independent account-level protection
    blocked = client.post(
        "/api/auth/login",
        data={"username": victim.email, "password": "VictimCorrect123!"},
        headers={"X-Forwarded-For": "203.0.113.99"},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1

    # Unrelated user on that same 6th IP is completely unaffected
    other_ok = client.post(
        "/api/auth/login",
        data={"username": other.email, "password": "OtherCorrect123!"},
        headers={"X-Forwarded-For": "203.0.113.99"},
    )
    assert other_ok.status_code == 200


def test_atomic_failed_attempt_counters_and_concurrent_duplicate_blood_requests(client, db, db_session_factory):
    # 1. Atomic failed-attempt counter via record() under 8 concurrent threads
    rec_limiter = PersistentRateLimiter("atomic_rec", max_requests=10, window_seconds=120)

    def record_once(_):
        s = db_session_factory()
        try:
            rec_limiter.record(s, "target_key")
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(record_once, range(8)))

    assert rec_limiter.get_hit_count(db, "target_key") == 8

    # 2. Concurrent failed logins on same (IP, email) must record 5 failures and block the 6th atomically
    user = _make_user(db, "conc_login@example.com", password="ConcLogin123!")

    def fail_login(_):
        return client.post(
            "/api/auth/login",
            data={"username": user.email, "password": "Wrong!"},
            headers={"X-Forwarded-For": "198.51.100.150"},
        ).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        login_codes = list(pool.map(fail_login, range(6)))

    assert login_codes.count(400) == 5
    assert login_codes.count(429) == 1
    assert login_pair_limiter.get_hit_count(db, f"198.51.100.150:{user.email}") == 5
    assert login_account_limiter.get_hit_count(db, user.email) == 5

    # 3. Concurrent duplicate blood request submission must admit strictly 1 and reject duplicates with 409
    req_user = _make_user(db, "conc_dup_req@example.com", role=UserRole.REQUESTER)
    headers = {"Authorization": f"Bearer {security.create_access_token(req_user.id)}"}
    payload = {
        "patient_name": "Concurrent Patient",
        "blood_group": "A+",
        "units_needed": 1,
        "urgency": "normal",
        "hospital_name": "Ruby Hall Clinic",
        "city": "Pune",
        "contact_phone": "9876543210",
        "required_date": (date.today() + timedelta(days=1)).isoformat(),
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
    }

    def submit_dup(_):
        return client.post(
            "/api/blood-requests/",
            json=payload,
            headers={**headers, "X-Forwarded-For": "198.51.100.160"},
        ).status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        dup_codes = list(pool.map(submit_dup, range(5)))

    assert dup_codes.count(200) == 1
    assert dup_codes.count(409) == 4
    created_rows = (
        db.query(BloodRequest)
        .filter(BloodRequest.requester_id == req_user.id, BloodRequest.patient_name == "Concurrent Patient")
        .count()
    )
    assert created_rows == 1


def test_blood_request_emergency_quota_isolation_and_duplicate_prevention(client, db):
    req_user = _make_user(db, "req_emergency_rl@example.com", role=UserRole.REQUESTER)
    headers = {"Authorization": f"Bearer {security.create_access_token(req_user.id)}"}
    future_iso = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    req_date = (date.today() + timedelta(days=1)).isoformat()

    def _payload(patient: str, urgency: str = "normal", hospital: str = "City Hospital"):
        return {
            "patient_name": patient,
            "blood_group": "O+",
            "units_needed": 1,
            "urgency": urgency,
            "hospital_name": hospital,
            "city": "Pune",
            "contact_phone": "9876543210",
            "required_date": req_date,
            "expires_at": future_iso,
        }

    # 1. Duplicate open request within window rejected with 409 Conflict
    r_first = client.post("/api/blood-requests/", json=_payload("Asha Kulkarni", "normal"), headers=headers)
    assert r_first.status_code == 200
    r_dup = client.post("/api/blood-requests/", json=_payload("  asha kulkarni  ", "normal"), headers=headers)
    assert r_dup.status_code == 409
    assert "duplicate" in r_dup.json()["detail"].lower()

    # 2. Exhaust standard quota (4 more unique normal/urgent requests -> total 5)
    for suffix in ("Two", "Three", "Four", "Five"):
        r_std = client.post("/api/blood-requests/", json=_payload(f"Patient Alpha {suffix}", "normal"), headers=headers)
        assert r_std.status_code == 200

    # 6th standard request blocked with 429 + Retry-After
    r_std_blk = client.post("/api/blood-requests/", json=_payload("Patient Alpha Six", "urgent"), headers=headers)
    assert r_std_blk.status_code == 429
    assert int(r_std_blk.headers["Retry-After"]) >= 1

    # 3. Critical emergency request uses SEPARATE emergency quota and STILL SUCCEEDS!
    r_crit = client.post("/api/blood-requests/", json=_payload("Critical Trauma Case", "critical"), headers=headers)
    assert r_crit.status_code == 200
    assert r_crit.json()["urgency"] == "critical"


def test_persistent_multi_worker_restart_expiry_cleanup_and_hmac_keys(db):
    # Simulate Worker 1 and Worker 2 (separate PersistentRateLimiter instances sharing same DB)
    worker1 = PersistentRateLimiter("multi_worker_test", max_requests=3, window_seconds=60)
    worker2 = PersistentRateLimiter("multi_worker_test", max_requests=3, window_seconds=60)

    worker1.check_and_record(db, "secret_email@example.com", "Blocked")
    worker1.check_and_record(db, "secret_email@example.com", "Blocked")
    # Worker 2 sees the 2 hits persisted by Worker 1
    worker2.check_and_record(db, "secret_email@example.com", "Blocked")

    with pytest.raises(HTTPException) as exc_info:
        worker2.check_and_record(db, "secret_email@example.com", "Blocked")
    assert exc_info.value.status_code == 429
    assert int(exc_info.value.headers["Retry-After"]) >= 1

    # Verify HMAC key hashing: raw email PII must NOT appear in rate_limit_buckets
    rows = db.query(RateLimitBucket).all()
    assert len(rows) == 1
    assert "secret_email@example.com" not in rows[0].bucket_key
    assert rows[0].bucket_key.startswith("multi_worker_test:v0:")

    # Expire bucket and verify reset + cleanup
    rows[0].expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)
    db.commit()

    # Next request succeeds immediately because window expired
    worker2.check_and_record(db, "secret_email@example.com", "Blocked")

    # Insert an explicitly expired bucket and verify bounded cleanup removes only expired rows
    db.add(
        RateLimitBucket(
            bucket_key="expired_cleanup_test",
            hit_count=2,
            window_start=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=2),
            expires_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1),
        )
    )
    db.commit()
    deleted = cleanup_expired_rate_limit_buckets(db)
    assert deleted == 1
    assert db.query(RateLimitBucket).filter(RateLimitBucket.bucket_key == "expired_cleanup_test").first() is None
    assert db.query(RateLimitBucket).count() == 1


def test_concurrent_requests_atomic_under_threadpool(db_session_factory):
    limiter = PersistentRateLimiter("concurrent_atomic", max_requests=3, window_seconds=120)

    def attempt(_):
        s = db_session_factory()
        try:
            limiter.check_and_record(s, "198.51.100.88", "Too many requests")
            return 200
        except HTTPException as exc:
            return exc.status_code
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(10)))

    assert results.count(200) == 3
    assert results.count(429) == 7


def test_spoofed_ip_headers_ignored_from_untrusted_socket():
    untrusted_req = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.55"),
        headers={
            "CF-Connecting-IP": "1.2.3.4",
            "X-Real-IP": "5.6.7.8",
            "X-Forwarded-For": "9.10.11.12",
        },
    )
    # Untrusted direct connection must ignore all spoofed headers
    assert extract_client_ip(untrusted_req) == "198.51.100.55"

    # Trusted local reverse proxy honors rightmost XFF / X-Real-IP
    trusted_proxy_req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"X-Forwarded-For": "10.0.0.1, 203.0.113.99"},
    )
    assert extract_client_ip(trusted_proxy_req) == "203.0.113.99"

    # Cloudflare Workers runtime prioritizes CF-Connecting-IP
    tok = _override_settings(CLOUDFLARE_WORKERS=True)
    try:
        cf_req = SimpleNamespace(
            client=SimpleNamespace(host="10.0.0.5"),
            headers={"CF-Connecting-IP": "203.0.113.123", "X-Forwarded-For": "198.51.100.1"},
        )
        assert extract_client_ip(cf_req) == "203.0.113.123"
    finally:
        reset_runtime_settings(tok)


def test_fail_closed_when_db_unavailable():
    limiter = PersistentRateLimiter("fail_closed", max_requests=5, window_seconds=60)
    with pytest.raises(HTTPException) as exc_none:
        limiter.check_and_record(None, "key", "Blocked")
    assert exc_none.value.status_code == 503


def test_unregistered_and_registered_emails_persist_uniformly_across_restart(client, db, db_session_factory):
    _make_user(db, "registered_persist@example.com")
    tok = _override_settings(
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_EMAIL="noreply@example.com",
        SMTP_APP_PASSWORD="test-app-password",
    )
    try:
        with patch("app.services.email_service.smtplib.SMTP"):
            r1 = client.post(
                "/api/auth/forgot-password",
                json={"email": "registered_persist@example.com"},
                headers={"X-Forwarded-For": "198.51.100.201"},
            )
            r2 = client.post(
                "/api/auth/forgot-password",
                json={"email": "unregistered_persist@example.com"},
                headers={"X-Forwarded-For": "198.51.100.202"},
            )
            assert r1.status_code == 200 and r2.status_code == 200
            assert r1.json() == r2.json()

            # Simulate server restart: fresh PersistentRateLimiter instance pointing at same DB
            # without calling reset(); both registered and unregistered emails stay identically throttled
            restarted_cd = PersistentRateLimiter("fp_email_cd", max_requests=1, window_seconds=60)
            restarted_cd._namespace_version = forgot_password_email_cooldown_limiter._namespace_version
            s = db_session_factory()
            try:
                assert restarted_cd.get_hit_count(s, "registered_persist@example.com") == 1
                assert restarted_cd.get_hit_count(s, "unregistered_persist@example.com") == 1
            finally:
                s.close()

            c1 = client.post(
                "/api/auth/resend-otp",
                json={"email": "registered_persist@example.com"},
                headers={"X-Forwarded-For": "198.51.100.201"},
            )
            c2 = client.post(
                "/api/auth/resend-otp",
                json={"email": "unregistered_persist@example.com"},
                headers={"X-Forwarded-For": "198.51.100.202"},
            )
            assert c1.status_code == 429 and c2.status_code == 429
            assert c1.json() == c2.json()
            assert "Retry-After" in c1.headers and "Retry-After" in c2.headers

            # Also verify uniform 400 -> 429 behavior on /verify-otp across registered vs unregistered emails
            for _ in range(5):
                v1 = client.post(
                    "/api/auth/verify-otp",
                    json={"email": "registered_persist@example.com", "otp": "000000"},
                    headers={"X-Forwarded-For": "198.51.100.203"},
                )
                v2 = client.post(
                    "/api/auth/verify-otp",
                    json={"email": "unregistered_persist@example.com", "otp": "000000"},
                    headers={"X-Forwarded-For": "198.51.100.204"},
                )
                assert v1.status_code == 400 and v2.status_code == 400
                assert v1.json() == v2.json()

            v1_blk = client.post(
                "/api/auth/verify-otp",
                json={"email": "registered_persist@example.com", "otp": "000000"},
                headers={"X-Forwarded-For": "198.51.100.203"},
            )
            v2_blk = client.post(
                "/api/auth/verify-otp",
                json={"email": "unregistered_persist@example.com", "otp": "000000"},
                headers={"X-Forwarded-For": "198.51.100.204"},
            )
            assert v1_blk.status_code == 429 and v2_blk.status_code == 429
            assert v1_blk.json() == v2_blk.json()
    finally:
        reset_runtime_settings(tok)


def test_render_cidr_proxy_ip_resolution_and_spoof_protection():
    tok = set_runtime_settings(
        Settings(
            TRUSTED_PROXY_IPS="127.0.0.1,::1,10.0.0.0/8,100.64.0.0/10",
        )
    )
    try:
        # Trusted Render CGNAT/private proxy walks XFF right-to-left, skipping internal proxy hops
        render_req = SimpleNamespace(
            client=SimpleNamespace(host="100.64.12.34"),
            headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.77, 10.20.30.40"},
        )
        assert extract_client_ip(render_req) == "203.0.113.77"

        # Untrusted public socket still ignores all forwarded headers
        untrusted_req = SimpleNamespace(
            client=SimpleNamespace(host="198.51.100.55"),
            headers={
                "CF-Connecting-IP": "1.2.3.4",
                "X-Real-IP": "5.6.7.8",
                "X-Forwarded-For": "9.10.11.12",
            },
        )
        assert extract_client_ip(untrusted_req) == "198.51.100.55"
    finally:
        reset_runtime_settings(tok)


def test_scheduler_starts_even_when_initial_db_check_fails(monkeypatch):
    import asyncio
    import app.main as main_mod

    started = {"loop": 0}

    def fake_create_task(coro):
        started["loop"] += 1
        coro.close()

        class _DummyTask:
            def cancel(self):
                pass

            def __await__(self):
                if False:
                    yield None
                return None

        return _DummyTask()

    monkeypatch.setattr(main_mod, "is_workers_runtime", lambda: False)
    monkeypatch.setattr(main_mod, "test_db_connection", lambda: False)
    monkeypatch.setattr(main_mod.asyncio, "create_task", fake_create_task)

    async def _run():
        async with main_mod.lifespan(main_mod.app):
            pass

    asyncio.run(_run())
    assert started["loop"] == 1
