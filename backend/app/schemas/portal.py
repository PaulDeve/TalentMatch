from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.models.enums import CallStatus, OptimizationStatus
from app.schemas.academic import StudentCompetencyResponse, StudentResponse
from app.schemas.assignment_decisions import AssignmentDecisionEventResponse, DecisionStage


class StudentPortalProposal(BaseModel):
    assignment_id: int
    optimization_run_id: int
    optimization_status: OptimizationStatus
    vacancy_title: str
    company_name: str
    compatibility_score: Decimal
    matching_run_id: int
    explanation: str | None
    decision_stage: DecisionStage
    decisions: list[AssignmentDecisionEventResponse]
    general_state: str
    student_state: str
    company_state: str
    university_state: str
    response_deadline: datetime | None


class StudentPortalCall(BaseModel):
    call_id: int
    call_name: str
    academic_period: str
    status: CallStatus
    optimization_run_id: int | None
    optimization_status: OptimizationStatus | None
    proposal: StudentPortalProposal | None


class StudentPortalResponse(BaseModel):
    profile: StudentResponse
    competencies: list[StudentCompetencyResponse]
    calls: list[StudentPortalCall]
    generated_at: datetime
