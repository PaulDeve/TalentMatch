from datetime import datetime
from decimal import Decimal

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.academic import AcademicRequest


class ApplicationCreate(AcademicRequest):
    cover_letter: str | None = Field(default=None, max_length=4000)


class ApplicationDecision(AcademicRequest):
    status: str
    notes: str | None = Field(default=None, max_length=4000)


class InvitationCreate(AcademicRequest):
    student_id: int = Field(gt=0)
    expires_at: datetime | None = None
    company_note: str | None = Field(default=None, max_length=4000)


class InvitationDecision(AcademicRequest):
    status: str
    notes: str | None = Field(default=None, max_length=4000)


class LinkageDecision(AcademicRequest):
    status: Literal["ACEPTADA_ESTUDIANTE", "RECHAZADA_ESTUDIANTE"]
    notes: str | None = Field(default=None, max_length=4000)


class RecruitmentChatMessageCreate(AcademicRequest):
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content", mode="before")
    @classmethod
    def strip_message(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("El mensaje no puede estar vacío.")
        return value.strip()


class RecruitmentChatMessageResponse(AcademicRequest):
    id: int
    vacancy_id: int
    student_id: int
    sender_user_id: int
    sender_name: str
    content: str
    created_at: datetime


class RecruitmentChatThreadResponse(AcademicRequest):
    vacancy_id: int
    student_id: int
    can_send: bool
    messages: list[RecruitmentChatMessageResponse]


class VacancyRecommendation(AcademicRequest):
    vacancy_id: int
    company_id: int
    company_name: str
    title: str
    professional_area: str
    compatibility_score: Decimal
    eligible: bool
    provisional: bool
    matched: list[str]
    missing: list[str]
    reasons: list[str]


class StudentRecommendation(AcademicRequest):
    student_id: int
    code: str
    name: str
    career_name: str
    semester: int
    compatibility_score: Decimal
    eligible: bool
    provisional: bool
    matched: list[str]
    missing: list[str]
    reasons: list[str]


class ApplicationResponse(AcademicRequest):
    id: int
    vacancy_id: int
    student_id: int
    compatibility_score: Decimal
    explanation: str | None
    cover_letter: str | None
    status: str
    company_note: str | None
    responded_at: datetime | None
    created_at: datetime


class InvitationResponse(AcademicRequest):
    id: int
    vacancy_id: int
    student_id: int
    company_id: int
    compatibility_score: Decimal
    explanation: str | None
    status: str
    student_note: str | None
    company_note: str | None
    expires_at: datetime | None
    responded_at: datetime | None
    created_at: datetime


class LinkageResponse(AcademicRequest):
    id: int
    vacancy_id: int
    student_id: int
    company_id: int
    compatibility_score: Decimal
    status: str
    application_id: int | None
    invitation_id: int | None
    confirmed_at: datetime | None
    notes: str | None
