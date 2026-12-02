"""
In-memory sliding-window rate limiter for sensitive/public endpoints.
Zero external dependencies; thread-safe for ASGI event loops.
"""
import math
import threading
import time
from collections import defaultdict
from typing import Optional
from fastapi import Request, HTTPException, status
from app.core.config import get_settings, is_workers_runtime


def extract_client_ip(request: Request) -> str:
    """
    Extract client IP safely.
    When behind Cloudflare edge or a trusted local reverse proxy (loopback/ASGI),
    prioritizes CF-Connecting-IP, then X-Real-IP, then rightmost X-Forwarded-For hop.
    Otherwise falls back to socket host to prevent header-spoofing bypasses.
    """
    socket_ip = request.client.host.strip() if request.client and request.client.host else ""

    if is_workers_runtime() or socket_ip in ("127.0.0.1", "::1", "localhost", "testclient", ""):
        cf_ip = request.headers.get("CF-Connecting-IP")
        if cf_ip and cf_ip.strip():
            return cf_ip.strip()[:45]

        real_ip = request.headers.get("X-Real-IP")
        if real_ip and real_ip.strip():
            return real_ip.strip()[:45]

        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            hops = [h.strip() for h in forwarded.split(",") if h.strip()]
            if hops:
                return hops[-1][:45]

    if socket_ip:
        return socket_ip[:45]

    return "127.0.0.1"


class KeyedSlidingWindowRateLimiter:
    """Thread-safe sliding-window in-memory rate limiter supporting arbitrary keys and window durations."""

    def __init__(self, max_requests: int, window_seconds: int, cleanup_interval_seconds: int = 300):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.cleanup_interval = cleanup_interval_seconds
        self.history: dict[str, list[float]] = defaultdict(list)
        self.last_cleanup = time.time()
        self.is_enabled = True
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> list[float]:
        if now - self.last_cleanup > self.cleanup_interval:
            self._cleanup(now)
        cutoff = now - float(self.window_seconds)
        recent = [t for t in self.history.get(key, []) if t > cutoff]
        if recent:
            self.history[key] = recent
        else:
            self.history.pop(key, None)
        return recent

    def retry_after_seconds(self, key: str) -> int:
        if not self.is_enabled:
            return 0
        with self._lock:
            now = time.time()
            recent = self._prune(key, now)
            if len(recent) < self.max_requests:
                return 0
            oldest = recent[0]
            remaining = int(math.ceil((oldest + float(self.window_seconds)) - now))
            return max(1, remaining)

    def ensure_allowed(self, key: str, detail: str) -> None:
        if not self.is_enabled:
            return
        retry_after = self.retry_after_seconds(key)
        if retry_after > 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
                headers={"Retry-After": str(retry_after)},
            )

    def record(self, key: str) -> None:
        if not self.is_enabled:
            return
        with self._lock:
            now = time.time()
            recent = self._prune(key, now)
            recent.append(now)
            self.history[key] = recent

    def check_and_record(self, key: str, detail: str) -> None:
        if not self.is_enabled:
            return
        with self._lock:
            now = time.time()
            recent = self._prune(key, now)
            if len(recent) >= self.max_requests:
                oldest = recent[0]
                retry_after = max(1, int(math.ceil((oldest + float(self.window_seconds)) - now)))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=detail,
                    headers={"Retry-After": str(retry_after)},
                )
            recent.append(now)
            self.history[key] = recent

    def clear(self, key: str) -> None:
        with self._lock:
            self.history.pop(key, None)

    def _cleanup(self, now: float) -> None:
        cutoff = now - float(self.window_seconds)
        expired = [k for k, ts in self.history.items() if not ts or ts[-1] <= cutoff]
        for k in expired:
            self.history.pop(k, None)
        self.last_cleanup = now

    def reset(self) -> None:
        with self._lock:
            self.history.clear()
            self.last_cleanup = time.time()


class SlidingWindowRateLimiter:
    def __init__(self, requests_per_minute: Optional[int] = None, cleanup_interval_seconds: int = 300):
        self._explicit_limit = requests_per_minute
        self.cleanup_interval = cleanup_interval_seconds
        self.history = defaultdict(list)
        self.last_cleanup = time.time()
        self.is_enabled = True
        self._lock = threading.Lock()

    @property
    def requests_per_minute(self) -> int:
        if self._explicit_limit is not None:
            return self._explicit_limit
        return get_settings().CERTIFICATE_VERIFY_RATE_LIMIT_PER_MINUTE

    @requests_per_minute.setter
    def requests_per_minute(self, value: Optional[int]) -> None:
        self._explicit_limit = value

    def _get_client_ip(self, request: Request) -> str:
        return extract_client_ip(request)

    def check(self, request: Request):
        if not self.is_enabled:
            return
        client_ip = self._get_client_ip(request)
        with self._lock:
            now = time.time()
            if now - self.last_cleanup > self.cleanup_interval:
                self._cleanup(now)
            window_start = now - 60.0
            recent = [t for t in self.history[client_ip] if t > window_start]
            self.history[client_ip] = recent
            limit = self.requests_per_minute
            if len(recent) >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many verification requests. Please try again after 60 seconds.",
                    headers={"Retry-After": "60"},
                )
            self.history[client_ip].append(now)

    def _cleanup(self, now: float):
        cutoff = now - 60.0
        expired_ips = [ip for ip, timestamps in self.history.items() if not timestamps or timestamps[-1] <= cutoff]
        for ip in expired_ips:
            self.history.pop(ip, None)
        self.last_cleanup = now

    def reset(self):
        with self._lock:
            self.history.clear()
            self.last_cleanup = time.time()


certificate_rate_limiter = SlidingWindowRateLimiter()


def rate_limit_certificate_verification(request: Request):
    certificate_rate_limiter.check(request)


forgot_password_ip_limiter = KeyedSlidingWindowRateLimiter(max_requests=10, window_seconds=300)
forgot_password_email_cooldown_limiter = KeyedSlidingWindowRateLimiter(max_requests=1, window_seconds=60)
forgot_password_email_hourly_limiter = KeyedSlidingWindowRateLimiter(max_requests=5, window_seconds=3600)
verify_otp_ip_limiter = KeyedSlidingWindowRateLimiter(max_requests=15, window_seconds=300)
verify_otp_pair_limiter = KeyedSlidingWindowRateLimiter(max_requests=5, window_seconds=300)
reset_password_ip_limiter = KeyedSlidingWindowRateLimiter(max_requests=10, window_seconds=300)


def reset_password_reset_rate_limiters() -> None:
    forgot_password_ip_limiter.reset()
    forgot_password_email_cooldown_limiter.reset()
    forgot_password_email_hourly_limiter.reset()
    verify_otp_ip_limiter.reset()
    verify_otp_pair_limiter.reset()
    reset_password_ip_limiter.reset()
