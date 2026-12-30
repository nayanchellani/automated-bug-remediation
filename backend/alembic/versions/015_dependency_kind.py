"""Mark local dependencies and stop long manifest values from failing uploads."""
from alembic import op
import sqlalchemy as sa

revision = "015_dependency_kind"
down_revision = "014_snapshot_index"
branch_labels = depends_on = None

WIDENED = (
    ("dependencies", "name", 200, False),
    ("dependencies", "version", 100, True),
    ("dependencies", "source_file", 300, False),
    ("vulnerabilities", "package_name", 200, False),
    ("vulnerabilities", "installed_version", 100, True),
)


def upgrade():
    op.add_column("dependencies", sa.Column("incomplete_lock", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("dependencies", sa.Column("kind", sa.String(10), nullable=False, server_default="registry"))
    for table, column, length, nullable in WIDENED:
        op.alter_column(table, column, type_=sa.Text, existing_type=sa.String(length), existing_nullable=nullable)


def downgrade():
    # Lock before checking lengths so concurrent writes cannot invalidate the preflight.
    op.execute("LOCK TABLE dependencies, vulnerabilities IN ACCESS EXCLUSIVE MODE")
    for table, column, length, _ in WIDENED:
        op.execute(f"""
            DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM {table} WHERE length({column}) > {length}) THEN
                    RAISE EXCEPTION 'Cannot downgrade: {table}.{column} exceeds {length} characters';
                END IF;
            END $$;
        """)
    op.drop_column("dependencies", "incomplete_lock")
    for table, column, length, nullable in WIDENED:
        op.alter_column(table, column, type_=sa.String(length), existing_type=sa.Text, existing_nullable=nullable)
    op.drop_column("dependencies", "kind")
