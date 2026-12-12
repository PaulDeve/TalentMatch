from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"
    COORDINATOR = "coordinator"
    COMPANY = "company"
    STUDENT = "student"


class AcademicStatus(StrEnum):
    ACTIVE = "active"
    GRADUATED = "graduated"
    SUSPENDED = "suspended"
    INACTIVE = "inactive"


class CompetencyCategory(StrEnum):
    TECHNICAL = "technical"
    PROFESSIONAL = "professional"
    OTHER = "other"


class ValidationStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class VacancyStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    OPEN = "open"
    PAUSED = "paused"
    CLOSED = "closed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class CallStatus(StrEnum):
    DRAFT = "draft"
    PREPARATION = "preparation"
    OPEN = "open"
    EVALUATION = "evaluation"
    OPTIMIZATION = "optimization"
    ASSIGNMENT = "assignment"
    CONFIRMATION = "confirmation"
    PRELIMINARY_RESULTS = "preliminary_results"
    FINISHED = "finished"
    CANCELLED = "cancelled"


class OptimizationStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    OPTIMAL = "optimal"
    FEASIBLE = "feasible"
    INFEASIBLE = "infeasible"
    UNRESOLVED = "unresolved"
    TIME_LIMIT = "time_limit"
    SOLVER_ERROR = "solver_error"


class OptimizationMethod(StrEnum):
    LEXICOGRAPHIC = "lexicographic"
    WEIGHTED_SUM = "weighted_sum"


class AssignmentDecisionStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    REVIEW_REQUESTED = "review_requested"
    OBSERVED = "observed"
    DENIED = "denied"
    EXPIRED = "expired"
    INSTITUTIONALLY_CONFIRMED = "institutionally_confirmed"
    FINAL = "final"
