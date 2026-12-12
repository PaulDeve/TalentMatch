"""Add unique usernames for institutional account login.

Revision ID: c5a1d3e9f742
Revises: a6c91e24d7b3
"""
from alembic import op
import sqlalchemy as sa


revision = "c5a1d3e9f742"
down_revision = "a6c91e24d7b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("username", sa.String(length=64), nullable=True),
    )

    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT id, email FROM users")).fetchall()
    used: set[str] = set()

    for user_id, email in rows:
        base = email.split("@", 1)[0].strip().lower()
        base = "".join(character if character.isalnum() or character in "._-" else "-" for character in base)
        username = base or f"user-{user_id}"
        suffix = 2
        while username in used:
            username = f"{base}-{suffix}"
            suffix += 1
        used.add(username)
        connection.execute(
            sa.text("UPDATE users SET username = :username WHERE id = :id"),
            {"username": username[:64], "id": user_id},
        )

    if op.get_bind().dialect.name != "sqlite":
        op.alter_column("users", "username", existing_type=sa.String(length=64), nullable=False)
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("users", recreate="always") as batch_op:
            batch_op.create_unique_constraint("uq_users_username", ["username"])
            batch_op.create_index("ix_users_username", ["username"], unique=False)
    else:
        op.create_unique_constraint("uq_users_username", "users", ["username"])
        op.create_index("ix_users_username", "users", ["username"], unique=False)


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("users", recreate="always") as batch_op:
            batch_op.drop_index("ix_users_username")
            batch_op.drop_constraint("uq_users_username", type_="unique")
            batch_op.drop_column("username")
    else:
        op.drop_index("ix_users_username", table_name="users")
        op.drop_constraint("uq_users_username", "users", type_="unique")
        op.drop_column("users", "username")
