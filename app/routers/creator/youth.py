"""Internships for students, and the Youth Ambassador tools."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.deps import student_active
from app.db import get_db
from app.models.enums import AREAS, INTERNSHIP_TRACKS
from app.schemas.youth import ApplyIn, EndorseIn, LogIn
from app.services import ambassadors as amb
from app.services import internships as svc

router = APIRouter()


@router.get("/internships")
def internship_board(track: Literal[INTERNSHIP_TRACKS] | None = None,  # type: ignore[valid-type]
                     area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
                     ctx=Depends(student_active), db: Session = Depends(get_db)):
    """Open internships, with my_status and whether you meet the minimum age."""
    return svc.board(db, ctx[1], track, area)


@router.post("/internships/{internship_id}/apply", status_code=201)
def apply(internship_id: uuid.UUID, data: ApplyIn, ctx=Depends(student_active), db: Session = Depends(get_db)):
    p = svc.apply(db, ctx[1], internship_id, data.message)
    return {"id": p.id, "status": p.status}


@router.get("/internship-placements")
def my_placements(ctx=Depends(student_active), db: Session = Depends(get_db)):
    return svc.my_placements(db, ctx[1])


@router.post("/internship-placements/{placement_id}/withdraw")
def withdraw(placement_id: uuid.UUID, ctx=Depends(student_active), db: Session = Depends(get_db)):
    p = svc.withdraw(db, ctx[1], placement_id)
    return {"id": p.id, "status": p.status}


@router.post("/internship-placements/{placement_id}/logs", status_code=201)
def log_hours(placement_id: uuid.UUID, data: LogIn, ctx=Depends(student_active), db: Session = Depends(get_db)):
    """Hours worked on a day and what you did. The business verifies each entry."""
    lg = svc.log_hours(db, ctx[1], placement_id, data.work_date, data.hours, data.summary)
    return {"id": lg.id, "status": lg.status, "work_date": lg.work_date, "hours": lg.hours}


# ------------------------------------------------------------------ Youth Ambassadors

@router.get("/ambassador")
def ambassador_overview(ctx=Depends(student_active), db: Session = Depends(get_db)):
    """`ambassador` is null unless the organisers have appointed you."""
    return amb.overview(db, ctx[1])


@router.get("/ambassador/students")
def ambassador_students(ctx=Depends(student_active), db: Session = Depends(get_db)):
    """Students in your area and what they've done. No contact details."""
    return amb.area_students(db, ctx[1])


@router.get("/ambassador/interns")
def ambassador_interns(ctx=Depends(student_active), db: Session = Depends(get_db)):
    """Interns placed in your area. `needs_check_in` is true after a week with no logged hours."""
    return amb.area_interns(db, ctx[1])


@router.put("/ambassador/endorsements/{student_id}")
def endorse(student_id: uuid.UUID, data: EndorseIn, ctx=Depends(student_active), db: Session = Depends(get_db)):
    e = amb.endorse(db, ctx[0], ctx[1], student_id, data.note)
    return {"student_id": e.student_id, "note": e.note}


@router.delete("/ambassador/endorsements/{student_id}", status_code=204)
def unendorse(student_id: uuid.UUID, ctx=Depends(student_active), db: Session = Depends(get_db)):
    amb.unendorse(db, ctx[1], student_id)
