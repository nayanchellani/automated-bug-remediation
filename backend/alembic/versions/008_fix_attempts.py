"""fix_attempts table

Revision ID: 008_fix_attempts
Revises: 007_doc_chunks
Create Date: 2026-12-15 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '008_fix_attempts'
down_revision: Union[str, None] = '007_doc_chunks'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'fix_attempts',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.Integer(), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('incident_id', sa.Integer(), sa.ForeignKey('error_events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('snapshot_id', sa.String(36), sa.ForeignKey('snapshots.id', ondelete='SET NULL'), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('root_cause', sa.Text(), nullable=True),
        sa.Column('patched_file', sa.String(500), nullable=True),
        sa.Column('diff', sa.Text(), nullable=True),
        sa.Column('verification_logs', sa.Text(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_fix_attempts_project_id', 'fix_attempts', ['project_id'])
    op.create_index('ix_fix_attempts_incident_id', 'fix_attempts', ['incident_id'])


def downgrade() -> None:
    op.drop_table('fix_attempts')
