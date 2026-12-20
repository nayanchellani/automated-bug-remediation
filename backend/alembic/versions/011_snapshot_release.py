"""Track snapshot releases and distinguish pre-release grouping."""

from alembic import op
import sqlalchemy as sa

revision = "011_snapshot_release"
down_revision = "010_doc_chunks_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("snapshots", sa.Column("release", sa.String(100)))
    # Legacy rows may aggregate multiple releases despite recording the first.
    op.add_column("error_events", sa.Column(
        "release_scoped", sa.Boolean(), nullable=False, server_default=sa.false()
    ))


def downgrade() -> None:
    op.drop_column("error_events", "release_scoped")
    op.drop_column("snapshots", "release")
