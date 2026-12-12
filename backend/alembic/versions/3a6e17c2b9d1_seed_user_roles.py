"""Seed the supported user roles.

Revision ID: 3a6e17c2b9d1
Revises: 822f9cd269c1
"""
from alembic import op
import sqlalchemy as sa


revision = "3a6e17c2b9d1"
down_revision = "822f9cd269c1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    role_table = sa.table(
        "roles",
        sa.column("name", sa.String(length=16)),
        sa.column("description", sa.String(length=255)),
    )
    op.bulk_insert(
        role_table,
        [
            {"name": "admin", "description": "Administrador general de la plataforma"},
            {"name": "coordinator", "description": "Coordinador universitario"},
            {"name": "company", "description": "Usuario de empresa"},
            {"name": "student", "description": "Estudiante"},
        ],
    )


def downgrade() -> None:
    connection = op.get_bind()
    referenced_roles = connection.scalar(
        sa.text(
            "SELECT COUNT(*) FROM user_roles ur "
            "JOIN roles r ON r.id = ur.role_id "
            "WHERE r.name IN ('admin', 'coordinator', 'company', 'student')"
        )
    )
    if referenced_roles:
        raise RuntimeError(
            "Cannot remove seeded roles while users are assigned; migrate or remove those assignments first."
        )
    op.execute(
        sa.text(
            "DELETE FROM roles WHERE name IN "
            "('admin', 'coordinator', 'company', 'student')"
        )
    )
