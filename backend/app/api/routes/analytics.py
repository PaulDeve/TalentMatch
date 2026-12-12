from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.identity import User
from app.schemas.analytics import CallAnalyticsResponse
from app.security.dependencies import require_roles
from app.models.enums import UserRole
from app.services import analytics

router = APIRouter()
ANALYTICS_STAFF = (UserRole.ADMIN, UserRole.COORDINATOR)


@router.get(
    "/analytics/calls/{call_id}",
    response_model=CallAnalyticsResponse,
)
def read_call_analytics(
    call_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles(*ANALYTICS_STAFF)),
) -> CallAnalyticsResponse:
    return analytics.get_call_analytics(db, call_id)
