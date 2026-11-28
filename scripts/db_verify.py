#!/usr/bin/env python3
"""
Read-only local MySQL verification for BloodConnect.
Checks DB connectivity, Alembic revision vs head, core table row counts,
and donor history/cooldown sync integrity without printing donor PII.
"""

import os
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
sys.path.insert(0, BACKEND_DIR)
os.chdir(BACKEND_DIR)

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine.url import make_url
from app.core.config import settings

TABLES = [
    "users",
    "donor_profiles",
    "blood_requests",
    "donor_responses",
    "donation_records",
    "notifications",
]


def main() -> int:
    u = make_url(settings.DATABASE_URL)
    if u.host not in ("localhost", "127.0.0.1"):
        print(f"REFUSED: non-local DB host {u.host}")
        return 2

    alembic_cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    expected_heads = ScriptDirectory.from_config(alembic_cfg).get_heads()

    engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
    with engine.connect() as conn:
        mysql_ver = conn.execute(text("SELECT VERSION()")).scalar()
        tx_iso = conn.execute(text("SELECT @@transaction_isolation")).scalar()
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        counts = {t: conn.execute(text(f"SELECT COUNT(*) FROM `{t}`")).scalar() for t in TABLES}

        hist_rows = conn.execute(
            text("SELECT donation_history_status, COUNT(*) FROM donor_profiles GROUP BY donation_history_status")
        ).fetchall()
        hist_summary = {r[0]: r[1] for r in hist_rows}

        unsynced = conn.execute(
            text(
                """
                SELECT COUNT(*)
                FROM donor_profiles dp
                JOIN (
                    SELECT donor_id, MAX(donation_date) AS max_ver
                    FROM donation_records
                    WHERE status = 'verified'
                    GROUP BY donor_id
                ) vr ON vr.donor_id = dp.user_id
                WHERE dp.last_donation_date IS NULL
                   OR dp.last_donation_date < vr.max_ver
                   OR dp.donation_history_status <> 'known_date'
                """
            )
        ).scalar()

    rev_ok = rev in expected_heads
    print(f"DB Target   : {u.database} @ {u.host}:{u.port or 3306} (MySQL {mysql_ver}, {tx_iso})")
    print(f"Alembic Rev : {rev} (heads={expected_heads}) -> {'OK' if rev_ok else 'MISMATCH'}")
    print(f"Row Counts  : {counts}")
    print(f"History Dist: {hist_summary}")
    print(f"Sync Drift  : {unsynced} profile(s) out of sync with verified records")

    if not rev_ok or unsynced != 0:
        return 1
    print("READ-ONLY DB VERIFICATION: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
