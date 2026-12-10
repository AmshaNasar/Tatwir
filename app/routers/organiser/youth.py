"""Internship approvals (and who funds them) and Youth Ambassador appointments."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.deps import organiser_user
from app.db import get_db
from app.models import User
from app.models.enums import AREAS, INTERNSHIP_STATUSES
from app.schemas.youth import AppointIn, InternshipDecisionIn
from app.services import ambassadors as amb
from app.services import internships as svc

router = APIRouter()


@router.get("/internships")
def list_internships(status: Literal[INTERNSHIP_STATUSES] | None = None,  # type: ignore[valid-type]
                     db: Session = Depends(get_db)):
    return svc.list_for_organiser(db, status)


@router.post("/internships/{internship_id}/decision")
def decide(internship_id: uuid.UUID, data: InternshipDecisionIn, user: User = Depends(organiser_user),
           db: Session = Depends(get_db)):
    """Approve (optionally overriding who funds the stipend; defaults to what the business asked for)
    or reject with a note."""
    return svc.internship_out(db, svc.decide(db, user, internship_id, data.decision, data.funding_source, data.note))


@router.get("/ambassadors")
def list_ambassadors(include_ended: bool = False, db: Session = Depends(get_db)):
    return amb.list_all(db, include_ended)


@router.get("/ambassadors/candidates")
def ambassador_candidates(area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
                          db: Session = Depends(get_db)):
    """Active students ranked by what they've done (gigs, stories, hours, internships, rating)."""
    return amb.candidates(db, area)


@router.post("/ambassadors", status_code=201)
def appoint(data: AppointIn, user: User = Depends(organiser_user), db: Session = Depends(get_db)):
    a = amb.appoint(db, user, data.student_id, data.area, data.citation_en, data.citation_ar)
    return {"id": a.id, "student_id": a.student_id, "area": a.area}


@router.post("/ambassadors/{ambassador_id}/end")
def end(ambassador_id: uuid.UUID, user: User = Depends(organiser_user), db: Session = Depends(get_db)):
    a = amb.end(db, user, ambassador_id)
    return {"id": a.id, "ended_at": a.ended_at}
