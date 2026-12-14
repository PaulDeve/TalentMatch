"""Add messages between students and companies in active recruitment threads."""

from alembic import op
import sqlalchemy as sa


revision = "b6c71a9e3d42"
down_revision = "e4b7f2a9c613"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recruitment_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vacancy_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("sender_user_id", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.current_timestamp(),
        ),
        sa.CheckConstraint(
            "length(trim(content)) > 0",
            name="ck_recruitment_message_not_empty",
        ),
        sa.ForeignKeyConstraint(["vacancy_id"], ["vacancies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sender_user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_recruitment_messages_thread_created",
        "recruitment_messages",
        ["vacancy_id", "student_id", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_recruitment_messages_thread_created",
        table_name="recruitment_messages",
    )
    op.drop_table("recruitment_messages")
