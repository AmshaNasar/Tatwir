"""Internships offered by this business: create, submit for approval, choose interns, verify hours, complete."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.deps import business_active
from app.db import get_db
from app.schemas.youth import ApplicationDecisionIn, CompleteIn, InternshipIn, InternshipPatch, LogReviewIn
from app.services import internships as svc

router = APIRouter()


@router.get("/internships")
def list_internships(ctx=Depends(business_active), db: Session = Depends(get_db)):
    return svc.list_for_business(db, ctx[1])


@router.post("/internships", status_code=201)
def create_internship(data: InternshipIn, ctx=Depends(business_active), db: Session = Depends(get_db)):
    """Starts as a draft. Submit it for the organisers to approve and decide who funds the stipend."""
    return svc.internship_out(db, svc.create(db, ctx[1], data.model_dump()), ctx[1])


@router.patch("/internships/{internship_id}")
def update_internship(internship_id: uuid.UUID, data: InternshipPatch, ctx=Depends(business_active),
                      db: Session = Depends(get_db)):
    """Only drafts and rejected internships can be edited."""
    return svc.internship_out(db, svc.update(db, ctx[1], internship_id, data.model_dump(exclude_unset=True)), ctx[1])


@router.post("/internships/{internship_id}/submit")
def submit_internship(internship_id: uuid.UUID, ctx=Depends(business_active), db: Session = Depends(get_db)):
    return svc.internship_out(db, svc.submit(db, ctx[1], internship_id), ctx[1])


@router.post("/internships/{internship_id}/close")
def close_internship(internship_id: uuid.UUID, ctx=Depends(business_active), db: Session = Depends(get_db)):
    return svc.internship_out(db, svc.close(db, ctx[1], internship_id), ctx[1])


@router.get("/internships/{internship_id}/placements")
def placements(internship_id: uuid.UUID, ctx=Depends(business_active), db: Session = Depends(get_db)):
    """Applicants and interns, with their hour logs and any Youth Ambassador endorsements."""
    return svc.placements_for_business(db, ctx[1], internship_id)


@router.patch("/internship-placements/{placement_id}")
def decide_application(placement_id: uuid.UUID, data: ApplicationDecisionIn, ctx=Depends(business_active),
                       db: Session = Depends(get_db)):
    p = svc.decide_application(db, ctx[0], ctx[1], placement_id, data.decision)
    return {"id": p.id, "status": p.status}


@router.post("/internship-placements/{placement_id}/complete")
def complete_placement(placement_id: uuid.UUID, data: CompleteIn, ctx=Depends(business_active),
                       db: Session = Depends(get_db)):
    """Needs at least one verified hour. Records the stipend as owed and issues a verification code."""
    p = svc.complete(db, ctx[0], ctx[1], placement_id, data.note)
    return {"id": p.id, "status": p.status, "verified_hours": p.verified_hours,
            "verification_code": p.verification_code}


@router.patch("/internship-logs/{log_id}")
def review_log(log_id: uuid.UUID, data: LogReviewIn, ctx=Depends(business_active), db: Session = Depends(get_db)):
    lg = svc.review_log(db, ctx[0], ctx[1], log_id, data.decision)
    return {"id": lg.id, "status": lg.status}
