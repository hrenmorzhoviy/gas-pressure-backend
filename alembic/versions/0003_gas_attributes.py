"""Add the gas attribute catalog and its per-gas values."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gas_attributes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
    )
    op.create_table(
        "gas_attribute_values",
        sa.Column("gas_id", sa.Integer(), sa.ForeignKey("gases.id"), primary_key=True),
        sa.Column("attribute_id", sa.Integer(), sa.ForeignKey("gas_attributes.id"), primary_key=True),
        sa.Column("value", sa.String(255), nullable=False),
    )
    op.create_index("ix_gas_attribute_values_attribute_id", "gas_attribute_values", ["attribute_id"])


def downgrade() -> None:
    op.drop_table("gas_attribute_values")
    op.drop_table("gas_attributes")
