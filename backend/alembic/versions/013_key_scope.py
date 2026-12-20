"""Make all previously issued keys telemetry-only."""
import sqlalchemy as sa
from alembic import op

revision = "013_key_scope"
down_revision = "012_project_ai"
branch_labels = depends_on = None


def upgrade():
    op.add_column("api_keys", sa.Column("scope", sa.String(10), nullable=False, server_default="telemetry"))


def downgrade():
    op.drop_column("api_keys", "scope")
