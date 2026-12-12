from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin
from app.models.enums import AcademicStatus, ValidationStatus, VacancyStatus

academic_status_type = Enum(
    AcademicStatus, native_enum=False, values_callable=lambda enum: [item.value for item in enum]
)
validation_status_type = Enum(
    ValidationStatus, native_enum=False, values_callable=lambda enum: [item.value for item in enum]
)
vacancy_status_type = Enum(
    VacancyStatus, native_enum=False, values_callable=lambda enum: [item.value for item in enum]
)

vacancy_careers = Table(
    "vacancy_careers",
    Base.metadata,
    Column("vacancy_id", ForeignKey("vacancies.id", ondelete="CASCADE"), primary_key=True),
    Column("career_id", ForeignKey("careers.id", ondelete="RESTRICT"), primary_key=True),
)


class Student(TimestampMixin, Base):
    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint("semester >= 1", name="ck_students_semester_positive"),
        CheckConstraint("credits_approved >= 0", name="ck_students_credits_nonnegative"),
        CheckConstraint(
            "weighted_average IS NULL OR (weighted_average >= 0 AND weighted_average <= 100)",
            name="ck_students_average_range",
        ),
        CheckConstraint(
            "availability_hours_per_week IS NULL OR "
            "(availability_hours_per_week >= 0 AND availability_hours_per_week <= 168)",
            name="ck_students_availability_range",
        ),
        Index("ix_students_career_status", "career_id", "academic_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), unique=True)
    career_id: Mapped[int] = mapped_column(ForeignKey("careers.id", ondelete="RESTRICT"), nullable=False)
    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    first_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    professional_summary: Mapped[str | None] = mapped_column(Text)
    semester: Mapped[int] = mapped_column(Integer, nullable=False)
    academic_status: Mapped[AcademicStatus] = mapped_column(
        academic_status_type, nullable=False, default=AcademicStatus.ACTIVE
    )
    weighted_average: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    credits_approved: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    is_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    availability_hours_per_week: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    preferred_modality: Mapped[str | None] = mapped_column(String(32))


class StudentCompetency(TimestampMixin, Base):
    __tablename__ = "student_competencies"
    __table_args__ = (
        CheckConstraint(
            "score IS NULL OR (score >= 0 AND score <= 100)", name="ck_student_competency_score_range"
        ),
        CheckConstraint(
            "validation_status != 'verified' OR score IS NOT NULL",
            name="ck_verified_competency_has_score",
        ),
        UniqueConstraint("student_id", "competency_id", name="uq_student_competency"),
        Index("ix_student_competencies_validation", "student_id", "validation_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    competency_id: Mapped[int] = mapped_column(
        ForeignKey("competencies.id", ondelete="RESTRICT"), nullable=False
    )
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    validation_status: Mapped[ValidationStatus] = mapped_column(
        validation_status_type, nullable=False, default=ValidationStatus.PENDING
    )
    assessed_at: Mapped[date | None] = mapped_column(Date)
    evaluator_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class StudentEvidence(TimestampMixin, Base):
    __tablename__ = "student_evidence"
    __table_args__ = (Index("ix_student_evidence_competency", "student_competency_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    student_competency_id: Mapped[int] = mapped_column(
        ForeignKey("student_competencies.id", ondelete="CASCADE"), nullable=False
    )
    evidence_type: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    uri: Mapped[str | None] = mapped_column(String(1024))
    validation_status: Mapped[ValidationStatus] = mapped_column(
        validation_status_type, nullable=False, default=ValidationStatus.PENDING
    )
    verified_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    verified_at: Mapped[date | None] = mapped_column(Date)


class Company(TimestampMixin, Base):
    __tablename__ = "companies"
    __table_args__ = (Index("ix_companies_active_sector", "is_active", "sector"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    commercial_name: Mapped[str] = mapped_column(String(180), nullable=False)
    legal_name: Mapped[str | None] = mapped_column(String(220))
    tax_id: Mapped[str | None] = mapped_column(String(32), unique=True)
    sector: Mapped[str | None] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(120))
    institutional_email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(32))
    contact_name: Mapped[str | None] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    vacancies: Mapped[list["Vacancy"]] = relationship(back_populates="company")


class CompanyUser(Base):
    __tablename__ = "company_users"
    __table_args__ = (UniqueConstraint("company_id", "user_id", name="uq_company_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    is_company_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    user: Mapped["User"] = relationship(lazy="joined")


class Vacancy(TimestampMixin, Base):
    __tablename__ = "vacancies"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="ck_vacancies_capacity_positive"),
        CheckConstraint(
            "minimum_semester IS NULL OR minimum_semester >= 1", name="ck_vacancies_semester_positive"
        ),
        CheckConstraint(
            "minimum_average IS NULL OR (minimum_average >= 0 AND minimum_average <= 100)",
            name="ck_vacancies_average_range",
        ),
        CheckConstraint(
            "available_from IS NULL OR available_until IS NULL OR available_until >= available_from",
            name="ck_vacancies_dates_order",
        ),
        CheckConstraint(
            "duration_weeks IS NULL OR duration_weeks > 0", name="ck_vacancies_duration_positive"
        ),
        Index("ix_vacancies_company_status", "company_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    professional_area: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    minimum_semester: Mapped[int | None] = mapped_column(Integer)
    minimum_average: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    experience_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    modality: Mapped[str | None] = mapped_column(String(32))
    schedule: Mapped[str | None] = mapped_column(String(160))
    duration_weeks: Mapped[int | None] = mapped_column(Integer)
    available_from: Mapped[date | None] = mapped_column(Date)
    available_until: Mapped[date | None] = mapped_column(Date)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[VacancyStatus] = mapped_column(
        vacancy_status_type, nullable=False, default=VacancyStatus.DRAFT
    )
    company: Mapped[Company] = relationship(back_populates="vacancies", lazy="joined")
    careers: Mapped[list["Career"]] = relationship(
        secondary=vacancy_careers, lazy="selectin"
    )
    competency_requirements: Mapped[list["VacancyCompetency"]] = relationship(
        back_populates="vacancy", cascade="all, delete-orphan", lazy="selectin"
    )
    requirements: Mapped[list["VacancyRequirement"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin"
    )


class VacancyCompetency(TimestampMixin, Base):
    __tablename__ = "vacancy_competencies"
    __table_args__ = (
        CheckConstraint(
            "minimum_score >= 0 AND minimum_score <= 100", name="ck_vacancy_competency_score_range"
        ),
        CheckConstraint("weight >= 0 AND weight <= 1", name="ck_vacancy_competency_weight_range"),
        UniqueConstraint("vacancy_id", "competency_id", name="uq_vacancy_competency"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False)
    competency_id: Mapped[int] = mapped_column(
        ForeignKey("competencies.id", ondelete="RESTRICT"), nullable=False
    )
    minimum_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    weight: Mapped[Decimal] = mapped_column(Numeric(7, 6), nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    alternative_group: Mapped[str | None] = mapped_column(String(64))
    vacancy: Mapped[Vacancy] = relationship(back_populates="competency_requirements")
    competency: Mapped["Competency"] = relationship(lazy="joined")


class VacancyRequirement(TimestampMixin, Base):
    __tablename__ = "vacancy_requirements"
    __table_args__ = (Index("ix_vacancy_requirements_vacancy_mandatory", "vacancy_id", "is_mandatory"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False)
    requirement_type: Mapped[str] = mapped_column(String(48), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    alternative_group: Mapped[str | None] = mapped_column(String(64))
