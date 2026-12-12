from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field

from app.models.enums import AssignmentDecisionStatus
from app.schemas.academic import AcademicRequest

DecisionRole = Literal["student", "company", "university"]
DecisionStage = Literal[
    "awaiting_student",
    "awaiting_company",
    "awaiting_university",
    "rejected",
    "confirmed",
    "observed",
    "denied",
    "expired",
]


class AssignmentDecisionCreate(AcademicRequest):
    status: Literal["accepted", "rejected", "institutionally_confirmed", "observed", "denied"]
    notes: str | None = Field(default=None, max_length=4000)


class AssignmentDecisionEventResponse(AcademicRequest):
    id: int
    status: AssignmentDecisionStatus
    decision_role: DecisionRole | None
    actor_name: str | None
    notes: str | None
    created_at: datetime


class AssignmentDecisionResponse(AcademicRequest):
    assignment_id: int
    decision_stage: DecisionStage
    decisions: list[AssignmentDecisionEventResponse]


class CompanyAssignmentResponse(AcademicRequest):
    assignment_id: int
    call_name: str
    academic_period: str
    student_code: str
    student_name: str | None
    career_name: str
    vacancy_title: str
    compatibility_score: Decimal
    explanation: str
    decision_stage: DecisionStage
    decisions: list[AssignmentDecisionEventResponse]


class CompanyAssignmentsPage(AcademicRequest):
    items: list[CompanyAssignmentResponse]
    total: int
    limit: int
    offset: int
