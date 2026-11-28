"""add certificate_id unique column to donation_records

Revision ID: e8a4b2c9d105
Revises: d7f3c2a8b104
Create Date: 2026-11-29 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision: str = "e8a4b2c9d105"
down_revision: Union[str, Sequence[str], None] = "d7f3c2a8b104"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add unique certificate_id column and backfill existing verified donations deterministically."""
    from app.routers.donations import generate_certificate_id

    op.add_column(
        "donation_records",
        sa.Column("certificate_id", sa.String(length=64), nullable=True),
    )
    op.create_unique_constraint(
        "uq_donation_records_certificate_id",
        "donation_records",
        ["certificate_id"],
    )

    conn = op.get_bind()
    rows = conn.execute(
        text(
            "SELECT id, donor_id, donation_date FROM donation_records "
            "WHERE LOWER(status) = 'verified' AND certificate_id IS NULL"
        )
    ).fetchall()
    for row in rows:
        did, donor_id, d_date = row[0], row[1], row[2]
        d_str = d_date.isoformat() if hasattr(d_date, "isoformat") else str(d_date)
        cert_id = generate_certificate_id(
            donation_id=int(did),
            donor_id=int(donor_id),
            donation_date=d_str,
        )
        conn.execute(
            text("UPDATE donation_records SET certificate_id = :cid WHERE id = :did"),
            {"cid": cert_id, "did": did},
        )


def downgrade() -> None:
    """Remove certificate_id unique constraint and column."""
    op.drop_constraint(
        "uq_donation_records_certificate_id",
        "donation_records",
        type_="unique",
    )
    op.drop_column("donation_records", "certificate_id")
