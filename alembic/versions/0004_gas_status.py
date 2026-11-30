"""Use the gas status for logical deletion."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The older lab submission used revision 0003 for a partial draft index.
    # Normalize either installed 0003 schema before removing its old flag.
    op.execute("""
        CREATE TABLE IF NOT EXISTS gas_attributes (
            id SERIAL PRIMARY KEY, name VARCHAR(100) NOT NULL UNIQUE
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS gas_attribute_values (
            gas_id INTEGER REFERENCES gases(id),
            attribute_id INTEGER REFERENCES gas_attributes(id),
            value VARCHAR(255) NOT NULL,
            PRIMARY KEY (gas_id, attribute_id)
        )
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_gas_attribute_values_attribute_id
        ON gas_attribute_values (attribute_id)
    """)
    op.execute("UPDATE gases SET status = 'deleted' WHERE is_deleted IS TRUE")
    op.execute("""
        DO $$
        BEGIN
            IF to_regclass('uq_gases_one_draft_per_creator') IS NOT NULL THEN
                DROP INDEX uq_gases_one_draft_per_creator;
                CREATE UNIQUE INDEX uq_gases_one_draft_per_creator ON gases (creator_id)
                WHERE status = 'draft';
            END IF;
        END
        $$;
    """)
    op.drop_column("gases", "is_deleted")


def downgrade() -> None:
    op.add_column("gases", sa.Column("is_deleted", sa.Boolean(), nullable=True, server_default=sa.false()))
    op.execute("UPDATE gases SET is_deleted = TRUE WHERE status = 'deleted'")
    op.execute("""
        DO $$
        BEGIN
            IF to_regclass('uq_gases_one_draft_per_creator') IS NOT NULL THEN
                DROP INDEX uq_gases_one_draft_per_creator;
                CREATE UNIQUE INDEX uq_gases_one_draft_per_creator ON gases (creator_id)
                WHERE status = 'draft' AND is_deleted IS FALSE;
            END IF;
        END
        $$;
    """)
