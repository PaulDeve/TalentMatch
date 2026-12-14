from collections.abc import Iterator

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models.enums import (
    AcademicStatus,
    CompetencyCategory,
    UserRole,
    ValidationStatus,
    VacancyStatus,
)
from app.models.identity import Role, User
from app.models.catalog import Career, Competency
from app.models.participation import Company, CompanyUser, Student, StudentCompetency, Vacancy
from app.models.recruitment import (
    RecruitmentApplication,
    RecruitmentInvitation,
    RecruitmentLinkage,
)
from app.services import recruitment
from app.schemas.academic import (
    StudentSelfCompetencyCreate,
    StudentSelfCompetencyUpdate,
    StudentSelfProfileUpdate,
)
from app.services.student_portal import (
    submit_student_competency,
    update_student_competency,
    update_student_profile,
)


def test_locked_vacancy_query_targets_vacancy_table_on_postgres() -> None:
    statement = recruitment._locked_vacancy_statement(2)
    compiled = str(statement.compile(dialect=postgresql.dialect()))

    assert "LEFT OUTER JOIN companies AS companies_1" in compiled
    assert "FOR UPDATE OF vacancies" in compiled


@pytest.fixture
def recruitment_session() -> Iterator[tuple[Session, User, User, list[Student], Vacancy]]:
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    with Session(engine) as db:
        company_role = Role(name=UserRole.COMPANY)
        student_role = Role(name=UserRole.STUDENT)
        company_user = User(
            username="company",
            email="company@example.test",
            password_hash="hashed",
            display_name="Company",
            roles=[company_role],
        )
        student_users = [
            User(
                username=f"student-{index}",
                email=f"student-{index}@example.test",
                password_hash="hashed",
                display_name=f"Student {index}",
                roles=[student_role],
            )
            for index in (1, 2)
        ]
        career = Career(code="ENG", name="Engineering")
        company = Company(commercial_name="Company")
        db.add_all([company_user, *student_users, career, company])
        db.flush()
        students = [
            Student(
                user_id=user.id,
                career_id=career.id,
                code=f"S-{index}",
                semester=8,
                academic_status=AcademicStatus.ACTIVE,
            )
            for index, user in enumerate(student_users, start=1)
        ]
        vacancy = Vacancy(
            company_id=company.id,
            title="Intern",
            professional_area="Engineering",
            description="Internship",
            capacity=1,
            status=VacancyStatus.OPEN,
            careers=[career],
        )
        db.add_all([*students, vacancy])
        db.flush()
        db.add(CompanyUser(company_id=company.id, user_id=company_user.id))
        db.commit()
        yield db, company_user, student_users[0], students, vacancy
    engine.dispose()


def test_accepted_application_requires_student_confirmation(recruitment_session) -> None:
    db, company_user, student_user, students, vacancy = recruitment_session

    application = recruitment.apply_to_vacancy(db, student_user, vacancy.id, None)
    recruitment.decide_application(
        db, company_user, application.id, "ACEPTADA_EMPRESA", None
    )
    linkage = db.query(RecruitmentLinkage).filter_by(application_id=application.id).one()

    assert application.status == "ACEPTADA_EMPRESA"
    assert linkage.status == "PENDIENTE"
    assert recruitment._confirmed_count(db, vacancy.id) == 0

    confirmed = recruitment.respond_application_linkage(
        db, student_user, linkage.id, True, None
    )
    assert confirmed.status == "CONFIRMADA"
    assert recruitment._confirmed_count(db, vacancy.id) == 1

    with pytest.raises(HTTPException) as error:
        recruitment.invite_student(
            db, company_user, vacancy.id, students[1].id, None, None
        )
    assert error.value.status_code == 409


def test_student_opportunity_listing_includes_filter_metadata(recruitment_session) -> None:
    db, _company_user, student_user, _students, vacancy = recruitment_session

    opportunities = recruitment.explore_vacancies(db, student_user)

    assert len(opportunities) == 1
    assert opportunities[0]["vacancy_id"] == vacancy.id
    assert opportunities[0]["careers"] == ["Engineering"]
    assert opportunities[0]["competencies"] == []
    assert "location" in opportunities[0]


def test_student_can_manage_professional_profile_without_changing_academics(
    recruitment_session,
) -> None:
    db, _company_user, student_user, students, _vacancy = recruitment_session

    updated = update_student_profile(
        db,
        actor=student_user,
        payload=StudentSelfProfileUpdate(
            first_name="Updated",
            professional_summary="Interested in data engineering.",
            availability_hours_per_week=20,
            preferred_modality="hybrid",
        ),
    )

    assert updated.first_name == "Updated"
    assert updated.professional_summary == "Interested in data engineering."
    assert updated.availability_hours_per_week == 20
    assert updated.career_id == students[0].career_id
    assert updated.semester == students[0].semester


def test_student_submits_competency_evidence_pending_university_review(
    recruitment_session,
) -> None:
    db, _company_user, student_user, students, _vacancy = recruitment_session
    competency = Competency(
        code="PY",
        name="Python",
        category=CompetencyCategory.TECHNICAL,
    )
    db.add(competency)
    db.commit()

    submitted = submit_student_competency(
        db,
        actor=student_user,
        payload=StudentSelfCompetencyCreate(
            competency_id=competency.id,
            score=82,
            evidence_type="Proyecto",
            evidence_description="Proyecto académico de procesamiento de datos.",
        ),
    )

    assert submitted.source == "student_self_report"
    assert submitted.validation_status == ValidationStatus.PENDING
    assert submitted.evidence[0].validation_status == ValidationStatus.PENDING

    updated = update_student_competency(
        db,
        actor=student_user,
        assessment_id=submitted.id,
        payload=StudentSelfCompetencyUpdate(
            score=90,
            evidence_type="Portafolio",
            evidence_description="Evidencia ampliada del proyecto.",
        ),
    )
    assert updated.score == 90
    assert updated.validation_status == ValidationStatus.PENDING
    assert len(updated.evidence) == 2

    with pytest.raises(HTTPException) as error:
        update_student_competency(
            db,
            actor=db.get(User, students[1].user_id),
            assessment_id=submitted.id,
            payload=StudentSelfCompetencyUpdate(
                evidence_type="Portafolio",
                evidence_description="No autorizado.",
            ),
        )
    assert error.value.status_code == 404

    university_competency = Competency(
        code="AD",
        name="Administration",
        category=CompetencyCategory.OTHER,
    )
    db.add(university_competency)
    db.flush()
    university_assessment = StudentCompetency(
        student_id=students[0].id,
        competency_id=university_competency.id,
        source="university_review",
        validation_status=ValidationStatus.PENDING,
    )
    db.add(university_assessment)
    db.commit()
    with pytest.raises(HTTPException) as error:
        update_student_competency(
            db,
            actor=student_user,
            assessment_id=university_assessment.id,
            payload=StudentSelfCompetencyUpdate(
                evidence_type="Portafolio",
                evidence_description="No autorizado.",
            ),
        )
    assert error.value.status_code == 403


def test_terminal_applications_and_invitations_can_be_retried(recruitment_session) -> None:
    db, company_user, student_user, _students, vacancy = recruitment_session

    first_application = recruitment.apply_to_vacancy(db, student_user, vacancy.id, None)
    recruitment.withdraw_application(db, student_user, first_application.id)
    second_application = recruitment.apply_to_vacancy(db, student_user, vacancy.id, None)
    assert second_application.id != first_application.id
    assert db.query(RecruitmentApplication).count() == 2

    first_invitation = recruitment.invite_student(
        db, company_user, vacancy.id, second_application.student_id, None, None
    )
    recruitment.respond_invitation(
        db, student_user, first_invitation.id, "RECHAZADA_ESTUDIANTE", None
    )
    second_invitation = recruitment.invite_student(
        db, company_user, vacancy.id, second_application.student_id, None, None
    )
    assert second_invitation.id != first_invitation.id
    assert db.query(RecruitmentInvitation).count() == 2


def test_student_rejection_releases_pending_application_linkage(recruitment_session) -> None:
    db, company_user, student_user, _students, vacancy = recruitment_session

    application = recruitment.apply_to_vacancy(db, student_user, vacancy.id, None)
    recruitment.decide_application(
        db, company_user, application.id, "ACEPTADA_EMPRESA", None
    )
    linkage = db.query(RecruitmentLinkage).filter_by(application_id=application.id).one()
    recruitment.respond_application_linkage(db, student_user, linkage.id, False, "No disponible")

    assert application.status == "RETIRADA_ESTUDIANTE"
    assert linkage.status == "CANCELADA"
    assert recruitment._reserved_count(db, vacancy.id) == 0

    retry = recruitment.apply_to_vacancy(db, student_user, vacancy.id, None)
    recruitment.decide_application(db, company_user, retry.id, "ACEPTADA_EMPRESA", None)
    assert db.query(RecruitmentLinkage).count() == 1
    assert linkage.application_id == retry.id
    assert linkage.status == "PENDIENTE"
