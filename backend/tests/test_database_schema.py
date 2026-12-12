from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.database.base import Base
from app.models import Career, Competency, Company, Student, StudentCompetency, Vacancy
from app.models.enums import CompetencyCategory, ValidationStatus


@pytest.fixture
def db_session() -> Iterator[Session]:
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_schema_contains_required_domain_tables() -> None:
    expected_tables = {
        "users",
        "roles",
        "user_roles",
        "careers",
        "students",
        "companies",
        "company_users",
        "competencies",
        "student_competencies",
        "student_evidence",
        "vacancies",
        "vacancy_careers",
        "vacancy_competencies",
        "vacancy_requirements",
        "calls",
        "call_students",
        "call_vacancies",
        "optimization_runs",
        "optimization_parameters",
        "optimization_assignments",
        "assignment_decisions",
        "scenarios",
        "audit_logs",
        "notifications",
    }

    assert expected_tables <= set(Base.metadata.tables)


@pytest.mark.parametrize(
    ("database_url", "expected_url"),
    [
        (
            "postgres://user:password@db.example/app",
            "postgresql+psycopg://user:password@db.example/app",
        ),
        (
            "postgresql://user:password@db.example/app",
            "postgresql+psycopg://user:password@db.example/app",
        ),
    ],
)
def test_postgres_connection_urls_use_psycopg(
    database_url: str, expected_url: str
) -> None:
    settings = Settings(database_url=database_url, _env_file=None)

    assert settings.database_url == expected_url


def test_student_competency_allows_unassessed_score_and_rejects_out_of_range(db_session) -> None:
    career = Career(code="CS", name="Ciencias")
    competency = Competency(code="SQL", name="SQL", category=CompetencyCategory.TECHNICAL)
    db_session.add_all([career, competency])
    db_session.flush()
    student = Student(code="ANON-001", career_id=career.id, semester=4)
    db_session.add(student)
    db_session.flush()
    db_session.add(
        StudentCompetency(
            student_id=student.id,
            competency_id=competency.id,
            score=None,
            source="self_report",
            validation_status=ValidationStatus.PENDING,
        )
    )
    db_session.commit()

    unscored_verified = StudentCompetency(
        student_id=student.id,
        competency_id=competency.id,
        score=None,
        source="assessment",
        validation_status=ValidationStatus.VERIFIED,
    )
    db_session.add(unscored_verified)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    invalid = StudentCompetency(
        student_id=student.id,
        competency_id=competency.id,
        score=Decimal("101"),
        source="assessment",
    )
    db_session.add(invalid)
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_vacancy_capacity_must_be_positive(db_session) -> None:
    company = Company(commercial_name="Empresa de prueba")
    db_session.add(company)
    db_session.flush()
    db_session.add(
        Vacancy(
            company_id=company.id,
            title="Practicante",
            professional_area="Datos",
            description="Práctica",
            capacity=0,
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
