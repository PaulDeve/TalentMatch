"""Add bidirectional recruitment applications, invitations and linkages.

Revision ID: e7b4c2a9d501
Revises: d2f8c1a6e4b7
"""
from alembic import op
import sqlalchemy as sa


revision = "e7b4c2a9d501"
down_revision = "d2f8c1a6e4b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recruitment_applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vacancy_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("student_user_id", sa.Integer(), nullable=False),
        sa.Column("compatibility_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("cover_letter", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDIENTE"),
        sa.Column("company_note", sa.Text(), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["vacancy_id"], ["vacancies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("vacancy_id", "student_id", name="uq_recruitment_application"),
        sa.CheckConstraint("compatibility_score >= 0 AND compatibility_score <= 100", name="ck_recruitment_application_score"),
    )
    op.create_index("ix_recruitment_application_student_status", "recruitment_applications", ["student_id", "status"])
    op.create_index("ix_recruitment_application_vacancy_status", "recruitment_applications", ["vacancy_id", "status"])

    op.create_table(
        "recruitment_invitations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vacancy_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("invited_by_user_id", sa.Integer(), nullable=False),
        sa.Column("compatibility_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="ENVIADA"),
        sa.Column("student_note", sa.Text(), nullable=True),
        sa.Column("company_note", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["vacancy_id"], ["vacancies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("vacancy_id", "student_id", name="uq_recruitment_invitation"),
        sa.CheckConstraint("compatibility_score >= 0 AND compatibility_score <= 100", name="ck_recruitment_invitation_score"),
    )
    op.create_index("ix_recruitment_invitation_student_status", "recruitment_invitations", ["student_id", "status"])
    op.create_index("ix_recruitment_invitation_vacancy_status", "recruitment_invitations", ["vacancy_id", "status"])

    op.create_table(
        "recruitment_linkages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vacancy_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=True),
        sa.Column("invitation_id", sa.Integer(), nullable=True),
        sa.Column("compatibility_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDIENTE"),
        sa.Column("confirmed_by_user_id", sa.Integer(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["vacancy_id"], ["vacancies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["application_id"], ["recruitment_applications.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["invitation_id"], ["recruitment_invitations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["confirmed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("vacancy_id", "student_id", name="uq_recruitment_linkage"),
        sa.CheckConstraint("compatibility_score >= 0 AND compatibility_score <= 100", name="ck_recruitment_linkage_score"),
    )
    op.create_index("ix_recruitment_linkage_company_status", "recruitment_linkages", ["company_id", "status"])
    op.create_index("ix_recruitment_linkage_student_status", "recruitment_linkages", ["student_id", "status"])

    op.create_table(
        "recruitment_state_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entity_type", sa.String(32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_recruitment_history_entity_created", "recruitment_state_history", ["entity_type", "entity_id", "created_at"])

    op.create_table(
        "academic_verifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDIENTE"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_academic_verification_student_status", "academic_verifications", ["student_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_academic_verification_student_status", table_name="academic_verifications")
    op.drop_table("academic_verifications")
    op.drop_index("ix_recruitment_history_entity_created", table_name="recruitment_state_history")
    op.drop_table("recruitment_state_history")
    op.drop_index("ix_recruitment_linkage_student_status", table_name="recruitment_linkages")
    op.drop_index("ix_recruitment_linkage_company_status", table_name="recruitment_linkages")
    op.drop_table("recruitment_linkages")
    op.drop_index("ix_recruitment_invitation_vacancy_status", table_name="recruitment_invitations")
    op.drop_index("ix_recruitment_invitation_student_status", table_name="recruitment_invitations")
    op.drop_table("recruitment_invitations")
    op.drop_index("ix_recruitment_application_vacancy_status", table_name="recruitment_applications")
    op.drop_index("ix_recruitment_application_student_status", table_name="recruitment_applications")
    op.drop_table("recruitment_applications")
