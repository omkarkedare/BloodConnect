"""
Persistent, distributed database-backed rate limiter for BloodConnect.
Uses atomic row-locked counters in MySQL (INSERT IGNORE + SELECT ... FOR UPDATE)
and serialized atomic transactions in SQLite, compatible with multi-worker Uvicorn,
Cloudflare Python Workers (Hyperdrive), and pytest StaticPool suites.
Never falls back silently to weaker in-memory limits.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import ipaddress
import math
import random
import threading
import time
from typing import Callable, Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings, is_workers_runtime
from app.database.database import get_db

# Serializes SQLite rate-limit transactions across test threads sharing StaticPool
_SQLITE_LOCK = threading.Lock()


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _is_trusted_proxy(ip_str: str, trusted_entries: set[str]) -> bool:
    """Return True if ip_str matches an exact trusted proxy entry or trusted CIDR range."""
    if not ip_str:
        return False
    if ip_str in trusted_entries:
        return True
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    for entry in trusted_entries:
        if "/" not in entry:
            continue
        try:
            if addr in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            continue
    return False


def extract_client_ip(request: Request) -> str:
    """
    Extract client IP safely.
    - In Cloudflare Workers runtime: trusts authentic CF-Connecting-IP (then X-Real-IP / rightmost XFF).
    - Behind configured trusted proxies (TRUSTED_PROXY_IPS, supporting exact IPs and CIDRs):
      walks X-Forwarded-For right-to-left skipping trusted proxy hops (then X-Real-IP / CF-Connecting-IP).
    - Direct connections from untrusted sockets ignore spoofable forwarding headers.
    """
    socket_ip = request.client.host.strip() if request.client and request.client.host else ""
    trusted_proxies = get_settings().trusted_proxy_ips_set
    workers_mode = is_workers_runtime()

    if workers_mode or socket_ip == "" or _is_trusted_proxy(socket_ip, trusted_proxies):
        cf_ip = request.headers.get("CF-Connecting-IP")
        if cf_ip and cf_ip.strip():
            return cf_ip.strip()[:45]

        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            hops = [h.strip() for h in forwarded.split(",") if h.strip()]
            for hop in reversed(hops):
                if not _is_trusted_proxy(hop, trusted_proxies):
                    return hop[:45]
            if hops:
                return hops[-1][:45]

        real_ip = request.headers.get("X-Real-IP")
        if real_ip and real_ip.strip():
            return real_ip.strip()[:45]

    if socket_ip:
        return socket_ip[:45]

    return "127.0.0.1"


def _hmac_bucket_key(scope: str, namespace_version: int, raw_key: str) -> str:
    secret = (get_settings().SECRET_KEY or "bloodconnect-rate-limit").encode("utf-8")
    digest = hmac.new(secret, f"{scope}:{raw_key}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{scope}:v{namespace_version}:{digest}"


def _coerce_naive_dt(value) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    return datetime.fromisoformat(str(value)).replace(tzinfo=None)


def _dialect_name(db: Session) -> str:
    bind = db.get_bind()
    return (bind.dialect.name or "").lower()


def _ensure_bucket_row(
    db: Session,
    dialect: str,
    bucket_key: str,
    now: datetime,
    expires_at: datetime,
) -> None:
    if dialect == "mysql":
        db.execute(
            text(
                "INSERT IGNORE INTO rate_limit_buckets "
                "(bucket_key, hit_count, window_start, expires_at) "
                "VALUES (:k, 0, :ws, :exp)"
            ),
            {"k": bucket_key, "ws": now, "exp": expires_at},
        )
    else:
        db.execute(
            text(
                "INSERT OR IGNORE INTO rate_limit_buckets "
                "(bucket_key, hit_count, window_start, expires_at) "
                "VALUES (:k, 0, :ws, :exp)"
            ),
            {"k": bucket_key, "ws": now, "exp": expires_at},
        )


def _raise_rate_limit(
    detail: str,
    expires_at: datetime,
    now: datetime,
    status_code: int = status.HTTP_429_TOO_MANY_REQUESTS,
) -> None:
    remaining = int(math.ceil((expires_at - now).total_seconds()))
    retry_after = max(1, remaining)
    raise HTTPException(
        status_code=status_code,
        detail=detail,
        headers={"Retry-After": str(retry_after)},
    )


def _is_retryable_lock_error(exc: OperationalError) -> bool:
    orig = getattr(exc, "orig", None)
    code = orig.args[0] if (orig is not None and getattr(orig, "args", None)) else None
    if code in (1213, 1205):  # MySQL InnoDB deadlock / lock wait timeout
        return True
    msg = str(exc).lower()
    return "deadlock" in msg or "locked" in msg


def _run_atomic_db_op(
    db: Session,
    dialect: str,
    op: Callable[[], Optional[tuple[datetime, datetime]]],
    max_retries: int = 8,
):
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries):
        try:
            if dialect == "sqlite":
                with _SQLITE_LOCK:
                    return op()
            return op()
        except OperationalError as exc:
            db.rollback()
            if _is_retryable_lock_error(exc) and attempt < max_retries - 1:
                last_exc = exc
                time.sleep(0.004 * (attempt + 1) + random.uniform(0.001, 0.008))
                continue
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate-limiting service is temporarily unavailable.",
            ) from exc
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate-limiting service is temporarily unavailable.",
            ) from exc
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Rate-limiting service is temporarily unavailable.",
    ) from last_exc


def _select_or_init_bucket_locked(
    db: Session,
    dialect: str,
    bucket_key: str,
    now: datetime,
    fresh_exp: datetime,
):
    select_sql = (
        "SELECT hit_count, expires_at FROM rate_limit_buckets WHERE bucket_key = :k FOR UPDATE"
        if dialect == "mysql"
        else "SELECT hit_count, expires_at FROM rate_limit_buckets WHERE bucket_key = :k"
    )
    row = db.execute(text(select_sql), {"k": bucket_key}).first()
    if row is None:
        _ensure_bucket_row(db, dialect, bucket_key, now, fresh_exp)
        db.commit()
        row = db.execute(text(select_sql), {"k": bucket_key}).first()
    return row


class PersistentRateLimiter:
    """
    Unified DB-backed rate limiter supporting atomic fixed-window buckets with
    accurate Retry-After calculation and HMAC-hashed keys.
    """

    def __init__(
        self,
        scope: str,
        *,
        max_requests: Optional[int] = None,
        window_seconds: Optional[int] = None,
        limit_getter: Optional[Callable[[], int]] = None,
        window_getter: Optional[Callable[[], int]] = None,
    ):
        self.scope = scope
        self._explicit_limit = max_requests
        self._explicit_window = window_seconds
        self._limit_getter = limit_getter
        self._window_getter = window_getter
        self.is_enabled = True
        self._namespace_version = 0

    @property
    def max_requests(self) -> int:
        if self._explicit_limit is not None:
            return int(self._explicit_limit)
        if self._limit_getter is not None:
            return int(self._limit_getter())
        return 60

    @max_requests.setter
    def max_requests(self, value: Optional[int]) -> None:
        if value is not None and self._limit_getter is not None and int(value) == int(self._limit_getter()):
            self._explicit_limit = None
        else:
            self._explicit_limit = value

    @property
    def window_seconds(self) -> int:
        if self._explicit_window is not None:
            return int(self._explicit_window)
        if self._window_getter is not None:
            return int(self._window_getter())
        return 60

    @window_seconds.setter
    def window_seconds(self, value: Optional[int]) -> None:
        self._explicit_window = value

    def _require_db(self, db: Optional[Session]) -> Session:
        if db is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate-limiting service requires an active database session.",
            )
        return db

    def _bucket_key(self, raw_key: str) -> str:
        return _hmac_bucket_key(self.scope, self._namespace_version, raw_key)

    def get_hit_count(self, db: Session, raw_key: str) -> int:
        db = self._require_db(db)
        bucket_key = self._bucket_key(raw_key)
        now = _utcnow_naive()
        row = db.execute(
            text("SELECT hit_count, expires_at FROM rate_limit_buckets WHERE bucket_key = :k"),
            {"k": bucket_key},
        ).first()
        if row is None:
            return 0
        if _coerce_naive_dt(row[1]) <= now:
            return 0
        return int(row[0])

    def ensure_allowed(self, db: Session, raw_key: str, detail: str) -> None:
        if not self.is_enabled:
            return
        db = self._require_db(db)
        limit = self.max_requests
        bucket_key = self._bucket_key(raw_key)
        now = _utcnow_naive()

        try:
            row = db.execute(
                text(
                    "SELECT hit_count, expires_at FROM rate_limit_buckets "
                    "WHERE bucket_key = :k"
                ),
                {"k": bucket_key},
            ).first()
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate-limiting service is temporarily unavailable.",
            ) from exc

        if row is not None:
            hit_count = int(row[0])
            expires_at = _coerce_naive_dt(row[1])
            if expires_at > now and hit_count >= limit:
                _raise_rate_limit(detail, expires_at, now)

    def record(self, db: Session, raw_key: str) -> None:
        if not self.is_enabled:
            return
        db = self._require_db(db)
        bucket_key = self._bucket_key(raw_key)
        window = self.window_seconds
        dialect = _dialect_name(db)

        def _op() -> None:
            now = _utcnow_naive()
            fresh_exp = now + timedelta(seconds=window)
            row = _select_or_init_bucket_locked(db, dialect, bucket_key, now, fresh_exp)
            if row is None:
                db.execute(
                    text(
                        "INSERT INTO rate_limit_buckets (bucket_key, hit_count, window_start, expires_at) "
                        "VALUES (:k, 1, :ws, :exp)"
                    ),
                    {"k": bucket_key, "ws": now, "exp": fresh_exp},
                )
            else:
                cur_count = int(row[0])
                cur_exp = _coerce_naive_dt(row[1])
                if cur_exp <= now:
                    db.execute(
                        text(
                            "UPDATE rate_limit_buckets "
                            "SET hit_count = 1, window_start = :ws, expires_at = :exp "
                            "WHERE bucket_key = :k"
                        ),
                        {"k": bucket_key, "ws": now, "exp": fresh_exp},
                    )
                else:
                    db.execute(
                        text(
                            "UPDATE rate_limit_buckets "
                            "SET hit_count = :cnt "
                            "WHERE bucket_key = :k"
                        ),
                        {"k": bucket_key, "cnt": cur_count + 1},
                    )
            db.commit()

        _run_atomic_db_op(db, dialect, _op)

    def check_and_record(
        self,
        db: Session,
        raw_key: str,
        detail: str,
        *,
        status_code: int = status.HTTP_429_TOO_MANY_REQUESTS,
    ) -> None:
        if not self.is_enabled:
            return
        db = self._require_db(db)
        bucket_key = self._bucket_key(raw_key)
        limit = self.max_requests
        window = self.window_seconds
        dialect = _dialect_name(db)

        def _op() -> Optional[tuple[datetime, datetime]]:
            now = _utcnow_naive()
            fresh_exp = now + timedelta(seconds=window)
            row = _select_or_init_bucket_locked(db, dialect, bucket_key, now, fresh_exp)
            cur_count = int(row[0]) if row is not None else 0
            cur_exp = _coerce_naive_dt(row[1]) if row is not None else fresh_exp

            if cur_exp <= now:
                db.execute(
                    text(
                        "UPDATE rate_limit_buckets "
                        "SET hit_count = 1, window_start = :ws, expires_at = :exp "
                        "WHERE bucket_key = :k"
                    ),
                    {"k": bucket_key, "ws": now, "exp": fresh_exp},
                )
                db.commit()
                return None

            if cur_count >= limit:
                db.commit()
                return (cur_exp, now)

            db.execute(
                text(
                    "UPDATE rate_limit_buckets "
                    "SET hit_count = :cnt "
                    "WHERE bucket_key = :k"
                ),
                {"k": bucket_key, "cnt": cur_count + 1},
            )
            db.commit()
            return None

        blocked = _run_atomic_db_op(db, dialect, _op)

        if blocked is not None:
            exp_at, now_at = blocked
            _raise_rate_limit(detail, exp_at, now_at, status_code=status_code)

    def clear(self, db: Session, raw_key: str) -> None:
        db = self._require_db(db)
        bucket_key = self._bucket_key(raw_key)
        dialect = _dialect_name(db)
        try:
            if dialect == "sqlite":
                with _SQLITE_LOCK:
                    db.execute(
                        text("DELETE FROM rate_limit_buckets WHERE bucket_key = :k"),
                        {"k": bucket_key},
                    )
                    db.commit()
            else:
                db.execute(
                    text("DELETE FROM rate_limit_buckets WHERE bucket_key = :k"),
                    {"k": bucket_key},
                )
                db.commit()
        except SQLAlchemyError:
            db.rollback()

    def reset(self, db: Optional[Session] = None) -> None:
        """
        Isolate test state across test runs.
        Increments namespace version so tests without an active DB handle are
        cleanly isolated without connecting to production MySQL; also purges
        matching rows if `db` is supplied.
        """
        self._namespace_version += 1
        if self._limit_getter is not None:
            self._explicit_limit = None
        if self._window_getter is not None:
            self._explicit_window = None
        if db is not None:
            try:
                db.execute(
                    text("DELETE FROM rate_limit_buckets WHERE bucket_key LIKE :prefix"),
                    {"prefix": f"{self.scope}:%"},
                )
                db.commit()
            except SQLAlchemyError:
                db.rollback()


class CertificateRateLimiter(PersistentRateLimiter):
    """Backward-compatible wrapper preserving `requests_per_minute` attribute for existing tests."""

    def __init__(self):
        super().__init__(
            "cert_verify",
            window_seconds=60,
            limit_getter=lambda: get_settings().CERTIFICATE_VERIFY_RATE_LIMIT_PER_MINUTE,
        )

    @property
    def requests_per_minute(self) -> int:
        return self.max_requests

    @requests_per_minute.setter
    def requests_per_minute(self, value: Optional[int]) -> None:
        self.max_requests = value

    def check(self, request: Request, db: Session) -> None:
        client_ip = extract_client_ip(request)
        self.check_and_record(
            db,
            client_ip,
            "Too many verification requests. Please try again after 60 seconds.",
        )


def cleanup_expired_rate_limit_buckets(db: Session, batch_size: int = 500) -> int:
    """Delete expired rate-limit buckets in bounded batches."""
    now = _utcnow_naive()
    dialect = _dialect_name(db)
    if dialect == "mysql":
        res = db.execute(
            text(
                "DELETE FROM rate_limit_buckets "
                "WHERE expires_at <= :now LIMIT :lim"
            ),
            {"now": now, "lim": int(batch_size)},
        )
    else:
        res = db.execute(
            text("DELETE FROM rate_limit_buckets WHERE expires_at <= :now"),
            {"now": now},
        )
    db.commit()
    return int(res.rowcount or 0)


# ── Singleton Limiters ──────────────────────────────────────────────────────

certificate_rate_limiter = CertificateRateLimiter()


def rate_limit_certificate_verification(
    request: Request,
    db: Session = Depends(get_db),
) -> None:
    """FastAPI dependency to rate-limit certificate verification calls persistently."""
    certificate_rate_limiter.check(request, db)


# Auth limiters
login_ip_limiter = PersistentRateLimiter(
    "login_ip",
    window_seconds=300,
    limit_getter=lambda: get_settings().LOGIN_RATE_LIMIT_IP_PER_5M,
)
login_pair_limiter = PersistentRateLimiter(
    "login_pair",
    window_seconds=300,
    limit_getter=lambda: get_settings().LOGIN_RATE_LIMIT_PAIR_FAILURES_PER_5M,
)
login_account_limiter = PersistentRateLimiter(
    "login_acct",
    window_seconds=900,
    limit_getter=lambda: get_settings().LOGIN_RATE_LIMIT_ACCOUNT_FAILURES_PER_15M,
)
register_ip_limiter = PersistentRateLimiter(
    "register_ip",
    window_seconds=900,
    limit_getter=lambda: get_settings().REGISTER_RATE_LIMIT_IP_PER_15M,
)
change_password_user_limiter = PersistentRateLimiter(
    "chg_pwd_usr",
    window_seconds=900,
    limit_getter=lambda: get_settings().CHANGE_PASSWORD_RATE_LIMIT_USER_FAILURES_PER_15M,
)

# Password reset / OTP limiters (exact policy preserved, now DB-backed)
forgot_password_ip_limiter = PersistentRateLimiter(
    "fp_ip",
    window_seconds=300,
    limit_getter=lambda: get_settings().FORGOT_PASSWORD_RATE_LIMIT_IP_PER_5M,
)
forgot_password_email_cooldown_limiter = PersistentRateLimiter(
    "fp_email_cd",
    window_getter=lambda: get_settings().PASSWORD_RESET_RESEND_COOLDOWN_SECONDS,
    max_requests=1,
)
forgot_password_email_hourly_limiter = PersistentRateLimiter(
    "fp_email_hr",
    window_seconds=3600,
    limit_getter=lambda: get_settings().PASSWORD_RESET_MAX_REQUESTS_PER_HOUR,
)
verify_otp_ip_limiter = PersistentRateLimiter(
    "otp_ip",
    window_seconds=300,
    limit_getter=lambda: get_settings().VERIFY_OTP_RATE_LIMIT_IP_PER_5M,
)
verify_otp_pair_limiter = PersistentRateLimiter(
    "otp_pair",
    window_seconds=300,
    limit_getter=lambda: get_settings().VERIFY_OTP_RATE_LIMIT_PAIR_FAILURES_PER_5M,
)
reset_password_ip_limiter = PersistentRateLimiter(
    "rp_ip",
    window_seconds=300,
    limit_getter=lambda: get_settings().RESET_PASSWORD_RATE_LIMIT_IP_PER_5M,
)

# Blood request creation limiters (separate emergency vs standard quotas)
blood_request_user_limiter = PersistentRateLimiter(
    "br_user",
    window_seconds=900,
    limit_getter=lambda: get_settings().BLOOD_REQUEST_RATE_LIMIT_USER_PER_15M,
)
blood_request_ip_limiter = PersistentRateLimiter(
    "br_ip",
    window_seconds=900,
    limit_getter=lambda: get_settings().BLOOD_REQUEST_RATE_LIMIT_IP_PER_15M,
)
blood_request_critical_user_limiter = PersistentRateLimiter(
    "br_crit_usr",
    window_seconds=900,
    limit_getter=lambda: get_settings().BLOOD_REQUEST_CRITICAL_RATE_LIMIT_USER_PER_15M,
)
blood_request_critical_ip_limiter = PersistentRateLimiter(
    "br_crit_ip",
    window_seconds=900,
    limit_getter=lambda: get_settings().BLOOD_REQUEST_CRITICAL_RATE_LIMIT_IP_PER_15M,
)
blood_request_dedupe_limiter = PersistentRateLimiter(
    "br_dedupe",
    max_requests=1,
    window_getter=lambda: get_settings().BLOOD_REQUEST_DUPLICATE_WINDOW_SECONDS,
)


def reset_password_reset_rate_limiters(db: Optional[Session] = None) -> None:
    """Reset password-reset rate limiters (primarily for automated test isolation)."""
    for lim in (
        forgot_password_ip_limiter,
        forgot_password_email_cooldown_limiter,
        forgot_password_email_hourly_limiter,
        verify_otp_ip_limiter,
        verify_otp_pair_limiter,
        reset_password_ip_limiter,
    ):
        lim.reset(db=db)


def reset_all_rate_limiters(db: Optional[Session] = None) -> None:
    """Reset all rate limiters (primarily for automated test isolation)."""
    certificate_rate_limiter.reset(db=db)
    reset_password_reset_rate_limiters(db=db)
    for lim in (
        login_ip_limiter,
        login_pair_limiter,
        login_account_limiter,
        register_ip_limiter,
        change_password_user_limiter,
        blood_request_user_limiter,
        blood_request_ip_limiter,
        blood_request_critical_user_limiter,
        blood_request_critical_ip_limiter,
        blood_request_dedupe_limiter,
    ):
        lim.reset(db=db)
