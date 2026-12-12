"""Add a version to revoke access tokens after credential changes.

Revision ID: b31d7f0a2c64
Revises: 42a7f1d9e28c
"""
from alembic import op
import sqlalchemy as sa


revision = "b31d7f0a2c64"
down_revision = "42a7f1d9e28c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("auth_version", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "auth_version")
