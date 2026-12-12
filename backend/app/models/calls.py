from datetime import date

from sqlalchemy import CheckConstraint, Column, Date, Enum, ForeignKey, Index, String, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin
from app.models.enums import CallStatus

call_status_type = Enum(CallStatus, native_enum=False, values_callable=lambda enum: [item.value for item in enum])

call_students = Table(
    "call_students",
    Base.metadata,
    Column("call_id", ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True),
    Column("student_id", ForeignKey("students.id", ondelete="RESTRICT"), primary_key=True),
)

call_vacancies = Table(
    "call_vacancies",
    Base.metadata,
    Column("call_id", ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True),
    Column("vacancy_id", ForeignKey("vacancies.id", ondelete="RESTRICT"), primary_key=True),
)


class Call(TimestampMixin, Base):
    __tablename__ = "calls"
    __table_args__ = (
        CheckConstraint("closes_on >= opens_on", name="ck_calls_dates_order"),
        UniqueConstraint("name", "academic_period", name="uq_calls_name_period"),
        Index("ix_calls_status_period", "status", "academic_period"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    academic_period: Mapped[str] = mapped_column(String(32), nullable=False)
    opens_on: Mapped[date] = mapped_column(Date, nullable=False)
    closes_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[CallStatus] = mapped_column(
        call_status_type, nullable=False, default=CallStatus.DRAFT
    )
    description: Mapped[str | None] = mapped_column(String(1000))
    students: Mapped[list["Student"]] = relationship(secondary=call_students, lazy="selectin")
    vacancies: Mapped[list["Vacancy"]] = relationship(secondary=call_vacancies, lazy="selectin")
