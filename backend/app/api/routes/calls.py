from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.calls import Call
from app.models.enums import CallStatus, UserRole, VacancyStatus
from app.models.identity import User
from app.schemas.academic import PageResponse
from app.schemas.calls import CallCreate, CallResponse, CallUpdate
from app.schemas.matching import MatchingRequest, MatchingResponse, MatchingRunSummary
from app.security.dependencies import require_roles
from app.services import calls, matching

router = APIRouter()
CALL_STAFF = (UserRole.ADMIN, UserRole.COORDINATOR)


def _call_response(call: Call) -> CallResponse:
    students = sorted(call.students, key=lambda student: (student.code, student.id))
    vacancies = sorted(call.vacancies, key=lambda vacancy: (vacancy.title, vacancy.id))
    return CallResponse(
        id=call.id,
        name=call.name,
        academic_period=call.academic_period,
        opens_on=call.opens_on,
        closes_on=call.closes_on,
        status=call.status,
        description=call.description,
        student_ids=[student.id for student in students],
        student_labels=[
            f"{student.code} · {' '.join(part for part in (student.first_name, student.last_name) if part)}".strip(" ·")
            for student in students
        ],
        vacancy_ids=[vacancy.id for vacancy in vacancies],
        vacancy_labels=[f"{vacancy.company.commercial_name} · {vacancy.title}" for vacancy in vacancies],
        available_vacancy_ids=[
            vacancy.id
            for vacancy in vacancies
            if vacancy.status == VacancyStatus.OPEN and vacancy.company.is_active
        ],
    )


@router.get("/calls", response_model=PageResponse[CallResponse])
def read_calls(
    search: str | None = Query(default=None, max_length=120),
    call_status: CallStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*CALL_STAFF)),
) -> PageResponse[CallResponse]:
    items, total = calls.list_calls(
        db,
        limit=limit,
        offset=offset,
        status_filter=call_status,
        search=search,
    )
    return PageResponse(
        items=[_call_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/calls/{call_id}", response_model=CallResponse)
def read_call(
    call_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*CALL_STAFF)),
) -> CallResponse:
    return _call_response(calls.get_call(db, call_id))


@router.post("/calls", response_model=CallResponse, status_code=status.HTTP_201_CREATED)
def create_call(
    payload: CallCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*CALL_STAFF)),
) -> CallResponse:
    return _call_response(calls.create_call(db, payload, actor=actor))


@router.patch("/calls/{call_id}", response_model=CallResponse)
def update_call(
    call_id: int,
    payload: CallUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*CALL_STAFF)),
) -> CallResponse:
    return _call_response(calls.update_call(db, call_id, payload, actor=actor))


@router.post("/calls/{call_id}/matching", response_model=MatchingResponse)
def calculate_call_matching(
    call_id: int,
    payload: MatchingRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*CALL_STAFF)),
) -> MatchingResponse:
    return matching.calculate_matches(db, call_id, payload, actor=actor)


@router.get(
    "/calls/{call_id}/matching-runs",
    response_model=PageResponse[MatchingRunSummary],
)
def read_matching_runs(
    call_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*CALL_STAFF)),
) -> PageResponse[MatchingRunSummary]:
    items, total = matching.list_matching_runs(
        db,
        call_id,
        limit=limit,
        offset=offset,
    )
    return PageResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/matching-runs/{run_id}", response_model=MatchingResponse)
def read_matching_run(
    run_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*CALL_STAFF)),
) -> MatchingResponse:
    return matching.get_matching_run(db, run_id)
