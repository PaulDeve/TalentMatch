from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.identity import User
from app.models.enums import UserRole
from app.schemas.recruitment import (
    ApplicationCreate,
    ApplicationDecision,
    ApplicationResponse,
    InvitationCreate,
    InvitationDecision,
    InvitationResponse,
    LinkageDecision,
    LinkageResponse,
    RecruitmentChatMessageCreate,
    RecruitmentChatMessageResponse,
    RecruitmentChatThreadResponse,
)
from app.security.dependencies import require_roles
from app.services import recruitment

router = APIRouter()


@router.get(
    "/recruitment/chat/{vacancy_id}/{student_id}",
    response_model=RecruitmentChatThreadResponse,
)
def read_chat_thread(
    vacancy_id: int,
    student_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.COMPANY, UserRole.STUDENT)),
) -> RecruitmentChatThreadResponse:
    return RecruitmentChatThreadResponse.model_validate(
        recruitment.get_chat_thread(db, actor, vacancy_id, student_id)
    )


@router.post(
    "/recruitment/chat/{vacancy_id}/{student_id}",
    response_model=RecruitmentChatMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def send_chat_message(
    vacancy_id: int,
    student_id: int,
    payload: RecruitmentChatMessageCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.COMPANY, UserRole.STUDENT)),
) -> RecruitmentChatMessageResponse:
    return RecruitmentChatMessageResponse.model_validate(
        recruitment.send_chat_message(
            db,
            actor,
            vacancy_id,
            student_id,
            payload.content,
        )
    )


@router.get("/recruitment/opportunities")
def list_opportunities(
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.STUDENT)),
):
    return recruitment.explore_vacancies(db, actor)


@router.get("/recruitment/vacancies/{vacancy_id}/students")
def recommend_students(
    vacancy_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.COORDINATOR, UserRole.COMPANY)),
):
    return recruitment.recommend_students(db, actor, vacancy_id)


@router.post("/recruitment/vacancies/{vacancy_id}/applications", response_model=ApplicationResponse)
def apply(
    vacancy_id: int,
    payload: ApplicationCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.STUDENT)),
) -> ApplicationResponse:
    application = recruitment.apply_to_vacancy(db, actor, vacancy_id, payload.cover_letter)
    return ApplicationResponse.model_validate(application, from_attributes=True)


@router.get("/recruitment/applications")
def list_applications(
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.COORDINATOR, UserRole.COMPANY, UserRole.STUDENT)),
):
    if any(role.name == UserRole.STUDENT for role in actor.roles):
        applications = recruitment.list_student_applications(db, actor)
    elif any(role.name == UserRole.COMPANY for role in actor.roles):
        applications = recruitment.list_company_applications(db, actor)
    else:
        from sqlalchemy import select
        from app.models.recruitment import RecruitmentApplication
        applications = list(db.scalars(select(RecruitmentApplication).order_by(RecruitmentApplication.created_at.desc())))
    return [
        ApplicationResponse.model_validate(application, from_attributes=True)
        for application in applications
    ]


@router.post("/recruitment/applications/{application_id}/withdraw", response_model=ApplicationResponse)
def withdraw_application(
    application_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.STUDENT)),
) -> ApplicationResponse:
    application = recruitment.withdraw_application(db, actor, application_id)
    return ApplicationResponse.model_validate(application, from_attributes=True)


@router.post("/recruitment/applications/{application_id}/decision", response_model=ApplicationResponse)
def decide_application(
    application_id: int,
    payload: ApplicationDecision,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.COMPANY)),
) -> ApplicationResponse:
    application = recruitment.decide_application(
        db,
        actor,
        application_id,
        payload.status,
        payload.notes,
    )
    return ApplicationResponse.model_validate(application, from_attributes=True)


@router.post("/recruitment/vacancies/{vacancy_id}/invitations", response_model=InvitationResponse)
def create_invitation(
    vacancy_id: int,
    payload: InvitationCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.COMPANY)),
) -> InvitationResponse:
    invitation = recruitment.invite_student(
        db,
        actor,
        vacancy_id,
        payload.student_id,
        payload.expires_at,
        payload.company_note,
    )
    return InvitationResponse.model_validate(invitation, from_attributes=True)


@router.get("/recruitment/invitations")
def list_invitations(
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.COORDINATOR, UserRole.COMPANY, UserRole.STUDENT)),
):
    if any(role.name == UserRole.STUDENT for role in actor.roles):
        invitations = recruitment.list_student_invitations(db, actor)
    elif any(role.name == UserRole.COMPANY for role in actor.roles):
        invitations = recruitment.list_company_invitations(db, actor)
    else:
        from sqlalchemy import select
        from app.models.recruitment import RecruitmentInvitation
        invitations = list(db.scalars(select(RecruitmentInvitation).order_by(RecruitmentInvitation.created_at.desc())))
    return [
        InvitationResponse.model_validate(invitation, from_attributes=True)
        for invitation in invitations
    ]


@router.post("/recruitment/invitations/{invitation_id}/decision", response_model=InvitationResponse)
def decide_invitation(
    invitation_id: int,
    payload: InvitationDecision,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.STUDENT)),
) -> InvitationResponse:
    invitation = recruitment.respond_invitation(
        db,
        actor,
        invitation_id,
        payload.status,
        payload.notes,
    )
    return InvitationResponse.model_validate(invitation, from_attributes=True)


@router.post("/recruitment/invitations/{invitation_id}/cancel", response_model=InvitationResponse)
def cancel_invitation(
    invitation_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.COMPANY)),
) -> InvitationResponse:
    invitation = recruitment.cancel_invitation(db, actor, invitation_id)
    return InvitationResponse.model_validate(invitation, from_attributes=True)


@router.post("/recruitment/invitations/{invitation_id}/confirm", response_model=LinkageResponse)
def confirm_invitation(
    invitation_id: int,
    payload: InvitationDecision,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.COMPANY)),
) -> LinkageResponse:
    linkage = recruitment.confirm_invitation_linkage(db, actor, invitation_id, payload.notes)
    return LinkageResponse.model_validate(linkage, from_attributes=True)


@router.post("/recruitment/linkages/{linkage_id}/decision", response_model=LinkageResponse)
def decide_application_linkage(
    linkage_id: int,
    payload: LinkageDecision,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.STUDENT)),
) -> LinkageResponse:
    linkage = recruitment.respond_application_linkage(
        db,
        actor,
        linkage_id,
        payload.status == "ACEPTADA_ESTUDIANTE",
        payload.notes,
    )
    return LinkageResponse.model_validate(linkage, from_attributes=True)


@router.get("/recruitment/linkages")
def list_linkages(
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.COORDINATOR, UserRole.COMPANY, UserRole.STUDENT)),
):
    linkages = recruitment.list_linkages(db, actor)
    return [
        LinkageResponse.model_validate(linkage, from_attributes=True)
        for linkage in linkages
    ]
