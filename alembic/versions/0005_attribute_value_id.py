"""Give gas attribute values their own primary key."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "gas_attribute_values",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
    )
    op.create_unique_constraint(
        "uq_gas_attribute_values_pair", "gas_attribute_values", ["gas_id", "attribute_id"]
    )
    op.drop_constraint("gas_attribute_values_pkey", "gas_attribute_values", type_="primary")
    op.create_primary_key("gas_attribute_values_pkey", "gas_attribute_values", ["id"])


def downgrade() -> None:
    op.drop_constraint("gas_attribute_values_pkey", "gas_attribute_values", type_="primary")
    op.create_primary_key("gas_attribute_values_pkey", "gas_attribute_values", ["gas_id", "attribute_id"])
    op.drop_constraint("uq_gas_attribute_values_pair", "gas_attribute_values", type_="unique")
    op.drop_column("gas_attribute_values", "id")
