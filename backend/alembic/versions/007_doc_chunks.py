"""doc_chunks table with pgvector

Revision ID: 007_doc_chunks
Revises: 006_orchestrated_scans
Create Date: 2026-12-10 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


# revision identifiers, used by Alembic.
revision: str = '007_doc_chunks'
down_revision: Union[str, None] = '006_orchestrated_scans'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        'doc_chunks',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.Integer(), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('snapshot_id', sa.String(36), sa.ForeignKey('snapshots.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_file', sa.String(500), nullable=False),
        sa.Column('chunk_index', sa.Integer(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('embedding', Vector(768), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_doc_chunks_project_id', 'doc_chunks', ['project_id'])
    op.create_index('ix_doc_chunks_snapshot_id', 'doc_chunks', ['snapshot_id'])


def downgrade() -> None:
    op.drop_table('doc_chunks')
