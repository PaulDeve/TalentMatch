from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.enums import UserRole
from app.models.identity import User
from app.schemas.academic import (
    CompetencyResponse,
    StudentCompetencyResponse,
    StudentSelfCompetencyCreate,
    StudentSelfProfileUpdate,
    StudentSelfCompetencyUpdate,
    StudentResponse,
)
from app.schemas.portal import StudentPortalResponse
from app.security.dependencies import require_roles
from app.services.student_portal import (
    get_student_portal,
    list_available_competencies,
    submit_student_competency,
    update_student_competency,
    update_student_profile,
)

router = APIRouter()


@router.get("/portal/student", response_model=StudentPortalResponse)
def read_student_portal(
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.STUDENT)),
) -> StudentPortalResponse:
    return get_student_portal(db, actor=actor)


@router.patch("/portal/student/profile", response_model=StudentResponse)
def patch_student_profile(
    payload: StudentSelfProfileUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.STUDENT)),
) -> StudentResponse:
    update_student_profile(db, actor=actor, payload=payload)
    return get_student_portal(db, actor=actor).profile


@router.get("/portal/competencies", response_model=list[CompetencyResponse])
def read_available_competencies(
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(UserRole.STUDENT)),
) -> list[CompetencyResponse]:
    return list_available_competencies(db)


@router.post(
    "/portal/student/competencies",
    response_model=StudentCompetencyResponse,
    status_code=201,
)
def add_own_competency(
    payload: StudentSelfCompetencyCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.STUDENT)),
) -> StudentCompetencyResponse:
    return submit_student_competency(db, actor=actor, payload=payload)


@router.patch(
    "/portal/student/competencies/{assessment_id}",
    response_model=StudentCompetencyResponse,
)
def patch_own_competency(
    assessment_id: int,
    payload: StudentSelfCompetencyUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.STUDENT)),
) -> StudentCompetencyResponse:
    return update_student_competency(
        db,
        actor=actor,
        assessment_id=assessment_id,
        payload=payload,
    )
