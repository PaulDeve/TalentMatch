from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import AcademicStatus, VacancyStatus, UserRole
from app.models.identity import User
from app.models.optimization import Notification
from app.models.participation import (
    Company,
    CompanyUser,
    Student,
    Vacancy,
)
from app.models.recruitment import (
    RecruitmentApplication,
    RecruitmentInvitation,
    RecruitmentLinkage,
    RecruitmentMessage,
    RecruitmentStateHistory,
)
from app.services.compatibility import calculate_student_vacancy_match

ACTIVE_APPLICATION_STATUSES = {"PENDIENTE", "EN_REVISION", "ACEPTADA_EMPRESA"}
ACTIVE_INVITATION_STATUSES = {"ENVIADA", "PENDIENTE_RESPUESTA", "ACEPTADA_ESTUDIANTE"}


def _forbidden(entity: str = "Recurso") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"No tiene permiso para este {entity.lower()}.")


def _student_for_actor(db: Session, actor: User) -> Student:
    student = db.scalar(select(Student).where(Student.user_id == actor.id))
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Su cuenta todavía no está vinculada a un perfil estudiantil.",
        )
    return student


def _company_ids_for_actor(db: Session, actor: User) -> list[int]:
    return list(db.scalars(
        select(CompanyUser.company_id).where(CompanyUser.user_id == actor.id)
    ))


def _require_company_actor(db: Session, actor: User) -> None:
    if not any(role.name == UserRole.COMPANY for role in actor.roles):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Se requiere el rol Empresa.")


def _require_company_vacancy(db: Session, actor: User, vacancy_id: int) -> Vacancy:
    actor_roles = {role.name for role in actor.roles}
    university_staff = actor_roles.intersection({UserRole.ADMIN, UserRole.COORDINATOR})
    if not university_staff:
        _require_company_actor(db, actor)
    vacancy = db.scalar(select(Vacancy).where(Vacancy.id == vacancy_id).with_for_update())
    if vacancy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Oportunidad no encontrada.")
    if university_staff:
        return vacancy
    company_ids = set(_company_ids_for_actor(db, actor))
    if vacancy.company_id not in company_ids:
        raise _forbidden("oportunidad")
    return vacancy


def _history(
    db: Session,
    *,
    entity_type: str,
    entity_id: int,
    from_status: str | None,
    to_status: str,
    actor: User,
    notes: str | None = None,
) -> None:
    db.add(
        RecruitmentStateHistory(
            entity_type=entity_type,
            entity_id=entity_id,
            from_status=from_status,
            to_status=to_status,
            actor_user_id=actor.id,
            notes=notes,
        )
    )


def _notify(db: Session, user_id: int, title: str, message: str) -> None:
    db.add(Notification(user_id=user_id, title=title[:180], message=message[:1000]))


def _chat_access(
    db: Session,
    actor: User,
    vacancy_id: int,
    student_id: int,
) -> tuple[Vacancy, Student, bool]:
    vacancy = db.get(Vacancy, vacancy_id)
    student = db.get(Student, student_id)
    if vacancy is None or student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversación no encontrada.")

    roles = {role.name for role in actor.roles}
    is_student = UserRole.STUDENT in roles and student.user_id == actor.id
    is_company = (
        UserRole.COMPANY in roles
        and vacancy.company_id in set(_company_ids_for_actor(db, actor))
    )
    if not (is_student or is_company):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversación no encontrada.")
    if student.user_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El estudiante todavía no tiene una cuenta para participar en el chat.",
        )

    application_exists = db.scalar(
        select(RecruitmentApplication.id)
        .where(
            RecruitmentApplication.vacancy_id == vacancy_id,
            RecruitmentApplication.student_id == student_id,
        )
        .limit(1)
    ) is not None
    invitation_exists = db.scalar(
        select(RecruitmentInvitation.id)
        .where(
            RecruitmentInvitation.vacancy_id == vacancy_id,
            RecruitmentInvitation.student_id == student_id,
            RecruitmentInvitation.company_id == vacancy.company_id,
        )
        .limit(1)
    ) is not None
    if not application_exists and not invitation_exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El chat se habilita cuando existe una postulación o invitación.",
        )

    active_application = db.scalar(
        select(RecruitmentApplication.id)
        .where(
            RecruitmentApplication.vacancy_id == vacancy_id,
            RecruitmentApplication.student_id == student_id,
            RecruitmentApplication.status.in_(ACTIVE_APPLICATION_STATUSES),
        )
        .limit(1)
    ) is not None
    active_invitation = db.scalar(
        select(RecruitmentInvitation.id)
        .where(
            RecruitmentInvitation.vacancy_id == vacancy_id,
            RecruitmentInvitation.student_id == student_id,
            RecruitmentInvitation.company_id == vacancy.company_id,
            RecruitmentInvitation.status.in_(ACTIVE_INVITATION_STATUSES),
        )
        .limit(1)
    ) is not None
    return vacancy, student, active_application or active_invitation


def _chat_message_response(db: Session, message: RecruitmentMessage) -> dict:
    sender_name = db.scalar(
        select(User.display_name).where(User.id == message.sender_user_id)
    )
    return {
        "id": message.id,
        "vacancy_id": message.vacancy_id,
        "student_id": message.student_id,
        "sender_user_id": message.sender_user_id,
        "sender_name": sender_name or "Usuario",
        "content": message.content,
        "created_at": message.created_at,
    }


def get_chat_thread(
    db: Session,
    actor: User,
    vacancy_id: int,
    student_id: int,
) -> dict:
    _vacancy, _student, can_send = _chat_access(db, actor, vacancy_id, student_id)
    rows = db.execute(
        select(RecruitmentMessage, User.display_name)
        .join(User, User.id == RecruitmentMessage.sender_user_id)
        .where(
            RecruitmentMessage.vacancy_id == vacancy_id,
            RecruitmentMessage.student_id == student_id,
        )
        .order_by(
            RecruitmentMessage.created_at.desc(),
            RecruitmentMessage.id.desc(),
        )
        .limit(100)
    ).all()
    messages = [
        {
            "id": message.id,
            "vacancy_id": message.vacancy_id,
            "student_id": message.student_id,
            "sender_user_id": message.sender_user_id,
            "sender_name": sender_name,
            "content": message.content,
            "created_at": message.created_at,
        }
        for message, sender_name in reversed(rows)
    ]
    return {
        "vacancy_id": vacancy_id,
        "student_id": student_id,
        "can_send": can_send,
        "messages": messages,
    }


def send_chat_message(
    db: Session,
    actor: User,
    vacancy_id: int,
    student_id: int,
    content: str,
) -> dict:
    vacancy, student, can_send = _chat_access(db, actor, vacancy_id, student_id)
    if not can_send:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La conversación está cerrada y ya no acepta mensajes.",
        )

    message = RecruitmentMessage(
        vacancy_id=vacancy_id,
        student_id=student_id,
        sender_user_id=actor.id,
        content=content,
    )
    db.add(message)
    if student.user_id == actor.id:
        recipient_ids = list(
            db.scalars(
                select(CompanyUser.user_id).where(
                    CompanyUser.company_id == vacancy.company_id
                )
            )
        )
    else:
        recipient_ids = [student.user_id]
    for recipient_id in recipient_ids:
        _notify(
            db,
            recipient_id,
            "Nuevo mensaje de reclutamiento",
            f"Hay un nuevo mensaje sobre la oportunidad {vacancy.title}.",
        )
    db.commit()
    db.refresh(message)
    response = _chat_message_response(db, message)
    return response


def _confirmed_count(db: Session, vacancy_id: int) -> int:
    return db.scalar(
        select(func.count(RecruitmentLinkage.id)).where(
            RecruitmentLinkage.vacancy_id == vacancy_id,
            RecruitmentLinkage.status == "CONFIRMADA",
        )
    ) or 0


def _reserved_count(
    db: Session,
    vacancy_id: int,
    *,
    exclude_linkage_id: int | None = None,
) -> int:
    linkage_count = db.scalar(
        select(func.count(RecruitmentLinkage.id)).where(
            RecruitmentLinkage.vacancy_id == vacancy_id,
            RecruitmentLinkage.status.in_(("PENDIENTE", "CONFIRMADA")),
            *(
                (RecruitmentLinkage.id != exclude_linkage_id,)
                if exclude_linkage_id is not None
                else ()
            ),
        )
    ) or 0
    pending_invitation_count = db.scalar(
        select(func.count(RecruitmentInvitation.id)).where(
            RecruitmentInvitation.vacancy_id == vacancy_id,
            RecruitmentInvitation.status.in_(("ENVIADA", "PENDIENTE_RESPUESTA")),
        )
    ) or 0
    return linkage_count + pending_invitation_count


def list_public_vacancies(db: Session, student: Student | None = None) -> list[dict]:
    vacancies = list(db.scalars(
        select(Vacancy)
        .where(
            Vacancy.status == VacancyStatus.OPEN,
            Vacancy.company_id.is_not(None),
        )
        .order_by(Vacancy.updated_at.desc(), Vacancy.id.desc())
    ))
    items = []
    for vacancy in vacancies:
        company = db.get(Company, vacancy.company_id)
        if company is None or not company.is_active:
            continue
        confirmed_count = _confirmed_count(db, vacancy.id)
        reserved_count = _reserved_count(db, vacancy.id)
        compatibility = (
            calculate_student_vacancy_match(db, student, vacancy)
            if student is not None
            else None
        )
        items.append({
            "vacancy_id": vacancy.id,
            "company_id": vacancy.company_id,
            "company_name": company.commercial_name,
            "title": vacancy.title,
            "professional_area": vacancy.professional_area,
            "description": vacancy.description,
            "careers": sorted(career.name for career in vacancy.careers),
            "competencies": sorted(
                item.competency.name for item in vacancy.competency_requirements
            ),
            "capacity": vacancy.capacity,
            "confirmed_count": confirmed_count,
            "available_capacity": max(0, vacancy.capacity - reserved_count),
            "modality": vacancy.modality,
            "schedule": vacancy.schedule,
            "location": company.city,
            "available_from": vacancy.available_from,
            "available_until": vacancy.available_until,
            "published_at": vacancy.published_at,
            "compatibility_score": compatibility["compatibility_score"] if compatibility else None,
            "eligible": compatibility["eligible"] if compatibility else None,
            "provisional": compatibility["provisional"] if compatibility else False,
            "matched": compatibility["matched"] if compatibility else [],
            "missing": compatibility["missing"] if compatibility else [],
            "reasons": compatibility["reasons"] if compatibility else [],
        })
    if student is not None:
        items.sort(
            key=lambda item: (
                not item["eligible"],
                -(item["compatibility_score"] or 0),
                item["vacancy_id"],
            )
        )
    return items


def explore_vacancies(db: Session, actor: User) -> list[dict]:
    student = _student_for_actor(db, actor)
    return list_public_vacancies(db, student)


def recommend_students(db: Session, actor: User, vacancy_id: int) -> list[dict]:
    vacancy = _require_company_vacancy(db, actor, vacancy_id)
    students = list(db.scalars(
        select(Student).where(
            Student.academic_status == AcademicStatus.ACTIVE,
        ).order_by(Student.code, Student.id)
    ))
    recommendations = []
    for student in students:
        match = calculate_student_vacancy_match(db, student, vacancy)
        recommendations.append({
            "student_id": student.id,
            "code": student.code,
            "name": " ".join(
                part for part in (student.first_name, student.last_name) if part
            ) or student.code,
            "career_name": next(
                (career.name for career in vacancy.careers if career.id == student.career_id),
                "",
            ),
            "semester": student.semester,
            "professional_summary": student.professional_summary,
            "availability_hours_per_week": student.availability_hours_per_week,
            "preferred_modality": student.preferred_modality,
            "compatibility_score": match["compatibility_score"],
            "eligible": match["eligible"],
            "provisional": match["provisional"],
            "matched": match["matched"],
            "missing": match["missing"],
            "reasons": match["reasons"],
        })
    recommendations.sort(
        key=lambda item: (
            not item["eligible"],
            -item["compatibility_score"],
            item["student_id"],
        )
    )
    return recommendations


def apply_to_vacancy(db: Session, actor: User, vacancy_id: int, cover_letter: str | None) -> RecruitmentApplication:
    student = _student_for_actor(db, actor)
    vacancy = db.scalar(
        select(Vacancy).where(Vacancy.id == vacancy_id).with_for_update()
    )
    if vacancy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Oportunidad no encontrada.")
    if vacancy.status != VacancyStatus.OPEN:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad no está abierta.")
    company = db.get(Company, vacancy.company_id)
    if company is None or not company.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La empresa no está activa.")
    if _reserved_count(db, vacancy.id) >= vacancy.capacity:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad ya no tiene plazas disponibles.")

    existing = db.scalar(
        select(RecruitmentApplication).where(
            RecruitmentApplication.vacancy_id == vacancy.id,
            RecruitmentApplication.student_id == student.id,
            RecruitmentApplication.status.in_(ACTIVE_APPLICATION_STATUSES),
        ).with_for_update()
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya existe una postulación activa.")

    match = calculate_student_vacancy_match(db, student, vacancy)
    application = RecruitmentApplication(
        vacancy_id=vacancy.id,
        student_id=student.id,
        student_user_id=actor.id,
        compatibility_score=match["compatibility_score"],
        explanation=" ".join(match["reasons"]),
        cover_letter=cover_letter.strip() if cover_letter else None,
        status="PENDIENTE",
    )
    db.add(application)
    db.flush()
    _history(
        db,
        entity_type="application",
        entity_id=application.id,
        from_status=None,
        to_status="PENDIENTE",
        actor=actor,
        notes=cover_letter,
    )
    company_user_ids = list(db.scalars(
        select(CompanyUser.user_id).where(CompanyUser.company_id == vacancy.company_id)
    ))
    for user_id in company_user_ids:
        _notify(db, user_id, "Nueva postulación recibida", f"Un estudiante postuló a {vacancy.title}.")
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No se pudo registrar la postulación.") from exc
    db.refresh(application)
    return application


def withdraw_application(db: Session, actor: User, application_id: int) -> RecruitmentApplication:
    student = _student_for_actor(db, actor)
    application = db.scalar(
        select(RecruitmentApplication).where(
            RecruitmentApplication.id == application_id,
            RecruitmentApplication.student_id == student.id,
        ).with_for_update()
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Postulación no encontrada.")
    if application.status not in ACTIVE_APPLICATION_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La postulación ya no puede retirarse.")
    old_status = application.status
    application.status = "RETIRADA_ESTUDIANTE"
    application.responded_at = datetime.now(timezone.utc)
    _history(db, entity_type="application", entity_id=application.id, from_status=old_status, to_status=application.status, actor=actor)
    linkage = db.scalar(
        select(RecruitmentLinkage).where(
            RecruitmentLinkage.application_id == application.id,
            RecruitmentLinkage.status == "PENDIENTE",
        ).with_for_update()
    )
    if linkage is not None:
        linkage.status = "CANCELADA"
        _history(
            db,
            entity_type="linkage",
            entity_id=linkage.id,
            from_status="PENDIENTE",
            to_status="CANCELADA",
            actor=actor,
        )
        for user_id in db.scalars(
            select(CompanyUser.user_id).where(
                CompanyUser.company_id == linkage.company_id
            )
        ):
            _notify(db, user_id, "Postulación retirada", "El estudiante retiró su postulación aceptada.")
    else:
        vacancy = db.get(Vacancy, application.vacancy_id)
        if vacancy is not None:
            for user_id in db.scalars(
                select(CompanyUser.user_id).where(
                    CompanyUser.company_id == vacancy.company_id
                )
            ):
                _notify(db, user_id, "Postulación retirada", "Un estudiante retiró su postulación.")
    db.commit()
    db.refresh(application)
    return application


def list_student_applications(db: Session, actor: User) -> list[RecruitmentApplication]:
    student = _student_for_actor(db, actor)
    return list(db.scalars(
        select(RecruitmentApplication)
        .where(RecruitmentApplication.student_id == student.id)
        .order_by(RecruitmentApplication.created_at.desc())
    ))


def list_company_applications(db: Session, actor: User) -> list[RecruitmentApplication]:
    company_ids = set(_company_ids_for_actor(db, actor))
    return list(db.scalars(
        select(RecruitmentApplication)
        .join(Vacancy, Vacancy.id == RecruitmentApplication.vacancy_id)
        .where(Vacancy.company_id.in_(company_ids))
        .order_by(RecruitmentApplication.compatibility_score.desc(), RecruitmentApplication.created_at.desc())
    ))


def decide_application(
    db: Session,
    actor: User,
    application_id: int,
    status_value: str,
    notes: str | None,
) -> RecruitmentApplication:
    application = db.get(RecruitmentApplication, application_id)
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Postulación no encontrada.")
    vacancy = db.scalar(select(Vacancy).where(Vacancy.id == application.vacancy_id).with_for_update())
    if vacancy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Oportunidad no encontrada.")
    application = db.scalar(
        select(RecruitmentApplication)
        .where(RecruitmentApplication.id == application_id)
        .with_for_update()
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Postulación no encontrada.")
    company_ids = set(_company_ids_for_actor(db, actor))
    if vacancy.company_id not in company_ids:
        raise _forbidden("postulación")
    if application.status not in {"PENDIENTE", "EN_REVISION"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La postulación ya fue decidida.")
    if status_value not in {"ACEPTADA_EMPRESA", "RECHAZADA_EMPRESA"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Estado empresarial inválido.")

    vacancy = db.scalar(
        select(Vacancy).where(Vacancy.id == application.vacancy_id).with_for_update()
    )
    if vacancy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Oportunidad no encontrada.")
    if status_value == "ACEPTADA_EMPRESA":
        if vacancy.status != VacancyStatus.OPEN or not vacancy.company.is_active:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad ya no está disponible.")
        if _reserved_count(db, vacancy.id) >= vacancy.capacity:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad alcanzó su capacidad disponible.")
        existing_linkage = db.scalar(
            select(RecruitmentLinkage).where(
                RecruitmentLinkage.vacancy_id == vacancy.id,
                RecruitmentLinkage.student_id == application.student_id,
            ).with_for_update()
        )
        if existing_linkage is not None and existing_linkage.status != "CANCELADA":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya existe una vinculación para este estudiante y oportunidad.")

    old_status = application.status
    application.status = status_value
    application.company_note = notes.strip() if notes else None
    application.responded_at = datetime.now(timezone.utc)
    _history(db, entity_type="application", entity_id=application.id, from_status=old_status, to_status=status_value, actor=actor, notes=notes)
    student = db.get(Student, application.student_id)
    if student is not None and student.user_id is not None and status_value != "ACEPTADA_EMPRESA":
        _notify(
            db,
            student.user_id,
            "Respuesta a su postulación",
            f"Su postulación fue {status_value.lower().replace('_', ' ')}.",
        )

    if status_value == "ACEPTADA_EMPRESA":
        if existing_linkage is None:
            linkage = RecruitmentLinkage(
                vacancy_id=vacancy.id,
                student_id=application.student_id,
                company_id=vacancy.company_id,
                application_id=application.id,
                compatibility_score=application.compatibility_score,
                status="PENDIENTE",
                notes=notes,
            )
            db.add(linkage)
            db.flush()
            linkage_from_status = None
        else:
            linkage = existing_linkage
            linkage_from_status = linkage.status
            linkage.application_id = application.id
            linkage.invitation_id = None
            linkage.compatibility_score = application.compatibility_score
            linkage.status = "PENDIENTE"
            linkage.confirmed_by_user_id = None
            linkage.confirmed_at = None
            linkage.notes = notes
        _history(db, entity_type="linkage", entity_id=linkage.id, from_status=linkage_from_status, to_status="PENDIENTE", actor=actor, notes=notes)
        if student is not None and student.user_id is not None:
            _notify(
                db,
                student.user_id,
                "Postulación aceptada",
                f"La empresa aceptó su postulación a {vacancy.title}; confirme o rechace la vinculación.",
            )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No se pudo registrar la decisión.") from exc
    db.refresh(application)
    return application


def invite_student(db: Session, actor: User, vacancy_id: int, student_id: int, expires_at: datetime | None, company_note: str | None) -> RecruitmentInvitation:
    vacancy = _require_company_vacancy(db, actor, vacancy_id)
    if vacancy.status != VacancyStatus.OPEN:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad no está abierta.")
    if _reserved_count(db, vacancy.id) >= vacancy.capacity:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad alcanzó su capacidad.")
    student = db.get(Student, student_id)
    if student is None or student.academic_status != AcademicStatus.ACTIVE:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no disponible.")
    if not vacancy.company.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La empresa no está activa.")
    existing = db.scalar(
        select(RecruitmentInvitation).where(
            RecruitmentInvitation.vacancy_id == vacancy.id,
            RecruitmentInvitation.student_id == student.id,
            RecruitmentInvitation.status.in_(ACTIVE_INVITATION_STATUSES),
        ).with_for_update()
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya existe una invitación activa.")
    match = calculate_student_vacancy_match(db, student, vacancy)
    invitation = RecruitmentInvitation(
        vacancy_id=vacancy.id,
        student_id=student.id,
        company_id=vacancy.company_id,
        invited_by_user_id=actor.id,
        compatibility_score=match["compatibility_score"],
        explanation=" ".join(match["reasons"]),
        status="ENVIADA",
        company_note=company_note.strip() if company_note else None,
        expires_at=expires_at,
    )
    db.add(invitation)
    db.flush()
    _history(db, entity_type="invitation", entity_id=invitation.id, from_status=None, to_status="ENVIADA", actor=actor, notes=company_note)
    if student.user_id is not None:
        _notify(db, student.user_id, "Nueva invitación recibida", f"{db.get(Company, vacancy.company_id).commercial_name} le invita a {vacancy.title}.")
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No se pudo enviar la invitación.") from exc
    db.refresh(invitation)
    return invitation


def list_student_invitations(db: Session, actor: User) -> list[RecruitmentInvitation]:
    student = _student_for_actor(db, actor)
    return list(db.scalars(
        select(RecruitmentInvitation)
        .where(RecruitmentInvitation.student_id == student.id)
        .order_by(RecruitmentInvitation.created_at.desc())
    ))


def list_company_invitations(db: Session, actor: User) -> list[RecruitmentInvitation]:
    company_ids = set(_company_ids_for_actor(db, actor))
    return list(db.scalars(
        select(RecruitmentInvitation)
        .where(RecruitmentInvitation.company_id.in_(company_ids))
        .order_by(RecruitmentInvitation.created_at.desc())
    ))


def respond_invitation(db: Session, actor: User, invitation_id: int, status_value: str, notes: str | None) -> RecruitmentInvitation:
    student = _student_for_actor(db, actor)
    invitation = db.scalar(
        select(RecruitmentInvitation).where(
            RecruitmentInvitation.id == invitation_id,
            RecruitmentInvitation.student_id == student.id,
        ).with_for_update()
    )
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada.")
    if invitation.status not in ACTIVE_INVITATION_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La invitación ya fue decidida o cancelada.")
    if invitation.expires_at is not None:
        expires_at = invitation.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            old_status = invitation.status
            invitation.status = "EXPIRADA"
            invitation.responded_at = datetime.now(timezone.utc)
            _history(db, entity_type="invitation", entity_id=invitation.id, from_status=old_status, to_status="EXPIRADA", actor=actor)
            db.commit()
            db.refresh(invitation)
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La invitación ha expirado.")
    if status_value not in {"ACEPTADA_ESTUDIANTE", "RECHAZADA_ESTUDIANTE"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Estado estudiantil inválido.")
    old_status = invitation.status
    invitation.status = status_value
    invitation.student_note = notes.strip() if notes else None
    invitation.responded_at = datetime.now(timezone.utc)
    _history(db, entity_type="invitation", entity_id=invitation.id, from_status=old_status, to_status=status_value, actor=actor, notes=notes)
    vacancy = db.get(Vacancy, invitation.vacancy_id)
    if vacancy is not None:
        company = db.get(Company, vacancy.company_id)
        if company is not None:
            company_user_ids = list(db.scalars(select(CompanyUser.user_id).where(CompanyUser.company_id == company.id)))
            for user_id in company_user_ids:
                _notify(db, user_id, "Respuesta a invitación", f"El estudiante respondió la invitación de {vacancy.title}.")
    if status_value == "ACEPTADA_ESTUDIANTE":
        existing = db.scalar(
            select(RecruitmentLinkage).where(
                RecruitmentLinkage.vacancy_id == invitation.vacancy_id,
                RecruitmentLinkage.student_id == invitation.student_id,
            ).with_for_update()
        )
        if existing is None:
            linkage = RecruitmentLinkage(
                vacancy_id=invitation.vacancy_id,
                student_id=invitation.student_id,
                company_id=invitation.company_id,
                invitation_id=invitation.id,
                compatibility_score=invitation.compatibility_score,
                status="PENDIENTE",
                notes=notes,
            )
            db.add(linkage)
            db.flush()
            _history(
                db,
                entity_type="linkage",
                entity_id=linkage.id,
                from_status=None,
                to_status="PENDIENTE",
                actor=actor,
                notes=notes,
            )
        elif existing.status == "CANCELADA":
            old_status = existing.status
            existing.invitation_id = invitation.id
            existing.application_id = None
            existing.company_id = invitation.company_id
            existing.compatibility_score = invitation.compatibility_score
            existing.status = "PENDIENTE"
            existing.confirmed_by_user_id = None
            existing.confirmed_at = None
            existing.notes = notes
            _history(
                db,
                entity_type="linkage",
                entity_id=existing.id,
                from_status=old_status,
                to_status="PENDIENTE",
                actor=actor,
                notes=notes,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya existe una vinculación activa para esta oportunidad.",
            )
    db.commit()
    db.refresh(invitation)
    return invitation


def cancel_invitation(db: Session, actor: User, invitation_id: int) -> RecruitmentInvitation:
    invitation = db.scalar(select(RecruitmentInvitation).where(RecruitmentInvitation.id == invitation_id).with_for_update())
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada.")
    company_ids = set(_company_ids_for_actor(db, actor))
    if invitation.company_id not in company_ids:
        raise _forbidden("invitación")
    if invitation.status not in ACTIVE_INVITATION_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La invitación ya no puede cancelarse.")
    linkage = db.scalar(
        select(RecruitmentLinkage).where(
            RecruitmentLinkage.invitation_id == invitation.id,
            RecruitmentLinkage.status == "CONFIRMADA",
        )
    )
    if linkage is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La vinculación ya está confirmada.")
    old_status = invitation.status
    invitation.status = "CANCELADA_EMPRESA"
    invitation.responded_at = datetime.now(timezone.utc)
    _history(db, entity_type="invitation", entity_id=invitation.id, from_status=old_status, to_status=invitation.status, actor=actor)
    linkage = db.scalar(
        select(RecruitmentLinkage).where(
            RecruitmentLinkage.invitation_id == invitation.id,
            RecruitmentLinkage.status == "PENDIENTE",
        ).with_for_update()
    )
    if linkage is not None:
        linkage.status = "CANCELADA"
        _history(
            db,
            entity_type="linkage",
            entity_id=linkage.id,
            from_status="PENDIENTE",
            to_status="CANCELADA",
            actor=actor,
        )
    student = db.get(Student, invitation.student_id)
    if student is not None and student.user_id is not None:
        _notify(db, student.user_id, "Invitación cancelada", "La empresa canceló su invitación.")
    db.commit()
    db.refresh(invitation)
    return invitation


def confirm_invitation_linkage(db: Session, actor: User, invitation_id: int, notes: str | None) -> RecruitmentLinkage:
    _require_company_actor(db, actor)
    invitation = db.scalar(select(RecruitmentInvitation).where(RecruitmentInvitation.id == invitation_id).with_for_update())
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada.")
    company_ids = set(_company_ids_for_actor(db, actor))
    if invitation.company_id not in company_ids:
        raise _forbidden("invitación")
    if invitation.status != "ACEPTADA_ESTUDIANTE":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La invitación todavía no fue aceptada por el estudiante.")
    vacancy = db.scalar(select(Vacancy).where(Vacancy.id == invitation.vacancy_id).with_for_update())
    if vacancy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Oportunidad no encontrada.")
    if vacancy.status != VacancyStatus.OPEN or not vacancy.company.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad ya no está disponible.")
    linkage = db.scalar(
        select(RecruitmentLinkage).where(
            RecruitmentLinkage.invitation_id == invitation.id
        ).with_for_update()
    )
    if linkage is None:
        linkage = RecruitmentLinkage(
            vacancy_id=vacancy.id,
            student_id=invitation.student_id,
            company_id=vacancy.company_id,
            invitation_id=invitation.id,
            compatibility_score=invitation.compatibility_score,
            status="PENDIENTE",
        )
        db.add(linkage)
        db.flush()
    if linkage.status == "CONFIRMADA":
        return linkage
    if _reserved_count(db, vacancy.id, exclude_linkage_id=linkage.id) >= vacancy.capacity:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad alcanzó su capacidad.")
    linkage.status = "CONFIRMADA"
    linkage.confirmed_by_user_id = actor.id
    linkage.confirmed_at = datetime.now(timezone.utc)
    linkage.notes = notes.strip() if notes else None
    _history(db, entity_type="linkage", entity_id=linkage.id, from_status="PENDIENTE", to_status="CONFIRMADA", actor=actor, notes=notes)
    student = db.get(Student, linkage.student_id)
    if student is not None and student.user_id is not None:
        _notify(db, student.user_id, "Asignación confirmada", f"Su vinculación con {vacancy.title} fue confirmada.")
    db.commit()
    db.refresh(linkage)
    return linkage


def respond_application_linkage(
    db: Session,
    actor: User,
    linkage_id: int,
    accepted: bool,
    notes: str | None,
) -> RecruitmentLinkage:
    student = _student_for_actor(db, actor)
    linkage = db.get(RecruitmentLinkage, linkage_id)
    if linkage is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vinculación no encontrada.")
    vacancy = db.scalar(
        select(Vacancy).where(Vacancy.id == linkage.vacancy_id).with_for_update()
    )
    if vacancy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Oportunidad no encontrada.")
    linkage = db.scalar(
        select(RecruitmentLinkage)
        .where(
            RecruitmentLinkage.id == linkage_id,
            RecruitmentLinkage.student_id == student.id,
        )
        .with_for_update()
    )
    if linkage is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vinculación no encontrada.")
    if linkage.application_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Esta vinculación no requiere una respuesta estudiantil adicional.",
        )
    if linkage.status != "PENDIENTE":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La vinculación ya fue respondida.")
    if accepted:
        if vacancy.status != VacancyStatus.OPEN or not vacancy.company.is_active:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad ya no está disponible.")
        if _reserved_count(db, vacancy.id, exclude_linkage_id=linkage.id) >= vacancy.capacity:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La oportunidad alcanzó su capacidad disponible.")
        linkage.status = "CONFIRMADA"
        linkage.confirmed_by_user_id = actor.id
        linkage.confirmed_at = datetime.now(timezone.utc)
        target_title = "Asignación confirmada"
        target_message = f"Su vinculación con {vacancy.title} fue confirmada."
    else:
        linkage.status = "CANCELADA"
        application = db.get(RecruitmentApplication, linkage.application_id)
        if application is not None and application.status == "ACEPTADA_EMPRESA":
            application.status = "RETIRADA_ESTUDIANTE"
            application.responded_at = datetime.now(timezone.utc)
            _history(
                db,
                entity_type="application",
                entity_id=application.id,
                from_status="ACEPTADA_EMPRESA",
                to_status="RETIRADA_ESTUDIANTE",
                actor=actor,
                notes=notes,
            )
        target_title = "Vinculación rechazada"
        target_message = f"El estudiante rechazó la vinculación para {vacancy.title}."
    linkage.notes = notes.strip() if notes else None
    _history(
        db,
        entity_type="linkage",
        entity_id=linkage.id,
        from_status="PENDIENTE",
        to_status=linkage.status,
        actor=actor,
        notes=notes,
    )
    company_user_ids = list(
        db.scalars(
            select(CompanyUser.user_id).where(
                CompanyUser.company_id == linkage.company_id
            )
        )
    )
    for user_id in company_user_ids:
        _notify(db, user_id, target_title, target_message)
    if accepted:
        _notify(db, actor.id, target_title, target_message)
    db.commit()
    db.refresh(linkage)
    return linkage


def list_linkages(db: Session, actor: User) -> list[RecruitmentLinkage]:
    roles = {role.name for role in actor.roles}
    if roles.intersection({UserRole.ADMIN, UserRole.COORDINATOR}):
        return list(db.scalars(select(RecruitmentLinkage).order_by(RecruitmentLinkage.confirmed_at.desc())))
    if UserRole.STUDENT in roles:
        student = _student_for_actor(db, actor)
        return list(db.scalars(
            select(RecruitmentLinkage)
            .where(RecruitmentLinkage.student_id == student.id)
            .order_by(RecruitmentLinkage.created_at.desc())
        ))
    if UserRole.COMPANY in roles:
        company_ids = set(_company_ids_for_actor(db, actor))
        return list(db.scalars(
            select(RecruitmentLinkage)
            .where(RecruitmentLinkage.company_id.in_(company_ids))
            .order_by(RecruitmentLinkage.created_at.desc())
        ))
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tiene permisos.")
