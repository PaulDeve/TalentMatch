from datetime import date
from collections.abc import Iterator

import pytest
from pydantic import SecretStr
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.database.base import Base
from app.database.session import get_db
import app.models  # noqa: F401
from app.main import app
from app.models.catalog import Career, Competency
from app.models.calls import Call
from app.models.enums import (
    CallStatus,
    CompetencyCategory,
    OptimizationMethod,
    OptimizationStatus,
    UserRole,
)
from app.models.identity import Role, User
from app.models.optimization import AuditLog, OptimizationAssignment, OptimizationRun
from app.models.participation import Company, Student, Vacancy
from app.models.recruitment import RecruitmentStateHistory
from app.security.passwords import hash_password


@pytest.fixture
def auth_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, Engine]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    with Session(engine) as db:
        admin_role = Role(name=UserRole.ADMIN, description="Administrador")
        coordinator_role = Role(name=UserRole.COORDINATOR, description="Coordinador")
        student_role = Role(name=UserRole.STUDENT, description="Estudiante")
        company_role = Role(name=UserRole.COMPANY, description="Empresa")
        admin = User(
            username="admin",
            email="admin@example.edu",
            password_hash=hash_password("correct-horse-battery"),
            display_name="Admin de prueba",
            roles=[admin_role],
        )
        coordinator = User(
            username="coordinator",
            email="coord@example.edu",
            password_hash=hash_password("correct-horse-battery"),
            display_name="Coordinación",
            roles=[coordinator_role],
        )
        db.add_all([admin, coordinator, student_role, company_role])
        db.commit()

    def override_get_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(settings, "jwt_secret_key", SecretStr("test-secret-key-with-at-least-32-characters"))

    with TestClient(app) as client:
        yield client, engine

    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def test_login_returns_bearer_token_and_me_hides_password_hash(auth_client) -> None:
    client, _engine = auth_client

    response = client.post(
        "/api/auth/login",
        json={"email": "ADMIN@example.edu", "password": "correct-horse-battery"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["roles"] == ["admin"]
    assert "password_hash" not in body["user"]

    profile = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert profile.status_code == 200
    assert profile.json()["email"] == "admin@example.edu"
    assert "password_hash" not in profile.json()


def test_public_student_registration_creates_own_portal_profile(auth_client) -> None:
    client, engine = auth_client
    with Session(engine) as db:
        career = Career(code="SELF-CAREER", name="Carrera de autoservicio")
        db.add(career)
        db.commit()
        career_id = career.id

    response = client.post(
        "/api/auth/register/student",
        json={
            "email": "new.student@example.edu",
            "password": "student-password-2026",
            "first_name": "Nuevo",
            "last_name": "Estudiante",
            "career_id": career_id,
            "semester": 4,
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["user"]["roles"] == ["student"]
    assert body["user"]["email"] == "new.student@example.edu"
    assert "password_hash" not in body["user"]
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    profile = client.get("/api/portal/student", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["profile"]["email"] == "new.student@example.edu"
    assert profile.json()["profile"]["career_id"] == career_id
    assert profile.json()["profile"]["has_portal_account"] is True
    assert client.get("/api/admin/users", headers=headers).status_code == 403

    forged_role = client.post(
        "/api/auth/register/student",
        json={
            "email": "forged.student@example.edu",
            "password": "student-password-2026",
            "first_name": "Sin",
            "last_name": "Privilegios",
            "career_id": career_id,
            "semester": 1,
            "roles": ["admin"],
        },
    )
    assert forged_role.status_code == 422


def test_public_company_registration_creates_private_company_membership(auth_client) -> None:
    client, _engine = auth_client
    response = client.post(
        "/api/auth/register/company",
        json={
            "email": "contact@self-company.example",
            "password": "company-password-2026",
            "display_name": "Contacto de prueba",
            "company": {
                "commercial_name": "Empresa de autoservicio",
                "tax_id": "SELF-REG-001",
            },
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["user"]["roles"] == ["company"]
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    companies = client.get("/api/companies", headers=headers)
    assert companies.status_code == 200
    assert companies.json()["total"] == 1
    assert companies.json()["items"][0]["commercial_name"] == "Empresa de autoservicio"
    assert companies.json()["items"][0]["contact_name"] == "Contacto de prueba"
    assert client.get("/api/admin/users", headers=headers).status_code == 403


def test_recruitment_chat_requires_a_shared_active_application_and_participants(
    auth_client,
) -> None:
    client, _engine = auth_client
    admin_headers = _login(client, "admin@example.edu")
    career = client.post(
        "/api/careers",
        headers=admin_headers,
        json={"code": "CHAT-CAREER", "name": "Carrera con chat"},
    )
    competency = client.post(
        "/api/competencies",
        headers=admin_headers,
        json={
            "code": "CHAT-COMPETENCY",
            "name": "Comunicación",
            "category": "other",
        },
    )
    assert career.status_code == 201
    assert competency.status_code == 201

    company_registration = client.post(
        "/api/auth/register/company",
        json={
            "email": "chat.company@example.com",
            "password": "company-password-2026",
            "display_name": "Empresa Chat",
            "company": {"commercial_name": "Empresa Chat"},
        },
    )
    student_registrations = [
        client.post(
            "/api/auth/register/student",
            json={
                "email": f"chat.student{index}@example.edu",
                "password": "student-password-2026",
                "first_name": f"Estudiante {index}",
                "last_name": "Chat",
                "career_id": career.json()["id"],
                "semester": 4,
            },
        )
        for index in (1, 2)
    ]
    assert company_registration.status_code == 201
    assert all(response.status_code == 201 for response in student_registrations)
    company_headers = {
        "Authorization": f"Bearer {company_registration.json()['access_token']}"
    }
    student_headers = [
        {"Authorization": f"Bearer {response.json()['access_token']}"}
        for response in student_registrations
    ]
    student_profiles = [
        client.get("/api/portal/student", headers=headers).json()["profile"]
        for headers in student_headers
    ]

    company = client.get("/api/companies", headers=company_headers).json()["items"][0]
    vacancy = client.post(
        "/api/vacancies",
        headers=company_headers,
        json={
            "company_id": company["id"],
            "title": "Vacante con chat",
            "professional_area": "Tecnologia",
            "description": "Oportunidad para probar el chat.",
            "capacity": 2,
            "career_ids": [career.json()["id"]],
            "competencies": [
                {
                    "competency_id": competency.json()["id"],
                    "minimum_score": 0,
                    "weight_percent": 100,
                    "is_mandatory": True,
                }
            ],
        },
    )
    assert vacancy.status_code == 201
    published = client.patch(
        f"/api/vacancies/{vacancy.json()['id']}",
        headers=company_headers,
        json={"status": "open"},
    )
    assert published.status_code == 200
    thread_url = (
        f"/api/recruitment/chat/{vacancy.json()['id']}/"
        f"{student_profiles[0]['id']}"
    )

    unavailable_before_application = client.get(
        thread_url,
        headers=student_headers[0],
    )
    assert unavailable_before_application.status_code == 404
    application = client.post(
        f"/api/recruitment/vacancies/{vacancy.json()['id']}/applications",
        headers=student_headers[0],
        json={"cover_letter": "Me interesa la vacante."},
    )
    assert application.status_code == 200

    unrelated_student = client.get(thread_url, headers=student_headers[1])
    admin_cannot_access = client.get(thread_url, headers=admin_headers)
    assert unrelated_student.status_code == 404
    assert admin_cannot_access.status_code == 403

    first_message = client.post(
        thread_url,
        headers=student_headers[0],
        json={"content": "   "},
    )
    assert first_message.status_code == 422
    first_message = client.post(
        thread_url,
        headers=student_headers[0],
        json={"content": "Hola, quisiera conocer más sobre la vacante."},
    )
    assert first_message.status_code == 201
    assert first_message.json()["sender_name"] == "Estudiante 1 Chat"
    company_thread = client.get(thread_url, headers=company_headers)
    assert company_thread.status_code == 200
    assert company_thread.json()["can_send"] is True
    assert [item["content"] for item in company_thread.json()["messages"]] == [
        "Hola, quisiera conocer más sobre la vacante."
    ]
    company_notifications = client.get(
        "/api/notifications",
        headers=company_headers,
    )
    assert any(
        notification["title"] == "Nuevo mensaje de reclutamiento"
        for notification in company_notifications.json()
    )

    reply = client.post(
        thread_url,
        headers=company_headers,
        json={"content": "Hola, con gusto te comparto los detalles."},
    )
    assert reply.status_code == 201
    student_thread = client.get(thread_url, headers=student_headers[0])
    assert [item["sender_name"] for item in student_thread.json()["messages"]] == [
        "Estudiante 1 Chat",
        "Empresa Chat",
    ]
    student_notifications = client.get(
        "/api/notifications",
        headers=student_headers[0],
    )
    assert any(
        notification["title"] == "Nuevo mensaje de reclutamiento"
        for notification in student_notifications.json()
    )

    rejected = client.post(
        f"/api/recruitment/applications/{application.json()['id']}/decision",
        headers=company_headers,
        json={"status": "RECHAZADA_EMPRESA", "notes": "Vacante cerrada."},
    )
    assert rejected.status_code == 200
    closed_thread = client.get(thread_url, headers=company_headers)
    assert closed_thread.json()["can_send"] is False
    closed_message = client.post(
        thread_url,
        headers=student_headers[0],
        json={"content": "¿Puedo enviar otro mensaje?"},
    )
    assert closed_message.status_code == 409

    invitation = client.post(
        f"/api/recruitment/vacancies/{vacancy.json()['id']}/invitations",
        headers=company_headers,
        json={"student_id": student_profiles[1]["id"]},
    )
    assert invitation.status_code == 200
    invitation_thread_url = (
        f"/api/recruitment/chat/{vacancy.json()['id']}/"
        f"{student_profiles[1]['id']}"
    )
    invitation_message = client.post(
        invitation_thread_url,
        headers=company_headers,
        json={"content": "Nos interesa tu perfil para esta oportunidad."},
    )
    assert invitation_message.status_code == 201
    invited_student_thread = client.get(
        invitation_thread_url,
        headers=student_headers[1],
    )
    assert invited_student_thread.status_code == 200
    assert invited_student_thread.json()["can_send"] is True
    assert invited_student_thread.json()["messages"][0]["content"] == (
        "Nos interesa tu perfil para esta oportunidad."
    )


def test_public_accounts_get_provisional_matching_without_staff_review(auth_client) -> None:
    client, engine = auth_client
    with Session(engine) as db:
        career = Career(code="DIRECT-CAREER", name="Carrera directa")
        competency = Competency(
            code="DIRECT-PYTHON",
            name="Python",
            category=CompetencyCategory.TECHNICAL,
        )
        db.add_all([career, competency])
        db.commit()
        career_id = career.id
        competency_id = competency.id

    student_registration = client.post(
        "/api/auth/register/student",
        json={
            "email": "direct.student@example.edu",
            "password": "student-password-2026",
            "first_name": "Estudiante",
            "last_name": "Directo",
            "career_id": career_id,
            "semester": 4,
        },
    )
    company_registration = client.post(
        "/api/auth/register/company",
        json={
            "email": "direct.company@example.com",
            "password": "company-password-2026",
            "display_name": "Empresa Directa",
            "company": {"commercial_name": "Empresa Directa"},
        },
    )
    assert student_registration.status_code == 201
    assert company_registration.status_code == 201
    student_headers = {
        "Authorization": f"Bearer {student_registration.json()['access_token']}"
    }
    company_headers = {
        "Authorization": f"Bearer {company_registration.json()['access_token']}"
    }

    self_report = client.post(
        "/api/portal/student/competencies",
        headers=student_headers,
        json={
            "competency_id": competency_id,
            "score": 85,
            "evidence_type": "portfolio",
            "evidence_description": "Proyecto personal de Python.",
        },
    )
    assert self_report.status_code == 201
    assert self_report.json()["validation_status"] == "pending"

    company = client.get("/api/companies", headers=company_headers)
    assert company.status_code == 200
    vacancy = client.post(
        "/api/vacancies",
        headers=company_headers,
        json={
            "company_id": company.json()["items"][0]["id"],
            "title": "Práctica de desarrollo",
            "professional_area": "Tecnología",
            "description": "Oportunidad publicada por la empresa.",
            "capacity": 1,
            "career_ids": [career_id],
            "competencies": [
                {
                    "competency_id": competency_id,
                    "minimum_score": 70,
                    "weight_percent": 100,
                    "is_mandatory": True,
                }
            ],
        },
    )
    assert vacancy.status_code == 201
    published_vacancy = client.patch(
        f"/api/vacancies/{vacancy.json()['id']}",
        headers=company_headers,
        json={"status": "open"},
    )
    assert published_vacancy.status_code == 200

    recommendations = client.get(
        f"/api/recruitment/vacancies/{vacancy.json()['id']}/students",
        headers=company_headers,
    )
    opportunities = client.get(
        "/api/recruitment/opportunities",
        headers=student_headers,
    )
    recommendation = recommendations.json()[0]
    opportunity = opportunities.json()[0]
    for match in (recommendation, opportunity):
        assert match["compatibility_score"] == 85.0
        assert match["provisional"] is True
        assert match["eligible"] is False
        assert "todavía no están verificadas" in " ".join(match["reasons"])


def test_change_password_rotates_token_and_audits_change(auth_client) -> None:
    client, engine = auth_client
    old_headers = _login(client, "admin@example.edu")
    invalid_current_password = client.post(
        "/api/auth/change-password",
        headers=old_headers,
        json={
            "current_password": "wrong-current-password",
            "new_password": "new-correct-horse-battery-456",
        },
    )
    reused_password = client.post(
        "/api/auth/change-password",
        headers=old_headers,
        json={
            "current_password": "correct-horse-battery",
            "new_password": "correct-horse-battery",
        },
    )
    short_password = client.post(
        "/api/auth/change-password",
        headers=old_headers,
        json={
            "current_password": "correct-horse-battery",
            "new_password": "short",
        },
    )

    assert invalid_current_password.status_code == 400
    assert reused_password.status_code == 422
    assert short_password.status_code == 422

    changed = client.post(
        "/api/auth/change-password",
        headers=old_headers,
        json={
            "current_password": "correct-horse-battery",
            "new_password": "new-correct-horse-battery-456",
        },
    )
    assert changed.status_code == 200
    new_headers = {"Authorization": f"Bearer {changed.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=old_headers).status_code == 401
    assert client.get("/api/auth/me", headers=new_headers).status_code == 200
    assert client.post(
        "/api/auth/login",
        json={"email": "admin@example.edu", "password": "correct-horse-battery"},
    ).status_code == 401
    assert client.post(
        "/api/auth/login",
        json={
            "email": "admin@example.edu",
            "password": "new-correct-horse-battery-456",
        },
    ).status_code == 200

    with Session(engine) as db:
        user = db.query(User).filter(User.email == "admin@example.edu").one()
        audit = (
            db.query(AuditLog)
            .filter(
                AuditLog.actor_user_id == user.id,
                AuditLog.action == "user.password_changed",
            )
            .one()
        )
        assert user.auth_version == 1
        assert audit.entity_id == str(user.id)


def test_bad_password_and_missing_authentication_are_rejected(auth_client) -> None:
    client, _engine = auth_client

    login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.edu", "password": "incorrect-password"},
    )
    unknown_account = client.post(
        "/api/auth/login",
        json={"email": "missing@example.edu", "password": "incorrect-password"},
    )
    protected = client.get("/api/admin/users")

    assert login.status_code == 401
    assert unknown_account.status_code == 401
    assert unknown_account.json() == login.json()
    assert protected.status_code == 401


def test_roles_are_enforced_and_admin_can_create_users(auth_client) -> None:
    client, _engine = auth_client
    admin_login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.edu", "password": "correct-horse-battery"},
    )
    admin_token = admin_login.json()["access_token"]
    listed = client.get(
        "/api/admin/users",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert "password_hash" not in listed.text

    coordinator_login = client.post(
        "/api/auth/login",
        json={"email": "coord@example.edu", "password": "correct-horse-battery"},
    )
    coordinator_token = coordinator_login.json()["access_token"]

    forbidden = client.get(
        "/api/admin/users",
        headers={"Authorization": f"Bearer {coordinator_token}"},
    )
    created = client.post(
        "/api/admin/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "email": "new.student@example.edu",
            "password": "a-strong-password-123",
            "display_name": "Nuevo estudiante",
            "roles": ["student"],
        },
    )

    assert forbidden.status_code == 403
    assert created.status_code == 201
    assert created.json()["roles"] == ["student"]
    assert "password" not in created.json()


def test_analytics_requires_university_staff(auth_client) -> None:
    client, engine = auth_client
    unauthenticated = client.get("/api/analytics/calls/1")

    with Session(engine) as db:
        company_role = db.query(Role).filter(Role.name == UserRole.COMPANY).one()
        company_user = User(
            username="analytics-company",
            email="analytics.company@example.edu",
            password_hash=hash_password("correct-horse-battery"),
            display_name="Cuenta de empresa",
            roles=[company_role],
        )
        db.add(company_user)
        db.commit()

    company_headers = _login(client, "analytics.company@example.edu")
    forbidden = client.get("/api/analytics/calls/1", headers=company_headers)

    assert unauthenticated.status_code == 401
    assert forbidden.status_code == 403


def test_analytics_returns_empty_metrics_without_persisted_runs(auth_client) -> None:
    client, _engine = auth_client
    headers = _login(client, "admin@example.edu")
    call = client.post(
        "/api/calls",
        headers=headers,
        json={
            "name": "Convocatoria sin métricas",
            "academic_period": "2026-II",
            "opens_on": "2026-07-01",
            "closes_on": "2026-08-01",
        },
    )
    assert call.status_code == 201

    response = client.get(f"/api/analytics/calls/{call.json()['id']}", headers=headers)

    assert response.status_code == 200
    assert response.json()["latest_matching_run_count"] == 0
    assert response.json()["eligible_rate_percent"] is None
    assert response.json()["mean_eligible_compatibility"] is None
    assert response.json()["latest_optimization"] is None
    assert all(bucket["count"] == 0 for bucket in response.json()["compatibility_buckets"])


def test_deactivating_a_user_revokes_existing_token(auth_client) -> None:
    client, _engine = auth_client
    coordinator_token = client.post(
        "/api/auth/login",
        json={"email": "coord@example.edu", "password": "correct-horse-battery"},
    ).json()["access_token"]
    admin_token = client.post(
        "/api/auth/login",
        json={"email": "admin@example.edu", "password": "correct-horse-battery"},
    ).json()["access_token"]
    coordinator_id = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {coordinator_token}"},
    ).json()["id"]

    deactivated = client.patch(
        f"/api/admin/users/{coordinator_id}/status",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"is_active": False},
    )
    profile = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {coordinator_token}"},
    )

    assert deactivated.status_code == 200
    assert profile.status_code == 401


def test_admin_cannot_deactivate_self(auth_client) -> None:
    client, _engine = auth_client
    token = client.post(
        "/api/auth/login",
        json={"email": "admin@example.edu", "password": "correct-horse-battery"},
    ).json()["access_token"]
    response = client.patch(
        "/api/admin/users/1/status",
        headers={"Authorization": f"Bearer {token}"},
        json={"is_active": False},
    )

    assert response.status_code == 409


def test_authentication_fails_closed_without_a_jwt_secret(auth_client, monkeypatch) -> None:
    client, _engine = auth_client
    monkeypatch.setattr(settings, "jwt_secret_key", None)

    response = client.post(
        "/api/auth/login",
        json={"email": "admin@example.edu", "password": "correct-horse-battery"},
    )

    assert response.status_code == 503


def test_academic_crud_requires_staff_and_preserves_academic_validation(auth_client) -> None:
    client, _engine = auth_client
    admin_token = client.post(
        "/api/auth/login",
        json={"email": "admin@example.edu", "password": "correct-horse-battery"},
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    career = client.post(
        "/api/careers",
        headers=admin_headers,
        json={"code": "CS", "name": "Ciencias de datos", "faculty": "Ingeniería"},
    )
    assert career.status_code == 201
    career_id = career.json()["id"]

    competency = client.post(
        "/api/competencies",
        headers=admin_headers,
        json={"code": "PY", "name": "Python", "category": "technical"},
    )
    assert competency.status_code == 201

    student = client.post(
        "/api/students",
        headers=admin_headers,
        json={"code": "ANON-01", "career_id": career_id, "semester": 5},
    )
    assert student.status_code == 201
    student_id = student.json()["id"]
    assert student.json()["is_eligible"] is False
    assert student.json()["weighted_average"] is None

    assessment = client.post(
        f"/api/students/{student_id}/competencies",
        headers=admin_headers,
        json={
            "competency_id": competency.json()["id"],
            "score": 82,
            "source": "project",
            "evidence_type": "portfolio",
            "evidence_description": "Proyecto académico documentado",
        },
    )
    assert assessment.status_code == 201
    assert assessment.json()["validation_status"] == "pending"
    assert assessment.json()["evidence"][0]["validation_status"] == "pending"

    illicit_academic_update = client.patch(
        f"/api/students/{student_id}",
        headers=admin_headers,
        json={"weighted_average": 99},
    )
    forbidden_eligibility_update = client.patch(
        f"/api/students/{student_id}",
        headers=admin_headers,
        json={"is_eligible": True},
    )
    invalid_competency_score = client.post(
        f"/api/students/{student_id}/competencies",
        headers=admin_headers,
        json={
            "competency_id": competency.json()["id"],
            "score": 101,
            "source": "project",
            "evidence_type": "portfolio",
            "evidence_description": "Proyecto académico documentado",
        },
    )
    verified = client.post(
        f"/api/students/{student_id}/competencies/{assessment.json()['id']}/review",
        headers=admin_headers,
        json={"score": 82, "validation_status": "verified"},
    )
    duplicate_review = client.post(
        f"/api/students/{student_id}/competencies/{assessment.json()['id']}/review",
        headers=admin_headers,
        json={"score": 90, "validation_status": "verified"},
    )
    career_page = client.get("/api/careers?search=datos", headers=admin_headers)
    student_page = client.get(
        f"/api/students?career_id={career_id}&search=ANON",
        headers=admin_headers,
    )

    assert illicit_academic_update.status_code == 422
    assert forbidden_eligibility_update.status_code == 422
    assert invalid_competency_score.status_code == 422
    assert verified.status_code == 200
    assert verified.json()["validation_status"] == "verified"
    assert duplicate_review.status_code == 409
    assert career_page.json()["total"] == 1
    assert student_page.json()["total"] == 1


def test_companies_and_students_cannot_read_private_academic_records(auth_client) -> None:
    client, _engine = auth_client
    with Session(_engine) as db:
        company_role = db.query(Role).filter(Role.name == UserRole.COMPANY).one()
        company_user = User(
            username="company",
            email="company@example.edu",
            password_hash=hash_password("correct-horse-battery"),
            display_name="Empresa",
            roles=[company_role],
        )
        db.add(company_user)
        db.commit()

    token = client.post(
        "/api/auth/login",
        json={"email": "company@example.edu", "password": "correct-horse-battery"},
    ).json()["access_token"]
    response = client.get(
        "/api/students",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_company_isolation_and_vacancy_publication_validation(auth_client) -> None:
    client, engine = auth_client
    admin_headers = {
        "Authorization": "Bearer "
        + client.post(
            "/api/auth/login",
            json={"email": "admin@example.edu", "password": "correct-horse-battery"},
        ).json()["access_token"]
    }
    company_a = client.post(
        "/api/companies",
        headers=admin_headers,
        json={"commercial_name": "Empresa A", "sector": "Tecnología"},
    )
    company_b = client.post(
        "/api/companies",
        headers=admin_headers,
        json={"commercial_name": "Empresa B", "sector": "Finanzas"},
    )
    career_one = client.post(
        "/api/careers",
        headers=admin_headers,
        json={"code": "DATA", "name": "Ciencia de datos"},
    )
    career_two = client.post(
        "/api/careers",
        headers=admin_headers,
        json={"code": "SOFT", "name": "Ingeniería de software"},
    )
    competency_one = client.post(
        "/api/competencies",
        headers=admin_headers,
        json={"code": "PYTHON", "name": "Python", "category": "technical"},
    )
    competency_two = client.post(
        "/api/competencies",
        headers=admin_headers,
        json={"code": "SQL", "name": "SQL", "category": "technical"},
    )
    assert all(
        response.status_code == 201
        for response in (company_a, company_b, career_one, career_two, competency_one, competency_two)
    )

    with Session(engine) as db:
        company_role = db.query(Role).filter(Role.name == UserRole.COMPANY).one()
        company_user = User(
            username="company-a",
            email="company.a@example.edu",
            password_hash=hash_password("correct-horse-battery"),
            display_name="Empresa A",
            roles=[company_role],
        )
        db.add(company_user)
        db.commit()
        company_user_id = company_user.id

    association = client.post(
        f"/api/companies/{company_a.json()['id']}/users",
        headers=admin_headers,
        json={"user_id": company_user_id, "is_company_admin": True},
    )
    company_login = client.post(
        "/api/auth/login",
        json={"email": "company.a@example.edu", "password": "correct-horse-battery"},
    )
    company_headers = {"Authorization": f"Bearer {company_login.json()['access_token']}"}

    own_companies = client.get("/api/companies", headers=company_headers)
    company_careers = client.get("/api/careers", headers=company_headers)
    company_competencies = client.get("/api/competencies", headers=company_headers)
    company_memberships = client.get(
        f"/api/companies/{company_a.json()['id']}/users",
        headers=admin_headers,
    )
    private_company = client.get(
        f"/api/companies/{company_b.json()['id']}",
        headers=company_headers,
    )
    vacancy_payload = {
        "company_id": company_a.json()["id"],
        "title": "Practicante de datos",
        "professional_area": "Analítica",
        "description": "Apoyo en proyectos de análisis.",
        "capacity": 2,
        "career_ids": [career_one.json()["id"], career_two.json()["id"]],
        "competencies": [
            {
                "competency_id": competency_one.json()["id"],
                "minimum_score": 70,
                "weight_percent": 50,
                "is_mandatory": False,
            },
            {
                "competency_id": competency_two.json()["id"],
                "minimum_score": 60,
                "weight_percent": 50,
                "is_mandatory": False,
            },
        ],
        "requirements": [
            {
                "requirement_type": "academic",
                "description": "Carta de presentación universitaria.",
                "is_mandatory": True,
            }
        ],
    }
    created_vacancy = client.post(
        "/api/vacancies",
        headers=company_headers,
        json=vacancy_payload,
    )
    rejected_publication = client.patch(
        f"/api/vacancies/{created_vacancy.json()['id']}",
        headers=company_headers,
        json={"status": "open"},
    )
    rejected_null_careers = client.patch(
        f"/api/vacancies/{created_vacancy.json()['id']}",
        headers=company_headers,
        json={"career_ids": None},
    )
    rejected_date_order = client.patch(
        f"/api/vacancies/{created_vacancy.json()['id']}",
        headers=company_headers,
        json={"available_from": "2026-03-01", "available_until": "2026-02-01"},
    )
    publishable_competencies = [
        {**vacancy_payload["competencies"][0], "is_mandatory": True},
        vacancy_payload["competencies"][1],
    ]
    published = client.patch(
        f"/api/vacancies/{created_vacancy.json()['id']}",
        headers=company_headers,
        json={
            "status": "open",
            "competencies": publishable_competencies,
            "requirements": [
                {
                    "requirement_type": "schedule",
                    "description": "Disponibilidad de veinte horas semanales.",
                    "is_mandatory": True,
                }
            ],
        },
    )
    cross_company_vacancy = client.post(
        "/api/vacancies",
        headers=company_headers,
        json={**vacancy_payload, "company_id": company_b.json()["id"]},
    )

    assert association.status_code == 201
    assert company_careers.status_code == 200
    assert company_competencies.status_code == 200
    assert company_memberships.status_code == 200
    assert company_memberships.json()[0]["user_id"] == company_user_id
    assert own_companies.json()["total"] == 1
    assert own_companies.json()["items"][0]["id"] == company_a.json()["id"]
    assert private_company.status_code == 404
    assert created_vacancy.status_code == 201
    assert created_vacancy.json()["status"] == "draft"
    assert created_vacancy.json()["career_ids"] == [career_one.json()["id"], career_two.json()["id"]]
    assert [item["weight_percent"] for item in created_vacancy.json()["competencies"]] == [
        "50.000000",
        "50.000000",
    ]
    assert rejected_publication.status_code == 422
    assert rejected_null_careers.status_code == 422
    assert rejected_date_order.status_code == 422
    assert published.status_code == 200
    assert published.json()["status"] == "open"
    assert published.json()["requirements"][0]["description"] == "Disponibilidad de veinte horas semanales."
    assert cross_company_vacancy.status_code == 404
    deactivate_foreign_company = client.patch(
        f"/api/companies/{company_a.json()['id']}",
        headers=company_headers,
        json={"is_active": False},
    )
    assert deactivate_foreign_company.status_code == 403


def test_vacancy_rejects_weights_not_equal_to_one_hundred(auth_client) -> None:
    client, _engine = auth_client
    headers = {
        "Authorization": "Bearer "
        + client.post(
            "/api/auth/login",
            json={"email": "admin@example.edu", "password": "correct-horse-battery"},
        ).json()["access_token"]
    }
    company = client.post(
        "/api/companies",
        headers=headers,
        json={"commercial_name": "Empresa pesos"},
    )
    career = client.post(
        "/api/careers",
        headers=headers,
        json={"code": "WEIGHTS", "name": "Carrera pesos"},
    )
    competency = client.post(
        "/api/competencies",
        headers=headers,
        json={"code": "EXCEL", "name": "Excel", "category": "technical"},
    )
    response = client.post(
        "/api/vacancies",
        headers=headers,
        json={
            "company_id": company.json()["id"],
            "title": "Analista",
            "professional_area": "Finanzas",
            "description": "Análisis y reportes.",
            "capacity": 1,
            "career_ids": [career.json()["id"]],
            "competencies": [
                {
                    "competency_id": competency.json()["id"],
                    "minimum_score": 50,
                    "weight_percent": 99,
                }
            ],
        },
    )

    assert response.status_code == 422

    excessive_precision = client.post(
        "/api/vacancies",
        headers=headers,
        json={
            "company_id": company.json()["id"],
            "title": "Analista",
            "professional_area": "Finanzas",
            "description": "Análisis y reportes.",
            "capacity": 1,
            "career_ids": [career.json()["id"]],
            "competencies": [
                {
                    "competency_id": competency.json()["id"],
                    "minimum_score": 50,
                    "weight_percent": 50.00001,
                }
            ],
        },
    )
    assert excessive_precision.status_code == 422
    assert "100 %" in response.json()["detail"]


def _login(client, email: str, password: str = "correct-horse-battery") -> dict[str, str]:
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_student_portal_linking_access_and_own_data(auth_client) -> None:
    client, engine = auth_client
    admin_headers = _login(client, "admin@example.edu")
    unauthenticated = client.get("/api/portal/student")
    career = client.post(
        "/api/careers",
        headers=admin_headers,
        json={"code": "PORTAL-DATA", "name": "Ciencia de datos"},
    )
    student = client.post(
        "/api/students",
        headers=admin_headers,
        json={
            "code": "PORTAL-STUDENT-1",
            "career_id": career.json()["id"],
            "first_name": "Ana",
            "last_name": "Pérez",
            "semester": 7,
        },
    )
    student_user = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "portal.student@example.edu",
            "password": "a-strong-password-123",
            "display_name": "Ana Pérez",
            "roles": ["student"],
        },
    )
    company_user = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "portal.company@example.edu",
            "password": "a-strong-password-123",
            "display_name": "Cuenta empresa",
            "roles": ["company"],
        },
    )
    assert all(
        response.status_code in {200, 201}
        for response in (career, student, student_user, company_user)
    )

    student_headers = _login(client, "portal.student@example.edu", "a-strong-password-123")
    company_headers = _login(client, "portal.company@example.edu", "a-strong-password-123")
    assert unauthenticated.status_code == 401
    assert client.get("/api/portal/student", headers=company_headers).status_code == 403
    assert client.get("/api/portal/student", headers=student_headers).status_code == 409

    forbidden_link = client.patch(
        f"/api/students/{student.json()['id']}/portal-account",
        headers=_login(client, "coord@example.edu"),
        json={"user_email": "portal.student@example.edu"},
    )
    missing_account = client.patch(
        f"/api/students/{student.json()['id']}/portal-account",
        headers=admin_headers,
        json={"user_email": "missing.portal@example.edu"},
    )
    assert forbidden_link.status_code == 403
    assert missing_account.status_code == 404
    wrong_role = client.patch(
        f"/api/students/{student.json()['id']}/portal-account",
        headers=admin_headers,
        json={"user_email": "coord@example.edu"},
    )
    assert wrong_role.status_code == 422

    linked = client.patch(
        f"/api/students/{student.json()['id']}/portal-account",
        headers=admin_headers,
        json={"user_email": "PORTAL.STUDENT@example.edu"},
    )
    assert linked.status_code == 200
    assert linked.json()["has_portal_account"] is True
    second_student = client.post(
        "/api/students",
        headers=admin_headers,
        json={
            "code": "PORTAL-STUDENT-2",
            "career_id": career.json()["id"],
            "semester": 5,
        },
    )
    duplicate_link = client.patch(
        f"/api/students/{second_student.json()['id']}/portal-account",
        headers=admin_headers,
        json={"user_email": "portal.student@example.edu"},
    )
    inactive_user = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "inactive.portal@example.edu",
            "password": "a-strong-password-123",
            "display_name": "Cuenta inactiva",
            "roles": ["student"],
        },
    )
    deactivated_user = client.patch(
        f"/api/admin/users/{inactive_user.json()['id']}/status",
        headers=admin_headers,
        json={"is_active": False},
    )
    inactive_link = client.patch(
        f"/api/students/{second_student.json()['id']}/portal-account",
        headers=admin_headers,
        json={"user_email": "inactive.portal@example.edu"},
    )
    assert second_student.status_code == 201
    assert duplicate_link.status_code == 409
    assert deactivated_user.status_code == 200
    assert inactive_link.status_code == 409

    competency = client.post(
        "/api/competencies",
        headers=admin_headers,
        json={"code": "PORTAL-PY", "name": "Python", "category": "technical"},
    )
    assessment = client.post(
        f"/api/students/{student.json()['id']}/competencies",
        headers=admin_headers,
        json={
            "competency_id": competency.json()["id"],
            "score": 82,
            "source": "project",
            "evidence_type": "portfolio",
            "evidence_description": "Proyecto documentado.",
        },
    )
    assert assessment.status_code == 201

    with Session(engine) as db:
        profile = db.get(Student, student.json()["id"])
        draft_call = Call(
            name="Convocatoria privada",
            academic_period="2026-II",
            opens_on=date(2026, 7, 1),
            closes_on=date(2026, 8, 1),
            status=CallStatus.DRAFT,
            students=[profile],
        )
        published_call = Call(
            name="Convocatoria publicada",
            academic_period="2026-II",
            opens_on=date(2026, 7, 1),
            closes_on=date(2026, 8, 1),
            status=CallStatus.OPEN,
            students=[profile],
        )
        company = Company(commercial_name="Empresa portal")
        db.add_all([draft_call, published_call, company])
        db.flush()
        vacancy = Vacancy(
            company_id=company.id,
            title="Práctica de analítica",
            professional_area="Datos",
            description="Apoyo en análisis.",
            capacity=1,
        )
        run = OptimizationRun(
            call_id=published_call.id,
            method=OptimizationMethod.LEXICOGRAPHIC,
            solver="appsi_highs",
            status=OptimizationStatus.OPTIMAL,
            student_count=1,
            vacancy_count=1,
            eligible_pair_count=1,
        )
        db.add_all([vacancy, run])
        db.flush()
        db.add(
            OptimizationAssignment(
                run_id=run.id,
                student_id=profile.id,
                vacancy_id=vacancy.id,
                compatibility_score=84.5,
                eligibility_snapshot={"matching_run_id": 41},
                explanation="Competencias verificadas compatibles.",
            )
        )
        db.commit()

    portal = client.get("/api/portal/student", headers=student_headers)
    assert portal.status_code == 200
    body = portal.json()
    assert body["profile"]["code"] == "PORTAL-STUDENT-1"
    assert body["profile"]["email"] is None
    assert [item["competency_name"] for item in body["competencies"]] == ["Python"]
    assert body["competencies"][0]["validation_status"] == "pending"
    assert [item["call_name"] for item in body["calls"]] == ["Convocatoria publicada"]
    assert body["calls"][0]["proposal"]["vacancy_title"] == "Práctica de analítica"
    assert body["calls"][0]["proposal"]["company_name"] == "Empresa portal"
    assert body["calls"][0]["proposal"]["compatibility_score"] == "84.50"
    assert body["calls"][0]["proposal"]["matching_run_id"] == 41


def test_call_lifecycle_and_participant_validation(auth_client) -> None:
    client, engine = auth_client
    admin_headers = _login(client, "admin@example.edu")
    coordinator_headers = _login(client, "coord@example.edu")

    career = client.post(
        "/api/careers",
        headers=admin_headers,
        json={"code": "CALL-DATA", "name": "Ciencia de datos"},
    )
    student = client.post(
        "/api/students",
        headers=admin_headers,
        json={
            "code": "CALL-STUDENT-1",
            "career_id": career.json()["id"],
            "first_name": "Ana",
            "last_name": "Pérez",
            "semester": 7,
        },
    )
    company = client.post(
        "/api/companies",
        headers=admin_headers,
        json={"commercial_name": "Empresa convocatorias"},
    )
    competency = client.post(
        "/api/competencies",
        headers=admin_headers,
        json={"code": "CALL-PY", "name": "Python", "category": "technical"},
    )
    vacancy = client.post(
        "/api/vacancies",
        headers=admin_headers,
        json={
            "company_id": company.json()["id"],
            "title": "Práctica de datos",
            "professional_area": "Analítica",
            "description": "Apoyo en análisis de información.",
            "capacity": 1,
            "career_ids": [career.json()["id"]],
            "competencies": [
                {
                    "competency_id": competency.json()["id"],
                    "minimum_score": 60,
                    "weight_percent": 100,
                    "is_mandatory": True,
                }
            ],
        },
    )
    vacancy = client.patch(
        f"/api/vacancies/{vacancy.json()['id']}",
        headers=admin_headers,
        json={"status": "open"},
    )
    assert all(
        response.status_code in {200, 201}
        for response in (career, student, company, competency, vacancy)
    )

    call = client.post(
        "/api/calls",
        headers=coordinator_headers,
        json={
            "name": "Prácticas período 2026-II",
            "academic_period": "2026-II",
            "opens_on": "2026-07-01",
            "closes_on": "2026-08-01",
            "student_ids": [student.json()["id"]],
            "vacancy_ids": [vacancy.json()["id"]],
        },
    )
    assert call.status_code == 201
    assert call.json()["status"] == "draft"
    assert call.json()["student_labels"] == ["CALL-STUDENT-1 · Ana Pérez"]
    assert call.json()["vacancy_labels"] == ["Empresa convocatorias · Práctica de datos"]

    published = client.patch(
        f"/api/calls/{call.json()['id']}",
        headers=coordinator_headers,
        json={"status": "open"},
    )
    edit_published = client.patch(
        f"/api/calls/{call.json()['id']}",
        headers=coordinator_headers,
        json={"name": "Cambio no permitido"},
    )
    cancelled = client.patch(
        f"/api/calls/{call.json()['id']}",
        headers=coordinator_headers,
        json={"status": "cancelled"},
    )
    assert published.status_code == 200
    assert published.json()["status"] == "open"
    assert edit_published.status_code == 409
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    duplicate = client.post(
        "/api/calls",
        headers=admin_headers,
        json={
            "name": "Prácticas período 2026-II",
            "academic_period": "2026-II",
            "opens_on": "2026-07-01",
            "closes_on": "2026-08-01",
        },
    )
    assert duplicate.status_code == 409

    empty_call = client.post(
        "/api/calls",
        headers=admin_headers,
        json={
            "name": "Borrador sin participantes",
            "academic_period": "2026-II",
            "opens_on": "2026-07-01",
            "closes_on": "2026-08-01",
        },
    )
    rejected = client.patch(
        f"/api/calls/{empty_call.json()['id']}",
        headers=admin_headers,
        json={"status": "open"},
    )
    assert empty_call.status_code == 201
    assert rejected.status_code == 422

    with Session(engine) as db:
        company_role = db.query(Role).filter(Role.name == UserRole.COMPANY).one()
        company_user = User(
            username="calls-company",
            email="calls.company@example.edu",
            password_hash=hash_password("correct-horse-battery"),
            display_name="Cuenta empresa",
            roles=[company_role],
        )
        db.add(company_user)
        db.commit()
    company_response = client.get(
        "/api/calls",
        headers=_login(client, "calls.company@example.edu"),
    )
    assert company_response.status_code == 403


def test_call_rejects_reversed_dates_and_duplicate_participants(auth_client) -> None:
    client, _engine = auth_client
    response = client.post(
        "/api/calls",
        headers=_login(client, "admin@example.edu"),
        json={
            "name": "Fechas incorrectas",
            "academic_period": "2026-II",
            "opens_on": "2026-08-01",
            "closes_on": "2026-07-01",
            "student_ids": [1, 1],
        },
    )
    assert response.status_code == 422


def test_assignment_decision_flow_and_manual_reoptimization(auth_client) -> None:
    client, _engine = auth_client
    headers = _login(client, "admin@example.edu")
    career = client.post(
        "/api/careers",
        headers=headers,
        json={"code": "MATCH-DATA", "name": "Carrera matching"},
    )
    students = [
        client.post(
            "/api/students",
            headers=headers,
            json={
                "code": f"MATCH-{index}",
                "career_id": career.json()["id"],
                "first_name": f"Estudiante {index}",
                "semester": 2 if index == 4 else 7,
            },
        )
        for index in (1, 2, 3, 4)
    ]
    company = client.post(
        "/api/companies",
        headers=headers,
        json={"commercial_name": "Empresa matching"},
    )
    for student_index in (1, 2):
        account = client.post(
            "/api/admin/users",
            headers=headers,
            json={
                "email": f"decision.student{student_index}@example.edu",
                "password": "a-strong-password-123",
                "display_name": f"Estudiante {student_index}",
                "roles": ["student"],
            },
        )
        linked_account = client.patch(
            f"/api/students/{students[student_index - 1].json()['id']}/portal-account",
            headers=headers,
            json={"user_email": account.json()["email"]},
        )
        assert account.status_code == 201
        assert linked_account.status_code == 200
    company_account = client.post(
        "/api/admin/users",
        headers=headers,
        json={
            "email": "decision.company@example.edu",
            "password": "a-strong-password-123",
            "display_name": "Empresa matching",
            "roles": ["company"],
        },
    )
    company_membership = client.post(
        f"/api/companies/{company.json()['id']}/users",
        headers=headers,
        json={"user_id": company_account.json()["id"], "is_company_admin": True},
    )
    assert company_account.status_code == 201
    assert company_membership.status_code == 201
    python_skill = client.post(
        "/api/competencies",
        headers=headers,
        json={"code": "MATCH-PY", "name": "Python", "category": "technical"},
    )
    sql_skill = client.post(
        "/api/competencies",
        headers=headers,
        json={"code": "MATCH-SQL", "name": "SQL", "category": "technical"},
    )
    excel_skill = client.post(
        "/api/competencies",
        headers=headers,
        json={"code": "MATCH-XLS", "name": "Excel", "category": "technical"},
    )
    evaluations = (
        (0, python_skill, 90),
        (0, sql_skill, 80),
        (1, python_skill, 75),
        (1, excel_skill, 85),
    )
    for student_index, skill, score in evaluations:
        assessment = client.post(
            f"/api/students/{students[student_index].json()['id']}/competencies",
            headers=headers,
            json={
                "competency_id": skill.json()["id"],
                "score": score,
                "source": "Evaluación institucional",
                "evidence_type": "certificate",
                "evidence_description": f"Evidencia verificada de {skill.json()['name']}.",
            },
        )
        reviewed = client.post(
            f"/api/students/{students[student_index].json()['id']}/competencies/{assessment.json()['id']}/review",
            headers=headers,
            json={"score": score, "validation_status": "verified"},
        )
        assert assessment.status_code == 201
        assert reviewed.status_code == 200

    vacancy = client.post(
        "/api/vacancies",
        headers=headers,
        json={
            "company_id": company.json()["id"],
            "title": "Asistente de datos",
            "professional_area": "Analítica",
            "description": "Asistencia en el análisis de datos.",
            "capacity": 1,
            "minimum_semester": 6,
            "career_ids": [career.json()["id"]],
            "competencies": [
                {
                    "competency_id": python_skill.json()["id"],
                    "minimum_score": 70,
                    "weight_percent": 50,
                    "is_mandatory": True,
                },
                {
                    "competency_id": sql_skill.json()["id"],
                    "minimum_score": 70,
                    "weight_percent": 25,
                    "is_mandatory": True,
                    "alternative_group": "data-tools",
                },
                {
                    "competency_id": excel_skill.json()["id"],
                    "minimum_score": 70,
                    "weight_percent": 25,
                    "is_mandatory": True,
                    "alternative_group": "data-tools",
                },
            ],
        },
    )
    vacancy = client.patch(
        f"/api/vacancies/{vacancy.json()['id']}",
        headers=headers,
        json={"status": "open"},
    )
    call = client.post(
        "/api/calls",
        headers=headers,
        json={
            "name": "Matching de datos",
            "academic_period": "2026-II",
            "opens_on": "2026-07-01",
            "closes_on": "2026-08-01",
            "student_ids": [student.json()["id"] for student in students],
            "vacancy_ids": [vacancy.json()["id"]],
        },
    )
    published_call = client.patch(
        f"/api/calls/{call.json()['id']}",
        headers=headers,
        json={"status": "open"},
    )
    assert vacancy.status_code == 200
    assert call.status_code == 201
    assert published_call.status_code == 200

    matching = client.post(
        f"/api/calls/{call.json()['id']}/matching",
        headers=headers,
        json={"vacancy_id": vacancy.json()["id"]},
    )
    assert matching.status_code == 200
    report = matching.json()
    assert report["algorithm"] == "deterministic_compatibility_v1"
    assert report["eligible_count"] == 2
    assert report["review_required_count"] == 1
    assert report["ineligible_count"] == 1
    assert report["results"][0]["code"] == "MATCH-1"
    assert report["results"][0]["eligibility_status"] == "eligible"
    assert report["results"][0]["compatibility_score"] == "85.00"
    assert report["results"][1]["code"] == "MATCH-2"
    assert report["results"][1]["compatibility_score"] == "80.00"
    assert report["results"][2]["eligibility_status"] == "review_required"
    assert report["results"][3]["code"] == "MATCH-4"
    assert report["results"][3]["eligibility_status"] == "ineligible"
    saved_run = client.get(
        f"/api/matching-runs/{report['run_id']}",
        headers=headers,
    )
    run_history = client.get(
        f"/api/calls/{call.json()['id']}/matching-runs",
        headers=headers,
    )
    assert saved_run.status_code == 200
    assert saved_run.json()["results"] == report["results"]
    assert run_history.status_code == 200
    assert run_history.json()["items"][0]["run_id"] == report["run_id"]

    lexicographic_run = client.post(
        f"/api/calls/{call.json()['id']}/optimization-runs",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "method": "lexicographic",
            "time_limit_seconds": 30,
        },
    )
    assert lexicographic_run.status_code == 201
    lexicographic = lexicographic_run.json()
    assert lexicographic["status"] == "optimal"
    assert lexicographic["solver"] == "appsi_highs"
    assert lexicographic["coverage_objective"] == 1
    assert lexicographic["compatibility_objective"] == "85.0000"
    assert len(lexicographic["assignments"]) == 1
    assert lexicographic["assignments"][0]["student_code"] == "MATCH-1"

    pareto_frontier = client.post(
        f"/api/calls/{call.json()['id']}/pareto-frontiers",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "time_limit_seconds": 30,
        },
    )
    assert pareto_frontier.status_code == 201
    pareto = pareto_frontier.json()
    assert pareto["status"] == "complete"
    assert pareto["max_coverage"] == 1
    assert pareto["frontier"] == [
        {"coverage": 1, "compatibility_score_sum": "85.00"}
    ]
    pareto_history = client.get(
        f"/api/calls/{call.json()['id']}/pareto-frontiers",
        headers=headers,
    )
    saved_pareto = client.get(
        f"/api/pareto-frontier-analyses/{pareto['analysis_id']}",
        headers=headers,
    )
    assert pareto_history.status_code == 200
    assert pareto_history.json()["items"][0]["analysis_id"] == pareto["analysis_id"]
    assert saved_pareto.status_code == 200
    assert saved_pareto.json()["frontier"] == pareto["frontier"]

    invalid_sensitivity_budget = client.post(
        f"/api/calls/{call.json()['id']}/sensitivity-analyses",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "points": 3,
            "time_limit_seconds": 2,
        },
    )
    assert invalid_sensitivity_budget.status_code == 422
    sensitivity_analysis = client.post(
        f"/api/calls/{call.json()['id']}/sensitivity-analyses",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "points": 3,
            "time_limit_seconds": 30,
        },
    )
    assert sensitivity_analysis.status_code == 201
    sensitivity = sensitivity_analysis.json()
    assert sensitivity["status"] == "complete"
    assert sensitivity["completed_points"] == 3
    assert [sample["coverage_weight"] for sample in sensitivity["samples"]] == [
        "0.0000",
        "0.5000",
        "1.0000",
    ]
    assert all(sample["status"] == "optimal" for sample in sensitivity["samples"])
    sensitivity_history = client.get(
        f"/api/calls/{call.json()['id']}/sensitivity-analyses",
        headers=headers,
    )
    saved_sensitivity = client.get(
        f"/api/optimization-sensitivity-analyses/{sensitivity['analysis_id']}",
        headers=headers,
    )
    assert sensitivity_history.status_code == 200
    assert sensitivity_history.json()["items"][0]["analysis_id"] == sensitivity["analysis_id"]
    assert saved_sensitivity.status_code == 200
    assert saved_sensitivity.json()["samples"] == sensitivity["samples"]

    invalid_scenario_comparison = client.post(
        f"/api/calls/{call.json()['id']}/scenario-comparisons",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "time_limit_seconds": 2,
            "scenarios": [
                {"name": "Igual", "coverage_weight": 0.8, "compatibility_weight": 0.2},
                {"name": "igual", "coverage_weight": 0.3, "compatibility_weight": 0.7},
            ],
        },
    )
    assert invalid_scenario_comparison.status_code == 422
    scenario_comparison = client.post(
        f"/api/calls/{call.json()['id']}/scenario-comparisons",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "time_limit_seconds": 30,
            "scenarios": [
                {"name": "Cobertura", "coverage_weight": 0.8, "compatibility_weight": 0.2},
                {"name": "Compatibilidad", "coverage_weight": 0.2, "compatibility_weight": 0.8},
            ],
        },
    )
    assert scenario_comparison.status_code == 201
    compared = scenario_comparison.json()
    assert compared["status"] == "complete"
    assert compared["completed_scenarios"] == 2
    assert [scenario["name"] for scenario in compared["scenarios"]] == [
        "Cobertura",
        "Compatibilidad",
    ]
    assert all(scenario["coverage"] == 1 for scenario in compared["scenarios"])
    comparison_history = client.get(
        f"/api/calls/{call.json()['id']}/scenario-comparisons",
        headers=headers,
    )
    saved_comparison = client.get(
        f"/api/scenario-comparisons/{compared['comparison_id']}",
        headers=headers,
    )
    assert comparison_history.status_code == 200
    assert comparison_history.json()["items"][0]["comparison_id"] == compared["comparison_id"]
    assert saved_comparison.status_code == 200
    assert saved_comparison.json()["scenarios"] == compared["scenarios"]

    weighted_run = client.post(
        f"/api/calls/{call.json()['id']}/optimization-runs",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "method": "weighted_sum",
            "coverage_weight": 0.7,
            "compatibility_weight": 0.3,
            "time_limit_seconds": 30,
        },
    )
    assert weighted_run.status_code == 201
    assert weighted_run.json()["status"] == "optimal"
    weighted = weighted_run.json()
    student1_headers = _login(
        client,
        "decision.student1@example.edu",
        "a-strong-password-123",
    )
    student2_headers = _login(
        client,
        "decision.student2@example.edu",
        "a-strong-password-123",
    )
    company_headers = _login(
        client,
        "decision.company@example.edu",
        "a-strong-password-123",
    )

    rejected_assignment = weighted["assignments"][0]
    premature_company_decision = client.post(
        f"/api/optimization-assignments/{rejected_assignment['assignment_id']}/decision",
        headers=company_headers,
        json={"status": "accepted"},
    )
    assert premature_company_decision.status_code == 403
    student_rejection = client.post(
        f"/api/optimization-assignments/{rejected_assignment['assignment_id']}/decision",
        headers=student1_headers,
        json={"status": "rejected", "notes": "Declino esta propuesta."},
    )
    assert student_rejection.status_code == 200, student_rejection.text
    assert student_rejection.json()["decision_stage"] == "rejected"
    assert student_rejection.json()["decisions"][0]["decision_role"] == "student"
    assert student_rejection.json()["decisions"][0]["notes"] == "Declino esta propuesta."
    assert client.post(
        f"/api/optimization-assignments/{rejected_assignment['assignment_id']}/decision",
        headers=student1_headers,
        json={"status": "accepted"},
    ).status_code == 409
    hidden_from_company = client.get(
        "/api/portal/company/assignments",
        headers=company_headers,
    )
    assert hidden_from_company.status_code == 200
    assert hidden_from_company.json()["total"] == 0

    manual_reoptimization = client.post(
        f"/api/calls/{call.json()['id']}/optimization-runs",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "method": "lexicographic",
            "time_limit_seconds": 30,
        },
    )
    assert manual_reoptimization.status_code == 201
    rerun = manual_reoptimization.json()
    assert rerun["result_summary"]["rejected_pairs_excluded"] == 1
    assert [item["student_code"] for item in rerun["assignments"]] == ["MATCH-2"]
    stale_decision = client.post(
        f"/api/optimization-assignments/{rejected_assignment['assignment_id']}/decision",
        headers=student1_headers,
        json={"status": "accepted"},
    )
    assert stale_decision.status_code == 409

    student2_portal = client.get("/api/portal/student", headers=student2_headers)
    student2_proposal = student2_portal.json()["calls"][0]["proposal"]
    assert student2_portal.status_code == 200
    assert student2_proposal["decision_stage"] == "awaiting_student"
    student2_hidden = client.get("/api/portal/company/assignments", headers=company_headers)
    other_student_decision = client.post(
        f"/api/optimization-assignments/{student2_proposal['assignment_id']}/decision",
        headers=student1_headers,
        json={"status": "accepted"},
    )
    assert student2_hidden.status_code == 200
    assert student2_hidden.json()["total"] == 0
    assert other_student_decision.status_code == 403
    student2_acceptance = client.post(
        f"/api/optimization-assignments/{student2_proposal['assignment_id']}/decision",
        headers=student2_headers,
        json={"status": "accepted"},
    )
    assert student2_acceptance.status_code == 200
    assert student2_acceptance.json()["decision_stage"] == "awaiting_company"
    company_proposals = client.get(
        "/api/portal/company/assignments",
        headers=company_headers,
    )
    assert company_proposals.status_code == 200
    assert company_proposals.json()["total"] == 1
    assert company_proposals.json()["items"][0]["student_code"] == "MATCH-2"

    premature_confirmation = client.post(
        f"/api/optimization-assignments/{student2_proposal['assignment_id']}/decision",
        headers=headers,
        json={"status": "institutionally_confirmed"},
    )
    assert premature_confirmation.status_code == 403
    company_acceptance = client.post(
        f"/api/optimization-assignments/{student2_proposal['assignment_id']}/decision",
        headers=company_headers,
        json={"status": "accepted"},
    )
    assert company_acceptance.status_code == 200
    assert company_acceptance.json()["decision_stage"] == "awaiting_university"
    institutional_confirmation = client.post(
        f"/api/optimization-assignments/{student2_proposal['assignment_id']}/decision",
        headers=headers,
        json={"status": "institutionally_confirmed"},
    )
    assert institutional_confirmation.status_code == 200
    assert institutional_confirmation.json()["decision_stage"] == "confirmed"
    assert [
        item["decision_role"]
        for item in institutional_confirmation.json()["decisions"]
    ] == ["student", "company", "university"]
    confirmed_portal = client.get("/api/portal/student", headers=student2_headers)
    assert confirmed_portal.status_code == 200
    assert confirmed_portal.json()["calls"][0]["proposal"]["decision_stage"] == "confirmed"
    rerun_after_confirmation = client.post(
        f"/api/calls/{call.json()['id']}/optimization-runs",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "method": "lexicographic",
            "time_limit_seconds": 30,
        },
    )
    assert rerun_after_confirmation.status_code == 409
    pareto_after_confirmation = client.post(
        f"/api/calls/{call.json()['id']}/pareto-frontiers",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "time_limit_seconds": 30,
        },
    )
    assert pareto_after_confirmation.status_code == 409
    sensitivity_after_confirmation = client.post(
        f"/api/calls/{call.json()['id']}/sensitivity-analyses",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "points": 3,
            "time_limit_seconds": 30,
        },
    )
    assert sensitivity_after_confirmation.status_code == 409
    scenarios_after_confirmation = client.post(
        f"/api/calls/{call.json()['id']}/scenario-comparisons",
        headers=headers,
        json={
            "matching_run_ids": [report["run_id"]],
            "time_limit_seconds": 30,
            "scenarios": [
                {"name": "Cobertura", "coverage_weight": 0.8, "compatibility_weight": 0.2},
                {"name": "Compatibilidad", "coverage_weight": 0.2, "compatibility_weight": 0.8},
            ],
        },
    )
    assert scenarios_after_confirmation.status_code == 409

    saved_optimization = client.get(
        f"/api/optimization-runs/{weighted['run_id']}",
        headers=headers,
    )
    optimization_history = client.get(
        f"/api/calls/{call.json()['id']}/optimization-runs",
        headers=headers,
    )
    assert saved_optimization.status_code == 200
    assert saved_optimization.json()["assignments"][0]["assignment_id"] == rejected_assignment["assignment_id"]
    assert saved_optimization.json()["assignments"][0]["decisions"][0]["status"] == "rejected"
    assert optimization_history.status_code == 200
    assert optimization_history.json()["total"] == 3
    analytics = client.get(
        f"/api/analytics/calls/{call.json()['id']}",
        headers=headers,
    )
    assert analytics.status_code == 200
    analytics_body = analytics.json()
    assert analytics_body["participant_count"] == 4
    assert analytics_body["vacancy_count"] == 1
    assert analytics_body["latest_matching_run_count"] == 1
    assert analytics_body["evaluated_pairs"] == 4
    assert analytics_body["eligible_pairs"] == 2
    assert analytics_body["review_required_pairs"] == 1
    assert analytics_body["ineligible_pairs"] == 1
    assert analytics_body["eligible_rate_percent"] == "50.00"
    assert analytics_body["mean_eligible_compatibility"] == "82.50"
    assert analytics_body["compatibility_buckets"][3]["count"] == 2
    assert analytics_body["latest_optimization"]["status"] == "optimal"
    assert analytics_body["latest_optimization"]["assigned_students"] == 1
    assert analytics_body["latest_optimization"]["capacity_utilization_percent"] == "100.00"
    assert len(analytics_body["assignments"]) == 1
    assert analytics_body["assignments"][0]["student_code"] == "MATCH-2"


def test_bidirectional_recruitment_api_workflows_and_capacity(auth_client) -> None:
    client, engine = auth_client
    admin_headers = _login(client, "admin@example.edu")
    career = client.post(
        "/api/careers",
        headers=admin_headers,
        json={"code": "E2E-DATA", "name": "Ingeniería de datos"},
    )
    competency = client.post(
        "/api/competencies",
        headers=admin_headers,
        json={"code": "E2E-PY", "name": "Python", "category": "technical"},
    )
    company = client.post(
        "/api/companies",
        headers=admin_headers,
        json={"commercial_name": "Empresa de prueba"},
    )
    assert all(
        response.status_code == 201
        for response in (career, competency, company)
    )

    student_users = []
    student_profiles = []
    for index in (1, 2):
        created_user = client.post(
            "/api/admin/users",
            headers=admin_headers,
            json={
                "email": f"e2e.student{index}@example.edu",
                "password": "a-strong-password-123",
                "display_name": f"Estudiante E2E {index}",
                "roles": ["student"],
            },
        )
        profile = client.post(
            "/api/students",
            headers=admin_headers,
            json={
                "code": f"E2E-{index}",
                "career_id": career.json()["id"],
                "first_name": f"Estudiante {index}",
                "semester": 8,
            },
        )
        assert created_user.status_code == 201
        assert profile.status_code == 201
        student_users.append(created_user)
        student_profiles.append(profile)
        if index == 1:
            linked = client.patch(
                f"/api/students/{profile.json()['id']}/portal-account",
                headers=admin_headers,
                json={"user_email": created_user.json()["email"]},
            )
            assert linked.status_code == 200

    competency_assessment = client.post(
        f"/api/students/{student_profiles[0].json()['id']}/competencies",
        headers=admin_headers,
        json={
            "competency_id": competency.json()["id"],
            "score": 90,
            "source": "project",
            "evidence_type": "portfolio",
            "evidence_description": "Proyecto de análisis revisado.",
        },
    )
    assert competency_assessment.status_code == 201
    verification = client.post(
        f"/api/students/{student_profiles[0].json()['id']}/competencies/"
        f"{competency_assessment.json()['id']}/review",
        headers=admin_headers,
        json={"score": 90, "validation_status": "verified"},
    )
    assert verification.status_code == 200

    company_user = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "e2e.company@example.edu",
            "password": "a-strong-password-123",
            "display_name": "Empresa E2E",
            "roles": ["company"],
        },
    )
    assert company_user.status_code == 201
    membership = client.post(
        f"/api/companies/{company.json()['id']}/users",
        headers=admin_headers,
        json={"user_id": company_user.json()["id"], "is_company_admin": True},
    )
    assert membership.status_code == 201
    company_headers = _login(
        client,
        "e2e.company@example.edu",
        "a-strong-password-123",
    )
    student_headers = _login(
        client,
        "e2e.student1@example.edu",
        "a-strong-password-123",
    )

    def publish_opportunity(title: str) -> int:
        draft = client.post(
            "/api/vacancies",
            headers=company_headers,
            json={
                "company_id": company.json()["id"],
                "title": title,
                "professional_area": "Datos",
                "description": "Práctica para el flujo E2E.",
                "capacity": 1,
                "career_ids": [career.json()["id"]],
                "competencies": [
                    {
                        "competency_id": competency.json()["id"],
                        "minimum_score": 70,
                        "weight_percent": 100,
                        "is_mandatory": True,
                    }
                ],
            },
        )
        assert draft.status_code == 201
        published = client.patch(
            f"/api/vacancies/{draft.json()['id']}",
            headers=company_headers,
            json={"status": "open"},
        )
        assert published.status_code == 200
        assert published.json()["published_at"] is not None
        return draft.json()["id"]

    application_vacancy_id = publish_opportunity("Práctica por postulación")
    recommendations = client.get(
        f"/api/recruitment/vacancies/{application_vacancy_id}/students",
        headers=company_headers,
    )
    opportunities = client.get(
        "/api/recruitment/opportunities",
        headers=student_headers,
    )
    candidate = next(
        item
        for item in recommendations.json()
        if item["student_id"] == student_profiles[0].json()["id"]
    )
    opportunity = next(
        item
        for item in opportunities.json()
        if item["vacancy_id"] == application_vacancy_id
    )
    assert recommendations.status_code == 200
    assert candidate["compatibility_score"] == 90.0
    assert candidate["eligible"] is True
    assert opportunity["compatibility_score"] == 90.0
    assert opportunity["matched"] == ["Python"]

    application = client.post(
        f"/api/recruitment/vacancies/{application_vacancy_id}/applications",
        headers=student_headers,
        json={"cover_letter": "Me interesa la oportunidad."},
    )
    duplicate_application = client.post(
        f"/api/recruitment/vacancies/{application_vacancy_id}/applications",
        headers=student_headers,
        json={"cover_letter": "Postulación duplicada."},
    )
    company_applications = client.get(
        "/api/recruitment/applications",
        headers=company_headers,
    )
    assert application.status_code == 200
    assert application.json()["status"] == "PENDIENTE"
    assert duplicate_application.status_code == 409
    assert [item["id"] for item in company_applications.json()] == [
        application.json()["id"]
    ]
    accepted_application = client.post(
        f"/api/recruitment/applications/{application.json()['id']}/decision",
        headers=company_headers,
        json={"status": "ACEPTADA_EMPRESA", "notes": "Aprobada por la empresa."},
    )
    assert accepted_application.status_code == 200
    pending_linkage = client.get(
        "/api/recruitment/linkages",
        headers=student_headers,
    )
    linkage_id = pending_linkage.json()[0]["id"]
    confirmed_application = client.post(
        f"/api/recruitment/linkages/{linkage_id}/decision",
        headers=student_headers,
        json={"status": "ACEPTADA_ESTUDIANTE"},
    )
    assert confirmed_application.status_code == 200
    assert confirmed_application.json()["status"] == "CONFIRMADA"
    assert confirmed_application.json()["confirmed_at"] is not None
    updated_opportunity = next(
        item
        for item in client.get(
            "/api/recruitment/opportunities",
            headers=student_headers,
        ).json()
        if item["vacancy_id"] == application_vacancy_id
    )
    assert updated_opportunity["available_capacity"] == 0
    full_vacancy_invitation = client.post(
        f"/api/recruitment/vacancies/{application_vacancy_id}/invitations",
        headers=company_headers,
        json={"student_id": student_profiles[1].json()["id"]},
    )
    assert full_vacancy_invitation.status_code == 409

    invitation_vacancy_id = publish_opportunity("Práctica por invitación")
    invitation = client.post(
        f"/api/recruitment/vacancies/{invitation_vacancy_id}/invitations",
        headers=company_headers,
        json={"student_id": student_profiles[0].json()["id"]},
    )
    duplicate_invitation = client.post(
        f"/api/recruitment/vacancies/{invitation_vacancy_id}/invitations",
        headers=company_headers,
        json={"student_id": student_profiles[0].json()["id"]},
    )
    assert invitation.status_code == 200
    assert invitation.json()["status"] == "ENVIADA"
    assert duplicate_invitation.status_code == 409
    received_invitations = client.get(
        "/api/recruitment/invitations",
        headers=student_headers,
    )
    assert received_invitations.json()[0]["id"] == invitation.json()["id"]
    invitation_acceptance = client.post(
        f"/api/recruitment/invitations/{invitation.json()['id']}/decision",
        headers=student_headers,
        json={"status": "ACEPTADA_ESTUDIANTE", "notes": "Acepto."},
    )
    assert invitation_acceptance.status_code == 200
    invitation_linkage = client.post(
        f"/api/recruitment/invitations/{invitation.json()['id']}/confirm",
        headers=company_headers,
        json={"status": "ACEPTADA_EMPRESA", "notes": "Confirmada."},
    )
    assert invitation_linkage.status_code == 200
    assert invitation_linkage.json()["status"] == "CONFIRMADA"
    invitation_opportunity = next(
        item
        for item in client.get(
            "/api/recruitment/opportunities",
            headers=student_headers,
        ).json()
        if item["vacancy_id"] == invitation_vacancy_id
    )
    assert invitation_opportunity["available_capacity"] == 0

    company_notifications = client.get(
        "/api/notifications",
        headers=company_headers,
    )
    student_notifications = client.get(
        "/api/notifications",
        headers=student_headers,
    )
    assert company_notifications.status_code == 200
    assert student_notifications.status_code == 200
    assert any(
        notification["title"] == "Nueva postulación recibida"
        for notification in company_notifications.json()
    )
    assert any(
        notification["title"] == "Asignación confirmada"
        for notification in student_notifications.json()
    )
    unread = next(
        item for item in student_notifications.json() if not item["is_read"]
    )
    marked_read = client.post(
        f"/api/notifications/{unread['id']}/read",
        headers=student_headers,
    )
    assert marked_read.status_code == 200
    assert marked_read.json()["is_read"] is True
    other_user_cannot_read = client.post(
        f"/api/notifications/{unread['id']}/read",
        headers=company_headers,
    )
    assert other_user_cannot_read.status_code == 404

    student_linkages = client.get(
        "/api/recruitment/linkages",
        headers=student_headers,
    )
    company_linkages = client.get(
        "/api/recruitment/linkages",
        headers=company_headers,
    )
    assert student_linkages.status_code == 200
    assert company_linkages.status_code == 200
    assert len(student_linkages.json()) == 2
    assert len(company_linkages.json()) == 2
    with Session(engine) as db:
        history = db.query(RecruitmentStateHistory).all()
    assert {
        (item.entity_type, item.to_status)
        for item in history
    } >= {
        ("application", "PENDIENTE"),
        ("application", "ACEPTADA_EMPRESA"),
        ("invitation", "ENVIADA"),
        ("invitation", "ACEPTADA_ESTUDIANTE"),
        ("linkage", "PENDIENTE"),
        ("linkage", "CONFIRMADA"),
    }
