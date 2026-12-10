from fastapi import APIRouter, Depends

from app.auth.deps import organiser_user
from app.routers.organiser import admin, approvals, dashboard, setup, youth

router = APIRouter(prefix="/api/v1/organiser", tags=["organiser"], dependencies=[Depends(organiser_user)])
router.include_router(approvals.router)
router.include_router(setup.router)
router.include_router(admin.router)
router.include_router(youth.router)
router.include_router(dashboard.router)
