from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.enums import AcademicStatus, CompetencyCategory, UserRole, ValidationStatus
from app.models.identity import User
from app.schemas.academic import (
    CareerCreate,
    CareerResponse,
    CareerUpdate,
    CompetencyCreate,
    CompetencyResponse,
    CompetencyUpdate,
    PageResponse,
    StudentCompetencyCreate,
    StudentCompetencyResponse,
    StudentCompetencyReview,
    StudentAccountLinkRequest,
    StudentCreate,
    StudentEvidenceResponse,
    StudentResponse,
    StudentUpdate,
)
from app.security.dependencies import require_roles
from app.services import academic

router = APIRouter()
ACADEMIC_STAFF = (UserRole.ADMIN, UserRole.COORDINATOR)
BUSINESS_READ_ROLES = (*ACADEMIC_STAFF, UserRole.COMPANY)


def _student_response(student, career_name: str) -> StudentResponse:
    return StudentResponse(
        id=student.id,
        code=student.code,
        career_id=student.career_id,
        career_name=career_name,
        first_name=student.first_name,
        last_name=student.last_name,
        email=student.email,
        professional_summary=student.professional_summary,
        semester=student.semester,
        academic_status=student.academic_status,
        weighted_average=student.weighted_average,
        credits_approved=student.credits_approved,
        is_eligible=student.is_eligible,
        availability_hours_per_week=student.availability_hours_per_week,
        preferred_modality=student.preferred_modality,
        has_portal_account=student.user_id is not None,
    )


@router.get("/careers", response_model=PageResponse[CareerResponse])
def read_careers(
    search: str | None = Query(default=None, max_length=120),
    active_only: bool = True,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*BUSINESS_READ_ROLES)),
) -> PageResponse[CareerResponse]:
    items, total = academic.list_careers(
        db, limit=limit, offset=offset, search=search, active_only=active_only
    )
    return PageResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/public/careers", response_model=list[CareerResponse])
def read_public_careers(db: Session = Depends(get_db)) -> list[CareerResponse]:
    items, _total = academic.list_careers(
        db,
        limit=100,
        offset=0,
        search=None,
        active_only=True,
    )
    return [CareerResponse.model_validate(item, from_attributes=True) for item in items]


@router.get("/careers/{career_id}", response_model=CareerResponse)
def read_career(
    career_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*BUSINESS_READ_ROLES)),
) -> CareerResponse:
    return academic.get_career_by_id(db, career_id)


@router.post("/careers", response_model=CareerResponse, status_code=status.HTTP_201_CREATED)
def create_career(
    payload: CareerCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> CareerResponse:
    return academic.create_career(db, payload, actor=actor)


@router.patch("/careers/{career_id}", response_model=CareerResponse)
def update_career(
    career_id: int,
    payload: CareerUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> CareerResponse:
    return academic.update_career(db, career_id, payload, actor=actor)


@router.get("/competencies", response_model=PageResponse[CompetencyResponse])
def read_competencies(
    search: str | None = Query(default=None, max_length=120),
    category: CompetencyCategory | None = None,
    active_only: bool = True,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*BUSINESS_READ_ROLES)),
) -> PageResponse[CompetencyResponse]:
    items, total = academic.list_competencies(
        db,
        limit=limit,
        offset=offset,
        search=search,
        category=category,
        active_only=active_only,
    )
    return PageResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/competencies/{competency_id}", response_model=CompetencyResponse)
def read_competency(
    competency_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*BUSINESS_READ_ROLES)),
) -> CompetencyResponse:
    return academic.get_competency_by_id(db, competency_id)


@router.post("/competencies", response_model=CompetencyResponse, status_code=status.HTTP_201_CREATED)
def create_competency(
    payload: CompetencyCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> CompetencyResponse:
    return academic.create_competency(db, payload, actor=actor)


@router.patch("/competencies/{competency_id}", response_model=CompetencyResponse)
def update_competency(
    competency_id: int,
    payload: CompetencyUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> CompetencyResponse:
    return academic.update_competency(db, competency_id, payload, actor=actor)


@router.get("/students", response_model=PageResponse[StudentResponse])
def read_students(
    search: str | None = Query(default=None, max_length=120),
    career_id: int | None = Query(default=None, gt=0),
    academic_status: AcademicStatus | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> PageResponse[StudentResponse]:
    items, total = academic.list_students(
        db,
        limit=limit,
        offset=offset,
        search=search,
        career_id=career_id,
        academic_status=academic_status,
    )
    return PageResponse(
        items=[_student_response(student, name) for student, name in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/students/{student_id}", response_model=StudentResponse)
def read_student(
    student_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> StudentResponse:
    student, career_name = academic.get_student(db, student_id)
    return _student_response(student, career_name)


@router.post("/students", response_model=StudentResponse, status_code=status.HTTP_201_CREATED)
def create_student(
    payload: StudentCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> StudentResponse:
    student = academic.create_student(db, payload, actor=actor)
    career = academic.get_career_by_id(db, student.career_id)
    return _student_response(student, career.name)


@router.patch("/students/{student_id}", response_model=StudentResponse)
def update_student(
    student_id: int,
    payload: StudentUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> StudentResponse:
    academic.update_student(db, student_id, payload, actor=actor)
    student, career_name = academic.get_student(db, student_id)
    return _student_response(student, career_name)


@router.patch("/students/{student_id}/portal-account", response_model=StudentResponse)
def link_student_portal_account(
    student_id: int,
    payload: StudentAccountLinkRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN)),
) -> StudentResponse:
    student = academic.link_student_portal_account(
        db,
        student_id,
        user_email=str(payload.user_email) if payload.user_email is not None else None,
        actor=actor,
    )
    _, career_name = academic.get_student(db, student.id)
    return _student_response(student, career_name)


def _student_competency_response(item) -> StudentCompetencyResponse:
    assessment, competency, evidence = item
    return StudentCompetencyResponse(
        id=assessment.id,
        competency_id=competency.id,
        competency_code=competency.code,
        competency_name=competency.name,
        category=competency.category,
        score=assessment.score,
        source=assessment.source,
        validation_status=assessment.validation_status,
        assessed_at=assessment.assessed_at,
        evidence=[
            StudentEvidenceResponse(
                id=record.id,
                evidence_type=record.evidence_type,
                description=record.description,
                uri=record.uri,
                validation_status=record.validation_status,
            )
            for record in evidence
        ],
    )


@router.get(
    "/students/{student_id}/competencies",
    response_model=list[StudentCompetencyResponse],
)
def read_student_competencies(
    student_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> list[StudentCompetencyResponse]:
    return [
        _student_competency_response(item)
        for item in academic.list_student_competencies(db, student_id)
    ]


@router.post(
    "/students/{student_id}/competencies",
    response_model=StudentCompetencyResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_student_competency(
    student_id: int,
    payload: StudentCompetencyCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> StudentCompetencyResponse:
    assessment = academic.add_student_competency(db, student_id, payload, actor=actor)
    items = academic.list_student_competencies(db, student_id)
    matching = next(item for item in items if item[0].id == assessment.id)
    return _student_competency_response(matching)


@router.post(
    "/students/{student_id}/competencies/{assessment_id}/review",
    response_model=StudentCompetencyResponse,
)
def review_student_competency(
    student_id: int,
    assessment_id: int,
    payload: StudentCompetencyReview,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*ACADEMIC_STAFF)),
) -> StudentCompetencyResponse:
    assessment = academic.review_student_competency(
        db,
        student_id,
        assessment_id,
        score=payload.score,
        validation_status=payload.validation_status,
        actor=actor,
    )
    items = academic.list_student_competencies(db, student_id)
    matching = next(item for item in items if item[0].id == assessment.id)
    return _student_competency_response(matching)
