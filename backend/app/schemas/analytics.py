from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.models.enums import CallStatus, OptimizationMethod, OptimizationStatus


class CompatibilityBucket(BaseModel):
    label: str
    lower_bound: int
    upper_bound: int
    count: int


class VacancyAnalytics(BaseModel):
    vacancy_id: int
    title: str
    company_name: str
    capacity: int
    matching_run_id: int | None
    matching_computed_at: datetime | None
    evaluated_pairs: int
    eligible_pairs: int
    review_required_pairs: int
    ineligible_pairs: int
    assigned_students: int | None


class OptimizationAnalytics(BaseModel):
    run_id: int
    method: OptimizationMethod
    solver: str
    status: OptimizationStatus
    student_count: int
    eligible_pair_count: int
    assigned_students: int
    unassigned_students: int
    capacity_utilization_percent: Decimal | None
    compatibility_score_sum: Decimal | None
    runtime_seconds: Decimal | None
    completed_at: datetime | None


class AnalyticsAssignment(BaseModel):
    student_code: str
    student_name: str | None
    vacancy_id: int
    vacancy_title: str
    company_name: str
    compatibility_score: Decimal
    matching_run_id: int


class CallAnalyticsResponse(BaseModel):
    call_id: int
    call_name: str
    academic_period: str
    call_status: CallStatus
    participant_count: int
    vacancy_count: int
    current_total_capacity: int
    latest_matching_run_count: int
    evaluated_pairs: int
    eligible_pairs: int
    review_required_pairs: int
    ineligible_pairs: int
    eligible_rate_percent: Decimal | None
    mean_eligible_compatibility: Decimal | None
    compatibility_buckets: list[CompatibilityBucket]
    vacancies: list[VacancyAnalytics]
    latest_optimization: OptimizationAnalytics | None
    assignments: list[AnalyticsAssignment]
