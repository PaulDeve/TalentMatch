from sqlalchemy import Boolean, Enum, Index, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin
from app.models.enums import CompetencyCategory

competency_category_type = Enum(
    CompetencyCategory,
    native_enum=False,
    values_callable=lambda enum: [item.value for item in enum],
)


class Career(TimestampMixin, Base):
    __tablename__ = "careers"
    __table_args__ = (Index("ix_careers_active_name", "is_active", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    faculty: Mapped[str | None] = mapped_column(String(160))
    professional_school: Mapped[str | None] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())


class Competency(TimestampMixin, Base):
    __tablename__ = "competencies"
    __table_args__ = (Index("ix_competencies_active_category", "is_active", "category"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    category: Mapped[CompetencyCategory] = mapped_column(
        competency_category_type, nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
