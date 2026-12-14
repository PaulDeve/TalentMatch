"""Seed the official UNA Puno engineering career catalog."""

from alembic import op
import sqlalchemy as sa


revision = "c9d4e2f8106a"
down_revision = "b6c71a9e3d42"
branch_labels = None
depends_on = None


CAREERS = (
    ("UNA-AGRON", "Ingeniería Agronómica", "Facultad de Ciencias Agrarias"),
    ("UNA-AGROIND", "Ingeniería Agroindustrial", "Facultad de Ciencias Agrarias"),
    (
        "UNA-TOP-AGR",
        "Ingeniería Topográfica y Agrimensura",
        "Facultad de Ciencias Agrarias",
    ),
    ("UNA-AGR", "Ingeniería Agrícola", "Facultad de Ingeniería Agrícola"),
    ("UNA-CIV", "Ingeniería Civil", "Facultad de Ingeniería Civil y Arquitectura"),
    ("UNA-ECO", "Ingeniería Económica", "Facultad de Ingeniería Económica"),
    (
        "UNA-EST-INF",
        "Ingeniería Estadística e Informática",
        "Facultad de Ingeniería Estadística e Informática",
    ),
    ("UNA-GEO", "Ingeniería Geológica", "Facultad de Ingeniería Geológica y Metalúrgica"),
    ("UNA-MET", "Ingeniería Metalúrgica", "Facultad de Ingeniería Geológica y Metalúrgica"),
    (
        "UNA-ELE",
        "Ingeniería Electrónica",
        "Facultad de Ingeniería Mecánica Eléctrica, Electrónica y Sistemas",
    ),
    (
        "UNA-MEC-ELE",
        "Ingeniería Mecánica Eléctrica",
        "Facultad de Ingeniería Mecánica Eléctrica, Electrónica y Sistemas",
    ),
    (
        "UNA-SIS",
        "Ingeniería de Sistemas",
        "Facultad de Ingeniería Mecánica Eléctrica, Electrónica y Sistemas",
    ),
    ("UNA-MIN", "Ingeniería de Minas", "Facultad de Ingeniería de Minas"),
    ("UNA-QUIM", "Ingeniería Química", "Facultad de Ingeniería Química"),
)


def upgrade() -> None:
    connection = op.get_bind()
    careers = sa.table(
        "careers",
        sa.column("code", sa.String(32)),
        sa.column("name", sa.String(160)),
        sa.column("is_active", sa.Boolean()),
        sa.column("faculty", sa.String(160)),
        sa.column("professional_school", sa.String(160)),
        sa.column("description", sa.Text()),
    )

    for code, name, faculty in CAREERS:
        existing = connection.execute(
            sa.select(careers.c.code, careers.c.name, careers.c.is_active).where(
                sa.or_(careers.c.code == code, careers.c.name == name)
            )
        ).first()
        if existing is not None:
            if existing.code == code and existing.name != name:
                raise RuntimeError(f"Career code {code} already belongs to {existing.name}.")
            if existing.name == name and not existing.is_active:
                connection.execute(
                    sa.update(careers)
                    .where(careers.c.name == name)
                    .values(is_active=True)
                )
            continue

        connection.execute(
            sa.insert(careers).values(
                code=code,
                name=name,
                faculty=faculty,
                professional_school=name,
                description="Escuela profesional de la Universidad Nacional del Altiplano de Puno.",
                is_active=True,
            )
        )


def downgrade() -> None:
    # Keep reference data because later migrations or user records may depend on it.
    pass
