from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.academic import AcademicRequest


EligibilityStatus = Literal["eligible", "review_required", "ineligible"]


class MatchingRequest(AcademicRequest):
    vacancy_id: int = Field(gt=0)


class MatchReason(BaseModel):
    code: str
    message: str


class SkillMatchScore(BaseModel):
    competency_id: int
    competency_name: str
    score: Decimal | None
    weight_percent: Decimal
    minimum_score: Decimal
    validation_status: str | None
    alternative_group: str | None


class StudentMatch(BaseModel):
    student_id: int
    code: str
    name: str
    career_name: str
    semester: int
    weighted_average: Decimal | None
    compatibility_score: Decimal
    eligibility_status: EligibilityStatus
    reasons: list[MatchReason]
    skill_scores: list[SkillMatchScore]


class MatchingResponse(AcademicRequest):
    run_id: int | None = None
    call_id: int
    call_name: str
    vacancy_id: int
    vacancy_title: str
    company_name: str
    algorithm: str
    computed_at: datetime
    evaluated_students: int
    eligible_count: int
    review_required_count: int
    ineligible_count: int
    results: list[StudentMatch]


class MatchingRunSummary(AcademicRequest):
    run_id: int
    call_id: int
    vacancy_id: int
    call_name: str
    vacancy_title: str
    company_name: str
    algorithm: str
    computed_at: datetime
    evaluated_students: int
    eligible_count: int
    review_required_count: int
    ineligible_count: int
