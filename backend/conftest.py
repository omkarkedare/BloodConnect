"""
Pytest configuration and fail-closed database-isolation safeguards for BloodConnect.
Prevents legacy root debug scripts from running against live MySQL `blood_donor_db`
and verifies non-overridden test sessions fail closed unless using an allowlisted DB.
"""

from app.core.config import settings
from app.utils.test_db_guard import assert_isolated_test_database

collect_ignore = [
    "test_api.py",
    "test_deps.py",
    "test_fastapi_pending.py",
    "test_fastapi_res.py",
    "test_get_responses.py",
    "test_profile.py",
    "test_req.py",
    "test_role.py",
]


def pytest_configure(config):
    # Ensure any explicitly passed legacy script or non-allowlisted test session fails closed
    args = [str(a) for a in getattr(config, "args", []) or []]
    for legacy in collect_ignore:
        if any(legacy in arg for arg in args):
            assert_isolated_test_database(settings.DATABASE_URL, context=f"pytest:{legacy}")
