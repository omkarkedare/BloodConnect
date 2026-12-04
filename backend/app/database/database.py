from contextvars import ContextVar
import ssl
from typing import Any, Optional
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings, is_workers_runtime, normalize_database_url, settings


def _url_requests_tls(raw_url: str) -> bool:
    """Return True if the raw URL specifies an active ssl-mode query parameter."""
    if not raw_url or "?" not in raw_url:
        return False
    for key, val in parse_qsl(urlsplit(raw_url.strip()).query, keep_blank_values=True):
        if key.lower() in ("ssl-mode", "sslmode"):
            return val.strip().lower() not in ("", "disable", "disabled", "false", "0")
    return False


def build_db_connect_args(raw_url: Optional[str] = None) -> dict[str, Any]:
    """Build SQLAlchemy connect_args with strict TLS verification when enabled for MySQL/TiDB."""
    cfg = get_settings()
    target_url = (raw_url if raw_url is not None else cfg.DATABASE_URL) or ""
    normalized = normalize_database_url(target_url)
    if not normalized.startswith("mysql+pymysql://"):
        return {}

    if not cfg.DB_SSL_ENABLED and not _url_requests_tls(target_url):
        return {}

    ca_path = (cfg.DB_SSL_CA or "").strip() or None
    ssl_ctx = ssl.create_default_context(cafile=ca_path)
    ssl_ctx.check_hostname = True
    ssl_ctx.verify_mode = ssl.CERT_REQUIRED
    return {"ssl": ssl_ctx}


def _create_pooled_engine() -> Engine:
    """Create the standard pooled SQLAlchemy engine for Uvicorn/server deployments."""
    return create_engine(
        normalize_database_url(settings.DATABASE_URL),
        pool_pre_ping=True,
        pool_recycle=int(settings.DB_POOL_RECYCLE),
        pool_size=10,
        max_overflow=20,
        connect_args=build_db_connect_args(),
        echo=False,
    )


# Local/non-Worker default engine & session factory (lazy in Workers mode)
engine: Optional[Engine] = None
_local_session_factory: Optional[sessionmaker] = None

if not is_workers_runtime():
    engine = _create_pooled_engine()
    _local_session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Per-request/per-invocation Worker engine and session factory
_worker_engine_ctx: ContextVar[Optional[Engine]] = ContextVar("_worker_engine_ctx", default=None)
_worker_session_ctx: ContextVar[Optional[sessionmaker]] = ContextVar("_worker_session_ctx", default=None)


def create_worker_engine(database_url: str) -> Engine:
    """Create a request-scoped SQLAlchemy engine backed by NullPool for Hyperdrive."""
    return create_engine(
        normalize_database_url(database_url),
        poolclass=NullPool,
        connect_args=build_db_connect_args(database_url),
        echo=False,
    )


def set_worker_database(database_url: str):
    """Bind a fresh NullPool engine and sessionmaker to the current Worker context."""
    req_engine = create_worker_engine(database_url)
    req_session_factory = sessionmaker(autocommit=False, autoflush=False, bind=req_engine)
    eng_tok = _worker_engine_ctx.set(req_engine)
    sess_tok = _worker_session_ctx.set(req_session_factory)
    return req_engine, eng_tok, sess_tok


def reset_worker_database(req_engine: Optional[Engine], eng_tok, sess_tok) -> None:
    """Dispose request-scoped engine and reset Worker database ContextVars."""
    try:
        if req_engine is not None:
            req_engine.dispose()
    finally:
        _worker_session_ctx.reset(sess_tok)
        _worker_engine_ctx.reset(eng_tok)


def get_active_engine() -> Engine:
    """Return the active request-scoped Worker engine or local default engine."""
    global engine, _local_session_factory
    worker_engine = _worker_engine_ctx.get()
    if worker_engine is not None:
        return worker_engine
    if engine is None:
        if is_workers_runtime():
            return create_worker_engine(settings.DATABASE_URL)
        engine = _create_pooled_engine()
        _local_session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine


def SessionLocal():
    """Return a SQLAlchemy Session bound to the active Worker request or local pool."""
    worker_factory = _worker_session_ctx.get()
    if worker_factory is not None:
        return worker_factory()
    if _local_session_factory is not None:
        return _local_session_factory()
    active_engine = get_active_engine()
    return sessionmaker(autocommit=False, autoflush=False, bind=active_engine)()


# Base class for models
class Base(DeclarativeBase):
    pass


# Dependency for FastAPI routes
def get_db():
    """Yield a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_db_connection() -> bool:
    """Test the database connection. Returns True if successful."""
    worker_engine = _worker_engine_ctx.get()
    active_engine = None
    try:
        active_engine = get_active_engine()
        with active_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as e:
        print(f"Database connection failed: {e}")
        return False
    finally:
        if worker_engine is None and is_workers_runtime() and active_engine is not None:
            active_engine.dispose()
