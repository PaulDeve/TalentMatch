from datetime import date
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import CallStatus


class CallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CallCreate(CallRequest):
    name: str = Field(min_length=1, max_length=160)
    academic_period: str = Field(min_length=1, max_length=32)
    opens_on: date
    closes_on: date
    description: str | None = Field(default=None, max_length=1000)
    student_ids: list[int] = Field(default_factory=list, max_length=1000)
    vacancy_ids: list[int] = Field(default_factory=list, max_length=1000)

    @field_validator("name", "academic_period")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Este campo es obligatorio.")
        return normalized

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("student_ids", "vacancy_ids")
    @classmethod
    def unique_participants(cls, value: list[int]) -> list[int]:
        if any(identifier <= 0 for identifier in value):
            raise ValueError("Los identificadores deben ser positivos.")
        if len(set(value)) != len(value):
            raise ValueError("No se permiten participantes duplicados.")
        return value

    @model_validator(mode="after")
    def validate_date_order(self) -> Self:
        if self.closes_on < self.opens_on:
            raise ValueError("La fecha de cierre debe ser igual o posterior a la fecha de inicio.")
        return self


class CallUpdate(CallRequest):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    academic_period: str | None = Field(default=None, min_length=1, max_length=32)
    opens_on: date | None = None
    closes_on: date | None = None
    description: str | None = Field(default=None, max_length=1000)
    student_ids: list[int] | None = Field(default=None, max_length=1000)
    vacancy_ids: list[int] | None = Field(default=None, max_length=1000)
    status: CallStatus | None = None

    @field_validator("name", "academic_period")
    @classmethod
    def normalize_required_text(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            raise ValueError("Este campo no puede estar vacío.")
        return value.strip()

    @field_validator("student_ids", "vacancy_ids")
    @classmethod
    def unique_participants(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(identifier <= 0 for identifier in value):
            raise ValueError("Los identificadores deben ser positivos.")
        if len(set(value)) != len(value):
            raise ValueError("No se permiten participantes duplicados.")
        return value


class CallResponse(CallRequest):
    id: int
    name: str
    academic_period: str
    opens_on: date
    closes_on: date
    status: CallStatus
    description: str | None
    student_ids: list[int]
    student_labels: list[str]
    vacancy_ids: list[int]
    vacancy_labels: list[str]
    available_vacancy_ids: list[int]


