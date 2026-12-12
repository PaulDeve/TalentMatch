"""Allow new applications and invitations after terminal states.

Revision ID: f83d9a1c6b42
Revises: e7b4c2a9d501
"""
from alembic import op


revision = "f83d9a1c6b42"
down_revision = "e7b4c2a9d501"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("recruitment_applications") as batch_op:
        batch_op.drop_constraint("uq_recruitment_application", type_="unique")
    with op.batch_alter_table("recruitment_invitations") as batch_op:
        batch_op.drop_constraint("uq_recruitment_invitation", type_="unique")


def downgrade() -> None:
    with op.batch_alter_table("recruitment_applications") as batch_op:
        batch_op.create_unique_constraint(
            "uq_recruitment_application", ["vacancy_id", "student_id"]
        )
    with op.batch_alter_table("recruitment_invitations") as batch_op:
        batch_op.create_unique_constraint(
            "uq_recruitment_invitation", ["vacancy_id", "student_id"]
        )
