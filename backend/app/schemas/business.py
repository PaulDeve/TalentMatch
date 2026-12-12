from datetime import date, datetime
from decimal import Decimal
from typing import Self

from pydantic import EmailStr, Field, field_validator, model_validator

from app.models.enums import VacancyStatus
from app.schemas.academic import AcademicRequest


class CompanyCreate(AcademicRequest):
    commercial_name: str = Field(min_length=1, max_length=180)
    legal_name: str | None = Field(default=None, max_length=220)
    tax_id: str | None = Field(default=None, min_length=1, max_length=32)
    sector: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=120)
    institutional_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    contact_name: str | None = Field(default=None, max_length=160)
    description: str | None = None

    @field_validator("commercial_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("El nombre comercial es obligatorio.")
        return normalized

    @field_validator("tax_id", "sector", "address", "city", "phone", "contact_name")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("institutional_email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().lower() if value is not None else None


class CompanyUpdate(AcademicRequest):
    commercial_name: str | None = Field(default=None, min_length=1, max_length=180)
    legal_name: str | None = Field(default=None, max_length=220)
    tax_id: str | None = Field(default=None, max_length=32)
    sector: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=120)
    institutional_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    contact_name: str | None = Field(default=None, max_length=160)
    description: str | None = None
    is_active: bool | None = None

    @field_validator("commercial_name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            raise ValueError("El nombre comercial no puede estar vacío.")
        return value.strip()

    @field_validator("tax_id", "sector", "address", "city", "phone", "contact_name")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("institutional_email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().lower() if value is not None else None


class CompanyResponse(AcademicRequest):
    id: int
    commercial_name: str
    legal_name: str | None
    tax_id: str | None
    sector: str | None
    address: str | None
    city: str | None
    institutional_email: EmailStr | None
    phone: str | None
    contact_name: str | None
    description: str | None
    is_active: bool


class CompanyUserCreate(AcademicRequest):
    user_id: int = Field(gt=0)
    is_company_admin: bool = False


class CompanyUserResponse(AcademicRequest):
    id: int
    company_id: int
    user_id: int
    email: EmailStr
    display_name: str
    is_company_admin: bool


class VacancyCompetencyInput(AcademicRequest):
    competency_id: int = Field(gt=0)
    minimum_score: Decimal = Field(ge=0, le=100, decimal_places=2)
    weight_percent: Decimal = Field(ge=0, le=100, decimal_places=4)
    is_mandatory: bool = False
    alternative_group: str | None = Field(default=None, max_length=64)

    @field_validator("alternative_group")
    @classmethod
    def normalize_alternative_group(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class VacancyRequirementInput(AcademicRequest):
    requirement_type: str = Field(min_length=1, max_length=48)
    description: str = Field(min_length=1, max_length=500)
    is_mandatory: bool = True
    alternative_group: str | None = Field(default=None, max_length=64)

    @field_validator("requirement_type", "description")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("El requisito no puede estar vacío.")
        return normalized

    @field_validator("alternative_group")
    @classmethod
    def normalize_alternative_group(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class VacancyCreate(AcademicRequest):
    company_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=1, max_length=180)
    professional_area: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1)
    capacity: int = Field(gt=0)
    career_ids: list[int] = Field(min_length=1)
    minimum_semester: int | None = Field(default=None, ge=1)
    minimum_average: Decimal | None = Field(default=None, ge=0, le=100)
    experience_required: bool = False
    modality: str | None = Field(default=None, max_length=32)
    schedule: str | None = Field(default=None, max_length=160)
    duration_weeks: int | None = Field(default=None, gt=0)
    available_from: date | None = None
    available_until: date | None = None
    competencies: list[VacancyCompetencyInput] = Field(default_factory=list)
    requirements: list[VacancyRequirementInput] = Field(default_factory=list)

    @field_validator("title", "professional_area", "description")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Este campo es obligatorio.")
        return normalized

    @field_validator("career_ids")
    @classmethod
    def unique_careers(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("No se permiten carreras duplicadas.")
        return value

    @field_validator("competencies")
    @classmethod
    def unique_competencies(cls, value: list[VacancyCompetencyInput]) -> list[VacancyCompetencyInput]:
        ids = [item.competency_id for item in value]
        if len(set(ids)) != len(ids):
            raise ValueError("No se permiten competencias duplicadas.")
        return value

    @model_validator(mode="after")
    def validate_date_order(self) -> Self:
        if self.available_from and self.available_until and self.available_until < self.available_from:
            raise ValueError("La fecha de cierre debe ser posterior o igual a la fecha de inicio.")
        return self


class VacancyUpdate(AcademicRequest):
    title: str | None = Field(default=None, min_length=1, max_length=180)
    professional_area: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, min_length=1)
    capacity: int | None = Field(default=None, gt=0)
    career_ids: list[int] | None = None
    minimum_semester: int | None = Field(default=None, ge=1)
    minimum_average: Decimal | None = Field(default=None, ge=0, le=100)
    experience_required: bool | None = None
    modality: str | None = Field(default=None, max_length=32)
    schedule: str | None = Field(default=None, max_length=160)
    duration_weeks: int | None = Field(default=None, gt=0)
    available_from: date | None = None
    available_until: date | None = None
    status: VacancyStatus | None = None
    competencies: list[VacancyCompetencyInput] | None = None
    requirements: list[VacancyRequirementInput] | None = None

    @field_validator("title", "professional_area", "description")
    @classmethod
    def normalize_required_text(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            raise ValueError("Este campo no puede estar vacío.")
        return value.strip()

    @field_validator("career_ids")
    @classmethod
    def unique_careers(cls, value: list[int] | None) -> list[int] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("No se permiten carreras duplicadas.")
        return value

    @field_validator("competencies")
    @classmethod
    def unique_competencies(
        cls, value: list[VacancyCompetencyInput] | None
    ) -> list[VacancyCompetencyInput] | None:
        if value is not None:
            ids = [item.competency_id for item in value]
            if len(set(ids)) != len(ids):
                raise ValueError("No se permiten competencias duplicadas.")
        return value


class VacancyCompetencyResponse(AcademicRequest):
    competency_id: int
    code: str
    name: str
    minimum_score: Decimal
    weight_percent: Decimal
    is_mandatory: bool
    alternative_group: str | None


class VacancyRequirementResponse(AcademicRequest):
    id: int
    requirement_type: str
    description: str
    is_mandatory: bool
    alternative_group: str | None


class VacancyResponse(AcademicRequest):
    id: int
    company_id: int
    company_name: str
    title: str
    professional_area: str
    description: str
    capacity: int
    career_ids: list[int]
    careers: list[str]
    minimum_semester: int | None
    minimum_average: Decimal | None
    experience_required: bool
    modality: str | None
    schedule: str | None
    duration_weeks: int | None
    available_from: date | None
    available_until: date | None
    published_at: datetime | None
    status: VacancyStatus
    competencies: list[VacancyCompetencyResponse]
    requirements: list[VacancyRequirementResponse]
