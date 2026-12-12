from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.enums import UserRole
from app.models.identity import User
from app.schemas.academic import PageResponse
from app.schemas.optimization import (
    OptimizationRequest,
    OptimizationRunResponse,
    OptimizationRunSummary,
    OptimizationScenarioComparisonRequest,
    OptimizationScenarioComparisonResponse,
    OptimizationScenarioComparisonSummary,
    ParetoFrontierRequest,
    ParetoFrontierResponse,
    ParetoFrontierSummary,
    OptimizationSensitivityRequest,
    OptimizationSensitivityResponse,
    OptimizationSensitivitySummary,
    ReoptimizationAuthorizationRequest,
    ReoptimizationAuthorizationResponse,
)
from app.security.dependencies import require_roles
from app.services import optimization

router = APIRouter()
OPTIMIZATION_STAFF = (UserRole.ADMIN, UserRole.COORDINATOR)


@router.post(
    "/calls/{call_id}/optimization-runs",
    response_model=OptimizationRunResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_optimization_run(
    call_id: int,
    payload: OptimizationRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> OptimizationRunResponse:
    return optimization.create_optimization(db, call_id, payload, actor=actor)


@router.post(
    "/calls/{call_id}/reoptimization-authorizations",
    response_model=ReoptimizationAuthorizationResponse,
    status_code=status.HTTP_201_CREATED,
)
def authorize_reoptimization(
    call_id: int,
    payload: ReoptimizationAuthorizationRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> ReoptimizationAuthorizationResponse:
    return optimization.authorize_reoptimization(
        db,
        call_id,
        payload,
        actor=actor,
    )


@router.get(
    "/calls/{call_id}/optimization-runs",
    response_model=PageResponse[OptimizationRunSummary],
)
def read_optimization_runs(
    call_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> PageResponse[OptimizationRunSummary]:
    items, total = optimization.list_optimization_runs(
        db,
        call_id,
        limit=limit,
        offset=offset,
    )
    return PageResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/optimization-runs/{run_id}", response_model=OptimizationRunResponse)
def read_optimization_run(
    run_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> OptimizationRunResponse:
    return optimization.get_optimization_run(db, run_id)


@router.post(
    "/calls/{call_id}/pareto-frontiers",
    response_model=ParetoFrontierResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pareto_frontier(
    call_id: int,
    payload: ParetoFrontierRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> ParetoFrontierResponse:
    return optimization.create_pareto_frontier(
        db,
        call_id,
        payload,
        actor=actor,
    )


@router.get(
    "/calls/{call_id}/pareto-frontiers",
    response_model=PageResponse[ParetoFrontierSummary],
)
def read_pareto_frontiers(
    call_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> PageResponse[ParetoFrontierSummary]:
    items, total = optimization.list_pareto_frontiers(
        db,
        call_id,
        limit=limit,
        offset=offset,
    )
    return PageResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/pareto-frontier-analyses/{analysis_id}",
    response_model=ParetoFrontierResponse,
)
def read_pareto_frontier(
    analysis_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> ParetoFrontierResponse:
    return optimization.get_pareto_frontier(db, analysis_id)


@router.post(
    "/calls/{call_id}/sensitivity-analyses",
    response_model=OptimizationSensitivityResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_sensitivity_analysis(
    call_id: int,
    payload: OptimizationSensitivityRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> OptimizationSensitivityResponse:
    return optimization.create_sensitivity_analysis(
        db,
        call_id,
        payload,
        actor=actor,
    )


@router.get(
    "/calls/{call_id}/sensitivity-analyses",
    response_model=PageResponse[OptimizationSensitivitySummary],
)
def read_sensitivity_analyses(
    call_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> PageResponse[OptimizationSensitivitySummary]:
    items, total = optimization.list_sensitivity_analyses(
        db,
        call_id,
        limit=limit,
        offset=offset,
    )
    return PageResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/optimization-sensitivity-analyses/{analysis_id}",
    response_model=OptimizationSensitivityResponse,
)
def read_sensitivity_analysis(
    analysis_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> OptimizationSensitivityResponse:
    return optimization.get_sensitivity_analysis(db, analysis_id)


@router.post(
    "/calls/{call_id}/scenario-comparisons",
    response_model=OptimizationScenarioComparisonResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_scenario_comparison(
    call_id: int,
    payload: OptimizationScenarioComparisonRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> OptimizationScenarioComparisonResponse:
    return optimization.create_scenario_comparison(
        db,
        call_id,
        payload,
        actor=actor,
    )


@router.get(
    "/calls/{call_id}/scenario-comparisons",
    response_model=PageResponse[OptimizationScenarioComparisonSummary],
)
def read_scenario_comparisons(
    call_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> PageResponse[OptimizationScenarioComparisonSummary]:
    items, total = optimization.list_scenario_comparisons(
        db,
        call_id,
        limit=limit,
        offset=offset,
    )
    return PageResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/scenario-comparisons/{comparison_id}",
    response_model=OptimizationScenarioComparisonResponse,
)
def read_scenario_comparison(
    comparison_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*OPTIMIZATION_STAFF)),
) -> OptimizationScenarioComparisonResponse:
    return optimization.get_scenario_comparison(db, comparison_id)
