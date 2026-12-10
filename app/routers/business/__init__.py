from fastapi import APIRouter, Depends

from app.auth.deps import business_user
from app.routers.business import events, gigs, internships, store

router = APIRouter(prefix="/api/v1/business", tags=["business"], dependencies=[Depends(business_user)])
router.include_router(store.router)
router.include_router(gigs.router)
router.include_router(events.router)
router.include_router(internships.router)
