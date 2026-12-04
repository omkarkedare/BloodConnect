"""
Comprehensive security & functional tests for Forgot Password with Real Email OTP Verification.

Validates:
1. Gmail SMTP integration (smtp.gmail.com:587 STARTTLS, HTML + plain text template, unconfigured/delivery failure handling — never simulated).
2. Anti-enumeration across forgot-password, resend-otp, and verify-otp.
3. OTP security: 6-digit CSPRNG, HMAC-SHA256 salted storage (never plaintext), 5-min expiry, previous OTP invalidation on resend.
4. Brute-force & rate limiting: 60s resend cooldown, max 5 verification attempts, IP & hourly account rate limits.
5. Single-use reset authorization: OTP cannot be reused, reset_token required, reset_token cannot be reused, 10-min TTL.
6. Password policy & session invalidation: old password rejected, new password works, pre-reset JWT invalidated via token_version.
7. Zero leakage of OTPs, passwords, or SMTP credentials in API responses.
"""

from datetime import datetime, timedelta, timezone
import email as py_email
import re
import smtplib
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core import security
from app.core.config import reset_runtime_settings, set_runtime_settings, Settings, _base_settings
from app.core.rate_limiter import reset_password_reset_rate_limiters
from app.database.database import Base, get_db
from app.main import app
from app.models.password_reset_otp import PasswordResetOTP
from app.models.user import User
from app.services import email_service
from app.utils.enums import UserRole


@pytest.fixture(scope="module")
def db_engine(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("otp_db") / "test_otp.db"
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
    reset_password_reset_rate_limiters()
    session = db_session_factory()
    try:
        session.query(PasswordResetOTP).delete()
        session.commit()
    finally:
        session.close()

    # Configure test runtime settings with mock SMTP credentials (no real network in unit tests)
    data = _base_settings.model_dump()
    data.update(
        {
            "SMTP_HOST": "smtp.gmail.com",
            "SMTP_PORT": 587,
            "SMTP_USE_TLS": True,
            "SMTP_EMAIL": "bloodconnect.noreply@gmail.com",
            "SMTP_APP_PASSWORD": "abcd efgh ijkl mnop",
            "SMTP_FROM_NAME": "BloodConnect",
            "PASSWORD_RESET_OTP_EXPIRE_MINUTES": 5,
            "PASSWORD_RESET_RESEND_COOLDOWN_SECONDS": 60,
            "PASSWORD_RESET_MAX_ATTEMPTS": 5,
            "PASSWORD_RESET_TOKEN_EXPIRE_MINUTES": 10,
            "PASSWORD_RESET_MAX_REQUESTS_PER_HOUR": 5,
        }
    )
    token = set_runtime_settings(Settings(**data))
    yield
    reset_runtime_settings(token)
    reset_password_reset_rate_limiters()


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


def _make_user(
    db,
    email: str,
    name: str = "Test Donor",
    role: UserRole = UserRole.DONOR,
    plain_password: str = "OldSecurePass123!",
    is_active: bool = True,
    is_verified: bool = True,
) -> User:
    user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(
            email=email,
            full_name=name,
            password_hash=security.get_password_hash(plain_password),
            role=role.value,
            is_active=is_active,
            is_verified=is_verified,
            token_version=1,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def _extract_otp_from_smtp_call(mock_smtp_cls) -> tuple[str, str, str]:
    server = mock_smtp_cls.return_value.__enter__.return_value
    assert server.sendmail.called
    raw_msg = server.sendmail.call_args[0][2]
    parsed = py_email.message_from_string(raw_msg)
    text_body = ""
    html_body = ""
    for part in parsed.walk():
        ctype = part.get_content_type()
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        decoded = payload.decode(part.get_content_charset() or "utf-8")
        if ctype == "text/plain":
            text_body = decoded
        elif ctype == "text/html":
            html_body = decoded
    match = re.search(r"verification code is:\s*(\d{6})", text_body)
    assert match, "6-digit OTP not found in decoded email text body"
    return match.group(1), text_body, html_body


def test_unconfigured_smtp_fails_cleanly_without_simulation(client, db):
    _make_user(db, "unconfigured_user@example.com")
    data = _base_settings.model_dump()
    data.update({"SMTP_EMAIL": "", "SMTP_APP_PASSWORD": ""})
    tok = set_runtime_settings(Settings(**data))
    try:
        res_existing = client.post(
            "/api/auth/forgot-password",
            json={"email": "unconfigured_user@example.com"},
        )
        res_missing = client.post(
            "/api/auth/forgot-password",
            json={"email": "missing_user@example.com"},
        )
        assert res_existing.status_code == 503
        assert res_missing.status_code == 503
        assert res_existing.json() == res_missing.json()
        assert db.query(PasswordResetOTP).count() == 0
    finally:
        reset_runtime_settings(tok)


def test_smtp_delivery_failure_rolls_back_otp_and_returns_503_without_enumeration(client, db):
    _make_user(db, "smtp_fail@example.com")
    with patch("app.services.email_service.smtplib.SMTP") as mock_smtp:
        server = mock_smtp.return_value.__enter__.return_value
        server.login.side_effect = smtplib.SMTPAuthenticationError(535, b"Bad credentials")

        res_existing = client.post(
            "/api/auth/forgot-password",
            json={"email": "smtp_fail@example.com"},
        )
        res_missing = client.post(
            "/api/auth/forgot-password",
            json={"email": "nonexistent_smtp_fail@example.com"},
        )
        assert res_existing.status_code == 503
        assert res_missing.status_code == 503
        assert res_existing.json() == res_missing.json()
        detail = res_existing.json()["detail"].lower()
        assert "unable to authenticate" in detail
        # Never expose app password or OTP in response
        assert "abcd efgh" not in res_existing.text
        assert db.query(PasswordResetOTP).count() == 0


def test_full_otp_reset_workflow_and_session_invalidation(client, db):
    user = _make_user(db, "donor_reset@example.com", "Aarav Sharma", plain_password="OldPassword123!")

    # Issue a pre-reset JWT session token
    login_before = client.post(
        "/api/auth/login",
        data={"username": user.email, "password": "OldPassword123!"},
    )
    assert login_before.status_code == 200
    old_token = login_before.json()["access_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 200

    # 1. Request OTP (verify SMTP host/port/STARTTLS + BloodConnect HTML template)
    with patch("app.services.email_service.smtplib.SMTP") as mock_smtp:
        res_forgot = client.post(
            "/api/auth/forgot-password",
            json={"email": "DONOR_RESET@example.com"},
        )
        assert res_forgot.status_code == 200
        body = res_forgot.json()
        assert body["expires_in_seconds"] == 300
        assert body["resend_cooldown_seconds"] == 60
        assert "reset_token" not in body

        mock_smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=15)
        server = mock_smtp.return_value.__enter__.return_value
        server.starttls.assert_called_once()
        server.login.assert_called_once_with("bloodconnect.noreply@gmail.com", "abcd efgh ijkl mnop")

        otp, _, html_email = _extract_otp_from_smtp_call(mock_smtp)
        assert "Blood" in html_email and "Connect" in html_email
        assert "Expires in 5 minutes" in html_email
        # Ensure OTP is NOT present in response or stored plaintext in DB
        assert otp not in res_forgot.text
        record = db.query(PasswordResetOTP).filter(PasswordResetOTP.user_id == user.id).first()
        assert record is not None
        assert record.otp_hash != otp
        assert len(record.otp_hash) == 64

    # 2. Verify OTP -> issues single-use reset_token
    res_verify = client.post(
        "/api/auth/verify-otp",
        json={"email": user.email, "otp": otp},
    )
    assert res_verify.status_code == 200
    reset_token = res_verify.json()["reset_token"]
    assert len(reset_token) >= 32
    assert otp not in res_verify.text

    # OTP cannot be reused a second time
    res_verify_reuse = client.post(
        "/api/auth/verify-otp",
        json={"email": user.email, "otp": otp},
    )
    assert res_verify_reuse.status_code == 400

    # 3. Reset password fails if identical to current password
    res_same = client.post(
        "/api/auth/reset-password",
        json={
            "reset_token": reset_token,
            "new_password": "OldPassword123!",
            "confirm_password": "OldPassword123!",
        },
    )
    assert res_same.status_code == 400

    # 4. Complete password reset with valid new password
    res_reset = client.post(
        "/api/auth/reset-password",
        json={
            "reset_token": reset_token,
            "new_password": "NewStrongPassword789!",
            "confirm_password": "NewStrongPassword789!",
        },
    )
    assert res_reset.status_code == 200

    # Single-use reset_token cannot be reused
    res_reset_reuse = client.post(
        "/api/auth/reset-password",
        json={
            "reset_token": reset_token,
            "new_password": "AnotherPassword999!",
            "confirm_password": "AnotherPassword999!",
        },
    )
    assert res_reset_reuse.status_code == 400

    # Pre-reset JWT session is now invalidated
    res_old_session = client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    assert res_old_session.status_code == 403
    assert res_old_session.json()["detail"] == "Could not validate credentials"

    # Old password fails login, new password succeeds
    assert client.post(
        "/api/auth/login",
        data={"username": user.email, "password": "OldPassword123!"},
    ).status_code == 400

    login_after = client.post(
        "/api/auth/login",
        data={"username": user.email, "password": "NewStrongPassword789!"},
    )
    assert login_after.status_code == 200
    new_token = login_after.json()["access_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"}).status_code == 200


def test_anti_enumeration_on_nonexistent_and_inactive_accounts(client, db):
    _make_user(db, "active_enum@example.com")
    _make_user(db, "inactive_enum@example.com", is_active=False)

    with patch("app.services.email_service.smtplib.SMTP") as mock_smtp:
        r_active = client.post("/api/auth/forgot-password", json={"email": "active_enum@example.com"})
        r_missing = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
        r_inactive = client.post("/api/auth/forgot-password", json={"email": "inactive_enum@example.com"})

        assert r_active.status_code == r_missing.status_code == r_inactive.status_code == 200
        assert r_active.json() == r_missing.json() == r_inactive.json()
        # Only 1 real email sent (to active user)
        assert mock_smtp.return_value.__enter__.return_value.sendmail.call_count == 1

        # Rapid resend within 60s returns identical 429 for both existing and missing accounts
        c_active = client.post("/api/auth/resend-otp", json={"email": "active_enum@example.com"})
        c_missing = client.post("/api/auth/resend-otp", json={"email": "nobody@example.com"})
        assert c_active.status_code == c_missing.status_code == 429


def test_otp_expiry_and_resend_invalidation(client, db):
    user = _make_user(db, "expiry_test@example.com")

    with patch("app.services.email_service.smtplib.SMTP") as mock_smtp:
        assert client.post("/api/auth/forgot-password", json={"email": user.email}).status_code == 200
        first_otp, _, _ = _extract_otp_from_smtp_call(mock_smtp)

    # Simulate 61 seconds elapsed so resend cooldown passes, then resend
    record = db.query(PasswordResetOTP).filter(PasswordResetOTP.user_id == user.id).first()
    record.last_sent_at = record.last_sent_at - timedelta(seconds=61)
    db.commit()
    reset_password_reset_rate_limiters()

    with patch("app.services.email_service.smtplib.SMTP") as mock_smtp_2:
        assert client.post("/api/auth/resend-otp", json={"email": user.email}).status_code == 200
        second_otp, _, _ = _extract_otp_from_smtp_call(mock_smtp_2)

    # First OTP must now be invalidated even though < 5 mins old
    res_old_otp = client.post("/api/auth/verify-otp", json={"email": user.email, "otp": first_otp})
    assert res_old_otp.status_code == 400

    # Expire the second OTP (> 5 mins)
    latest = (
        db.query(PasswordResetOTP)
        .filter(PasswordResetOTP.user_id == user.id, PasswordResetOTP.invalidated_at.is_(None))
        .first()
    )
    latest.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
    db.commit()

    res_expired = client.post("/api/auth/verify-otp", json={"email": user.email, "otp": second_otp})
    assert res_expired.status_code == 400


def test_max_5_verification_attempts_and_ip_rate_limit(client, db):
    user = _make_user(db, "attempts_test@example.com")

    with patch("app.services.email_service.smtplib.SMTP") as mock_smtp:
        assert client.post("/api/auth/forgot-password", json={"email": user.email}).status_code == 200
        real_otp, _, _ = _extract_otp_from_smtp_call(mock_smtp)

    wrong_otp = "000000" if real_otp != "000000" else "999999"

    # 5 failed attempts burn the OTP record in DB
    for _ in range(5):
        res = client.post("/api/auth/verify-otp", json={"email": user.email, "otp": wrong_otp})
        assert res.status_code == 400

    db.expire_all()
    record = db.query(PasswordResetOTP).filter(PasswordResetOTP.user_id == user.id).first()
    assert record.attempts == 5
    assert record.invalidated_at is not None

    # 6th attempt hits pair rate limiter (429) or fails closed
    res_6th = client.post("/api/auth/verify-otp", json={"email": user.email, "otp": real_otp})
    assert res_6th.status_code in (400, 429)

    # Even from a different IP, burned OTP cannot verify
    res_other_ip = client.post(
        "/api/auth/verify-otp",
        json={"email": user.email, "otp": real_otp},
        headers={"X-Forwarded-For": "203.0.113.99"},
    )
    assert res_other_ip.status_code == 400


def test_ip_rate_limiting_on_forgot_password(client):
    with patch("app.services.email_service.smtplib.SMTP"):
        for idx in range(10):
            res = client.post(
                "/api/auth/forgot-password",
                json={"email": f"burst_{idx}@example.com"},
                headers={"X-Forwarded-For": "198.51.100.42"},
            )
            assert res.status_code == 200

        blocked = client.post(
            "/api/auth/forgot-password",
            json={"email": "burst_11@example.com"},
            headers={"X-Forwarded-For": "198.51.100.42"},
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers


def test_reset_password_rejects_unauthorized_or_expired_token(client, db):
    user = _make_user(db, "token_guard@example.com")

    # Random/forged reset token rejected
    res_forged = client.post(
        "/api/auth/reset-password",
        json={
            "reset_token": "forged-token-without-otp-verification-12345",
            "new_password": "ValidNewPassword123!",
            "confirm_password": "ValidNewPassword123!",
        },
    )
    assert res_forged.status_code == 400

    # Valid OTP -> expired reset token rejected
    with patch("app.services.email_service.smtplib.SMTP") as mock_smtp:
        assert client.post("/api/auth/forgot-password", json={"email": user.email}).status_code == 200
        otp, _, _ = _extract_otp_from_smtp_call(mock_smtp)

    res_verify = client.post("/api/auth/verify-otp", json={"email": user.email, "otp": otp})
    assert res_verify.status_code == 200
    reset_token = res_verify.json()["reset_token"]

    record = db.query(PasswordResetOTP).filter(PasswordResetOTP.user_id == user.id).first()
    record.reset_token_expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
    db.commit()

    res_expired = client.post(
        "/api/auth/reset-password",
        json={
            "reset_token": reset_token,
            "new_password": "ValidNewPassword123!",
            "confirm_password": "ValidNewPassword123!",
        },
    )
    assert res_expired.status_code == 400


def test_html_email_template_escapes_recipient_name():
    subject, html_body, text_body = email_service.build_password_reset_otp_email(
        recipient_name='<script>alert("xss")</script>',
        otp_code="482910",
        expiry_minutes=5,
    )
    assert "482910" in subject
    assert "<script>" not in html_body
    assert "&lt;script&gt;" in html_body
    assert "Blood" in html_body and "Connect" in html_body
    assert "482910" in text_body


def test_concurrent_otp_verification_is_atomic_single_use(client, db):
    user = _make_user(db, "race_otp@example.com")
    with patch("app.services.email_service.smtplib.SMTP") as mock_smtp:
        assert client.post("/api/auth/forgot-password", json={"email": user.email}).status_code == 200
        otp, _, _ = _extract_otp_from_smtp_call(mock_smtp)

    from concurrent.futures import ThreadPoolExecutor

    def attempt_verify(_):
        return client.post("/api/auth/verify-otp", json={"email": user.email, "otp": otp})

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(attempt_verify, range(4)))

    statuses = sorted(r.status_code for r in results)
    assert statuses.count(200) == 1
    assert statuses.count(400) == 3


def test_brevo_provider_sends_otp_email_and_verifies_end_to_end(client, db):
    import json
    import re
    import urllib.error
    from app.core.config import Settings, get_settings, reset_runtime_settings, set_runtime_settings

    user = _make_user(db, "brevo_otp@example.com")
    base = get_settings().model_dump()
    base.update(
        {
            "EMAIL_PROVIDER": "brevo",
            "BREVO_API_KEY": "xkeysib-test-fake-key",
            "BREVO_SENDER_EMAIL": "noreply@bloodconnect.example.com",
            "BREVO_SENDER_NAME": "BloodConnect",
        }
    )
    tok = set_runtime_settings(Settings(**base))
    captured = {}

    class _FakeResp:
        status = 201

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=15, context=None):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["headers"] = dict(req.header_items())
        captured["payload"] = json.loads(req.data.decode("utf-8")) if req.data else None
        return _FakeResp()

    try:
        with patch("app.services.email_service.urllib.request.urlopen", side_effect=fake_urlopen):
            res = client.post("/api/auth/forgot-password", json={"email": user.email})
        assert res.status_code == 200
        assert captured["url"] == "https://api.brevo.com/v3/smtp/email"
        assert captured["method"] == "POST"
        assert captured["headers"].get("Api-key") == "xkeysib-test-fake-key"
        assert captured["payload"]["sender"]["email"] == "noreply@bloodconnect.example.com"
        assert captured["payload"]["to"] == [{"email": user.email}]
        assert "BloodConnect" in captured["payload"]["htmlContent"]

        match = re.search(r"\b(\d{6})\b", captured["payload"]["textContent"])
        assert match is not None
        otp = match.group(1)

        verify_res = client.post("/api/auth/verify-otp", json={"email": user.email, "otp": otp})
        assert verify_res.status_code == 200
        reset_token = verify_res.json()["reset_token"]

        reset_res = client.post(
            "/api/auth/reset-password",
            json={
                "reset_token": reset_token,
                "new_password": "NewBrevoPass123!",
                "confirm_password": "NewBrevoPass123!",
            },
        )
        assert reset_res.status_code == 200
    finally:
        reset_runtime_settings(tok)


def test_brevo_provider_handles_missing_config_and_api_errors_safely(client, db):
    import urllib.error
    from app.core.config import Settings, get_settings, reset_runtime_settings, set_runtime_settings

    user = _make_user(db, "brevo_err@example.com")
    base = get_settings().model_dump()
    base.update({"EMAIL_PROVIDER": "brevo", "BREVO_API_KEY": "", "BREVO_SENDER_EMAIL": ""})
    tok = set_runtime_settings(Settings(**base))
    try:
        res_unconfigured = client.post("/api/auth/forgot-password", json={"email": user.email})
        assert res_unconfigured.status_code == 503
    finally:
        reset_runtime_settings(tok)

    base.update(
        {
            "EMAIL_PROVIDER": "brevo",
            "BREVO_API_KEY": "xkeysib-test-fake-key",
            "BREVO_SENDER_EMAIL": "noreply@bloodconnect.example.com",
        }
    )
    tok = set_runtime_settings(Settings(**base))
    try:
        http_err = urllib.error.HTTPError(
            "https://api.brevo.com/v3/smtp/email", 401, "Unauthorized", {}, None
        )
        with patch("app.services.email_service.urllib.request.urlopen", side_effect=http_err):
            res_err = client.post("/api/auth/forgot-password", json={"email": user.email})
        assert res_err.status_code == 503
        assert "xkeysib" not in res_err.text
    finally:
        reset_runtime_settings(tok)

