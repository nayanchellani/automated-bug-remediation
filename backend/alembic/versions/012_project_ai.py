"""Project-scoped model choices and encrypted provider credentials."""
from alembic import op
import sqlalchemy as sa

revision = "012_project_ai"
down_revision = "011_snapshot_release"
branch_labels = depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("chat_model", sa.String(100), nullable=False, server_default="gemini-3.5-flash-lite"))
    op.add_column("projects", sa.Column("embedding_model", sa.String(100), nullable=False, server_default="gemini-embedding-2"))
    for provider in ("gemini", "openai"):
        op.add_column("projects", sa.Column(f"{provider}_key", sa.Text()))


def downgrade():
    for column in ("openai_key", "gemini_key", "embedding_model", "chat_model"):
        op.drop_column("projects", column)
