from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin


class RecruitmentApplication(TimestampMixin, Base):
    __tablename__ = "recruitment_applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDIENTE','EN_REVISION','ACEPTADA_EMPRESA','RECHAZADA_EMPRESA','RETIRADA_ESTUDIANTE','EXPIRADA')",
            name="ck_recruitment_application_status",
        ),
        CheckConstraint(
            "compatibility_score >= 0 AND compatibility_score <= 100",
            name="ck_recruitment_application_score",
        ),
        Index("ix_recruitment_application_student_status", "student_id", "status"),
        Index("ix_recruitment_application_vacancy_status", "vacancy_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    student_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    compatibility_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)
    cover_letter: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDIENTE", server_default="PENDIENTE"
    )
    company_note: Mapped[str | None] = mapped_column(Text)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RecruitmentInvitation(TimestampMixin, Base):
    __tablename__ = "recruitment_invitations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ENVIADA','PENDIENTE_RESPUESTA','ACEPTADA_ESTUDIANTE','RECHAZADA_ESTUDIANTE','CANCELADA_EMPRESA','EXPIRADA')",
            name="ck_recruitment_invitation_status",
        ),
        CheckConstraint(
            "compatibility_score >= 0 AND compatibility_score <= 100",
            name="ck_recruitment_invitation_score",
        ),
        Index("ix_recruitment_invitation_student_status", "student_id", "status"),
        Index("ix_recruitment_invitation_vacancy_status", "vacancy_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    invited_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    compatibility_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="ENVIADA", server_default="ENVIADA"
    )
    student_note: Mapped[str | None] = mapped_column(Text)
    company_note: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RecruitmentLinkage(TimestampMixin, Base):
    __tablename__ = "recruitment_linkages"
    __table_args__ = (
        UniqueConstraint("vacancy_id", "student_id", name="uq_recruitment_linkage"),
        CheckConstraint(
            "status IN ('PENDIENTE','CONFIRMADA','CANCELADA')",
            name="ck_recruitment_linkage_status",
        ),
        CheckConstraint(
            "compatibility_score >= 0 AND compatibility_score <= 100",
            name="ck_recruitment_linkage_score",
        ),
        Index("ix_recruitment_linkage_company_status", "company_id", "status"),
        Index("ix_recruitment_linkage_student_status", "student_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    application_id: Mapped[int | None] = mapped_column(
        ForeignKey("recruitment_applications.id", ondelete="SET NULL")
    )
    invitation_id: Mapped[int | None] = mapped_column(
        ForeignKey("recruitment_invitations.id", ondelete="SET NULL")
    )
    compatibility_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDIENTE", server_default="PENDIENTE"
    )
    confirmed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)


class RecruitmentStateHistory(TimestampMixin, Base):
    __tablename__ = "recruitment_state_history"
    __table_args__ = (
        Index("ix_recruitment_history_entity_created", "entity_type", "entity_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    notes: Mapped[str | None] = mapped_column(Text)


class RecruitmentMessage(Base):
    __tablename__ = "recruitment_messages"
    __table_args__ = (
        CheckConstraint("length(trim(content)) > 0", name="ck_recruitment_message_not_empty"),
        Index(
            "ix_recruitment_messages_thread_created",
            "vacancy_id",
            "student_id",
            "created_at",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(
        ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    sender_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class AcademicVerification(TimestampMixin, Base):
    __tablename__ = "academic_verifications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDIENTE','VERIFICADA','OBSERVADA','RECHAZADA')",
            name="ck_academic_verification_status",
        ),
        Index("ix_academic_verification_student_status", "student_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDIENTE", server_default="PENDIENTE"
    )
    notes: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
