"""add password_reset_otps table and users.token_version

Revision ID: f3c9d4a1b206
Revises: e8a4b2c9d105
Create Date: 2026-12-02 16:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f3c9d4a1b206"
down_revision: Union[str, Sequence[str], None] = "e8a4b2c9d105"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add non-destructive users.token_version column and password_reset_otps table."""
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="1"),
    )

    op.create_table(
        "password_reset_otps",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("otp_salt", sa.String(length=64), nullable=False),
        sa.Column("otp_hash", sa.String(length=128), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("last_sent_at", sa.DateTime(), nullable=False),
        sa.Column("otp_verified_at", sa.DateTime(), nullable=True),
        sa.Column("reset_token_hash", sa.String(length=128), nullable=True),
        sa.Column("reset_token_expires_at", sa.DateTime(), nullable=True),
        sa.Column("reset_completed_at", sa.DateTime(), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(), nullable=True),
        sa.Column("request_ip", sa.String(length=45), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_password_reset_otps_user_id", "password_reset_otps", ["user_id"], unique=False)
    op.create_index("ix_password_reset_otps_email", "password_reset_otps", ["email"], unique=False)
    op.create_index("ix_password_reset_otps_reset_token_hash", "password_reset_otps", ["reset_token_hash"], unique=False)
    op.create_index("ix_password_reset_otps_user_created", "password_reset_otps", ["user_id", "created_at"], unique=False)
    op.create_index("ix_password_reset_otps_email_created", "password_reset_otps", ["email", "created_at"], unique=False)


def downgrade() -> None:
    """Drop password_reset_otps table and users.token_version column."""
    op.drop_table("password_reset_otps")
    op.drop_column("users", "token_version")
