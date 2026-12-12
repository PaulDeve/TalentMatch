import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.enums import UserRole
from app.schemas.business import CompanyCreate


class LoginRequest(BaseModel):
    identifier: str | None = None
    email: str | None = None
    username: str | None = None
    password: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def resolve_identifier(self) -> "LoginRequest":
        identifier = self.identifier or self.email or self.username
        if identifier is None or not identifier.strip():
            raise ValueError("Ingrese su correo electrónico o nombre de usuario.")
        self.identifier = identifier.strip()
        return self

    @field_validator("identifier", "email", "username")
    @classmethod
    def normalize_identifier(cls, value: str | None) -> str | None:
        return value.strip().lower() if value is not None else None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class UserCreateRequest(BaseModel):
    username: str | None = None
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=160)
    roles: list[UserRole] = Field(min_length=1, max_length=4)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not normalized:
            raise ValueError("El nombre de usuario no puede estar vacío.")
        if len(normalized) < 3 or len(normalized) > 64:
            raise ValueError("El nombre de usuario debe tener entre 3 y 64 caracteres.")
        if re.fullmatch(r"[a-z0-9._-]+", normalized) is None:
            raise ValueError("Use solo letras, números, punto, guion y guion bajo.")
        return normalized

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("El nombre visible no puede estar vacío")
        return normalized

    @field_validator("roles")
    @classmethod
    def ensure_unique_roles(cls, value: list[UserRole]) -> list[UserRole]:
        if len(set(value)) != len(value):
            raise ValueError("No se permiten roles duplicados")
        return value


class StudentRegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=120)
    career_id: int = Field(gt=0)
    semester: int = Field(ge=1)
    professional_summary: str | None = Field(default=None, max_length=4000)
    availability_hours_per_week: Decimal | None = Field(default=None, ge=0, le=168)
    preferred_modality: str | None = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("first_name", "last_name")
    @classmethod
    def normalize_required_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Este campo es obligatorio.")
        return normalized

    @field_validator("professional_summary", "preferred_modality")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class CompanyRegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=160)
    company: CompanyCreate

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("El nombre de contacto es obligatorio.")
        return normalized


class UserResponse(BaseModel):
    id: int
    username: str
    email: EmailStr
    display_name: str
    is_active: bool
    roles: list[UserRole]


class UserStatusRequest(BaseModel):
    is_active: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class UserListResponse(BaseModel):
    items: list[UserResponse]
    total: int
    limit: int
    offset: int
