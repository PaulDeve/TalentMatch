"""Persist exact Pareto frontier analyses.

Revision ID: 4d0c1a8b7e29
Revises: b31d7f0a2c64
"""
from alembic import op
import sqlalchemy as sa


revision = "4d0c1a8b7e29"
down_revision = "b31d7f0a2c64"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pareto_frontier_analyses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.Integer(), nullable=False),
        sa.Column("requested_by_user_id", sa.Integer(), nullable=True),
        sa.Column("solver", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("eligible_pair_count", sa.Integer(), nullable=False),
        sa.Column("coverage_limit", sa.Integer(), nullable=False),
        sa.Column("max_coverage", sa.Integer(), nullable=True),
        sa.Column("evaluated_coverage_levels", sa.Integer(), nullable=False),
        sa.Column("time_limit_seconds", sa.Integer(), nullable=False),
        sa.Column("runtime_seconds", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("matching_run_ids", sa.JSON(), nullable=False),
        sa.Column("frontier_snapshot", sa.JSON(), nullable=False),
        sa.Column("solver_message", sa.Text(), nullable=False),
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
            "eligible_pair_count >= 0 AND coverage_limit >= 0 AND evaluated_coverage_levels >= 0",
            name="ck_pareto_analysis_counts_nonnegative",
        ),
        sa.CheckConstraint(
            "status IN ('complete', 'incomplete')",
            name="ck_pareto_analysis_status",
        ),
        sa.CheckConstraint(
            "time_limit_seconds >= 1 AND time_limit_seconds <= 120 AND runtime_seconds >= 0",
            name="ck_pareto_analysis_runtime",
        ),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_pareto_call_created",
        "pareto_frontier_analyses",
        ["call_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_pareto_call_created", table_name="pareto_frontier_analyses")
    op.drop_table("pareto_frontier_analyses")
