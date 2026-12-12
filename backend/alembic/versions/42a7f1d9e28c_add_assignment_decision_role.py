"""Persist the role responsible for each assignment decision.

Revision ID: 42a7f1d9e28c
Revises: 91f64db8a312
"""
from alembic import op
import sqlalchemy as sa


revision = "42a7f1d9e28c"
down_revision = "91f64db8a312"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "assignment_decisions",
        sa.Column("decision_role", sa.String(length=24), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("assignment_decisions", "decision_role")
