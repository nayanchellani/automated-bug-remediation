"""orchestrated_scans table

Revision ID: 006_orchestrated_scans
Revises: 005_vuln_audits
Create Date: 2026-11-27 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '006_orchestrated_scans'
down_revision: Union[str, None] = '005_vuln_audits'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'orchestrated_scans',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.Integer(), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('snapshot_id', sa.String(36), sa.ForeignKey('snapshots.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('current_stage', sa.String(30), nullable=False, server_default='init'),
        sa.Column('health_score', sa.Integer(), nullable=True),
        sa.Column('vuln_audit_id', sa.String(36), sa.ForeignKey('vuln_audits.id', ondelete='SET NULL'), nullable=True),
        sa.Column('scan_id', sa.String(36), sa.ForeignKey('scans.id', ondelete='SET NULL'), nullable=True),
        sa.Column('total_findings', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
    )
    op.create_index('ix_orchestrated_scans_project_id', 'orchestrated_scans', ['project_id'])
    op.create_index('ix_orchestrated_scans_snapshot_id', 'orchestrated_scans', ['snapshot_id'])


def downgrade() -> None:
    op.drop_table('orchestrated_scans')
