from fastapi import APIRouter

from app.api.routes.academic import router as academic_router
from app.api.routes.analytics import router as analytics_router
from app.api.routes.assignment_decisions import router as assignment_decisions_router
from app.api.routes.auth import router as auth_router
from app.api.routes.business import router as business_router
from app.api.routes.calls import router as calls_router
from app.api.routes.health import router as health_router
from app.api.routes.optimization import router as optimization_router
from app.api.routes.recruitment import router as recruitment_router
from app.api.routes.student_portal import router as student_portal_router

api_router = APIRouter()
api_router.include_router(health_router, tags=["health"])
api_router.include_router(auth_router, tags=["authentication"])
api_router.include_router(academic_router, tags=["academic"])
api_router.include_router(business_router, tags=["business"])
api_router.include_router(calls_router, tags=["calls"])
api_router.include_router(optimization_router, tags=["optimization"])
api_router.include_router(analytics_router, tags=["analytics"])
api_router.include_router(student_portal_router, tags=["student portal"])
api_router.include_router(assignment_decisions_router, tags=["assignment decisions"])
api_router.include_router(recruitment_router, tags=["bidirectional recruitment"])
