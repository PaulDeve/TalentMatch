from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin
from app.models.enums import (
    AssignmentDecisionStatus,
    OptimizationMethod,
    OptimizationStatus,
)

optimization_status_type = Enum(
    OptimizationStatus, native_enum=False, values_callable=lambda enum: [item.value for item in enum]
)
optimization_method_type = Enum(
    OptimizationMethod, native_enum=False, values_callable=lambda enum: [item.value for item in enum]
)
decision_status_type = Enum(
    AssignmentDecisionStatus, native_enum=False, values_callable=lambda enum: [item.value for item in enum]
)


class OptimizationRun(TimestampMixin, Base):
    __tablename__ = "optimization_runs"
    __table_args__ = (
        CheckConstraint("student_count >= 0 AND vacancy_count >= 0", name="ck_runs_counts_nonnegative"),
        CheckConstraint("eligible_pair_count >= 0", name="ck_runs_eligible_pairs_nonnegative"),
        CheckConstraint("runtime_seconds IS NULL OR runtime_seconds >= 0", name="ck_runs_runtime_nonnegative"),
        Index("ix_runs_call_created", "call_id", "created_at"),
        Index("ix_runs_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="RESTRICT"), nullable=False)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    method: Mapped[OptimizationMethod] = mapped_column(
        optimization_method_type, nullable=False
    )
    solver: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[OptimizationStatus] = mapped_column(
        optimization_status_type, nullable=False, default=OptimizationStatus.QUEUED
    )
    student_count: Mapped[int] = mapped_column(nullable=False)
    vacancy_count: Mapped[int] = mapped_column(nullable=False)
    eligible_pair_count: Mapped[int] = mapped_column(nullable=False)
    compatibility_objective: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    coverage_objective: Mapped[int | None] = mapped_column()
    runtime_seconds: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    solver_message: Mapped[str | None] = mapped_column(Text)
    result_summary: Mapped[dict | None] = mapped_column(JSON)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MatchingRun(TimestampMixin, Base):
    __tablename__ = "matching_runs"
    __table_args__ = (
        CheckConstraint(
            "evaluated_students >= 0 AND eligible_count >= 0 "
            "AND review_required_count >= 0 AND ineligible_count >= 0",
            name="ck_matching_runs_counts_nonnegative",
        ),
        Index("ix_matching_runs_call_created", "call_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="RESTRICT"), nullable=False)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), nullable=False)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluated_students: Mapped[int] = mapped_column(nullable=False)
    eligible_count: Mapped[int] = mapped_column(nullable=False)
    review_required_count: Mapped[int] = mapped_column(nullable=False)
    ineligible_count: Mapped[int] = mapped_column(nullable=False)
    results_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)


class OptimizationParameters(TimestampMixin, Base):
    __tablename__ = "optimization_parameters"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("optimization_runs.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    parameters: Mapped[dict] = mapped_column(JSON, nullable=False)


class ParetoFrontierAnalysis(TimestampMixin, Base):
    __tablename__ = "pareto_frontier_analyses"
    __table_args__ = (
        CheckConstraint(
            "eligible_pair_count >= 0 AND coverage_limit >= 0 AND evaluated_coverage_levels >= 0",
            name="ck_pareto_analysis_counts_nonnegative",
        ),
        CheckConstraint(
            "status IN ('complete', 'incomplete')",
            name="ck_pareto_analysis_status",
        ),
        CheckConstraint(
            "time_limit_seconds >= 1 AND time_limit_seconds <= 120 AND runtime_seconds >= 0",
            name="ck_pareto_analysis_runtime",
        ),
        Index("ix_pareto_call_created", "call_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="RESTRICT"), nullable=False)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    solver: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    eligible_pair_count: Mapped[int] = mapped_column(Integer, nullable=False)
    coverage_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    max_coverage: Mapped[int | None] = mapped_column(Integer)
    evaluated_coverage_levels: Mapped[int] = mapped_column(Integer, nullable=False)
    time_limit_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    runtime_seconds: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    matching_run_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    frontier_snapshot: Mapped[list] = mapped_column(JSON, nullable=False)
    solver_message: Mapped[str] = mapped_column(Text, nullable=False)


class OptimizationSensitivityAnalysis(TimestampMixin, Base):
    __tablename__ = "optimization_sensitivity_analyses"
    __table_args__ = (
        CheckConstraint(
            "eligible_pair_count >= 0 AND requested_points >= 2 AND completed_points >= 0",
            name="ck_sensitivity_analysis_counts",
        ),
        CheckConstraint(
            "status IN ('complete', 'incomplete')",
            name="ck_sensitivity_analysis_status",
        ),
        CheckConstraint(
            "time_limit_seconds >= 1 AND time_limit_seconds <= 120 AND runtime_seconds >= 0",
            name="ck_sensitivity_analysis_runtime",
        ),
        Index("ix_sensitivity_call_created", "call_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="RESTRICT"), nullable=False)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    solver: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    eligible_pair_count: Mapped[int] = mapped_column(Integer, nullable=False)
    time_limit_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    requested_points: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_points: Mapped[int] = mapped_column(Integer, nullable=False)
    runtime_seconds: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    matching_run_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    results_snapshot: Mapped[list] = mapped_column(JSON, nullable=False)
    solver_message: Mapped[str] = mapped_column(Text, nullable=False)


class OptimizationScenarioComparison(TimestampMixin, Base):
    __tablename__ = "optimization_scenario_comparisons"
    __table_args__ = (
        CheckConstraint(
            "eligible_pair_count >= 0 AND requested_scenarios >= 2 "
            "AND completed_scenarios >= 0",
            name="ck_scenario_comparison_counts",
        ),
        CheckConstraint(
            "status IN ('complete', 'incomplete')",
            name="ck_scenario_comparison_status",
        ),
        CheckConstraint(
            "time_limit_seconds >= 1 AND time_limit_seconds <= 120 AND runtime_seconds >= 0",
            name="ck_scenario_comparison_runtime",
        ),
        Index("ix_scenario_comparisons_call_created", "call_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="RESTRICT"), nullable=False)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    solver: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    eligible_pair_count: Mapped[int] = mapped_column(Integer, nullable=False)
    time_limit_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    requested_scenarios: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_scenarios: Mapped[int] = mapped_column(Integer, nullable=False)
    runtime_seconds: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    matching_run_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    scenario_inputs: Mapped[list] = mapped_column(JSON, nullable=False)
    results_snapshot: Mapped[list] = mapped_column(JSON, nullable=False)
    solver_message: Mapped[str] = mapped_column(Text, nullable=False)


class OptimizationAssignment(TimestampMixin, Base):
    __tablename__ = "optimization_assignments"
    __table_args__ = (
        CheckConstraint("compatibility_score >= 0 AND compatibility_score <= 100", name="ck_assignment_score_range"),
        UniqueConstraint("run_id", "student_id", name="uq_assignment_run_student"),
        Index("ix_assignments_run_vacancy", "run_id", "vacancy_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("optimization_runs.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), nullable=False)
    compatibility_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    eligibility_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)
    general_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDIENTE_ESTUDIANTE", server_default="PENDIENTE_ESTUDIANTE"
    )
    student_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDIENTE", server_default="PENDIENTE"
    )
    company_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="NO_HABILITADA", server_default="NO_HABILITADA"
    )
    university_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDIENTE", server_default="PENDIENTE"
    )
    response_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    student_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    company_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    university_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    observations: Mapped[str | None] = mapped_column(Text)


class AssignmentDecision(TimestampMixin, Base):
    __tablename__ = "assignment_decisions"
    __table_args__ = (Index("ix_decisions_assignment_created", "assignment_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("optimization_assignments.id", ondelete="RESTRICT"), nullable=False
    )
    decided_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    decision_role: Mapped[str | None] = mapped_column(String(24))
    status: Mapped[AssignmentDecisionStatus] = mapped_column(
        decision_status_type, nullable=False, default=AssignmentDecisionStatus.PENDING
    )
    notes: Mapped[str | None] = mapped_column(Text)


class ProposalTransition(TimestampMixin, Base):
    __tablename__ = "proposal_transitions"
    __table_args__ = (
        Index("ix_proposal_transition_assignment_created", "assignment_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("optimization_assignments.id", ondelete="RESTRICT"), nullable=False
    )
    from_state: Mapped[str | None] = mapped_column(String(32))
    to_state: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    notes: Mapped[str | None] = mapped_column(Text)


class RejectionIncident(TimestampMixin, Base):
    __tablename__ = "rejection_incidents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDIENTE_REVISION','EN_EVALUACION','REOPTIMIZACION_AUTORIZADA','REOPTIMIZACION_DENEGADA','RESUELTA_SIN_REOPTIMIZAR')",
            name="ck_rejection_incident_status",
        ),
        Index("ix_rejection_incident_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("optimization_assignments.id", ondelete="RESTRICT"), nullable=False
    )
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="RESTRICT"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), nullable=False)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    source_run_id: Mapped[int] = mapped_column(
        ForeignKey("optimization_runs.id", ondelete="RESTRICT"), nullable=False
    )
    rejection_role: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDIENTE_REVISION", server_default="PENDIENTE_REVISION"
    )
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution: Mapped[str | None] = mapped_column(Text)


class ReoptimizationAuthorization(TimestampMixin, Base):
    __tablename__ = "reoptimization_authorizations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDIENTE','AUTORIZADA','DENEGADA')",
            name="ck_reoptimization_authorization_status",
        ),
        Index("ix_reoptimization_authorization_call_created", "call_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="RESTRICT"), nullable=False)
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("rejection_incidents.id", ondelete="RESTRICT")
    )
    original_run_id: Mapped[int] = mapped_column(
        ForeignKey("optimization_runs.id", ondelete="RESTRICT"), nullable=False
    )
    new_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("optimization_runs.id", ondelete="SET NULL")
    )
    authorized_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    justification: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDIENTE", server_default="PENDIENTE"
    )
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Scenario(TimestampMixin, Base):
    __tablename__ = "scenarios"
    __table_args__ = (Index("ix_scenarios_call_created", "call_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="RESTRICT"), nullable=False)
    optimization_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("optimization_runs.id", ondelete="SET NULL")
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    parameters_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    results_snapshot: Mapped[dict | None] = mapped_column(JSON)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_actor_created", "actor_user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(80))
    details: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_read_created", "user_id", "is_read", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    is_read: Mapped[bool] = mapped_column(nullable=False, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )
