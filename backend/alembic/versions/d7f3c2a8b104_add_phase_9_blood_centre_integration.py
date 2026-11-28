"""add_phase_9_blood_centre_integration

Revision ID: d7f3c2a8b104
Revises: c4e8a1b9f012
Create Date: 2026-11-28 10:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd7f3c2a8b104'
down_revision: Union[str, None] = 'c4e8a1b9f012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'blood_centres',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('licence_number', sa.String(length=100), nullable=False),
        sa.Column('licence_authority', sa.String(length=200), nullable=True),
        sa.Column('licence_expiry_date', sa.Date(), nullable=True),
        sa.Column('contact_phone', sa.String(length=20), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('address', sa.String(length=500), nullable=False),
        sa.Column('city', sa.String(length=100), nullable=False),
        sa.Column('state', sa.String(length=100), nullable=True),
        sa.Column('status', sa.String(length=32), nullable=False, server_default='pending_approval'),
        sa.Column('approved_by', sa.Integer(), nullable=True),
        sa.Column('approved_at', sa.DateTime(), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['owner_user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['approved_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_user_id'),
        sa.UniqueConstraint('licence_number'),
    )
    op.create_index('ix_blood_centres_city', 'blood_centres', ['city'])
    op.create_index('ix_blood_centres_status', 'blood_centres', ['status'])

    op.create_table(
        'blood_centre_staff',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('centre_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('staff_role', sa.String(length=32), nullable=False, server_default='centre_admin'),
        sa.Column('can_manage_inventory', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column('can_verify_donations', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column('can_manage_requests', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['centre_id'], ['blood_centres.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id'),
    )

    op.create_table(
        'blood_inventory_batches',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('centre_id', sa.Integer(), nullable=False),
        sa.Column('blood_group', sa.String(length=8), nullable=False),
        sa.Column('component', sa.String(length=32), nullable=False, server_default='whole_blood'),
        sa.Column('units_total', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('units_available', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('units_reserved', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('units_issued', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('collection_date', sa.Date(), nullable=False),
        sa.Column('expiry_date', sa.Date(), nullable=False),
        sa.Column('screening_status', sa.String(length=32), nullable=False, server_default='unscreened'),
        sa.Column('status', sa.String(length=32), nullable=False, server_default='unscreened'),
        sa.Column('batch_code', sa.String(length=64), nullable=False),
        sa.Column('source_donation_id', sa.Integer(), nullable=True),
        sa.Column('updated_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['centre_id'], ['blood_centres.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_donation_id'], ['donation_records.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('centre_id', 'batch_code', name='uq_centre_batch_code'),
    )
    op.create_index('ix_inventory_centre_bg_comp', 'blood_inventory_batches', ['centre_id', 'blood_group', 'component'])
    op.create_index('ix_inventory_expiry', 'blood_inventory_batches', ['expiry_date'])

    op.create_table(
        'stock_reservations',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('request_id', sa.Integer(), nullable=False),
        sa.Column('centre_id', sa.Integer(), nullable=False),
        sa.Column('batch_id', sa.Integer(), nullable=True),
        sa.Column('blood_group', sa.String(length=8), nullable=False),
        sa.Column('component', sa.String(length=32), nullable=False, server_default='whole_blood'),
        sa.Column('units_requested', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('units_reserved', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('units_issued', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('status', sa.String(length=32), nullable=False, server_default='pending_centre'),
        sa.Column('response_deadline_at', sa.DateTime(), nullable=True),
        sa.Column('reserved_at', sa.DateTime(), nullable=True),
        sa.Column('issued_at', sa.DateTime(), nullable=True),
        sa.Column('handled_by', sa.Integer(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['request_id'], ['blood_requests.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['centre_id'], ['blood_centres.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['batch_id'], ['blood_inventory_batches.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['handled_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_stock_res_request_id', 'stock_reservations', ['request_id'])
    op.create_index('ix_stock_res_centre_status', 'stock_reservations', ['centre_id', 'status'])

    op.create_table(
        'low_stock_appeals',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('centre_id', sa.Integer(), nullable=False),
        sa.Column('blood_group', sa.String(length=8), nullable=False),
        sa.Column('component', sa.String(length=32), nullable=False, server_default='whole_blood'),
        sa.Column('units_needed', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('city', sa.String(length=100), nullable=False),
        sa.Column('message', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=32), nullable=False, server_default='open'),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['centre_id'], ['blood_centres.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )

    op.create_table(
        'donor_appointments',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('donor_id', sa.Integer(), nullable=False),
        sa.Column('centre_id', sa.Integer(), nullable=False),
        sa.Column('request_id', sa.Integer(), nullable=True),
        sa.Column('appeal_id', sa.Integer(), nullable=True),
        sa.Column('scheduled_at', sa.DateTime(), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False, server_default='scheduled'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('donation_record_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['donor_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['centre_id'], ['blood_centres.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['request_id'], ['blood_requests.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['appeal_id'], ['low_stock_appeals.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['donation_record_id'], ['donation_records.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )

    op.add_column('blood_requests', sa.Column('component', sa.String(length=32), nullable=False, server_default='whole_blood'))
    op.add_column('blood_requests', sa.Column('routing_mode', sa.String(length=32), nullable=False, server_default='blood_centre_first'))
    op.add_column('blood_requests', sa.Column('centre_fallback_at', sa.DateTime(), nullable=True))
    op.add_column('donation_records', sa.Column('centre_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_donation_records_centre_id', 'donation_records', 'blood_centres', ['centre_id'], ['id'], ondelete='SET NULL')
    op.add_column('donor_profiles', sa.Column('consent_low_stock_appeals', sa.Boolean(), nullable=False, server_default=sa.text('1')))

    if op.get_bind().dialect.name == 'mysql':
        op.execute(
            """
            ALTER TABLE users
            MODIFY COLUMN role ENUM('donor','requester','admin','blood_centre')
            CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL
            """
        )
        op.execute(
            """
            ALTER TABLE notifications
            MODIFY COLUMN type ENUM(
                'request_created','response_received','response_accepted',
                'response_rejected','donation_verified','account_verified',
                'centre_approved','centre_rejected','centre_request_received',
                'stock_reserved','blood_issued','low_stock_appeal',
                'donation_appointment','system'
            ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'mysql':
        bc_users = bind.execute(sa.text("SELECT COUNT(*) FROM users WHERE role = 'blood_centre'")).scalar() or 0
        bci_notifs = bind.execute(
            sa.text(
                """
                SELECT COUNT(*) FROM notifications
                WHERE type IN (
                    'centre_approved','centre_rejected','centre_request_received',
                    'stock_reserved','blood_issued','low_stock_appeal','donation_appointment'
                )
                """
            )
        ).scalar() or 0
        if bc_users > 0 or bci_notifs > 0:
            raise RuntimeError(
                f"Cannot downgrade d7f3c2a8b104: {bc_users} blood_centre user(s) and "
                f"{bci_notifs} BCI notification(s) would be truncated/corrupted."
            )
        op.execute(
            """
            ALTER TABLE notifications
            MODIFY COLUMN type ENUM(
                'request_created','response_received','response_accepted',
                'response_rejected','donation_verified','account_verified','system'
            ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL
            """
        )
        op.execute(
            """
            ALTER TABLE users
            MODIFY COLUMN role ENUM('donor','requester','admin')
            CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL
            """
        )

    op.drop_column('donor_profiles', 'consent_low_stock_appeals')
    op.drop_constraint('fk_donation_records_centre_id', 'donation_records', type_='foreignkey')
    op.drop_column('donation_records', 'centre_id')
    op.drop_column('blood_requests', 'centre_fallback_at')
    op.drop_column('blood_requests', 'routing_mode')
    op.drop_column('blood_requests', 'component')
    op.drop_table('donor_appointments')
    op.drop_table('low_stock_appeals')
    op.drop_table('stock_reservations')
    op.drop_table('blood_inventory_batches')
    op.drop_table('blood_centre_staff')
    op.drop_table('blood_centres')
