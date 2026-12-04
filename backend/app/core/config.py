from contextvars import ContextVar
import os
import sys
from typing import Any, List, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings


def normalize_database_url(url: str) -> str:
    """Normalize MySQL connection strings to use PyMySQL and strip unsupported libmysql SSL params."""
    if not url:
        return url
    trimmed = url.strip()
    if trimmed.startswith("mysql://"):
        trimmed = "mysql+pymysql://" + trimmed[len("mysql://"):]
    elif trimmed.startswith("mysql+aiomysql://"):
        trimmed = "mysql+pymysql://" + trimmed[len("mysql+aiomysql://"):]

    if "?" in trimmed and trimmed.startswith("mysql+pymysql://"):
        parts = urlsplit(trimmed)
        filtered_query = [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if k.lower() not in ("ssl-mode", "sslmode")
        ]
        trimmed = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(filtered_query), parts.fragment))
    return trimmed


_BACKEND_ENV_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    ".env",
)


class Settings(BaseSettings):
    """Application settings loaded from environment variables or Cloudflare Worker env."""

    # Runtime marker
    CLOUDFLARE_WORKERS: bool = False

    # Database
    DATABASE_URL: str = "mysql+pymysql://root:root@localhost:3306/blood_donor_db"
    DB_SSL_ENABLED: bool = False
    DB_SSL_CA: str = ""
    DB_POOL_RECYCLE: int = 280

    # JWT & Cryptographic HMAC Signing
    SECRET_KEY: str = "dev-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours

    # Secret Key Rotation Support (Active key in SECRET_KEY; past keys in PREVIOUS_SECRET_KEYS)
    PREVIOUS_SECRET_KEYS: str = ""

    @property
    def previous_secret_keys_list(self) -> List[str]:
        if not self.PREVIOUS_SECRET_KEYS:
            return []
        return [k.strip() for k in self.PREVIOUS_SECRET_KEYS.split(",") if k.strip()]

    # Security & Rate Limiting
    CERTIFICATE_VERIFY_RATE_LIMIT_PER_MINUTE: int = 60
    LOGIN_RATE_LIMIT_IP_PER_5M: int = 20
    LOGIN_RATE_LIMIT_PAIR_FAILURES_PER_5M: int = 5
    LOGIN_RATE_LIMIT_ACCOUNT_FAILURES_PER_15M: int = 15
    REGISTER_RATE_LIMIT_IP_PER_15M: int = 5
    CHANGE_PASSWORD_RATE_LIMIT_USER_FAILURES_PER_15M: int = 5
    FORGOT_PASSWORD_RATE_LIMIT_IP_PER_5M: int = 10
    VERIFY_OTP_RATE_LIMIT_IP_PER_5M: int = 15
    VERIFY_OTP_RATE_LIMIT_PAIR_FAILURES_PER_5M: int = 5
    RESET_PASSWORD_RATE_LIMIT_IP_PER_5M: int = 10
    BLOOD_REQUEST_RATE_LIMIT_USER_PER_15M: int = 5
    BLOOD_REQUEST_RATE_LIMIT_IP_PER_15M: int = 15
    BLOOD_REQUEST_CRITICAL_RATE_LIMIT_USER_PER_15M: int = 15
    BLOOD_REQUEST_CRITICAL_RATE_LIMIT_IP_PER_15M: int = 30
    BLOOD_REQUEST_DUPLICATE_WINDOW_SECONDS: int = 120
    TRUSTED_PROXY_IPS: str = "127.0.0.1,::1,localhost,testclient"
    APP_URL: str = ""

    @property
    def trusted_proxy_ips_set(self) -> set[str]:
        return {ip.strip() for ip in (self.TRUSTED_PROXY_IPS or "").split(",") if ip.strip()}

    # Email Delivery Provider ("smtp" for localhost Gmail SMTP, "brevo" for Brevo HTTPS API)
    EMAIL_PROVIDER: str = "smtp"

    # Gmail SMTP (Real Email Delivery)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USE_TLS: bool = True
    SMTP_EMAIL: str = ""
    SMTP_APP_PASSWORD: str = ""
    SMTP_FROM_NAME: str = "BloodConnect"
    SMTP_TIMEOUT_SECONDS: int = 15

    # Brevo Free HTTPS API (Production Email Delivery)
    BREVO_API_KEY: str = ""
    BREVO_SENDER_EMAIL: str = ""
    BREVO_SENDER_NAME: str = "BloodConnect"
    BREVO_TIMEOUT_SECONDS: int = 15

    # Forgot Password OTP Policy
    PASSWORD_RESET_OTP_EXPIRE_MINUTES: int = 5
    PASSWORD_RESET_RESEND_COOLDOWN_SECONDS: int = 60
    PASSWORD_RESET_MAX_ATTEMPTS: int = 5
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 10
    PASSWORD_RESET_MAX_REQUESTS_PER_HOUR: int = 5

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    class Config:
        env_file = (_BACKEND_ENV_FILE, ".env")
        case_sensitive = True
        extra = "ignore"


_base_settings = Settings()
_runtime_settings_ctx: ContextVar[Optional[Settings]] = ContextVar(
    "_runtime_settings_ctx", default=None
)


def _read_env_value(env: Any, key: str) -> Any:
    if env is None:
        return None
    if isinstance(env, dict):
        return env.get(key)
    val = getattr(env, key, None)
    # Pyodide JS undefined proxies stringify to "undefined" or have typeof check;
    # filter out callable/missing values safely.
    if val is None or repr(val) == "undefined":
        return None
    return val


def build_settings_from_env(env: Any) -> Settings:
    """Construct a request-scoped Settings instance from Cloudflare Worker `env` bindings."""
    overrides: dict[str, Any] = {"CLOUDFLARE_WORKERS": True}

    hyperdrive = _read_env_value(env, "HYPERDRIVE")
    if hyperdrive is not None:
        conn_str = _read_env_value(hyperdrive, "connectionString")
        if conn_str:
            overrides["DATABASE_URL"] = normalize_database_url(str(conn_str))

    if "DATABASE_URL" not in overrides:
        raw_db_url = _read_env_value(env, "DATABASE_URL")
        if raw_db_url:
            overrides["DATABASE_URL"] = normalize_database_url(str(raw_db_url))

    for str_key in (
        "SECRET_KEY",
        "ALGORITHM",
        "PREVIOUS_SECRET_KEYS",
        "APP_URL",
        "CORS_ORIGINS",
        "TRUSTED_PROXY_IPS",
        "EMAIL_PROVIDER",
        "SMTP_HOST",
        "SMTP_EMAIL",
        "SMTP_APP_PASSWORD",
        "SMTP_FROM_NAME",
        "BREVO_API_KEY",
        "BREVO_SENDER_EMAIL",
        "BREVO_SENDER_NAME",
        "DB_SSL_CA",
    ):
        val = _read_env_value(env, str_key)
        if val is not None and str(val) != "":
            overrides[str_key] = str(val)

    for int_key in (
        "ACCESS_TOKEN_EXPIRE_MINUTES",
        "CERTIFICATE_VERIFY_RATE_LIMIT_PER_MINUTE",
        "LOGIN_RATE_LIMIT_IP_PER_5M",
        "LOGIN_RATE_LIMIT_PAIR_FAILURES_PER_5M",
        "LOGIN_RATE_LIMIT_ACCOUNT_FAILURES_PER_15M",
        "REGISTER_RATE_LIMIT_IP_PER_15M",
        "CHANGE_PASSWORD_RATE_LIMIT_USER_FAILURES_PER_15M",
        "FORGOT_PASSWORD_RATE_LIMIT_IP_PER_5M",
        "VERIFY_OTP_RATE_LIMIT_IP_PER_5M",
        "VERIFY_OTP_RATE_LIMIT_PAIR_FAILURES_PER_5M",
        "RESET_PASSWORD_RATE_LIMIT_IP_PER_5M",
        "BLOOD_REQUEST_RATE_LIMIT_USER_PER_15M",
        "BLOOD_REQUEST_RATE_LIMIT_IP_PER_15M",
        "BLOOD_REQUEST_CRITICAL_RATE_LIMIT_USER_PER_15M",
        "BLOOD_REQUEST_CRITICAL_RATE_LIMIT_IP_PER_15M",
        "BLOOD_REQUEST_DUPLICATE_WINDOW_SECONDS",
        "SMTP_PORT",
        "SMTP_TIMEOUT_SECONDS",
        "BREVO_TIMEOUT_SECONDS",
        "DB_POOL_RECYCLE",
        "PASSWORD_RESET_OTP_EXPIRE_MINUTES",
        "PASSWORD_RESET_RESEND_COOLDOWN_SECONDS",
        "PASSWORD_RESET_MAX_ATTEMPTS",
        "PASSWORD_RESET_TOKEN_EXPIRE_MINUTES",
        "PASSWORD_RESET_MAX_REQUESTS_PER_HOUR",
    ):
        val = _read_env_value(env, int_key)
        if val is not None and str(val).strip() != "":
            overrides[int_key] = int(str(val).strip())

    smtp_tls_val = _read_env_value(env, "SMTP_USE_TLS")
    if smtp_tls_val is not None and str(smtp_tls_val).strip() != "":
        overrides["SMTP_USE_TLS"] = str(smtp_tls_val).strip().lower() in ("1", "true", "yes", "on")

    db_ssl_val = _read_env_value(env, "DB_SSL_ENABLED")
    if db_ssl_val is not None and str(db_ssl_val).strip() != "":
        overrides["DB_SSL_ENABLED"] = str(db_ssl_val).strip().lower() in ("1", "true", "yes", "on")

    base_data = _base_settings.model_dump()
    base_data.update(overrides)
    return Settings(**base_data)


def set_runtime_settings(runtime_settings: Optional[Settings]):
    """Bind request-scoped Settings to the current async/execution context."""
    return _runtime_settings_ctx.set(runtime_settings)


def reset_runtime_settings(token) -> None:
    """Restore previous Settings context after request completion."""
    _runtime_settings_ctx.reset(token)


def get_settings() -> Settings:
    """Return active request-scoped Settings or fallback base Settings."""
    return _runtime_settings_ctx.get() or _base_settings


def is_workers_runtime() -> bool:
    """Return True when executing inside Cloudflare Python Workers."""
    active = _runtime_settings_ctx.get()
    if active is not None and active.CLOUDFLARE_WORKERS:
        return True
    if os.environ.get("CLOUDFLARE_WORKERS") == "1" or _base_settings.CLOUDFLARE_WORKERS:
        return True
    return "pyodide" in sys.modules


class _SettingsProxy:
    """Attribute proxy delegating to active ContextVar Settings while preserving `settings` imports."""

    def __getattr__(self, name: str) -> Any:
        return getattr(get_settings(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(get_settings(), name, value)

    def __delattr__(self, name: str) -> None:
        delattr(get_settings(), name)


settings = _SettingsProxy()
