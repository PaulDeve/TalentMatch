from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.enums import UserRole, VacancyStatus
from app.models.identity import User
from app.models.participation import Vacancy
from app.schemas.academic import PageResponse
from app.schemas.business import (
    CompanyCreate,
    CompanyResponse,
    CompanyUpdate,
    CompanyUserCreate,
    CompanyUserResponse,
    VacancyCompetencyResponse,
    VacancyCreate,
    VacancyRequirementResponse,
    VacancyResponse,
    VacancyUpdate,
)
from app.security.dependencies import require_roles
from app.services import business

router = APIRouter()
STAFF_ROLES = (UserRole.ADMIN, UserRole.COORDINATOR)
BUSINESS_ROLES = (*STAFF_ROLES, UserRole.COMPANY)


def _vacancy_response(vacancy: Vacancy) -> VacancyResponse:
    careers = sorted(vacancy.careers, key=lambda career: (career.name, career.id))
    competency_requirements = sorted(
        vacancy.competency_requirements,
        key=lambda item: (item.competency.name, item.competency_id),
    )
    requirements = sorted(vacancy.requirements, key=lambda item: item.id)
    return VacancyResponse(
        id=vacancy.id,
        company_id=vacancy.company_id,
        company_name=vacancy.company.commercial_name,
        title=vacancy.title,
        professional_area=vacancy.professional_area,
        description=vacancy.description,
        capacity=vacancy.capacity,
        career_ids=[career.id for career in careers],
        careers=[career.name for career in careers],
        minimum_semester=vacancy.minimum_semester,
        minimum_average=vacancy.minimum_average,
        experience_required=vacancy.experience_required,
        modality=vacancy.modality,
        schedule=vacancy.schedule,
        duration_weeks=vacancy.duration_weeks,
        available_from=vacancy.available_from,
        available_until=vacancy.available_until,
        published_at=vacancy.published_at,
        status=vacancy.status,
        competencies=[
            VacancyCompetencyResponse(
                competency_id=item.competency_id,
                code=item.competency.code,
                name=item.competency.name,
                minimum_score=item.minimum_score,
                weight_percent=item.weight * 100,
                is_mandatory=item.is_mandatory,
                alternative_group=item.alternative_group,
            )
            for item in competency_requirements
        ],
        requirements=[
            VacancyRequirementResponse(
                id=item.id,
                requirement_type=item.requirement_type,
                description=item.description,
                is_mandatory=item.is_mandatory,
                alternative_group=item.alternative_group,
            )
            for item in requirements
        ],
    )


@router.get("/companies", response_model=PageResponse[CompanyResponse])
def read_companies(
    search: str | None = Query(default=None, max_length=120),
    sector: str | None = Query(default=None, max_length=120),
    active_only: bool = True,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*BUSINESS_ROLES)),
) -> PageResponse[CompanyResponse]:
    items, total = business.list_companies(
        db,
        actor,
        limit=limit,
        offset=offset,
        search=search,
        sector=sector,
        active_only=active_only,
    )
    return PageResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/companies/{company_id}", response_model=CompanyResponse)
def read_company(
    company_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*BUSINESS_ROLES)),
) -> CompanyResponse:
    return business.get_company(db, company_id, actor)


@router.post("/companies", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
def create_company(
    payload: CompanyCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*STAFF_ROLES)),
) -> CompanyResponse:
    return business.create_company(db, payload, actor=actor)


@router.patch("/companies/{company_id}", response_model=CompanyResponse)
def update_company(
    company_id: int,
    payload: CompanyUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*BUSINESS_ROLES)),
) -> CompanyResponse:
    return business.update_company(db, company_id, payload, actor=actor)


@router.post(
    "/companies/{company_id}/users",
    status_code=status.HTTP_201_CREATED,
)
def add_company_user(
    company_id: int,
    payload: CompanyUserCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN)),
) -> dict[str, int | bool]:
    membership = business.add_company_user(db, company_id, payload, actor=actor)
    return {
        "id": membership.id,
        "company_id": membership.company_id,
        "user_id": membership.user_id,
        "is_company_admin": membership.is_company_admin,
    }


@router.get(
    "/companies/{company_id}/users",
    response_model=list[CompanyUserResponse],
)
def read_company_users(
    company_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN)),
) -> list[CompanyUserResponse]:
    memberships = business.list_company_users(db, company_id, actor=actor)
    return [
        CompanyUserResponse(
            id=membership.id,
            company_id=membership.company_id,
            user_id=membership.user_id,
            email=membership.user.email,
            display_name=membership.user.display_name,
            is_company_admin=membership.is_company_admin,
        )
        for membership in memberships
    ]


@router.delete("/companies/{company_id}/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_company_user(
    company_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN)),
) -> Response:
    business.remove_company_user(db, company_id, user_id, actor=actor)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/vacancies", response_model=PageResponse[VacancyResponse])
def read_vacancies(
    company_id: int | None = Query(default=None, gt=0),
    career_id: int | None = Query(default=None, gt=0),
    vacancy_status: VacancyStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*BUSINESS_ROLES)),
) -> PageResponse[VacancyResponse]:
    items, total = business.list_vacancies(
        db,
        actor,
        limit=limit,
        offset=offset,
        company_id=company_id,
        career_id=career_id,
        status_filter=vacancy_status,
        search=search,
    )
    return PageResponse(
        items=[_vacancy_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/vacancies/{vacancy_id}", response_model=VacancyResponse)
def read_vacancy(
    vacancy_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*BUSINESS_ROLES)),
) -> VacancyResponse:
    return _vacancy_response(business.get_vacancy(db, vacancy_id, actor))


@router.post("/vacancies", response_model=VacancyResponse, status_code=status.HTTP_201_CREATED)
def create_vacancy(
    payload: VacancyCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*BUSINESS_ROLES)),
) -> VacancyResponse:
    return _vacancy_response(business.create_vacancy(db, payload, actor=actor))


@router.patch("/vacancies/{vacancy_id}", response_model=VacancyResponse)
def update_vacancy(
    vacancy_id: int,
    payload: VacancyUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*BUSINESS_ROLES)),
) -> VacancyResponse:
    return _vacancy_response(
        business.update_vacancy(db, vacancy_id, payload, actor=actor)
    )
