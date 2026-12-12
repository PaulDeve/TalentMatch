"""Persist weighted-objective sensitivity analyses.

Revision ID: 8f32c7d1a506
Revises: 4d0c1a8b7e29
"""
from alembic import op
import sqlalchemy as sa


revision = "8f32c7d1a506"
down_revision = "4d0c1a8b7e29"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "optimization_sensitivity_analyses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.Integer(), nullable=False),
        sa.Column("requested_by_user_id", sa.Integer(), nullable=True),
        sa.Column("solver", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("eligible_pair_count", sa.Integer(), nullable=False),
        sa.Column("time_limit_seconds", sa.Integer(), nullable=False),
        sa.Column("requested_points", sa.Integer(), nullable=False),
        sa.Column("completed_points", sa.Integer(), nullable=False),
        sa.Column("runtime_seconds", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("matching_run_ids", sa.JSON(), nullable=False),
        sa.Column("results_snapshot", sa.JSON(), nullable=False),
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
            "eligible_pair_count >= 0 AND requested_points >= 2 AND completed_points >= 0",
            name="ck_sensitivity_analysis_counts",
        ),
        sa.CheckConstraint(
            "status IN ('complete', 'incomplete')",
            name="ck_sensitivity_analysis_status",
        ),
        sa.CheckConstraint(
            "time_limit_seconds >= 1 AND time_limit_seconds <= 120 AND runtime_seconds >= 0",
            name="ck_sensitivity_analysis_runtime",
        ),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_sensitivity_call_created",
        "optimization_sensitivity_analyses",
        ["call_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_sensitivity_call_created",
        table_name="optimization_sensitivity_analyses",
    )
    op.drop_table("optimization_sensitivity_analyses")
