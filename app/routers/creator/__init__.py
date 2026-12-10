from fastapi import APIRouter, Depends

from app.auth.deps import student_user
from app.routers.creator import profile, work, youth

router = APIRouter(prefix="/api/v1/creator", tags=["creator"], dependencies=[Depends(student_user)])
router.include_router(profile.router)
router.include_router(work.router)
router.include_router(youth.router)
