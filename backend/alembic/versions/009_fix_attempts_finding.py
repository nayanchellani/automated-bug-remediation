"""add finding_id to fix_attempts

Revision ID: 009_fix_attempts_finding
Revises: 008_fix_attempts
Create Date: 2026-12-17 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '009_fix_attempts_finding'
down_revision: Union[str, None] = '008_fix_attempts'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('fix_attempts', 'incident_id', existing_type=sa.Integer(), nullable=True)
    op.add_column(
        'fix_attempts',
        sa.Column('finding_id', sa.String(36), sa.ForeignKey('findings.id', ondelete='CASCADE'), nullable=True),
    )
    op.create_index('ix_fix_attempts_finding_id', 'fix_attempts', ['finding_id'])


def downgrade() -> None:
    op.drop_index('ix_fix_attempts_finding_id', table_name='fix_attempts')
    op.drop_column('fix_attempts', 'finding_id')
    op.alter_column('fix_attempts', 'incident_id', existing_type=sa.Integer(), nullable=False)
