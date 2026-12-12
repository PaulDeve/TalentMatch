from datetime import date
from decimal import Decimal
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.enums import AcademicStatus, CompetencyCategory, ValidationStatus


class AcademicRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CareerCreate(AcademicRequest):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=160)
    faculty: str | None = Field(default=None, max_length=160)
    professional_school: str | None = Field(default=None, max_length=160)
    description: str | None = None

    @field_validator("code", "name", mode="before")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("El campo es obligatorio.")
        return value.strip()


class CareerUpdate(AcademicRequest):
    code: str | None = Field(default=None, min_length=1, max_length=32)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    faculty: str | None = Field(default=None, max_length=160)
    professional_school: str | None = Field(default=None, max_length=160)
    description: str | None = None
    is_active: bool | None = None


class CareerResponse(BaseModel):
    id: int
    code: str
    name: str
    faculty: str | None
    professional_school: str | None
    description: str | None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class CompetencyCreate(AcademicRequest):
    code: str = Field(min_length=1, max_length=48)
    name: str = Field(min_length=1, max_length=120)
    category: CompetencyCategory
    description: str | None = None

    @field_validator("code", "name", mode="before")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("El campo es obligatorio.")
        return value.strip()


class CompetencyUpdate(AcademicRequest):
    code: str | None = Field(default=None, min_length=1, max_length=48)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: CompetencyCategory | None = None
    description: str | None = None
    is_active: bool | None = None


class CompetencyResponse(BaseModel):
    id: int
    code: str
    name: str
    category: CompetencyCategory
    description: str | None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class StudentCreate(AcademicRequest):
    code: str = Field(min_length=1, max_length=48)
    career_id: int = Field(gt=0)
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    professional_summary: str | None = Field(default=None, max_length=4000)
    semester: int = Field(ge=1)
    academic_status: AcademicStatus = AcademicStatus.ACTIVE
    credits_approved: int = Field(default=0, ge=0)
    availability_hours_per_week: Decimal | None = Field(default=None, ge=0, le=168)
    preferred_modality: str | None = Field(default=None, max_length=32)

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("El código es obligatorio.")
        return value.strip()

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().lower() if value is not None else None

    @field_validator("first_name", "last_name", "preferred_modality", "professional_summary")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class StudentUpdate(AcademicRequest):
    career_id: int | None = Field(default=None, gt=0)
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    professional_summary: str | None = Field(default=None, max_length=4000)
    semester: int | None = Field(default=None, ge=1)
    academic_status: AcademicStatus | None = None
    credits_approved: int | None = Field(default=None, ge=0)
    availability_hours_per_week: Decimal | None = Field(default=None, ge=0, le=168)
    preferred_modality: str | None = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().lower() if value is not None else None

    @field_validator("first_name", "last_name", "preferred_modality", "professional_summary")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class StudentResponse(BaseModel):
    id: int
    code: str
    career_id: int
    career_name: str
    first_name: str | None
    last_name: str | None
    email: EmailStr | None
    professional_summary: str | None
    semester: int
    academic_status: AcademicStatus
    weighted_average: Decimal | None
    credits_approved: int
    is_eligible: bool
    availability_hours_per_week: Decimal | None
    preferred_modality: str | None
    has_portal_account: bool


class StudentAccountLinkRequest(AcademicRequest):
    user_email: EmailStr | None

    @field_validator("user_email")
    @classmethod
    def normalize_user_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().lower() if value is not None else None


class StudentCompetencyCreate(AcademicRequest):
    competency_id: int = Field(gt=0)
    score: Decimal | None = Field(default=None, ge=0, le=100)
    source: str = Field(min_length=1, max_length=80)
    assessed_at: date | None = None
    evidence_type: str = Field(min_length=1, max_length=64)
    evidence_description: str = Field(min_length=1, max_length=4000)
    evidence_uri: str | None = Field(default=None, max_length=1024)

    @model_validator(mode="after")
    def score_requires_evidence(self) -> "StudentCompetencyCreate":
        if self.score is not None and not self.evidence_description.strip():
            raise ValueError("Una puntuación requiere evidencia documentada.")
        return self

    @field_validator("source", "evidence_type", "evidence_description")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Este campo es obligatorio.")
        return value.strip()


class StudentSelfProfileUpdate(AcademicRequest):
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    professional_summary: str | None = Field(default=None, max_length=4000)
    availability_hours_per_week: Decimal | None = Field(default=None, ge=0, le=168)
    preferred_modality: str | None = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().lower() if value is not None else None

    @field_validator(
        "first_name",
        "last_name",
        "professional_summary",
        "preferred_modality",
    )
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class StudentSelfCompetencyCreate(AcademicRequest):
    competency_id: int = Field(gt=0)
    score: Decimal | None = Field(default=None, ge=0, le=100)
    assessed_at: date | None = None
    evidence_type: str = Field(min_length=1, max_length=64)
    evidence_description: str = Field(min_length=1, max_length=4000)
    evidence_uri: str | None = Field(default=None, max_length=1024)

    @field_validator("evidence_type", "evidence_description")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Este campo es obligatorio.")
        return value.strip()


class StudentSelfCompetencyUpdate(AcademicRequest):
    score: Decimal | None = Field(default=None, ge=0, le=100)
    assessed_at: date | None = None
    evidence_type: str = Field(min_length=1, max_length=64)
    evidence_description: str = Field(min_length=1, max_length=4000)
    evidence_uri: str | None = Field(default=None, max_length=1024)

    @field_validator("evidence_type", "evidence_description")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Este campo es obligatorio.")
        return value.strip()


class StudentCompetencyReview(AcademicRequest):
    score: Decimal = Field(ge=0, le=100)
    validation_status: ValidationStatus

    @model_validator(mode="after")
    def only_verified_or_rejected(self) -> "StudentCompetencyReview":
        if self.validation_status not in {ValidationStatus.VERIFIED, ValidationStatus.REJECTED}:
            raise ValueError("La revisión debe verificar o rechazar la competencia.")
        return self


class StudentEvidenceResponse(BaseModel):
    id: int
    evidence_type: str
    description: str
    uri: str | None
    validation_status: ValidationStatus


class StudentCompetencyResponse(BaseModel):
    id: int
    competency_id: int
    competency_code: str
    competency_name: str
    category: CompetencyCategory
    score: Decimal | None
    source: str
    validation_status: ValidationStatus
    assessed_at: date | None
    evidence: list[StudentEvidenceResponse]


T = TypeVar("T")


class PageResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int
