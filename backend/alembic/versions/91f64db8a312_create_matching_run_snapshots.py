"""Create persisted compatibility analysis runs.

Revision ID: 91f64db8a312
Revises: 3a6e17c2b9d1
"""
from alembic import op
import sqlalchemy as sa


revision = "91f64db8a312"
down_revision = "3a6e17c2b9d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "matching_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.Integer(), nullable=False),
        sa.Column("vacancy_id", sa.Integer(), nullable=False),
        sa.Column("requested_by_user_id", sa.Integer(), nullable=True),
        sa.Column("algorithm", sa.String(length=64), nullable=False),
        sa.Column("evaluated_students", sa.Integer(), nullable=False),
        sa.Column("eligible_count", sa.Integer(), nullable=False),
        sa.Column("review_required_count", sa.Integer(), nullable=False),
        sa.Column("ineligible_count", sa.Integer(), nullable=False),
        sa.Column("results_snapshot", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "evaluated_students >= 0 AND eligible_count >= 0 "
            "AND review_required_count >= 0 AND ineligible_count >= 0",
            name="ck_matching_runs_counts_nonnegative",
        ),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["vacancy_id"], ["vacancies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_matching_runs_call_created",
        "matching_runs",
        ["call_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_matching_runs_call_created", table_name="matching_runs")
    op.drop_table("matching_runs")
