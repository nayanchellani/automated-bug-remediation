"""add embedding_model to doc_chunks

Revision ID: 010_doc_chunks_model
Revises: 009_fix_attempts_finding
Create Date: 2026-12-17 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '010_doc_chunks_model'
down_revision: Union[str, None] = '009_fix_attempts_finding'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'doc_chunks',
        sa.Column('embedding_model', sa.String(100), nullable=False, server_default='gemini-embedding-001'),
    )


def downgrade() -> None:
    op.drop_column('doc_chunks', 'embedding_model')
