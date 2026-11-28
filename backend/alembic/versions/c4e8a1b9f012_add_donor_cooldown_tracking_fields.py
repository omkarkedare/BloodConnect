"""add_donor_cooldown_tracking_fields

Revision ID: c4e8a1b9f012
Revises: 12fb7ac5e8b2
Create Date: 2026-11-27 18:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4e8a1b9f012'
down_revision: Union[str, None] = '12fb7ac5e8b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'donor_profiles',
        sa.Column(
            'donation_history_status',
            sa.String(length=32),
            nullable=False,
            server_default='unconfirmed',
        ),
    )
    op.add_column(
        'donor_profiles',
        sa.Column('cooldown_notified_for_date', sa.Date(), nullable=True),
    )
    # 1. Recover missing or older last_donation_date automatically from authoritative verified DonationRecords
    op.execute(
        """
        UPDATE donor_profiles
        SET last_donation_date = (
            SELECT MAX(dr.donation_date)
            FROM donation_records dr
            WHERE dr.donor_id = donor_profiles.user_id
              AND dr.status = 'verified'
        )
        WHERE EXISTS (
            SELECT 1
            FROM donation_records dr
            WHERE dr.donor_id = donor_profiles.user_id
              AND dr.status = 'verified'
              AND (
                  donor_profiles.last_donation_date IS NULL
                  OR dr.donation_date > donor_profiles.last_donation_date
              )
        )
        """
    )
    # 2. Mark donors with recovered verified records or recorded last_donation_date as known_date.
    #    NULL profiles without verified records remain 'unconfirmed' (never silently 'first_time').
    op.execute(
        """
        UPDATE donor_profiles
        SET donation_history_status = 'known_date'
        WHERE last_donation_date IS NOT NULL
           OR EXISTS (
               SELECT 1
               FROM donation_records dr
               WHERE dr.donor_id = donor_profiles.user_id
                 AND dr.status = 'verified'
           )
        """
    )


def downgrade() -> None:
    op.drop_column('donor_profiles', 'cooldown_notified_for_date')
    op.drop_column('donor_profiles', 'donation_history_status')
