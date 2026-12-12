from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.enums import UserRole
from app.models.identity import User
from app.schemas.assignment_decisions import (
    AssignmentDecisionCreate,
    AssignmentDecisionResponse,
    CompanyAssignmentsPage,
)
from app.security.dependencies import require_roles
from app.services.assignment_decisions import (
    list_rejection_incidents,
    list_company_assignments,
    submit_assignment_decision,
)

router = APIRouter()


@router.get("/rejection-incidents")
def read_rejection_incidents(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.COORDINATOR)),
) -> dict:
    return list_rejection_incidents(db, limit=limit, offset=offset)


@router.post(
    "/optimization-assignments/{assignment_id}/decision",
    response_model=AssignmentDecisionResponse,
)
def create_assignment_decision(
    assignment_id: int,
    payload: AssignmentDecisionCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.COORDINATOR,
            UserRole.COMPANY,
            UserRole.STUDENT,
        )
    ),
) -> AssignmentDecisionResponse:
    return submit_assignment_decision(db, assignment_id, payload, actor=actor)


@router.get(
    "/portal/company/assignments",
    response_model=CompanyAssignmentsPage,
)
def read_company_assignments(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.COMPANY)),
) -> CompanyAssignmentsPage:
    return list_company_assignments(
        db,
        actor=actor,
        limit=limit,
        offset=offset,
    )
