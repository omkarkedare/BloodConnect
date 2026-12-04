import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings, is_workers_runtime, settings
from app.core.rate_limiter import cleanup_expired_rate_limit_buckets
from app.database.database import SessionLocal, test_db_connection
from app.routers import health, auth, donors, blood_requests, responses, donations, admin, notifications, blood_centres
from app.services.blood_centre import process_due_centre_fallbacks
import app.models  # noqa: F401 — register all models with Base.metadata


class DynamicCORSMiddleware(CORSMiddleware):
    """Evaluate allowed CORS origins dynamically from active runtime settings."""

    def is_allowed_origin(self, origin: str) -> bool:
        active = get_settings()
        allowed = active.cors_origins_list
        if "*" in allowed or origin in allowed:
            return True
        app_url = (active.APP_URL or "").strip().rstrip("/")
        if app_url and origin == app_url:
            return True
        return False


async def _fallback_scheduler_loop(interval_seconds: int = 60, retry_seconds: int = 10):
    """Run startup recovery + 60-second fallback checks cleanly until cancelled."""
    while True:
        db = SessionLocal()
        sleep_for = interval_seconds
        try:
            process_due_centre_fallbacks(db)
            cleanup_expired_rate_limit_buckets(db)
        except Exception as exc:
            sleep_for = retry_seconds
            print(f"  ⚠️  Fallback scheduler pass error: {exc}")
        finally:
            db.close()
        await asyncio.sleep(sleep_for)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    # In Cloudflare Workers, startup network I/O is forbidden and Cron Triggers
    # execute process_due_centre_fallbacks() via WorkerEntrypoint.scheduled().
    if is_workers_runtime():
        yield
        return

    # Local Uvicorn startup
    print("\n" + "=" * 60)
    print("  Blood Donor Management System — API Server")
    print("=" * 60)

    db_ok = test_db_connection()
    if db_ok:
        print("  ✅ Database connection: SUCCESS")
    else:
        print("  ⚠️  Database connection: FAILED")
        print("     The API will start but database features won't work.")
        print("     Check your DATABASE_URL in .env")

    print(f"  📡 CORS origins: {settings.cors_origins_list}")
    print(f"  🔐 JWT expiry: {settings.ACCESS_TOKEN_EXPIRE_MINUTES} minutes")
    print("  📖 Swagger UI: http://localhost:8000/docs")
    print("  📖 ReDoc: http://localhost:8000/redoc")
    print("=" * 60 + "\n")

    scheduler_task = asyncio.create_task(_fallback_scheduler_loop(60))

    yield

    if scheduler_task:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass
    # Shutdown
    print("\nShutting down Blood Donor Management System...")


# Create FastAPI application
app = FastAPI(
    title="Blood Donor Management System",
    description="A full-stack application connecting blood donors with recipients and hospitals.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS Middleware (dynamic per-request origin resolution for Workers + local dev)
app.add_middleware(
    DynamicCORSMiddleware,
    allow_origins=[],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(donors.router, prefix="/api/donors", tags=["Donors"])
app.include_router(blood_requests.router, prefix="/api/blood-requests", tags=["Blood Requests"])
app.include_router(responses.router, prefix="/api/responses", tags=["Responses"])
app.include_router(donations.router, prefix="/api/donations", tags=["Donations"])
app.include_router(admin.router, prefix="/api/admin", tags=["Admin"])
app.include_router(blood_centres.router, prefix="/api/blood-centres", tags=["Blood Centres"])
app.include_router(notifications.router, prefix="/api/notifications", tags=["Notifications"])


@app.get("/", tags=["Root"])
def root():
    """Root endpoint."""
    return {
        "message": "Blood Donor Management System API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/health",
    }
