"""Add editable student professional profile and opportunity publish time.

Revision ID: e4b7f2a9c613
Revises: f83d9a1c6b42
"""
from alembic import op
import sqlalchemy as sa


revision = "e4b7f2a9c613"
down_revision = "f83d9a1c6b42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "students",
        sa.Column("professional_summary", sa.Text(), nullable=True),
    )
    op.add_column(
        "vacancies",
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE vacancies SET published_at = updated_at WHERE status = 'open'"
    )


def downgrade() -> None:
    op.drop_column("vacancies", "published_at")
    op.drop_column("students", "professional_summary")
