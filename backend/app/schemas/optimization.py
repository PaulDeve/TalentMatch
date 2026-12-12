from datetime import datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import Field, model_validator

from app.models.enums import OptimizationMethod, OptimizationStatus
from app.schemas.assignment_decisions import AssignmentDecisionEventResponse, DecisionStage
from app.schemas.academic import AcademicRequest


class OptimizationRequest(AcademicRequest):
    matching_run_ids: list[int] = Field(min_length=1, max_length=1000)
    method: OptimizationMethod = OptimizationMethod.LEXICOGRAPHIC
    coverage_weight: Decimal = Field(default=Decimal("0.5"), ge=0, le=1, decimal_places=4)
    compatibility_weight: Decimal = Field(default=Decimal("0.5"), ge=0, le=1, decimal_places=4)
    time_limit_seconds: int = Field(default=30, ge=1, le=120)
    reoptimization_authorization_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        if len(set(self.matching_run_ids)) != len(self.matching_run_ids):
            raise ValueError("No se permiten ejecuciones de matching duplicadas.")
        if any(identifier <= 0 for identifier in self.matching_run_ids):
            raise ValueError("Los identificadores deben ser positivos.")
        if self.method == OptimizationMethod.WEIGHTED_SUM:
            if self.coverage_weight + self.compatibility_weight != Decimal("1"):
                raise ValueError("Los pesos de cobertura y compatibilidad deben sumar exactamente 1.")
        return self


class OptimizationAssignmentResponse(AcademicRequest):
    assignment_id: int
    student_id: int
    vacancy_id: int
    student_code: str
    student_name: str
    vacancy_title: str
    company_name: str
    compatibility_score: Decimal
    matching_run_id: int
    explanation: str
    eligibility_snapshot: dict
    general_state: str
    student_state: str
    company_state: str
    university_state: str
    response_deadline: datetime | None
    decision_stage: DecisionStage
    decisions: list[AssignmentDecisionEventResponse]


class OptimizationRunResponse(AcademicRequest):
    run_id: int
    call_id: int
    method: OptimizationMethod
    solver: str
    status: OptimizationStatus
    student_count: int
    vacancy_count: int
    eligible_pair_count: int
    coverage_objective: int | None
    compatibility_objective: Decimal | None
    runtime_seconds: Decimal | None
    solver_message: str | None
    parameters: dict
    result_summary: dict | None
    started_at: datetime | None
    completed_at: datetime | None
    assignments: list[OptimizationAssignmentResponse]


class OptimizationRunSummary(AcademicRequest):
    run_id: int
    call_id: int
    method: OptimizationMethod
    solver: str
    status: OptimizationStatus
    student_count: int
    vacancy_count: int
    eligible_pair_count: int
    coverage_objective: int | None
    compatibility_objective: Decimal | None
    runtime_seconds: Decimal | None
    created_at: datetime


class ParetoFrontierRequest(AcademicRequest):
    matching_run_ids: list[int] = Field(min_length=1, max_length=1000)
    time_limit_seconds: int = Field(default=30, ge=1, le=120)

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        if len(set(self.matching_run_ids)) != len(self.matching_run_ids):
            raise ValueError("No se permiten ejecuciones de matching duplicadas.")
        if any(identifier <= 0 for identifier in self.matching_run_ids):
            raise ValueError("Los identificadores deben ser positivos.")
        return self


class ParetoFrontierPointResponse(AcademicRequest):
    coverage: int
    compatibility_score_sum: Decimal


class ParetoFrontierResponse(AcademicRequest):
    analysis_id: int
    call_id: int
    solver: str
    status: Literal["complete", "incomplete"]
    eligible_pair_count: int
    coverage_limit: int
    max_coverage: int | None
    evaluated_coverage_levels: int
    time_limit_seconds: int
    runtime_seconds: Decimal
    matching_run_ids: list[int]
    solver_message: str
    frontier: list[ParetoFrontierPointResponse]
    created_at: datetime


class ParetoFrontierSummary(AcademicRequest):
    analysis_id: int
    call_id: int
    solver: str
    status: Literal["complete", "incomplete"]
    eligible_pair_count: int
    coverage_limit: int
    max_coverage: int | None
    evaluated_coverage_levels: int
    runtime_seconds: Decimal
    created_at: datetime


class OptimizationSensitivityRequest(AcademicRequest):
    matching_run_ids: list[int] = Field(min_length=1, max_length=1000)
    points: int = Field(default=11, ge=2, le=21)
    time_limit_seconds: int = Field(default=30, ge=1, le=120)

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        if len(set(self.matching_run_ids)) != len(self.matching_run_ids):
            raise ValueError("No se permiten ejecuciones de matching duplicadas.")
        if any(identifier <= 0 for identifier in self.matching_run_ids):
            raise ValueError("Los identificadores deben ser positivos.")
        if self.time_limit_seconds < self.points:
            raise ValueError(
                "El límite de tiempo debe ser igual o mayor a la cantidad de puntos."
            )
        return self


class OptimizationSensitivityPointResponse(AcademicRequest):
    coverage_weight: Decimal
    compatibility_weight: Decimal
    status: OptimizationStatus
    coverage: int | None
    compatibility_score_sum: Decimal | None
    normalized_objective: Decimal | None
    changed_assignments: int | None


class OptimizationSensitivityResponse(AcademicRequest):
    analysis_id: int
    call_id: int
    solver: str
    status: Literal["complete", "incomplete"]
    eligible_pair_count: int
    requested_points: int
    completed_points: int
    time_limit_seconds: int
    runtime_seconds: Decimal
    matching_run_ids: list[int]
    solver_message: str
    samples: list[OptimizationSensitivityPointResponse]
    created_at: datetime


class OptimizationSensitivitySummary(AcademicRequest):
    analysis_id: int
    call_id: int
    solver: str
    status: Literal["complete", "incomplete"]
    eligible_pair_count: int
    requested_points: int
    completed_points: int
    runtime_seconds: Decimal
    created_at: datetime


class OptimizationScenarioSpec(AcademicRequest):
    name: str = Field(min_length=1, max_length=80)
    coverage_weight: Decimal = Field(ge=0, le=1, decimal_places=4)
    compatibility_weight: Decimal = Field(ge=0, le=1, decimal_places=4)

    @model_validator(mode="after")
    def validate_weights(self) -> Self:
        if not self.name.strip():
            raise ValueError("El nombre del escenario no puede estar vacío.")
        if self.coverage_weight + self.compatibility_weight != Decimal("1"):
            raise ValueError("Los pesos de cobertura y compatibilidad deben sumar exactamente 1.")
        return self


class OptimizationScenarioComparisonRequest(AcademicRequest):
    matching_run_ids: list[int] = Field(min_length=1, max_length=1000)
    scenarios: list[OptimizationScenarioSpec] = Field(min_length=2, max_length=10)
    time_limit_seconds: int = Field(default=30, ge=1, le=120)

    @model_validator(mode="after")
    def validate_comparison(self) -> Self:
        if len(set(self.matching_run_ids)) != len(self.matching_run_ids):
            raise ValueError("No se permiten ejecuciones de matching duplicadas.")
        if any(identifier <= 0 for identifier in self.matching_run_ids):
            raise ValueError("Los identificadores deben ser positivos.")
        if len({scenario.name.strip().casefold() for scenario in self.scenarios}) != len(self.scenarios):
            raise ValueError("Los nombres de escenarios deben ser únicos.")
        if self.time_limit_seconds < len(self.scenarios):
            raise ValueError(
                "El límite de tiempo debe ser igual o mayor a la cantidad de escenarios."
            )
        return self


class ScenarioAssignmentPairResponse(AcademicRequest):
    student_id: int
    vacancy_id: int
    student_code: str
    student_name: str
    vacancy_title: str
    company_name: str
    compatibility_score: Decimal


class OptimizationScenarioResultResponse(AcademicRequest):
    name: str
    coverage_weight: Decimal
    compatibility_weight: Decimal
    status: OptimizationStatus
    coverage: int | None
    compatibility_score_sum: Decimal | None
    normalized_objective: Decimal | None
    changed_assignments: int | None
    assignments: list[ScenarioAssignmentPairResponse]


class OptimizationScenarioComparisonResponse(AcademicRequest):
    comparison_id: int
    call_id: int
    solver: str
    status: Literal["complete", "incomplete"]
    eligible_pair_count: int
    requested_scenarios: int
    completed_scenarios: int
    time_limit_seconds: int
    runtime_seconds: Decimal
    matching_run_ids: list[int]
    solver_message: str
    scenarios: list[OptimizationScenarioResultResponse]
    created_at: datetime


class OptimizationScenarioComparisonSummary(AcademicRequest):
    comparison_id: int
    call_id: int
    solver: str
    status: Literal["complete", "incomplete"]
    eligible_pair_count: int
    requested_scenarios: int
    completed_scenarios: int
    runtime_seconds: Decimal
    created_at: datetime


class ReoptimizationAuthorizationRequest(AcademicRequest):
    incident_id: int | None = Field(default=None, gt=0)
    original_run_id: int = Field(gt=0)
    matching_run_ids: list[int] = Field(min_length=1, max_length=1000)
    authorized: bool
    justification: str = Field(min_length=20, max_length=4000)
    method: OptimizationMethod = OptimizationMethod.LEXICOGRAPHIC
    coverage_weight: Decimal = Field(default=Decimal("0.5"), ge=0, le=1, decimal_places=4)
    compatibility_weight: Decimal = Field(default=Decimal("0.5"), ge=0, le=1, decimal_places=4)
    time_limit_seconds: int = Field(default=30, ge=1, le=120)


class ReoptimizationAuthorizationResponse(AcademicRequest):
    authorization_id: int
    call_id: int
    incident_id: int | None
    original_run_id: int
    new_run_id: int | None
    status: Literal["PENDIENTE", "AUTORIZADA", "DENEGADA"]
    justification: str
    snapshot: dict
    resolved_at: datetime | None
    created_at: datetime

