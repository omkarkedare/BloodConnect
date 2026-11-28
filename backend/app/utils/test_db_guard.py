"""
Fail-closed test database isolation guard using an explicit allowlist.
Prevents test suites or legacy debug scripts from accidentally connecting to
or mutating live `blood_donor_db` or any non-allowlisted database.
"""

import os
from sqlalchemy.engine.url import make_url

ALLOWED_ISOLATED_MYSQL_DBS = frozenset(
    {
        "blood_donor_phase10_test",
        "blood_donor_phase10_smoke",
        "blood_donor_test",
    }
)


def assert_isolated_test_database(database_url: str, *, context: str = "test") -> None:
    """Raise RuntimeError unless `database_url` strictly matches an isolated test allowlist."""
    if not database_url or not isinstance(database_url, str):
        raise RuntimeError(f"Fail-closed ({context}): DATABASE_URL is empty or invalid.")

    try:
        parsed = make_url(database_url)
    except Exception as exc:
        raise RuntimeError(f"Fail-closed ({context}): Unable to parse DATABASE_URL.") from exc

    driver = (parsed.drivername or "").lower()
    db_name = parsed.database or ""

    if driver.startswith("sqlite"):
        base = os.path.basename(db_name) if db_name else ""
        if db_name in ("", ":memory:") or base.startswith(("test_", "e2e_")) or base.endswith(("_test.db", "_smoke.db")):
            return
        raise RuntimeError(
            f"Fail-closed ({context}): SQLite database '{db_name}' is not in the isolated test allowlist."
        )

    if driver.startswith("mysql"):
        host = (parsed.host or "").lower()
        if host in ("localhost", "127.0.0.1") and db_name in ALLOWED_ISOLATED_MYSQL_DBS:
            return
        raise RuntimeError(
            f"Fail-closed ({context}): Refusing to run against non-allowlisted MySQL database '{db_name}' on '{host}'."
        )

    raise RuntimeError(
        f"Fail-closed ({context}): Unsupported/non-allowlisted database driver '{driver}'."
    )
