"""Add proposal deadlines, state, rejection incidents and reoptimization authorization.

Revision ID: d2f8c1a6e4b7
Revises: c5a1d3e9f742
"""
from datetime import timedelta

from alembic import op
import sqlalchemy as sa


revision = "d2f8c1a6e4b7"
down_revision = "c5a1d3e9f742"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    columns = [
        sa.Column("general_state", sa.String(32), nullable=False, server_default="PENDIENTE_ESTUDIANTE"),
        sa.Column("student_state", sa.String(32), nullable=False, server_default="PENDIENTE"),
        sa.Column("company_state", sa.String(32), nullable=False, server_default="NO_HABILITADA"),
        sa.Column("university_state", sa.String(32), nullable=False, server_default="PENDIENTE"),
        sa.Column("response_deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("student_response_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("company_response_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("university_response_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("observations", sa.Text(), nullable=True),
    ]

    if is_sqlite:
        with op.batch_alter_table("optimization_assignments", recreate="always") as batch_op:
            for column in columns:
                batch_op.add_column(column)
    else:
        for column in columns:
            op.add_column("optimization_assignments", column)

    connection = op.get_bind()
    existing_assignments = connection.execute(
        sa.text(
            "SELECT id, created_at FROM optimization_assignments "
            "WHERE response_deadline IS NULL"
        )
    ).fetchall()
    for assignment_id, created_at in existing_assignments:
        deadline = created_at + timedelta(days=7) if created_at is not None else None
        if deadline is not None:
            connection.execute(
                sa.text(
                    "UPDATE optimization_assignments "
                    "SET response_deadline=:deadline WHERE id=:id"
                ),
                {"deadline": deadline, "id": assignment_id},
            )

    op.create_table(
        "proposal_transitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("assignment_id", sa.Integer(), nullable=False),
        sa.Column("from_state", sa.String(32), nullable=True),
        sa.Column("to_state", sa.String(32), nullable=False),
        sa.Column("actor_role", sa.String(24), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["assignment_id"], ["optimization_assignments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_proposal_transition_assignment_created",
        "proposal_transitions",
        ["assignment_id", "created_at"],
    )

    op.create_table(
        "rejection_incidents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("assignment_id", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("vacancy_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("source_run_id", sa.Integer(), nullable=False),
        sa.Column("rejection_role", sa.String(24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDIENTE_REVISION"),
        sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["assignment_id"], ["optimization_assignments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["vacancy_id"], ["vacancies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_run_id"], ["optimization_runs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_rejection_incident_status_created",
        "rejection_incidents",
        ["status", "created_at"],
    )

    op.create_table(
        "reoptimization_authorizations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("call_id", sa.Integer(), nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=True),
        sa.Column("original_run_id", sa.Integer(), nullable=False),
        sa.Column("new_run_id", sa.Integer(), nullable=True),
        sa.Column("authorized_by_user_id", sa.Integer(), nullable=True),
        sa.Column("justification", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDIENTE"),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["incident_id"], ["rejection_incidents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["original_run_id"], ["optimization_runs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["new_run_id"], ["optimization_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["authorized_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_reoptimization_authorization_call_created",
        "reoptimization_authorizations",
        ["call_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_reoptimization_authorization_call_created", table_name="reoptimization_authorizations")
    op.drop_table("reoptimization_authorizations")
    op.drop_index("ix_rejection_incident_status_created", table_name="rejection_incidents")
    op.drop_table("rejection_incidents")
    op.drop_index("ix_proposal_transition_assignment_created", table_name="proposal_transitions")
    op.drop_table("proposal_transitions")

    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("optimization_assignments", recreate="always") as batch_op:
            for name in (
                "observations",
                "rejection_reason",
                "university_response_at",
                "company_response_at",
                "student_response_at",
                "response_deadline",
                "university_state",
                "company_state",
                "student_state",
                "general_state",
            ):
                batch_op.drop_column(name)
    else:
        for name in (
            "observations",
            "rejection_reason",
            "university_response_at",
            "company_response_at",
            "student_response_at",
            "response_deadline",
            "university_state",
            "company_state",
            "student_state",
            "general_state",
        ):
            op.drop_column("optimization_assignments", name)
